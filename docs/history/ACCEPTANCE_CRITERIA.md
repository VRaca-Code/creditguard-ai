# Acceptance criteria

Each criterion names the test that proves it. Statuses are actual results only: **Met** (the test passes in this
environment), **Not started**, or **Blocked** (cannot be done here, with the reason).

## Priority 0: critical defects

| ID | Criterion | Test | Status |
| --- | --- | --- | --- |
| 6.1 | An edited report never gets verified release unless every material claim in its text is supported: arbitrary replacement, unsupported revenue, missing sections, modified or deleted figures, changed conclusion, decision language, unlabelled figures | `tests/regression/test_critical_defects.py::test_6_1_*` (10 cases) | **Met** |
| 6.1 | Claims in the validation package are rebuilt from the exact text being released; never stale | `test_6_1_package_claims_come_from_the_released_text` | **Met** |
| 6.1 | A report that fails reconciliation is not sent to the validator and is not shown as a validator result | `tests/unit/test_lifecycle.py::test_reconciliation_failure_is_not_presented_as_a_validator_result` | **Met** |
| 6.2 | Overall BLOCK, a BLOCK or FAIL finding, missing mandatory checks, empty findings, a hash mismatch, an unknown status or a malformed response never reach release; BLOCK is never remediated | `test_6_2_*` (14 cases) | **Met** |
| 6.3 | Each value keeps its source currency (EUR, USD, GBP); mixed currencies are not combined without approved FX provenance; a missing currency is never shown as EUR; scale errors and wrong-currency claims are caught | `test_6_3_*`, `tests/unit/test_financial_values.py` | **Met** |
| 6.4 | Only approved, effective, same-organisation policies are used; registration and approval need two different policy administrators; uploaded policy-like text is never trusted; the policy id, version and hash are recorded per assessment | `test_6_4_*`, `tests/unit/test_policy_registry.py` | **Met** |
| 6.5 | Released and superseded reports are immutable; edits create a new draft; transitions are compare-and-swap inside transactions; concurrent edit and release stay consistent; old databases migrate | `test_6_5_*`, `tests/unit/test_lifecycle.py` | **Met** |
| 6.6 | Evidence must match field, period and amount on one cited line; the same number in another field or period, a wrong page or a fabricated document id is rejected | `test_6_6_*`, `tests/unit/test_financial_values.py` | **Met** |
| — | All 94 pre-existing tests still pass (three files adapted to the new contracts; see the delivery report) | `tests/` | **Met** |

## Phase 2.1: release bypasses and coverage

| ID | Criterion | Test | Status |
| --- | --- | --- | --- |
| 2.1-1 | Unsupported qualitative risk claims never pass; risks are structured, evidence-backed observations; commentary is kept apart and labelled not validated | `tests/regression/test_phase21_defects.py`, `tests/test_interface_b.py::test_text_edits_are_refused_and_commentary_is_kept_apart` | **Met** |
| 2.1-2 | Removing a policy-mandatory calculation fails; genuinely missing inputs are INCONCLUSIVE; neither is releasable | `test_phase21_defects.py` | **Met** |
| 2.1-3 | Metric units enforced (ratio vs percentage) in the calculation model, text and validator | `test_phase21_defects.py` | **Met** |
| 2.1-4 | Reused numbers in free text never pass; no token whitelisting | `test_phase21_defects.py` | **Met** |
| 2.1-5 | Mock or stale validations never release in production or after a validator change; historical decisions are recomputed; reviewers authenticated | `test_phase21_defects.py`, `tests/unit/test_manifest_and_responses.py` | **Met** |
| P1 | Every claim, calculation, execution, observation and mandatory policy check needs its own finding; malformed responses hold | `tests/unit/test_manifest_and_responses.py` | **Met** |
| P8 | Browser tests committed and run in CI | `tests/e2e/test_browser.py` (4 pass here) | **Met** |
| P8 | Frontend type-check mandatory in CI | — | **Blocked**: cannot install `@types/react` here; still `continue-on-error` |

## Phase 2.2: Priority 0

- [x] Every tool execution has a unique id, a sealed instrumentation record and a manifest requirement (3.1)
- [x] Altered, fabricated, duplicated or unauthorised tool executions are not releasable (3.1)
- [x] Blocked requests are recorded and inspectable (3.1)
- [x] Validator responses, sync and async, are parsed by strict models; malformed answers hold, never crash (3.2)
- [x] Gaps are classified as mandatory or optional; mandatory gaps hold (3.2)
- [x] No shared SQLite connection; thread exceptions fail pytest; concurrency tests pass (3.3)
- [ ] PostgreSQL migration (blocked: no driver)
- [x] Type-check blocking and browser tests non-skippable in CI (3.4)
- [ ] Type-check passes with real React types; lockfile committed (blocked: no npm registry)

## Phase 3

- [x] LangGraph StateGraph for the agents and the full case workflow (implemented)
- [ ] LangGraph tests executed (CI job `langgraph`; not runnable here)
- [x] LangChain OpenAI and Anthropic providers with tool calls and structured output (implemented)
- [ ] Live LLM tests executed (needs keys)
- [ ] Real UAAS scenarios executed (needs access)
- [x] Execution mode shown in the frontend
- [ ] Lockfiles committed (CI job `lockfiles` produces them)

## Priority 1 to 5

| Area | Status |
| --- | --- |
| LangChain, LangGraph, checkpointing, interrupts, streaming | Blocked: packages cannot be installed here |
| Live LLM tests | Blocked: no network or API key here |
| Real UAAS Interface A and B tests | Blocked: no UAAS repository or endpoint |
| FastAPI, PostgreSQL, Alembic, OIDC and RBAC | Blocked: packages cannot be installed here |
| Next.js frontend, Vitest, Playwright UI tests | Blocked: npm cannot install packages here |
| Docker build and compose run | Blocked: no Docker daemon here |
