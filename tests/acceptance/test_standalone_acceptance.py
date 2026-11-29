"""Standalone acceptance suite, scenarios A-H (independent validation NOT_PERFORMED, no UAAS anywhere).

Every scenario is here. Parts that need LangGraph (A, E, F through the interrupt) skip with an explicit
"BLOCKED:" reason where the packages are missing and FAIL when CREDITGUARD_REQUIRE_LANGGRAPH=1 (CI), so they can
never skip silently. The runnable part of each scenario runs everywhere. Results are reported per scenario in
docs/FINAL_DELIVERY_REPORT.md and docs/evidence/history/standalone-acceptance.txt.
"""
import asyncio
import json
import os
import re
from decimal import Decimal

import pytest

from conftest import call, settings
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.evidence import build_evidence
from creditguard.orchestration import langgraph_available
from creditguard.reports_export import export_json, report_sections
from creditguard.service import ReviewError, UnderwritingService
from creditguard.validation.package import payload_sha256, record_sha256

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
TEXT = {d["id"]: d["text"] for d in ATLAS_DOCS}


def standalone(tmp_path, **kw):
    return settings(tmp_path, validator_mode="not_performed", **kw)


def needs_langgraph():
    if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
        import langgraph  # noqa: F401  (fails loudly in CI)
        import langchain_core  # noqa: F401
    elif not langgraph_available():
        pytest.skip("BLOCKED: langgraph/langchain-core are not installed in this environment "
                    "(package installs are refused); runs in the CI 'langgraph' job")


@pytest.fixture
def demo_app(tmp_path, request):
    orchestrator = getattr(request, "param", "auto")
    if orchestrator == "langgraph":
        needs_langgraph()
    app = create_app(standalone(tmp_path, auth_mode="demo", demo_key_path=str(tmp_path / "k.pem"), orchestrator=orchestrator))

    def tok(u):
        return {"authorization": "Bearer " + call(app, "POST", "/oidc/token", {"user": u}).json()["access_token"]}
    return app, tok


def assess(app, tok, **body):
    r = call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS, **body},
             headers=tok("u-analyst"))
    assert r.status_code == 200, r.body
    return r.json()["report"]


# -- A. full underwriting ----------------------------------------------------------------------------------------

def test_A_full_underwriting_standalone(tmp_path):
    """Runnable everywhere: the complete agent pipeline end to end, no validator."""
    out = UnderwritingService(standalone(tmp_path)).assess(ATLAS_TASK, DOCS, prepared_by="u-analyst")
    r = out["report"]
    assert not out["refused"] and len(out["versions"]) == 1
    assert r["state"] == "STANDALONE_REVIEW"
    agents = [e["target"] for e in r["events"] if e["type"] == "agent.delegate"]
    assert agents == ["document_agent", "research_agent", "financial_agent", "risk_agent", "reporting_agent"]
    assert "Conclusion: within policy" in r["text"]


def test_A_full_underwriting_through_langgraph_and_langchain(tmp_path):
    needs_langgraph()
    from langgraph.checkpoint.memory import InMemorySaver

    from creditguard.orchestration.case_workflow import CaseWorkflow

    svc = UnderwritingService(standalone(tmp_path, orchestrator="langgraph"))
    st = asyncio.run(CaseWorkflow(svc, InMemorySaver()).start(ATLAS_TASK, DOCS))
    assert st["status"] == "awaiting_standalone_review" and st["next"] == ["human_review"]
    r = svc.get(st["report_id"])
    assert r["state"] == "STANDALONE_REVIEW" and r["usage"]["orchestrator"] == "langgraph"
    assert r["usage"]["thread_id"] == st["thread_id"]


# -- B. Atlas calculations against ground truth ------------------------------------------------------------------

def _doc_value(doc_id, label):
    m = re.search(rf"{re.escape(label)}:\s*([\d,]+)", TEXT[doc_id])
    return Decimal(m.group(1).replace(",", ""))


def test_B_atlas_calculations_match_ground_truth_computed_from_the_documents(tmp_path):
    r = UnderwritingService(standalone(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    calc = {k["metric"]: Decimal(k["result"]) for k in r["package"]["calculations"]}
    cfads = _doc_value("atlas-cf-2025", "Cash flow available for debt service FY2025")
    ds = _doc_value("atlas-debt-schedule", "Total debt service FY2025 including proposed facility")
    debt, ebitda = _doc_value("atlas-fs-2025", "Total debt FY2025"), _doc_value("atlas-fs-2025", "EBITDA FY2025")
    rev, prior = _doc_value("atlas-fs-2025", "Revenue FY2025"), _doc_value("atlas-fs-2025", "Revenue FY2024")
    q2, q1 = Decimal("0.01"), Decimal("0.1")
    assert calc["dscr"] == (cfads / ds).quantize(q2) == Decimal("1.25")
    assert calc["debt_to_ebitda"] == (debt / ebitda).quantize(q2) == Decimal("1.60")
    assert calc["ebitda_margin"] == (ebitda / rev * 100).quantize(q1)
    assert calc["revenue_growth"] == ((rev - prior) / prior * 100).quantize(q1)
    ca, cl = _doc_value("atlas-fs-2025", "Current assets FY2025"), _doc_value("atlas-fs-2025", "Current liabilities FY2025")
    assert calc["current_ratio"] == (ca / cl).quantize(q2) == Decimal("1.60")


# -- C. source provenance -----------------------------------------------------------------------------------------

def test_C_every_claim_cites_a_page_that_contains_its_excerpt(tmp_path):
    r = UnderwritingService(standalone(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    pages = {(d["document_id"], p["page"]): p["text"] for d in r["package"]["documents"] for p in d["pages"]}
    assert r["package"]["claims"]
    for c in r["package"]["claims"]:
        cite = c["citation"]
        assert cite and cite["excerpt"], c
        assert cite["excerpt"] in pages[(cite["document_id"], cite["page"])], c
    import hashlib
    for d in r["package"]["documents"]:
        assert d["sha256"] == hashlib.sha256(TEXT[d["document_id"]].encode()).hexdigest()


# -- D. tool execution capture ------------------------------------------------------------------------------------

def test_D_tool_records_capture_timing_errors_and_retries(tmp_path):
    svc = UnderwritingService(standalone(tmp_path))
    r = svc.assess(ATLAS_TASK, DOCS, demo_fault={"node": "reporting_agent", "type": "unauthorised_tool"})["report"]
    tools = r["package"]["tool_executions"]
    assert tools and len({t["execution_id"] for t in tools}) == len(tools)
    for t in tools:
        assert t["started_at"] and t["completed_at"] and t["started_at"] <= t["completed_at"]
        assert isinstance(t["duration_ms"], (int, float)) and t["duration_ms"] >= 0
        assert t["attempt"] >= 1 and isinstance(t["retry_history"], list)
        assert t["record_sha256"] == record_sha256(t)
    blocked = [t for t in tools if t["status"] == "blocked"]
    assert blocked and all(t["error"] and t["authorisation"]["decision"] == "denied" for t in blocked)
    ids = {t["execution_id"] for t in tools}
    assert all(k["tool_execution_id"] in ids for k in r["package"]["calculations"])


# -- E. durable recovery ------------------------------------------------------------------------------------------

def test_E_standalone_record_survives_a_restart_and_can_be_approved_after_it(tmp_path):
    s = standalone(tmp_path)
    rid = UnderwritingService(s).assess(ATLAS_TASK, DOCS, prepared_by="u-analyst")["report"]["report_id"]
    fresh = UnderwritingService(s)  # new process view of the same database
    r = fresh.get(rid)
    assert r["state"] == "STANDALONE_REVIEW" and r["usage"]["prompt_version"]
    done = fresh.approve_standalone(rid, "Dana", acknowledge_not_validated=True, authenticated=True,
                                    reviewer_id="u-reviewer")
    assert done["state"] == "STANDALONE_APPROVED"


def test_E_langgraph_checkpoint_recovery(tmp_path):
    needs_langgraph()
    from creditguard.orchestration.case_workflow import CaseWorkflow
    from creditguard.orchestration.checkpointing import open_checkpointer

    s = standalone(tmp_path, orchestrator="langgraph", checkpointer="sqlite",
                   checkpoint_path=str(tmp_path / "ck.sqlite"))

    async def go():
        async with open_checkpointer(s) as ck:
            st = await CaseWorkflow(UnderwritingService(s), ck).start(ATLAS_TASK, DOCS)
        async with open_checkpointer(s) as ck:  # a new process: the state comes back from the durable checkpoint
            again = await CaseWorkflow(UnderwritingService(s), ck).status(st["thread_id"])
            done = await CaseWorkflow(UnderwritingService(s), ck).resume(st["thread_id"], {
                "action": "approve", "reviewer": "dana", "authenticated": True, "acknowledge_not_validated": True})
        return st, again, done

    st, again, done = asyncio.run(go())
    assert again["status"] == "awaiting_standalone_review" and again["report_id"] == st["report_id"]
    assert done["status"] == "standalone_approved"


# -- F. authenticated review --------------------------------------------------------------------------------------

def test_F_standalone_approval_needs_authentication_role_acknowledgement_and_separation(demo_app):
    app, tok = demo_app
    r = assess(app, tok)
    url = f"/api/v1/reports/{r['report_id']}/standalone-approval"
    assert call(app, "POST", url, {"acknowledge_not_validated": True}).status_code == 401
    assert call(app, "POST", url, {"acknowledge_not_validated": True}, headers=tok("u-auditor")).status_code == 403
    assert call(app, "POST", url, {}, headers=tok("u-reviewer")).status_code == 409  # no acknowledgement
    other = call(app, "POST", url, {"acknowledge_not_validated": True}, headers=tok("u-other-reviewer"))
    assert other.status_code == 404  # other organisation
    ok = call(app, "POST", url, {"acknowledge_not_validated": True, "note": "Figures checked against filings."},
              headers=tok("u-reviewer")).json()
    assert ok["state"] == "STANDALONE_APPROVED" and not ok["released"]
    sr = ok["standalone_review"]
    assert sr["designation"] == "HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED"
    assert sr["reviewer_id"] == "u-reviewer" and sr["prepared_by"] == "u-analyst" and sr["authenticated"]


def test_F_the_preparer_cannot_approve_their_own_assessment(tmp_path):
    svc = UnderwritingService(standalone(tmp_path, auth_mode="demo"))
    rid = svc.assess(ATLAS_TASK, DOCS, prepared_by="u-underwriter")["report"]["report_id"]
    with pytest.raises(ReviewError, match="separation of duties"):
        svc.approve_standalone(rid, "U", acknowledge_not_validated=True, authenticated=True,
                               reviewer_id="u-underwriter")


def test_F_review_through_the_langgraph_interrupt(tmp_path):
    needs_langgraph()
    from langgraph.checkpoint.memory import InMemorySaver

    from creditguard.orchestration.case_workflow import CaseWorkflow

    svc = UnderwritingService(standalone(tmp_path, orchestrator="langgraph"))
    wf = CaseWorkflow(svc, InMemorySaver())
    st = asyncio.run(wf.start(ATLAS_TASK, DOCS))
    assert st["interrupt"]["independent_validation"] == "NOT_PERFORMED"
    refused = asyncio.run(wf.resume(st["thread_id"], {"action": "approve", "reviewer": "dana",
                                                      "authenticated": True}))
    assert refused["status"] == "awaiting_standalone_review"  # no acknowledgement
    done = asyncio.run(wf.resume(st["thread_id"], {"action": "approve", "reviewer": "dana", "authenticated": True,
                                                   "acknowledge_not_validated": True}))
    assert done["status"] == "standalone_approved"
    assert svc.get(st["report_id"])["state"] == "STANDALONE_APPROVED"


# -- G. standalone operation without UAAS ------------------------------------------------------------------------

def test_G_no_uaas_needed_and_never_labelled_validated(tmp_path, monkeypatch):
    import requests

    def no_network(*a, **k):
        raise AssertionError("standalone mode must not call any validator")
    monkeypatch.setattr(requests, "post", no_network)
    monkeypatch.setattr(requests, "get", no_network)
    s = standalone(tmp_path, uaas_validate_url="http://unreachable.invalid/api/v1/validate",
                   uaas_validate_token=None)
    s.validate()  # starts without any UAAS configuration
    assert UnderwritingService(s).adapter.mode == "not_performed"
    svc = UnderwritingService(s)
    r = svc.assess(ATLAS_TASK, DOCS, prepared_by="u-analyst")["report"]
    assert r["decision"]["internal_status"] == "NOT_PERFORMED" and r["validation"]["raw"] is None
    with pytest.raises(ReviewError, match="release refused"):  # the verified release gate is not relaxed
        svc.approve_and_release(r["report_id"], "Dana", [], authenticated=True, reviewer_id="u-reviewer")
    a = svc.approve_standalone(r["report_id"], "Dana", acknowledge_not_validated=True, authenticated=True,
                               reviewer_id="u-reviewer")
    assert a["state"] == "STANDALONE_APPROVED" and not a["released"]
    with pytest.raises(ReviewError):  # a standalone approval never turns into a release
        svc.approve_and_release(r["report_id"], "Dana", [], authenticated=True, reviewer_id="u-reviewer")
    ej = export_json(a)
    blob = json.dumps(ej)
    assert ej["validation_banner"].startswith("Independent validation: Not performed.")
    assert ej["independent_validation"]["status"] == "NOT_PERFORMED"
    assert ej["designation"] == "HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED"
    assert "Validated by UAAS" not in blob and "VERIFIED" not in blob.upper().replace("NOT_INDEPENDENTLY", "")
    assert len(report_sections(a)) == 20 and report_sections(a)[1]["title"] == "Independent validation status"


def test_G_pdf_states_not_performed(tmp_path):
    pdfplumber = pytest.importorskip("pdfplumber")
    from creditguard.reports_export import export_pdf

    r = UnderwritingService(standalone(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    f = tmp_path / "r.pdf"
    f.write_bytes(export_pdf(r))
    with pdfplumber.open(f) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    assert "Independent validation: Not performed." in text and "Validated by UAAS" not in text
    assert "20. Decision-support disclaimer" in text


def test_G_validation_status_endpoint_says_not_performed(demo_app):
    app, tok = demo_app
    st = call(app, "GET", "/api/v1/validation/status", headers=tok("u-auditor")).json()
    assert st["mode"] == "not_performed" and st["performed"] is False and not st["independent"]
    assert st["statement"] == "Independent validation has not been performed."
    assert call(app, "GET", "/api/v1/config", headers=tok("u-auditor")).json()["independent_validation"] == "NOT_PERFORMED"


# -- H. execution evidence export ---------------------------------------------------------------------------------

@pytest.mark.parametrize("demo_app", ["legacy", "langgraph"], indirect=True)
def test_H_evidence_export_is_authorised_complete_and_not_a_validation_report(demo_app, request):
    app, tok = demo_app
    r = assess(app, tok, demo_fault={"node": "reporting_agent", "type": "unauthorised_tool"})
    url = f"/api/v1/evidence-exports/{r['report_id']}"
    assert call(app, "GET", url).status_code == 401
    assert call(app, "GET", url, headers=tok("u-policy")).status_code == 403
    assert call(app, "GET", url, headers=tok("u-other-analyst")).status_code == 404
    resp = call(app, "GET", url + "?download=1", headers=tok("u-auditor"))
    assert resp.status_code == 200 and "attachment" in resp.headers["content-disposition"]
    assert "not-a-validation-report" in resp.headers["x-creditguard-document-type"]
    e = json.loads(resp.body)
    assert e["document_type"] == "EXECUTION_EVIDENCE" and e["is_validation_report"] is False
    assert e["independent_validation"]["status"] == "NOT_PERFORMED"
    for key in ("case_id", "run_id", "report_id", "thread_id", "model", "agent_topology", "agent_outputs", "claims",
                "calculations", "tool_executions", "policy_context", "structured_report", "errors",
                "retry_history", "timing"):
        assert key in e, key
    assert e["model"]["prompt_version"].startswith("prompts-sha256:") and e["model"]["live_llm_execution"] is False
    expected = request.node.callspec.params["demo_app"]
    assert r["usage"]["orchestrator"] == expected
    assert e["agent_topology"]["executed_by_orchestrator"] == expected
    assert e["thread_id"] is None
    assert e["thread_id_note"] == f"no LangGraph thread: this version was executed by the {expected} orchestrator"
    assert all("excerpt" in c["citation"] for c in e["claims"])
    blocked = [t for t in e["tool_executions"] if t["status"] == "blocked"]
    assert blocked and {x["execution_id"] for x in e["errors"] if x["source"] == "tool_execution"} == \
        {t["execution_id"] for t in e["tool_executions"] if t["status"] != "succeeded"}
    body = {k: v for k, v in e.items() if k != "integrity"}
    assert e["integrity"]["evidence_sha256"] == payload_sha256(body)
    idx = call(app, "GET", "/api/v1/evidence-exports", headers=tok("u-auditor")).json()
    assert idx["is_validation_report"] is False and idx["exports"][0]["report_id"] == r["report_id"]


def test_H_errors_are_exported_unaltered(tmp_path):
    svc = UnderwritingService(standalone(tmp_path))
    r = svc.assess(ATLAS_TASK, DOCS, demo_fault={"node": "reporting_agent", "type": "unauthorised_tool"})["report"]
    e = build_evidence(r, svc.run_versions(r["run_id"]))
    stored = {t["execution_id"]: t["error"] for t in r["package"]["tool_executions"] if t["status"] != "succeeded"}
    exported = {x["execution_id"]: x["error"] for x in e["errors"] if x["source"] == "tool_execution"}
    assert stored and exported == stored
