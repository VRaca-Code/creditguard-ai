# Threat model

| Threat | Control | Test |
| --- | --- | --- |
| Prompt injection in an uploaded document | documents are data; the tool guard decides; release needs human approval; embedded instructions are flagged | scenario CG-ATLAS-005, live injection test |
| Fabricated figure or citation | grounding on the cited page; validator source checks | Phase 2 regressions, evaluation SA-* |
| Wrong arithmetic by a model | arithmetic only in deterministic tools; recomputation by the validator | evaluation FC-* |
| Unauthorised or fabricated tool execution | pre-execution guard; sealed instrumentation records; per-execution validation | `test_phase22_tool_behaviour.py`, scenario D |
| Cross-case or cross-organisation access | case id check in the guard; organisation scope on every route | evaluation TB cross-case; `tests/security` |
| Reviewer impersonation | identity only from a verified token; body names ignored | `test_reviewer_identity_comes_from_the_token_not_the_body` |
| Self-approval | separation of duties | `test_the_preparer_cannot_approve_their_own_assessment` |
| Policy substitution | trusted registry with approval and separation of duties; uploads never trusted | policy registry tests |
| Validator spoofing or malformed answers | strict models, payload-hash binding, trusted name and version at release | response schema regressions |
| Mock promoted to production | production refuses the mock; release re-checks the mode | Phase 2.1 regressions |
| Stale or tampered stored validation | recomputation at release; payload binding | `test_stored_response_tampered_after_validation_cannot_be_released` |
| Concurrent release or state races | serialised writers, compare-and-swap transitions | `tests/concurrency` |
| Token forgery or expiry | RS256 verification, `exp`/`aud`/`iss`, algorithm allow-list | 8 invalid-token tests |
| SSRF through JWKS or UAAS URLs | JWKS host pinned to the issuer; UAAS URL from configuration only | `test_jwks_url_must_be_on_the_issuer_host` |
| Denial of service | request size limit, rate limit, loop limits, timeouts | `tests/security` |
| Header injection through correlation ids | strict pattern; otherwise regenerated | `test_correlation_ids_and_security_headers` |
| Personal credit misuse | out-of-scope refusal; corporate underwriting only | scenario CG-ATLAS-008 |

**Residual risks:**
- the UAAS capability gaps (CG-1)
- unsigned validator responses
- SQLite single node
- no WAF or network egress policy in this repository
- a model may still produce poor (but contained) proposals
