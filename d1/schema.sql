-- ===================================================================
-- Cloudflare D1 Schema for aether_tracker_db (v2 — Sync Protocol)
-- ===================================================================
-- Preferred usage (versioned migrations):
--   npx wrangler d1 migrations apply aether_tracker_db --remote
--
-- Fresh bootstrap alternative:
--   npx wrangler d1 execute aether_tracker_db --remote --file=./d1/schema.sql
-- ===================================================================

CREATE TABLE IF NOT EXISTS pulls (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    game                   TEXT    NOT NULL,
    account_key            TEXT    NOT NULL DEFAULT 'default',
    source                 TEXT    NOT NULL DEFAULT 'api',
    endpoint               TEXT    NOT NULL,
    pool_type              TEXT,
    banner_id              TEXT,
    banner_name            TEXT,
    dedup_key              TEXT    NOT NULL,
    ts_ms                  INTEGER NOT NULL,
    item_id                TEXT,
    item_name              TEXT,
    item_type              TEXT,
    rarity                 INTEGER,
    is_free                INTEGER NOT NULL DEFAULT 0,
    kind                   TEXT    NOT NULL DEFAULT 'draw',
    raw_json               TEXT,
    updated_at             INTEGER NOT NULL DEFAULT 0,
    is_deleted             INTEGER NOT NULL DEFAULT 0,
    sync_version           INTEGER NOT NULL DEFAULT 1,
    quantity               INTEGER NOT NULL DEFAULT 1,
    is_gift                INTEGER NOT NULL DEFAULT 0,
    roll_result            TEXT,
    pity_group_id          TEXT,
    pity_before            INTEGER,
    pity_after             INTEGER,
    pity                   INTEGER,
    pull_no                INTEGER,
    is_top_rarity          INTEGER,
    guarantee_state_before TEXT,
    outcome                TEXT,
    created_at             TEXT    DEFAULT CURRENT_TIMESTAMP,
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

CREATE INDEX IF NOT EXISTS idx_pulls_game_ts          ON pulls (game, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_game_ep          ON pulls (game, endpoint, dedup_key);
CREATE INDEX IF NOT EXISTS idx_pulls_rarity           ON pulls (game, rarity, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_active_game_ts   ON pulls (game, is_deleted, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_active_grp_ts    ON pulls (game, is_deleted, pity_group_id, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_active_banner_ts ON pulls (game, is_deleted, banner_id, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_updated_at       ON pulls (updated_at);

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

CREATE TABLE IF NOT EXISTS sync_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS read_models (
    key          TEXT PRIMARY KEY,
    game         TEXT,
    payload_json TEXT NOT NULL,
    source_hash  TEXT,
    updated_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_read_models_game ON read_models (game);
