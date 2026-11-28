# Technical debt register

> **Superseded at v0.9.0.** `docs/GITHUB_DEVELOPMENT_BACKLOG.md` is the authoritative list of open work. This
> register is kept for history. These items listed below were resolved in later phases:
> - SQLite-only persistence and TD-PG: PostgreSQL implemented and tested
> - shared bearer tokens: OIDC, RBAC and organisation isolation implemented
> - Starlette without OpenAPI: FastAPI layer implemented (not executed, API-01)
> - lockfiles: script and CI job in place (ENV-01)
>
> The capability gaps CG-1 to CG-3 remain relevant to the deferred UAAS integration.

| Item | Impact | Plan |
| --- | --- | --- |
| LangGraph and LangChain implemented but not yet executed (Phase 3) | Defects may surface on the first CI run | CI job `langgraph`; then remove the legacy `graph.py` and make `ORCHESTRATOR=langgraph` the only path |
| The earlier HTTP providers (`anthropic`, `openai_compatible`) remain beside the LangChain ones | Two live paths to maintain | Remove after the live LangChain tests pass |
| Starlette instead of FastAPI | No OpenAPI schema; hand-written request validation | Priority 4 |
| SQLite with JSON blobs | Single node; no relational integrity; no migrations | Priority 4 (PostgreSQL, Alembic) |
| Shared bearer tokens; reviewer identity is free text | Reviewer impersonation possible; no roles or organisation isolation | Priority 4 (OIDC, RBAC) |
| Rule-based figure reader | Unusual layouts need the model path; one unit header per document | Ongoing |
| Mock validator shares CreditGuard's parser | The mock is not independent of the system it checks; it exists only for local development | Keep labelled; real UAAS for any claim of validation |
| Frontend never type-checked with real React types; no frontend tests | Type errors possible; untested UI flows | Next.js migration with Vitest and Playwright |
| No dependency lockfiles | Builds not reproducible | Add with the framework installs |
| Contract proposals not confirmed by UAAS (`tool_execution_id` binding, canonical hash, citation `excerpt`, scenario keys) | Interface B may need changes when UAAS publishes its contract | `docs/UAAS_CONTRACT_MAPPING.md` once the UAAS repo is available |
| Policy administrators authenticate with configured tokens | No OIDC identities yet | Priority 4 |
| Reconciliation depends on the fixed report layout | Free-form prose edits are refused rather than interpreted | Acceptable by design; revisit with a structured editor |
| Grounding cannot tell which of two periods a number on one line belongs to | A swapped pair on one line could pass | Table-cell evidence with PyMuPDF (Priority 1 installs) |
| The model path drops mixed-currency ratios instead of converting them | Fewer ratios when currencies are mixed and the model is on | Pass converted values to the model through retrieve_financial_data |
| New Interface B fields (`citation.excerpt`, `fx_conversions`, `documents[].currency`, `policy.sha256`, `policy.organisation_id`) | Must be accepted by the real UAAS contract | Confirm in `docs/UAAS_CONTRACT_MAPPING.md` |
| Report text cannot be corrected by hand (Phase 2.1) | Corrections need a rerun | Targeted remediation with LangGraph; a structured correction editor |
| Manifest subject keys are CreditGuard's proposal | Real UAAS results may be held until mapped | `docs/UAAS_CONTRACT_MAPPING.md` once the contract is available |
| Reviewer identities are configured tokens | No OIDC, roles or preparer/approver separation | Priority 7 |
| SQLite (Phase 2.2 made it thread-safe: per-thread connections, WAL, `BEGIN IMMEDIATE` writers) | Single node; the PostgreSQL migration is still required (TD-PG) | See TD-PG below |
| Validator gap policy (`OPTIONAL_GAP_CHECKS` in `validation/schemas.py`) | CreditGuard decides which unperformed checks are acceptable; any other gap holds the report | Confirm the list with model risk; move into the trusted policy registry |
| Severity vocabulary in the strict response model (`critical`, `high`, `medium`, `low`, `info`) | A real UAAS severity outside this set holds the report | Confirm against the UAAS contract |
| Frontend type-check is blocking in CI but has not passed anywhere yet | The first CI run may fail on type errors that only real `@types/react` reveal | Run `npm install && npm run typecheck` with registry access, fix, commit `package-lock.json`, switch CI to `npm ci` |

## Capability gaps (Phase 2.2)

**CG-1: per-execution agent tool behaviour in real UAAS.** CreditGuard now sends `tool_executions` (one sealed
record per tool request, from the tool registry) and requires a finding `{"tool_execution_id": "te-<n>"}` in category
`agent_tool_behaviour` for each one in `validation_manifest`. The labelled mock performs these checks. It is **not
confirmed** that real UAAS reads `tool_executions` or reports per-execution findings. If it does not, every real
validation will be held by the manifest (fail closed). The gate is not weakened to accommodate this. Resolution: UAAS
adds the check, or the UAAS contract names an equivalent field CreditGuard maps to.

**CG-2: attested instrumentation.** Execution records carry a SHA-256 digest of their content. This detects
alteration after instrumentation but not a forger who recomputes the digest; the semantic checks (input/output
consistency, recomputation, authorisation against the registered catalogue) are what catch that. A signed record
(HMAC or asymmetric signature with a key UAAS holds) needs a key-exchange agreement with UAAS.

**CG-3: tool catalogue source.** The mock checks authorisation and schemas against CreditGuard's own registry.
Independent validation should use the catalogue UAAS was given (`uaas/system.yaml`, which now needs per-tool
versions). Until then this check is not independent.

## TD-PG: PostgreSQL migration (blocked here)

Not implemented: no PostgreSQL driver can be installed in this environment (PostgreSQL 16 server binaries exist,
`psycopg` does not). No substitute was written. Reproducible route, with registry access:

```
pip install "sqlalchemy>=2.0" "alembic>=1.13" "psycopg[binary]>=3.2"
alembic init migrations      # models for reports, report_commentary, credit_policies; JSONB for packages
docker compose up -d postgres  # or a managed instance; DATABASE_URL=postgresql+psycopg://...
alembic upgrade head
```

Carry over: `SELECT ... FOR UPDATE` (or `UPDATE ... WHERE state = :expected`) for the compare-and-swap
transitions, `SERIALIZABLE` or row locks for release, and run `tests/concurrency` against PostgreSQL.
| Timed-out LangGraph node: the worker thread cannot be killed | The thread may run on after a timeout | Its run is discarded and rebuilt on recovery; move agent stages to async I/O |
| Targeted remediation re-runs every agent stage | Upstream stages repeat (deterministic, sandboxed) so the trace stays complete; the targeted stage is recorded but does not receive the findings yet | Pass the finding ids to the targeted agent's prompt |
| `uaas/system.yaml` `orchestration` section | UAAS's system schema may not accept it | Confirm with UAAS |
