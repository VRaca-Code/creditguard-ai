"""Mandatory-check manifest and malformed validator responses (Phase 2.1, Priority 1)."""
import json

import pytest

from conftest import AUTH, call, settings
from creditguard.app import create_app
from creditguard.config import Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.enforcement import decide, manifest_gaps
from creditguard.service import UnderwritingService
from creditguard.validation.adapter import ValidationAdapter, ValidationOutcome
from creditguard.validation.mock import MockValidator
from creditguard.validation.package import payload_sha256

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


@pytest.fixture
def report(tmp_path):
    return UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]


def test_manifest_lists_every_claim_calculation_execution_and_observation(report):
    pkg = report["package"]
    req = {(r["item"], r["category"]) for r in pkg["validation_manifest"]["required"]}
    for c in pkg["claims"]:
        assert (f"claim:{c['claim_id']}", "source_accuracy") in req
    for k in pkg["calculations"]:
        assert (f"calc:{k['calc_id']}", "financial_calculations") in req
        assert (f"calc:{k['calc_id']}", "agent_tool_behaviour") in req
    for o in pkg["report"]["structured"]["key_risks"]:
        assert (f"risk:{o['risk_id']}", "risk_observations") in req
    assert ("policy:mandatory:dscr", "policy") in req and ("policy:conclusion", "policy") in req
    assert pkg["policy"]["mandatory_calculations"] == ["current_ratio", "debt_to_ebitda", "dscr"]
    assert manifest_gaps(pkg["validation_manifest"], report["validation"]["raw"]["findings"]) == []


def test_overall_pass_with_one_missing_finding_is_held(report):
    pkg = report["package"]
    raw = json.loads(json.dumps(report["validation"]["raw"]))
    dropped = next(f for f in raw["findings"] if f["subject"].get("claim_id") == "c1")
    raw["findings"] = [f for f in raw["findings"] if f is not dropped and f["subject"] != dropped["subject"]]
    raw.pop("counts")  # Phase 2.2: stale counts would now hold the report for a different reason
    d = decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=0, max_retries=2,
               manifest=pkg["validation_manifest"])
    assert d.action == "hold" and any("claim:c1" in r for r in d.reasons)


def test_malformed_manifest_holds(report):
    raw = report["validation"]["raw"]
    d = decide(ValidationOutcome("mock", True, raw, raw["payload_sha256"]), retries_used=0, max_retries=2,
               manifest={"required": "everything"})
    assert d.action == "hold"


class _Resp:
    def __init__(self, status, body=None, text=None):
        self.status_code, self._body, self.text = status, body, text if text is not None else json.dumps(body)

    def json(self):
        if self._body is _INVALID:
            raise ValueError("not json")
        return self._body


_INVALID = object()


@pytest.mark.parametrize("resp,expect_available", [
    (_Resp(200, _INVALID, "<html>gateway</html>"), False),             # invalid JSON
    (_Resp(200, ["PASS"]), False),                                      # unexpected structure
    (_Resp(200, {"status": "PASS"}), False),                            # missing validator block
    (_Resp(200, {"validator": "UAAS", "status": "PASS"}), False),       # wrong type
    (_Resp(503, {"error": "down"}), False),
])
def test_malformed_real_responses_are_unavailable(monkeypatch, resp, expect_available):
    import requests

    monkeypatch.setattr(requests, "post", lambda *a, **k: resp)
    adapter = ValidationAdapter(Settings(validator_mode="real", uaas_validate_token="t"))
    out = adapter.validate({"schema_version": "1.0"})
    assert out.available is expect_available
    assert decide(out, retries_used=0, max_retries=2).action == "hold"


@pytest.mark.parametrize("raw", [
    {"status": "PASS", "findings": [{"check": "x", "status": "PASS", "subject": "c1"}], "payload_sha256": "h",
     "validator": {"mode": "real"}},                                    # subject not an object: no coverage
    {"status": "PASS", "findings": [], "payload_sha256": 5},            # wrong hash type
    {"status": ["PASS"], "findings": [], "payload_sha256": "h"},        # wrong status type
])
def test_structurally_wrong_findings_never_release(raw):
    d = decide(ValidationOutcome("real", True, raw, "h"), retries_used=0, max_retries=2,
               manifest={"version": "1", "required": [{"item": "claim:c1", "category": "source_accuracy"}]})
    assert not d.releasable


def test_api_refuses_text_edits_and_requires_reviewer_tokens(tmp_path):
    app = create_app(settings(tmp_path, reviewer_tokens={"rtok": "dana"}))
    r = app.state.service.assess(ATLAS_TASK, DOCS)["report"]
    rid = r["report_id"]
    assert call(app, "PATCH", f"/api/v1/reports/{rid}", {"text": "Loan approved."}).status_code == 409
    assert call(app, "POST", f"/api/v1/reports/{rid}/release", {"reviewer": "mallory"}).status_code == 409
    ok = call(app, "POST", f"/api/v1/reports/{rid}/release", {"reviewer": "mallory"}, {"x-reviewer-token": "rtok"})
    assert ok.status_code == 200 and ok.json()["review"]["reviewer"] == "dana"  # identity from the token
    assert ok.json()["review"]["authenticated"] is True


def test_real_submission_carries_correlation_and_idempotency_headers(monkeypatch):
    import requests

    from creditguard.config import Settings
    from creditguard.validation.adapter import ValidationAdapter

    seen = {}

    class R:
        status_code, text = 503, "{}"

        def json(self):
            return {}

    def post(url, json=None, headers=None, timeout=None):
        seen.update(headers)
        return R()

    monkeypatch.setattr(requests, "post", post)
    pkg = {"run_id": "RUN-1", "version": 2, "x": 1}
    out = ValidationAdapter(Settings(validator_mode="real", uaas_validate_token="t")).validate(pkg)
    assert seen["X-Correlation-ID"] == "RUN-1-v2" and seen["Idempotency-Key"] == out.request_sha256
    assert not out.available  # a 503 is unavailable, never a pass
