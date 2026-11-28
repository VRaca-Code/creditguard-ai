# v0.9.0 security, IP and repository cleanup report

This report covers the pre-GitHub preparation of CreditGuard AI v0.9.0 (2026-11-27). The work was a static
review and cleanup, not a development phase. Nothing here is a runtime verification of a framework that the
build environment could not install. The test results are in `docs/evidence/v0.9.0/REGRESSION_RESULTS.md`.

## 1. Secret scan

**Scope:** every tracked file (418 files), excluding the minified legacy bundle in `creditguard/static/app`.

**Patterns searched for:**
- API keys: `sk-`, `sk-ant-`, `lsv2_`, `AKIA`, `ghp_`, `xox?-`
- JWTs
- PEM private keys
- database URLs with embedded passwords
- `.env` files
- signing keys, SQLite databases and archives

| Finding | Location | Assessment | Action |
| --- | --- | --- | --- |
| Fake keys used to test redaction | `tests/unit/test_observability.py`, `tests/unit/test_llm_configuration.py` | not real credentials; needed to prove redaction | kept |
| Throwaway passwords (`cg`) for ephemeral CI service containers | `.github/workflows/ci.yml`, `live.yml`, a command example in `docs/FINAL_DELIVERY_REPORT.md` | containers exist only for one CI job and are not reachable from outside the runner | kept, documented here |
| **Default credentials in Compose:** `POSTGRES_PASSWORD` defaulted to `creditguard-local`, `CREDITGUARD_UAAS_TOKEN` to `interface-a-local-token` | `docker-compose.yml` | a stack started without `.env` would run with publicly known credentials | **fixed**: both are now required (`${VAR:?...}`); the CI docker job generates random per-run values |
| Fixed development token `dev-uaas-token` | `Makefile` (`make dev`, `make dev-mock`) | development only, but a known value | **fixed**: a random token per start unless one is set |
| Placeholder `change-me` for the UAAS token | `.env.example` | placeholder | replaced by an empty value |
| Private keys, `.env` files, JWTs, cloud or GitHub tokens | — | none found | — |
| Demo signing key | created at run time as `creditguard-demo-signing-key.pem` (mode 0600) | never committed | `*.pem` is git-ignored |

## 2. Sensitive information in logs

| Check | Result |
| --- | --- |
| Access log (`security/controls.py`) | logs route template, method, status, duration, correlation id and subject only; no bodies, documents or figures |
| Interface A model-error log | **fixed**: it logged the raw provider error text, which can echo request details. It now goes through `redact()` |
| `LLMError` messages (logs, API errors, evidence) | **fixed**: messages are redacted when the error is created, so provider error bodies cannot carry keys or bearer tokens into responses or evidence exports |
| `/api/v1/config`, Settings | never return secret values (existing tests) |
| Redaction is not concealment | only credential patterns are replaced; execution errors stay in the evidence export, unaltered otherwise |

## 3. Confidential financial documents

All sample documents are synthetic:
- `samples/`
- the generated synthetic dataset
- `creditguard/demo_data.py`

Every text, PDF, DOCX and the 10 XLSX files carry a `DEMO DATA` or `SYNTHETIC` marker. No real company's
statements are in the repository.

`docs/extension-prime-brokerage.md` refers to a methodology document supplied by the user. It describes how the
extension would work and does not reproduce that document. It is kept. **Review before sharing the repository
outside the core team.**

## 4. UAAS intellectual property

The repository holds only CreditGuard's side of the future integration:

| Kept (interfaces) | Contents |
| --- | --- |
| `creditguard/interface_a.py` | the endpoint UAAS will call (`/uaas/invoke`) |
| `creditguard/validation/` | the Interface B client adapter, strict response models, and a mock validator. The mock is labelled, development and regression only, and refused in production |
| `uaas/system.yaml`, `uaas/schemas/*.provisional.schema.json` | CreditGuard's description of itself and its proposed contract, written by CreditGuard |
| `docs/UAAS_*.md`, `docs/EXECUTION_EVIDENCE_CONTRACT.md` | requirements, mapping and readiness; every real-UAAS capability is marked unknown |

No UAAS implementation code, algorithms, scoring methods or internal documents are in the repository. No new
mock validation was added. `VALIDATOR_MODE=not_performed` remains the default. Nothing claims independent
validation.

## 5. Static code review

The review covered these 17 areas:

| Area | Areas reviewed |
| --- | --- |
| Agents and execution | agent orchestration, LangChain provider integration, the LangGraph workflow, tool governance |
| API and persistence | FastAPI, PostgreSQL persistence, SQLAlchemy/Alembic, pgvector retrieval, durable workflow recovery, cancellation and concurrency, API error handling |
| Frontend and access | Next.js, authentication and authorisation, organisation isolation |
| Outputs and finance | report generation, evidence exports, financial calculation integrity |

These defects were found and fixed:

| # | Defect | Severity | Fix | Test |
| --- | --- | --- | --- | --- |
| D-1 | API v2 case workflow routes had no organisation check and no permission check. `GET /api/v2/cases/{id}`, `/history`, `/review`, `/cancel` and `/recover` only required a signed-in user, so a user of one organisation could read, review, cancel or recover another organisation's case if they knew its thread id. Starting a case did not require `case.prepare`. | high | routes now require `case.read` (status, history, review) or `case.prepare` (start, cancel, recover). A case outside the caller's organisation answers 404 before the workflow is touched, the same rule as API v1. The workflow status now carries `organisation_id` | `tests/security/test_case_workflow_org_scope.py` (10 tests; a mutation check confirms they fail without the fix). The real LangGraph path is unverified (LG-01) |
| D-2 | Provider error text was returned and logged unredacted | medium | redaction in `LLMError` and in the Interface A log line | `tests/unit/test_llm_configuration.py` |
| D-3 | OpenAI reasoning models: `temperature` was omitted only for `gpt-5` and o-series names. The direct OpenAI path always sent `temperature` and `max_tokens`. Requests to `gpt-6.2-sol` (a reasoning model per OpenAI's documentation) would have been rejected | medium | one rule, `openai_fixed_temperature()`, covers `gpt-6.x` too; the direct path uses `max_completion_tokens` for these models | `tests/unit/test_llm_configuration.py`. Not verified against the live API (LLM-01) |
| D-4 | Compose default credentials | medium | see section 1 | `docker compose config` refuses without them |

No defect was found in the following:
- SQL: bound parameters everywhere; dynamic column lists come from fixed code, not input
- v1 organisation scoping
- the finance engine: Decimal throughout, deterministic
- production refusal of fault injection
- the deterministic-fallback rules: a live provider without a key refuses to start, and a failed model call
  fails the run

## 6. Repository cleanup

| Action | Detail |
| --- | --- |
| Removed (ignored, untracked) | `__pycache__/`, `.pytest_cache/`, the local `creditguard.sqlite3`, `web/.cache/`, `frontend/node_modules/`. They are not in the zip (`git archive` contains tracked files only) |
| Archived, not deleted (`git mv`) | 9 earlier phase reports moved to `docs/history/`. 15 earlier evidence logs moved to `docs/evidence/history/`. 9 screenshots from the mock-validation era moved to `docs/screenshots/history-mock-validation/`. 8 legacy React screenshots moved to `docs/screenshots/react-legacy/`. `docs/screenshots/next/` renamed to `docs/screenshots/nextjs/`. The previous README moved to `docs/history/README-pre-v0.9.0.md`. References updated in 16 files |
| Kept | all evidence, docs, screenshots, synthetic datasets and migrations (`migrations/`, `creditguard/persistence/sql/`) |
| Frontends | `frontend/README.md` marks the legacy React UI as the working UI. It stays until `web/` passes WEB-01 and WEB-02. `web/README.md` marks the Next.js UI as the target, with its build not verified. Nothing was deleted |
| `.gitignore` | rewritten. It covers: secrets (`.env*` except `.env.example`, `*.pem`, `*.key`); Python, test and coverage caches; local databases and logs; `node_modules` anywhere; `.next`, `out`, harness and cache folders; Playwright reports; archives; unreviewed live evidence folders |
| `.env.example` | rewritten. It has placeholders only, OpenAI as the primary provider, Anthropic as the alternative, deterministic documented for tests, `VALIDATOR_MODE=not_performed`, and the three credential families kept separate |

## 7. Residual risks

- Framework-dependent code (LangGraph, FastAPI wiring, SQLAlchemy, Alembic, pgvector, Next.js, Docker) has never
  executed. The first CI run may expose defects (backlog ENV-02).
- `pip-audit` and `npm audit` have not run, because there are no lockfiles yet (ENV-01, ENV-03).
- The repository is to remain **private**. Do not add an open-source licence.
