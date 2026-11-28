"""Phase 2.2, 3.2: strict validator response models.

Reproduced defects (run against the unfixed code first; see docs/evidence/history/phase22-before-fixes.txt):
  1. a finding category given as a list raised an unhandled TypeError inside the enforcement gateway
  2. an extra finding with a non-object subject could still produce PASS
  3. a WARN finding without finding_id produced a null acknowledgement id
  4. reported gaps were not classified as mandatory or optional

No malformed response may crash the service or allow release.
"""
import copy
import json

import pytest

from conftest import settings
from creditguard.config import Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.enforcement import decide
from creditguard.service import ReviewError, UnderwritingService
from creditguard.validation.adapter import ValidationAdapter, ValidationOutcome
from creditguard.validation.package import payload_sha256

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    return UnderwritingService(settings(tmp_path_factory.mktemp("rs"))).assess(ATLAS_TASK, DOCS)["report"]


def _decide(report, raw):
    pkg = report["package"]
    return decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=0, max_retries=2,
                  manifest=pkg["validation_manifest"])


def _raw(report):
    raw = copy.deepcopy(report["validation"]["raw"])
    raw.pop("counts")  # mutations below change findings; counts are checked separately
    return raw


def test_valid_response_is_still_releasable(report):
    d = _decide(report, _raw(report))
    assert d.releasable and d.mandatory_gaps == [] and d.optional_gaps


# -- the four reproduced cases ------------------------------------------------------------------------

def test_1_list_category_does_not_crash_and_holds(report):
    raw = _raw(report)
    raw["findings"][0]["category"] = ["source_accuracy"]
    d = _decide(report, raw)  # previously: TypeError: unhashable type: 'list'
    assert d.action == "hold" and "category" in d.reasons[0]


def test_2_extra_finding_with_non_object_subject_cannot_pass(report):
    raw = _raw(report)
    extra = {**raw["findings"][0], "finding_id": "f_extra", "subject": "c1"}
    raw["findings"].append(extra)
    d = _decide(report, raw)
    assert not d.releasable and d.action == "hold" and "subject" in d.reasons[0]


def test_3_warn_without_finding_id_is_held_not_acknowledged_as_null(report):
    raw = _raw(report)
    warn = {k: v for k, v in raw["findings"][0].items() if k != "finding_id"}
    raw["findings"].append({**warn, "status": "WARN", "severity": "medium"})
    raw["status"] = "WARN"
    d = _decide(report, raw)
    assert d.action == "hold" and None not in d.warnings_to_acknowledge and "finding_id" in d.reasons[0]


@pytest.mark.parametrize("gap,mandatory", [
    ("cross_document_conflict: not performed", False),                       # in the accepted-gap policy
    ("claim_matches_source: not performed", True),                           # unknown to the policy: mandatory
    ({"check": "injection_check", "mandatory": False}, False),
    ({"check": "injection_check", "mandatory": True}, True),                 # the validator says so
    ({"check": "injection_check", "category": "source_accuracy", "mandatory": False}, True),  # mandatory category
    ({"check": "new_check", "mandatory": False}, True),                      # not in CreditGuard's policy
])
def test_4_gaps_are_classified_and_mandatory_gaps_hold(report, gap, mandatory):
    raw = _raw(report)
    raw["gaps"] = [gap]
    d = _decide(report, raw)
    assert (len(d.mandatory_gaps) == 1) is mandatory and (len(d.optional_gaps) == 1) is not mandatory
    assert d.releasable is (not mandatory)


# -- every other field the gateway relies on -------------------------------------------------------------

WRONG = [None, ["x"], {"x": 1}, 7, True, ""]
TOP = ["validation_id", "validator", "payload_sha256", "status", "findings"]
FINDING = ["finding_id", "category", "check", "status", "severity", "subject", "remediable"]


@pytest.mark.parametrize("key", TOP)
@pytest.mark.parametrize("value", WRONG, ids=repr)
def test_wrong_type_top_level_field_never_crashes_or_releases(report, key, value):
    raw = _raw(report)
    raw[key] = value
    d = _decide(report, raw)
    assert not d.releasable


WELL_TYPED = (("subject", {"x": 1}), ("remediable", True))  # valid values, so not part of this test


@pytest.mark.parametrize("key,value", [(k, v) for k in FINDING for v in WRONG if (k, v) not in WELL_TYPED],
                         ids=repr)
def test_wrong_type_finding_field_never_crashes_or_releases(report, key, value):
    raw = _raw(report)
    raw["findings"][3][key] = value
    d = _decide(report, raw)
    assert not d.releasable


@pytest.mark.parametrize("key", ["name", "version", "mode"])
def test_validator_identity_is_required(report, key):
    raw = _raw(report)
    raw["validator"][key] = None
    assert _decide(report, raw).action == "hold"


@pytest.mark.parametrize("mutate", [
    lambda r: r["findings"].append(copy.deepcopy(r["findings"][0])),            # duplicate finding id
    lambda r: r["findings"][0].update(subject={}),                              # empty subject
    lambda r: r["findings"][0].update(subject={"claim_id": ["c1"]}),           # nested non-scalar subject
    lambda r: r["findings"][0].update(remediable="false"),                      # string, not a bool
    lambda r: r["findings"][0].update(status="pass"),                           # unknown status spelling
    lambda r: r["findings"][0].update(severity="severe"),                       # unknown severity
    lambda r: r.update(gaps="none"),                                            # gaps not a list
    lambda r: r.update(gaps=[{"check": "x"}]),                                  # gap without its mandatory flag
    lambda r: r.update(counts={"PASS": 1}),                                     # counts inconsistent with findings
    lambda r: r.update(payload_sha256="ABC"),                                   # not a SHA-256
    lambda r: r["findings"][0].update(evidence=[1, 2]),                         # evidence not strings
])
def test_malformed_nested_values_hold(report, mutate):
    raw = _raw(report)
    mutate(raw)
    d = _decide(report, raw)
    assert d.action == "hold" and not d.releasable


def test_a_crash_inside_the_gateway_holds_instead_of_raising(report, monkeypatch):
    import creditguard.validation.schemas as schemas

    monkeypatch.setattr(schemas, "classify_gap", lambda *a: 1 / 0)
    d = _decide(report, _raw(report))
    assert d.action == "hold" and "could not be interpreted" in d.reasons[0]


# -- the service path: a malformed validator answer is stored, held and never released -------------------

def test_service_holds_and_refuses_release_for_a_malformed_answer(tmp_path):
    svc = UnderwritingService(settings(tmp_path))
    real_validate = svc.adapter.validate

    def bad(pkg):
        out = real_validate(pkg)
        out.raw["findings"][0]["category"] = ["source_accuracy"]
        return out

    svc.adapter.validate = bad
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    assert r["decision"]["action"] == "hold"
    with pytest.raises(ReviewError):
        svc.approve_and_release(r["report_id"], "reviewer", [])


def test_stored_response_tampered_after_validation_cannot_be_released(tmp_path):
    svc = UnderwritingService(settings(tmp_path))
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    v = r["validation"]
    v["raw"]["findings"].append({**v["raw"]["findings"][0], "finding_id": "f_w", "status": "WARN",
                                 "subject": "c1"})
    svc.db.execute("UPDATE reports SET validation=? WHERE report_id=?", (json.dumps(v), r["report_id"]))
    with pytest.raises(ReviewError, match="release refused"):
        svc.approve_and_release(r["report_id"], "reviewer", [])


# -- asynchronous submission and polling --------------------------------------------------------------

class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


def _async(monkeypatch, report, accepted, polls):
    import requests

    seq = iter(polls)
    monkeypatch.setattr(requests, "post", lambda *a, **k: accepted)
    monkeypatch.setattr(requests, "get", lambda *a, **k: next(seq))
    monkeypatch.setattr("time.sleep", lambda s: None)
    s = Settings(validator_mode="real", uaas_validate_token="t", validate_async=True, validate_timeout_s=5,
                 validate_poll_interval_s=0)
    out = ValidationAdapter(s).validate(report["package"])
    return out, decide(out, retries_used=0, max_retries=2, manifest=report["package"]["validation_manifest"])


def _real_body(report, vid="val_1"):
    raw = _raw(report)
    return {**raw, "validation_id": vid, "validator": {"name": "UAAS", "version": "0.2.0", "mode": "real"}}


@pytest.mark.parametrize("accepted,polls,why", [
    (_Resp(202, {}), [], "no valid validation_id"),
    (_Resp(202, ["val_1"]), [], "no valid validation_id"),
    (_Resp(202, {"validation_id": ["val_1"]}), [], "no valid validation_id"),
    (_Resp(202, {"validation_id": "../admin"}), [], "cannot be used in a URL"),
    (_Resp(202, {"validation_id": "val_1"}), [_Resp(202, {"status": "running"})], "malformed pending"),
    (_Resp(202, {"validation_id": "val_1"}), [_Resp(202, {"validation_id": "val_2", "status": "running"})],
     "different validation_id"),
    (_Resp(202, {"validation_id": "val_1"}), [_Resp(404, {"error": "unknown"})], "poll returned 404"),
])
def test_malformed_async_answers_are_unavailable(monkeypatch, report, accepted, polls, why):
    out, d = _async(monkeypatch, report, accepted, polls)
    assert not out.available and why in out.error and d.action == "hold"


def test_async_result_for_another_validation_id_is_refused(monkeypatch, report):
    out, d = _async(monkeypatch, report, _Resp(202, {"validation_id": "val_1"}),
                    [_Resp(200, _real_body(report, "val_9"))])
    assert not out.available and d.action == "hold"


def test_async_final_result_with_malformed_finding_is_held(monkeypatch, report):
    body = _real_body(report)
    body["findings"][0]["subject"] = "c1"
    out, d = _async(monkeypatch, report, _Resp(202, {"validation_id": "val_1"}),
                    [_Resp(202, {"validation_id": "val_1", "status": "running"}), _Resp(200, body)])
    assert out.available and d.action == "hold" and "subject" in d.reasons[0]


def test_well_formed_async_flow_reaches_the_gateway(monkeypatch, report):
    out, d = _async(monkeypatch, report, _Resp(202, {"validation_id": "val_1"}),
                    [_Resp(202, {"validation_id": "val_1", "status": "running"}), _Resp(200, _real_body(report))])
    assert out.available and d.releasable  # the real-mode release gate still needs a trusted, supported version
