# CreditGuard AI: final engineering completion report

> v0.9.0: this report records the final engineering phase. For the current baseline see `CHANGELOG.md`,
> `docs/evidence/v0.9.0/REGRESSION_RESULTS.md`, `docs/SECURITY_AND_CLEANUP_REPORT.md` and
> `docs/GITHUB_DEVELOPMENT_BACKLOG.md`.

27 Nov 2026. Branch `final/engineering-completion`, merged into `main`. The previous report is
`docs/history/STANDALONE_DELIVERY_REPORT.md`.

BUILD THE AGENT FIRST. INDEPENDENTLY VALIDATE IT LATER.

**Independent validation: Not performed.** UAAS validation is DEFERRED BY DESIGN. `VALIDATOR_MODE=not_performed`
is the default everywhere: code, Docker Compose and CI. No report is labelled independently validated.

**This is not a production financial approval.** The standalone application is **not complete** under the
definition of done in the specification. Several mandatory items could not be executed in this build environment;
sections 1 and 4 list them exactly.

Status words: **VERIFIED** means executed here, with the evidence named. **IMPLEMENTED BUT UNVERIFIED** means the
code is written but could not run here. **PARTIALLY IMPLEMENTED**, **NOT IMPLEMENTED**, **BLOCKED** and
**DEFERRED BY DESIGN** are used as the specification defines them.

## 1. Environment verification (specification section 2, checked before implementation)

| Capability | Result | Exact restriction |
| --- | --- | --- |
| Install Python packages from PyPI | **BLOCKED** | `pip install fastapi` and `langgraph`: "No matching distribution found"; `pypi.org` does not resolve. Package installs are switched off for this account's network |
| Install npm packages | **BLOCKED** | `registry.npmjs.org` does not resolve; npm reports a network error |
| Run Node.js and TypeScript | Available | Node 22.23.5, TypeScript 6.0.3, esbuild. React 19.2, Tailwind 4.3, pdf.js 6.2, clsx, cva and tailwind-merge are preinstalled |
| Run Docker and Docker Compose | **BLOCKED** | Compose CLI v5.7.1 is present (it validates files); there is no Docker daemon (`/var/run/docker.sock` is missing) |
| Run PostgreSQL | **Available (server)**; driver BLOCKED | PostgreSQL 16.15 server binaries and `pg_trgm` are installed. No psycopg, SQLAlchemy, Alembic or pgvector, and none can be installed |
| Install and run Playwright Chromium | Available | Chromium 158 |
| Connect to a live LLM | **BLOCKED** | `api.anthropic.com` is reachable (answers 401), but no `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` is configured |
| LangSmith | **BLOCKED** | No credentials |

You asked for the work to be done anyway and checked as far as possible. This report separates what ran from
what did not.

## 2. How each piece was checked here

- **A real PostgreSQL 16 server, started for the tests.** Its SQL is sent through a small test-only client,
  because psycopg cannot be installed. The client is `tests/support/pgwire.py`; product code never imports it.
  - The entire existing backend suite (487 tests) runs on PostgreSQL with `CREDITGUARD_TEST_BACKEND=postgres`.
  - Separate PostgreSQL tests use real separate processes, including one killed with SIGKILL mid-transaction.
- **Durable workflow: real process kills.** A subprocess is SIGKILLed after a stage commits, then a new process
  resumes it. This runs on SQLite and on PostgreSQL.
- **FastAPI.** The routes are thin wrappers over plain Python and Pydantic modules (schemas, security, use cases,
  errors, SSE), which are unit-tested. The FastAPI wiring itself could not be imported. A static test checks that
  every FastAPI route declares an authentication dependency.
- **Next.js frontend.** Seven checks ran:
  1. a TypeScript 6 type-check, using local declaration shims for the packages that cannot be installed
  2. esbuild bundled all 18 pages and layouts
  3. the real Tailwind 4 compiler built the theme
  4. Node tests of the client logic
  5. a Chromium harness rendering the real page components against the real backend
  6. the harness swaps in small stand-ins for Next.js routing, TanStack Query, React Flow, Recharts, lucide and
     Radix (`web/tests/harness/shims/README.md`)
  7. the real Next.js Playwright suite (`web/tests/e2e/standalone.spec.ts`) is written for CI
- **Docker.** `docker compose config` validates the stack. Nothing was run.

## 3. Defects found by these checks, and fixed

1. LangGraph runs dropped `organisation_id` and `prepared_by`. Reports created through the workflow had no
   organisation scope, and separation of duties could not apply to them. Both are now passed through the graph
   state, the v2 routes and `record_version`.
2. The Starlette v2 review route ignored the signed-in identity and the not-validated acknowledgement. It now
   takes the identity only from the verified token, and requires the acknowledgement.
3. Durable snapshots sorted dictionary keys, so a restored run would iterate its data in a different order. The
   codec now keeps insertion order.
4. PostgreSQL rows iterated column names where `sqlite3.Row` iterates values. Fixed.
5. A connection leak in the PostgreSQL test harness exhausted the server's connections.
6. The new `me` use case read a field that does not exist (`auth`; it is `method`).
7. The frontend's topology converter treated `agent_nodes` (an object) as a list, which crashed Agent execution.
8. The Underwriting page used scenario fields that do not exist (`name`; they are `scenario_id` and `title`), so
   the case picker was blank.
9. A released report could not be archived or superseded under a too-strict database constraint.
10. Evidence keyword search missed relevant chunks, because every query term had to match.

## 4. Status matrix (definition of done, specification section 14)

| Item | Status | Evidence or blocker |
| --- | --- | --- |
| LangChain has actually executed | **BLOCKED** | Not installable. The provider integration (`lc_models.py`) now passes run name, tags and correlation metadata to every model call (checked statically) |
| LangGraph has actually executed | **BLOCKED** | Not installable. Graph, interrupts, durable checkpoints and the standalone route are written. Acceptance A, E and F (LangGraph parts) report BLOCKED here and are required in CI |
| A live LLM underwriting run has completed | **BLOCKED** | No key. `tests/live/test_standalone_live.py` is written (LangChain, LangGraph, live model, PostgreSQL, FastAPI, interrupt review, exports, evidence; no mock validator) and lists each blocker when it skips |
| FastAPI implemented and tested | **PARTIALLY IMPLEMENTED** | Implemented: typed models, dependency injection, authentication, RBAC, OpenAPI, threadpool execution, structured errors, SSE, `/uaas/invoke` preserved via the mounted app. The layer underneath is VERIFIED (`tests/unit/test_api_layer.py`, 6 tests on both databases). The FastAPI wiring is unverified |
| PostgreSQL business persistence implemented and tested | **VERIFIED** (the SQL, on PostgreSQL 16); SQLAlchemy and psycopg wiring IMPLEMENTED BUT UNVERIFIED | Schema and migrations; all business records normalised (cases, documents, chunks, agent executions, tool records, claims, calculations, reviews, audit events, workflow state). Full suite on PostgreSQL: 487 passed. PostgreSQL tests: 10 passed (see below). Alembic revisions run the same verified SQL |
| pgvector retrieval implemented and tested | **IMPLEMENTED BUT UNVERIFIED** (pgvector part) | Migration 0002, the HNSW index and the `<=>` query are written; the extension is not installed here (test BLOCKED). Keyword (full-text plus trigram) and metadata-filtered retrieval are VERIFIED on PostgreSQL; semantic retrieval is VERIFIED on the Python cosine path. Each response states which methods ran |
| Next.js frontend implemented and browser-tested | **PARTIALLY IMPLEMENTED** | All 13 workspaces plus report detail and sign-in, on real backend data, using App Router, Tailwind, shadcn-style UI, React Flow, Recharts, TanStack Query, PDF.js and lucide. Type-checked, bundled, Tailwind compiled, logic tests pass, and 8 Chromium tests against the real backend pass through the harness. `next build` and the real Next.js and library behaviour are unverified |
| Workflow streaming visible in the frontend | **PARTIALLY IMPLEMENTED** | Browser-side VERIFIED: fetch-based SSE, parser, shared live-run store, node states only on events, using a labelled scripted source in the exact backend frame format. The LangGraph stream itself is BLOCKED |
| Durable recovery and cancellation verified | **VERIFIED** (stage level); LangGraph checkpoint recovery BLOCKED | SIGKILL-and-resume on SQLite and PostgreSQL: every stage ran once, with identical output, model-call count and tool executions. Durable cancel, leases, stage idempotency under a race, input-conflict refusal: 8 tests |
| Report and evidence exports work | **VERIFIED** | 20-section PDF and JSON, evidence export; smoke test 12/12 against a running server |
| Docker deployment executed | **BLOCKED** | No daemon. `Dockerfile` (FastAPI, hash-locked), `web/Dockerfile` (Next.js standalone) and `docker-compose.yml` (pgvector, migrate, api, web) validate with `docker compose config` |
| Dependency lockfiles committed | **BLOCKED** | No package index. `scripts/lock.sh` produces them; the CI `locked` job fails until they are committed, and the Dockerfile refuses to build without them |
| Applicable mandatory tests pass | **VERIFIED** for everything runnable here | SQLite: 508 passed, 0 failed, 10 skipped. PostgreSQL: 487 passed, 0 failed, 10 skipped. Each skip has its reason (section 5) |
| Observability (LangSmith, logs, OpenTelemetry) | **VERIFIED** (correlation and redaction); LangSmith BLOCKED | Shared case, run, thread, version and stage ids reach model-call config, span attributes and logs, with secrets redacted (4 tests). LangSmith is enabled only by its own variables and is labelled not a validator |
| UAAS integration and independent validation | **DEFERRED BY DESIGN** | `VALIDATOR_MODE=not_performed`; Interface A `/uaas/invoke` preserved; readiness steps in `docs/UAAS_INTEGRATION_READINESS.md` |
| Production readiness | **NOT IMPLEMENTED** (external) | Security review, model validation and the regulatory process are required. This is not a production financial approval |

**The PostgreSQL-specific tests** (`tests/postgres`, all against a real server):
- migrations apply once and are recorded
- an unmigrated database is refused
- every business record is persisted
- database constraints hold without the service: no release of a standalone report, no unknown state, no
  self-approval, no unknown note kind
- organisation isolation, including retrieval
- six separate processes race to approve one report and exactly one succeeds
- a process killed mid-transaction leaves nothing behind and releases the write lock
- keyword and metadata retrieval work
- semantic retrieval reports honestly that pgvector is missing
- the SQLAlchemy models match the migrated catalogue

## 5. Test results

| Category | SQLite | PostgreSQL 16 |
| --- | --- | --- |
| Unit, incl. durable workflow (8), API layer (6), observability (4), web fixture (1) | 138 | 138 |
| Regression, all phases | 185 | 185 |
| Backend and contracts, incl. Interface A and B | 112 | 112 |
| Security | 21 | 21 |
| Concurrency | 9 | 9 |
| Standalone acceptance A–H | 12 passed, 3 BLOCKED (LangGraph) | 12 passed, 3 BLOCKED |
| PostgreSQL-specific | 10 passed, 1 BLOCKED (pgvector) | same |
| Browser: existing React UI (13) and Next.js pages through the harness (8) | 21 | not run (browser tests use SQLite servers) |
| LangGraph workflow modules | 2 modules BLOCKED | same |
| Live (LLM, UAAS, full stack, standalone live) | 4 BLOCKED or opt-in | same |
| **Total** | **508 passed, 0 failed, 10 skipped** | **487 passed, 0 failed, 10 skipped** |

Also run:
- frontend checks (`docs/evidence/final-engineering/frontend-checks.txt`): type-check 0 errors, 18 of 18 entry
  points bundled, Tailwind compiled, 6 of 6 Node tests
- smoke underwriting against a running server: 12 of 12 (`docs/evidence/smoke-underwriting-direct-local.json`)

Adjustments to existing tests, each documented in its file:
- the replay-recovery test now pins `durable_workflow=False`, because durable restore is the new default
- the test settings helper can target PostgreSQL

No assertion was weakened.

## 6. What remains, and the exact commands

Run these where PyPI, npm, Docker and a model key are available (or let CI run them):

```bash
sh scripts/lock.sh && git add requirements*.lock web/package-lock.json frontend/package-lock.json
pip install --require-hashes -r requirements-langgraph.lock
CREDITGUARD_REQUIRE_LANGGRAPH=1 python -m pytest -q -rs tests/lg_workflow tests/acceptance
PG_TEST_URL=postgresql://cg:cg@localhost:5432/postgres CREDITGUARD_TEST_BACKEND=postgres CREDITGUARD_REQUIRE_POSTGRES=1 \
  python -m pytest -q -rs tests --ignore=tests/e2e --ignore=tests/live      # pgvector image: includes semantic retrieval
(cd web && npm ci && npm run typecheck && npm test && npm run test:lib && npm run build)
docker compose up --build -d --wait && python scripts/smoke_underwriting.py --mode langgraph
(cd web && WEB_URL=http://localhost:3000 npx playwright test)
LIVE_LLM=1 LLM_PROVIDER=langchain_anthropic LLM_MODEL=<model id> ANTHROPIC_API_KEY=... \
  DATABASE_URL=postgresql://... CHECKPOINT_DATABASE_URL=postgresql://... python -m pytest -q -rs tests/live/test_standalone_live.py
```

Expect fixes on first execution of the framework code: FastAPI, SQLAlchemy and psycopg wiring, LangGraph, the
real Next.js build and the libraries' behaviour. That code has been checked as described in section 2, but it has
never run.

## 7. Demonstration (specification section 13)

| Step | Where | Status here |
| --- | --- | --- |
| 1. Sign in | `/sign-in` (demo identity) | VERIFIED (harness) |
| 2–3. Create the Atlas case and upload documents | Underwriting; `/api/v1/documents/extract` | VERIFIED (smoke test: real PDF and text; harness: scenario picker) |
| 4. Real LangGraph workflow with a live LLM | Underwriting, then Agent execution (SSE) | BLOCKED (LangGraph, key); stream consumption VERIFIED with a scripted source |
| 5–6. Agent execution, tool calls and results | Agent execution | VERIFIED (recorded execution, harness) |
| 7. Source evidence | Documents (citations, evidence search) | VERIFIED |
| 8. Deterministic calculations | Financial analysis | VERIFIED |
| 9. Stress tests | Stress testing | VERIFIED |
| 10. Authenticated human review | Human review (standalone approval; interrupt resume when LangGraph runs) | VERIFIED (standalone approval); interrupt BLOCKED |
| 11. PDF and JSON reports | Reports, then report detail | VERIFIED (API and harness); the PDF.js view is unverified in the harness |
| 12. Execution evidence package | Execution evidence | VERIFIED |

"Independent validation: Not performed." is shown in the header band of every page, and on the Independent
validation page, the reports and the exports.

Screenshots: `docs/screenshots/nextjs/` shows the real Next.js page components, rendered through the harness against
the real backend. The graph and charts are not shown there, because they are stand-ins in the harness.
`docs/screenshots/react-legacy/` shows the existing React UI.

Not production ready. CreditGuard makes no lending decision; reports are non-binding decision support for a human
underwriter, and have not been independently validated.
