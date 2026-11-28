# Security

**Implemented and tested** (`tests/security`, `tests/test_api_extra.py`, the browser tests, earlier regressions):

- **Identity:**
  - OIDC-compatible bearer JWTs (RS256, ES256, PS256), verified with `iss`, `aud`, `exp`, `nbf` and `kid`
  - `alg=none` and HMAC-with-public-key are rejected
  - JWKS only from the issuer's host over HTTPS (SSRF guard)
  - production requires `AUTH_MODE=oidc`; the demo issuer is disabled in production
- **Roles:** administrator, credit_analyst, underwriter, risk_reviewer, policy_administrator, auditor. A
  permission matrix (`security/identity.py`) is enforced on the server for every route.
- **Organisation isolation:** every read and action is scoped to the caller's organisation; other organisations'
  records answer 404.
- **Separation of duties:**
  - the preparer cannot approve their own assessment
  - a policy registrar cannot approve their own policy
  - the reviewer identity comes only from the verified token
- **Report integrity:**
  - validated text cannot be edited
  - commentary is stored separately and never validated
  - a payload hash binds each validation; release re-checks under current rules
  - a mock PASS cannot satisfy production
- **Tools:** every call goes through the pre-execution guard (permission, schema, case, document existence,
  approval, loop limits). Blocked requests are recorded.
- **Untrusted documents:**
  - instructions in documents are never followed: architectural controls, not prompts
  - policy-like uploads never become policy
  - figures must be on the cited page
  - file type and size limits apply on upload
- **Requests:**
  - size limit (`MAX_REQUEST_BYTES`)
  - per-client rate limit (`RATE_LIMIT_PER_MINUTE`)
  - CSP (`script-src 'self'`, `frame-ancestors 'none'`), nosniff, no-referrer, HSTS on HTTPS,
    `Cache-Control: no-store` on the API
  - SQL uses bound parameters only
  - errors carry no stack traces
- **Secrets:** environment variables or a secret store only. UAAS, LLM, application and identity credentials are
  separate. `/api/v1/config` and Settings never return secret values.
- **Logs:** one JSON line per request, without bodies, documents or financial values.
- **Bearer tokens:** stored in `sessionStorage`. CSRF does not apply to bearer-token APIs.

**Defined, not executed:** `pip-audit` and `npm audit` in CI.

**Not yet:**
- storage encryption configuration (use encrypted volumes and database TDE)
- a document store outside the database
- restricted outbound network policy at deployment level

See `THREAT_MODEL.md`.
