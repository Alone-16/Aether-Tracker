"""
backend/db.py
SQLite schema creation and low-level helpers.
No ORM. All SQL is plain sqlite3.
Connection is per-request (thread-local via check_same_thread=False + WAL mode).
"""
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from backend.config import DB_PATH

_local = threading.local()

DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS pulls (
    id          INTEGER PRIMARY KEY,
    game        TEXT    NOT NULL,                   -- 'wuwa' | 'endfield' | 'nte'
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

CREATE INDEX IF NOT EXISTS idx_pulls_game_ts    ON pulls (game, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_game_ep    ON pulls (game, endpoint, dedup_key);
CREATE INDEX IF NOT EXISTS idx_pulls_rarity     ON pulls (game, rarity, ts_ms);
CREATE INDEX IF NOT EXISTS idx_snapshots_game   ON pulls_history_snapshots (game, created_at);
"""


def get_conn() -> sqlite3.Connection:
    """Return a thread-local connection; create DB/schema on first access."""
    conn = getattr(_local, "conn", None)
    if conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(DDL)
        conn.commit()
        _local.conn = conn
    return conn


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
    Returns the number of newly inserted rows.
    """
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
    before = conn.execute("SELECT changes()").fetchone()[0]
    total_changes_before = conn.total_changes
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
