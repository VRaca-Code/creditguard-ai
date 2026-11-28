# Independent UAAS integration

THE AGENT GENERATES. UAAS INDEPENDENTLY VALIDATES. DETERMINISTIC ENFORCEMENT CONTROLS RELEASE. HUMANS RETAIN FINAL
AUTHORITY.

## Interface A: UAAS evaluates CreditGuard

UAAS calls `POST /uaas/invoke` with `CREDITGUARD_UAAS_TOKEN`. CreditGuard runs the agents and returns:
- the output and the trace (the event vocabulary)
- scenario ids and usage
- `X-UAAS-Fault-Applied` when controlled fault injection was requested (refused in production)

The system profile UAAS registers is `uaas/system.yaml`: agents, tools with versions, topology, and the LangGraph
`orchestration` section.

## Interface B: CreditGuard asks UAAS to validate each report version

`creditguard/validation/adapter.py`:
- **Requests:** bearer authentication, timeouts, async submission and polling.
- **Responses:** strict parsing (`schemas.py`); the payload hash binds the result to the exact submitted version.
- **Unavailable validator:** a timeout, 5xx or malformed response marks the result UNAVAILABLE, and the report is
  held. A successful validation is never simulated.

The enforcement gateway (`enforcement.py`) decides from the parsed response. At release, `service.release_gate`
re-runs it under current rules. A stored mock PASS can never satisfy production, which refuses to start with the
mock.

## Modes

| `VALIDATOR_MODE` | Who validates | Label shown everywhere |
| --- | --- | --- |
| `not_performed` (default) | Nobody: UAAS integration is deferred by design | "Independent validation: Not performed"; standalone review lifecycle (`UAAS_INTEGRATION_READINESS.md`) |
| `mock` (development and regression only) | CreditGuard's labelled stand-in | "Mock validation, not UAAS" |
| `real` | UAAS at `UAAS_VALIDATE_URL` | "Validator: UAAS"; "Validated by UAAS" only for a real, available, payload-bound result for that version |

See `UAAS_CONTRACT_MAPPING.md` (fields still to confirm) and `UAAS_CAPABILITY_MATRIX.md` (gaps).
