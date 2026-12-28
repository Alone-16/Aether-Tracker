-- ===================================================================
-- 0001_initial.sql
-- Base Cloudflare D1 schema for aether_tracker_db (idempotent)
-- ===================================================================

CREATE TABLE IF NOT EXISTS pulls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    game        TEXT    NOT NULL,
    account_key TEXT    NOT NULL DEFAULT 'default',
    source      TEXT    NOT NULL DEFAULT 'api',
    endpoint    TEXT    NOT NULL,
    pool_type   TEXT,
    banner_id   TEXT,
    banner_name TEXT,
    dedup_key   TEXT    NOT NULL,
    ts_ms       INTEGER NOT NULL,
    item_id     TEXT,
    item_name   TEXT,
    item_type   TEXT,
    rarity      INTEGER,
    is_free     INTEGER NOT NULL DEFAULT 0,
    kind        TEXT    NOT NULL DEFAULT 'draw',
    raw_json    TEXT,
    created_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (game, account_key, endpoint, dedup_key)
);

CREATE TABLE IF NOT EXISTS refresh_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    game        TEXT,
    started_ts  INTEGER,
    finished_ts INTEGER,
    status      TEXT,
    new_pulls   INTEGER,
    message     TEXT,
    created_at  TEXT    DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_pulls_game_ts ON pulls (game, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_game_ep ON pulls (game, endpoint, dedup_key);
CREATE INDEX IF NOT EXISTS idx_pulls_rarity  ON pulls (game, rarity, ts_ms);

CREATE TABLE IF NOT EXISTS pulls_history_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id TEXT    NOT NULL UNIQUE,
    game        TEXT    NOT NULL,
    pull_count  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
    reason      TEXT    DEFAULT 'clear_history',
    pulls_json  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_snapshots_game_ts ON pulls_history_snapshots (game, created_at);
