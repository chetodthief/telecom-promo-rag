-- ============================================================================
-- True/dtac Enterprise Promotion RAG - SQLite Metadata & Delta Sync Registry
-- Phase T1 Schema (data/registry.db)
-- ============================================================================

PRAGMA foreign_keys = ON;

-- 1. Master promotion catalog & document-level version/lifecycle state
CREATE TABLE IF NOT EXISTS promotions (
    promo_id TEXT PRIMARY KEY,
    brand TEXT NOT NULL CHECK (brand IN ('true', 'dtac')),
    promo_name TEXT NOT NULL,
    plan_tier TEXT NOT NULL,
    monthly_price_thb INTEGER NOT NULL CHECK (monthly_price_thb > 0),
    lifecycle_status TEXT NOT NULL CHECK (
        lifecycle_status IN ('current_active', 'legacy_active', 'archived')
    ),
    doc_version INTEGER NOT NULL DEFAULT 1 CHECK (doc_version >= 1),
    doc_sha256 TEXT NOT NULL CHECK (length(doc_sha256) = 64),
    source_file TEXT NOT NULL,
    source_url TEXT,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 2. Section-level chunk hash & Qdrant point mapping for SHA-256 Delta Sync
CREATE TABLE IF NOT EXISTS chunk_states (
    chunk_id TEXT PRIMARY KEY,
    promo_id TEXT NOT NULL,
    section_type TEXT NOT NULL CHECK (
        section_type IN (
            'overview',
            'price_and_net',
            'fup_and_speed',
            'privileges',
            'fineprint'
        )
    ),
    section_sha256 TEXT NOT NULL CHECK (length(section_sha256) = 64),
    qdrant_point_id TEXT NOT NULL,
    lifecycle_status TEXT NOT NULL CHECK (
        lifecycle_status IN ('current_active', 'legacy_active', 'archived')
    ),
    monthly_price_thb INTEGER NOT NULL CHECK (monthly_price_thb > 0),
    doc_version INTEGER NOT NULL DEFAULT 1 CHECK (doc_version >= 1),
    is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
    last_synced_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (promo_id, section_type),
    FOREIGN KEY (promo_id) REFERENCES promotions(promo_id) ON DELETE CASCADE
);

-- 3. Immutable audit trail of every Delta Sync decision (Skip / New / Partial Upsert / Expired)
CREATE TABLE IF NOT EXISTS sync_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    promo_id TEXT NOT NULL,
    chunk_id TEXT,
    section_type TEXT CHECK (
        section_type IS NULL OR section_type IN (
            'overview',
            'price_and_net',
            'fup_and_speed',
            'privileges',
            'fineprint'
        )
    ),
    action TEXT NOT NULL CHECK (
        action IN (
            'skip',
            'new',
            'partial_upsert',
            'expired_to_legacy',
            'archived',
            'payload_update',
            'error'
        )
    ),
    old_sha256 TEXT,
    new_sha256 TEXT,
    old_status TEXT CHECK (
        old_status IS NULL OR old_status IN ('current_active', 'legacy_active', 'archived')
    ),
    new_status TEXT CHECK (
        new_status IS NULL OR new_status IN ('current_active', 'legacy_active', 'archived')
    ),
    detail TEXT,
    synced_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Performance indexes for Delta Sync lookups and Dual-Retrieval pre-checks
CREATE INDEX IF NOT EXISTS idx_promotions_status_price
    ON promotions (lifecycle_status, monthly_price_thb);

CREATE INDEX IF NOT EXISTS idx_chunk_states_promo_section
    ON chunk_states (promo_id, section_type);

CREATE INDEX IF NOT EXISTS idx_chunk_states_status
    ON chunk_states (lifecycle_status, is_deleted);

CREATE INDEX IF NOT EXISTS idx_sync_logs_run_promo
    ON sync_logs (run_id, promo_id);
