# Changelog

All notable changes to CreditGuard AI. Versions follow semantic versioning. Until 1.0 the API may change.

## [0.9.0] — 2026-11-27 — pre-release baseline for the private GitHub repository

This is the first version kept on GitHub. It is **not v1.0** and **not production ready**. Version 1.0 requires:
- the integrated stack to run (LangGraph, FastAPI, PostgreSQL with pgvector, Next.js, Docker)
- one live LLM underwriting run, recorded as evidence

See `docs/GITHUB_DEVELOPMENT_BACKLOG.md`, milestone M1.

### Included (from the earlier development phases)
- **Agents:** six agents (orchestrator, document, research, financial, risk, reporting) with the tool registry and
  a pre-execution guard. Each tool call leaves a sealed execution record.
- **Finance and policy:**
  - deterministic Decimal finance engine: ratios and stress tests
  - approved credit-policy registry with two-person approval
  - non-binding policy observations only
- **Workflow:**
  - standalone human review: comment, correct, request information, approve as decision support
  - immutable released reports, versioning, audit trail
  - durable workflow stages, SIGKILL recovery and durable cancellation
- **Persistence and retrieval:**
  - SQLite and PostgreSQL persistence, normalised projections and SQL migrations
  - keyword and trigram evidence retrieval; pgvector path
- **Identity:** OIDC-compatible authentication, a demo issuer, six roles, organisation isolation and
  separation of duties.
- **Exports:** the 20-section PDF and JSON report export, and the execution evidence export.
- **Frontends:**
  - legacy React UI (working, served at `/app`)
  - Next.js target UI (implemented, not build-verified)
- **UAAS interfaces kept for later:** Interface A, the Interface B adapter, and provisional schemas.
  Independent validation is deferred by design.

### Changed in 0.9.0
- **OpenAI is the primary live LLM provider:**
  - `LLM_PROVIDER=langchain_openai` with `LLM_MODEL=gpt-6.2-sol`, the proposed initial model. Its compatibility
    has not been verified live.
  - Anthropic (`langchain_anthropic`, `claude-sonnet-5-5`) is the alternative.
  - The code default remains `deterministic` for regression tests.
- OpenAI reasoning models (`gpt-5`, `gpt-6.x`, o-series) are sent without `temperature`. The direct path uses
  `max_completion_tokens`.
- Docker Compose has no default credentials: `POSTGRES_PASSWORD` and `CREDITGUARD_UAAS_TOKEN` are required.
- `make dev` uses a random Interface A token unless one is set.
- Repository reorganised:
  - earlier phase reports, evidence and mock-era screenshots moved under `history/` folders
  - new README, CONTRIBUTING, SECURITY, AGENTS, issue and pull-request templates
  - installation and GitHub setup guides, and the development backlog

### Fixed in 0.9.0
- **Organisation isolation and permissions on API v2 case workflow routes.** Status, history, review, cancel and
  recover now answer 404 for another organisation's case. They also require `case.read` or `case.prepare`.
- **Redaction of provider error messages.** Messages are redacted in `LLMError` and in the Interface A log, so
  keys or bearer tokens cannot reach logs, responses or evidence.

### Not verified in 0.9.0
These have not been executed:
- LangGraph and LangChain
- the FastAPI wiring
- SQLAlchemy, Alembic and psycopg
- pgvector
- `next build`, Vitest, and Playwright against Next.js
- the Docker stack
- the live LLM providers
- LangSmith
- dependency lockfiles and audits

### Not performed
- UAAS independent validation (deferred by design; `VALIDATOR_MODE=not_performed`).
