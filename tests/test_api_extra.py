"""Phase 4 API: dashboard, audit, export, stress tests, evaluations, validator status, topology, health/ready/metrics.
All figures asserted here come from assessments run in the test, never from fixtures of the endpoint itself."""
import json

import pytest

from conftest import call, settings
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


@pytest.fixture
def env(tmp_path):
    app = create_app(settings(tmp_path, auth_mode="demo", demo_key_path=str(tmp_path / "k.pem")))
    tok = lambda u: {"authorization": "Bearer " + call(app, "POST", "/oidc/token", {"user": u}).json()["access_token"]}  # noqa: E731
    r = call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS}, headers=tok("u-analyst"))
    return app, tok, r.json()["report"]


def test_dashboard_reflects_persisted_reports(env):
    app, tok, r = env
    d = call(app, "GET", "/api/v1/dashboard", headers=tok("u-auditor")).json()
    assert d["reports"] == 1 and d["cases"] == 1 and d["awaiting_review"] == 1
    assert d["by_validator_mode"] == {"mock": 1} and d["validator_mode"] == "mock"
    assert d["validation_coverage"] == 1.0 and d["recent"][0]["report_id"] == r["report_id"]


def test_audit_trail_is_chronological_and_filterable(env):
    app, tok, r = env
    call(app, "POST", f"/api/v1/reports/{r['report_id']}/release", {}, headers=tok("u-reviewer"))
    a = call(app, "GET", "/api/v1/audit?limit=1000", headers=tok("u-auditor")).json()
    types = {e["type"] for e in a["events"]}
    assert {"report.state", "validation.submitted", "validation.result", "enforcement.decision", "tool.execution",
            "review.release"} <= types
    ats = [e["at"] for e in a["events"]]
    assert ats == sorted(ats)
    only = call(app, "GET", "/api/v1/audit?type=review.", headers=tok("u-auditor")).json()
    assert only["events"] and all(e["type"].startswith("review.") for e in only["events"])


def test_exports(env):
    app, tok, r = env
    j = call(app, "GET", f"/api/v1/reports/{r['report_id']}/export.json", headers=tok("u-analyst"))
    body = json.loads(j.body)
    assert j.status_code == 200 and body["text"] == r["text"] and "Mock validation, not UAAS" in body["validation_banner"]
    assert "attachment" in j.headers["content-disposition"]
    p = call(app, "GET", f"/api/v1/reports/{r['report_id']}/export.pdf", headers=tok("u-analyst"))
    assert p.status_code == 200 and p.body[:5] == b"%PDF-" and p.headers["content-type"] == "application/pdf"


def test_pdf_text_matches_the_report(env, tmp_path):
    pdfplumber = pytest.importorskip("pdfplumber")
    app, tok, r = env
    p = call(app, "GET", f"/api/v1/reports/{r['report_id']}/export.pdf", headers=tok("u-analyst"))
    f = tmp_path / "r.pdf"
    f.write_bytes(p.body)
    with pdfplumber.open(f) as pdf:
        text = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
    assert "Mock validation, not UAAS" in text and "Validated by UAAS" not in text
    assert "DSCR: 1.25x" in text


def test_raw_validation_needs_permission(env):
    app, tok, r = env
    assert call(app, "GET", f"/api/v1/reports/{r['report_id']}/validation/raw", headers=tok("u-analyst")).status_code == 403
    raw = call(app, "GET", f"/api/v1/reports/{r['report_id']}/validation/raw", headers=tok("u-auditor")).json()
    assert raw["mode"] == "mock" and raw["raw"]["validator"]["mode"] == "mock"


def test_stress_tests_use_the_reports_observed_figures(env):
    app, tok, r = env
    defaults = call(app, "GET", "/api/v1/stress-tests/defaults", headers=tok("u-analyst")).json()
    assert {s["scenario_id"] for s in defaults} == {"rev-10", "rev-20", "rev-30", "rate+200", "combined"}
    out = call(app, "POST", "/api/v1/stress-tests", {"report_id": r["report_id"]}, headers=tok("u-analyst")).json()
    assert out["baseline"]["basis"] == "observed historical" and out["baseline"]["cfads"] == "2500000"
    assert all(res["basis"] == "projected scenario" for res in out["results"])
    custom = call(app, "POST", "/api/v1/stress-tests", {"report_id": r["report_id"], "scenarios": [
        {"scenario_id": "cf-50", "name": "Operating cash flow down 50%", "ocf_change_pct": "-50"}]},
        headers=tok("u-analyst")).json()
    dscr = next(m for m in custom["results"][0]["metrics"] if m["metric"] == "dscr")
    assert dscr["baseline"] == "1.25" and dscr["stressed"] == "0.63" and dscr["breach_stressed"] is True
    bad = call(app, "POST", "/api/v1/stress-tests", {"report_id": r["report_id"], "scenarios": [
        {"scenario_id": "x", "name": "x", "contribution_margin_pct": "150"}]}, headers=tok("u-analyst"))
    assert bad.status_code == 400


def test_evaluations_keep_mock_and_real_apart(env):
    app, tok, _ = env
    e = call(app, "GET", "/api/v1/evaluations", headers=tok("u-auditor")).json()
    assert e["results"]["mock"]["validator"]["mode"] == "mock" and e["results"]["real"] is None
    assert call(app, "POST", "/api/v1/evaluations/run", headers=tok("u-auditor")).status_code == 403


def test_status_topology_health_ready_metrics(env):
    app, tok, _ = env
    v = call(app, "GET", "/api/v1/validation/status", headers=tok("u-auditor")).json()
    assert v["mode"] == "mock" and v["independent"] is False and v["label"] == "Mock validation, not UAAS"
    t = call(app, "GET", "/api/v1/workflow/topology", headers=tok("u-auditor")).json()
    assert t["framework"] == "langgraph" and t["active_orchestrator"] in ("legacy", "langgraph")
    assert call(app, "GET", "/health").json()["status"] == "ok"
    ready = call(app, "GET", "/ready").json()
    assert ready["ready"] and ready["checks"]["database"] == "ok" and ready["checks"]["identity"] == "ok"
    m = call(app, "GET", "/metrics").body.decode()
    assert 'creditguard_http_requests_total{route="/api/v1/assessments",method="POST",status="200"} 1' in m
    me = call(app, "GET", "/api/v1/me", headers=tok("u-reviewer")).json()
    assert me["roles"] == ["risk_reviewer"] and "report.release" in me["permissions"]
