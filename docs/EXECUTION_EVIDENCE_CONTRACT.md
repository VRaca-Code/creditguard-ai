# Execution evidence contract

`creditguard.execution-evidence/1.0`. Produced by `creditguard/evidence.py`. Tested by `tests/acceptance/test_standalone_acceptance.py` (scenarios D and H).

The execution evidence export is a complete, machine-readable record of what CreditGuard executed for one report version. It is the input a later independent evaluation (UAAS) works from.

**It is not a validation report.** It contains no validator verdict that did not happen. Every export says so in three places:
- the body: `document_type: EXECUTION_EVIDENCE`, `is_validation_report: false` and `notice`
- the response header: `x-creditguard-document-type: execution-evidence; not-a-validation-report`
- the `independent_validation` block, which states what actually happened

## Endpoints

| Method and path | Permission | Returns |
| --- | --- | --- |
| `GET /api/v1/evidence-exports` | `evidence.export` | Index of exportable report versions in the caller's organisation (up to 200) |
| `GET /api/v1/evidence-exports/{report_id}` | `evidence.export` | The evidence document. Add `?download=1` for an attachment |

- `evidence.export` is held by credit analyst, underwriter, risk reviewer, auditor and administrator. It is not held by policy administrator.
- A report in another organisation returns 404, so its existence is not revealed.
- Unauthenticated requests return 401.

## Top-level fields

| Field | Content |
| --- | --- |
| `evidence_schema` | `creditguard.execution-evidence/1.0` |
| `document_type`, `is_validation_report`, `notice` | Fixed values. See the note above |
| `independent_validation` | `status`, `mode` and `statement`. The status is `NOT_PERFORMED`, unless a real UAAS result exists that is bound to this exact version (`PERFORMED`, with the validator identity and validation id). A mock run is reported as `NOT_PERFORMED` with mode `mock` |
| `generated_at`, `generated_by` | UTC ISO time, and the caller's token subject |
| `case_id`, `run_id`, `report_id`, `version`, `state` | Identity of the version |
| `thread_id`, `thread_id_note` | The LangGraph thread when the version ran through the case workflow. Otherwise `null`, with the reason (for example, the legacy orchestrator) |
| `model` | `provider`, `model_id`, `execution_mode` (`deterministic`, `scripted` or `live`), `live_llm_execution`, `prompt_version`, `llm_calls`, token counts, `seed` |
| `agent_topology` | `executed_by_orchestrator`, `observed_delegation_sequence` (from the trace) and `declared_langgraph_topology` |
| `agent_outputs` | Per agent: tool execution ids and messages. Also, per agent: claims (document), retrievals (research), calculations (financial), key risks and policy observations (risk), conclusion and data gaps (reporting), delegations (orchestrator) |
| `claims` | Every claim with value, currency, scale, period and `citation` (`document_id`, `page`, `cell`, `excerpt`) |
| `source_documents` | `document_id`, `sha256`, `period`, `unit_header`, `currency`, `page_count` |
| `calculations` | Formula id, inputs (with claim ids), result, unit and `tool_execution_id` |
| `tool_executions` | Every tool request recorded by the registry. See below |
| `policy_context` | Policy id, version, thresholds, sha256, organisation, mandatory calculations |
| `structured_report`, `report_text` | The structured model and the rendered text |
| `trace_events` | The full agent trace, in the UAAS event vocabulary |
| `errors` | Every error in the stored record. See below |
| `retry_history` | `report_versions` (all versions of the run, with state, action and remediation targets), `tool_retries`, and `registry_retries_tools: false` |
| `timing` | Run start and completion (UTC ISO), run duration, total tool time, the validation call (`call_made: false` when not performed), and state history with ISO times |
| `human_review` | Commentary (comment, correction and information request), the standalone approval record, and the verified release review |
| `integrity` | `package_sha256`, `request_sha256` and `evidence_sha256` (the SHA-256 of the canonical JSON of the body without `integrity`) |

## Tool execution records

The tool registry writes these records (`creditguard/tools.py`). No agent or model writes them. Each record holds:

| Group | Fields |
| --- | --- |
| Identity | `execution_id` (`te-<event_seq>`), `event_seq`, `calling_agent`, `tool_id`, `tool_version` |
| Inputs and outputs | `inputs` (redacted), `outputs` |
| Result | `status` (`succeeded`, `failed` or `blocked`), `error` |
| Timing | `started_at`, `completed_at` (UTC ISO, millisecond precision), `duration_ms` (float, measured around the tool function; 0 for a call blocked before execution) |
| Retries | `attempt`, `retry_of`, `retry_history` |
| Context | `authorisation`, `dependencies`, `policy_constraints`, `instrumentation` |
| Integrity | `record_sha256` |

- **Retries.** The registry never retries a tool call. A repeated call with the same agent, tool and inputs after a failed or blocked call is a new record. It carries `attempt` > 1 and `retry_of` pointing to the earlier failure.
- **Node and version retries.** LangGraph node retries and agent remediation retries are recorded in `retry_history.report_versions` and in the state history.

## Errors are never hidden or altered

`errors` is assembled from the stored records. Nothing is filtered or rewritten. It includes:
- every tool record whose status is not `succeeded`, or that has an error, with its error text exactly as recorded
- every trace event with an error, or of type `tool.fail`, `policy.violation` or `agent.error`
- the validation call error, when a validator was configured and failed
- the enforcement decision, when it is `FAIL`, `INCONCLUSIVE` or `UNAVAILABLE`

Scenario H asserts that the exported tool errors equal the stored ones, id for id and text for text.

## Stability

Fields are only ever added within `1.x`. A removal or a change of meaning increments the major version.
