"""Core business schema: reports, cases, documents, chunks, agent and tool executions, claims, calculations,
reviews, audit events and durable workflow state.

Revision ID: 0001_core
"""
from alembic import op

from creditguard.persistence.migrate import sql_for

revision = "0001_core"
down_revision = None


def upgrade():
    op.get_bind().exec_driver_sql(sql_for("0001_core"))  # driver-level: no bind-parameter parsing of the DDL
    op.execute("INSERT INTO creditguard_schema_version (version) VALUES ('0001_core') ON CONFLICT DO NOTHING")


def downgrade():
    for t in ("workflow_stage_outputs", "workflow_runs", "audit_events", "reviews", "calculations", "claims",
              "tool_executions", "agent_executions", "document_chunks", "documents", "credit_cases",
              "credit_policies", "report_commentary", "reports", "organisations", "creditguard_schema_version"):
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
