"""SQLAlchemy Core models of the business schema (sql/0001_core.sql and sql/0002_pgvector.sql).

The migrations are the source of truth for the DDL. These ``Table`` objects describe the same schema for SQLAlchemy
queries and for ``alembic check``. ``tests/postgres/test_models_match_schema.py`` parses this file and compares
every table and column with the live PostgreSQL catalogue after migration, so the two cannot drift silently.

IMPLEMENTED BUT UNVERIFIED as importable SQLAlchemy code in the build environment (SQLAlchemy not installable);
the table and column names are verified against PostgreSQL 16.
"""
from __future__ import annotations

from sqlalchemy import (BigInteger, Boolean, Column, Float, ForeignKey, Integer, MetaData, Numeric, Table, Text,
                        UniqueConstraint, ForeignKeyConstraint, Index, Computed, CheckConstraint, text)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, TSVECTOR

from pgvector.sqlalchemy import Vector

metadata = MetaData()

organisations = Table("organisations", metadata,
                      Column("organisation_id", Text, primary_key=True), Column("name", Text, nullable=False),
                      Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")))

reports = Table(
    "reports", metadata,
    Column("report_id", Text, primary_key=True), Column("case_id", Text), Column("run_id", Text),
    Column("version", Integer), Column("created", Float), Column("text", Text), Column("package", Text),
    Column("validation", Text), Column("request_sha256", Text), Column("verified_sha256", Text),
    Column("decision", Text), Column("superseded_by", Text, ForeignKey("reports.report_id", deferrable=True, initially="DEFERRED")),
    Column("review", Text), Column("released", Integer, nullable=False, server_default="0"), Column("events", Text),
    Column("state", Text), Column("state_history", Text), Column("parent_id", Text, ForeignKey("reports.report_id", deferrable=True, initially="DEFERRED")),
    Column("base_package", Text), Column("remediation", Text), Column("organisation_id", Text),
    Column("prepared_by", Text), Column("usage", Text), Column("standalone_review", Text),
    UniqueConstraint("run_id", "version", name="one_version_per_run"))

report_commentary = Table(
    "report_commentary", metadata,
    Column("id", BigInteger, primary_key=True), Column("report_id", Text, ForeignKey("reports.report_id", ondelete="CASCADE"), nullable=False),
    Column("author", Text, nullable=False), Column("authenticated", Integer, nullable=False),
    Column("text", Text, nullable=False), Column("at", Float, nullable=False), Column("kind", Text, nullable=False, server_default="comment"))

credit_policies = Table(
    "credit_policies", metadata,
    Column("organisation_id", Text, primary_key=True), Column("policy_id", Text, primary_key=True),
    Column("version", Text, primary_key=True), Column("record", Text, nullable=False))

credit_cases = Table(
    "credit_cases", metadata,
    Column("organisation_id", Text, primary_key=True), Column("case_id", Text, primary_key=True),
    Column("company", Text), Column("period", Text), Column("currency", Text), Column("latest_report_id", Text),
    Column("created_at", Float, nullable=False), Column("updated_at", Float, nullable=False))

documents = Table(
    "documents", metadata,
    Column("organisation_id", Text, primary_key=True), Column("sha256", Text, primary_key=True),
    Column("document_id", Text, nullable=False), Column("case_id", Text), Column("period", Text),
    Column("unit_header", Text), Column("currency", Text), Column("page_count", Integer, nullable=False),
    Column("content", Text, nullable=False), Column("trusted", Boolean, nullable=False, server_default=text("false")),
    Column("created_at", Float, nullable=False))

document_chunks = Table(
    "document_chunks", metadata,
    Column("organisation_id", Text, primary_key=True), Column("sha256", Text, primary_key=True),
    Column("chunk_no", Integer, primary_key=True), Column("document_id", Text, nullable=False),
    Column("case_id", Text), Column("period", Text), Column("page", Integer, nullable=False),
    Column("content", Text, nullable=False), Column("tsv", TSVECTOR, Computed("to_tsvector('english', content)", persisted=True)),
    Column("embedding", Vector(384)), Column("embedding_model", Text),
    ForeignKeyConstraint(["organisation_id", "sha256"], ["documents.organisation_id", "documents.sha256"], ondelete="CASCADE")
)

agent_executions = Table(
    "agent_executions", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id", ondelete="CASCADE"), primary_key=True),
    Column("agent", Text, primary_key=True), Column("position", Integer, nullable=False),
    Column("tool_calls", Integer, nullable=False), Column("outputs", JSONB, nullable=False))

tool_executions = Table(
    "tool_executions", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id", ondelete="CASCADE"), primary_key=True),
    Column("execution_id", Text, primary_key=True), Column("organisation_id", Text),
    Column("calling_agent", Text, nullable=False), Column("tool_id", Text, nullable=False),
    Column("tool_version", Text), Column("status", Text, nullable=False), Column("error", Text),
    Column("started_at", TIMESTAMP(timezone=True)), Column("completed_at", TIMESTAMP(timezone=True)),
    Column("duration_ms", Float), Column("attempt", Integer, nullable=False, server_default="1"), Column("retry_of", Text),
    Column("inputs", JSONB), Column("outputs", JSONB), Column("record_sha256", Text, nullable=False))

claims = Table(
    "claims", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id", ondelete="CASCADE"), primary_key=True),
    Column("claim_id", Text, primary_key=True), Column("field", Text, nullable=False), Column("period", Text),
    Column("value", Numeric), Column("currency", Text), Column("document_id", Text), Column("page", Integer),
    Column("excerpt", Text))

calculations = Table(
    "calculations", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id", ondelete="CASCADE"), primary_key=True),
    Column("calc_id", Text, primary_key=True), Column("metric", Text, nullable=False), Column("formula_id", Text),
    Column("result", Numeric), Column("unit", Text), Column("tool_execution_id", Text), Column("inputs", JSONB))

reviews = Table(
    "reviews", metadata,
    Column("review_id", BigInteger, primary_key=True), Column("report_id", Text, ForeignKey("reports.report_id", ondelete="CASCADE"), nullable=False),
    Column("organisation_id", Text), Column("kind", Text, nullable=False), Column("reviewer", Text, nullable=False),
    Column("reviewer_id", Text), Column("prepared_by", Text), Column("authenticated", Boolean, nullable=False),
    Column("record", JSONB, nullable=False), Column("at", Float, nullable=False),
    UniqueConstraint("report_id", "kind"))

audit_events = Table(
    "audit_events", metadata,
    Column("event_id", BigInteger, primary_key=True), Column("organisation_id", Text), Column("report_id", Text),
    Column("case_id", Text), Column("type", Text, nullable=False), Column("actor", Text), Column("detail", Text),
    Column("at", Float, nullable=False))

workflow_runs = Table(
    "workflow_runs", metadata,
    Column("run_key", Text, primary_key=True), Column("organisation_id", Text), Column("case_id", Text),
    Column("status", Text, nullable=False), Column("cancel_requested", Boolean, nullable=False, server_default=text("false")),
    Column("cancel_reason", Text), Column("lease_owner", Text), Column("lease_until", Float),
    Column("last_stage", Text), Column("error", Text), Column("inputs_sha256", Text, nullable=False),
    Column("created_at", Float, nullable=False), Column("updated_at", Float, nullable=False))

workflow_stage_outputs = Table(
    "workflow_stage_outputs", metadata,
    Column("run_key", Text, ForeignKey("workflow_runs.run_key", ondelete="CASCADE"), primary_key=True),
    Column("stage", Text, primary_key=True), Column("position", Integer, nullable=False),
    Column("summary", Text, nullable=False), Column("snapshot", Text, nullable=False),
    Column("llm_calls", Integer, nullable=False), Column("tool_records", Integer, nullable=False),
    Column("completed_at", Float, nullable=False))

creditguard_schema_version = Table(
    "creditguard_schema_version", metadata,
    Column("version", Text, primary_key=True), Column("applied_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")))


# Indexes defined by the PostgreSQL migrations.
Index("reports_org_created", reports.c.organisation_id, reports.c.created.desc())
Index("reports_org_state", reports.c.organisation_id, reports.c.state)
Index("reports_org_case", reports.c.organisation_id, reports.c.case_id, reports.c.version)

Index("commentary_report", report_commentary.c.report_id, report_commentary.c.at, report_commentary.c.id)

Index("documents_org_case", documents.c.organisation_id, documents.c.case_id)

Index("chunks_tsv", document_chunks.c.tsv, postgresql_using="gin")

Index(
    "chunks_trgm", document_chunks.c.content,
    postgresql_using="gin",
    postgresql_ops={"content": "gin_trgm_ops"},
)

Index(
    "chunks_filter", document_chunks.c.organisation_id,
    document_chunks.c.case_id, document_chunks.c.document_id,
    document_chunks.c.period,
)

Index(
    "chunks_embedding_hnsw", document_chunks.c.embedding,
    postgresql_using="hnsw",
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

Index("tools_org_tool", tool_executions.c.organisation_id, tool_executions.c.tool_id, tool_executions.c.status)

Index("calculations_metric", calculations.c.metric)

Index("audit_org_at", audit_events.c.organisation_id, audit_events.c.at)
Index("audit_report", audit_events.c.report_id)

Index("workflow_runs_org", workflow_runs.c.organisation_id, workflow_runs.c.status)


# Business constraints defined by revision 0001_core.
reports.append_constraint(CheckConstraint("version >= 1"))
reports.append_constraint(CheckConstraint("released IN (0, 1)"))

reports.append_constraint(CheckConstraint(
    "state IN ('DRAFT', 'AWAITING_VALIDATION', 'VALIDATING', "
    "'VALIDATION_FAILED', 'VALIDATION_INCONCLUSIVE', "
    "'VALIDATION_UNAVAILABLE', 'VALIDATED', "
    "'AWAITING_HUMAN_REVIEW', 'REVIEWED', 'RELEASED', "
    "'SUPERSEDED', 'ARCHIVED', 'STANDALONE_REVIEW', "
    "'STANDALONE_APPROVED')"
))

reports.append_constraint(CheckConstraint(
    "released = 0 OR state IN ('RELEASED', 'SUPERSEDED', 'ARCHIVED')",
    name="released_means_released",
))

report_commentary.append_constraint(CheckConstraint(
    "kind IN ('comment', 'correction', 'information_request')"
))

documents.append_constraint(CheckConstraint("length(sha256) = 64"))

tool_executions.append_constraint(CheckConstraint(
    "status IN ('succeeded', 'failed', 'blocked')"
))

tool_executions.append_constraint(CheckConstraint(
    "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at"
))

reviews.append_constraint(CheckConstraint(
    "kind IN ('standalone_approval', 'release')"
))

reviews.append_constraint(CheckConstraint(
    "reviewer_id IS NULL OR prepared_by IS NULL OR reviewer_id <> prepared_by"
))

workflow_runs.append_constraint(CheckConstraint(
    "status IN ('running', 'completed', 'failed', 'cancelled')"
))


# Persistent public portfolio admission and model request accounting.
portfolio_executions = Table(
    "portfolio_executions", metadata,
    Column("thread_id", Text, primary_key=True),
    Column("utc_day", Text, nullable=False),
    Column("started_at", Float, nullable=False),
    Column("finished_at", Float),
    Column("llm_attempts", Integer, nullable=False, server_default="0"),
    CheckConstraint("llm_attempts >= 0"),
    CheckConstraint("finished_at IS NULL OR finished_at >= started_at"),
)

Index("portfolio_executions_day", portfolio_executions.c.utc_day)
