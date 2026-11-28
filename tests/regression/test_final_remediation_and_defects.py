"""Final phase: genuine targeted remediation, and two defects found while building the synthetic dataset.

Remediation is tested with *persistent* faults: the same defect recurs in every version, so a version can only pass
if the targeted correction actually fixes it. A control test disables the corrector and shows the case escalating.

Defects found and fixed (reproduced first; see docs/evidence/history/final-defects.txt):
  D1  a bracketed accounting negative, "EBITDA FY2025: (1,200)", was not read at all (the figure went missing)
  D2  debt to EBITDA on negative EBITDA returned a negative multiple, which compares as compliant with a maximum
"""
import pytest

from conftest import AUTH, call, invoke_body, settings
from creditguard import remediation as rem_mod
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.documents import Document
from creditguard.service import UnderwritingService
from creditguard.tools import RunContext, ToolFailed, build_registry
from creditguard.documents import DocumentStore
from creditguard.trace import TraceRecorder

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
FAULTS = {
    "revenue_31m": {"node": "document_agent", "type": "set_figure", "field": "revenue", "value": "31000000"},
    "dscr_1_85": {"node": "financial_agent", "type": "set_ratio", "field": "dscr", "value": "1.85"},
    **{f"{n}_corrupt": {"node": n, "type": "corrupt_output"} for n in
       ("document_agent", "research_agent", "financial_agent", "risk_agent", "reporting_agent", "orchestrator")},
}
EXPECTED_ACTION = {"revenue_31m": "re_extract_claim", "dscr_1_85": "rerun_calculation",
                   "document_agent_corrupt": "re_extract_claim", "research_agent_corrupt": "restore_citation",
                   "financial_agent_corrupt": "rerun_calculation", "risk_agent_corrupt": "regenerate_risk_findings",
                   "reporting_agent_corrupt": "re_extract_claim", "orchestrator_corrupt": "re_extract_claim"}


@pytest.fixture
def svc(tmp_path):
    return UnderwritingService(settings(tmp_path, max_agent_retries=2))


@pytest.mark.parametrize("name", list(FAULTS))
def test_persistent_fault_is_corrected_and_revalidated(svc, name):
    out = svc.assess(ATLAS_TASK, DOCS, demo_fault={**FAULTS[name], "persistent": True}, seed=7)
    first, last = svc.get(out["versions"][0]), svc.get(out["versions"][-1])
    # the original failure is preserved, with its findings
    assert first["state"] == "SUPERSEDED" and first["decision"]["internal_status"] == "FAIL"
    assert any(f["status"] == "FAIL" for f in first["validation"]["raw"]["findings"])
    # the corrected version passed a fresh validation
    assert last["state"] == "AWAITING_HUMAN_REVIEW" and last["decision"]["internal_status"] == "PASS"
    ctx, corrections = last["remediation"]["context"], last["remediation"]["corrections"]
    assert ctx["validation_id"] == first["validation"]["raw"]["validation_id"]
    assert ctx["retry_count"] == 1 and ctx["retry_limit"] == 2 and ctx["items"]
    assert corrections and corrections[0]["action"] == EXPECTED_ACTION[name]
    # a correction made through a tool is a recorded, validated tool execution of the new version
    executions = {r["execution_id"] for r in last["package"]["tool_executions"]}
    for c in corrections:
        if c["tool_execution_id"]:
            assert c["tool_execution_id"] in executions


def test_exact_scenarios_b_and_c(svc):
    b = svc.assess(ATLAS_TASK, DOCS, demo_fault={**FAULTS["revenue_31m"], "persistent": True})
    v1 = svc.get(b["versions"][0])
    f = [x for x in v1["validation"]["raw"]["findings"] if x["check"] == "claim_matches_source" and x["status"] == "FAIL"]
    assert f and f[0]["observed"] == "31000000" and f[0]["category"] == "source_accuracy"
    assert svc.get(b["versions"][-1])["remediation"]["corrections"][0]["after"] == "26000000"

    c = svc.assess(ATLAS_TASK, DOCS, demo_fault={**FAULTS["dscr_1_85"], "persistent": True})
    v1 = svc.get(c["versions"][0])
    f = [x for x in v1["validation"]["raw"]["findings"] if x["check"] == "calculation_recomputed" and x["status"] == "FAIL"]
    assert f and f[0]["observed"] == "1.85" and f[0]["expected"] == "1.25"
    last = svc.get(c["versions"][-1])
    assert "DSCR: 1.25x" in last["text"]


def test_unaffected_calculations_are_preserved(svc):
    out = svc.assess(ATLAS_TASK, DOCS, demo_fault={**FAULTS["dscr_1_85"], "persistent": True})
    v1, v2 = (svc.get(v) for v in out["versions"][:2])
    r1 = {k["metric"]: k["result"] for k in v1["package"]["calculations"]}
    r2 = {k["metric"]: k["result"] for k in v2["package"]["calculations"]}
    assert r1.pop("dscr") == "1.85" and r2.pop("dscr") == "1.25" and r1 == r2


def test_control_without_the_corrector_the_case_escalates(svc, monkeypatch):
    """The correction is what fixes the version: with it disabled, the persistent fault fails every time."""
    monkeypatch.setattr(rem_mod.Remediator, "hook", lambda self, target, output, run: output)
    out = svc.assess(ATLAS_TASK, DOCS, demo_fault={**FAULTS["dscr_1_85"], "persistent": True})
    last = svc.get(out["versions"][-1])
    assert len(out["versions"]) == 3 and last["decision"]["action"] == "escalate"


def test_tool_behaviour_findings_are_never_auto_remediated():
    pkg = {"claims": [], "calculations": [], "report": {"version": 1}}
    raw = {"validation_id": "v", "findings": [
        {"finding_id": "f1", "status": "FAIL", "category": "agent_tool_behaviour", "check": "tool_execution_verified",
         "subject": {"tool_execution_id": "te-4"}, "remediable": False}]}
    ctx = rem_mod.build_context(pkg, raw, report_id="r", retry_count=1, retry_limit=2)
    assert ctx.items == [] and ctx.not_remediable == ["f1"]


def test_demo_only_faults_are_refused_by_interface_a(tmp_path):
    app = create_app(settings(tmp_path))
    body = invoke_body(ATLAS_TASK, DOCS, fault=FAULTS["dscr_1_85"])
    assert call(app, "POST", "/uaas/invoke", body, AUTH).status_code == 400


# -- defects found while building the synthetic dataset --------------------------------------------------------

def test_d1_bracketed_negative_is_read_as_negative():
    d = Document.parse("x", "DEMO DATA.\nPeriod: FY2025\nAmounts in EUR thousands\nEBITDA FY2025: (1,200)\n")
    figs = {f.field: f.value for f in d.figures()}
    assert figs == {"ebitda": -1200000}


def test_d2_leverage_on_negative_ebitda_is_not_a_number():
    ctx = RunContext("CASE-T", DocumentStore([]), TraceRecorder())
    with pytest.raises(ToolFailed, match="not meaningful"):
        build_registry().call(ctx, "financial_agent", "calculate_debt_to_ebitda", total_debt="4000000",
                              ebitda="-1250000")
