"""API v2 case workflows are scoped to the caller's organisation and need the matching permission.

Defect found in the v0.9.0 static review: GET/POST /api/v2/cases/{thread_id}[/history|/review|/cancel|/recover]
checked only that the caller was signed in, so a user of one organisation could read, review, cancel or recover
another organisation's case if they knew its thread id. LangGraph is not installed here, so the routes run with
a TEST DOUBLE workflow (``workflow_factory``); the route-level checks under test are the production code."""

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from conftest import call
from creditguard.api_cases import case_routes, org_denied
from creditguard.config import Settings
from creditguard.security.identity import Principal

USERS = {
    "analyst-a": Principal("analyst-a", "Analyst A", "org-a", frozenset({"credit_analyst"}), "demo"),
    "auditor-a": Principal("auditor-a", "Auditor A", "org-a", frozenset({"auditor"}), "demo"),
    "analyst-b": Principal("analyst-b", "Analyst B", "org-b", frozenset({"credit_analyst"}), "demo"),
    "reviewer-b": Principal("reviewer-b", "Reviewer B", "org-b", frozenset({"risk_reviewer"}), "demo"),
}


class FakeWorkflow:
    """TEST DOUBLE: one case owned by org-a; records the calls that reach it."""

    def __init__(self):
        self.calls = []

    async def status(self, tid):
        if tid != "case-a":
            raise KeyError(tid)
        return {"thread_id": tid, "organisation_id": "org-a", "status": "awaiting_review"}

    async def history(self, tid):
        self.calls.append(("history", tid))
        return []

    async def resume(self, tid, answer):
        self.calls.append(("resume", tid))
        return {"thread_id": tid}

    def cancel(self, tid):
        self.calls.append(("cancel", tid))

    async def recover(self, tid):
        self.calls.append(("recover", tid))
        return {"thread_id": tid}

    async def start(self, task, docs, **kw):
        self.calls.append(("start", kw.get("organisation_id")))
        return {"thread_id": "case-new"}


def _guard(fn=None, *, permission=None):
    """The production guard's contract: 401 without a principal, 403 without the permission."""
    def deco(f):
        async def wrapper(request: Request):
            who = USERS.get(request.headers.get("x-user", ""))
            if who is None:
                return JSONResponse({"error": "Sign in."}, status_code=401)
            if permission and not who.can(permission):
                return JSONResponse({"error": "forbidden"}, status_code=403)
            request.state.principal = who
            return await f(request)
        return wrapper
    return deco(fn) if fn is not None else deco


async def _read_json(request):
    try:
        return await request.json()
    except Exception:  # noqa: BLE001
        return {}


@pytest.fixture
def wf():
    return FakeWorkflow()


@pytest.fixture
def app(wf):
    routes, _ = case_routes(Settings(), None, _guard, lambda r: None, _read_json,
                            workflow_factory=lambda: wf, available=lambda: True)
    return Starlette(routes=routes)


def _as(user):
    return {"x-user": user}


def test_owner_organisation_can_read_its_case(app, wf):
    r = call(app, "GET", "/api/v2/cases/case-a", headers=_as("auditor-a"))
    assert r.status_code == 200 and r.json()["organisation_id"] == "org-a"
    assert call(app, "GET", "/api/v2/cases/case-a/history", headers=_as("auditor-a")).status_code == 200


@pytest.mark.parametrize("method,path", [("GET", ""), ("GET", "/history"), ("POST", "/review"),
                                         ("POST", "/cancel"), ("POST", "/recover")])
def test_other_organisation_gets_404_and_nothing_runs(app, wf, method, path):
    user = "reviewer-b" if path == "/review" else "analyst-b"
    r = call(app, method, f"/api/v2/cases/case-a{path}", {"action": "approve"} if method == "POST" else None,
             headers=_as(user))
    assert r.status_code == 404, r.body
    assert "org-a" not in r.body.decode()
    assert wf.calls == []


def test_unknown_case_is_404(app):
    assert call(app, "POST", "/api/v2/cases/case-x/cancel", headers=_as("analyst-a")).status_code == 404


def test_cancel_and_recover_need_case_prepare(app, wf):
    assert call(app, "POST", "/api/v2/cases/case-a/cancel", headers=_as("auditor-a")).status_code == 403
    assert call(app, "POST", "/api/v2/cases/case-a/recover", headers=_as("auditor-a")).status_code == 403
    r = call(app, "POST", "/api/v2/cases/case-a/cancel", headers=_as("analyst-a"))
    assert r.status_code == 202 and wf.calls == [("cancel", "case-a")]


def test_start_needs_case_prepare_and_records_the_callers_organisation(app, wf):
    body = {"task": "Assess the facility", "documents": []}
    assert call(app, "POST", "/api/v2/cases", body, headers=_as("auditor-a")).status_code == 403
    assert call(app, "POST", "/api/v2/cases", body).status_code == 401
    r = call(app, "POST", "/api/v2/cases", body, headers=_as("analyst-b"))
    assert r.status_code == 201 and wf.calls == [("start", "org-b")]


def test_org_rule_matches_api_v1():
    assert org_denied(USERS["analyst-b"], "org-a") is True
    assert org_denied(USERS["analyst-a"], "org-a") is False
    legacy = Principal("api-token", "API token", "demo-org", frozenset(), "legacy-token")
    assert org_denied(legacy, "org-a") is False  # legacy single-token mode: no organisation filter, as in v1
    assert org_denied(None, "org-a") is False
