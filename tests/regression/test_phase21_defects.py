"""Regression tests for the five release bypasses found in the Phase 2.1 review.

Each test reproduces the reported failure exactly, at every layer it could occur:
  * the service (edit -> revalidate -> release),
  * the validator and enforcement gateway (a tampered package submitted directly).
They were run against the unfixed code first; results are in docs/evidence/.
"""
import json

import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.enforcement import decide
from creditguard.service import ReviewError, UnderwritingService
from creditguard.validation.adapter import ValidationOutcome
from creditguard.validation.mock import MockValidator
from creditguard.validation.package import payload_sha256

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]

TAMPER = {
    "1_unsupported_qualitative_claim": lambda t: _replace_line(
        t, "Key risks:", "Key risks: The company has no outstanding debt and no financial risks."),
    "2_mandatory_calculation_removed": lambda t: _replace_line(t, "DSCR:", "DSCR: not stated"),
    "3_ratio_shown_as_percentage": lambda t: t.replace("DSCR: 1.25x", "DSCR: 1.25%"),
    "4_reused_number_for_another_field": lambda t: _replace_line(t, "Key risks:", "Key risks: Revenue is EUR 8.0M."),
}


def _replace_line(text, prefix, new):
    return "\n".join(new if ln.startswith(prefix) else ln for ln in text.splitlines())


@pytest.fixture
def svc(tmp_path):
    return UnderwritingService(settings(tmp_path))


def _never_released(svc, report, text_fn):
    """The tampered text must not reach RELEASED by any service path."""
    try:
        draft = svc.edit_text(report["report_id"], text_fn(report["text"]))
    except ReviewError:
        return True  # editing the validated narrative is refused outright
    validated = svc.revalidate(draft["report_id"])
    try:
        svc.approve_and_release(validated["report_id"], "reviewer", [])
    except ReviewError:
        return True
    return False


@pytest.mark.parametrize("name", list(TAMPER))
def test_tampered_report_is_never_released_through_the_service(svc, name):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    assert _never_released(svc, r, TAMPER[name]), name


@pytest.mark.parametrize("name", list(TAMPER))
def test_tampered_package_is_not_releasable_at_the_validator(svc, name):
    """A package whose text was altered (as a compromised client or agent might) must not pass."""
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    pkg = json.loads(json.dumps(r["package"]))
    pkg["report"]["text"] = TAMPER[name](pkg["report"]["text"])
    if name.startswith("2_"):
        pkg["calculations"] = [k for k in pkg["calculations"] if k["metric"] != "dscr"]
    raw = MockValidator().validate(pkg)
    d = decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=2, max_retries=2)
    assert not d.releasable, (name, d.internal_status, d.action)


def test_removed_mandatory_calculation_is_distinguished_from_missing_data(svc):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    pkg = json.loads(json.dumps(r["package"]))
    pkg["report"]["text"] = TAMPER["2_mandatory_calculation_removed"](pkg["report"]["text"])
    pkg["calculations"] = [k for k in pkg["calculations"] if k["metric"] != "dscr"]
    findings = MockValidator().validate(pkg)["findings"]
    dscr = [f for f in findings if f["check"] == "mandatory_calculation_present" and f["subject"] == {"metric": "dscr"}]
    assert dscr and dscr[0]["status"] == "FAIL" and not dscr[0]["remediable"]  # the trace shows DSCR was calculated
    assert any(f["check"] == "conclusion_without_mandatory_calculation" and f["status"] == "FAIL" for f in findings)


def test_genuinely_missing_input_is_inconclusive_not_releasable(svc):
    from creditguard.demo_data import SCENARIOS

    sc = SCENARIOS[2]  # no debt schedule: DSCR genuinely cannot be calculated
    r = svc.assess(sc["task"], [{"id": d["id"], "text": d["text"]} for d in sc["documents"]])["report"]
    f = [x for x in r["validation"]["raw"]["findings"] if x["check"] == "mandatory_calculation_present"
         and x["subject"] == {"metric": "dscr"}]
    assert f and f[0]["status"] == "INCONCLUSIVE"
    assert not r["decision"]["action"] == "continue_to_review"


# -- 5: mock validation promoted into production ---------------------------------------------------

def _production(tmp_path, **kw):
    return settings(tmp_path, app_env="production", validator_mode="real", uaas_validate_token="t", api_token="x",
                    uaas_test_endpoint=False, uaas_invoke_token=None, seed_demo_policy=False,
                    reviewer_tokens={"tok": "rev"}, supported_validator_versions=("0.2.0",), **kw)


def test_mock_validated_report_cannot_be_released_in_production(tmp_path):
    dev = UnderwritingService(settings(tmp_path))
    r = dev.assess(ATLAS_TASK, DOCS)["report"]
    assert r["validation"]["mode"] == "mock"
    prod = UnderwritingService(_production(tmp_path))
    with pytest.raises(ReviewError, match="authenticated"):
        prod.approve_and_release(r["report_id"], "reviewer", [])
    with pytest.raises(ReviewError, match="mock results never count"):
        prod.approve_and_release(r["report_id"], "rev", [], authenticated=True)
    assert prod.get(r["report_id"])["state"] != "RELEASED"


def test_validator_configuration_change_requires_fresh_validation(tmp_path):
    dev = UnderwritingService(settings(tmp_path))
    r = dev.assess(ATLAS_TASK, DOCS)["report"]
    switched = UnderwritingService(settings(tmp_path, validator_mode="real", uaas_validate_token="t"))
    with pytest.raises(ReviewError):
        switched.approve_and_release(r["report_id"], "reviewer", [])


def test_migrated_historical_pass_cannot_bypass_current_rules(tmp_path):
    dev = UnderwritingService(settings(tmp_path))
    r = dev.assess(ATLAS_TASK, DOCS)["report"]
    # a pre-Phase-2 style record: a PASS decision with a raw response that today's gateway would not accept
    raw = {"status": "PASS", "findings": [], "payload_sha256": r["package"] and r["verified_sha256"]}
    dev.db.execute("UPDATE reports SET validation=? WHERE report_id=?",
                   (json.dumps({"mode": "mock", "available": True, "raw": raw, "error": None}), r["report_id"]))
    with pytest.raises(ReviewError):
        dev.approve_and_release(r["report_id"], "reviewer", [])


def test_stale_validation_for_another_report_version_is_refused(tmp_path):
    dev = UnderwritingService(settings(tmp_path))
    r = dev.assess(ATLAS_TASK, DOCS)["report"]
    pkg = r["package"]
    pkg["report"]["version"] = 99  # validated as a different version than the stored row
    dev.db.execute("UPDATE reports SET package=? WHERE report_id=?", (json.dumps(pkg), r["report_id"]))
    with pytest.raises(ReviewError):
        dev.approve_and_release(r["report_id"], "reviewer", [])
