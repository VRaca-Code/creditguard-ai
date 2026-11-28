# CreditGuard AI: Phase 2.2 remediation and Phase 3 framework migration, delivery report

Executed 26 Nov 2026. Branch `phase3/langgraph-langchain`, merged to `main`.

The environment this was built in has no PyPI or npm access, no Docker daemon, no LLM key and no UAAS access:
the mandatory environment change of section 2 has not happened. So the work is split in two:
- **Verified here:** everything that runs without the new packages.
- **Implemented, not executed:** the LangGraph and LangChain code, written against the current official
  documentation (LangGraph 1.2, LangChain 1.x). The CI job `langgraph` installs the packages and runs it,
  including a PostgreSQL checkpointer. The first push to GitHub is its first execution.

Nothing below is reported as verified unless it ran.

## A. Summary

- **Priority 0** (coverage, response schema, concurrency): done and verified in Phase 2.2. See
  `docs/history/PHASE22_DELIVERY_REPORT.md`.
- **Priority 0, 3.4:** the CI side is done. The type-check result and lockfiles come from CI (job `lockfiles`).
- **Priority 1, LangGraph:**
  - the agent stages as a StateGraph (`run_case` and Interface A use it when installed)
  - the full case workflow as a StateGraph: typed state, conditional routing on the enforcement action,
    checkpoints (memory, SQLite, PostgreSQL), thread ids, an interrupt for authenticated human review, resume,
    streaming, `RetryPolicy`, per-node timeouts, cancellation, `durability="sync"`, and recovery from a
    checkpoint
  - no custom orchestration substitute was added; the legacy graph is kept only until CI passes
- **Priority 1, LangChain:** OpenAI and Anthropic through `init_chat_model`, with `bind_tools` and
  `with_structured_output`. Every tool call still goes through the guard, and arithmetic stays in tools.
- **Priority 2 (live LLM):** a harness that records the model, tokens, tool calls, timing, outputs and errors.
  Not run: no keys here.
- **Priority 3 (real UAAS):** a harness for the eight scenarios that captures raw responses. Not run: no access.
- **Priorities 4–6:** partly done:
  - v2 API with event streaming
  - PostgreSQL for checkpoints
  - LangSmith tracing via its environment variables
  - the frontend shows the execution mode
  
  FastAPI, SQLAlchemy/Alembic for reports, enterprise identity, Next.js and the evaluation datasets are not
  started.
- **Priority 7:** blocking CI for the LangGraph suite (no silent skips), lockfiles, Docker build and smoke test,
  and a manual live workflow.

## B. Status

| Component | Required | Actual |
| --- | --- | --- |
| Working underwriting prototype | Ready | **Ready** (verified: 325 tests pass here) |
| Synthetic financial documents | Ready | **Ready** |
| Enterprise frontend | Implemented and tested | **Not done.** The existing React frontend gained the execution-mode badge; the Next.js rebuild is not started |
| Mock validation demonstration | Corrected and tested | **Corrected and tested** (Phase 2.2) |
| Real LLM demonstration | Verified where credentials are available | **Implemented, not verified:** no credentials here. Run `tests/live/test_live_llm.py` or the `live` workflow |
| Real independent UAAS demonstration | Verified where service access is available | **Implemented, not verified:** no access here. Run `tests/live/test_real_uaas.py` |
| LangChain and LangGraph | Genuinely implemented and executed | **Implemented, not yet executed.** It executes in CI job `langgraph` |
| Production financial deployment | Remaining controls and approval documented | **Not suitable.** Remaining controls are in section F |

## C. What was added

**LangGraph** (`creditguard/orchestration/`)
- `topology.py`: nodes and edges as data, the single source for both graphs and for `uaas/system.yaml`.
- `stages.py`: the nine agent stages as functions.
  - They reuse the existing agents through `classify_case`, `run_worker` and `finalise_report`, which were
    factored out of the legacy orchestrator.
  - Each stage runs once per run (idempotent under retry).
  - A run lost in a restart is rebuilt by replay.
  - **Verified here:** run in order, they produce exactly the legacy report and trace.
- `agent_graph.py`: a synchronous StateGraph with `RetryPolicy`, used by `run_case`, the v1 service and
  Interface A.
- `case_workflow.py`: the async StateGraph described in `docs/ARCHITECTURE.md`.
  - The `enforcement` node stores each version through the existing service, idempotently.
  - The `release` node goes through the existing release gate; a refusal returns the case to review.
- `checkpointing.py`: `InMemorySaver`, `AsyncSqliteSaver` and `AsyncPostgresSaver`.

**LangChain** (`creditguard/lc_models.py`)
- `LangChainProvider` plugs into the existing provider interface, so no agent or guard code changed.
- Pydantic structured-output models for classification, figure extraction and risk selection.
- Provider errors map to the existing retry semantics.
- The OpenAI seed is passed per call; OpenAI reasoning models are called without a temperature.
- `execution_mode` comes from the provider object that actually ran, so a test double is reported as
  *scripted*, never *live*.

**API v2** (`creditguard/api_cases.py`)
- Start (JSON, or a server-sent event stream), status, history, review, cancel and recover.
- The reviewer's identity comes from the token. Answers 501 when LangGraph is missing (verified here).

**UAAS files:** `uaas/system.yaml` gains the `orchestration` section and tool versions. Whether UAAS's system
schema accepts it is still to confirm.

**Frontend:** a badge shows the execution mode (deterministic, scripted or live) and the orchestrator.

**Deployment and CI:**
- `requirements-langgraph.txt`
- the Dockerfile installs the packages; Compose adds PostgreSQL for checkpoints
- CI jobs `langgraph`, `lockfiles` and `docker`
- `.github/workflows/live.yml` for live LLM and real UAAS runs, with secrets; a missing secret fails the job

**Docs:** `docs/ARCHITECTURE.md`, `docs/DEMO_GUIDE.md`, `samples/case-atlas.json`.

## D. Tests

| Suite | Here (executed) | In CI job `langgraph` (to execute) |
| --- | --- | --- |
| Existing suite, Phase 2/2.1/2.2 regressions, concurrency, unit | 314 passed | Same tests through the LangGraph agent graph (`ORCHESTRATOR=auto`) |
| `tests/unit/test_orchestration_stages.py` (new) | 7 passed (including the 501 check, which needs LangGraph absent) | 6 pass; the 501 check skips by design |
| `tests/lg_workflow/test_case_workflow.py` (new, 17 tests) | **Skipped explicitly** (no LangGraph) | Required (`CREDITGUARD_REQUIRE_LANGGRAPH=1`). Covers: topology; PASS → interrupt → release; parity with legacy; WARNING acknowledgement; remediation; BLOCK; INCONCLUSIVE; UNAVAILABLE; refusal; return and invalid answers; SQLite restart; PostgreSQL restart; crash recovery; cancellation; bounded retries; timeout; streaming |
| `tests/lg_workflow/test_agent_graph_and_langchain.py` (new, 8 tests, 9 cases) | **Skipped explicitly** | Required. Covers: topology; `run_case` parity; Interface A on LangGraph; LangChain tool calls through the guard (both orchestrators); LangChain vs direct provider parity; hallucinated risks; unparseable structured output; API v2 flow |
| Browser end-to-end | 4 passed | separate job, cannot skip |
| `tests/live/*` | Skipped explicitly (opt-in) | `live` workflow, with secrets |
| **Total here** | **325 passed, 4 skipped, 0 failed** (`docs/evidence/history/phase3-all-tests.txt`) | |

The skips are listed by `pytest -rs` and are not counted as passes. In the `langgraph` CI job, a skip of a
LangGraph test fails the job.

**Test adaptations:** none to existing tests. `service.assess` additionally returns per-version `usage`.

## E. Remaining blockers

1. **Package installation:** needed to execute and debug the LangGraph and LangChain code locally, and to
   generate lockfiles. In CI this is unblocked; locally it is not.
2. **LLM credentials:** needed for the live LLM evidence.
3. **UAAS access** (repository, contract and endpoint), needed to confirm the provisional Interface B fields,
   including:
   - `tool_executions`
   - the manifest subject keys
   - the severity set and gap objects
   - `citation.excerpt`, `fx_conversions` and `documents[].currency`
   - `policy.sha256`, `policy.organisation_id` and `policy.mandatory_calculations`
   - `calculations[].unit` and `report.structured.key_risks`
   - the `orchestration` section of `system.yaml`

   Also to run the eight scenarios. **Capability gap CG-1:** real UAAS may not report per-execution tool
   findings; the gate stays strict.
4. **Not started:**
   - FastAPI
   - SQLAlchemy/Alembic/PostgreSQL for reports (TD-PG), and pgvector
   - enterprise identity (OIDC), RBAC, organisation isolation, and preparer/approver separation
   - Next.js frontend
   - LangSmith evaluation datasets and UAAS precision/recall measurement

## F. Before any real customer data

- Independent security review.
- Financial model validation.
- The applicable regulatory assessment (for example the EU AI Act for creditworthiness assessment, and
  model-risk guidance).
- Institutional approval.
- Enterprise identity with role separation.
- PostgreSQL for all persistence.
- Real UAAS coverage of every manifest requirement.

Tests passing do not establish production readiness.
