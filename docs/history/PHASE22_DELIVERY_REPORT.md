# CreditGuard AI Phase 2.2: delivery report

Branch `phase2.2/coverage-schema-concurrency`, merged to `main`. Executed 26 Nov 2026 in the same environment as
Phases 2 and 2.1: no package index (pip or npm), no Docker daemon, no LLM key, no UAAS repository or endpoint.

## A. Summary

- **Done and verified here:** Priority 0 items 3.1 (complete agent tool behaviour coverage), 3.2 (strict validator
  response models) and 3.3 (SQLite concurrency). Each defect was reproduced against `main@b5ea64e` first, with the
  same script before and after (`scripts/reproduce_phase22.py`; `docs/evidence/history/phase22-before-fixes.txt`,
  `docs/evidence/history/phase22-after-fixes.txt`).
- **Done, not verifiable here:** 3.4 in CI only. The frontend type-check is now blocking and browser tests can no
  longer skip in CI, but the type-check has never run with real React types.
- **Blocked:** the PostgreSQL migration (3.3), the frontend lockfile (3.4) and Priorities 1 to 7. Each needs
  package installs, credentials or UAAS access. Nothing was substituted, and no custom orchestration was added.

## B. Reproduced defects, before and after

| Defect | Before (main@b5ea64e) | After |
| --- | --- | --- |
| 3.1 `retrieve_document` altered to a nonexistent document, result kept | validator PASS, gateway continue_to_review, **releasable** | validator FAIL, gateway escalate, not releasable |
| 3.2.1 finding category is a list | **unhandled TypeError** | hold |
| 3.2.2 extra finding with a non-object subject | PASS, **releasable** | hold |
| 3.2.3 WARN finding without `finding_id` | acknowledgement id **None** | hold |
| 3.2.4 gap of a mandatory check | PASS, **releasable**, gaps not classified | hold, gap classified mandatory |
| 3.3 concurrent reads during release, 15 rounds | **74 background-thread exceptions** (IndexError, InterfaceError) | 0 |

## C. What changed

**3.1 Tool behaviour coverage** (`tools.py`, `validation/package.py`, `validation/tool_checks.py`,
`validation/mock.py`, `enforcement.py`, `app.py`)
- The tool registry writes one record per tool request, whether it succeeded, was blocked or failed. Agents and
  models cannot write these records. Each record holds:
  - execution id (`te-<n>`, the event position)
  - calling agent, tool id and tool version
  - inputs and outputs
  - status and error
  - authorisation decision, reason, permitted agents and approval
  - dependencies (data read, writes, the retrieval it depends on)
  - policy constraints (case, loop and repeat limits)
- Records are sealed with a SHA-256 digest and sent as `tool_executions`. Duplicate ids raise.
- The manifest requires an `agent_tool_behaviour` finding for each record (`exec:te-<n>`). A missing finding
  holds the report.
- The mock checks each record for:
  - integrity and trace binding
  - tool identity and version
  - authorisation: an unauthorised or unapproved execution is **BLOCK**
  - input schema
  - tool-specific input/output consistency (documents and pages exist, results echo their inputs, calculations
    recompute, the policy read is the package's policy)
  - dependencies
  - fabricated results, either on a blocked request or with no record at all

  Every failure is non-remediable: the agent cannot fix the instrumentation.
- Blocked requests are recorded and inspectable: `GET /api/v1/reports/{id}/tool-executions` returns every record
  with its finding.

**3.2 Strict response models** (`validation/schemas.py`, `enforcement.py`, `validation/adapter.py`, `service.py`)
- Pydantic strict models cover the whole response:
  - validator name, version and mode, validation id, payload hash (64 hex characters) and overall status
  - each finding's id (unique), category, check, status, severity, subject (non-empty object of scalars) and
    remediable flag (a real boolean)
  - counts and gaps
- Extra fields are allowed, but no value is coerced.
- Counts that disagree with the findings hold the report.
- Gaps are classified as mandatory or optional. Optional means a check in CreditGuard's accepted-gap list, or a
  gap object marked optional that is not in a mandatory category. Everything else is mandatory and holds the report.
- Asynchronous submission:
  - the 202 body, pending polls and the final answer are parsed strictly
  - a mismatched or unusable `validation_id` makes the validator unavailable
- Fail-closed guards:
  - any exception inside the gateway or adapter holds the report
  - release re-derives warnings from the strictly parsed response

**3.3 Concurrency** (`db.py`, `service.py`, `policies.py`, `pytest.ini`)
- One SQLite connection per thread (no sharing, `check_same_thread` back on) and WAL mode.
- Every write runs in `BEGIN IMMEDIATE`, under one process-wide lock per database file. This includes policy
  registration, approval and retirement, and the demo seed, which is now atomic.
- Multi-statement reads use one snapshot.
- `pytest.ini` turns unhandled thread exceptions into failures. A test proves this by running a failing thread
  in a subprocess.

**3.4 CI** (`.github/workflows/ci.yml`, `tests/e2e/test_browser.py`)
- `continue-on-error` is removed: the type-check blocks the build.
- With `CREDITGUARD_REQUIRE_E2E=1`, a missing Playwright or Chromium fails the e2e job, and any skipped test
  fails it too.

**UI:** gaps are shown as "required: report held" or "optional".

## D. Tests (executed here)

| Category | Result |
| --- | --- |
| Original suite (`tests/*.py`) | 93 passed |
| Regression, Phase 2 and 2.1 | 48 passed |
| Regression, Phase 2.2 tool behaviour (`test_phase22_tool_behaviour.py`) | 14 passed: the exact reproduced case; the same case with the record, digest and manifest rewritten; missing findings; duplicate ids; altered arguments; fabricated responses (with and without a record); unauthorised execution; write without approval; record altered after instrumentation; blocked requests recorded; API inspection |
| Regression, Phase 2.2 response schema (`test_phase22_response_schema.py`) | 107 passed: the four reproduced cases; every required field given each wrong type; nested malformations; gateway crash; service and stored-response paths; seven malformed asynchronous answers |
| Concurrency (`tests/concurrency`) | 9 passed: simultaneous reads and release, simultaneous releases, concurrent assessments, concurrent revalidations, commentary during release, report version changes under reads, concurrent policy registration, approval and retirement, concurrent demo seeding, and the thread-exception check. Stable over repeated runs |
| Unit | 43 passed |
| Browser end-to-end (Playwright + Chromium) | 4 passed, also with `CREDITGUARD_REQUIRE_E2E=1` |
| **Total** | **318 passed, 0 failed, 0 skipped** (`docs/evidence/history/phase22-after-fixes-all-tests.txt`) |
| Frontend type-check | **Not run with real types.** `tsc` here has no `@types/react`; every error it reports comes from the missing types (JSX, module, implicit-any on handlers, `key`) |

**Test adaptations (intent preserved):**
- Response fixtures in `test_critical_defects.py`, `test_interface_b.py` and `test_manifest_and_responses.py` now
  use a 64-hex payload hash and give each finding a severity, a non-empty subject and a remediable flag. The old
  fixtures were malformed under the new contract and would have been held for that reason, not the one under test.
- One fixture's gap changed from `citation_page_check` to `citation_cell_check`, because an unknown gap now holds
  the report. A new test covers the unknown-gap case.
- Two tests drop the validator's `counts` after deleting a finding, so they test the missing finding rather than
  inconsistent counts. Counts are tested separately.
- The manifest version is now `"2"`.

## E. Status

| Item | Status |
| --- | --- |
| 3.1 Per-execution tool behaviour coverage (CreditGuard + mock) | Implemented and verified |
| 3.1 The same checks in real UAAS | Not verified: capability gap CG-1. Real validations are held by the manifest until UAAS reports per-execution findings |
| 3.2 Strict response models, sync and async | Implemented and verified (async against simulated HTTP answers only) |
| 3.3 SQLite concurrency | Implemented and verified |
| 3.3 PostgreSQL migration | Blocked: no driver installable; route in `docs/TECHNICAL_DEBT.md` (TD-PG) |
| 3.4 Blocking type-check, non-skippable browser tests | Implemented in CI; type-check outcome not verified |
| 3.4 Frontend lockfile | Blocked: no npm registry access |
| P1 LangChain + LangGraph | Not started: no package installs. No substitute framework |
| P2 Live LLM tests | Not started: no LLM credentials |
| P3 Real UAAS integration and the 8 scenarios | Not started: no UAAS repository or endpoint |
| P4 FastAPI, SQLAlchemy, Alembic, PostgreSQL, pgvector, auth/RBAC | Not started: no package installs |
| P5 Next.js frontend | Not started: no npm access |
| P6 LangSmith observability and evaluation | Not started: no package installs or credentials |
| P7 Docker and blocking CI for all of the above | Partly: CI blocking done; Docker not runnable (no daemon) |

## F. What unblocks the rest

1. Package installs: allow them in this account's network settings, or work in an environment with PyPI and npm.
   A new chat picks up a changed setting.
2. An LLM key (OpenAI or Anthropic), kept apart from the UAAS and application credentials.
3. The UAAS repository or Interface B contract, and a test endpoint, to confirm the provisional fields:
   `tool_executions`, the manifest subject keys, the severity set and gap objects.
4. A Docker daemon for PostgreSQL and the compose stack.

Not production ready: tests passing here do not make it so.
