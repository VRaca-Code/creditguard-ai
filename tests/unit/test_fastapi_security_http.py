"""HTTP-level regression tests for FastAPI security exception handling."""
import pytest
from fastapi.testclient import TestClient

from conftest import settings
from creditguard.api.fastapi_app import create_app


@pytest.fixture
def client(tmp_path):
    s = settings(
        tmp_path,
        validator_mode="not_performed",
        auth_mode="demo",
        demo_key_path=str(tmp_path / "k.pem"),
    )
    with TestClient(create_app(s)) as c:
        yield c


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer forged.token.value"},
])
def test_authentication_rejection_returns_401(client, headers):
    response = client.get("/api/v2/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"


def test_analyst_case_approval_returns_403(client):
    token = client.post(
        "/oidc/token", json={"user": "u-analyst"}
    )
    assert token.status_code == 200
    response = client.post(
        "/api/v2/cases/security-regression/review",
        json={"action": "approve", "acknowledge_not_validated": True},
        headers={"Authorization": "Bearer " + token.json()["access_token"]},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_authenticated_reviewer_identity(client):
    token = client.post(
        "/oidc/token", json={"user": "u-reviewer"}
    )
    assert token.status_code == 200
    response = client.get(
        "/api/v2/me",
        headers={"Authorization": "Bearer " + token.json()["access_token"]},
    )
    assert response.status_code == 200
    assert response.json()["sub"] == "u-reviewer"
    assert "report.standalone_approve" in response.json()["permissions"]


def test_authenticated_request_audit_subject(client, caplog):
    import json
    import logging

    token = client.post("/oidc/token", json={"user": "u-reviewer"})
    assert token.status_code == 200

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="creditguard.access"):
        response = client.get(
            "/api/v2/me",
            headers={"Authorization": "Bearer " + token.json()["access_token"]},
        )

    assert response.status_code == 200
    records = [
        json.loads(r.getMessage())
        for r in caplog.records
        if r.name == "creditguard.access"
    ]
    assert any(
        r.get("event") == "http.request"
        and r.get("status") == 200
        and r.get("sub") == "u-reviewer"
        for r in records
    )


@pytest.fixture
def portfolio_client(tmp_path):

    import os
    from creditguard.orchestration import langgraph_available

    if not langgraph_available():
        if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
            pytest.fail("LangGraph is required but unavailable")
        pytest.skip("Optional LangGraph dependencies unavailable")
    s = settings(
        tmp_path,
        portfolio_mode=True,
        app_env="staging",
        validator_mode="not_performed",
        auth_mode="demo",
        uaas_test_endpoint=False,
        orchestrator="langgraph",
        demo_key_path=str(tmp_path / "portfolio.pem"),
    )
    with TestClient(create_app(s)) as c:
        yield c


def test_portfolio_visible_identities(portfolio_client):
    response = portfolio_client.get("/oidc/users")
    assert response.status_code == 200
    assert {u["sub"] for u in response.json()} == {
        "u-analyst", "u-auditor"
    }


@pytest.mark.parametrize("user", ["u-analyst", "u-auditor"])
def test_portfolio_allowed_identity(portfolio_client, user):
    response = portfolio_client.post("/oidc/token", json={"user": user})
    assert response.status_code == 200
    me = portfolio_client.get(
        "/api/v2/me",
        headers={"Authorization": "Bearer " + response.json()["access_token"]},
    )
    assert me.status_code == 200
    assert me.json()["sub"] == user


@pytest.mark.parametrize("user", [
    "u-admin", "u-reviewer", "u-underwriter",
    "u-policy", "u-policy2", "u-other-analyst",
    "u-other-reviewer", "unknown", "", None, [], {},
])
def test_portfolio_disallowed_identity(portfolio_client, user):
    response = portfolio_client.post("/oidc/token", json={"user": user})
    assert response.status_code == 403
    assert "access_token" not in response.json()


def test_development_identity_listing_preserved(client):
    response = client.get("/oidc/users")
    assert response.status_code == 200
    assert "u-reviewer" in {u["sub"] for u in response.json()}


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/v1/assessments"),
    ("POST", "/api/v2/assessments"),
    ("POST", "/api/v1/documents/extract"),
    ("POST", "/api/v1/evaluations/run"),
    ("POST", "/api/v1/policies"),
    ("POST", "/api/v1/policies/test/1/approve"),
    ("POST", "/api/v1/reports/test/revalidate"),
    ("POST", "/api/v1/reports/test/release"),
    ("POST", "/api/v1/reports/test/standalone-approval"),
    ("PATCH", "/api/v1/reports/test"),
    ("POST", "/api/v2/reports/test/standalone-approval"),
    ("POST", "/api/v2/cases/test/review"),
    ("POST", "/api/v2/cases/test/recover"),
    ("POST", "/uaas/invoke"),
    ("GET", "/metrics"),
    ("GET", "/openapi.json"),
    ("GET", "/docs"),
    ("POST", "/api/v2/cases/"),
])
def test_portfolio_prohibited_routes(portfolio_client, method, path):
    token = portfolio_client.post(
        "/oidc/token", json={"user": "u-analyst"}
    ).json()["access_token"]

    response = portfolio_client.request(
        method, path,
        headers={"Authorization": "Bearer " + token},
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert response.json()["error"] == (
        "Operation unavailable in portfolio mode"
    )


@pytest.mark.parametrize("path", [
    "/api/v1/me",
    "/api/v2/me",
    "/api/v1/config",
    "/api/v1/reports",
    "/api/v2/reports",
    "/api/v1/demo/scenarios",
    "/api/v1/workflow/topology",
])
def test_portfolio_allowed_reads(portfolio_client, path):
    token = portfolio_client.post(
        "/oidc/token", json={"user": "u-analyst"}
    ).json()["access_token"]

    response = portfolio_client.get(
        path,
        headers={"Authorization": "Bearer " + token},
    )
    assert response.status_code == 200


@pytest.mark.parametrize("user", [
    "u-admin", "u-reviewer", "u-policy", "u-other-analyst",
])
def test_previously_issued_privileged_token_rejected(tmp_path, user):

    import os
    from creditguard.orchestration import langgraph_available

    if not langgraph_available():
        if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
            pytest.fail("LangGraph is required but unavailable")
        pytest.skip("Optional LangGraph dependencies unavailable")
    from dataclasses import replace

    s = settings(
        tmp_path,
        app_env="staging",
        validator_mode="not_performed",
        auth_mode="demo",
        uaas_test_endpoint=False,
        orchestrator="langgraph",
        demo_key_path=str(tmp_path / "shared-key.pem"),
    )

    with TestClient(create_app(s)) as unrestricted:
        issued = unrestricted.post("/oidc/token", json={"user": user})
        assert issued.status_code == 200
        token = issued.json()["access_token"]

    with TestClient(create_app(replace(s, portfolio_mode=True))) as restricted:
        for path in ("/api/v1/me", "/api/v2/me"):
            response = restricted.get(
                path,
                headers={"Authorization": "Bearer " + token},
            )
            assert response.status_code == 401
