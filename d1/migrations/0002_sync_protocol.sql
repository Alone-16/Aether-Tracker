-- ===================================================================
-- 0002_sync_protocol.sql
-- Adds sync metadata, soft-delete tombstones, pre-annotated pull
-- columns, sync_state table, and read_models projection cache.
-- ===================================================================

ALTER TABLE pulls ADD COLUMN updated_at             INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN is_deleted             INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN sync_version           INTEGER NOT NULL DEFAULT 1;
ALTER TABLE pulls ADD COLUMN quantity               INTEGER NOT NULL DEFAULT 1;
ALTER TABLE pulls ADD COLUMN is_gift                INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN roll_result            TEXT;
ALTER TABLE pulls ADD COLUMN pity_group_id          TEXT;
ALTER TABLE pulls ADD COLUMN pity_before            INTEGER;
ALTER TABLE pulls ADD COLUMN pity_after             INTEGER;
ALTER TABLE pulls ADD COLUMN pity                   INTEGER;
ALTER TABLE pulls ADD COLUMN pull_no                INTEGER;
ALTER TABLE pulls ADD COLUMN is_top_rarity          INTEGER;
ALTER TABLE pulls ADD COLUMN guarantee_state_before TEXT;
ALTER TABLE pulls ADD COLUMN outcome                TEXT;

CREATE INDEX IF NOT EXISTS idx_pulls_active_game_ts   ON pulls (game, is_deleted, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_active_grp_ts    ON pulls (game, is_deleted, pity_group_id, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_active_banner_ts ON pulls (game, is_deleted, banner_id, ts_ms);
CREATE INDEX IF NOT EXISTS idx_pulls_updated_at       ON pulls (updated_at);

CREATE TABLE IF NOT EXISTS sync_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS read_models (
    key          TEXT PRIMARY KEY,        -- 'dashboard' | 'games' | 'stats:<game>' | 'groups:<game>'
    game         TEXT,
    payload_json TEXT NOT NULL,
    source_hash  TEXT,
    updated_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_read_models_game ON read_models (game);
