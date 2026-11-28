# Deployment

**Status at v0.9.0:** defined, not executed.
- The Compose file validates with `docker compose config`.
- No image has been built and the stack has not run (no Docker daemon in the build environment).
- The work is tracked as backlog DOCK-01.

CreditGuard is not production ready (`docs/PRODUCTION_READINESS.md`).

## Full standalone stack (Docker Compose)

`docker-compose.yml` runs four services. None of them needs UAAS (`VALIDATOR_MODE=not_performed`).

| Service | Image | Role |
| --- | --- | --- |
| `db` | `pgvector/pgvector:pg16` | PostgreSQL with pgvector, for the business database and the LangGraph checkpoints |
| `migrate` | backend image | runs `alembic upgrade head`, then exits. The API starts only after it succeeds |
| `api` | `Dockerfile` (FastAPI, uvicorn) | `creditguard.api.fastapi_app:create_app`, with `ORCHESTRATOR=langgraph` and `CHECKPOINTER=postgres` |
| `web` | `web/Dockerfile` (Next.js standalone) | the Next.js frontend on port 3000. `/api` and `/oidc` are proxied to `api` |

```bash
sh scripts/lock.sh                 # once, with registry access: hash-pinned lockfiles (commit them)
cp .env.example .env               # then edit .env:
#   POSTGRES_PASSWORD=<long random>      required: Compose refuses to start without it
#   CREDITGUARD_UAAS_TOKEN=<long random> required: Compose refuses to start without it
#   OPENAI_API_KEY=...                   for the default LLM_PROVIDER=langchain_openai, LLM_MODEL=gpt-6.2-sol
#   or LLM_PROVIDER=deterministic        for an offline smoke run (labelled deterministic, not live)
docker compose up --build -d --wait
python scripts/smoke_underwriting.py --base http://localhost:8000 --mode langgraph
open http://localhost:3000         # AUTH_MODE=demo: sign in as a synthetic user
```

The API refuses to start if `LLM_PROVIDER` names a live provider and its key is missing. It never falls back
to the deterministic provider.

The backend image installs only from `requirements-langgraph.lock` (`--require-hashes`) and does not build
without it. The web image uses `npm ci` with `web/package-lock.json`.

`docker-compose.demo.yml` includes `docker-compose.yml` and exists for older instructions only.

## Local development (no Docker)

```bash
pip install -r requirements.txt    # add requirements-langgraph.txt for LangGraph
make dev                           # http://localhost:8000/app/ (legacy UI), demo sign-in, deterministic provider
```

## Database

- **Development and tests:** SQLite (`CREDITGUARD_DB_PATH`).
- **Primary business database:** PostgreSQL, selected with `DATABASE_URL=postgresql://...`.
- **Migrations:** `alembic upgrade head`, or `python -m creditguard.persistence.migrate <url> [--with-pgvector]`.
  The service refuses an unmigrated database.
- **pgvector:** migration `0002_pgvector` needs the `vector` extension, so use the pgvector image. Without it,
  semantic retrieval reports itself as unavailable and keyword retrieval still answers.

## Production configuration (enforced at startup)

| Setting | Required value |
| --- | --- |
| `APP_ENV` | `production` |
| `VALIDATOR_MODE` | `not_performed` while UAAS is deferred: reports can only be approved as human-reviewed decision support, labelled not independently validated. `real` comes later, with UAAS. `mock` is refused |
| `AUTH_MODE` | `oidc`, with `OIDC_ISSUER`, `OIDC_AUDIENCE`, and either `OIDC_JWKS_URL` or `OIDC_JWKS_FILE` |
| `CREDITGUARD_API_TOKEN` | set |
| `SEED_DEMO_POLICY` | `false` |
| `UAAS_SUPPORTED_VERSIONS` | set |
| `LLM_PROVIDER`, `LLM_MODEL` and the provider key | a live provider, with its key from the secret store |
| Fault injection | refused |

Secrets come from the platform's secret store, never from the image or the repository. Keep the LLM keys, the
CreditGuard application and identity credentials, and the UAAS credentials separate.

## Deployment review checklist (before any pilot)

- [ ] Lockfiles committed, and `pip-audit` and `npm audit` clean (ENV-01, ENV-03)
- [ ] Every CI job green on `main` (ENV-02)
- [ ] Docker stack built and smoke-tested (DOCK-01)
- [ ] Live LLM run recorded (LLM-02)
- [ ] OIDC configured against the organisation's identity provider; demo issuer off
- [ ] Encrypted volumes or database encryption; backups and restore tested (SEC-01, `docs/OPERATIONS.md`)
- [ ] Outbound network restricted to the LLM provider and the identity provider (SEC-01)

## CI (`.github/workflows`)

**`ci.yml`** runs on every push and pull request:

| Job | What it does |
| --- | --- |
| `locked` | fails while any lockfile is missing |
| `lockfiles` | builds the lockfiles as an artifact |
| `lint-and-scan` | ruff syntax and undefined-name checks, `pip-audit`, `npm audit` |
| `backend-sqlite` | the backend suite on SQLite |
| `backend-postgres` | the backend suite on PostgreSQL with pgvector; skips not allowed |
| `langgraph` | the LangGraph suites with a PostgreSQL checkpointer; skips not allowed |
| `browser` | browser end-to-end tests; skips not allowed |
| `web` | type-check, tests and `next build` |
| `docker` | Compose up with random per-run credentials and the deterministic provider, a smoke run, then Playwright |

**`live.yml`** is run manually and uses repository secrets. It runs the live LLM suites with OpenAI by default
(`vars.LLM_PROVIDER`, `vars.LLM_MODEL`); a BLOCKED result fails the job.

None of these jobs has run yet. See `docs/GITHUB_SETUP.md`.
