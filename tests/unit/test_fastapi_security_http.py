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
