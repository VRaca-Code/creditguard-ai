# Changelog

All notable changes to CreditGuard AI. Versions follow semantic versioning. Until 1.0 the API may change.

## [Unreleased] - M1 LLM-02 standalone live acceptance

### Fixed

- Preserve original source document text and policy hash integrity.
- Return expected authentication and authorization errors through FastAPI.
- Verify unauthorized approval rejection and unchanged workflow state.
- Respect optional LangGraph dependencies in base CI.

### Verified

- Local offline regression: 589 passed, 14 skipped, 11 warnings.
- All 18 GitHub CI checks passed at commit `6a3ef0f`.
- Live workflow #4 passed in 1 minute 16 seconds.
- Real OpenAI underwriting through LangChain and LangGraph.
- PostgreSQL business persistence and checkpoints.
- All five financial ratios independently recalculated correctly.
- 40 successful governed tool executions; no recorded errors.
- Authenticated standalone human approval and PDF/JSON exports.
- Execution evidence integrity hash independently recomputed.
- Original evidence files archived with SHA-256 fingerprints.

### Remaining

- LLM-02 merge and post-merge verification.
- Restricted synthetic-data portfolio deployment.
- Deployment security, audit attribution and recovery assurance.

Independent validation: NOT_PERFORMED.
UAAS remains deferred by design.
No release version change.

Evidence: [LLM-02 acceptance results](docs/evidence/llm-02/ACCEPTANCE_RESULTS.md).

## [Unreleased] - M1 LLM-01 development

### Added

- OpenAI Responses API compatibility.
- Configurable request timeout and reasoning effort.
- Request-specific output token budgets.
- Concurrent provider configuration isolation.
- Provider compatibility and SDK payload regression tests.

### Verified

- GPT-6.2 Sol live API and LangChain inference.
- Native strict structured output and live tool calling.
- Local backend regression: 560 passed.
- PostgreSQL regression: 573 passed.
- GitHub CI runs #18 and #19: all 18 checks passed.
- M0 post-merge CI on main: run #17 passed.

### Corrected

- Preserve source-backed facility inclusion evidence.
- Reject negated or unconfirmed facility inclusion.
- Record material facility evidence gaps in structured reports.
- Prevent model selection from suppressing deterministic observations.
- Strengthen live financial integrity acceptance tests.

### Final LLM-01 technical verification

- Targeted offline regression: 10 passed.
- Full local offline regression: 570 passed.
- Live OpenAI regression: 3 passed in 51.14 seconds.
- Normal Atlas assessment: 18.52 seconds, all five ratios correct.
- Successful live evidence archived with SHA-256 fingerprints.
- Final GitHub CI runs #22 and #23 passed all 18 checks.
- PostgreSQL regression: 583 passed, 1 skipped.
- PR #2 merged at `0a9ff6b`; post-merge CI #24 passed.

### Remaining


- LLM-02 tracked in the subsequent entry above.
- Recovery assurance and external testing security.

Independent validation remains NOT_PERFORMED.
UAAS integration remains deferred by design.

Evidence: [LLM-01 verification results](docs/evidence/llm-01/VERIFICATION_RESULTS.md).

## [Unreleased] - GitHub M0 development

### Added

- Four dependency lockfiles for reproducible dependency installation.
- PostgreSQL catalogue tests covering SQLAlchemy metadata and
  pgvector columns.
- Separate PostgreSQL checkpoint database in CI.
- GitHub M0 acceptance evidence and updated development statuses.

### Fixed

- Alembic package import path.
- CI shell failure propagation through pipelines.
- SQLAlchemy metadata alignment with PostgreSQL migrations.
- Missing pgvector and JWT dependencies.
- Windows portability of PostgreSQL test helpers and abrupt
  process termination tests.
- LangGraph and standalone acceptance test configuration.
- Frontend dependency security findings.
- Next.js type generation and Playwright typing.
- Browser harness module resolution and build diagnostics.

### Verified

- All nine GitHub Actions jobs passed at commit `9ab0004`.
- PostgreSQL regression: 545 passed, 1 skipped, 1 warning.
- Alembic upgrade and schema check passed.
- LangGraph and standalone acceptance: 43 passed.
- Browser regression: 21 passed.
- Next.js production build, component and library tests passed.
- Docker Compose integrated deployment passed.
- Standalone deterministic underwriting: 14 of 14 checks passed.
- Real Next.js Playwright integration: 3 passed.
- Dependency audit gates passed.

### Remaining

- M0 accepted on main at `71632aa`; post-merge CI #17 passed.
- Live LLM model availability and compatibility verification.
- Full live underwriting with recorded execution evidence.
- Further LangGraph recovery assurance.
- Production security and deployment hardening.
- Legacy implementation retirement after full acceptance.

Independent validation remains NOT_PERFORMED.
UAAS integration remains deferred by design.

No release version change. This is not a v1.0 release.

Evidence: [GitHub M0 acceptance results](docs/evidence/github-m0/ACCEPTANCE_RESULTS.md).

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
