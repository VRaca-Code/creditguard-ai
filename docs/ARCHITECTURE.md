# CreditGuard AI architecture

THE AGENT GENERATES. UAAS INDEPENDENTLY VALIDATES. DETERMINISTIC ENFORCEMENT CONTROLS RELEASE. HUMANS RETAIN FINAL
AUTHORITY.

## Layers

| Layer | Code | Notes |
| --- | --- | --- |
| Identity and request controls | `creditguard/security/identity.py`, `creditguard/security/controls.py` | OIDC-compatible RS256 tokens (demo issuer for development), six roles, organisation scope, separation of duties; correlation ids, JSON logs, CSP, size and rate limits, metrics |
| API | `creditguard/app.py` (v1, Starlette), `creditguard/api_extra.py` (dashboard, audit, export, stress, evaluations), `creditguard/api_cases.py` (v2 case workflows), `creditguard/api/` (FastAPI layer: typed v2 routes and OpenAPI; mounts the Starlette app) | v2 case routes: start (optionally streamed as server-sent events), status, history, review, cancel, recover. They are scoped to the caller's organisation and need `case.read` or `case.prepare`. The FastAPI wiring is implemented but not executed (API-01) |
| Orchestration | `creditguard/orchestration/` (LangGraph); `creditguard/graph.py` (legacy) | `ORCHESTRATOR=auto` uses LangGraph when installed. The legacy graph stays until the LangGraph path has passed CI, then it is removed |
| Agents | `creditguard/agents.py`, `creditguard/llm_agents.py` | The six UAAS agent ids. Shared by both orchestrators through `classify_case`, `run_worker` and `finalise_report` |
| Models | `creditguard/llm.py`, `creditguard/lc_models.py` | **OpenAI is the primary live provider**: `langchain_openai`, default model `gpt-6.2-sol`, configurable with `LLM_MODEL`. **Anthropic is the alternative**: `langchain_anthropic`, `claude-sonnet-5-5`. **Deterministic** is the code default, for regression tests only. The direct HTTP providers are kept for now (LLM-04). A live provider without its key refuses to start; a failed call fails the run. The provider, model, execution mode and prompt version are recorded on every report. Live execution has not run yet (LLM-01, LLM-02) |
| Tools and guard | `creditguard/tools.py` | 16 tools. Every request, from any orchestrator or model, goes through the pre-execution guard and is recorded as a sealed execution record |
| Validation | `creditguard/validation/` | Package build, labelled mock, real UAAS adapter (sync and async), strict response models |
| Enforcement | `creditguard/enforcement.py` | Deterministic; routing reads only its action |
| Persistence | `creditguard/service.py`, `creditguard/db.py`, `creditguard/persistence/` (PostgreSQL adapter, SQL migrations, projections, retrieval, durable stage state), `migrations/` (Alembic), `creditguard/policies.py` | SQLite for development and PostgreSQL 16 as the primary business database. Both are tested on a real server. Projection tables and the evidence chunks use keyword plus trigram retrieval and pgvector. The SQLAlchemy models, Alembic and pgvector are implemented but not executed (DB-01, VEC-01). LangGraph checkpoints can be kept in memory, SQLite or PostgreSQL |
| Frontend | `frontend/` (legacy React and esbuild, built into `creditguard/static/app`, served at `/app`), `web/` (Next.js App Router, the target) | The **legacy UI is the working UI**. It has 13 workspaces on live API data and shows the validator mode and execution mode on every screen. The **Next.js UI** is type-checked, bundled and rendered through a harness, but `next build` has not run (WEB-01). The legacy UI stays until WEB-01 and WEB-02 pass |

## LangGraph case workflow

```
START
  initialise_case            orchestrator classifies the request; a refusal ends here
  document_ingestion         untrusted documents: ids, hashes, units, currencies
  document_agent
  research_agent
  financial_completeness     which ratios have all inputs; nothing is estimated
  financial_agent            the model proposes tool calls; the guard decides; arithmetic is in tools
  risk_agent
  reporting_agent            structured observations only
  finalise_report
  build_validation_package   claims, calculations, tool executions, manifest; hashed
  call_uaas                  no call when VALIDATOR_MODE=not_performed (default); labelled mock or real UAAS (Interface B)
  enforcement                deterministic gateway; stores the report version
    standalone_review  -> human_review   (NOT_PERFORMED: standalone approval, never a release)
    continue_to_review -> human_review   (PASS, or WARNING with acknowledgement)
    remediate          -> targeted_remediation -> initialise_case (next version, bounded by MAX_AGENT_RETRIES)
    escalate           -> escalation      (BLOCK, or FAIL that cannot be remediated)
    investigate        -> investigation   (INCONCLUSIVE)
    hold               -> hold            (UNAVAILABLE, malformed or unbound result)
  human_review               LangGraph interrupt; resumes only with an answer the API authenticated
  release                    the release gate re-checks everything; refusal returns to human_review
END
```

The nodes and edges are defined once, as data, in `orchestration/topology.py`. The graphs are built from it,
`uaas/system.yaml` (`orchestration` section) is generated from it, and `tests/lg_workflow` checks that the compiled
graphs match it.

- **State:** a typed state (`CaseState`) holding only JSON values, so checkpoints never pickle objects.
- **In-process run:** the agents' working state holds Decimal values and documents, so it is kept in an
  in-process bundle and never checkpointed.
- **Recovery:** after a restart, a lost bundle is rebuilt by replaying the earlier agent stages with the same
  inputs and seed. Everything from the validation package on is in the checkpoint and is never replayed.
- **Retries:** `RetryPolicy` retries transient model errors (429, 503) up to 3 times. Nothing else is retried.
- **Timeouts:** each node has a `timeout`, which needs LangGraph 1.2 or later and async nodes. A timed-out run's
  bundle is discarded, because its worker thread cannot be killed. The case is then recovered.
- **Cancellation:** cooperative, at the next node.
- **Durability:** `durability="sync"`.
- **Human review:** the interrupt survives restarts with the SQLite or PostgreSQL checkpointer.

## Trust boundaries

- **Uploaded documents:** untrusted data. Their instructions are never followed, and policy-like documents never
  become policy.
- **Credit policy:** only from the trusted registry, with approval and separation of duties.
- **Model output:**
  - a proposal only: tools run through the guard, figures must be on the cited page, identifiers must appear in
    the request, and risk statements must be CreditGuard's own
  - structured outputs are validated by Pydantic and then by application code
- **Validator response:** parsed strictly; anything unexpected holds the report.
- **Credentials kept apart:** UAAS (`UAAS_VALIDATE_TOKEN`), CreditGuard's own token for UAAS
  (`CREDITGUARD_UAAS_TOKEN`), LLM keys, LangSmith, the API token and reviewer tokens.
- **LangSmith:** observability only. It is not validation and never replaces UAAS.

## Status at v0.9.0

| Component | Status |
| --- | --- |
| Agents, tool guard, finance engine, policy registry, review lifecycle, exports | executed and tested |
| SQLite and PostgreSQL 16 persistence, durable stages, cancellation | executed and tested |
| Legacy React UI | executed and tested in Chromium |
| LangGraph, LangChain, FastAPI wiring, SQLAlchemy, Alembic, pgvector, Next.js build, Docker | implemented, **not executed** |
| Live LLM (OpenAI primary, Anthropic alternative) | configured, **not executed** |
| UAAS validation | **deferred by design** (`VALIDATOR_MODE=not_performed`) |

The LangGraph and LangChain code was written against the official documentation in an environment where the
packages could not be installed. The CI job `langgraph` installs them and runs `tests/lg_workflow` and the
acceptance suite with skips not allowed. Open items are listed in `docs/GITHUB_DEVELOPMENT_BACKLOG.md`.
