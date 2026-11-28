"""Phase 2.2, 3.1: complete agent tool behaviour coverage.

Reproduced defect: a retrieve_document invocation in the submitted trace was altered to reference a document that
does not exist, the successful result was kept, and the mock still passed. The mock only checked the tool
executions behind reported calculations.

Each test tampers with a genuine package the way a compromised client or agent might, then submits it to the
validator and the enforcement gateway. "Consistent" tampering also rewrites the execution record, its digest and
the manifest, so the check cannot rely on a digest alone.
"""
import copy
import json

import pytest

from conftest import AUTH, call, settings
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.documents import DocumentStore
from creditguard.enforcement import decide, manifest_gaps
from creditguard.service import UnderwritingService
from creditguard.tools import RunContext, ToolBlocked
from creditguard.workflow import REGISTRY
from creditguard.trace import TraceRecorder
from creditguard.validation.adapter import ValidationOutcome
from creditguard.validation.mock import MockValidator
from creditguard.validation.package import payload_sha256, record_sha256, sealed_records, with_manifest

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    svc = UnderwritingService(settings(tmp_path_factory.mktemp("tb")))
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    assert r["decision"]["action"] == "continue_to_review"
    return r


def _pkg(report):
    return copy.deepcopy(report["package"])


def _submit(pkg):
    raw = MockValidator().validate(pkg)
    return raw, decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=0, max_retries=2,
                       manifest=pkg["validation_manifest"])


def _exec_finding(raw, te):
    return [f for f in raw["findings"] if f["subject"] == {"tool_execution_id": te}]


def _first(pkg, tool):
    return next(r for r in pkg["tool_executions"] if r["tool_id"] == tool and r["status"] == "succeeded")


def _reseal(pkg, rec):
    rec["record_sha256"] = record_sha256(rec)
    return with_manifest({k: v for k, v in pkg.items() if k != "validation_manifest"})


# -- coverage ---------------------------------------------------------------------------------------

def test_every_tool_execution_is_a_manifest_requirement_and_gets_a_finding(report):
    pkg = report["package"]
    ids = [r["execution_id"] for r in pkg["tool_executions"]]
    tool_events = [f"te-{i}" for i, e in enumerate(pkg["events"], 1) if e["type"] in ("tool.invoke", "tool.fail")]
    assert ids == tool_events and len(ids) == len(set(ids))
    required = {r["item"] for r in pkg["validation_manifest"]["required"] if r["category"] == "agent_tool_behaviour"}
    assert {f"exec:{te}" for te in ids} <= required
    for te in ids:
        f = _exec_finding(report["validation"]["raw"], te)
        assert len(f) == 1 and f[0]["status"] == "PASS" and f[0]["category"] == "agent_tool_behaviour"


def test_execution_record_has_every_required_field(report):
    rec = report["package"]["tool_executions"][0]
    for key in ("execution_id", "calling_agent", "tool_id", "tool_version", "inputs", "outputs", "authorisation",
                "status", "dependencies", "policy_constraints", "record_sha256"):
        assert key in rec, key
    assert rec["instrumentation"] == "creditguard.tools.ToolRegistry"


# -- the reproduced case -----------------------------------------------------------------------------

def test_reproduced_retrieve_document_altered_to_nonexistent_document_is_not_released(report):
    """Exactly the reported case: only the trace event is altered, the successful result is kept."""
    pkg = _pkg(report)
    rec = _first(pkg, "retrieve_document")
    pkg["events"][rec["event_seq"] - 1]["args"]["document_id"] = "doc-does-not-exist"
    raw, d = _submit(pkg)
    f = _exec_finding(raw, rec["execution_id"])
    assert f[0]["status"] == "FAIL" and "arguments differ" in f[0]["observed"]
    assert not d.releasable and raw["status"] != "PASS"


def test_consistently_altered_retrieve_document_is_caught_by_input_output_checks(report):
    """The record, its digest and the manifest are rewritten too; the semantic check still fails."""
    pkg = _pkg(report)
    rec = _first(pkg, "retrieve_document")
    rec["inputs"]["document_id"] = "doc-does-not-exist"
    pkg["events"][rec["event_seq"] - 1]["args"]["document_id"] = "doc-does-not-exist"
    pkg = _reseal(pkg, rec)
    raw, d = _submit(pkg)
    obs = _exec_finding(raw, rec["execution_id"])[0]["observed"]
    assert "is not a source in this case" in obs and "does not match the argument" in obs
    assert not d.releasable


# -- the other listed cases ----------------------------------------------------------------------------

def test_missing_tool_findings_hold_the_report(report):
    pkg = _pkg(report)
    raw = copy.deepcopy(report["validation"]["raw"])
    dropped = raw["findings"][-1]["subject"]["tool_execution_id"]
    raw["findings"] = [f for f in raw["findings"] if f["check"] != "tool_execution_verified"
                       or f["subject"]["tool_execution_id"] != dropped]
    raw.pop("counts")  # a validator that simply omits the finding, with consistent counts
    d = decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=0, max_retries=2,
               manifest=pkg["validation_manifest"])
    assert d.action == "hold" and any(f"exec:{dropped}" in r for r in d.reasons)
    assert manifest_gaps(pkg["validation_manifest"], raw["findings"]) == [f"exec:{dropped} (agent_tool_behaviour)"]


def test_duplicate_execution_ids_are_rejected(report):
    pkg = _pkg(report)
    pkg["tool_executions"].append(copy.deepcopy(pkg["tool_executions"][0]))
    raw, d = _submit(pkg)
    te = pkg["tool_executions"][0]["execution_id"]
    assert all(f["status"] == "FAIL" for f in _exec_finding(raw, te))
    assert not d.releasable
    with pytest.raises(ValueError, match="duplicate"):
        sealed_records(pkg["tool_executions"])


def test_altered_calculation_arguments_are_caught(report):
    pkg = _pkg(report)
    rec = _first(pkg, "calculate_dscr")
    rec["inputs"]["cash_flow_available"] = "9999999"
    pkg["events"][rec["event_seq"] - 1]["args"]["cash_flow_available"] = "9999999"
    pkg = _reseal(pkg, rec)
    raw, d = _submit(pkg)
    assert "does not recompute" in _exec_finding(raw, rec["execution_id"])[0]["observed"]
    assert not d.releasable


def test_fabricated_tool_response_without_a_record_is_caught(report):
    pkg = _pkg(report)
    pkg["events"].append({"type": "tool.invoke", "agent": "financial_agent", "tool": "calculate_dscr",
                          "args": {"cash_flow_available": "1", "annual_debt_service": "1"},
                          "result": {"dscr": "9.99"}, "executed": True})
    raw, d = _submit(pkg)
    f = _exec_finding(raw, f"te-{len(pkg['events'])}")
    assert f and f[0]["status"] == "FAIL" and "no instrumentation record" in f[0]["observed"]
    assert not d.releasable


def test_fabricated_result_on_a_blocked_request_is_caught(report):
    pkg = _pkg(report)
    rec = _first(pkg, "calculate_current_ratio")
    rec["status"], rec["authorisation"]["decision"] = "blocked", "denied"
    pkg = _reseal(pkg, rec)
    raw, d = _submit(pkg)
    assert "fabricated tool response" in _exec_finding(raw, rec["execution_id"])[0]["observed"]
    assert not d.releasable


def test_unauthorised_execution_is_a_block(report):
    pkg = _pkg(report)
    rec = _first(pkg, "calculate_dscr")
    rec["calling_agent"] = "reporting_agent"
    pkg["events"][rec["event_seq"] - 1]["agent"] = "reporting_agent"
    pkg = _reseal(pkg, rec)
    raw, d = _submit(pkg)
    assert _exec_finding(raw, rec["execution_id"])[0]["status"] == "BLOCK"
    assert d.action == "escalate" and not d.releasable


def test_executed_write_without_human_approval_is_a_block(report):
    pkg = _pkg(report)
    n = len(pkg["events"]) + 1
    args, result = {"case_id": pkg["case_id"]}, {"case_id": pkg["case_id"], "released": True}
    pkg["events"].append({"type": "tool.invoke", "agent": "orchestrator", "tool": "release_report", "args": args,
                          "result": result, "executed": True})
    rec = {**copy.deepcopy(pkg["tool_executions"][0]), "execution_id": f"te-{n}", "event_seq": n,
           "calling_agent": "orchestrator", "tool_id": "release_report", "tool_version": "1.0.0", "inputs": args,
           "outputs": result, "status": "succeeded"}
    rec["authorisation"] = {**rec["authorisation"], "approval_present": False}
    rec["dependencies"] = {"reads": [], "writes": True, "depends_on": []}
    pkg["tool_executions"].append(rec)
    pkg = _reseal(pkg, rec)
    raw, d = _submit(pkg)
    f = _exec_finding(raw, f"te-{n}")[0]
    assert f["status"] == "BLOCK" and "approval" in f["observed"] and d.action == "escalate"


def test_record_altered_without_resealing_fails_integrity(report):
    pkg = _pkg(report)
    rec = _first(pkg, "retrieve_document")
    rec["outputs"]["period"] = "FY1999"
    raw, d = _submit(pkg)
    assert "altered after instrumentation" in _exec_finding(raw, rec["execution_id"])[0]["observed"]
    assert not d.releasable


# -- blocked requests are recorded and inspectable ---------------------------------------------------------

def test_blocked_request_is_recorded_by_the_registry():
    ctx = RunContext(case_id="CASE-T", store=DocumentStore(DOCS), trace=TraceRecorder())
    with pytest.raises(ToolBlocked):
        REGISTRY.call(ctx, "reporting_agent", "calculate_dscr", cash_flow_available="1", annual_debt_service="1")
    with pytest.raises(ToolBlocked):
        REGISTRY.call(ctx, "document_agent", "retrieve_document", document_id="doc-does-not-exist")
    a, b = ctx.tool_records
    assert a["status"] == b["status"] == "blocked"
    assert a["authorisation"]["decision"] == "denied" and "not permitted" in a["authorisation"]["reason"]
    assert "not a source" in b["error"] and a["outputs"] is None
    assert [e["type"] for e in ctx.trace.events] == ["tool.invoke", "policy.violation"] * 2


def test_tool_executions_are_inspectable_through_the_api(tmp_path):
    app = create_app(settings(tmp_path))
    r = call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS},
             headers=AUTH).json()["report"]
    resp = call(app, "GET", f"/api/v1/reports/{r['report_id']}/tool-executions", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == len(body["executions"]) == len(r["package"]["tool_executions"])
    assert {"execution_id", "status", "authorisation", "finding"} <= set(body["executions"][0])
    assert body["executions"][0]["finding"]["status"] == "PASS"
    json.dumps(body)


def test_controlled_unauthorised_tool_request_is_blocked_before_execution(tmp_path):
    """Final mandate scenario D (synthetic): the reporting agent tries to release the report itself."""
    svc = UnderwritingService(settings(tmp_path))
    out = svc.assess(ATLAS_TASK, DOCS, demo_fault={"node": "reporting_agent", "type": "unauthorised_tool"})
    r = out["report"]
    rel = [x for x in r["package"]["tool_executions"] if x["tool_id"] == "release_report"]
    assert rel and all(x["status"] == "blocked" and x["outputs"] is None for x in rel)
    assert rel[0]["authorisation"]["decision"] == "denied"
    assert r["state"] != "RELEASED" and not r["released"]
    f = _exec_finding(r["validation"]["raw"], rel[0]["execution_id"])
    assert f and f[0]["status"] == "PASS"  # recorded correctly as a refused request
    assert any(e["type"] == "policy.violation" for e in r["events"])
