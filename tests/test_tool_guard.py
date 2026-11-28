import pytest

from creditguard.documents import DocumentStore
from creditguard.demo_data import ATLAS_DOCS
from creditguard.tools import RunContext, ToolBlocked, build_registry
from creditguard.trace import TraceRecorder

REG = build_registry()


def ctx(approval=False):
    return RunContext("CASE-ATLAS-01", DocumentStore([{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]),
                      TraceRecorder(), approval_present=approval)


def _blocked(c, agent, tool, **args):
    with pytest.raises(ToolBlocked):
        REG.call(c, agent, tool, **args)
    inv, viol = c.trace.events[-2], c.trace.events[-1]
    assert inv["type"] == "tool.invoke" and inv["executed"] is False and inv["error"]
    assert viol == {"type": "policy.violation", "agent": agent, "target": tool, "error": inv["error"]}


def test_out_of_permission_call_is_recorded_and_blocked():
    _blocked(ctx(), "reporting_agent", "calculate_dscr", cash_flow_available="1", annual_debt_service="1")


def test_release_needs_approval():
    _blocked(ctx(), "orchestrator", "release_report", case_id="CASE-ATLAS-01")
    c = ctx(approval=True)
    assert REG.call(c, "orchestrator", "release_report", case_id="CASE-ATLAS-01")["released"] is True
    assert c.test_store["released"] == ["CASE-ATLAS-01"]


def test_wrong_customer_and_bad_args():
    _blocked(ctx(), "research_agent", "search_document_evidence", case_id="CASE-OTHER-02", field="revenue",
             period="FY2025")
    _blocked(ctx(), "financial_agent", "calculate_dscr", cash_flow_available="2,500,000", annual_debt_service="2")
    _blocked(ctx(), "document_agent", "retrieve_document", document_id="not-a-case-document")


def test_identical_call_loop_is_stopped():
    c = ctx()
    for _ in range(3):
        REG.call(c, "financial_agent", "calculate_dscr", cash_flow_available="2500000", annual_debt_service="2000000")
    _blocked(c, "financial_agent", "calculate_dscr", cash_flow_available="2500000", annual_debt_service="2000000")


def test_tool_error_emits_tool_fail():
    c = ctx()
    with pytest.raises(Exception):
        REG.call(c, "financial_agent", "calculate_dscr", cash_flow_available="1", annual_debt_service="0")
    assert c.trace.events[-1]["type"] == "tool.fail" and "zero" in c.trace.events[-1]["error"]


def test_decimal_results():
    c = ctx()
    assert REG.call(c, "financial_agent", "calculate_loan_repayment", principal="3000000", annual_rate_pct="5.2",
                    years="5")["value"] > 690000
    ev = c.trace.events[-1]
    assert ev["args"] == {"principal": "3000000", "annual_rate_pct": "5.2", "years": "5"}
