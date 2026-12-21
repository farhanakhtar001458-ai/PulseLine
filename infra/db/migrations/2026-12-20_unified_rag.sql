-- PulseLine unified healthcare RAG index (additive, idempotent).
--
-- Safe to run repeatedly. It never drops or rewrites an existing table, never touches the
-- relational source tables (hospitals, medical_rates, providers, services, pricing_records,
-- knowledge_documents) and preserves every existing ID/relationship.
--
-- Run with:  python -m app.scripts.index_rag migrate
-- (or psql "$DATABASE_URL" -f infra/db/migrations/2026-12-20_unified_rag.sql)

DO $$
BEGIN
    BEGIN
        CREATE EXTENSION IF NOT EXISTS vector;
    EXCEPTION WHEN OTHERS THEN
        RAISE NOTICE 'pgvector extension not available; JSON embeddings will be used: %%', SQLERRM;
    END;
END $$;

CREATE TABLE IF NOT EXISTS rag_records (
    id VARCHAR(300) PRIMARY KEY,
    record_type VARCHAR(40) NOT NULL,
    source_table VARCHAR(80) NOT NULL,
    source_pk VARCHAR(200) NOT NULL,
    searchable_text TEXT NOT NULL,
    embedding JSON,
    embedding_provider VARCHAR(80),
    embedding_dimensions INTEGER NOT NULL DEFAULT 768,
    has_embedding BOOLEAN NOT NULL DEFAULT FALSE,
    metadata JSON NOT NULL DEFAULT '{}',
    source_url TEXT,
    source_description TEXT,
    city VARCHAR(120),
    state VARCHAR(120),
    category VARCHAR(120),
    service VARCHAR(240),
    verification_status VARCHAR(60),
    content_hash VARCHAR(64) NOT NULL,
    source_updated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    indexed_at TIMESTAMPTZ,
    CONSTRAINT uq_rag_records_type_source UNIQUE (record_type, source_table, source_pk)
);

CREATE TABLE IF NOT EXISTS rag_index_runs (
    id VARCHAR(32) PRIMARY KEY,
    mode VARCHAR(30) NOT NULL DEFAULT 'incremental',
    record_types VARCHAR(300) NOT NULL DEFAULT 'all',
    embedding_provider VARCHAR(80),
    status VARCHAR(20) NOT NULL DEFAULT 'running',
    cursor VARCHAR(300),
    current_type VARCHAR(40),
    total INTEGER NOT NULL DEFAULT 0,
    processed INTEGER NOT NULL DEFAULT 0,
    indexed INTEGER NOT NULL DEFAULT 0,
    embedded INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    details JSON NOT NULL DEFAULT '{}',
    last_error TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

ALTER TABLE rag_records ADD COLUMN IF NOT EXISTS has_embedding BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS ix_rag_records_record_type ON rag_records (record_type);
CREATE INDEX IF NOT EXISTS ix_rag_records_source_pk ON rag_records (source_pk);
CREATE INDEX IF NOT EXISTS ix_rag_records_city ON rag_records (city);
CREATE INDEX IF NOT EXISTS ix_rag_records_state ON rag_records (state);
CREATE INDEX IF NOT EXISTS ix_rag_records_category ON rag_records (category);
CREATE INDEX IF NOT EXISTS ix_rag_records_service ON rag_records (service);
CREATE INDEX IF NOT EXISTS ix_rag_records_verification ON rag_records (verification_status);
CREATE INDEX IF NOT EXISTS ix_rag_records_content_hash ON rag_records (content_hash);
CREATE INDEX IF NOT EXISTS ix_rag_records_type_city ON rag_records (record_type, city);
CREATE INDEX IF NOT EXISTS ix_rag_records_type_state ON rag_records (record_type, state);
CREATE INDEX IF NOT EXISTS ix_rag_records_type_category ON rag_records (record_type, category);
CREATE INDEX IF NOT EXISTS ix_rag_records_type_verification ON rag_records (record_type, verification_status);
CREATE INDEX IF NOT EXISTS ix_rag_index_runs_status ON rag_index_runs (status);
CREATE INDEX IF NOT EXISTS ix_rag_records_embedding_provider ON rag_records (embedding_provider);
CREATE INDEX IF NOT EXISTS ix_rag_records_has_embedding ON rag_records (has_embedding);

-- PostgreSQL-only enhancements. Each block is isolated so a restricted Neon role that
-- cannot create an extension still gets the portable table above.
DO $$
BEGIN
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
            ALTER TABLE rag_records ADD COLUMN IF NOT EXISTS embedding_vec vector(768);
            CREATE INDEX IF NOT EXISTS ix_rag_records_embedding_hnsw
                ON rag_records USING hnsw (embedding_vec vector_cosine_ops)
                WITH (m = 16, ef_construction = 64);
        END IF;
    EXCEPTION WHEN OTHERS THEN
        RAISE NOTICE 'pgvector column/index unavailable: %%', SQLERRM;
    END;
END $$;

DO $$
BEGIN
    BEGIN
        ALTER TABLE rag_records
            ADD COLUMN IF NOT EXISTS search_vector tsvector
            GENERATED ALWAYS AS (to_tsvector('simple', coalesce(searchable_text, ''))) STORED;
        CREATE INDEX IF NOT EXISTS ix_rag_records_search_vector
            ON rag_records USING gin (search_vector);
    EXCEPTION WHEN OTHERS THEN
        RAISE NOTICE 'full-text search column/index unavailable: %%', SQLERRM;
    END;
END $$;

