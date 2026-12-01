"""Persistent portfolio execution quotas.

Revision ID: 0003_portfolio_quotas
"""
from alembic import op

from creditguard.persistence.migrate import sql_for

revision = "0003_portfolio_quotas"
down_revision = "0002_pgvector"


def upgrade():
    op.get_bind().exec_driver_sql(sql_for("0003_portfolio_quotas"))
    op.execute(
        "INSERT INTO creditguard_schema_version (version) "
        "VALUES ('0003_portfolio_quotas') ON CONFLICT DO NOTHING"
    )


def downgrade():
    op.execute("DROP TABLE portfolio_executions")
    op.execute(
        "DELETE FROM creditguard_schema_version "
        "WHERE version = '0003_portfolio_quotas'"
    )
