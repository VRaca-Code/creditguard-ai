-- Semantic evidence retrieval with pgvector (Alembic revision 0002). Requires the pgvector extension
-- (the pgvector/pgvector image for PostgreSQL 16 in docker-compose). The dimension matches creditguard.persistence.embeddings.DIM.
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS embedding vector(384);
ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS embedding_model text;

-- cosine distance (<=>) with HNSW; the metadata filters stay in the WHERE clause of every query
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops);
