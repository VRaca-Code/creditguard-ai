"""Phase 4: authenticated identities, role-based access, organisation isolation, separation of duties, request
controls. Runs in AUTH_MODE=demo, whose tokens are real RS256 JWTs verified by the same code as AUTH_MODE=oidc."""
import base64
import json
import time

import jwt
import pytest

from conftest import call, settings
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.security.identity import DemoIssuer, OIDCVerifier

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


@pytest.fixture
def env(tmp_path):
    app = create_app(settings(tmp_path, auth_mode="demo", demo_key_path=str(tmp_path / "k.pem")))

    def tok(user):
        r = call(app, "POST", "/oidc/token", {"user": user})
        assert r.status_code == 200
        return {"authorization": f"Bearer {r.json()['access_token']}"}

    return app, tok


def _assess(app, h):
    r = call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS}, headers=h)
    assert r.status_code == 200, r.body
    return r.json()["report"]


# -- token verification ----------------------------------------------------------------------------------------

def test_tokens_are_verified_rs256_jwts(tmp_path):
    iss = DemoIssuer("http://x/oidc", "creditguard", str(tmp_path / "k.pem"))
    v = OIDCVerifier("http://x/oidc", "creditguard", jwks=iss.jwks)
    p = v.verify(iss.issue("u-reviewer"))
    assert p.sub == "u-reviewer" and p.org == "org-demo" and p.roles == {"risk_reviewer"} and p.authenticated
    assert DemoIssuer("http://x/oidc", "creditguard", str(tmp_path / "k.pem")).kid == iss.kid  # key persisted


@pytest.mark.parametrize("change", ["expired", "audience", "issuer", "signature", "alg_none", "kid", "no_org",
                                    "hs256_with_public_key"])
def test_invalid_tokens_are_refused(tmp_path, change):
    from creditguard.security.identity import AuthError

    iss = DemoIssuer("http://x/oidc", "creditguard", str(tmp_path / "k.pem"))
    v = OIDCVerifier("http://x/oidc", "creditguard", jwks=iss.jwks)
    claims = {"iss": "http://x/oidc", "aud": "creditguard", "sub": "u-reviewer", "org": "org-demo",
              "roles": ["risk_reviewer"], "iat": int(time.time()), "exp": int(time.time()) + 600}
    key, hdr, alg = iss._key, {"kid": iss.kid}, "RS256"
    if change == "expired":
        claims.update(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600)
    elif change == "audience":
        claims["aud"] = "another-app"
    elif change == "issuer":
        claims["iss"] = "http://evil/oidc"
    elif change == "kid":
        hdr = {"kid": "unknown"}
    elif change == "no_org":
        claims.pop("org")
    if change == "alg_none":
        token = jwt.encode(claims, None, algorithm="none")
    elif change == "hs256_with_public_key":
        token = jwt.encode(claims, "public-key-as-secret", algorithm="HS256", headers=hdr)
    else:
        token = jwt.encode(claims, key, algorithm=alg, headers=hdr)
    if change == "signature":
        h, p, s = token.split(".")
        forged = json.loads(base64.urlsafe_b64decode(p + "=="))
        forged["roles"] = ["administrator"]
        p = base64.urlsafe_b64encode(json.dumps(forged).encode()).rstrip(b"=").decode()
        token = f"{h}.{p}.{s}"
    with pytest.raises(AuthError):
        v.verify(token)


def test_jwks_url_must_be_on_the_issuer_host():
    with pytest.raises(ValueError):  # SSRF guard
        OIDCVerifier("https://idp.example.com/realms/x", "creditguard", jwks_url="http://169.254.169.254/keys")


def test_every_api_route_needs_a_token(env):
    app, _ = env
    for path in ("/api/v1/reports", "/api/v1/dashboard", "/api/v1/audit", "/api/v1/me", "/api/v1/policies",
                 "/api/v1/evaluations", "/api/v1/config"):
        assert call(app, "GET", path).status_code == 401, path
    assert call(app, "GET", "/api/v1/reports", headers={"authorization": "Bearer not-a-jwt"}).status_code == 401


# -- roles and separation of duties ----------------------------------------------------------------------------------

def test_roles_are_enforced_on_the_server(env):
    app, tok = env
    assert call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS},
                headers=tok("u-auditor")).status_code == 403
    r = _assess(app, tok("u-analyst"))
    assert r["prepared_by"] == "u-analyst" and r["organisation_id"] == "org-demo"
    assert call(app, "POST", f"/api/v1/reports/{r['report_id']}/release", {}, headers=tok("u-analyst")).status_code == 403
    assert call(app, "GET", "/api/v1/audit", headers=tok("u-analyst")).status_code == 403
    assert call(app, "GET", "/api/v1/audit", headers=tok("u-auditor")).status_code == 200
    assert call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS,
                "demo_fault": {"node": "financial_agent", "type": "corrupt_output"}},
                headers=tok("u-underwriter")).status_code == 403  # no fault.inject


def test_reviewer_identity_comes_from_the_token_not_the_body(env):
    app, tok = env
    r = _assess(app, tok("u-analyst"))
    out = call(app, "POST", f"/api/v1/reports/{r['report_id']}/release", {"reviewer": "Somebody Else"},
               headers=tok("u-reviewer"))
    assert out.status_code == 200
    rev = out.json()["review"]
    assert rev["reviewer"] == "Rhea Reviewer" and rev["reviewer_id"] == "u-reviewer" and rev["authenticated"]
    assert rev["prepared_by"] == "u-analyst"


def test_the_preparer_cannot_approve_their_own_assessment(env):
    app, tok = env
    h = tok("u-underwriter")  # an underwriter may both prepare and release, but never the same assessment
    r = _assess(app, h)
    out = call(app, "POST", f"/api/v1/reports/{r['report_id']}/release", {}, headers=h)
    assert out.status_code == 409 and "separation of duties" in out.json()["error"]
    assert call(app, "POST", f"/api/v1/reports/{r['report_id']}/release", {},
                headers=tok("u-reviewer")).status_code == 200


# -- organisation isolation ------------------------------------------------------------------------------------------

def test_other_organisations_cannot_see_or_act_on_a_report(env):
    app, tok = env
    r = _assess(app, tok("u-analyst"))
    rid, other = r["report_id"], tok("u-other-reviewer")
    for method, path in (("GET", f"/api/v1/reports/{rid}"), ("GET", f"/api/v1/reports/{rid}/tool-executions"),
                         ("GET", f"/api/v1/reports/{rid}/export.json"), ("GET", f"/api/v1/reports/{rid}/export.pdf"),
                         ("POST", f"/api/v1/reports/{rid}/release"), ("POST", f"/api/v1/reports/{rid}/commentary"),
                         ("GET", f"/api/v1/runs/{r['run_id']}")):
        resp = call(app, method, path, {"text": "x"} if method == "POST" else None, headers=other)
        assert resp.status_code == 404 or (path.startswith("/api/v1/runs") and resp.json() == []), path
    assert call(app, "GET", "/api/v1/reports", headers=other).json() == []
    assert call(app, "GET", "/api/v1/dashboard", headers=other).json()["reports"] == 0
    assert call(app, "GET", "/api/v1/reports", headers=tok("u-reviewer")).json()[0]["report_id"] == rid


def test_policies_are_per_organisation_with_separate_registrar_and_approver(env):
    app, tok = env
    body = {"policy_id": "cp-x", "version": "1", "name": "CP-X", "text": "DSCR minimum: 1.30x",
            "effective_from": "2025-01-01"}
    assert call(app, "POST", "/api/v1/policies", body, headers=tok("u-analyst")).status_code == 403
    assert call(app, "POST", "/api/v1/policies", body, headers=tok("u-policy")).status_code == 201
    assert call(app, "POST", "/api/v1/policies/cp-x/1/approve", headers=tok("u-policy")).status_code == 409
    assert call(app, "POST", "/api/v1/policies/cp-x/1/approve", headers=tok("u-policy2")).status_code == 200
    ids = lambda h: {p["policy_id"] for p in call(app, "GET", "/api/v1/policies", headers=h).json()}  # noqa: E731
    assert "cp-x" in ids(tok("u-analyst")) and "cp-x" not in ids(tok("u-other-analyst"))


# -- request controls --------------------------------------------------------------------------------------------------

def test_correlation_ids_and_security_headers(env):
    app, tok = env
    r = call(app, "GET", "/api/v1/me", headers={**tok("u-auditor"), "x-correlation-id": "abc-123"})
    assert r.headers["x-correlation-id"] == "abc-123"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    bad = call(app, "GET", "/health", headers={"x-correlation-id": "x\r\nset-cookie: a=b"})
    assert bad.headers["x-correlation-id"] != "x\r\nset-cookie: a=b" and len(bad.headers["x-correlation-id"]) == 32


def test_oversized_requests_are_refused(tmp_path):
    app = create_app(settings(tmp_path, max_request_bytes=1000))
    r = call(app, "POST", "/api/v1/assessments", raw=b"x" * 5000, headers={"content-length": "5000"})
    assert r.status_code == 413
    r = call(app, "POST", "/api/v1/assessments", raw=b"x" * 5000)  # no length header: counted while streaming
    assert r.status_code == 413


def test_rate_limit(tmp_path):
    app = create_app(settings(tmp_path, rate_limit_per_minute=5))
    codes = [call(app, "GET", "/api/v1/config").status_code for _ in range(8)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]
    assert call(app, "GET", "/health").status_code == 200  # health checks are never rate limited


def test_production_rejects_demo_identity(tmp_path):
    from creditguard.config import ConfigError

    with pytest.raises(ConfigError, match="oidc"):
        create_app(settings(tmp_path, app_env="production", auth_mode="demo", validator_mode="real",
                            uaas_validate_token="t", api_token="x", seed_demo_policy=False,
                            supported_validator_versions=("0.2.0",)))


def test_structured_access_log_without_bodies(env, caplog):
    import logging

    app, tok = env
    with caplog.at_level(logging.INFO, logger="creditguard.access"):
        call(app, "POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": DOCS},
             headers={**tok("u-analyst"), "x-correlation-id": "corr-1"})
    line = json.loads([r.getMessage() for r in caplog.records if "http.request" in r.getMessage()][-1])
    assert line["correlation_id"] == "corr-1" and line["route"] == "/api/v1/assessments" and line["status"] == 200
    assert line["sub"] == "u-analyst" and "Atlas" not in json.dumps(line)  # no request content in logs
