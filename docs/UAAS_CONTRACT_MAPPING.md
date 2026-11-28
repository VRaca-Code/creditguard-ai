# UAAS Interface B contract mapping

Provisional: built from the CreditGuard build specification. No UAAS OpenAPI document or source was available, so
**every field below must be confirmed** against the real contract. The strict response models live in
`creditguard/validation/schemas.py`; the request is built in `creditguard/validation/package.py`.

## Request: `POST {UAAS_VALIDATE_URL}`, bearer `UAAS_VALIDATE_TOKEN`, header `X-Correlation-ID`

| Field | Source in CreditGuard | Status |
| --- | --- | --- |
| `system_id`, `run_id`, `version`, `case_id` | service | provisional |
| `claims[]` {claim_id, field, value, currency, scale, period, citation {document_id, page, excerpt}} | `build_package` | provisional (`citation.excerpt`, `currency`) |
| `calculations[]` {calc_id, metric, result, unit, inputs[], tool_execution_id, fx_conversions} | `build_package` | provisional (`unit`, `fx_conversions`) |
| `documents[]` {document_id, sha256, pages[], period, unit_header, currency} | `DocumentStore` | provisional (`currency`) |
| `events[]` (the UAAS event vocabulary) | trace | from the UAAS spec |
| `tool_executions[]` (sealed records, `record_sha256`) | `ToolRegistry` instrumentation | **CreditGuard proposal (CG-1)** |
| `policy` {policy_id, version, thresholds, sha256, organisation_id, mandatory_calculations} | trusted registry | provisional |
| `report` {text, structured {figures, ratios, key_risks[], data_gaps, conclusion}} | `ReportModel` | provisional (`key_risks[]`) |
| `validation_manifest` {version "2", required[{item, category}]} | `with_manifest` | CreditGuard proposal |

## Response (strict; anything else is held)

| Field | Rule |
| --- | --- |
| `validation_id` | non-empty string |
| `validator` {name, version, mode real/mock} | name must be in `trusted_validator_names`, version in `UAAS_SUPPORTED_VERSIONS` at release |
| `payload_sha256` | 64 hex characters, equals the SHA-256 of the submitted payload |
| `status` | PASS, WARN, FAIL, BLOCK, INCONCLUSIVE, SKIP-NA, SKIP-ERR |
| `findings[]` | unique `finding_id`, `category`, `check`, `status`, `severity` (critical/high/medium/low/info), `subject` (non-empty object of scalars), `remediable` (boolean) |
| `counts` | optional; must match the findings |
| `gaps[]` | strings or {check, category, mandatory}; anything not in CreditGuard's optional list is mandatory |
| async | 202 {validation_id}, then polls answering 202 {validation_id, status} or 200 with the full response |

## How findings point at items

| Subject key | Manifest item |
| --- | --- |
| `claim_id` | `claim:<id>` |
| `calc_id` | `calc:<id>` |
| `tool_execution_id` | `exec:te-<n>` |
| `risk_id` | `risk:<id>` |
| `metric` | `policy:mandatory:<metric>` |
| `line: "Conclusion"` | `policy:conclusion` |

Authenticity: a response is bound by its payload hash and the validator's identity and version. Signed responses
(for example JWS) need agreement with UAAS. Until then, transport security (HTTPS and a bearer token) is the
authenticity mechanism.
