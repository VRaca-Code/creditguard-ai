# Installation

## Requirements

| Component | Version | Needed for |
| --- | --- | --- |
| Python | 3.11 or later (CI uses 3.12) | backend |
| Node.js | 22 | Next.js UI (`web/`) and rebuilding the legacy UI |
| PostgreSQL | 16, with pgvector for semantic retrieval | primary database (SQLite works for development) |
| Docker with Compose v2 | recent | full stack |

## 1. Backend only (offline, deterministic provider)

```sh
git clone <your private repository URL> creditguard-ai && cd creditguard-ai
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
make test                     # offline suites; skips are listed with their reasons
make dev                      # http://localhost:8000/app/ — demo sign-in, validation not performed
python scripts/seed_demo.py   # eight synthetic scenarios
```

Once lockfiles exist (backlog ENV-01), install with
`pip install --require-hashes -r requirements.lock` instead.

## 2. LangGraph, LangChain, FastAPI, PostgreSQL drivers

```sh
pip install -r requirements-langgraph.txt     # or: --require-hashes -r requirements-langgraph.lock
CREDITGUARD_REQUIRE_LANGGRAPH=1 python -m pytest -q -rs tests/lg_workflow tests/acceptance
```

## 3. PostgreSQL

```sh
docker run -d --name cg-pg -e POSTGRES_PASSWORD="$(openssl rand -hex 16)" -p 5432:5432 pgvector/pgvector:pg16
export DATABASE_URL=postgresql://postgres:<password>@localhost:5432/postgres
alembic upgrade head                          # or: python -m creditguard.persistence.migrate "$DATABASE_URL" --with-pgvector
CREDITGUARD_TEST_BACKEND=postgres PG_TEST_URL="$DATABASE_URL" make test
```

Without `PG_TEST_URL`, the PostgreSQL tests start a private cluster from local server binaries if they are
installed.

## 4. Live LLM

OpenAI is the primary provider and Anthropic the alternative. Set keys in your shell or in `.env`, never in a
tracked file.

```sh
export LLM_PROVIDER=langchain_openai LLM_MODEL=gpt-6.2-sol OPENAI_API_KEY=...
# alternative: export LLM_PROVIDER=langchain_anthropic LLM_MODEL=claude-sonnet-5-5 ANTHROPIC_API_KEY=...
make dev
LIVE_LLM=1 LIVE_LLM_PROVIDERS=langchain_openai python -m pytest -q -rs tests/live/test_live_llm.py
```

The API refuses to start if the key for the chosen provider is missing. `gpt-6.2-sol` is the proposed initial
model; if it is not available to your account, set `LLM_MODEL` to a model that is, and record the change in
backlog item LLM-01.

## 5. Frontends

**Legacy React UI** (working). It is prebuilt into `creditguard/static/app` and served at `/app`. To rebuild:

```sh
cd frontend && npm ci && npm run build
```

**Next.js UI** (target, build not yet verified):

```sh
cd web && npm ci && npm run typecheck && npm test && npm run build
BACKEND_URL=http://localhost:8000 npm start   # http://localhost:3000
```

## 6. Full stack with Docker

See `docs/DEPLOYMENT.md`. In short: create `.env` from `.env.example` and set `POSTGRES_PASSWORD`,
`CREDITGUARD_UAAS_TOKEN` and `OPENAI_API_KEY`. For an offline smoke run, set `LLM_PROVIDER=deterministic`
instead of the key. Then run `docker compose up --build -d --wait`.

## Configuration reference

`.env.example` documents every setting. These are the key ones:

| Setting | Default in code | Notes |
| --- | --- | --- |
| `LLM_PROVIDER` | `deterministic` | `langchain_openai` (primary), `langchain_anthropic`, `openai_compatible`, `anthropic` |
| `LLM_MODEL` | per provider | `gpt-6.2-sol`, `claude-sonnet-5-5`, or `deterministic-offline-v1` |
| `VALIDATOR_MODE` | `not_performed` | keep it; UAAS is deferred by design |
| `AUTH_MODE` | `legacy` | `demo` for local sign-in; production requires `oidc` |
| `DATABASE_URL` | empty (SQLite) | `postgresql://...` |
| `ORCHESTRATOR` | `auto` | `langgraph` when installed, otherwise the legacy graph |
