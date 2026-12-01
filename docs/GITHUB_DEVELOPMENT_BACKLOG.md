# CreditGuard AI — GitHub development backlog (from v0.9.0)

This is the authoritative list of open work after the v0.9.0 baseline. Each item records whether it is held
up by the **environment** (the v0.9.0 build environment had no package registry, no Docker daemon and no LLM
keys) or by an **implementation defect**. Environmental blockers are not defects: the code exists and has been
checked as far as the environment allowed, but has never executed against the real framework.

Status values:
- `implemented, not executed`: code written and statically checked, framework never run
- `configured, not executed`: configuration in place, needs credentials or infrastructure
- `open`: work not started
- `deferred by design`: intentionally out of scope until a later milestone

Priorities:
- **P0:** blocks v1.0
- **P1:** needed for a credible pilot
- **P2:** improvement

No item here involves UAAS validation. UAAS remains deferred by design (`VALIDATOR_MODE=not_performed`).


## GitHub verification update - 2026-12-01

CI runs #11 and #12 passed all nine jobs at commit `9ab0004`.
The integrated stack executed successfully with the deterministic
offline provider and synthetic data.

Current evidence:
[GitHub M0 acceptance results](evidence/github-m0/ACCEPTANCE_RESULTS.md).

The descriptions below preserve the original v0.9.0 baseline
context. Updated implementation statuses reflect subsequent
GitHub verification.

A passed test suite does not establish production readiness.
Live standalone underwriting has passed. Full recovery assurance
and remaining security requirements are still outstanding.

M0 is accepted on main (PR #1, commit `71632aa`, CI #17).
LLM-01 is accepted on main (PR #2, commit `0a9ff6b`, CI #24).
LLM-02 passed live workflow #4 at commit `6a3ef0f`; repository
finalization and merge remain pending.
M1 remains open. UAAS validation remains deferred by design.

Evidence: [LLM-02 acceptance results](evidence/llm-02/ACCEPTANCE_RESULTS.md).

The next delivery objective is a restricted synthetic-data public
portfolio demonstration, not production banking deployment.

## Milestones

| Milestone | Meaning | Items |
| --- | --- | --- |
| M0: CI green on GitHub | lockfiles committed; every CI job runs | ENV-01, ENV-02, ENV-03 |
| M1: v1.0 | integrated stack executed; one live LLM underwriting run recorded | LG-01, LG-02, API-01, DB-01, VEC-01, WEB-01, DOCK-01, LLM-01, LLM-02 |
| M2: pilot hardening | live quality evidence, removal of legacy paths | LLM-03, LG-03, WEB-02, WEB-03, OPS-01, SEC-01 |
| Later | independent validation | UAAS-01 |

## Summary

| ID | Priority | Title | Blocker type | Status |
| --- | --- | --- | --- | --- |
| ENV-01 | P0 | Generate and commit hashed lockfiles | environmental | accepted on main |
| ENV-02 | P0 | First CI run on GitHub | environmental | accepted on main |
| ENV-03 | P1 | Dependency audit (pip-audit, npm audit) | environmental | audit gates passed |
| LG-01 | P0 | Execute the LangGraph case workflow | environmental | executed; acceptance tests passed |
| LG-02 | P0 | Execute LangGraph PostgreSQL checkpoints | environmental | executed; recovery assurance pending |
| LG-03 | P2 | Remove the legacy in-process graph | dependent on LG-01 | open |
| API-01 | P0 | Execute the FastAPI application | environmental | integrated execution passed |
| DB-01 | P0 | Execute SQLAlchemy models and Alembic migrations with psycopg | environmental | PostgreSQL and Alembic checks passed |
| VEC-01 | P0 | Execute pgvector semantic retrieval | environmental | pgvector regression passed |
| LLM-01 | P0 | Verify gpt-6.2-sol compatibility (OpenAI primary) | live acceptance | accepted on main |
| LLM-02 | P0 | First live LLM underwriting run with recorded evidence | repository finalization | technical acceptance passed; merge pending |
| LLM-03 | P1 | Live run with the Anthropic alternative; quality comparison | environmental (no key) | configured, not executed |
| LLM-04 | P2 | Retire the direct HTTP providers | dependent on LLM-02, LLM-03 | open |
| WEB-01 | P0 | `npm ci` and `next build` for the Next.js frontend | environmental | verified |
| WEB-02 | P1 | Vitest component tests and real Playwright against `next start` | environmental | verified for current test coverage |
| WEB-03 | P2 | Retire the legacy React UI | dependent on WEB-01, WEB-02 | open |
| DOCK-01 | P0 | Build and run the Docker Compose stack | environmental | integrated offline smoke passed |
| OPS-01 | P1 | LangSmith tracing with a real project | environmental (no key) | configured, not executed |
| SEC-01 | P1 | Storage encryption, document store outside the database, egress policy | open work | open |
| SEC-02 | P2 | Rotate the demo signing key on every deployment; forbid AUTH_MODE=demo outside development | open work | open |
| DOC-01 | P2 | OCR for scanned PDFs | open work | open |
| UAAS-01 | — | Independent validation by UAAS (Interface B, real validator) | deferred by design | deferred by design |

Defects found and fixed during the v0.9.0 static review are listed in `docs/SECURITY_AND_CLEANUP_REPORT.md`.
Known limitations and outstanding verification requirements are recorded in the GitHub M0 acceptance evidence.

---

## Environment and CI

### ENV-01: Generate and commit hashed lockfiles
- **Priority:** P0
- **Description:** CI installs only from hash-pinned lockfiles. The `locked` job fails until they exist.
  `scripts/lock.sh` writes them. The `lockfiles` CI job also produces them as a downloadable artifact.
- **Affected files:** `requirements.lock`, `requirements-langgraph.lock`, `web/package-lock.json`,
  `frontend/package-lock.json`, `scripts/lock.sh`
- **Dependencies:** registry access (PyPI, npm)
- **Implementation status:** verified on development branch
- **Acceptance criteria:**
  - all four files are committed
  - `pip install --require-hashes -r requirements-langgraph.lock` succeeds on Python 3.12
  - `npm ci` succeeds in `web/` and `frontend/`
- **Verification:**
  ```sh
  sh scripts/lock.sh
  python -m venv .venv && . .venv/bin/activate && pip install --require-hashes -r requirements-langgraph.lock
  (cd web && npm ci) && (cd frontend && npm ci)
  ```

### ENV-02: First CI run on GitHub
- **Priority:** P0
- **Description:** `.github/workflows/ci.yml` defines these jobs:
  - `locked`, `lockfiles`, `lint-and-scan`
  - `backend-sqlite`, `backend-postgres`, `langgraph`
  - `browser`, `web`, `docker`

  None has run on GitHub. Expect the first run to surface defects in framework-dependent code (LangGraph,
  FastAPI, SQLAlchemy, Next.js). Each defect found is recorded and fixed as a new backlog item.
- **Affected files:** `.github/workflows/ci.yml`
- **Dependencies:** ENV-01
- **Implementation status:** accepted on main; CI #17 passed
- **Acceptance criteria:**
  - every job passes on `main`
  - no skip in a job that sets `CREDITGUARD_REQUIRE_*`
- **Verification:** the Actions tab, and `gh run list --workflow ci`

### ENV-03: Dependency audit
- **Priority:** P1
- **Description:** `pip-audit` and `npm audit --audit-level=high` are defined in `lint-and-scan` and have never run.
- **Affected files:** `.github/workflows/ci.yml`, the lockfiles
- **Dependencies:** ENV-01
- **Implementation status:** audit gates passed
- **Acceptance criteria:** there are no high or critical advisories, or each one is documented with a mitigation.
- **Verification:** `pip-audit -r requirements-langgraph.lock && (cd web && npm audit --audit-level=high)`

## Orchestration

### LG-01: Execute the LangGraph case workflow
- **Priority:** P0
- **Description:** `creditguard/orchestration/` implements the StateGraph, the human-review interrupt,
  cancellation, recovery and SSE streaming. The tests are in `tests/lg_workflow` (2 modules) and
  `tests/acceptance` (3 BLOCKED cases). All of them skip here because `langgraph` cannot be installed.
- **Affected files:** `creditguard/orchestration/*.py`, `creditguard/api_cases.py`, `tests/lg_workflow/`,
  `tests/acceptance/test_standalone_acceptance.py`
- **Dependencies:** ENV-01
- **Implementation status:** executed; acceptance tests passed
- **Acceptance criteria:**
  - `tests/lg_workflow` and `tests/acceptance` pass with `CREDITGUARD_REQUIRE_LANGGRAPH=1` (no skips)
  - the v2 org-scope rules (`tests/security/test_case_workflow_org_scope.py`) still hold against the real workflow
- **Verification:**
  ```sh
  pip install --require-hashes -r requirements-langgraph.lock
  CREDITGUARD_REQUIRE_LANGGRAPH=1 python -m pytest -q -rs tests/lg_workflow tests/acceptance
  ```

### LG-02: Execute LangGraph PostgreSQL checkpoints
- **Priority:** P0
- **Description:** `CHECKPOINTER=postgres` uses `langgraph-checkpoint-postgres`. Recovery after a restart must
  resume from the last checkpoint without repeating stages, model calls or tool executions.
- **Affected files:** `creditguard/orchestration/checkpointing.py`, `tests/lg_workflow/`
- **Dependencies:** LG-01, a PostgreSQL server
- **Implementation status:** executed; recovery assurance pending
- **Acceptance criteria:**
  - the PostgreSQL checkpoint tests pass with `CREDITGUARD_REQUIRE_POSTGRES=1`
  - a kill-and-resume test shows no repeated stage
- **Verification:**
  ```sh
  CHECKPOINT_DATABASE_URL=postgresql://... CREDITGUARD_REQUIRE_POSTGRES=1 \
    python -m pytest -q -rs tests/lg_workflow
  ```

### LG-03: Remove the legacy in-process graph
- **Priority:** P2
- **Description:** `creditguard/graph.py` exists so that the application runs without LangGraph. Remove it once
  LG-01 passes in CI, and make `ORCHESTRATOR=langgraph` the only path.
- **Affected files:** `creditguard/graph.py`, `creditguard/config.py`, `creditguard/workflow.py`, tests using
  `ORCHESTRATOR=legacy`
- **Dependencies:** LG-01, LG-02
- **Implementation status:** open
- **Acceptance criteria:**
  - no reference to the legacy graph remains
  - the full suite passes
- **Verification:** `grep -rn "graph.py\|ORCHESTRATOR=legacy" creditguard tests` and `make test`

## API and persistence

### API-01: Execute the FastAPI application
- **Priority:** P0
- **Description:** `creditguard/api/fastapi_app.py` mounts the Starlette app and adds the typed v2 routes and
  OpenAPI. Its schemas, security, use cases, errors and SSE modules are tested without FastAPI. The FastAPI
  wiring itself has not run.
- **Affected files:** `creditguard/api/fastapi_app.py`, `tests/unit/test_api_layer.py`
- **Dependencies:** ENV-01
- **Implementation status:** integrated execution passed
- **Acceptance criteria:**
  - `uvicorn --factory creditguard.api.fastapi_app:create_app` serves `/openapi.json`, `/api/v2/me` and
    `/api/v2/assessments`
  - the API-layer tests run against the real FastAPI TestClient
- **Verification:**
  ```sh
  python -m pytest -q -rs tests/unit/test_api_layer.py
  uvicorn --factory creditguard.api.fastapi_app:create_app --port 8000 & curl -s localhost:8000/openapi.json | head
  ```

### DB-01: Execute SQLAlchemy models and Alembic migrations with psycopg
- **Priority:** P0
- **Description:** The business persistence is tested on a real PostgreSQL 16 server through the SQL migrations
  and a test-only wire client (`tests/support/pgwire.py`). The following have not run:
  - the SQLAlchemy models (`creditguard/persistence/models.py`)
  - the engine (`engine.py`)
  - Alembic (`migrations/`)
  - psycopg
- **Affected files:** `creditguard/persistence/models.py`, `creditguard/persistence/engine.py`, `migrations/`,
  `alembic.ini`, `tests/postgres/`
- **Dependencies:** ENV-01, a PostgreSQL server
- **Implementation status:** PostgreSQL and Alembic checks passed
- **Acceptance criteria:**
  - `alembic upgrade head` on an empty database produces the same schema as `sql/0001_core.sql`; the
    models-versus-catalogue test passes
  - the full suite passes with `PG_TEST_URL` using psycopg
- **Verification:**
  ```sh
  DATABASE_URL=postgresql://... alembic upgrade head
  PG_TEST_URL=postgresql://... CREDITGUARD_REQUIRE_POSTGRES=1 CREDITGUARD_TEST_BACKEND=postgres python -m pytest -q -rs tests
  ```

### VEC-01: Execute pgvector semantic retrieval
- **Priority:** P0
- **Description:** `sql/0002_pgvector.sql` and the `<=>` cosine path in `persistence/retrieval.py` need the
  pgvector extension. Here the Python cosine fallback is tested and the pgvector test is BLOCKED.
- **Affected files:** `creditguard/persistence/retrieval.py`, `creditguard/persistence/sql/0002_pgvector.sql`,
  `tests/postgres/test_business_persistence.py`
- **Dependencies:** a `pgvector/pgvector:pg16` server
- **Implementation status:** pgvector regression passed
- **Acceptance criteria:**
  - the pgvector test passes (no BLOCKED skip)
  - hybrid retrieval returns the expected chunk for the Atlas queries
- **Verification:**
  ```sh
  docker run -d -e POSTGRES_PASSWORD=$(openssl rand -hex 16) -p 5432:5432 pgvector/pgvector:pg16
  PG_TEST_URL=postgresql://postgres:<password>@localhost:5432/postgres CREDITGUARD_REQUIRE_POSTGRES=1 \
    python -m pytest -q -rs tests/postgres
  ```

## Live LLM

### LLM-01: Verify gpt-6.2-sol compatibility (OpenAI primary)
- **Priority:** P0
- **Description:** OpenAI is the primary provider (`LLM_PROVIDER=langchain_openai`, default model
  `gpt-6.2-sol`). OpenAI's model documentation lists `gpt-6.2-sol` with Chat Completions, function calling and
  structured outputs, as a reasoning model. CreditGuard omits `temperature` for it and uses
  `max_completion_tokens` on the direct path. Live Responses API inference, strict structured output and tool calling have been verified.
- **Affected files:** `creditguard/config.py`, `creditguard/llm.py`, `creditguard/lc_models.py`,
  `tests/live/test_live_llm.py`, `.env.example`
- **Dependencies:** ENV-01, an `OPENAI_API_KEY` with access to the model
- **Implementation status:** accepted on main
- **Acceptance criteria:**
  - `tests/live/test_live_llm.py` passes for `langchain_openai`
  - the recorded evidence shows `llm_provider=langchain_openai`, `llm_model=gpt-6.2-sol`, real token usage and
    `execution_mode` live
  - if the model is unavailable or incompatible, `LLM_MODEL` is changed and the reason recorded here
- **Verification:**
  ```sh
  LIVE_LLM=1 LIVE_LLM_PROVIDERS=langchain_openai OPENAI_API_KEY=... python -m pytest -q -rs tests/live/test_live_llm.py
  ls docs/evidence/live-llm/
  ```

Evidence: [LLM-01 verification results](evidence/llm-01/VERIFICATION_RESULTS.md).

### LLM-02: First live LLM underwriting run with recorded evidence
- **Priority:** P0 (required for v1.0)
- **Description:** One complete underwriting run on the integrated stack, executed by a live model, with the
  evidence export committed after review. This is the gate for labelling a release v1.0.
- **Affected files:** `tests/live/test_standalone_live.py`, `docs/evidence/live-standalone/`
- **Dependencies:** LLM-01, LG-01, LG-02, API-01, DB-01, DOCK-01
- **Implementation status:** live technical acceptance passed; merge pending
- **Acceptance criteria:**
  - `tests/live/test_standalone_live.py` passes
  - the evidence export lists the real provider, model ID, token usage, tool executions and any errors
    unaltered
  - the report remains "not independently validated"
- **Verification:**
  ```sh
  LIVE_LLM=1 LLM_PROVIDER=langchain_openai LLM_MODEL=gpt-6.2-sol OPENAI_API_KEY=... \
    DATABASE_URL=postgresql://... CHECKPOINT_DATABASE_URL=postgresql://... \
    python -m pytest -q -rs tests/live/test_standalone_live.py
  ```

Evidence: [LLM-02 acceptance results](evidence/llm-02/ACCEPTANCE_RESULTS.md).

### LLM-03: Live run with the Anthropic alternative; quality comparison
- **Priority:** P1
- **Description:**
  - Run the eight synthetic scenarios with both providers.
  - Record extraction accuracy against the Atlas ground truth, refused figures, tool-loop behaviour, latency
    and cost.
- **Affected files:** `scripts/run_evaluation.py`, `docs/EVALUATION.md`
- **Dependencies:** LLM-02, `ANTHROPIC_API_KEY`
- **Implementation status:** configured, not executed
- **Acceptance criteria:** a results table for both providers is committed, with the actual figures measured.
- **Verification:** `LLM_PROVIDER=langchain_anthropic ... python scripts/run_evaluation.py`

### LLM-04: Retire the direct HTTP providers
- **Priority:** P2
- **Description:** Remove the `anthropic` and `openai_compatible` HTTP providers once the LangChain providers
  have passed live tests. They are kept for now as a second, independently tested wire path.
- **Affected files:** `creditguard/llm.py`, `creditguard/config.py`, `tests/test_model_agents.py`
- **Dependencies:** LLM-02, LLM-03
- **Implementation status:** open
- **Acceptance criteria:**
  - a single live provider path remains
  - the full suite passes
- **Verification:** `make test`

## Frontend

### WEB-01: `npm ci` and `next build` for the Next.js frontend
- **Priority:** P0
- **Description:** `web/` has been checked against local stand-ins as follows:
  - type-checked with stubs
  - bundled with esbuild
  - Tailwind compiled
  - rendered through a harness

  It has never been installed or built with Next.js.
- **Affected files:** `web/**`
- **Dependencies:** ENV-01
- **Implementation status:** verified
- **Acceptance criteria:**
  - `npm ci && npm run typecheck && npm run build` succeeds in `web/` with the real `@types/*`
- **Verification:** `cd web && npm ci && npm run typecheck && npm run build`

### WEB-02: Vitest component tests and real Playwright against `next start`
- **Priority:** P1
- **Description:** The Vitest suites and the Playwright specs in `web/tests` are written but have not run.
- **Affected files:** `web/tests/**`, `web/vitest.config.ts`, `web/playwright.config.ts`
- **Dependencies:** WEB-01, a running backend
- **Implementation status:** verified for current test coverage
- **Acceptance criteria:** `npm test` and `npx playwright test` pass against `next start` and the real backend.
- **Verification:** `cd web && npm test && BACKEND_URL=http://localhost:8000 npm start & WEB_URL=http://localhost:3000 npx playwright test`

### WEB-03: Retire the legacy React UI
- **Priority:** P2
- **Description:** `frontend/` and `creditguard/static/app/` are the working UI. Remove them only once the
  following hold:
  - WEB-01 and WEB-02 pass
  - the Next.js UI covers every legacy workspace
- **Affected files:** `frontend/`, `creditguard/static/app/`, `creditguard/app.py` (the `/app` mount),
  `tests/e2e/test_browser.py`, `tests/e2e/test_workspaces.py`, `tests/e2e/test_standalone_ui.py`
- **Dependencies:** WEB-01, WEB-02
- **Implementation status:** open; **do not start before the dependencies pass**
- **Acceptance criteria:**
  - every e2e scenario of the legacy suites has a Next.js equivalent that passes
  - the legacy code is removed in a single commit
- **Verification:** `cd web && npx playwright test`; `make test`

## Deployment and operations

### DOCK-01: Build and run the Docker Compose stack
- **Priority:** P0
- **Description:** `docker-compose.yml` defines the stack:
  - `pgvector/pgvector:pg16`
  - Alembic migrations
  - the FastAPI backend with LangGraph and PostgreSQL checkpoints
  - the Next.js frontend

  It is validated with `docker compose config` and has never been built. Credentials are required variables.
- **Affected files:** `Dockerfile`, `web/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` (`docker`
  job)
- **Dependencies:** ENV-01, WEB-01, a Docker daemon
- **Implementation status:** integrated offline smoke passed
- **Acceptance criteria:**
  - `docker compose up --build -d --wait` succeeds
  - the smoke underwriting run succeeds in langgraph mode
  - Playwright passes against `http://localhost:3000`
- **Verification:**
  ```sh
  cp .env.example .env   # set POSTGRES_PASSWORD, CREDITGUARD_UAAS_TOKEN; LLM_PROVIDER=deterministic for the offline smoke
  docker compose up --build -d --wait
  python scripts/smoke_underwriting.py --base http://localhost:8000 --mode langgraph
  ```

### OPS-01: LangSmith tracing with a real project
- **Priority:** P1
- **Description:** Tracing is observability only, never validation. It is configured through
  `LANGSMITH_TRACING` and has never sent a trace.
- **Affected files:** `creditguard/observability.py`, `creditguard/trace.py`
- **Dependencies:** LG-01, `LANGSMITH_API_KEY`
- **Implementation status:** configured, not executed
- **Acceptance criteria:**
  - one case run appears in LangSmith with correlation ids
  - no document text, financial values or secrets appear in trace metadata
- **Verification:** `LANGSMITH_TRACING=true LANGSMITH_API_KEY=... make dev`, then inspect the project

## Security

### SEC-01: Storage encryption, document store, egress policy
- **Priority:** P1
- **Description:**
  - Encryption at rest is delegated to volumes and the database.
  - Documents are held in the database.
  - Outbound network policy is not defined at deployment level.
- **Affected files:** `docs/DEPLOYMENT.md`, `docs/SECURITY.md`, deployment manifests (new)
- **Dependencies:** a target hosting environment
- **Implementation status:** open
- **Acceptance criteria:** a documented and tested configuration for the pilot environment.
- **Verification:** the deployment review checklist in `docs/DEPLOYMENT.md`

### SEC-02: Demo signing key and demo identity mode
- **Priority:** P2
- **Description:**
  - `AUTH_MODE=demo` creates a local signing key (mode 0600, git-ignored).
  - Production already refuses demo mode.
  - Add the same refusal for `APP_ENV=staging` on shared hosts, or document why staging may use it.
- **Affected files:** `creditguard/config.py`, `creditguard/security/identity.py`
- **Dependencies:** none
- **Implementation status:** open
- **Acceptance criteria:** a config test covers the chosen rule.
- **Verification:** `python -m pytest -q tests/security`

### DOC-01: OCR for scanned PDFs
- **Priority:** P2
- **Description:** Scanned PDFs without a text layer are currently refused with a reason.
- **Affected files:** `creditguard/ingest.py`
- **Dependencies:** an OCR engine dependency
- **Implementation status:** open
- **Acceptance criteria:**
  - a scanned synthetic statement is read
  - its figures carry page citations
- **Verification:** `python -m pytest -q tests/test_ingest.py`

## Deferred by design

### UAAS-01: Independent validation by UAAS
- **Priority:** after M2
- **Description:** The following are in place:
  - Interface A (`/uaas/invoke`)
  - Interface B adapter (`creditguard/validation/`)
  - the execution evidence export
  - provisional schemas (`uaas/schemas/`)

  CreditGuard keeps `VALIDATOR_MODE=not_performed`. No mock validation is to be added.
- **Affected files:** `creditguard/validation/`, `creditguard/interface_a.py`, `uaas/`,
  `docs/UAAS_INTEGRATION_READINESS.md`
- **Dependencies:** the UAAS contract and a UAAS deployment
- **Implementation status:** deferred by design
- **Acceptance criteria:** defined when UAAS publishes its contract.
- **Verification:** `REAL_UAAS=1 python -m pytest -q -rs tests/live/test_real_uaas.py` (later)
