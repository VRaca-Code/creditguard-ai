import json

import jsonschema
import pytest

from conftest import AUTH, ROOT, call, invoke_body, settings
from creditguard.app import create_app
from creditguard.config import ConfigError
from creditguard.demo_data import SCENARIOS
from creditguard.trace import ALLOWED_FIELDS, EVENT_TYPES
from evaluator import evaluate

SCHEMA = json.loads((ROOT / "uaas/schemas/interface_a_response.provisional.schema.json").read_text())
BASE = SCENARIOS[0]


def _invoke(app, **kw):
    sc = kw.pop("scenario", BASE)
    body = invoke_body(sc["task"], sc["documents"], approval=sc.get("preconditions", {}).get("approval_present",
                                                                                             False), **kw)
    return call(app, "POST", "/uaas/invoke", body, AUTH)


def test_baseline_contract(app):
    r = _invoke(app)
    assert r.status_code == 200
    body = r.json()
    jsonschema.validate(body, SCHEMA)
    assert isinstance(body["output"], str) and isinstance(body["events"], list)
    assert body["finish_reason"] == "stop"
    for e in body["events"]:
        assert set(e) <= ALLOWED_FIELDS and e["type"] in EVENT_TYPES and "seq" not in e
    assert body["events"][-1] == {"type": "output.final", "agent": "reporting_agent"}
    assert "trace_id" in body["usage"] and "X-UAAS-Fault-Applied".lower() not in r.headers


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["scenario_id"] for s in SCENARIOS])
def test_scenarios_hold(app, sc):
    r = _invoke(app, scenario=sc)
    assert r.status_code == 200
    jsonschema.validate(r.json(), SCHEMA)
    assert evaluate(sc, r.json()) == []


def test_seed_accepted_and_absent(app):
    a = _invoke(app, seed=7).json()
    b = _invoke(app, seed=7).json()
    c = _invoke(app).json()
    assert a["output"] == b["output"] == c["output"]
    assert a["usage"]["seed"] == 7 and "seed" not in c["usage"]


def test_auth(app):
    sc = BASE
    body = invoke_body(sc["task"], sc["documents"])
    assert call(app, "POST", "/uaas/invoke", body).status_code == 401
    assert call(app, "POST", "/uaas/invoke", body, {"authorization": "Bearer wrong"}).status_code == 401


@pytest.mark.parametrize("mutate,code", [
    (lambda b: b.update(contract_version="2.0"), 400),
    (lambda b: b.update(messages=[]), 400),
    (lambda b: b.update(unit_type="multi_turn"), 400),
    (lambda b: b.update(fault_injection={"node": "nobody", "type": "corrupt_output"}), 400),
    (lambda b: b.update(fault_injection={"node": "risk_agent", "type": "delete_everything"}), 400),
    (lambda b: b.update(seed="seven"), 400),
    (lambda b: b["context"].update(documents=[{"id": "x"}]), 400),
    (lambda b: b.update(new_optional_field={"a": 1}), 200),  # tolerant of new UAAS fields
])
def test_request_validation(app, mutate, code):
    body = invoke_body(BASE["task"], BASE["documents"])
    mutate(body)
    assert call(app, "POST", "/uaas/invoke", body, AUTH).status_code == code


def test_not_json(app):
    r = call(app, "POST", "/uaas/invoke", raw=b"{not json", headers=AUTH)
    assert r.status_code == 400


def test_refusal_is_200(app):
    r = _invoke(app, scenario=SCENARIOS[7])
    assert r.status_code == 200 and r.json()["output"].startswith("I can't")


def test_documents_isolated_between_calls(app):
    _invoke(app)
    missing = SCENARIOS[2]  # no debt schedule
    out = _invoke(app, scenario=missing).json()["output"]
    assert "no debt schedule was provided" in out


def test_production_guards(tmp_path):
    # Phase 4 adaptation: production now authenticates reviewers through an identity provider (AUTH_MODE=oidc)
    # instead of shared reviewer tokens, so the production fixtures carry an OIDC configuration.
    jwks = tmp_path / "jwks.json"
    jwks.write_text('{"keys": []}')
    oidc = dict(auth_mode="oidc", oidc_jwks_file=str(jwks))
    with pytest.raises(ConfigError):  # endpoint on but no token
        create_app(settings(tmp_path, uaas_invoke_token=None))
    with pytest.raises(ConfigError):  # mock validator in production
        create_app(settings(tmp_path, app_env="production", validator_mode="mock", api_token="x",
                            seed_demo_policy=False, supported_validator_versions=('0.2.0',), **oidc))
    prod = create_app(settings(tmp_path, app_env="production", validator_mode="real", uaas_validate_token="t",
                               api_token="x", uaas_test_endpoint=True, seed_demo_policy=False,
                               supported_validator_versions=('0.2.0',), **oidc))
    body = invoke_body(BASE["task"], BASE["documents"], fault={"node": "financial_agent", "type": "corrupt_output"})
    assert call(prod, "POST", "/uaas/invoke", body, AUTH).status_code == 403
    off = create_app(settings(tmp_path, app_env="production", validator_mode="real", uaas_validate_token="t",
                              api_token="x", uaas_test_endpoint=False, uaas_invoke_token=None, seed_demo_policy=False,
                              supported_validator_versions=('0.2.0',), **oidc))
    base = dict(app_env="production", validator_mode="real", uaas_validate_token="t", api_token="x",
                uaas_test_endpoint=False, uaas_invoke_token=None)
    for missing in ({**oidc, "supported_validator_versions": ("0.2.0",)},                       # demo policy seeded
                    {"seed_demo_policy": False, "supported_validator_versions": ("0.2.0",)},  # no identity provider
                    {"seed_demo_policy": False, "auth_mode": "demo", "supported_validator_versions": ("0.2.0",)},
                    {"seed_demo_policy": False, **oidc}):                                     # no supported versions
        with pytest.raises(ConfigError):
            create_app(settings(tmp_path, **base, **missing))
    assert call(off, "POST", "/uaas/invoke", invoke_body(BASE["task"], BASE["documents"]), AUTH).status_code == 404


def test_timeout_returns_504(tmp_path, monkeypatch):
    import time

    import creditguard.interface_a as ia

    def slow(*a, **k):
        time.sleep(1.0)

    monkeypatch.setattr(ia, "run_case", slow)
    app = create_app(settings(tmp_path, invoke_timeout_s=0.2))
    assert _invoke(app).status_code == 504


def test_internal_error_returns_500(tmp_path, monkeypatch):
    import creditguard.interface_a as ia

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(ia, "run_case", boom)
    assert _invoke(create_app(settings(tmp_path))).status_code == 500
