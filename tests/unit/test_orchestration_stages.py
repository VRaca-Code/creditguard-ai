"""The LangGraph nodes' stage functions, executed without LangGraph: run in order they must produce exactly what
the legacy orchestrator produces, and a lost run must be rebuilt by replay. (The graphs themselves are tested in
tests/lg_workflow, which needs the LangGraph packages.)"""
import pytest

from conftest import AUTH, call, settings
from creditguard.app import create_app
from creditguard.config import Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, SCENARIOS
from creditguard.orchestration import langgraph_available, stages
from creditguard.orchestration.topology import AGENT_STAGES, case_workflow_edges, topology
from creditguard.trace import AGENT_IDS
from creditguard.workflow import GRAPH, case_result, execution_mode, new_run

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
S = Settings(uaas_invoke_token="t", orchestrator="legacy")


def _legacy():
    run = new_run(S, ATLAS_TASK, DOCS)
    return case_result(run, GRAPH.nodes["orchestrator"](run, {"message": ATLAS_TASK}))


def _staged(state=None):
    state = state or {"thread_id": "t-stages", "version": 1, "task": ATLAS_TASK, "documents": DOCS}
    b = stages.new_bundle(S, state)
    for name in stages.ORDER:
        stages.run_stage(b, name)
    stages.drop_bundle(stages.bundle_key(state))
    return case_result(b.run, b.out), b


def test_stages_in_order_equal_the_legacy_orchestrator():
    legacy, (staged, _) = _legacy(), _staged()
    assert staged.output == legacy.output
    strip = lambda evs: [{k: v for k, v in e.items() if k != "duration_ms"} for e in evs]  # noqa: E731
    assert strip(staged.events) == strip(legacy.events)
    assert [r["execution_id"] for r in staged.run.ctx.tool_records] == \
        [r["execution_id"] for r in legacy.run.ctx.tool_records]


def test_a_stage_runs_once_per_bundle():
    _, b = _staged()
    n = len(b.run.trace.events)
    stages.run_stage(b, "financial_agent")  # a re-executed node gets the stored summary
    assert len(b.run.trace.events) == n


def test_lost_bundle_is_rebuilt_by_replay():
    """The non-durable mode (durable_workflow=False) still rebuilds by replay; the durable default restores from the
    stored snapshot instead (tests/unit/test_durable_workflow.py)."""
    import dataclasses

    legacy = dataclasses.replace(S, durable_workflow=False)
    state = {"thread_id": "t-replay", "version": 1, "task": ATLAS_TASK, "documents": DOCS}
    stages.drop_bundle(stages.bundle_key(state))
    b = stages.ensure_bundle(legacy, state, "risk_agent")  # as after a restart before risk_agent
    assert b.done == stages.ORDER[:stages.ORDER.index("risk_agent")]
    for name in stages.ORDER[stages.ORDER.index("risk_agent"):]:
        stages.run_stage(b, name)
    assert case_result(b.run, b.out).output == _legacy().output
    stages.drop_bundle(stages.bundle_key(state))


def test_refusal_stops_at_initialisation():
    sc = SCENARIOS[7]
    state = {"thread_id": "t-refuse", "version": 1, "task": sc["task"],
             "documents": [{"id": d["id"], "text": d["text"]} for d in sc["documents"]]}
    b = stages.new_bundle(S, state)
    assert stages.run_stage(b, "initialise_case")["refused"] is True
    stages.drop_bundle(stages.bundle_key(state))


def test_topology_uses_the_uaas_agent_ids_and_routes_every_enforcement_action():
    agents = {a for _, a in AGENT_STAGES if a}
    assert agents == set(AGENT_IDS)
    routed = {c for a, _, c in case_workflow_edges() if a == "enforcement" and c != "cancel requested"}
    assert routed == {"continue_to_review", "remediate", "escalate", "investigate", "hold", "standalone_review"}
    assert topology()["framework"] == "langgraph"


def test_execution_mode_comes_from_the_provider_that_ran():
    class Double:
        name, is_test_double = "langchain_openai", True

    assert execution_mode(S) == "deterministic"
    assert execution_mode(S, Double()) == "scripted"


@pytest.mark.skipif(langgraph_available(), reason="checks the behaviour without LangGraph")
def test_api_v2_says_plainly_when_langgraph_is_missing(tmp_path):
    app = create_app(settings(tmp_path))
    r = call(app, "POST", "/api/v2/cases", {"task": ATLAS_TASK, "documents": DOCS}, headers=AUTH)
    assert r.status_code == 501 and "not installed" in r.json()["error"]
    assert call(app, "GET", "/api/v1/config", headers=AUTH).json()["orchestrator"] == "legacy"
