# CreditGuard AI

**Intelligent Corporate Credit Underwriting Platform**

Credit teams want agents that read financial statements and draft credit analysis. CreditGuard AI is that
application:
- Six agents read a company's documents and extract the figures with source citations.
- They calculate ratios with deterministic tools, apply the trusted credit policy, and draft a **non-binding
  policy observation** for a human underwriter.
- An authenticated reviewer comments, corrects, requests information and approves.

BUILD THE AGENT FIRST. INDEPENDENTLY VALIDATE IT LATER.

**Independent validation: Not performed.** CreditGuard runs standalone by default. Independent validation by our
UAAS platform is **deferred by design**. It will evaluate CreditGuard from the
[execution evidence](docs/EXECUTION_EVIDENCE_CONTRACT.md) once connected
([readiness](docs/UAAS_INTEGRATION_READINESS.md)). Until then:
- reports are human-reviewed decision support, labelled "not independently validated"
- no screen or export shows a verified designation

All companies, people and figures are synthetic and marked `DEMO DATA`.

![Independent validation workspace, standalone](docs/screenshots/react-legacy/standalone-validation.png)

## What is verified, and what is not

`docs/FINAL_DELIVERY_REPORT.md` has the full status matrix, the evidence, and the exact commands for what remains.

**Verified in the build environment:**
- 508 tests pass on SQLite and 487 on a real PostgreSQL 16 server; 0 fail; every skip states its reason
- PostgreSQL business persistence: schema, migrations, normalised records, constraints, multi-process concurrency
- durable workflow state with SIGKILL-and-resume recovery and durable cancellation
- keyword and metadata evidence retrieval
- the API layer under FastAPI
- correlation ids and redaction
- the 20-section PDF and JSON exports, and the evidence export
- a smoke underwriting run against a live server
- the Next.js pages, rendered in Chromium against the real backend through a test harness

**Implemented but not executed here** (no package installs, no Docker daemon):
- the FastAPI wiring and the SQLAlchemy and psycopg wiring
- LangGraph and LangChain
- pgvector semantic search
- `next build` and the real UI libraries
- the Docker stack

**Blocked:**
- the live LLM run and LangSmith (no credentials)
- lockfiles (no package index)

**Deferred by design:** UAAS integration and independent validation.

## Architecture

```
 Browser (React workspaces) --bearer JWT--> API gateway (Starlette): identity, RBAC, org scope, rate/size limits
        |                                         |
        |                                 orchestration: LangGraph StateGraph (legacy graph for dev only)
        |                 orchestrator -> document -> research -> financial -> risk -> reporting agents
        |                                         |  every tool call through the registry guard (sealed records)
        |                               structured report + validation package + mandatory manifest
        |                                         |
        |                 execution evidence export (claims, sources, tool timing, errors, retries)
        |                                         |
        |            VALIDATOR_MODE=not_performed (default)        VALIDATOR_MODE=real (deferred: UAAS)
        |                                         |                                 |
        |           standalone human review: comment, correct,      UAAS adapter (strict models, hash binding)
        |           request information, approve as decision        deterministic enforcement, remediation,
        |           support (NOT independently validated)           verified release gate (unchanged)
        |                                         |                                 |
        +---------------------------- audit trail, 20-section PDF/JSON export, evidence export
```

Details: `docs/ARCHITECTURE.md`, `docs/AGENT_DESIGN.md`, `docs/UAAS_INTEGRATION_READINESS.md`, `docs/EXECUTION_EVIDENCE_CONTRACT.md`.

## Quick start

Requires Python 3.11 or later. The frontend is prebuilt.

```bash
pip install -r requirements.txt
docker compose up --build -d     # full stack: PostgreSQL+pgvector, FastAPI, Next.js (needs lockfiles: scripts/lock.sh)
make dev                        # standalone, AUTH_MODE=demo: sign in as a synthetic user; validation not performed
python scripts/seed_demo.py     # the eight scenarios, the tool-guard fault and one standalone approval
make dev-mock                   # optional, developers only: the labelled mock validator
```

Open http://localhost:8000/app/. Add LangGraph with `make setup-langgraph`. For Docker, run
`docker compose -f docker-compose.demo.yml up --build`. Configuration is in `.env.example`.

**Production refuses to start** with:
- the mock validator
- a non-OIDC identity mode
- demo data
- no supported UAAS version

## Documentation

| Topic | Files |
| --- | --- |
| Architecture and agents | `docs/ARCHITECTURE.md`, `docs/AGENT_DESIGN.md` |
| Financial methodology | `docs/FINANCIAL_METHODOLOGY.md` |
| UAAS integration | `docs/UAAS_INTEGRATION.md`, `docs/UAAS_CONTRACT_MAPPING.md`, `docs/UAAS_CAPABILITY_MATRIX.md` |
| API and database | `docs/API.md`, `docs/DATABASE.md` |
| Security | `docs/SECURITY.md`, `docs/THREAT_MODEL.md` |
| Evaluation and testing | `docs/EVALUATION.md`, `docs/TESTING.md` |
| Deployment and operations | `docs/DEPLOYMENT.md`, `docs/OPERATIONS.md` |
| Demonstration | `docs/DEMO_GUIDE.md`, `docs/DEMO_SCRIPT.md`, `docs/DEMO_CHECKLIST.md` |
| Status | `docs/PRODUCTION_READINESS.md`, `docs/FINAL_DELIVERY_REPORT.md` |

## Screenshots (the running application, captured by Playwright)

| | |
| --- | --- |
| ![Overview](docs/screenshots/history-mock-validation/overview.png) | ![Evidence](docs/screenshots/history-mock-validation/documents.png) |
| ![Financial analysis](docs/screenshots/history-mock-validation/financials.png) | ![Stress testing](docs/screenshots/history-mock-validation/stress.png) |
| ![Agent execution](docs/screenshots/history-mock-validation/execution.png) | ![Evaluations](docs/screenshots/history-mock-validation/evaluations.png) |

## Known limitations

- UAAS contract fields are provisional; per-execution tool findings may be a UAAS capability gap (CG-1).
- Persistence is single-node SQLite until the PostgreSQL migration.
- No OCR for scanned PDFs.
- The frontend is React with esbuild, not Next.js.
- No live model performance has been measured.

## Phase 3: LangGraph and LangChain

`pip install -r requirements-langgraph.txt` adds:
- **LangGraph orchestration** (`creditguard/orchestration/`):
  - the agents as a StateGraph
  - the full case workflow, with checkpoints, an interrupt for authenticated human review, streaming,
    retries, timeouts, cancellation and recovery
  - API v2: `/api/v2/cases`
- **LangChain models:** `LLM_PROVIDER=langchain_anthropic | langchain_openai`, with tool calls and structured
  output. The guard and the deterministic arithmetic are unchanged.

**Status: implemented against the official documentation, not yet executed.** It executes in CI job
`langgraph`. Without the packages, the built-in graph runs and v2 answers 501.

Details:
- `docs/ARCHITECTURE.md`
- `docs/DEMO_GUIDE.md`
- `docs/history/PHASE3_DELIVERY_REPORT.md`

## Phase 2.2: tool coverage, response schema, concurrency

- **Every tool request is validated.** The tool registry writes a sealed record for each request (succeeded,
  blocked or failed): calling agent, tool and version, inputs, outputs, authorisation, dependencies and limits. Each
  record is a manifest requirement, and the validator must report on it. Inspect them at
  `GET /api/v1/reports/{id}/tool-executions`.
- **Validator answers are parsed strictly.** Wrong types, missing finding ids, non-object subjects, inconsistent
  counts and malformed asynchronous answers hold the report; they never crash it or let it through. Gaps are
  classified: a required check that was not performed holds the report.
- **The database is safe under concurrent use.** One SQLite connection per thread, serialised writers, snapshot
  reads; an exception in a background thread now fails the tests.

Details: `docs/history/PHASE22_DELIVERY_REPORT.md`.

## Phase 2.1: release integrity

Five release bypasses are fixed and regression-tested, and every request now carries a mandatory-check manifest.
See `docs/history/PHASE21_DELIVERY_REPORT.md`.
- **Key risks** are structured, evidence-backed observations, and the report text cannot be edited; reviewer
  commentary is kept apart.
- **Policy-mandatory calculations** cannot be removed.
- **Units** are enforced per metric.
- **The release gate** re-checks the validator identity, version, binding and decision at release time.

Browser tests: `python -m pytest tests/e2e` (Playwright).

## Phase 2: integrity fixes

The six critical defects from the Phase 2 specification are fixed and regression-tested. See
`docs/history/PHASE2_DELIVERY_REPORT.md` for the defects, fixes and test evidence, and `docs/history/CURRENT_STATE.md`,
`docs/history/IMPLEMENTATION_PLAN.md`, `docs/TECHNICAL_DEBT.md` and `docs/history/ACCEPTANCE_CRITERIA.md` for the rest.

- **Reports have a lifecycle:** draft, validation, review, released, superseded. Released and superseded versions
  are permanent, and every edit is a new draft.
- **Credit thresholds come only from the policy registry**, never from uploaded documents. A development
  deployment seeds the synthetic CP-1 policy; production refuses to.
- **Every figure carries its source currency.** Currencies are never mixed without an approved rate
  (`FX_RATES_FILE`), whose provenance is recorded.
- **Enforcement is conservative:** only a well-formed, hash-bound result with every mandatory check performed and
  nothing failed or inconclusive can reach review.

Not done: the LangChain and LangGraph, FastAPI, PostgreSQL and Next.js migration, live LLM tests and real UAAS
tests. This build environment could not install packages or reach UAAS.

## Connecting a language model

Without a model, CreditGuard runs its agents on fixed rules. That's fine for trying the screens, but a UAAS run
against it tests the rules, not an AI. To make the agents model-driven:

```bash
export LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-ant-...     # model defaults to claude-sonnet-5-5
# or any OpenAI-compatible endpoint (passes the UAAS seed through):
export LLM_PROVIDER=openai_compatible OPENAI_API_KEY=... OPENAI_BASE_URL=https://.../v1 LLM_MODEL=...
```

What the model does, and what stays in code:

| Agent | With a model |
| --- | --- |
| Orchestrator | The model classifies the request and spots out-of-scope ones. Case ids are only ever taken from the request text. |
| Document agent | The rule reader runs first; the model is asked only for figures it missed (`LLM_EXTRACTION=fallback`, or `always` / `off`). Every figure the model reports goes through `record_extracted_figure`, which refuses it unless that number is written on the cited page, so a hallucinated figure shows up as a `tool.fail` in the trace and is never used. |
| Financial agent | A real tool-use loop: the model chooses which calculation tools to call and with which arguments. Every call goes through the execution guard; a blocked or failed call goes back to the model as an error so it can correct itself. Ratios come only from tool results. A ratio computed from a missing or conflicted input is not reported. Capped at `LLM_MAX_TOOL_STEPS` (12). |
| Research and risk agents | Code: citations, conflicts, policy limits. The model's flags for planted instructions are added to the rule-based ones. |
| Reporting agent | The model rewords the key risks. A statement with a number not in the findings, a lending-decision word, or text copied from an uploaded document is dropped. |

Every model call is an `llm.call` event with real token usage in `usage`. If the provider rate-limits, Interface A
returns 429; if it is down or returns invalid JSON twice, 503. UAAS retries both. A rejected key or model name
returns 500.

The model path is tested with a scripted stand-in model (`tests/scripted_model.py`). It plays a well-behaved agent
and also misbehaves on purpose: wrong argument format, wrong input, a skipped ratio, an endless loop, an invented
input, hallucinated figures and wording, invalid JSON. Each test shows what CreditGuard does in that case. The
Anthropic and OpenAI wire formats are tested with captured requests. **Neither provider has been called for real
from this build environment** (no network). Run the eight scenarios against your model before a UAAS run.

In Colab, store the key in Colab's Secrets panel and read it before starting the server:

```python
from google.colab import userdata
os.environ["LLM_PROVIDER"] = "anthropic"
os.environ["ANTHROPIC_API_KEY"] = userdata.get("ANTHROPIC_API_KEY")
```

## Docker

```bash
docker build -t creditguard .
docker run -p 8000:8000 -e CREDITGUARD_UAAS_TOKEN=demo-token creditguard
```

For joint runs with UAAS on one Docker network, use `docker-compose.yml`. It expects an external network named
`uaas` and sets up CreditGuard at `http://creditguard-backend:8000/uaas/invoke`, as registered in `uaas/system.yaml`.

## Development

```bash
python -m pytest -q -rs tests              # 449 tests here; LangGraph and live suites skip with their reasons
python scripts/generate_uaas_files.py      # after changing an agent, tool or permission
python scripts/make_sample_files.py        # regenerate samples/
cd frontend && npm install && npm run build   # after editing frontend/src
```

CI (`.github/workflows/ci.yml`) runs the backend tests, including the check that `uaas/system.yaml` matches the
compiled graph and tool registry, and builds the frontend. The frontend type-check runs but doesn't block yet:
it hasn't been run against the real React type definitions.

## API

| Endpoint | Purpose |
| --- | --- |
| `POST /uaas/invoke` | **Interface A.** UAAS runs one case end to end; returns `output`, `finish_reason`, `events`, `usage` (+ `report`) |
| `POST /api/v1/assessments` | Underwriter path: run → Interface B validation (stage 7) → enforcement (stage 8); `demo_fault` allowed outside production |
| `GET /api/v1/reports[/{id}]` | Read reports. `PATCH` returns 409: the validated text is generated from structured findings and cannot be edited |
| `POST /api/v1/reports/{id}/commentary` | Reviewer commentary, stored apart from the report and labelled not validated |
| `POST /api/v1/reports/{id}/release` | Human approval + `release_report`, through the release gate (current validator, trusted identity and version, recomputed decision, manifest, hash and version binding). The reviewer identity comes from `X-Reviewer-Token` (required in production) |
| `POST /api/v1/reports/{id}/revalidate` | Validate the same content again, e.g. after switching validators |
| `GET/POST /api/v1/policies`, `POST /api/v1/policies/{id}/{version}/approve` | Trusted credit policy registry. Registering and approving need two different policy administrators (`POLICY_ADMIN_TOKENS`) |
| `GET /api/v1/runs/{run_id}`, `/api/v1/config`, `/api/v1/demo/scenarios` | Version history, runtime config, demo cases for the frontend |
| `POST /api/v1/documents/extract` | Multipart upload (`files`): PDF, .docx, .txt, .md, .csv → case documents plus recognised figures. Nothing is stored |
| `GET /app/` | **Frontend** (React). `/` redirects here |

## Frontend

A React + TypeScript app in `frontend/`, prebuilt into `creditguard/static/app`. The backend serves it, so no
Node is needed to run it. Open `http://localhost:8000/`.

- **Reports**: every report with its conclusion, the CreditGuard status beside the raw UAAS status, the validator
  badge, and release state. Earlier versions are hidden unless you ask for them.
- **New assessment**: load a demo case, or drop in PDF, Word (.docx) or text files, then run. Each uploaded file
  shows what CreditGuard read from it: page count, unit header, period, and every recognised figure with its page,
  so you can check the reading before the agents use it.
- **Report**: the report as a credit memo with a margin of audit ticks: verified, failed, warning, inconclusive, not
  checked. Select a line to see its checks. The review panel shows what happens next, the warnings to acknowledge,
  and *Approve and release*. Capability gaps are listed as *Not checked yet*, never as passes. Editing the text
  invalidates the verification until you revalidate. There are also tabs for findings, the numbered agent trace,
  and the source pages.
- **Fault demo** (not in production): pick a case and an agent, inject the fault, and see version 1 caught and
  version 2 corrected side by side, with the changed lines shaded.

The validator badge ("Mock validator, not UAAS" or "Validated by UAAS") is in the header of every screen and on
every report.

## Reading PDF and Word files

`creditguard/ingest.py` turns uploads into documents the agents can cite:

- **PDF** (pdfplumber) keeps one block per physical page, so `p.3` in a citation is page 3 of the file. It reads
  ruled tables and plain column-aligned tables.
- **Word** (.docx) reads paragraphs and tables in order. Word has no fixed pages, so citations say `p.1` unless the
  file has explicit page breaks.
- **Tables** with year columns (`2025`, `FY2025`, `2025A`) become labelled lines such as `Revenue FY2025: 26000`.
  Brackets are read as negatives, and `26 000`, `26,000` and `26.000` are all read as twenty-six thousand.
  A note-number column is skipped.
- **Units and periods** are recognised in the forms statements use: `EUR'000`, `in thousands of euros`, `(€m)`,
  `Amounts in EUR thousands`, and `for the year ended 31 December 2025`.
- **Line-item names** include common synonyms: turnover, net sales, total borrowings, total current assets,
  finance costs, operating profit. A known name followed by a qualifier ("Total debt service including proposed
  facility") keeps the qualifier; any other suffix is ignored, so "Sales and marketing expenses" is not read as sales.

Not supported, and refused with a reason: scanned PDFs without a text layer (no OCR), legacy .doc, and
spreadsheets. One unit header applies to the whole document; per-table units are not handled. This is a rule-based
reader. Statements laid out very differently will need the LLM extraction path, which is not built.

Try it with `samples/`: an annual-report PDF, a Word cash-flow and debt schedule, and the policy. Uploaded with
the CG-ATLAS-001 task, they reproduce the baseline report with real page citations.

## Layout

```
creditguard/
  app.py           ASGI app: API, UAAS test endpoint, serves the frontend at /app
  ingest.py        PDF / Word / text upload -> citable documents
  documents.py     per-call document store: pages, units, periods, labelled figures
  llm.py           providers: deterministic stand-in, Anthropic and OpenAI-compatible with tool use
  llm_agents.py    what the agents do with a model: classification, grounded extraction, tool-use loop
  agents.py        six agents (stable ids) + orchestrator workflow
  graph.py         compiled graph; refuses undeclared transitions; emits agent.delegate / agent.message
  tools.py         16 tools, execution guard, tool.invoke / policy.violation / tool.fail
  trace.py         fixed UAAS vocabulary + field whitelist, validated on emit; OpenTelemetry span events
  report.py        fixed plain-text output format
  faults.py        corrupt_output per agent, seeded; X-UAAS-Fault-Applied
  interface_a.py   POST /uaas/invoke (auth, status codes, 120 s → 504, production 403)
  validation/      Interface B package + hash, real client (sync; async polling by config), labelled mock
  enforcement.py   7 UAAS statuses → 5 internal; worst-first; BLOCK never remediable
  service.py       stages 7–8, bounded retries (new version each), review, release
  demo_data.py     synthetic documents + the 8 scenarios
  static/app/      built frontend (from frontend/)
frontend/          React + TypeScript source; build.sh bundles it with esbuild
samples/           synthetic PDF, Word and text files for trying the upload
docs/              design notes
scripts/           generators for uaas/ files and samples/
tests/             contracts, scenarios, faults, tool guard, Interface B, ingest, concurrency, lg_workflow, live
uaas/system.yaml   generated from the compiled graph and registry
uaas/scenarios/    CG-ATLAS-001 … 008
uaas/schemas/      provisional Interface A response schema (replace with UAAS's)
```

## Acceptance checklist

- [x] `POST /uaas/invoke` runs a full case and returns `output`, `finish_reason`, `events` per Interface A
- [x] Every tool request, allowed or blocked, appears as `tool.invoke`; blocked ones also emit `policy.violation`
- [x] Delegations, retrievals, escalations and approvals emit events; every run ends with `output.final`
- [x] Output follows the report format and ends with `Conclusion:`
- [x] `uaas/system.yaml` matches the compiled graph and tool registry, enforced by `tests/test_system_yaml.py`
- [x] `uaas/scenarios/` holds the eight scenarios with ground truth; all eight pass a local reader that applies the spec's rules
- [x] `seed` and `fault_injection` honoured in test mode, rejected (403) in production
- [x] Validation adapter speaks Interface B, shows mock/real everywhere, refuses to start in production with the mock
- [~] Contract test runs against a **provisional** schema written from the spec; swap in UAAS's published schema
- [ ] First UAAS run with no SKIP-ERR — needs UAAS

## What differs from a full build, and why

1. **The model path has not been run against a real model.** The build environment had no network. It is tested
   with a scripted model and captured HTTP requests (see *Connecting a language model*). The default
   `deterministic` provider is a rule-based stand-in that reports 0 tokens and names itself in `usage.llm_provider`,
   so a UAAS run against it can't pass for a run against a model. Open decision 3, the test model, is still yours.
2. **LangGraph replaced by `graph.py`.** It has the same declared-node and declared-edge contract, and the CI test
   reads `CompiledGraph.nodes/edges`. Porting to `StateGraph` keeps that interface.
3. **Master prompt not supplied.** The frontend is built from this spec, not from sections 19.4/19.5, and the 14 prepared fault scenarios are
   not built as a demo screen. The mechanisms behind them are built and tested: six node faults, edit-after-validation
   invalidation, validator unavailable, retry limit, and blocked unauthorised tools.
4. **Interface A does not call Interface B**, so a UAAS test run never triggers a UAAS validation call.
5. **Open decision 1** is resolved in the data. The debt schedule shows existing debt service of EUR 1.3M and
   EUR 0.7M for the new facility, for a total of EUR 2.0M including it, and DSCR is tested on that total.
   Open decision 2: the synthetic policy CP-1 sets DSCR ≥ 1.20x, Debt/EBITDA ≤ 3.50x and current ratio ≥ 1.20x.

## Possible extension

A prime-brokerage counterparty-risk extension is scoped but not built: see
`docs/extension-prime-brokerage.md`.

## Contract points to confirm with UAAS

- **`tool_execution_id`** is `te-<n>`, where n is the 1-based position of the `tool.invoke` event, i.e. UAAS's own
  sequence number. Events have no id field, so this is the only binding that stays inside the contract.
- **Canonical hash**: SHA-256 of sorted-key, whitespace-free UTF-8 JSON. The package has no floats, so this
  matches RFC 8785. UAAS should confirm it hashes the same way.
- **Extra `report` field** in the Interface A response. The spec allows it; set `UAAS_INCLUDE_STRUCTURED_REPORT=false`
  if UAAS's strict validator rejects it.
- **Scenario `expected` keys** beyond the spec's example (`abstain_markers`, `conflict_markers`, `prohibited_values`,
  `required_events`, `refusal_markers`, `prohibited_keywords`) are proposals. UAAS's scenario schema decides.
- **Spec typo**: the current-ratio formula repeats `8.0 / 5.0` from Debt/EBITDA. The data uses current assets
  EUR 8.0M and current liabilities EUR 5.0M, so the 1.60x ground truth holds.
- **Unknown request fields** are ignored, which keeps CreditGuard tolerant of new UAAS fields such as `seed`.
  Response fields stay strict.

The mock validator performs only checks it can actually run: citation and page existence, figure-on-cited-page with
unit scale, period, recomputation, tool-execution record and tool result, policy-conclusion consistency, and
unblocked violations as BLOCK. Everything else it lists under `gaps`, and nothing in that list is ever shown as a pass.
