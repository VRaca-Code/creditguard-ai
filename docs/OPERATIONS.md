# Operations

**Health:**
- `/health`: liveness.
- `/ready`: database, identity signing keys and frontend; answers 503 when not ready.
- `/metrics`: Prometheus format, with request counts and latency per route template, plus application events.

**Logs:** one JSON line per request on the logger `creditguard.access`, with method, route, status, duration,
`correlation_id` and principal `sub`. No bodies or financial values are logged. Pass `X-Correlation-ID` from the
gateway to join logs across services. UAAS requests carry `X-Correlation-ID: <run>-v<version>` and an
`Idempotency-Key` (the payload hash).

**Tracing:** LangSmith with `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`. It is optional, and the application
and UAAS work without it. LangSmith is observability, never validation. OpenTelemetry API hooks are kept.

**Backup and restore:** see `DATABASE.md`.
- SQLite: online `.backup`.
- PostgreSQL checkpoints: `pg_dump`.
- Keep the demo signing key out of backups shared outside the environment.

**Incidents:**
- **Validator unavailable:** reports hold (VALIDATION_UNAVAILABLE). Use `POST /api/v1/reports/{id}/revalidate`
  once UAAS is back. Never release around the gate.
- **Suspected tampering:** the release gate refuses on a hash mismatch. Export the report JSON and the raw
  validation for investigation (auditor role).
- **Identity provider rotation:** the verifier refetches the JWKS at most once a minute on an unknown `kid`.

**Rollback:** deploy the previous image tag. Database changes so far only add columns, which is
backward-compatible.

**Retention:** report versions, validations and audit records are kept indefinitely by default. Configure
retention per institutional policy before production (not implemented).
