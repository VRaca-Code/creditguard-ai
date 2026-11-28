"""The LangGraph agent graph and the LangChain model path (with a LangChain test double, never live).

Runs where requirements-langgraph.txt is installed (CI job ``langgraph``).
"""
import _require  # noqa: F401
import pytest

import creditguard.workflow as workflow
from conftest import AUTH, call, settings
from creditguard.app import create_app
from creditguard.config import Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.lc_models import LangChainProvider
from creditguard.orchestration.agent_graph import compiled
from creditguard.orchestration.topology import agent_graph_edges
from scripted_chat_model import ScriptedChatModel
from scripted_model import ScriptedModel

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


def _run(orchestrator, **kw):
    return workflow.run_case(Settings(uaas_invoke_token="t", orchestrator=orchestrator), ATLAS_TASK, DOCS, **kw)


def test_agent_graph_matches_the_declared_topology():
    g = compiled().get_graph()
    assert {(e.source, e.target) for e in g.edges} == {(a, b) for a, b, _ in agent_graph_edges()}


def test_run_case_uses_langgraph_and_matches_legacy():
    lg, legacy = _run("langgraph"), _run("legacy")
    assert lg.usage["orchestrator"] == "langgraph" and legacy.usage["orchestrator"] == "legacy"
    assert lg.output == legacy.output
    strip = lambda evs: [{k: v for k, v in e.items() if k != "duration_ms"} for e in evs]  # noqa: E731
    assert strip(lg.events) == strip(legacy.events)  # same agents, tools, guard and event vocabulary


def test_interface_a_runs_through_langgraph(tmp_path):
    app = create_app(settings(tmp_path, orchestrator="langgraph"))
    from conftest import invoke_body

    r = call(app, "POST", "/uaas/invoke", invoke_body(ATLAS_TASK, DOCS), headers=AUTH)
    assert r.status_code == 200 and "DSCR" in r.json()["output"]


@pytest.fixture
def lc_model(monkeypatch):
    def use(*quirks, **kw):
        script = ScriptedModel(*quirks, **kw)
        provider = LangChainProvider("anthropic", "scripted", 0.0, chat_model=ScriptedChatModel(script=script))
        monkeypatch.setattr(workflow, "build_provider", lambda *a, **k: provider)
        return script
    return use


@pytest.mark.parametrize("orchestrator", ["langgraph", "legacy"])
def test_langchain_tool_calling_and_structured_output_go_through_the_guard(lc_model, orchestrator):
    lc_model("comma_args")
    r = _run(orchestrator)
    assert r.usage["execution_mode"] == "scripted"  # a test double is never reported as live
    assert r.usage["llm_provider"] == "langchain_anthropic" and r.usage["prompt_tokens"] > 0
    blocked = [e for e in r.events if e["type"] == "tool.invoke" and e["executed"] is False]
    assert blocked and blocked[0]["tool"] == "calculate_dscr"  # proposed by the model, refused by the guard
    assert "DSCR: 1.25x" in r.output  # and the ratio still comes from the tool, after correction


def test_langchain_path_equals_the_direct_provider_path(lc_model, monkeypatch):
    direct = ScriptedModel()
    monkeypatch.setattr(workflow, "build_provider", lambda *a, **k: direct)
    a = _run("legacy")
    lc_model()
    b = _run("legacy")
    assert a.output == b.output
    assert [(e["type"], e.get("tool")) for e in a.events] == [(e["type"], e.get("tool")) for e in b.events]


def test_hallucinated_risks_are_not_reported_through_structured_output(lc_model):
    lc_model("hallucinate")
    r = _run("langgraph")
    assert "1.85x" not in r.output and "approved" not in r.output.lower()


def test_unparseable_structured_output_is_an_error_not_a_guess(lc_model):
    lc_model("bad_json")
    from creditguard.llm import LLMError

    with pytest.raises((LLMError, Exception)):
        _run("langgraph")


def test_api_v2_case_flow(tmp_path):
    app = create_app(settings(tmp_path, reviewer_tokens={"rtok": "dana"}))
    st = call(app, "POST", "/api/v2/cases", {"task": ATLAS_TASK, "documents": DOCS}, headers=AUTH)
    assert st.status_code == 201 and st.json()["status"] == "awaiting_review"
    tid = st.json()["thread_id"]
    assert call(app, "GET", f"/api/v2/cases/{tid}", headers=AUTH).json()["next"] == ["human_review"]
    assert call(app, "POST", f"/api/v2/cases/{tid}/review", {"action": "approve", "reviewer": "x"},
                headers=AUTH).status_code == 401  # no reviewer token
    done = call(app, "POST", f"/api/v2/cases/{tid}/review", {"action": "approve"},
                headers={**AUTH, "x-reviewer-token": "rtok"})
    assert done.status_code == 200 and done.json()["status"] == "released"
    rid = done.json()["report_id"]
    assert call(app, "GET", f"/api/v1/reports/{rid}", headers=AUTH).json()["review"]["reviewer"] == "dana"
