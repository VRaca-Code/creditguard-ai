# CreditGuard AI: current state (Phase 2 baseline)

Recorded 26 Nov 2026 at commit `bc40b0b`, preserved as branch `baseline/pre-phase2`.

## Baseline results

| Check | Result | Evidence |
| --- | --- | --- |
| Existing backend tests | **94 passed, 0 failed** | `docs/evidence/history/phase2-baseline-existing-tests.txt` |
| New critical-defect regression tests, run against unfixed code | **23 failed, 11 passed**: all six defects reproduced | `docs/evidence/history/phase2-defect-reproduction-before-fixes.txt` |
| Frontend clean install, type-check, build | **Not possible here**: npm has no network access. The committed bundle was built with a local esbuild; the type-check has never run with real `@types/react` | — |
| Docker deployment | **Not possible here**: the Docker CLI is present, but there is no running daemon (`/var/run/docker.sock` missing) | — |
| PostgreSQL | Server binaries (v16) present but not running; no Python driver (psycopg, asyncpg) installed | — |
| LangChain, LangGraph, FastAPI, SQLAlchemy, Alembic, HTTPX, PyMuPDF, LangSmith | **Not installed and not installable here**: pip has no index access | `pip download langgraph` → "No matching distribution" |

## Architecture as built

| Area | Implementation | Files |
| --- | --- | --- |
| Web server | Starlette + Uvicorn; serves the API, Interface A and the built frontend | `app.py`, `interface_a.py` |
| Orchestration | **Custom** compiled graph (`graph.py`) with declared nodes and edges, refusing undeclared transitions. **Not LangGraph**: the README says so | `graph.py`, `agents.py`, `workflow.py` |
| Agents | Six agents with stable ids: orchestrator, document, research, financial, risk, reporting | `agents.py`, `llm_agents.py` |
| LLM | Own provider layer over `requests`: deterministic stand-in, Anthropic Messages API, OpenAI-compatible. Tool-use loop for the financial agent. **Never called live**; tested with a scripted model | `llm.py`, `llm_agents.py` |
| Tools | 16 tools in a central registry; pre-execution guard (permission, argument regex, case id, document existence, approval, loop limits); every request traced | `tools.py` |
| Financial maths | Decimal ratio tools: DSCR, debt/EBITDA, current ratio, interest coverage, margin, growth, loan repayment, stress test | `tools.py`, `money.py` |
| Documents | Per-call store; page markers; unit and period detection; labelled-figure reader; PDF, DOCX and text ingestion with table reading | `documents.py`, `ingest.py` |
| Interface A | `POST /uaas/invoke`, bearer token, seeds, fault injection, production guards | `interface_a.py`, `faults.py` |
| Interface B | Package builder, canonical hash, real client (sync or async polling), labelled mock | `validation/` |
| Enforcement | Maps seven UAAS statuses to five internal ones; worst-first; bounded retries | `enforcement.py`, `service.py` |
| Reports | SQLite table, one row per version; `superseded_by`, `released` flags; **no lifecycle state machine** | `service.py` |
| Human review | Reviewer name as free text; release via the `release_report` tool through the guard | `service.py` |
| Security | Shared bearer tokens (API, UAAS); production refuses the mock validator; no user identities or roles | `config.py`, `app.py` |
| Frontend | React 19 + TypeScript, esbuild bundle served at `/app` | `frontend/` |
| UAAS files | `system.yaml` and eight scenarios generated from code; CI checks they are current | `uaas/`, `uaas_files.py` |
| Deployment | Single-stage Dockerfile, compose file, GitHub Actions (tests and frontend build) | |

## Confirmed critical defects (spec section 6)

| # | Defect | Reproduced by | Root cause |
| --- | --- | --- | --- |
| 6.1 | Edited report text can pass revalidation (e.g. "Loan approved. Revenue is EUR 999 million.") | 5 edit cases + stale-claims test fail | Revalidation reuses the original structured claims; the mock's text checks only run when a known label is present, so deleting labels skips checks; there is no mandatory coverage rule |
| 6.2 | An overall BLOCK can become PASS | 7 status and malformed-response cases fail | `decide()` uses the worst *finding* and ignores the overall status when findings exist; no coverage, schema or unknown-status handling |
| 6.3 | USD statements are reported as EUR | USD, GBP, mixed and missing-currency tests fail | `ReportModel.currency` defaults to EUR and is never set from the documents; no per-value currency; ratios mix currencies freely |
| 6.4 | An uploaded document can replace the credit policy | Permissive-policy test fails | `Document.is_policy` is decided by content, and the risk agent reads thresholds from whichever uploaded document looks like a policy |
| 6.5 | Released reports stay editable | Immutability and concurrency tests fail | `edit_text` has no state check; no lifecycle; read-check-write without a transaction |
| 6.6 | Any number on the cited page counts as evidence | 3 grounding tests fail | `record_extracted_figure` and the mock's `claim_matches_source` match the value anywhere on the page, ignoring field and period |

## After Priority 0 (same day)

All six defects are fixed. The 34 regression tests pass, and 159 tests pass in total (`docs/evidence/`). Details
are in `docs/history/PHASE2_DELIVERY_REPORT.md`. The environment constraints listed above are unchanged.

## After Phase 2.2 Priority 0 (26 Nov 2026)

Fixed and verified here: per-execution tool behaviour coverage (3.1), strict validator response models (3.2),
SQLite concurrency (3.3), blocking frontend type-check and non-skippable browser tests in CI (3.4, CI only).
Before and after: `docs/evidence/history/phase22-before-fixes.txt`, `docs/evidence/history/phase22-after-fixes.txt`. 318 tests pass.
Still blocked here: the PostgreSQL migration, the frontend lockfile, and Priorities 1 to 7.
