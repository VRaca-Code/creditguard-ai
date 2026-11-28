"""The framework-independent API layer behind the FastAPI routes: schemas, authentication and authorisation, use
cases, error mapping and server-sent events. Plus static checks on fastapi_app.py, which cannot be imported in
environments without FastAPI."""
import ast
import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from conftest import call, settings
from creditguard.api import schemas, usecases
from creditguard.api.errors import map_exception, validation_details
from creditguard.api.security import Forbidden, Unauthenticated, authorise, principal_from_header
from creditguard.api.sse import event_name, frame, workflow_events
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.security.identity import build_identity
from creditguard.service import ReviewError, UnderwritingService

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
SRC = Path(__file__).resolve().parents[2] / "creditguard/api/fastapi_app.py"


def test_request_models_validate_strictly():
    ok = schemas.AssessmentIn(task=" Assess Atlas ", documents=DOCS)
    assert ok.task == "Assess Atlas"
    for bad in ({"task": ""}, {"task": "x", "unexpected": 1}, {"task": "x", "documents": [DOCS[0], DOCS[0]]},
                {"task": "x", "documents": [{"id": "../etc/passwd", "text": "t"}]}):
        with pytest.raises(ValidationError):
            schemas.AssessmentIn(**bad)
    with pytest.raises(ValidationError):  # the acknowledgement must be literally true
        schemas.StandaloneApprovalIn(acknowledge_not_validated=False)
    with pytest.raises(ValidationError):
        schemas.NoteIn(text="x", kind="approval")
    with pytest.raises(ValidationError):
        schemas.EvidenceSearchIn(query="x", period="2025")
    errs = None
    try:
        schemas.AssessmentIn(task="x", documents=[{"id": "a", "text": "SECRET " * 3}], extra=1)
    except ValidationError as exc:
        errs = validation_details(exc.errors())
    assert errs and "SECRET" not in json.dumps(errs)  # submitted values are never echoed


def test_authentication_and_authorisation(tmp_path):
    s = settings(tmp_path, auth_mode="demo", demo_key_path=str(tmp_path / "k.pem"))
    app = create_app(s)
    verifier, _ = build_identity(s)
    tok = call(app, "POST", "/oidc/token", {"user": "u-reviewer"}).json()["access_token"]
    p = principal_from_header(s, verifier, f"Bearer {tok}")
    assert p.sub == "u-reviewer" and p.can("report.standalone_approve")
    assert principal_from_header(s, verifier, "Bearer forged.token.value") is None
    assert principal_from_header(s, verifier, None) is None
    with pytest.raises(Unauthenticated):
        authorise(None, "report.read", oidc=True)
    with pytest.raises(Forbidden):
        authorise(p, "policy.approve", oidc=True)
    assert authorise(p, "report.read", oidc=True) is p


def test_error_mapping_is_structured():
    from creditguard.llm import LLMError

    assert map_exception(Unauthenticated("x"))[:2] == (401, "unauthenticated")
    assert map_exception(Forbidden("x"))[:2] == (403, "forbidden")
    assert map_exception(KeyError("rpt"))[:2] == (404, "not_found")
    assert map_exception(ReviewError("x"))[:2] == (409, "conflict")
    assert map_exception(LLMError("rate limited", 429))[:2] == (429, "model_unavailable")
    status, code, msg = map_exception(RuntimeError("secret internals"))
    assert (status, code) == (500, "internal_error") and "secret" not in msg


def test_sse_frames_and_stream():
    f = frame({"type": "node", "node": "risk_agent", "phase": "end"}, event="node", id=3)
    assert f == 'id: 3\nevent: node\ndata: {"type":"node","node":"risk_agent","phase":"end"}\n\n'
    assert event_name({"node": "x", "phase": "start"}) == "node" and event_name({"type": "status"}) == "status"

    async def slow():
        yield {"type": "started", "thread_id": "t"}
        await asyncio.sleep(0.05)
        yield {"node": "document_agent", "phase": "start"}
        raise RuntimeError("model unavailable")

    async def collect():
        return [x async for x in workflow_events(slow(), heartbeat_s=0.01)]
    out = asyncio.run(collect())
    assert out[0].startswith("id: 1\nevent: started")
    assert any(x == ": heartbeat\n\n" for x in out)
    assert "event: node" in out[-2] and out[-1].startswith("id: 3\nevent: error") and "model unavailable" in out[-1]


def test_use_cases_end_to_end(tmp_path):
    s = settings(tmp_path, validator_mode="not_performed", auth_mode="demo", demo_key_path=str(tmp_path / "k.pem"))
    app = create_app(s)
    service, (verifier, _) = app.state.service, build_identity(s)

    def who(user):
        tok = call(app, "POST", "/oidc/token", {"user": user}).json()["access_token"]
        return principal_from_header(s, verifier, f"Bearer {tok}")
    analyst, reviewer, other = who("u-analyst"), who("u-reviewer"), who("u-other-reviewer")
    out = usecases.assess(service, analyst, schemas.AssessmentIn(task=ATLAS_TASK, documents=DOCS))
    assert out.independent_validation == "NOT_PERFORMED" and out.report["state"] == "STANDALONE_REVIEW"
    rid = out.report["report_id"]
    with pytest.raises(Forbidden):  # underwriters prepare cases but may not inject faults
        usecases.assess(service, who("u-underwriter"), schemas.AssessmentIn(
            task=ATLAS_TASK, documents=DOCS, demo_fault={"node": "reporting_agent", "type": "unauthorised_tool"}))
    with pytest.raises(ValueError):  # an invalid fault spec is a 400, never a silent no-op
        usecases.assess(service, analyst, schemas.AssessmentIn(task=ATLAS_TASK, documents=DOCS,
                                                               demo_fault={"node": "reporting_agent"}))
    org = usecases.scope(reviewer, True)
    assert [r.report_id for r in usecases.list_reports(service, org)] == [rid]
    with pytest.raises(KeyError):
        usecases.get_report(service, usecases.scope(other, True), rid)
    usecases.add_note(service, reviewer, org, rid, schemas.NoteIn(text="Need FY2026 budget.",
                                                                  kind="information_request"))
    with pytest.raises(ReviewError, match="separation of duties"):
        usecases.approve_standalone(service, analyst, org, rid,
                                    schemas.StandaloneApprovalIn(acknowledge_not_validated=True), True)
    done = usecases.approve_standalone(service, reviewer, org, rid,
                                       schemas.StandaloneApprovalIn(acknowledge_not_validated=True), True)
    assert done["state"] == "STANDALONE_APPROVED" and done["standalone_review"]["reviewer_id"] == "u-reviewer"
    ev = usecases.evidence_export(service, reviewer, org, rid)
    assert ev["is_validation_report"] is False and ev["human_review"]["standalone_review"]
    hits = usecases.evidence_search(service, reviewer, schemas.EvidenceSearchIn(query="cash flow available for "
                                                                                     "debt service"))
    assert hits.hits and hits.hits[0].document_id == "atlas-cf-2025" and "keyword" in hits.methods
    assert usecases.evidence_search(service, other, schemas.EvidenceSearchIn(query="EBITDA")).hits == []
    ans = usecases.review_answer(reviewer, schemas.CaseReviewIn(action="approve", acknowledge_not_validated=True))
    assert ans["reviewer_id"] == "u-reviewer" and ans["authenticated"] is True
    me = usecases.me(reviewer)
    assert "report.standalone_approve" in me.permissions and me.organisation_id == "org-demo"


def _routes():
    tree = ast.parse(SRC.read_text())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef):
            for d in node.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in (
                        "get", "post", "patch", "put", "delete"):
                    deps = [ast.unparse(a.default) for a in node.args.kwonlyargs + node.args.args
                            if False] + [ast.unparse(x) for x in node.args.defaults]
                    out.append((d.func.attr, d.args[0].value, node.name, deps))
    return out


def test_every_fastapi_route_requires_authentication_and_is_typed():
    routes = _routes()
    assert len(routes) >= 15
    for method, path, name, deps in routes:
        assert any(x.startswith("Depends(require(") or x == "Depends(org_scope)" for x in deps), (path, deps)
    paths = {p for _, p, _, _ in routes}
    assert {"/api/v2/assessments", "/api/v2/cases", "/api/v2/cases/{thread_id}/review",
            "/api/v2/cases/{thread_id}/cancel", "/api/v2/cases/{thread_id}/recover",
            "/api/v2/evidence-exports/{report_id}", "/api/v2/evidence/search"} <= paths
    src = SRC.read_text()
    assert 'app.mount("/", legacy)' in src  # /uaas/invoke and every v1 route stay served
    assert "text/event-stream" in src and "run_in_threadpool" in src
