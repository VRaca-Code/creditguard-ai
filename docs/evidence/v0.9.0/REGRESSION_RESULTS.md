# v0.9.0 regression results

These results were recorded in the v0.9.0 build environment on 2026-11-27, from the `release/v0.9.0-prep`
working tree. The raw outputs are in this folder and have not been edited.

## Environment

| Available | Not available |
| --- | --- |
| Python 3.13, Starlette, Pydantic 2 | PyPI and npm registry access (no package installs) |
| PostgreSQL 16 server binaries (private test cluster) | pgvector extension, psycopg, SQLAlchemy, Alembic |
| Node 22, TypeScript, esbuild, React 19, Tailwind 4 (preinstalled) | Next.js, Vitest, Playwright test runner for `web/` |
| Playwright Chromium (driven from Python) | Docker daemon |
| | LangGraph, LangChain, FastAPI |
| | OpenAI, Anthropic and LangSmith credentials |

## Backend test suite

| Run | Command | Result |
| --- | --- | --- |
| SQLite (all suites) | `python -m pytest -q -rs tests` | **534 passed, 10 skipped, 0 failed** (`pytest-sqlite.txt`) |
| PostgreSQL 16 (all suites except browser e2e) | `CREDITGUARD_TEST_BACKEND=postgres python -m pytest -q -rs tests --ignore=tests/e2e` | **513 passed, 10 skipped, 0 failed** (`pytest-postgres.txt`) |

### Skipped tests

Every skip states its reason in the output. None of them is counted as a pass.

| Count | Test | Reason | Backlog |
| --- | --- | --- | --- |
| 2 modules | `tests/lg_workflow/*` | `langgraph` not installed | LG-01, LG-02 |
| 3 | `tests/acceptance/test_standalone_acceptance.py` (LangGraph parts of A, E, F) | BLOCKED: LangGraph not installed | LG-01 |
| 1 | `tests/postgres/test_business_persistence.py` (pgvector) | BLOCKED: no pgvector extension | VEC-01 |
| 1 | `tests/live/test_live_llm.py` | `LIVE_LLM=1` not set (no key) | LLM-01 |
| 1 | `tests/live/test_standalone_live.py` | BLOCKED: no key, LangGraph, psycopg | LLM-02 |
| 1 | `tests/live/test_real_uaas.py` | UAAS deferred by design | UAAS-01 |
| 1 | `tests/live/test_full_stack_uaas.py` | UAAS deferred by design | UAAS-01 |

### Tests collected per area

| Area | Tests |
| --- | --- |
| regression | 185 |
| unit (includes 16 new LLM configuration tests) | 154 |
| security (includes 10 new v2 organisation-scope tests) | 31 |
| Interface A, Interface B, ingest, model agents, faults, API extras, tool guard, system manifest | 112 |
| browser e2e (legacy React UI and Next.js harness, Chromium) | 21 |
| acceptance | 15 |
| postgres | 11 |
| concurrency | 9 |

The new tests are in `tests/unit/test_llm_configuration.py` and `tests/security/test_case_workflow_org_scope.py`.
A mutation check showed the org-scope tests catch the defect: with the organisation rule disabled, 6 of the 10
fail.

## Frontend checks

These checks are recorded in `web-checks.txt`.

| Check | Result |
| --- | --- |
| `web/`: TypeScript, `tsc -p tsconfig.local.json --noEmit` (local type stubs, not real `@types/*`) | 0 errors |
| `web/`: Tailwind 4 compile of `app/globals.css` | compiled; all checked utilities generated |
| `web/`: library unit tests (`node --test`) | 6 passed, 0 failed |
| `web/`: harness build, all pages bundled with UI libraries replaced by test shims | built |
| `web/`: pages rendered in Chromium against the real backend (`tests/e2e/test_next_pages_harness.py`) | passed (in the SQLite run) |
| `frontend/` (legacy): esbuild rebuild of `src/main.tsx` | byte-identical to the committed `creditguard/static/app/app.js` |

**Not run:**
- `npm ci`
- `next build`
- Vitest
- the Playwright suite against `next start`

These need registry access (backlog WEB-01, WEB-02).

## Other checks

| Check | Result |
| --- | --- |
| `docker compose config -q` with `POSTGRES_PASSWORD` and `CREDITGUARD_UAAS_TOKEN` set | valid |
| `docker compose config -q` without them | refused, as intended (no default credentials) |
| CI workflow YAML parse (`ci.yml`, `live.yml`) | valid |
| Secret scan of tracked files (see `docs/SECURITY_AND_CLEANUP_REPORT.md`) | no real credential found |

## What these results do not show

- **LangGraph, LangChain, FastAPI wiring, SQLAlchemy, Alembic, psycopg, pgvector, Next.js, Docker:** not executed.
- **Live LLM execution:** none. The new configuration tests check configuration and request construction only;
  no provider was called, and no live evidence exists.
- **Independent validation:** not performed (deferred by design).
