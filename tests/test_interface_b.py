import pytest

from conftest import call, settings
from creditguard.app import create_app
from creditguard.demo_data import SCENARIOS
from creditguard.enforcement import UAAS_TO_INTERNAL, decide, overall_status
from creditguard.service import ReviewError, UnderwritingService
from creditguard.validation.adapter import ValidationOutcome

BASE = SCENARIOS[0]
DOCS = [{"id": d["id"], "text": d["text"]} for d in BASE["documents"]]


@pytest.fixture
def svc(tmp_path):
    return UnderwritingService(settings(tmp_path))


def _checks(report, status):
    return {f["check"] for f in report["validation"]["raw"]["findings"] if f["status"] == status}


def test_baseline_passes_mock_and_is_labelled(svc):
    out = svc.assess(BASE["task"], DOCS)
    r = out["report"]
    assert r["validation"]["mode"] == "mock"
    assert r["validation"]["raw"]["validator"]["mode"] == "mock"
    assert r["decision"]["internal_status"] == "PASS" and r["decision"]["action"] == "continue_to_review"
    assert r["decision"]["gaps"], "gaps must be listed, never hidden"
    assert r["verification_valid"] is True
    pkg = r["package"]
    assert all(c["citation"] for c in pkg["claims"])
    for k in pkg["calculations"]:
        assert all(i["claim_id"] for i in k["inputs"])
        n = int(k["tool_execution_id"].split("-")[1])
        ev = pkg["events"][n - 1]
        assert ev["type"] == "tool.invoke" and ev["executed"] is True


@pytest.mark.parametrize("node,check", [
    ("financial_agent", "calculation_recomputed"),
    ("document_agent", "claim_matches_source"),
    ("research_agent", "claim_has_citation"),
    ("risk_agent", "conclusion_consistent_with_policy"),
    ("reporting_agent", "claim_matches_source"),
    ("orchestrator", "claim_matches_source"),
])
def test_faults_are_caught_then_remediated(svc, node, check):
    out = svc.assess(BASE["task"], DOCS, demo_fault={"node": node, "type": "corrupt_output"}, seed=0)
    first, last = svc.get(out["versions"][0]), out["report"]
    assert first["decision"]["internal_status"] == "FAIL" and check in _checks(first, "FAIL"), _checks(first, "FAIL")
    assert first["superseded_by"] == last["report_id"]  # original findings stay on record
    assert last["version"] == 2 and last["decision"]["internal_status"] == "PASS"


def test_retries_are_bounded(tmp_path):
    svc = UnderwritingService(settings(tmp_path, max_agent_retries=0))
    out = svc.assess(BASE["task"], DOCS, demo_fault={"node": "financial_agent", "type": "corrupt_output"})
    assert len(out["versions"]) == 1 and out["report"]["decision"]["action"] == "escalate"


def test_text_edits_are_refused_and_commentary_is_kept_apart(svc):
    # Phase 2.1: free-text editing of the validated report is disabled (was: edit -> draft -> revalidate)
    r = svc.assess(BASE["task"], DOCS)["report"]
    with pytest.raises(ReviewError, match="disabled"):
        svc.edit_text(r["report_id"], r["text"].replace("1.25x", "1.85x"))
    after = svc.add_commentary(r["report_id"], "reviewer@bank.example", "Headroom is thin; check covenants.", False)
    assert after["text"] == r["text"] and after["verification_valid"] is True
    assert after["commentary"][0]["validated"] is False and after["commentary"][0]["text"].startswith("Headroom")
    with pytest.raises(ReviewError, match="lending decision"):
        svc.add_commentary(r["report_id"], "reviewer", "Loan approved.", False)


def test_release_after_review(svc):
    r = svc.assess(BASE["task"], DOCS)["report"]
    done = svc.approve_and_release(r["report_id"], "reviewer@bank.example", [])
    assert done["released"] == 1
    kinds = [e["type"] for e in done["review"]["events"]]
    assert kinds == ["human.approve", "tool.invoke"]


def test_missing_input_sends_no_dscr_calculation(svc):
    r = svc.assess(SCENARIOS[2]["task"], [{"id": d["id"], "text": d["text"]} for d in SCENARIOS[2]["documents"]])
    pkg = r["report"]["package"]
    assert "dscr" not in {k["metric"] for k in pkg["calculations"]}
    assert "total_debt_service" not in {c["field"] for c in pkg["claims"]}


def test_release_blocked_after_failed_validation(tmp_path):
    svc = UnderwritingService(settings(tmp_path, max_agent_retries=0))
    r = svc.assess(BASE["task"], DOCS, demo_fault={"node": "financial_agent", "type": "corrupt_output"})["report"]
    with pytest.raises(ReviewError, match="awaiting human review"):
        svc.approve_and_release(r["report_id"], "r", [])


def test_unavailable_validator_holds_report(tmp_path):
    s = settings(tmp_path, validator_mode="real", uaas_validate_token="t",
                 uaas_validate_url="http://127.0.0.1:9/api/v1/validate", validate_timeout_s=1)
    svc = UnderwritingService(s)
    r = svc.assess(BASE["task"], DOCS)["report"]
    assert r["decision"]["internal_status"] == "UNAVAILABLE" and r["decision"]["action"] == "hold"
    with pytest.raises(ReviewError):
        svc.approve_and_release(r["report_id"], "r", [])


def test_status_mapping_table():
    assert UAAS_TO_INTERNAL == {"PASS": "PASS", "WARN": "WARNING", "FAIL": "FAIL", "BLOCK": "FAIL",
                                "INCONCLUSIVE": "INCONCLUSIVE", "SKIP-NA": None, "SKIP-ERR": "UNAVAILABLE"}
    f = lambda *ss: [{"status": s} for s in ss]  # noqa: E731
    assert overall_status(f("PASS", "WARN", "INCONCLUSIVE")) == "WARN"
    assert overall_status(f("PASS", "SKIP-ERR", "WARN")) == "SKIP-ERR"
    assert overall_status(f("FAIL", "BLOCK")) == "BLOCK"
    assert overall_status(f("PASS", "SKIP-NA")) == "PASS"


# Phase 2.2: findings carry every field the strict response model requires (severity, subject, remediable)
COVER = [{"finding_id": f"c{i}", "check": c, "category": cat, "status": "PASS", "severity": "info",
          "subject": {"claim_id": f"c{i}"}, "remediable": False} for i, (c, cat) in enumerate(
    [("claim_matches_source", "source_accuracy"), ("calculation_recomputed", "financial_calculations"),
     ("tool_execution_record", "agent_tool_behaviour")])]


H = "a" * 64


def _finding(**kw):
    return {"category": "source_accuracy", "severity": "high", "subject": {"claim_id": "c1"}, "remediable": False,
            **kw}


def _outcome(findings, digest=H, status=None):
    # a well-formed response with full mandatory coverage plus the findings under test
    from creditguard.enforcement import overall_status
    return ValidationOutcome("real", True, {
        "validation_id": "val_1", "validator": {"name": "UAAS", "version": "0.2.0", "mode": "real"},
        "payload_sha256": digest, "status": status or overall_status(findings),
        "findings": COVER + [_finding(**f) for f in findings],
        # Phase 2.2: an optional check (in CreditGuard's accepted-gap policy); unknown gaps now hold the report
        "gaps": ["citation_cell_check: not yet supported"]}, digest)


def test_block_is_never_remediable():
    d = decide(_outcome([{"finding_id": "f1", "check": "c", "status": "BLOCK", "remediable": True}]),
               retries_used=0, max_retries=2)
    assert d.internal_status == "FAIL" and d.action == "escalate" and d.escalate_to


def test_warnings_must_be_acknowledged(svc):
    d = decide(_outcome([{"finding_id": "w1", "check": "c", "status": "WARN"}]), retries_used=0, max_retries=2)
    assert d.internal_status == "WARNING" and d.warnings_to_acknowledge == ["w1"]
    assert d.gaps == ["citation_cell_check: not yet supported"] and d.optional_gaps == d.gaps


def test_hash_mismatch_is_not_trusted():
    o = ValidationOutcome("real", True, {"payload_sha256": "other", "findings": [{"status": "PASS"}]}, "mine")
    assert decide(o, retries_used=0, max_retries=2).internal_status == "UNAVAILABLE"


def test_api_exposes_mode_for_every_report(tmp_path):
    app = create_app(settings(tmp_path))
    app.state.service.assess(BASE["task"], DOCS)
    rows = call(app, "GET", "/api/v1/reports").json()
    assert rows and all(r["validator_mode"] == "mock" for r in rows)
    assert call(app, "GET", "/api/v1/config").json()["validator_mode"] == "mock"
    assert call(app, "GET", "/").status_code in (302, 307)


def test_changed_figure_in_the_package_is_caught_by_the_validator(svc):
    # was: edit -> revalidate; now the same tampering is checked where it would arrive, at the validator
    from creditguard.validation.mock import MockValidator
    from creditguard.validation.package import reconcile_text, with_manifest

    r = svc.assess(BASE["task"], DOCS)["report"]
    pkg, problems = reconcile_text(r["text"].replace("DSCR: 1.25x", "DSCR: 1.85x"), r["package"])
    assert problems == []
    findings = MockValidator().validate(with_manifest(pkg))["findings"]
    fails = {f["check"] for f in findings if f["status"] == "FAIL"}
    assert {"calculation_recomputed", "tool_result_matches_report"} <= fails


def test_frontend_is_served(tmp_path):
    app = create_app(settings(tmp_path))
    page = call(app, "GET", "/app/")
    assert page.status_code == 200 and b'id="root"' in page.body
    assert call(app, "GET", "/app/app.js").status_code == 200
    assert len(call(app, "GET", "/api/v1/demo/scenarios").json()) == 8
