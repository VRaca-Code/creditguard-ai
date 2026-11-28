# CreditGuard AI: final delivery report

27 Nov 2026. Repository `main` (branch `final/verified-increment`, merged). Everything marked VERIFIED was executed
in the environment described in section 1, with the evidence named.

## 1. Execution environment (verified at the start of this phase)

| Capability | Status |
| --- | --- |
| Git | available |
| Python 3.13.18 | available |
| Installed, usable packages | Starlette 1.7.0, Pydantic 2.13.5, PyJWT 2.15.0, cryptography 50.0.1, reportlab, pdfplumber, python-docx, openpyxl, pandas, Playwright 1.63.0 with Chromium |
| Python package installation (PyPI) | **unavailable** (`No matching distribution found for fastapi`) |
| npm package installation | **unavailable** (registry error) |
| Docker / Docker Compose | **unavailable** (no daemon socket) |
| PostgreSQL | server binaries present; **no Python driver** can be installed |
| OpenAI / Anthropic API key | **not configured** |
| UAAS service URL, credentials, version | **not configured**; no UAAS repository or OpenAPI specification available |
| LangSmith credentials | **not configured** |
| Enterprise identity provider | none; the local OIDC-compatible demo issuer is used |

Every item that depends on an unavailable capability is reported **BLOCKED** below, with the exact steps to
unblock it in section 7. Nothing was substituted for LangChain, LangGraph, FastAPI, PostgreSQL or UAAS.

## 2. Executive summary

**Completed and verified in this phase**
- Enterprise identity: OIDC-compatible RS256 bearer tokens (`iss`, `aud`, `exp`, `nbf`, `kid`, algorithm allow-list,
  SSRF-safe JWKS), six roles, a server-side permission matrix, a local demo issuer, and production that refuses
  to start without `AUTH_MODE=oidc`.
- Organisation isolation: other organisations' reports read as absent, on every route.
- Separation of duties: the preparer cannot approve their own assessment, and a policy registrar cannot approve
  their own policy.
- Reviewer identity comes only from the verified token. A name in the request body is ignored.
- Request controls: correlation ids, JSON access logs, CSP and security headers, request size limits, rate
  limiting, Prometheus metrics, `/health`, `/ready`.
- New APIs: dashboard, audit trail, JSON and PDF export, permissioned raw validator response, evaluations,
  configurable stress tests, validator status, workflow topology, `/me`, pagination and filtering.
- Enterprise frontend: a sidebar shell with all 13 sections, demo sign-in, and light and dark themes. Every
  section works on live API data:
  - an overview with charts
  - case management
  - a document evidence viewer with line highlighting
  - agent execution with node status from the recorded trace, plus live LangGraph streaming when installed
  - the independent validation workspace: mock/UAAS banner, CreditGuard vs validator identity, coverage,
    side-by-side claims and calculations, tool execution inspector, remediation history, raw response
  - financial analysis, editable stress testing, the review queue, evaluations, audit and settings
- A controlled unauthorised-tool fault (scenario D), blocked by the guard before execution.
- XLSX ingestion: each sheet is a page; cached values only (formulas never evaluated). Tested against the ground
  truth of all ten synthetic financial models.
- UAAS requests carry `X-Correlation-ID` (run and version) and an `Idempotency-Key` (the payload hash).
- Labelled evaluation: 47 cases measured against the mock. Measured, and kept apart from real UAAS results.
- Combined live acceptance suite `tests/live/test_full_stack_uaas.py` (scenarios A–G). It reports **BLOCKED**
  without the real services.
- Makefile, seed script, `docker-compose.demo.yml`, a multi-stage non-root Dockerfile, CI lint and vulnerability
  scanning, and a full-stack live workflow.

**Completed in the earlier increment of this phase** (commit `81ab25c`, re-verified by this run)
- A financial engine with 17 versioned metrics and calculation records, debt schedules, projections, and
  configurable stress scenarios.
- Ten reconciling synthetic companies with ground truth.
- Genuine targeted remediation: findings become a typed context, and corrections run through the tool
  registry. Tested with persistent faults and a control that turns the corrector off.
- Defects D1 and D2 fixed (`docs/evidence/history/final-defects.txt`).

**Preserved:**
- all earlier tests
- the UAAS Interface A and B contracts
- agent, tool and scenario ids, and the event vocabulary
- the report integrity controls
- the release gate, which was not weakened

**Not done:**
- FastAPI, SQLAlchemy/Alembic, PostgreSQL business persistence, pgvector, Next.js/Tailwind/shadcn: blocked by
  package installation.
- Running LangGraph and LangChain: blocked by package installation.
- Live LLM, real UAAS, LangSmith: blocked by credentials and access.
- Docker: blocked (no daemon).

## 3. Actual test results (`docs/evidence/history/final-all-tests.txt`)

| Category | Passed | Failed | Skipped | Blocked |
| --- | --- | --- | --- | --- |
| Existing backend tests (`tests/test_*.py`, incl. Interface A/B, faults, guard, ingest) | 93 | 0 | 0 | 0 |
| New backend tests: XLSX ingestion against ground truth (`tests/test_ingest.py`) | 11 | 0 | 0 | 0 |
| New backend API tests (`tests/test_api_extra.py`) | 8 | 0 | 0 | 0 |
| Regression: Phase 2 and 2.1 | 48 | 0 | 0 | 0 |
| Regression: Phase 2.2 (tool behaviour, response schema) | 122 | 0 | 0 | 0 |
| Regression: final (remediation, D1/D2) | 15 | 0 | 0 | 0 |
| Unit (finance engine, synthetic data, lifecycle, manifest, policy, stages, evaluation, UAAS headers) | 112 | 0 | 0 | 0 |
| Concurrency (SQLite) | 9 | 0 | 0 | 0 |
| Security (identity, RBAC, isolation, separation of duties, request controls, access logs) | 21 | 0 | 0 | 0 |
| Browser end-to-end (Playwright + Chromium, against a running server) | 10 | 0 | 0 | 0 |
| Mock validation (inside Interface B and regression tests; the evaluation is section 4) | included above | 0 | 0 | 0 |
| LangChain tests (`tests/lg_workflow/test_agent_graph_and_langchain.py`) | 0 | 0 | 1 module | **BLOCKED**: not installed |
| LangGraph tests (`tests/lg_workflow/test_case_workflow.py`) | 0 | 0 | 1 module | **BLOCKED**: not installed |
| PostgreSQL tests (checkpointer test inside `test_case_workflow.py`) | 0 | 0 | 0 | **BLOCKED**: no driver or service |
| Frontend unit tests (Vitest, RTL) | 0 | 0 | 0 | **NOT IMPLEMENTED**: no npm |
| Live LLM (`tests/live/test_live_llm.py`) | 0 | 0 | 1 module | **BLOCKED**: no key |
| Real UAAS (`tests/live/test_real_uaas.py`) | 0 | 0 | 1 module | **BLOCKED**: no access |
| Combined live acceptance (`tests/live/test_full_stack_uaas.py`) | 0 | 0 | 1 module | **BLOCKED**: all of the above |
| Docker build and smoke test | 0 | 0 | 0 | **BLOCKED**: no daemon (CI job `docker` defined) |
| **Total executed** | **449** | **0** | **5 modules** | |

## 4. Integration evidence

- **Framework versions:** listed in section 1. LangChain, LangGraph, FastAPI and SQLAlchemy versions are not
  installed, so there is nothing to report.
- **Model identifiers:** none. No live model was called; every assessment ran with `execution_mode:
  deterministic`.
- **LangGraph execution:** none. The stage functions the LangGraph nodes call were executed without LangGraph:
  they produce exactly the legacy report and trace (`tests/unit/test_orchestration_stages.py`).
- **Validation identifiers:** mock only, for example `val_mock_4acb1bfd5e83`, always labelled "Mock validation,
  not UAAS". No UAAS validation id exists.
- **Checkpoint recovery:** not executed (needs LangGraph). SQLite report persistence across processes is
  exercised by the browser tests, which start a separate server process.
- **Frontend build:** esbuild bundle, 282.5 kB (`creditguard/static/app/app.js`). Screenshots of the running
  application are in `docs/screenshots/`, taken by Playwright from the actual server.
- **Docker:** none.
- **Evaluation (mock, `evaluation/results/mock-latest.json`):**
  - 47 labelled cases
  - precision 100%, recall 97.5%, F1 98.7%
  - 1 false negative (SA-08, an undisclosed cross-document conflict the mock does not check), 0 false positives
  - these are mock results, not UAAS

## 5. Final status matrix

| Component | Status | Evidence |
| --- | --- | --- |
| Underwriting prototype | VERIFIED | Executed assessments in tests and in the running server (`scripts/seed_demo.py`) |
| Synthetic financial documents | VERIFIED | Ten companies plus Atlas reconcile to ground truth (`tests/unit/test_synthetic_dataset.py`) |
| Financial engine | VERIFIED | 17 metrics, edge cases and stress scenarios (`tests/unit/test_finance_engine.py`) |
| LangChain | IMPLEMENTED BUT UNVERIFIED | `creditguard/lc_models.py`; the tests cannot install the package |
| LangGraph | IMPLEMENTED BUT UNVERIFIED | `creditguard/orchestration/`; stage logic verified without LangGraph |
| Live LLM | BLOCKED | No API key |
| Independent UAAS | BLOCKED | No URL, credentials or contract |
| Source accuracy validation | VERIFIED (mock only); real UAAS BLOCKED | Regression and evaluation SA-01 to SA-09 |
| Financial calculation validation | VERIFIED (mock only); real UAAS BLOCKED | Evaluation FC cases; DSCR 1.85 vs 1.25 shown in the UI |
| Agent tool behaviour validation | VERIFIED (mock only); real UAAS BLOCKED | Per-execution checks, unauthorised-tool fault |
| Validation coverage | VERIFIED | Mandatory manifest including every tool execution; missing findings hold the report |
| Remediation | VERIFIED (mock revalidation) | Persistent-fault tests with a corrector-off control |
| FastAPI | NOT IMPLEMENTED | BLOCKED by package installation. The API is Starlette (FastAPI is built on it) |
| PostgreSQL business persistence | NOT IMPLEMENTED | BLOCKED: no driver. SQLite with per-thread connections and serialised writers |
| PostgreSQL checkpoints | IMPLEMENTED BUT UNVERIFIED | `AsyncPostgresSaver` wiring and a CI job with a Postgres service |
| pgvector | NOT IMPLEMENTED | BLOCKED: no driver or extension. Retrieval is field-, period- and keyword-aware |
| Frontend | PARTIALLY IMPLEMENTED | All required workspaces built and browser-tested on React + esbuild; the Next.js/Tailwind/shadcn/React Flow/Recharts stack is BLOCKED by npm |
| Workflow streaming | IMPLEMENTED BUT UNVERIFIED | SSE API and frontend consumer; needs LangGraph |
| Financial dashboard | VERIFIED | Charts from report claims and calculations (browser tests) |
| UAAS dashboard | VERIFIED with mock data | Will show real findings once UAAS answers; "Validated by UAAS" only for a real, bound result |
| Human review | VERIFIED (v1 API, authenticated identity, separation of duties); LangGraph interrupt UNVERIFIED | Security and browser tests |
| Report release | VERIFIED | Release gate tests, concurrent release tests |
| Report versioning | VERIFIED | Lifecycle and concurrency tests |
| PDF and JSON exports | VERIFIED | `tests/test_api_extra.py` (PDF text extracted and checked) |
| Authentication | VERIFIED | `tests/security` (8 invalid-token cases) |
| Organisation isolation | VERIFIED | Cross-organisation API and browser tests |
| LangSmith | BLOCKED | No credentials; env-based tracing wired in `lc_models.py` / the workflow config |
| Evaluation | VERIFIED (mock); real UAAS BLOCKED | `evaluation/results/mock-latest.json` |
| Docker | BLOCKED | No daemon; Dockerfile, compose and CI job defined |
| CI/CD | IMPLEMENTED BUT UNVERIFIED | Workflows defined; not run (no repository push from here) |
| Documentation | VERIFIED against the code in this report | `docs/` |
| Production engineering controls | PARTIALLY IMPLEMENTED | See `docs/PRODUCTION_READINESS.md` |
| Institutional production approval | NOT IMPLEMENTED (external) | Security review, model validation, regulatory assessment, approval required |

## 6. Fixed defects in this phase

- **D1:** a bracketed accounting negative was not read.
- **D2:** a negative debt/EBITDA multiple passed a maximum.
- **Oversized-request handling:** a size-limit exception was swallowed by `except Exception` in body parsing,
  returning 400 instead of 413. Fixed by making it a `BaseException`, with a regression test.
- **Test adaptations, intent kept:** production fixtures use `AUTH_MODE=oidc` instead of reviewer tokens, and
  the unsupported-type test expects the new workbook error for `.xlsx`.
- **Readiness of the LangGraph detection:** a stray `tests/langgraph` folder made LangGraph look installed
  (namespace package). Fixed by renaming the folder and checking `langgraph.graph`.

## 7. Remaining blockers

| Blocker | Why required | Affects | Already implemented | Configure | Verify |
| --- | --- | --- | --- | --- | --- |
| PyPI access | installs LangGraph, LangChain, FastAPI, SQLAlchemy, Alembic, psycopg, pgvector | sections 9, 19, 20 | LangGraph and LangChain code, the Postgres checkpointer | allow package installs (or use CI) | `pip install -r requirements.txt -r requirements-langgraph.txt && CREDITGUARD_REQUIRE_LANGGRAPH=1 pytest -q -rs tests/lg_workflow` |
| npm access | Next.js, Tailwind, shadcn/ui, React Flow, Recharts, TanStack Query, PDF.js, Vitest, type-check, lockfile | section 22 | all workspaces in React | allow npm | `cd frontend && npm install && npm run typecheck && npm run build` |
| Docker daemon | compose deployment, Postgres/pgvector | section 29 | Dockerfile, both compose files, CI job | Docker Engine | `docker compose -f docker-compose.demo.yml up --build`, then `python scripts/seed_demo.py` |
| `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` | live model execution | section 15 | LangChain providers, live tests | export the key or add a repository secret | `LIVE_LLM=1 pytest -q -rs tests/live/test_live_llm.py` |
| UAAS URL, token, supported version, contract | independent validation | section 16 | the adapter, strict models, manifest, harness | `VALIDATOR_MODE=real UAAS_VALIDATE_URL=… UAAS_VALIDATE_TOKEN=… UAAS_SUPPORTED_VERSIONS=…` | `REAL_UAAS=1 pytest -q -rs tests/live/test_real_uaas.py`, then `python scripts/run_evaluation.py --real` |
| PostgreSQL connection | checkpoints and business persistence | sections 11, 20 | checkpointer | `CHECKPOINT_DATABASE_URL=postgresql://…` | the checkpointer test in `tests/lg_workflow` |
| `LANGSMITH_API_KEY` | trace verification | section 26 | env-based tracing | `LANGSMITH_TRACING=true LANGSMITH_API_KEY=…` | a run appears in the LangSmith project `creditguard` |
| Identity provider | production sign-in | section 21 | an OIDC verifier | `AUTH_MODE=oidc OIDC_ISSUER=… OIDC_AUDIENCE=… OIDC_JWKS_URL=…` | `pytest -q tests/security` plus sign-in with a provider token |
| All of the above | combined acceptance | section 27 | `tests/live/test_full_stack_uaas.py` | `FULL_STACK=1` plus all of the above | `pytest -q -rs tests/live/test_full_stack_uaas.py` (a BLOCKED result fails CI) |

## 8. Demonstration

```
make dev                                  # http://localhost:8000/app/ (demo sign-in), labelled mock validator
python scripts/seed_demo.py               # eight scenarios plus the three controlled faults
```

- The API is described in `docs/API.md`. There is no OpenAPI UI, because FastAPI is BLOCKED.
- The walkthrough is in `docs/DEMO_SCRIPT.md`, and the pre-flight list in `docs/DEMO_CHECKLIST.md`.
- The demonstration must be introduced as **mock validation, not UAAS**, and **deterministic, not a live model**,
  until the blockers above are cleared. The application labels both on every screen.

Not production ready. Tests passing do not establish production readiness. An independent security review,
financial model validation, the applicable regulatory assessment and institutional approval are required before
any real customer data is processed.
