# CreditGuard AI Phase 2.1: delivery report

Branch `phase2.1/release-integrity`, merged to `main`. Executed 26 Nov 2026 in the same build environment as
Phase 2: no package installs, no Docker daemon, no LLM key, no UAAS access.

## A. Summary

- **Fixed:** all five release bypasses from the Phase 2.1 review. Each was reproduced first (12 failing tests;
  `docs/evidence/history/phase21-defect-reproduction-before-fixes.txt`), then fixed. All 14 Phase 2.1 regression tests now
  pass.
- **Priority 1 done:** a mandatory-check manifest for every claim, calculation, tool execution, risk observation
  and policy check, bound into the hashed request; stricter handling of malformed responses.
- **Also done:** browser end-to-end tests are now in the repository (`tests/e2e`) and in CI.
- **Not done:** Priorities 2 to 8 need package installation, Docker, LLM credentials and UAAS access, none of which
  this environment has. Nothing was substituted.

## B. Defect remediation

| # | Defect (reproduced exactly) | Root cause | Fix | Files | Tests |
| --- | --- | --- | --- | --- | --- |
| 1 | "Key risks: The company has no outstanding debt and no financial risks." passed and was released | Reconciliation checked number tokens, not meaning; free text was editable | Key risks are **structured observations** (`risk_id`, `kind`, `statement`, `basis`) computed by code from verified findings; the model may only choose and order them. Text editing is **disabled**. Reviewer commentary is a separate table, labelled not validated, never hashed into the report. The validator checks each observation against its basis and rejects any displayed statement that is not one | `agents.py`, `llm_agents.py`, `llm.py`, `report.py`, `service.py`, `validation/package.py`, `validation/mock.py`, `app.py`, frontend | 2 regression + commentary and API tests |
| 2 | Replacing the DSCR line with "DSCR: not stated" passed with "within policy" | Conclusion check silently skipped when a calculation was missing | Mandatory calculations come from the approved policy (`policy.mandatory_calculations`). A missing mandatory calculation is **FAIL** if the trace shows it was calculated (removed) and **INCONCLUSIVE** if its inputs were genuinely unavailable. A policy conclusion without it fails; reconciliation refuses "not stated" for a calculation that exists | `validation/package.py`, `validation/mock.py` | 4 regression |
| 3 | "DSCR: 1.25%" passed | Units were not part of the calculation model | `unit` (`ratio` or `percent`) per calculation, fixed per metric; reconciliation and the validator check number and unit symbol together | `validation/package.py`, `validation/mock.py` | 2 regression + unit tests |
| 4 | "Key risks: Revenue is EUR 8.0M." passed (8.0M is debt) | Number-token whitelisting | Whitelisting removed. Free-text sections must equal the structured content exactly; figures bind field, value, currency, unit, period, evidence and claim id | `validation/package.py`, `validation/mock.py` | 2 regression |
| 5 | A mock-validated report was released after reopening the database under `VALIDATOR_MODE=real` in production | Release trusted the stored decision | **Release gate** re-checks at release time: validated by the currently configured validator; real UAAS with a trusted name and supported version where required; the decision recomputed under current rules (including the manifest); payload hash and report version binding; authenticated reviewer (identity from `REVIEWER_TOKENS`, never the request body). Records validated by another validator can be re-validated without changing content | `service.py`, `config.py`, `app.py`, `validation/mock.py` | 4 regression + unit tests |

## C. Priority 1: coverage and responses

- **Manifest:** `validation_manifest.required` lists (item, category) pairs: every claim (source accuracy), every
  calculation (financial calculations, agent tool behaviour), every risk observation, each policy-mandatory
  calculation, and the conclusion. It is part of the hashed payload. The gateway holds the report if any pair has
  no performed or inconclusive finding, whatever the overall status.
- **Responses:** invalid JSON, non-object JSON, a missing or non-object validator block, wrong field types, a
  malformed manifest and subjects that are not objects all lead to *unavailable* or *hold*, never to release.
- **Paths reviewed:** first assessment, agent remediation, revalidation after a validator switch, database
  migration (historical decisions are recomputed at release), and release.

## D. Test results (executed here)

| Category | Result |
| --- | --- |
| Original suite (`tests/*.py`) | 93 passed. Edit-flow tests replaced because editing is disabled: two replaced, one merged into the commentary test. Production configs in `test_interface_a.py` now set reviewer tokens and supported versions |
| Regression (`tests/regression`) | 48 passed: 34 Phase 2 + 14 Phase 2.1. The Phase 2 6.1 tests now check each tampering case at three layers (edit refused, reconciliation, validator) instead of edit-then-revalidate |
| Unit (`tests/unit`) | 43 passed |
| Browser end-to-end (`tests/e2e`, Playwright + Chromium) | 4 passed |
| **Total** | **188 passed, 0 failed** (`docs/evidence/history/phase21-after-fixes-all-tests.txt`) |
| Frontend type-check | **Not run**: no npm access for `@types/react` |
| Live LLM, real UAAS, LangChain and LangGraph, Docker | **Not run**: blocked here |

## E. Integration status

Unchanged from `docs/history/PHASE2_DELIVERY_REPORT.md` section E.

**New Interface B fields to confirm with UAAS:**
- `validation_manifest`
- `policy.mandatory_calculations`
- `calculations[].unit`
- `report.structured.key_risks[]` (structured observations)

**Real-mode behaviour:** until the real UAAS contract confirms how findings reference claims and calculations, the
manifest check will hold real UAAS results that use different subject keys. This is fail-safe, not a pass.

## F. Remaining limitations

- **Blocked environment:** Priorities 2 to 8 need package installs, Docker, credentials and UAAS access.
- **Content changes need a rerun.** The report text cannot be corrected by hand; content changes need a rerun
  (targeted remediation comes with the LangGraph work).
- **Partial authentication:** reviewer and policy-administrator tokens are configured identities, not OIDC.
  - No preparer/approver separation, because preparers are not identified yet.
  - No organisation isolation for reports.
- **Some genuine reports are not releasable.** Reports with genuinely missing mandatory inputs (e.g. no debt
  schedule) are INCONCLUSIVE and cannot get verified release.
- **The mock validator** still shares CreditGuard's parser and proves nothing about UAAS.
