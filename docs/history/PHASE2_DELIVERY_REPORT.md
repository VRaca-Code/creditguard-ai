# CreditGuard AI Phase 2: delivery report (Priority 0)

Branch `phase2/critical-defects`, merged to `main`. Baseline preserved as `baseline/pre-phase2`.

## A. Executive summary

- **Fixed:** all six critical defects from section 6. Each was first reproduced by a failing test (23 failures,
  recorded in `docs/evidence/`), then fixed. All 34 regression tests now pass.
- **Added:** typed financial values with currency provenance, an approved-FX-rate table, a trusted policy
  registry with separation of duties, a report lifecycle state machine, text-to-claims reconciliation,
  field-aware evidence matching, 65 new tests, and the four Phase 0 state documents.
- **Preserved:** agent ids, tool ids, the event vocabulary, Interface A and B contracts (with the additions listed
  in section E), the eight scenarios, `uaas/system.yaml` (unchanged), the financial calculations, and the frontend.
- **Not done:** Priority 1 to 5 (LangChain and LangGraph, FastAPI, PostgreSQL, Next.js, live LLM, real UAAS,
  Docker). This environment cannot install packages, has no Docker daemon, no API key, and no access to UAAS.
  The spec forbids substitutes, so none were built. See section F.

## B. Architecture as implemented

Unchanged from `docs/history/CURRENT_STATE.md` except:

| Component | Change |
| --- | --- |
| `financial_values.py` (new) | Pydantic `FinancialValue`, `FxConversion`, `FxRate`, `FxRateTable`; ISO 4217 validation; currency alignment |
| `policies.py` (new) | `PolicyRegistry` in SQLite: organisation, version, approval status, effective dates, approver, document hash, rules, provenance, history |
| `enforcement.py` | Conservative reconciliation; mandatory coverage of source accuracy, financial calculations and agent tool behaviour |
| `service.py` | Lifecycle states and compare-and-swap transitions in `BEGIN IMMEDIATE` transactions; edits create draft versions; migration of old databases |
| `validation/package.py` | Claims carry currency and source excerpt; `reconcile_text` rebuilds claims from the exact text |
| `validation/mock.py` | Field-, period- and currency-aware source check; FX provenance check. Still the labelled mock, never UAAS |
| `documents.py`, `tools.py` | No default currency; billions; line-level evidence; policy tool reads only the registry |
| Frontend | Lifecycle state on every report; a per-report validation badge (mock validation, live UAAS validation, validator unavailable, validation not performed); edits open the new draft |

## C. Defect remediation

| Defect | Root cause | Files | Fix | Tests (result) |
| --- | --- | --- | --- | --- |
| 6.1 Edited reports pass validation | Revalidation reused original claims; text checks only ran when labels were present; no coverage rule | `validation/package.py`, `service.py`, `validation/mock.py` | Edits create a draft. `reconcile_text` requires every mandatory section; refuses unknown lines, unreadable figures, lending-decision language, numbers in free text that the generated report lacked, and edited policy references; rebuilds claims from the text. Unreconciled drafts are not sent to the validator | 10 regression cases, 1 unit test (pass) |
| 6.2 BLOCK becomes PASS | `decide()` preferred the worst finding over the overall status | `enforcement.py` | The worst of overall and findings wins; inconsistency flagged; schema, unknown-status, hash, coverage and inconclusive rules | 14 regression cases (pass) |
| 6.3 USD shown as EUR | Report currency defaulted to EUR; no per-value currency | `documents.py`, `financial_values.py`, `agents.py`, `llm_agents.py`, `report.py`, `validation/*` | Currency per value from the source; no default; ratios refuse mixed or unknown currencies unless an approved rate exists, with provenance in the package and report | 4 regression cases, 13 unit tests (pass) |
| 6.4 Uploaded policy overrides thresholds | Policy chosen by document content | `policies.py`, `tools.py`, `agents.py`, `workflow.py`, `app.py`, `config.py` | Registry only; two-administrator approval; effective dates; org isolation; uploaded look-alikes reported, never used; demo seeding forbidden in production | 1 regression case, 9 unit tests (pass) |
| 6.5 Released reports editable | No state check or transaction | `service.py` | State machine; compare-and-swap; immutable released and superseded versions | 2 regression cases, 6 unit tests (pass) |
| 6.6 Any number on the page is evidence | Value matched anywhere on the page | `documents.py`, `tools.py`, `validation/mock.py` | A line must name the field, the period (or the document's own period) and the amount | 3 regression cases, 3 unit tests (pass) |

Further defects found and fixed along the way:
- The decision-language filter was too broad: it rejected "no approved exchange rate".
- A missing-currency note put a document id containing "2025" on a figure line, where UAAS would read it as the
  figure.
- The guard against copying uploaded text blocked CreditGuard's own risk statement once the policy copy became
  untrusted.

## D. Test results (executed here, 26 Nov 2026)

| Category | Result |
| --- | --- |
| Existing backend tests | 94 passed. Three files were adapted to the new contracts. `test_interface_b.py`: two enforcement fixtures used an invalid overall status ("X"); the edit tests now use the draft id returned by an edit. `test_interface_a.py`: production configs set `seed_demo_policy=False`. `test_model_agents.py`: one test document put two figures on one line, which the stricter grounding now correctly refuses |
| New backend tests | 65: 34 regression, 31 unit |
| Passed / failed | **159 passed, 0 failed** (`docs/evidence/history/phase2-after-fixes-all-tests.txt`) |
| Frontend tests | None exist. The browser was checked by hand with Playwright scripts (tampered edit refused, normal release, no page errors); these scripts are not in the repository |
| Security tests | Within the regression and unit suites: policy substitution, cross-organisation policy access, report tampering, released-report editing, concurrent edit and release, fabricated document ids, mock in production |
| Contract tests | Interface A responses checked against the provisional schema (existing tests) |
| Live LLM tests | **Not run**: no network or API key |
| Mock validation tests | Included above. These prove nothing about real UAAS |
| Actual UAAS tests | **Not run**: no UAAS repository or endpoint |
| End-to-end tests | **Not run** as an automated suite |

## E. Integration status

| Integration | Status |
| --- | --- |
| LangChain | NOT IMPLEMENTED (blocked: cannot install) |
| LangGraph | NOT IMPLEMENTED (blocked: cannot install); the custom graph is labelled as such |
| Real LLM | IMPLEMENTED BUT UNVERIFIED (own HTTP providers; scripted-model tests only) |
| LangSmith | NOT IMPLEMENTED |
| UAAS Interface A | IMPLEMENTED BUT UNVERIFIED against real UAAS |
| UAAS Interface B | IMPLEMENTED BUT UNVERIFIED against real UAAS. New fields to confirm with UAAS: `claims[].citation.excerpt`, `calculations[].fx_conversions`, `documents[].currency`, `policy.sha256`, `policy.organisation_id` |
| PostgreSQL | NOT IMPLEMENTED (SQLite) |
| Docker | IMPLEMENTED BUT UNVERIFIED (no daemon here) |

## F. Remaining limitations

- **Environment:** no pip or npm index access; no Docker daemon; PostgreSQL server binaries present but no Python
  driver. Priority 1 to 5 need these. A reproducible route is in `docs/history/IMPLEMENTATION_PLAN.md`.
- **Credentials and access:** no LLM API key; no UAAS repository, documentation or endpoint.
- **Security:** policy administrators authenticate with configured tokens, not OIDC. Reviewer identity is still
  free text. There is no user or role model and no organisation isolation for reports. All of this is Priority 4.
- **Methodology:**
  - Reconciliation depends on the fixed report layout; free-form prose edits are refused rather than interpreted.
  - Grounding cannot tell which of two periods a number on the same line belongs to.
  - The model path drops mixed-currency ratios rather than converting them.
  - One unit header applies per document.
- **The mock validator** uses CreditGuard's own parser, so it is not independent and proves nothing about UAAS.
- **Production approval:** independent security testing, financial model validation, regulatory assessment and
  approval by the deploying institution are all still required.

## G. Readiness

| Component | Before | After | Evidence |
| --- | --- | --- | --- |
| Working underwriting prototype | Ready | Ready; six integrity defects fixed | 159 tests pass |
| Synthetic financial documents | Ready | Unchanged | No dataset expansion yet |
| Basic frontend | Implemented | Implemented; lifecycle and honest validation labels | Manual Playwright check; no automated frontend tests |
| Mock validation demonstration | Needs fixes | Fixed and labelled | Regression evidence |
| Real LLM demonstration | Unverified | Unverified | No API key here |
| Real independent UAAS demonstration | Unverified | Unverified | No UAAS access |
| LangChain and LangGraph | Missing | Missing (blocked) | Cannot install |
| Production financial deployment | Not ready | Not ready | See section F |
