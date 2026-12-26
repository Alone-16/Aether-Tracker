-- ===================================================================
-- Cloudflare D1 Schema for aether_tracker_db
-- ===================================================================
-- Usage:
--   1. Create the D1 database:
--      npx wrangler d1 create aether_tracker_db
--
--   2. Initialize schema:
--      npx wrangler d1 execute aether_tracker_db --remote --file=./d1/schema.sql
-- ===================================================================

CREATE TABLE IF NOT EXISTS pulls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    game        TEXT    NOT NULL,                   -- 'wuwa' | 'endfield' | 'nte'
    account_key TEXT    NOT NULL DEFAULT 'default',
    source      TEXT    NOT NULL DEFAULT 'api',     -- 'api' | 'screenshot' | 'import'
    endpoint    TEXT    NOT NULL,                   -- 'char' | 'weapon' | 'glider' | 'item'
    pool_type   TEXT,
    banner_id   TEXT,
    banner_name TEXT,
    dedup_key   TEXT    NOT NULL,
    ts_ms       INTEGER NOT NULL,                   -- UTC epoch ms
    item_id     TEXT,
    item_name   TEXT,
    item_type   TEXT,                               -- 'character' | 'weapon' | 'glider' | 'item' | 'other'
    rarity      INTEGER,
    is_free     INTEGER NOT NULL DEFAULT 0,         -- boolean (0 or 1)
    kind        TEXT    NOT NULL DEFAULT 'draw',    -- 'draw' | 'gift_intel_book' | 'points_gift'
    raw_json    TEXT,
    created_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (game, account_key, endpoint, dedup_key)
);

CREATE TABLE IF NOT EXISTS refresh_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    game        TEXT,
    started_ts  INTEGER,
    finished_ts INTEGER,
    status      TEXT,                               -- 'running' | 'done' | 'failed'
    new_pulls   INTEGER,
    message     TEXT,
    created_at  TEXT    DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_pulls_game_ts    ON pulls (game, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_game_ep    ON pulls (game, endpoint, dedup_key);
CREATE INDEX IF NOT EXISTS idx_pulls_rarity     ON pulls (game, rarity, ts_ms);

-- Versioned history snapshots for safety & rollback
CREATE TABLE IF NOT EXISTS pulls_history_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id TEXT    NOT NULL UNIQUE,
    game        TEXT    NOT NULL,                   -- 'wuwa' | 'endfield' | 'nte' | 'all'
    pull_count  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
    reason      TEXT    DEFAULT 'clear_history',    -- 'clear_history' | 'manual_snapshot'
    pulls_json  TEXT    NOT NULL                    -- JSON serialized list of pulls
);

CREATE INDEX IF NOT EXISTS idx_snapshots_game_ts ON pulls_history_snapshots (game, created_at);
