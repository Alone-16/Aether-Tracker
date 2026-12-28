"""
backend/db.py
SQLite schema creation and low-level helpers.
No ORM. All SQL is plain sqlite3.
Connection is per-request (thread-local via check_same_thread=False + WAL mode).
"""
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from backend.config import DB_PATH

_local = threading.local()

SCHEMA_VERSION = 2

DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS pulls (
    id          INTEGER PRIMARY KEY,
    game        TEXT    NOT NULL,                   -- 'wuwa' | 'endfield' | 'nte' | 'silver_palace'
    account_key TEXT    NOT NULL DEFAULT 'default',
    source      TEXT    NOT NULL,                   -- 'api' | 'screenshot' | 'import'
    endpoint    TEXT    NOT NULL,                   -- e.g. 'char', 'weapon', 'glider', 'item'
    pool_type   TEXT,
    banner_id   TEXT,
    banner_name TEXT,
    dedup_key   TEXT    NOT NULL,
    ts_ms       INTEGER NOT NULL,                   -- UTC epoch ms
    item_id     TEXT,
    item_name   TEXT,
    item_type   TEXT,                               -- 'character' | 'weapon' | 'glider' | 'item' | 'other'
    rarity      INTEGER,
    is_free     INTEGER NOT NULL DEFAULT 0,         -- boolean
    kind        TEXT    NOT NULL DEFAULT 'draw',    -- 'draw' | 'gift_intel_book' | 'points_gift'
    raw_json    TEXT,
    UNIQUE (game, account_key, endpoint, dedup_key)
);

CREATE TABLE IF NOT EXISTS refresh_log (
    id          INTEGER PRIMARY KEY,
    game        TEXT,
    started_ts  INTEGER,
    finished_ts INTEGER,
    status      TEXT,                               -- 'running' | 'done' | 'failed'
    new_pulls   INTEGER,
    message     TEXT
);

CREATE TABLE IF NOT EXISTS pulls_history_snapshots (
    id          INTEGER PRIMARY KEY,
    snapshot_id TEXT    NOT NULL UNIQUE,
    game        TEXT    NOT NULL,                   -- 'wuwa' | 'endfield' | 'nte' | 'all'
    pull_count  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    DEFAULT (datetime('now')),
    reason      TEXT    DEFAULT 'clear_history',    -- 'clear_history' | 'manual_snapshot'
    pulls_json  TEXT    NOT NULL                    -- JSON serialized list of pulls
);

-- Local sync state (cursors, last_synced_at, deployed metadata)
CREATE TABLE IF NOT EXISTS sync_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at INTEGER NOT NULL DEFAULT 0
);

-- Durable tombstone outbox for deletions so cloud D1 removes cleared pulls
CREATE TABLE IF NOT EXISTS sync_tombstones (
    game         TEXT    NOT NULL,
    account_key  TEXT    NOT NULL DEFAULT 'default',
    endpoint     TEXT    NOT NULL,
    dedup_key    TEXT    NOT NULL,
    sync_version INTEGER NOT NULL DEFAULT 1,
    deleted_at   INTEGER NOT NULL,
    synced       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (game, account_key, endpoint, dedup_key)
);

CREATE INDEX IF NOT EXISTS idx_pulls_game_ts    ON pulls (game, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_game_ep    ON pulls (game, endpoint, dedup_key);
CREATE INDEX IF NOT EXISTS idx_pulls_rarity     ON pulls (game, rarity, ts_ms);
CREATE INDEX IF NOT EXISTS idx_snapshots_game   ON pulls_history_snapshots (game, created_at);
CREATE INDEX IF NOT EXISTS idx_tombstones_sync  ON sync_tombstones (synced, deleted_at);
"""


def _ensure_migrations(conn: sqlite3.Connection) -> None:
    """Idempotently add sync metadata columns to existing local databases."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(pulls)").fetchall()}
    now_ms = int(time.time() * 1000)
    added = False
    if "updated_at" not in cols:
        conn.execute("ALTER TABLE pulls ADD COLUMN updated_at INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE pulls SET updated_at = ? WHERE updated_at = 0", (now_ms,))
        added = True
    if "sync_version" not in cols:
        conn.execute("ALTER TABLE pulls ADD COLUMN sync_version INTEGER NOT NULL DEFAULT 1")
        added = True
    if added:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pulls_updated_at ON pulls (updated_at)")
    conn.execute(
        """INSERT OR REPLACE INTO sync_state (key, value, updated_at)
           VALUES ('schema_version', ?, ?)""",
        (str(SCHEMA_VERSION), now_ms),
    )
    conn.commit()


def get_conn() -> sqlite3.Connection:
    """Return a thread-local connection; create DB/schema on first access."""
    conn = getattr(_local, "conn", None)
    if conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(DDL)
        _ensure_migrations(conn)
        _local.conn = conn
    return conn


def get_sync_state(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    try:
        row = conn.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default
    except sqlite3.OperationalError:
        return default


def set_sync_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    now_ms = int(time.time() * 1000)
    conn.execute(
        """INSERT OR REPLACE INTO sync_state (key, value, updated_at)
           VALUES (?, ?, ?)""",
        (key, str(value), now_ms),
    )
    conn.commit()


def record_tombstones(conn: sqlite3.Connection, rows: list) -> int:
    """Record soft-delete tombstones for cleared pull rows so D1 deletes stay in sync."""
    if not rows:
        return 0
    now_ms = int(time.time() * 1000)
    params = []
    for r in rows:
        rd = dict(r)
        ver = int(rd.get("sync_version") or 1) + 1
        params.append((
            rd["game"],
            rd.get("account_key") or "default",
            rd["endpoint"],
            rd["dedup_key"],
            ver,
            now_ms,
        ))
    conn.executemany(
        """INSERT INTO sync_tombstones (game, account_key, endpoint, dedup_key, sync_version, deleted_at, synced)
           VALUES (?, ?, ?, ?, ?, ?, 0)
           ON CONFLICT (game, account_key, endpoint, dedup_key) DO UPDATE SET
               sync_version = MAX(sync_tombstones.sync_version, excluded.sync_version),
               deleted_at = excluded.deleted_at,
               synced = 0""",
        params,
    )
    conn.commit()
    return len(params)


def close_conn() -> None:
    conn = getattr(_local, "conn", None)
    if conn:
        conn.close()
        _local.conn = None


# ---------------------------------------------------------------------------
# Pull helpers
# ---------------------------------------------------------------------------

def upsert_pulls(conn: sqlite3.Connection, records: list[dict]) -> int:
    """
    Insert records ignoring duplicates (INSERT OR IGNORE).
    Also clears any matching tombstone so restored/re-imported pulls re-appear in cloud sync.
    Returns the number of newly inserted rows.
    """
    if not records:
        return 0
    now_ms = int(time.time() * 1000)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(pulls)").fetchall()}
    has_sync_cols = "updated_at" in cols and "sync_version" in cols

    total_changes_before = conn.total_changes
    if has_sync_cols:
        tomb_versions: dict[tuple[str, str, str, str], int] = {}
        try:
            for tr in conn.execute(
                "SELECT game, account_key, endpoint, dedup_key, sync_version FROM sync_tombstones"
            ).fetchall():
                tomb_versions[(tr[0], tr[1], tr[2], tr[3])] = int(tr[4] or 1)
        except sqlite3.OperationalError:
            pass

        enriched = []
        tomb_keys_to_clear = []
        for rec in records:
            key = (rec["game"], rec.get("account_key") or "default", rec["endpoint"], rec["dedup_key"])
            prev_ver = tomb_versions.get(key, 0)
            ver = max(int(rec.get("sync_version") or 1), prev_ver + 1 if prev_ver else 1)
            row = dict(rec)
            row["updated_at"] = now_ms
            row["sync_version"] = ver
            enriched.append(row)
            if prev_ver:
                tomb_keys_to_clear.append(key)

        sql = """
        INSERT OR IGNORE INTO pulls
            (game, account_key, source, endpoint, pool_type, banner_id, banner_name,
             dedup_key, ts_ms, item_id, item_name, item_type, rarity,
             is_free, kind, raw_json, updated_at, sync_version)
        VALUES
            (:game, :account_key, :source, :endpoint, :pool_type, :banner_id, :banner_name,
             :dedup_key, :ts_ms, :item_id, :item_name, :item_type, :rarity,
             :is_free, :kind, :raw_json, :updated_at, :sync_version)
        """
        conn.executemany(sql, enriched)
        inserted = conn.total_changes - total_changes_before
        if tomb_keys_to_clear:
            conn.executemany(
                "DELETE FROM sync_tombstones WHERE game=? AND account_key=? AND endpoint=? AND dedup_key=?",
                tomb_keys_to_clear,
            )
        conn.commit()
        return inserted
    else:
        sql = """
        INSERT OR IGNORE INTO pulls
            (game, account_key, source, endpoint, pool_type, banner_id, banner_name,
             dedup_key, ts_ms, item_id, item_name, item_type, rarity,
             is_free, kind, raw_json)
        VALUES
            (:game, :account_key, :source, :endpoint, :pool_type, :banner_id, :banner_name,
             :dedup_key, :ts_ms, :item_id, :item_name, :item_type, :rarity,
             :is_free, :kind, :raw_json)
        """
        conn.executemany(sql, records)

    conn.commit()
    return conn.total_changes - total_changes_before


def get_known_dedup_keys(
    conn: sqlite3.Connection,
    game: str,
    endpoint: str,
    account_key: str = "default",
) -> set[str]:
    """Fetch all stored dedup keys for a game+endpoint so fetch.py can stop early."""
    rows = conn.execute(
        "SELECT dedup_key FROM pulls WHERE game=? AND endpoint=? AND account_key=?",
        (game, endpoint, account_key),
    ).fetchall()
    return {r["dedup_key"] for r in rows}


def get_latest_ts_ms(
    conn: sqlite3.Connection,
    game: str,
    endpoint: str,
    account_key: str = "default",
) -> Optional[int]:
    """Return the newest stored ts_ms for incremental refresh."""
    row = conn.execute(
        "SELECT MAX(ts_ms) as m FROM pulls WHERE game=? AND endpoint=? AND account_key=?",
        (game, endpoint, account_key),
    ).fetchone()
    return row["m"] if row else None


# ---------------------------------------------------------------------------
# Refresh log helpers
# ---------------------------------------------------------------------------

def log_refresh_start(conn: sqlite3.Connection, game: str, started_ts: int) -> int:
    cur = conn.execute(
        "INSERT INTO refresh_log (game, started_ts, status) VALUES (?, ?, 'running')",
        (game, started_ts),
    )
    conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


def log_refresh_finish(
    conn: sqlite3.Connection,
    log_id: int,
    finished_ts: int,
    status: str,
    new_pulls: int,
    message: str,
) -> None:
    conn.execute(
        """UPDATE refresh_log
           SET finished_ts=?, status=?, new_pulls=?, message=?
           WHERE id=?""",
        (finished_ts, status, new_pulls, message, log_id),
    )
    conn.commit()


def get_last_refresh(conn: sqlite3.Connection, game: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        """SELECT * FROM refresh_log
           WHERE game=? AND status IN ('done','failed')
           ORDER BY finished_ts DESC LIMIT 1""",
        (game,),
    ).fetchone()
