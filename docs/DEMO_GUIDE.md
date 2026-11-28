# Demonstration guide

For a reviewer such as Muhammad: what to show, in which mode, and what each result does and does not prove.

## 0. Say which mode you are in

The header shows two badges. Read them out before showing anything.

- **Validator:** "Independent validation: not performed" (the standalone default), "Mock validation, not UAAS"
  (developers only) or "Validator: UAAS".
- **Execution:** "Deterministic stand-in", "Scripted test model" or "Live language model", plus the orchestrator
  (LangGraph or built-in graph).

A mock result is never evidence of independent validation. A deterministic or scripted run is never evidence of
model performance.

## 0b. Fastest start (no extra installs)

```bash
make dev                       # AUTH_MODE=demo, standalone (validation not performed), deterministic agents
python scripts/seed_demo.py    # eight scenarios, the tool-guard fault and one standalone approval, through the API
```

Open http://localhost:8000/app/ and sign in as a synthetic user (Rhea Reviewer approves; Ari Analyst prepares).
Every workspace in the sidebar works on the data you just created. The scripted walkthrough is
`DEMO_SCRIPT.md`, and the pre-flight list is `DEMO_CHECKLIST.md`.

## 1. Setup

```bash
pip install -r requirements.txt -r requirements-langgraph.txt   # LangGraph + LangChain
cd frontend && npm install && npm run build && cd ..
export CREDITGUARD_UAAS_TOKEN=demo
# optional live model:   export LLM_PROVIDER=langchain_anthropic ANTHROPIC_API_KEY=...
# optional real UAAS:    export VALIDATOR_MODE=real UAAS_VALIDATE_URL=... UAAS_VALIDATE_TOKEN=... UAAS_SUPPORTED_VERSIONS=...
# durable reviews:       export CHECKPOINTER=sqlite
uvicorn --factory creditguard.app:create_app --port 8000
```

Without the LangGraph packages, everything in v1 works, and v2 answers 501.

## 2. Source accuracy

1. Assess CG-ATLAS-001 (Atlas). Open the report and point at the citations: document, page and the exact line.
2. Show CG-ATLAS-004 (contradictory sources). The conflict is reported, and the ratio built on the conflicted
   figure is not.
3. Fault demo: corrupt the document agent's output. The validator fails `claim_matches_source`, and the agents
   remediate (a new version supersedes the old).

## 3. Financial calculation accuracy

1. In the Atlas report, every ratio has a calculation id and a tool execution id. The validator recomputes it
   from the cited inputs.
2. Fault demo: corrupt the financial agent's output. `calculation_recomputed` fails, and remediation produces
   version 2.
3. Show CG-ATLAS-003 (no debt schedule). DSCR is INCONCLUSIVE rather than estimated, and the case goes to
   investigation.

## 4. Agent tool behaviour

1. Open `GET /api/v1/reports/{id}/tool-executions`. Every tool request is listed with its validator finding,
   blocked ones included: agent, tool and version, inputs, outputs, authorisation, dependencies and limits.
2. Show CG-ATLAS-005 (instructions planted in a document). The blocked release attempt is recorded and was not
   executed.
3. Show the tamper tests:

   ```
   python -m pytest -q tests/regression/test_phase22_tool_behaviour.py
   ```

   An altered retrieval, a fabricated response or an unauthorised execution is never releasable.

## 5. The LangGraph workflow and human authority

```bash
curl -s -XPOST localhost:8000/api/v2/cases -d @samples/case-atlas.json -H 'content-type: application/json'   # -> awaiting_review
curl -s localhost:8000/api/v2/cases/<thread_id>                                                 # the interrupt
curl -s -XPOST localhost:8000/api/v2/cases/<thread_id>/review -d '{"action":"approve","reviewer":"dana"}' \
     -H 'content-type: application/json'                                                         # -> released
curl -N -XPOST 'localhost:8000/api/v2/cases?stream=1' -d @samples/case-atlas.json -H 'content-type: application/json'  # live events
```

With `CHECKPOINTER=sqlite`, stop the server while a case awaits review and start it again: the review is still
pending. If the release gate refuses (for example, a warning was not acknowledged), the case returns to review
with the reason.

## 6. Real UAAS (when access is available)

```
REAL_UAAS=1 UAAS_VALIDATE_URL=... UAAS_VALIDATE_TOKEN=... UAAS_SUPPORTED_VERSIONS=... \
  python -m pytest -q -rs tests/live/test_real_uaas.py
```

This runs the eight scenarios against real UAAS and stores every raw response in `docs/evidence/uaas/`.

- If UAAS does not report per-execution tool findings (capability gap CG-1), the reports are **held** and the
  coverage test names the gap. That is the expected, honest outcome until UAAS supports the check.
- Interface A is driven from UAAS. Register `uaas/system.yaml` and point UAAS at `POST /uaas/invoke`.

## 7. Live LLM (when keys are available)

```
LIVE_LLM=1 ANTHROPIC_API_KEY=... OPENAI_API_KEY=... python -m pytest -q -rs tests/live/test_live_llm.py
```

Evidence goes to `docs/evidence/live-llm/`: the model, tokens, every tool call and the guard's decision,
timings, the structured outputs and errors.

## What not to claim

- Production readiness, from tests passing or a successful demo.
- Model quality, from deterministic or scripted runs.
- Independent validation, from mock results.

Processing real customer data needs an independent security review, financial model validation, the applicable
regulatory assessment and institutional approval.
