# Database

## Current (VERIFIED): SQLite

`CREDITGUARD_DB_PATH` holds the tables below.

| Table | Holds |
| --- | --- |
| `reports` | one row per report version: report_id, case_id, run_id, version, text, package (JSON), validation (JSON, raw response kept), request and verified SHA-256, decision, state, state_history, parent_id, superseded_by, review, remediation, organisation_id, prepared_by, events |
| `report_commentary` | unvalidated reviewer commentary, kept apart from validated content |
| `credit_policies` | organisation, policy id, version, text, SHA-256, rules, status, effective dates, registrar, approver, history |

`creditguard/db.py`:
- **Connections:** one per thread, WAL mode.
- **Writes:** serialised `BEGIN IMMEDIATE` writers.
- **Reads:** snapshot reads.
- **State changes:** compare-and-swap transitions in one transaction.
- **Migration:** columns are added on startup (`service._migrate`), preserving existing rows.

**Backup:** `sqlite3 creditguard.sqlite3 ".backup 'backup.sqlite3'"`, safe while the server runs (WAL).
**Restore:** stop the server and replace the file.

## LangGraph checkpoints (IMPLEMENTED, UNVERIFIED)

`CHECKPOINTER=memory|sqlite|postgres`. PostgreSQL uses `AsyncPostgresSaver` with its own tables, created by
`setup()`.

## Target (NOT IMPLEMENTED; BLOCKED by package installation): PostgreSQL + SQLAlchemy + Alembic + pgvector

**Planned relational model**, one table per entity, each with `organisation_id`, foreign keys, and
`UNIQUE(run_id, version)` on report versions:
- organisations, users, roles
- companies, credit_cases, loan_applications
- documents, document_versions, document_chunks (with a `vector` embedding column), financial_values,
  source_evidence
- underwriting_runs, agent_executions, tool_executions, financial_calculations
- credit_policies
- validation_requests, validation_results, validation_findings, remediation_attempts
- human_reviews, reports, report_versions
- audit_events
- evaluation_runs, evaluation_results

**Steps:**
1. `pip install sqlalchemy alembic "psycopg[binary]" pgvector`
2. `alembic init migrations`
3. Write the models.
4. `alembic revision --autogenerate`
5. `alembic upgrade head` against `pgvector/pgvector:pg16`.
6. Port `tests/concurrency` to PostgreSQL, using `SELECT … FOR UPDATE` for the state transitions.
