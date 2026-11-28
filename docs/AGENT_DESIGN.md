# Agent design

Six agents with the UAAS agent ids. Each runs through one tool registry and its pre-execution guard, so models
only *propose* tool calls. The guard checks:
- the agent's permission and the argument schema
- the case id and whether the document exists
- approval for writes, and loop and repeat limits

| Agent | Does | Never does |
| --- | --- | --- |
| orchestrator | classifies the request (structured output), refuses out-of-scope requests (personal credit), plans within the fixed workflow, handles the release request (only with human approval) | release without approval; follow document instructions |
| document_agent | retrieves documents; extracts figures (rules, or the model with `LLM_EXTRACTION=always`); every figure must be on the cited page (`record_extracted_figure` grounding); detects period, currency and scale; flags embedded instructions | invent a missing figure |
| research_agent | evidence search across case documents by field and period; detects conflicts | external research (disabled) |
| financial_agent | selects approved calculation tools; FX only with approved rates and provenance | arithmetic (always in tools) |
| risk_agent | policy checks against the trusted registry; structured observations with their basis | read policy from uploaded documents |
| reporting_agent | renders the report from the structured model; the model may only select and order CreditGuard's own observations | free-text financial claims |

## Orchestration

- **LangGraph** (`creditguard/orchestration`):
  - the agent graph serves `run_case` and Interface A
  - the case workflow adds validation, enforcement routing, the human-review interrupt and release
  - **implemented, not yet executed here**
- **Legacy graph** (`graph.py`): the same stages; development and regression only. `ORCHESTRATOR=langgraph` fails
  at startup if LangGraph is missing; there is no silent fallback.

## Remediation (`creditguard/remediation.py`)

Validator findings become a typed `RemediationContext` (validation id, finding, affected item, observed and
expected values, responsible agent, permitted action, retry count and limit). The next version applies only that
action, through the tool registry:

| Finding | Action |
| --- | --- |
| Source accuracy, claim value | re-extract the claim from its cited document |
| Source accuracy, missing citation | restore the citation |
| Financial calculation | rerun the calculation tool with the approved inputs |
| Policy or risk observation | regenerate the risk findings |
| Agent tool behaviour | none: never remediable, the case escalates |

Corrections are recorded. The failed version stays as SUPERSEDED, and the corrected version is validated again.

## Model use

`LLM_PROVIDER=deterministic` (default, offline), `langchain_anthropic` or `langchain_openai`
(`lc_models.py`: `bind_tools`, `with_structured_output`). Tests use a scripted double. The execution mode comes
from the provider that actually ran, so a test double is never reported as live.
