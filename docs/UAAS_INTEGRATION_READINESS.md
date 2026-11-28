# UAAS integration readiness

**Status: DEFERRED BY DESIGN.** CreditGuard is built first, as a standalone underwriting application. UAAS validates it independently later. Nothing in CreditGuard depends on UAAS to start, underwrite, review or export.

No CreditGuard report has been independently validated. The application says so on every screen and in every export: "Independent validation: Not performed."

## Validation modes

| Mode (`VALIDATOR_MODE`) | Purpose | Calls | Lifecycle |
| --- | --- | --- | --- |
| `not_performed` (default; `none` is accepted) | Standalone operation | None | `DRAFT → STANDALONE_REVIEW → STANDALONE_APPROVED` |
| `mock` | Development and regression tests only | The in-process mock | Validated lifecycle. Labelled "Mock validation, not UAAS" everywhere. Refused with `APP_ENV=production` |
| `real` | Future UAAS | Interface B (`POST /api/v1/validate`) | Validated lifecycle: `VALIDATING → VALIDATED → AWAITING_HUMAN_REVIEW → REVIEWED → RELEASED` |

## Two separate lifecycles

**Standalone (validation not performed)**
- An assessment goes to `STANDALONE_REVIEW` with decision `NOT_PERFORMED / standalone_review`.
- An authorised reviewer can add comments, record corrections and request additional information. All three are stored apart from the report and never change it.
- An authorised reviewer can approve the report through `POST /api/v1/reports/{id}/standalone-approval`. The approval:
  - requires an authenticated reviewer with `report.standalone_approve` (risk reviewer or underwriter)
  - requires `acknowledge_not_validated: true`
  - enforces separation of duties (the preparer cannot approve) and organisation scope
  - re-checks that the text still matches its evidence package (`standalone_gate`)
- The result is `STANDALONE_APPROVED`, with designation `HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED`. It is never `RELEASED`, never `VALIDATED` and never labelled verified.
- From `STANDALONE_REVIEW`, a version can later be submitted for validation (`→ VALIDATING`) once a validator is configured.

**Validated (UAAS)**
- The verified release gate (`release_gate`) is unchanged.
- It needs a real, available UAAS result, from a trusted and supported validator, bound to this exact version's payload hash, re-reconciled under the current enforcement rules, with every mandatory check performed.
- A standalone-approved report cannot pass it. Scenario G tests this.

## What is already implemented for UAAS

| Item | Where | Verified |
| --- | --- | --- |
| Interface A: `POST /uaas/invoke` (UAAS runs CreditGuard as a system under test) | `creditguard/interface_a.py` | Yes, 25 tests |
| Interface B client: strict response models, hash binding, polling, correlation and idempotency headers | `creditguard/validation/` | Yes, against the mock and a stub server. Not against UAAS |
| Mandatory-check manifest (claims, calculations, every tool execution, risks, policy) | `creditguard/validation/package.py` | Yes |
| Deterministic enforcement and targeted remediation | `creditguard/enforcement.py`, `creditguard/remediation.py` | Yes, with the mock |
| `uaas/system.yaml` and eight scenario files | `uaas/` | Generated, and checked current by a test |
| Execution evidence export | `creditguard/evidence.py`, `docs/EXECUTION_EVIDENCE_CONTRACT.md` | Yes |
| Live harness | `tests/live/test_real_uaas.py`, `tests/live/test_full_stack_uaas.py` | Report BLOCKED without access |

## To connect UAAS later

1. Obtain the UAAS base URL, a CreditGuard-specific bearer token, and the supported validator version.
   - Keep UAAS credentials separate from the LLM key and from CreditGuard's own API and identity credentials.
2. Configure:
   ```
   VALIDATOR_MODE=real
   UAAS_VALIDATE_URL=https://<uaas>/api/v1/validate
   UAAS_VALIDATE_TOKEN=<secret>
   UAAS_SUPPORTED_VERSIONS=<version>
   UAAS_TRUSTED_NAMES=UAAS
   ```
   Add `UAAS_VALIDATE_ASYNC=true` if UAAS answers with 202 and polling.
3. Verify the contract: `REAL_UAAS=1 pytest -q -rs tests/live/test_real_uaas.py`.
4. Submit existing standalone versions with `POST /api/v1/reports/{id}/revalidate`. Their content is unchanged; they enter the validated lifecycle.
5. Run the labelled evaluation against UAAS: `python scripts/run_evaluation.py --real`. Report real results separately from mock results.
6. Run the combined acceptance: `FULL_STACK=1 pytest -q -rs tests/live/test_full_stack_uaas.py`.

## Rules that stay in force

- Mock output is never presented as UAAS validation.
- "Validated by UAAS" appears only for a real result bound to the exact report version.
- A standalone approval is never converted into a verified designation. Verification needs a new validation of the same content, and then the verified release gate.
