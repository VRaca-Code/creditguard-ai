"""pgvector: embedding column and HNSW index on document_chunks.

Revision ID: 0002_pgvector
"""
from alembic import op

from creditguard.persistence.migrate import sql_for

revision = "0002_pgvector"
down_revision = "0001_core"


def upgrade():
    op.get_bind().exec_driver_sql(sql_for("0002_pgvector"))
    op.execute("INSERT INTO creditguard_schema_version (version) VALUES ('0002_pgvector') ON CONFLICT DO NOTHING")


def downgrade():
    op.execute("DROP INDEX IF EXISTS chunks_embedding_hnsw")
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS embedding_model")
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS embedding")
