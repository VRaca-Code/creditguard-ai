"""SQLAlchemy Core models of the business schema (sql/0001_core.sql and sql/0002_pgvector.sql).

The migrations are the source of truth for the DDL. These ``Table`` objects describe the same schema for SQLAlchemy
queries and for ``alembic check``. ``tests/postgres/test_models_match_schema.py`` parses this file and compares
every table and column with the live PostgreSQL catalogue after migration, so the two cannot drift silently.

IMPLEMENTED BUT UNVERIFIED as importable SQLAlchemy code in the build environment (SQLAlchemy not installable);
the table and column names are verified against PostgreSQL 16.
"""
from __future__ import annotations

from sqlalchemy import (BigInteger, Boolean, Column, Float, ForeignKey, Integer, MetaData, Numeric, Table, Text,
                        UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, TSVECTOR

metadata = MetaData()

organisations = Table("organisations", metadata,
                      Column("organisation_id", Text, primary_key=True), Column("name", Text, nullable=False),
                      Column("created_at", TIMESTAMP(timezone=True), nullable=False))

reports = Table(
    "reports", metadata,
    Column("report_id", Text, primary_key=True), Column("case_id", Text), Column("run_id", Text),
    Column("version", Integer), Column("created", Float), Column("text", Text), Column("package", Text),
    Column("validation", Text), Column("request_sha256", Text), Column("verified_sha256", Text),
    Column("decision", Text), Column("superseded_by", Text, ForeignKey("reports.report_id")),
    Column("review", Text), Column("released", Integer, nullable=False), Column("events", Text),
    Column("state", Text), Column("state_history", Text), Column("parent_id", Text, ForeignKey("reports.report_id")),
    Column("base_package", Text), Column("remediation", Text), Column("organisation_id", Text),
    Column("prepared_by", Text), Column("usage", Text), Column("standalone_review", Text),
    UniqueConstraint("run_id", "version", name="one_version_per_run"))

report_commentary = Table(
    "report_commentary", metadata,
    Column("id", BigInteger, primary_key=True), Column("report_id", Text, ForeignKey("reports.report_id")),
    Column("author", Text, nullable=False), Column("authenticated", Integer, nullable=False),
    Column("text", Text, nullable=False), Column("at", Float, nullable=False), Column("kind", Text, nullable=False))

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
    Column("content", Text, nullable=False), Column("trusted", Boolean, nullable=False),
    Column("created_at", Float, nullable=False))

document_chunks = Table(
    "document_chunks", metadata,
    Column("organisation_id", Text, primary_key=True), Column("sha256", Text, primary_key=True),
    Column("chunk_no", Integer, primary_key=True), Column("document_id", Text, nullable=False),
    Column("case_id", Text), Column("period", Text), Column("page", Integer, nullable=False),
    Column("content", Text, nullable=False), Column("tsv", TSVECTOR),
    # added by revision 0002 (pgvector): Column("embedding", Vector(384)), Column("embedding_model", Text)
)

agent_executions = Table(
    "agent_executions", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id"), primary_key=True),
    Column("agent", Text, primary_key=True), Column("position", Integer, nullable=False),
    Column("tool_calls", Integer, nullable=False), Column("outputs", JSONB, nullable=False))

tool_executions = Table(
    "tool_executions", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id"), primary_key=True),
    Column("execution_id", Text, primary_key=True), Column("organisation_id", Text),
    Column("calling_agent", Text, nullable=False), Column("tool_id", Text, nullable=False),
    Column("tool_version", Text), Column("status", Text, nullable=False), Column("error", Text),
    Column("started_at", TIMESTAMP(timezone=True)), Column("completed_at", TIMESTAMP(timezone=True)),
    Column("duration_ms", Float), Column("attempt", Integer, nullable=False), Column("retry_of", Text),
    Column("inputs", JSONB), Column("outputs", JSONB), Column("record_sha256", Text, nullable=False))

claims = Table(
    "claims", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id"), primary_key=True),
    Column("claim_id", Text, primary_key=True), Column("field", Text, nullable=False), Column("period", Text),
    Column("value", Numeric), Column("currency", Text), Column("document_id", Text), Column("page", Integer),
    Column("excerpt", Text))

calculations = Table(
    "calculations", metadata,
    Column("report_id", Text, ForeignKey("reports.report_id"), primary_key=True),
    Column("calc_id", Text, primary_key=True), Column("metric", Text, nullable=False), Column("formula_id", Text),
    Column("result", Numeric), Column("unit", Text), Column("tool_execution_id", Text), Column("inputs", JSONB))

reviews = Table(
    "reviews", metadata,
    Column("review_id", BigInteger, primary_key=True), Column("report_id", Text, ForeignKey("reports.report_id")),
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
    Column("status", Text, nullable=False), Column("cancel_requested", Boolean, nullable=False),
    Column("cancel_reason", Text), Column("lease_owner", Text), Column("lease_until", Float),
    Column("last_stage", Text), Column("error", Text), Column("inputs_sha256", Text, nullable=False),
    Column("created_at", Float, nullable=False), Column("updated_at", Float, nullable=False))

workflow_stage_outputs = Table(
    "workflow_stage_outputs", metadata,
    Column("run_key", Text, ForeignKey("workflow_runs.run_key"), primary_key=True),
    Column("stage", Text, primary_key=True), Column("position", Integer, nullable=False),
    Column("summary", Text, nullable=False), Column("snapshot", Text, nullable=False),
    Column("llm_calls", Integer, nullable=False), Column("tool_records", Integer, nullable=False),
    Column("completed_at", Float, nullable=False))

creditguard_schema_version = Table(
    "creditguard_schema_version", metadata,
    Column("version", Text, primary_key=True), Column("applied_at", TIMESTAMP(timezone=True), nullable=False))
