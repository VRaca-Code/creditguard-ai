# API

Starlette application (`creditguard/app.py`, `api_extra.py`, `api_cases.py`). FastAPI is BLOCKED (not installable
here), so there is no generated OpenAPI page. This file is the reference.

- **Authentication:** `Authorization: Bearer <token>`.
  - `AUTH_MODE=oidc`: tokens from the identity provider.
  - `demo`: tokens from `/oidc/token`.
  - `legacy`: `CREDITGUARD_API_TOKEN`, development only.
- **Organisation scope:** every `/api/*` route is scoped to the caller's organisation; another organisation's
  record answers 404.
- **Errors:** `{"error": "..."}`, plus a `correlation_id` on control errors (413, 429).
- **Response headers:** `X-Correlation-ID`, CSP and `Cache-Control: no-store` on every response.

| Method and path | Permission | Purpose |
| --- | --- | --- |
| GET `/health`, `/healthz` | none | liveness |
| GET `/ready` | none | database, identity keys, frontend |
| GET `/metrics` | none (authenticated in production) | Prometheus text |
| POST `/uaas/invoke` | UAAS token | Interface A |
| GET `/oidc/.well-known/openid-configuration`, `/oidc/jwks.json`, `/oidc/users`; POST `/oidc/token` | none, demo only | local demo identity provider |
| GET `/api/v1/me` | any | identity, roles, permissions |
| GET `/api/v1/config` | any | modes and versions; never secrets |
| GET `/api/v1/dashboard` | report.read | counts, outcomes, coverage, recent activity |
| POST `/api/v1/assessments` `{task, documents[], demo_fault?, seed?}` | case.prepare (`demo_fault` also needs fault.inject) | run and store versions; validate only when a validator is configured (default: not performed, state `STANDALONE_REVIEW`) |
| POST `/api/v1/documents/extract` (multipart `files`) | document.upload | PDF, DOCX, XLSX, CSV and text, extracted as untrusted data |
| GET `/api/v1/reports?limit&offset&state&case_id` | report.read | list |
| GET `/api/v1/reports/{id}` | report.read | full version |
| PATCH `/api/v1/reports/{id}` | report.read | always 409: validated text cannot be edited |
| GET `/api/v1/reports/{id}/tool-executions` | report.read | instrumentation records with findings |
| GET `/api/v1/reports/{id}/validation/raw` | validation.raw | raw validator response and binding |
| GET `/api/v1/reports/{id}/export.json`, `/export.pdf` | report.export | 20-section exports; section 2 states the independent validation status |
| POST `/api/v1/reports/{id}/revalidate` | report.revalidate | validate again |
| POST `/api/v1/reports/{id}/commentary` `{text, kind?}` | report.commentary | unvalidated reviewer notes; `kind` is `comment`, `correction` or `information_request` |
| POST `/api/v1/reports/{id}/standalone-approval` `{acknowledge_not_validated: true, note?}` | report.standalone_approve, and not the preparer | approve a `STANDALONE_REVIEW` version as human-reviewed decision support, **not independently validated**; never a release |
| GET `/api/v1/evidence-exports`, `/api/v1/evidence-exports/{id}[?download=1]` | evidence.export | execution evidence (not a validation report); see `docs/EXECUTION_EVIDENCE_CONTRACT.md` |
| POST `/api/v1/reports/{id}/release` `{acknowledged[]}` | report.release, and not the preparer | the verified release gate (needs a real, bound UAAS result in real mode) |
| GET `/api/v1/runs/{run_id}` | report.read | all versions of a run |
| GET, POST `/api/v1/policies`; POST `/api/v1/policies/{id}/{version}/approve` | policy.read, policy.register, policy.approve (not the registrar) | trusted policy registry |
| GET `/api/v1/audit?type&case_id&limit&offset` | audit.read | chronological audit trail |
| GET `/api/v1/evaluations`; POST `/api/v1/evaluations/run` | evaluation.read, evaluation.run | measured results (mock and real kept apart) |
| GET `/api/v1/stress-tests/defaults`; POST `/api/v1/stress-tests` `{report_id, scenarios?}` | stress.run | deterministic scenarios |
| GET `/api/v1/validation/status` | any | validator mode (`not_performed`, `mock` or `real`), statement, host, credential presence, versions, Interface A |
| GET `/api/v1/workflow/topology` | any | LangGraph topology |
| POST `/api/v2/cases[?stream=1]`, GET `/api/v2/cases/{tid}`, `/history`; POST `/review`, `/cancel`, `/recover` | as v1 | LangGraph case workflow; 501 when LangGraph is not installed |
