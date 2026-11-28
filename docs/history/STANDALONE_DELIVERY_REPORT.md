# CreditGuard AI: final delivery report (standalone application)

27 Nov 2026. Branch `standalone/not-performed`, merged into `main`. The previous report is
`docs/history/PHASE4_DELIVERY_REPORT.md`.

BUILD THE AGENT FIRST. INDEPENDENTLY VALIDATE IT LATER.

**Independent validation: Not performed.** No CreditGuard report has been independently validated. UAAS
integration is **DEFERRED BY DESIGN**.

Status words used in this report: **VERIFIED** means executed here, with the evidence named.
**IMPLEMENTED BUT UNVERIFIED**, **PARTIALLY IMPLEMENTED**, **NOT IMPLEMENTED**, **BLOCKED** and **DEFERRED BY DESIGN**
are used as the specification defines them.

## 1. Execution environment (re-checked at the start of this phase)

| Capability | Status |
| --- | --- |
| Python 3.13.18 | Available, with Starlette 1.7.0, Pydantic 2.13.5, PyJWT, cryptography, reportlab, pdfplumber, openpyxl and Playwright 1.63 with Chromium |
| Python and npm package installation | **Unavailable**: `pip install fastapi` gives "No matching distribution"; npm gives a registry error |
| Docker | **Unavailable**: no daemon |
| PostgreSQL | No Python driver can be installed |
| LLM API key | **Not configured** |
| LangSmith | **Not configured** |
| UAAS | **Not used**: deferred by design |

## 2. What this phase delivered

**Standalone validation mode**
- `VALIDATOR_MODE` is `not_performed` by default (`none` is accepted), `mock` for development and regression
  only, or `real` for future UAAS.
- In standalone mode the adapter makes no call and produces no validator data. Enforcement records
  `NOT_PERFORMED / standalone_review`.
- Startup, underwriting, review and export never need UAAS.

**Separate lifecycle and release semantics**
- New states: `STANDALONE_REVIEW` and `STANDALONE_APPROVED`.
- A standalone approval (`POST /api/v1/reports/{id}/standalone-approval`) requires:
  - an authenticated reviewer with the new `report.standalone_approve` permission
  - `acknowledge_not_validated: true`
  - separation of duties and organisation scope
  - an integrity re-check of the text against its evidence package
- The result carries the designation `HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED`. It never becomes `RELEASED` or
  `VALIDATED`.
- The verified release gate is **unchanged**. A standalone version can be submitted for validation later
  (`STANDALONE_REVIEW → VALIDATING`).

**Human review**
- Reviewer notes have a kind: comment, correction or request for additional information.
- None of them changes the report.
- Decision language is refused in notes and in approval notes.

**Execution evidence export**
- `GET /api/v1/evidence-exports[/{id}]`, with the new `evidence.export` permission.
- Contents:
  - case, run and thread ids
  - model provider and id, execution mode, and a prompt version (a content hash of the prompts)
  - the agent topology, both declared and observed
  - per-agent outputs
  - claims with source references and excerpts
  - calculations and the full tool records
  - policy context and the structured report
  - every error, unaltered
  - retry history and timing
  - integrity hashes
- It is labelled not a validation report in the body and in a response header. The contract is in
  `docs/EXECUTION_EVIDENCE_CONTRACT.md`.

**Tool execution records**
- New fields: `started_at`, `completed_at`, `duration_ms`, `attempt`, `retry_of` and `retry_history`.
- Run-level timing and the validation call (with `call_made: false` in standalone mode) are stored per version.

**Reports**
- JSON and PDF exports have 20 sections, rendered only from the stored record.
- Section 2 is the independent validation status: "Independent validation: Not performed."

**Frontend**
- Subtitle: "Intelligent Corporate Credit Underwriting Platform".
- Navigation in the specified order of 13 items.
- A new Execution Evidence workspace, with JSON download.
- The Independent Validation workspace:
  - states "Independent validation has not been performed."
  - shows the configuration status and links to the evidence
  - shows mock output only inside a collapsed "Internal development checks" section
- The Human Review panel has note kinds and the standalone approval with its acknowledgement.
- Neutral (non-teal) styling for "not performed" and "human-reviewed".
- The shield logo no longer carries a check mark.
- Evaluations moved from the sidebar to a link in Settings.
- The fault demo is hidden in standalone mode.

**Audit and dashboard**
- New audit events: `validation.not_performed` and `review.standalone_approval`. Note kinds appear in the trail.
- Dashboard counts: awaiting review, human-reviewed not validated, and independently validated (0).

**Defaults and tooling**
- `make dev` and both compose files default to `not_performed`.
- `make dev-mock` and `make acceptance` are new.
- In standalone mode, the seed script does not seed falsified-figure faults, because nothing would catch them. It
  seeds the tool-guard fault and one standalone approval.

**Preserved**
- Interface A (`/uaas/invoke`), the Interface B adapter, strict models, hash binding and the manifest.
- Integrity controls, all earlier regressions, and the mock as a labelled development tool.

## 3. Test results (`docs/evidence/history/standalone-all-tests.txt`)

| Category | Passed | Failed | Skipped |
| --- | --- | --- | --- |
| Standalone acceptance A–H (`tests/acceptance`) | 12 | 0 | 3 (BLOCKED: LangGraph) |
| Unit, incl. 7 new standalone lifecycle tests (`tests/unit`) | 119 | 0 | 0 |
| Regression, all phases (`tests/regression`) | 185 | 0 | 0 |
| Backend and contracts, incl. Interface A and B (`tests/test_*.py`) | 112 | 0 | 0 |
| Security: identity, RBAC, isolation, separation of duties | 21 | 0 | 0 |
| Concurrency | 9 | 0 | 0 |
| Browser end-to-end, incl. 3 new standalone tests (Playwright and Chromium against a running server) | 13 | 0 | 0 |
| LangGraph and LangChain (`tests/lg_workflow`) | 0 | 0 | 2 modules (BLOCKED) |
| Live LLM, real UAAS, full stack (`tests/live`) | 0 | 0 | 3 modules (opt-in; BLOCKED or deferred) |
| **Total** | **471** | **0** | **8** |

- **Earlier test fixtures:** they relied on the old mock default, so they now set `VALIDATOR_MODE=mock`
  explicitly. Their intent is unchanged.
- **Two expectations changed with the new UI:** the e2e navigation list, and the validation workspace test, which
  now opens the collapsed development-checks section.
- **A flaky browser test, fixed:** two full runs out of about ten failed once each, both while another server was
  loading the machine. The cause was a real UI race: "Run stress test" was enabled before the default scenarios
  had loaded. The button now waits for them. After the fix, all e2e and full runs passed.

## 4. Standalone acceptance scenarios (`docs/evidence/history/standalone-acceptance.txt`)

| Scenario | Runnable part (executed here) | LangGraph part | Status |
| --- | --- | --- | --- |
| A. Full underwriting | Complete six-agent pipeline, no validator, ends in `STANDALONE_REVIEW` | Through `CaseWorkflow` with LangChain | VERIFIED (legacy orchestrator); LangGraph BLOCKED |
| B. Atlas calculations against ground truth | DSCR, debt/EBITDA, current ratio, margin and growth recomputed independently from the document text | n/a | VERIFIED |
| C. Source provenance | Every claim's excerpt is on its cited page; document hashes match | n/a | VERIFIED |
| D. Tool execution capture | Timestamps, durations, attempts, record hashes, a blocked call with its error; every calculation's execution id exists | n/a | VERIFIED |
| E. Durable recovery | Record survives a new service instance and is approved after it | SQLite checkpoint restart and resume | VERIFIED (business record); LangGraph checkpoint BLOCKED |
| F. Authenticated review | 401, 403, missing acknowledgement, other organisation, preparer refused, approval recorded with identities | Review through the interrupt | VERIFIED (API); interrupt BLOCKED |
| G. Standalone operation without UAAS | No network call, verified gate refuses, standalone approval never becomes a release, JSON and PDF say "Not performed", status endpoint | n/a | VERIFIED |
| H. Evidence export | Authorisation, all required fields, not labelled validation, errors equal the stored ones, integrity hash, index | n/a | VERIFIED |

The three LangGraph tests are not silent:
- they skip with a `BLOCKED:` reason here
- they fail when `CREDITGUARD_REQUIRE_LANGGRAPH=1`, which the CI `langgraph` job sets
- the CI job also fails on any `BLOCKED: langgraph` skip

## 5. Final status matrix

| Component | Status | Evidence |
| --- | --- | --- |
| Standalone underwriting (agents, tools, guard, policy) | VERIFIED | Acceptance A–D, G; running server |
| Standalone validation mode (`not_performed`) | VERIFIED | Acceptance G; `tests/unit/test_standalone_lifecycle.py` |
| Standalone review lifecycle and approval | VERIFIED | Acceptance F and G; browser test |
| Verified release gate | VERIFIED, unchanged | Acceptance G; earlier release-gate regressions |
| Execution evidence export (API and workspace) | VERIFIED | Acceptance H; browser test downloads and checks the JSON |
| Tool execution timing, errors and retries | VERIFIED | Acceptance D |
| 20-section report, PDF and JSON, with the validation status | VERIFIED | Acceptance G (PDF text extracted) |
| Frontend (13 sections, standalone workspaces) | PARTIALLY IMPLEMENTED | All workspaces built and browser-tested on React and esbuild. Next.js, Tailwind and shadcn are BLOCKED by npm |
| Human review: comments, corrections, information requests | VERIFIED | Unit tests and the running server |
| Authentication, RBAC, organisation isolation, separation of duties | VERIFIED | `tests/security`, acceptance F |
| LangChain | IMPLEMENTED BUT UNVERIFIED | Package not installable |
| LangGraph (incl. the standalone route and interrupt) | IMPLEMENTED BUT UNVERIFIED | Package not installable; acceptance A, E and F parts are written |
| Live LLM | BLOCKED | No key; every run is labelled deterministic |
| LangSmith | BLOCKED | No credentials |
| FastAPI | NOT IMPLEMENTED (BLOCKED) | The API is Starlette |
| PostgreSQL business persistence and pgvector | NOT IMPLEMENTED (BLOCKED) | No driver; SQLite with serialised writers |
| PostgreSQL checkpoints | IMPLEMENTED BUT UNVERIFIED | CI job with a Postgres service |
| Docker and compose | IMPLEMENTED BUT UNVERIFIED (BLOCKED here) | No daemon; files default to `not_performed` |
| CI | IMPLEMENTED BUT UNVERIFIED | Workflows updated; not run from here |
| Mock validator | VERIFIED as a development and regression tool only | Never shown as independent validation |
| **UAAS integration (Interface B, real mode)** | **DEFERRED BY DESIGN** | Code and contract preserved; `docs/UAAS_INTEGRATION_READINESS.md` |
| **Independent validation of CreditGuard** | **DEFERRED BY DESIGN** | "Independent validation: Not performed" on every screen and export |
| Interface A (`/uaas/invoke`) | VERIFIED (contract tests); used by UAAS later | `tests/test_interface_a.py` |
| Documentation | VERIFIED against the code in this report | `docs/` |
| Production readiness | NOT IMPLEMENTED (external) | Security review, model validation, regulatory assessment and approval required |

## 6. Remaining blockers (unchanged from the previous report, except UAAS)

| Blocker | Unblock with | Then verify |
| --- | --- | --- |
| PyPI access | Allow installs, or use CI | `pip install -r requirements.txt -r requirements-langgraph.txt && CREDITGUARD_REQUIRE_LANGGRAPH=1 pytest -q -rs tests/lg_workflow tests/acceptance` |
| npm access | Allow npm | `cd frontend && npm install && npm run typecheck && npm run build` |
| Docker daemon | Docker Engine | `docker compose -f docker-compose.demo.yml up --build`, then `python scripts/seed_demo.py` |
| LLM key | `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`, and `LLM_PROVIDER=langchain_*` | `LIVE_LLM=1 pytest -q -rs tests/live/test_live_llm.py` |
| LangSmith | `LANGSMITH_TRACING=true LANGSMITH_API_KEY=…` | A run appears in the project |
| UAAS | Deferred by design. When wanted, follow `docs/UAAS_INTEGRATION_READINESS.md` | `REAL_UAAS=1 pytest -q -rs tests/live/test_real_uaas.py` |

## 7. Demonstration

```
make dev                      # http://localhost:8000/app/, standalone, demo sign-in
python scripts/seed_demo.py
```

The walkthrough is `docs/DEMO_SCRIPT.md` (steps 1–11), and the pre-flight list is `docs/DEMO_CHECKLIST.md`.
Screenshots of the running application are `docs/screenshots/standalone-*.png`.

Not production ready. Passing tests do not establish production readiness. CreditGuard makes no lending decision.
Reports are non-binding decision support for a human underwriter. They have not been independently validated.
