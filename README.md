# CreditGuard AI

**Agentic corporate credit underwriting — decision support for human underwriters.**

Version **0.9.0** (pre-release baseline). Proprietary; private repository. Not production ready.

CreditGuard AI reads a company's financial documents, extracts the figures with source citations, calculates
credit ratios with deterministic Python tools, applies an approved credit policy, and drafts a **non-binding
policy observation**. An authenticated human reviewer then comments, corrects, requests information or
approves it as decision support. CreditGuard never makes a binding lending decision.

> BUILD THE AGENT FIRST. INDEPENDENTLY VALIDATE IT LATER.

**Independent validation: not performed.** CreditGuard runs standalone (`VALIDATOR_MODE=not_performed`).
Validation by the UAAS platform is deferred by design. The integration interfaces and the execution evidence
export are in place for it. No screen, export or document in this repository claims that CreditGuard has been
independently validated.

All companies, people and figures in this repository are synthetic and marked `DEMO DATA` or `SYNTHETIC`.

## Current GitHub development status - 2026-12-01

The integrated standalone platform has passed offline and live
underwriting acceptance on GitHub Actions. M0 and LLM-01 are
accepted on main. LLM-02 passed live acceptance at commit `6a3ef0f`.

| Component | Current verification status |
| --- | --- |
| Dependency lockfiles | All four committed and installation verified |
| GitHub Actions | M0 and LLM-01 accepted on main; LLM-02 passed all 18 branch checks |
| FastAPI | Integrated execution passed |
| PostgreSQL, SQLAlchemy, Alembic | Regression and schema checks passed |
| pgvector | Regression passed |
| LangGraph | 43 workflow and acceptance tests passed |
| PostgreSQL checkpoints | Executed; further recovery assurance pending |
| Next.js | Production build and component tests passed |
| Browser regression | 21 tests passed |
| Docker Compose | Integrated deployment passed |
| Standalone underwriting | All 14 offline smoke checks passed |
| Real Next.js Playwright integration | 3 tests passed |
| Dependency security audits | Audit gates passed |
| Live LLM underwriting | OpenAI live standalone acceptance passed |
| Independent UAAS validation | NOT_PERFORMED |

See [GitHub M0 acceptance evidence](docs/evidence/github-m0/ACCEPTANCE_RESULTS.md)
for detailed results and limitations.

Live verification: [LLM-01](docs/evidence/llm-01/VERIFICATION_RESULTS.md)
and [LLM-02](docs/evidence/llm-02/ACCEPTANCE_RESULTS.md).

The original v0.9.0 status below is retained for historical reference.

CreditGuard is not yet v1.0 or production ready.
LLM-02 repository finalization, recovery assurance and remaining
acceptance requirements must be completed before the v1.0 release.
A restricted synthetic-data portfolio deployment is the next objective.

## Status at v0.9.0

| Area | Status |
| --- | --- |
| Agents, tool registry and guard, deterministic finance engine, policy registry, review lifecycle | implemented and tested |
| Persistence on SQLite and PostgreSQL 16 (schema, migrations, constraints, concurrency) | tested against a real PostgreSQL server |
| Durable workflow stages, SIGKILL recovery, durable cancellation | tested |
| Authentication (demo issuer, OIDC), RBAC, organisation isolation | tested |
| PDF / JSON report export, execution evidence export | tested |
| Legacy React UI (`frontend/`, served at `/app`) | working; tested in Chromium |
| Next.js UI (`web/`) | implemented; type-checked, bundled and rendered through a harness; **`next build` not run** |
| FastAPI application wiring, SQLAlchemy / Alembic, psycopg | implemented; **not executed** (packages unavailable) |
| LangGraph / LangChain orchestration, pgvector search | implemented; **not executed** (packages unavailable) |
| Live LLM underwriting (OpenAI primary, Anthropic alternative) | configured; **no live run yet** |
| Docker stack, hashed lockfiles | defined; **not built** (no Docker daemon, no package index) |
| UAAS independent validation | **deferred by design** |

The open items are tracked with acceptance criteria in
[`docs/GITHUB_DEVELOPMENT_BACKLOG.md`](docs/GITHUB_DEVELOPMENT_BACKLOG.md). Version 1.0 requires the integrated
stack and one live LLM underwriting run to have executed (backlog milestone M1).

## Architecture

```
 Browser ── legacy React UI (/app)  or  Next.js UI (web/, target)
    │  bearer JWT (demo issuer or OIDC)
    ▼
 API gateway (Starlette; FastAPI layer for typed v2 routes)
    identity · RBAC · organisation scope · rate and size limits · correlation ids · redaction
    │
 Orchestration: LangGraph StateGraph (legacy in-process graph for development)
    orchestrator → document → research → financial → risk → reporting agents
    every tool call through the registry guard; durable stage outputs; cancellation; recovery
    │                                        │
 LLM provider (configurable)              deterministic finance engine (Decimal)
    OpenAI (primary) · Anthropic             ratios, stress tests, policy limits
    deterministic (regression only)
    │
 Structured report · validation package · mandatory manifest · audit trail
    │
 VALIDATOR_MODE=not_performed  →  standalone human review (decision support, not independently validated)
 VALIDATOR_MODE=real (later)   →  UAAS Interface B, enforcement, verified release gate
    │
 PostgreSQL (business records, projections, evidence chunks, pgvector) · exports (PDF, JSON, evidence)
```

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/AGENT_DESIGN.md`](docs/AGENT_DESIGN.md).

## Quick start (offline, no keys)

Requires Python 3.11+. The legacy frontend is prebuilt.

```bash
pip install -r requirements.txt
make dev                          # deterministic provider, demo sign-in, validation not performed
python scripts/seed_demo.py       # eight synthetic scenarios
open http://localhost:8000/app/
```

The deterministic provider is labelled `deterministic-offline-v1` in every report and evidence export. It is
for regression tests and offline demos and is never presented as live LLM execution.

## Live LLM configuration

OpenAI is the primary provider. The configurable model `gpt-6.2-sol`
has passed live compatibility and standalone underwriting acceptance.
Live Anthropic verification remains pending.

```bash
export LLM_PROVIDER=langchain_openai LLM_MODEL=gpt-6.2-sol OPENAI_API_KEY=...      # primary
export LLM_PROVIDER=langchain_anthropic LLM_MODEL=claude-sonnet-5-5 ANTHROPIC_API_KEY=...   # alternative
```

- Keys come only from environment variables. Never commit them.
- A live provider without its key **refuses to start**; live execution never falls back to deterministic.
- A failed model call fails the run with an error status; it is never replaced by deterministic output.
- Each report records the provider, model ID, execution mode and prompt version actually used.
- Financial calculations remain deterministic Python regardless of the provider.

## Full stack (Docker)

```bash
cp .env.example .env      # set POSTGRES_PASSWORD, CREDITGUARD_UAAS_TOKEN, OPENAI_API_KEY
docker compose up --build -d
python scripts/smoke_underwriting.py --base http://localhost:8000 --mode langgraph
open http://localhost:3000
```

Compose refuses to start without `POSTGRES_PASSWORD` and `CREDITGUARD_UAAS_TOKEN`; there are no default
credentials. See [`docs/INSTALLATION.md`](docs/INSTALLATION.md) and [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Tests

```bash
make test                                             # everything without external services
CREDITGUARD_TEST_BACKEND=postgres make test           # the same suite on PostgreSQL
```

Skips are listed with their reasons (`-rs`) and never counted as passes. Original baseline results:
[`docs/evidence/v0.9.0/`](docs/evidence/v0.9.0/). Current GitHub results: [`docs/evidence/github-m0/`](docs/evidence/github-m0/). See [`docs/TESTING.md`](docs/TESTING.md).

## Repository layout

| Path | Contents |
| --- | --- |
| `creditguard/` | backend: agents, tools, finance engine, orchestration, persistence, API, security |
| `creditguard/static/app/` | committed build of the legacy React UI |
| `frontend/` | legacy React UI source (working; kept until `web/` is verified) |
| `web/` | Next.js target UI (build and integrated browser tests passed) |
| `migrations/` (Alembic), `creditguard/persistence/sql/` | database migrations |
| `uaas/` | UAAS integration interfaces: system manifest, provisional schemas |
| `samples/`, `creditguard/demo_data.py` | synthetic documents and scenarios |
| `tests/` | unit, regression, security, concurrency, PostgreSQL, durable, e2e, acceptance, opt-in live suites |
| `docs/` | architecture, guides, evidence, screenshots, backlog; `docs/history/` holds earlier phase reports |

## Documentation

| Topic | Files |
| --- | --- |
| Architecture and agents | `docs/ARCHITECTURE.md`, `docs/AGENT_DESIGN.md`, `docs/FINANCIAL_METHODOLOGY.md` |
| Installation, testing, deployment | `docs/INSTALLATION.md`, `docs/TESTING.md`, `docs/DEPLOYMENT.md`, `docs/OPERATIONS.md` |
| API and database | `docs/API.md`, `docs/DATABASE.md` |
| Security | `SECURITY.md`, `docs/SECURITY.md`, `docs/THREAT_MODEL.md`, `docs/SECURITY_AND_CLEANUP_REPORT.md` |
| UAAS interfaces (deferred) | `docs/UAAS_INTEGRATION_READINESS.md`, `docs/EXECUTION_EVIDENCE_CONTRACT.md`, `docs/UAAS_CAPABILITY_MATRIX.md` |
| Status and planning | `CHANGELOG.md`, `docs/GITHUB_DEVELOPMENT_BACKLOG.md`, `docs/PRODUCTION_READINESS.md`, `docs/TECHNICAL_DEBT.md` |
| Working on the repository | `CONTRIBUTING.md`, `AGENTS.md`, `docs/GITHUB_SETUP.md` |
| Demonstration | `docs/DEMO_GUIDE.md`, `docs/DEMO_SCRIPT.md`, `docs/DEMO_CHECKLIST.md` |

## Licence

Proprietary. All rights reserved. No open-source licence is granted.
