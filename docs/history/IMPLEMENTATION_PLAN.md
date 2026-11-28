# Phase 2 implementation plan

Follows the mandatory sequence in the Phase 2 specification (section 31). Each priority is completed and
verified before the next starts. Status is updated as work lands.

## Priority 0: critical defects (this environment: can be completed and verified)

| Step | Fix | Status |
| --- | --- | --- |
| 6.2 | Conservative reconciliation in `enforcement.py`: overall status, findings, response schema, mandatory coverage, gaps, hash, unknown statuses. BLOCK anywhere means escalate | Done |
| 6.1 | Canonical claims: edited text is parsed back into claims (never reusing stale ones); mandatory sections enforced; unlabelled figures and decision language rejected; the package always carries the exact text being released | Done |
| 6.3 | Typed `FinancialValue` (Pydantic) with currency and scale per value; currency propagated through extraction, state, report, package; mixed currencies blocked unless an approved FX rate with provenance exists; missing currency never defaults to EUR | Done |
| 6.4 | Trusted policy registry (organisation, version, approval, effective dates, hash, history; separation of duties for approval). Uploaded documents are never policies | Done |
| 6.5 | Report lifecycle state machine with compare-and-swap transitions in SQLite transactions; released and superseded versions immutable; edits create a new draft version | Done |
| 6.6 | Field- and period-aware grounding in the extraction tool and the mock; structured evidence with the source excerpt | Done |

## Priority 1 onwards: blocked here, needs package installation

LangChain, LangGraph (StateGraph, checkpointing, interrupts), FastAPI, SQLAlchemy/Alembic/PostgreSQL,
Next.js and the rest of section 7 cannot be installed in this environment (no pip or npm index access).
The spec forbids substituting them, so this work is not started here.

Reproducible route:

1. Allow package installs in the Claude network settings (a new chat picks this up), or work in an environment
   with network access (Colab, local machine, CI runner).
2. `pip install langchain langgraph langgraph-checkpoint-postgres langchain-openai langchain-anthropic fastapi
   "uvicorn[standard]" sqlalchemy alembic "psycopg[binary]" httpx pymupdf langsmith pytest-asyncio`, pinned
   after checking the current official docs, and recorded in a lockfile.
3. Migrate in this order: LangChain tool wrappers over the existing registry (the guard stays the only
   execution path), LangGraph `StateGraph` with the same node ids, a Postgres checkpointer, and interrupts for
   human review; then FastAPI keeping the current routes; then SQLAlchemy models and Alembic migrations from
   the current SQLite schema.

Live LLM tests need an API key. Real UAAS integration needs access to the UAAS repository and a running
endpoint (spec section 11). Neither is available here.
