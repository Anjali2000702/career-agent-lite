-- Database schema. Safe to run many times: every statement uses IF NOT EXISTS.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS jobs (
    uid            TEXT PRIMARY KEY,          -- e.g. "greenhouse:8172510"
    source         TEXT NOT NULL,
    source_id      TEXT NOT NULL,
    company        TEXT NOT NULL,
    title          TEXT NOT NULL,
    location       TEXT,
    workplace_type TEXT,
    url            TEXT NOT NULL,
    description    TEXT NOT NULL,
    departments    TEXT[] NOT NULL DEFAULT '{}',
    posted_at      TIMESTAMPTZ,               -- from the job board
    updated_at     TIMESTAMPTZ,               -- from the job board

    -- Our own tracking columns
    first_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),  -- first run that saw this job
    last_seen_at   TIMESTAMPTZ NOT NULL DEFAULT now(),  -- latest run that saw it
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,       -- false once it disappears
    content_hash   TEXT NOT NULL,                       -- detects edited descriptions

    -- Semantic search: 768 numbers from gemini-embedding-001, NULL until embedded
    embedding      vector(768),

    -- Keyword search: title words weigh more (A) than description words (B)
    search_tsv     tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', title), 'A') ||
        setweight(to_tsvector('english', description), 'B')
    ) STORED
);

-- Fast keyword search
CREATE INDEX IF NOT EXISTS jobs_search_tsv_idx ON jobs USING GIN (search_tsv);

-- Fast nearest-neighbour search on embeddings (cosine distance)
CREATE INDEX IF NOT EXISTS jobs_embedding_idx ON jobs USING hnsw (embedding vector_cosine_ops);

-- Common filters
CREATE INDEX IF NOT EXISTS jobs_active_idx ON jobs (is_active);
CREATE INDEX IF NOT EXISTS jobs_company_idx ON jobs (company);

-- One row per user. Preferences are stored as JSON: their shape is defined by
-- memory/models.py, and JSONB lets that shape grow without database changes.
CREATE TABLE IF NOT EXISTS users (
    user_id     TEXT PRIMARY KEY,
    preferences JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Duplicate and ghost-job flags (computed by cleaning/run.py after each ingestion).
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS duplicate_of TEXT;           -- uid of the posting we keep
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS duplicate_count INT NOT NULL DEFAULT 1;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS ghost_flags TEXT[] NOT NULL DEFAULT '{}';

-- The user's resume (markdown). Stored in the database because the deployed server
-- has no private folder.
ALTER TABLE users ADD COLUMN IF NOT EXISTS resume_md TEXT;

-- Saved recommendations, so repeated page loads don't spend Gemini quota.
CREATE TABLE IF NOT EXISTS recommendation_cache (
    user_id     TEXT PRIMARY KEY,
    prefs_hash  TEXT NOT NULL,          -- recomputed if preferences change
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload     JSONB NOT NULL
);
