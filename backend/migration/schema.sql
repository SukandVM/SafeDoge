-- SafeDoge RAG knowledge base — PostgreSQL + pgvector.
-- Run once:  psql $DATABASE_URL -f backend/migration/schema.sql
-- (Render PostgreSQL supports pgvector; enable the extension below.)

CREATE EXTENSION IF NOT EXISTS vector;

-- Raw knowledge documents (breed info, behavior guides, safety tips).
CREATE TABLE IF NOT EXISTS knowledge_docs (
    id         SERIAL PRIMARY KEY,
    category   TEXT NOT NULL,   -- 'breed' | 'behavior' | 'safety'
    title      TEXT NOT NULL,
    content    TEXT NOT NULL,
    meta       JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_knowledge_docs_category
    ON knowledge_docs (category);

-- Embedding per document (Gemini text-embedding-004 -> 768 dims).
-- One row per doc; re-seeding deletes and re-inserts.
CREATE TABLE IF NOT EXISTS doc_embeddings (
    doc_id     INTEGER PRIMARY KEY REFERENCES knowledge_docs (id) ON DELETE CASCADE,
    embedding  vector(768) NOT NULL
);
-- HNSW index for fast cosine search (<=> operator).
CREATE INDEX IF NOT EXISTS idx_doc_embeddings_hnsw
    ON doc_embeddings
    USING hnsw (embedding vector_cosine_ops);
