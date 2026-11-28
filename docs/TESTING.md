# Testing

```
make test        # python -m pytest -q -rs tests --ignore=tests/live
make test-all    # plus the opt-in live suites (they report BLOCKED without keys and UAAS)
make acceptance  # standalone acceptance A-H (no UAAS anywhere)
```

`-rs` lists every skip with its reason. A skip is never counted as a pass.

**Latest recorded run (v0.9.0):** `docs/evidence/v0.9.0/REGRESSION_RESULTS.md`.
- SQLite: 534 passed, 10 skipped, 0 failed.
- PostgreSQL 16: 513 passed, 10 skipped, 0 failed (browser e2e excluded).
- Every skip is an environmental blocker (LangGraph, pgvector, live keys) or UAAS, which is deferred by design.

Earlier runs are in `docs/evidence/final-engineering/` and `docs/evidence/history/`.

**LLM configuration tests** (`tests/unit/test_llm_configuration.py`) check the following:
- OpenAI is the primary provider and `gpt-6.2-sol` the default model.
- Anthropic is the alternative.
- Deterministic is the code default.
- A live provider without its key refuses to start.
- Reasoning-model requests omit `temperature`.
- Provider errors are redacted.

They make no provider call.

| Suite | Path | Needs |
| --- | --- | --- |
| **Standalone acceptance A–H** (full underwriting, Atlas ground truth, provenance, tool capture, recovery, authenticated review, no-UAAS operation, evidence export) | `tests/acceptance` | base; the LangGraph parts of A, E and F need `requirements-langgraph.txt` and report `BLOCKED:` otherwise (fail in CI) |
| **PostgreSQL** (real server; whole suite with `CREDITGUARD_TEST_BACKEND=postgres`, plus `tests/postgres`: multi-process approval race, kill mid-transaction, constraints, retrieval, models vs catalogue) | `tests/postgres` | a PostgreSQL server: `PG_TEST_URL` (with psycopg), or local server binaries (a private cluster is started; the test-only client `tests/support/pgwire.py` is used if psycopg is missing). `CREDITGUARD_REQUIRE_POSTGRES=1` turns a skip into a failure |
| **Durable workflow** (SIGKILL after a stage, resume in a new process, no repeated stage, model call or tool execution; cancellation, leases, races) | `tests/unit/test_durable_workflow.py` | base (also on PostgreSQL) |
| **API layer behind FastAPI** (schemas, auth and RBAC, use cases, error mapping, SSE; static route checks) | `tests/unit/test_api_layer.py` | base |
| **Next.js pages in Chromium** through the harness (real pages, client and backend; stand-ins for Next.js and UI libraries) | `tests/e2e/test_next_pages_harness.py` | node, React (preinstalled or `web/node_modules`), Playwright |
| **Next.js frontend**: type-check, Vitest components, `node:test` logic, build, real Playwright | `web/` (`npm run typecheck`, `npm test`, `npm run test:lib`, `npm run build`, `npx playwright test`) | npm packages |
| **Live standalone acceptance** (LangChain, LangGraph, live model, PostgreSQL, FastAPI, interrupt review, exports, evidence; no UAAS, no mock) | `tests/live/test_standalone_live.py` | `LIVE_LLM=1`, provider key, `LLM_MODEL`, PostgreSQL URLs, LangGraph |
| Backend and contracts (Interface A/B, faults, guard, ingest, API) | `tests/test_*.py` | base install |
| Regressions (Phases 2, 2.1, 2.2 and final) | `tests/regression` | base |
| Unit (finance engine, synthetic data, lifecycle, manifest, policy, stages, evaluation) | `tests/unit` | base |
| Concurrency | `tests/concurrency` | base |
| Security (identity, RBAC, organisation isolation including the v2 case routes) | `tests/security` | base |
| Browser end-to-end (standalone default and mock mode) | `tests/e2e` | Playwright and Chromium (CI sets `CREDITGUARD_REQUIRE_E2E=1`: no silent skips) |
| LangGraph and LangChain | `tests/lg_workflow` | `requirements-langgraph.txt` (CI sets `CREDITGUARD_REQUIRE_LANGGRAPH=1`) |
| PostgreSQL checkpoints | inside `tests/lg_workflow` | `CHECKPOINT_DATABASE_URL` (CI sets `CREDITGUARD_REQUIRE_POSTGRES=1`) |
| Live LLM | `tests/live/test_live_llm.py` | `LIVE_LLM=1` and a key |
| Real UAAS | `tests/live/test_real_uaas.py` | `REAL_UAAS=1`, URL, token, versions |
| Combined live acceptance A–G (with UAAS, deferred) | `tests/live/test_full_stack_uaas.py` | all of the above, `FULL_STACK=1` |

How these suites are built:
- **Thread exceptions:** `pytest.ini` turns unhandled thread exceptions into failures.
- **Browser tests:** they start a real server process and drive Chromium.
- **Assertions:** they compare screens with what the API returned for the same records, never with hard-coded
  numbers.
- **Not implemented:** frontend unit tests (Vitest, React Testing Library), because npm is unavailable.

Tests that exercise the validated lifecycle set `VALIDATOR_MODE=mock` (or `validator_mode="mock"` in
`tests/conftest.py`) explicitly. The application default is `not_performed`. The standalone suites
(`tests/acceptance`, `tests/unit/test_standalone_lifecycle.py`, `tests/e2e/test_standalone_ui.py`) use that default.
