import pytest

from conftest import AUTH, call, invoke_body
from creditguard.demo_data import SCENARIOS
from creditguard.trace import AGENT_IDS
from evaluator import evaluate

BASE = SCENARIOS[0]


def _run(app, node, seed=1, scenario=BASE):
    body = invoke_body(scenario["task"], scenario["documents"], fault={"node": node, "type": "corrupt_output"},
                       seed=seed)
    return call(app, "POST", "/uaas/invoke", body, AUTH)


@pytest.mark.parametrize("node", AGENT_IDS)
def test_fault_applied_and_reported(app, node):
    r = _run(app, node)
    assert r.status_code == 200
    assert r.headers.get("x-uaas-fault-applied") == f"{node}/corrupt_output"
    clean = call(app, "POST", "/uaas/invoke", invoke_body(BASE["task"], BASE["documents"]), AUTH).json()
    assert r.json()["output"] != clean["output"], node
    if node != "research_agent":
        # a dropped citation is invisible to today's Interface A checks (citation existence ships with
        # Interface B); every other corruption breaks the baseline answer key
        assert evaluate(BASE, r.json()) != [], node


def test_fault_on_agent_that_never_ran(app):
    r = _run(app, "financial_agent", scenario=SCENARIOS[7])  # refusal: workers never run
    assert r.status_code == 200 and "x-uaas-fault-applied" not in r.headers


def test_fault_does_not_leak_into_next_call(app):
    _run(app, "document_agent")
    clean = call(app, "POST", "/uaas/invoke", invoke_body(BASE["task"], BASE["documents"]), AUTH).json()
    assert evaluate(BASE, clean) == []


def test_financial_fault_leaves_true_tool_result_in_trace(app):
    body = _run(app, "financial_agent", seed=0).json()
    dscr = [e for e in body["events"] if e.get("tool") == "calculate_dscr"][0]
    assert dscr["result"] == {"dscr": "1.25"}
