"""Standalone lifecycle (validation NOT_PERFORMED) is separate from the validated lifecycle, which is unchanged."""
import pytest

from conftest import settings
from creditguard.config import ConfigError, Settings, normalise_validator_mode
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.service import TRANSITIONS, ReviewError, UnderwritingService

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


def test_default_validator_mode_is_not_performed():
    assert Settings().validator_mode == "not_performed"
    assert normalise_validator_mode("none") == normalise_validator_mode("NOT-PERFORMED") == "not_performed"
    with pytest.raises(ConfigError):
        Settings(validator_mode="bogus", uaas_invoke_token="t").validate()


def test_standalone_states_never_reach_the_verified_states():
    reach, todo = set(), ["STANDALONE_REVIEW"]
    while todo:
        s = todo.pop()
        for t in TRANSITIONS[s] - reach:
            reach.add(t)
            if t != "VALIDATING":  # VALIDATING is the validated lifecycle: it needs a validator result
                todo.append(t)
    assert not reach & {"VALIDATED", "AWAITING_HUMAN_REVIEW", "REVIEWED", "RELEASED"}


def test_mock_mode_still_follows_the_validated_lifecycle(tmp_path):
    r = UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    assert r["state"] == "AWAITING_HUMAN_REVIEW" and r["validation"]["mode"] == "mock"


def test_standalone_report_can_be_submitted_once_a_validator_is_configured(tmp_path):
    rid = UnderwritingService(settings(tmp_path, validator_mode="not_performed")).assess(
        ATLAS_TASK, DOCS)["report"]["report_id"]
    later = UnderwritingService(settings(tmp_path, validator_mode="mock"))  # stands in for UAAS being connected
    r = later.revalidate(rid)
    assert r["state"] == "AWAITING_HUMAN_REVIEW" and r["validation"]["mode"] == "mock"


def test_standalone_report_cannot_be_resubmitted_while_validation_is_not_performed(tmp_path):
    svc = UnderwritingService(settings(tmp_path, validator_mode="not_performed"))
    rid = svc.assess(ATLAS_TASK, DOCS)["report"]["report_id"]
    with pytest.raises(ReviewError):
        svc.revalidate(rid)


def test_standalone_approval_refuses_tampered_text(tmp_path):
    svc = UnderwritingService(settings(tmp_path, validator_mode="not_performed"))
    rid = svc.assess(ATLAS_TASK, DOCS)["report"]["report_id"]
    with svc.db.tx():
        svc.db.execute("UPDATE reports SET text = text || ' amended' WHERE report_id=?", (rid,))
    with pytest.raises(ReviewError, match="does not match"):
        svc.approve_standalone(rid, "Dana", acknowledge_not_validated=True)


def test_commentary_kinds_and_decision_language(tmp_path):
    svc = UnderwritingService(settings(tmp_path, validator_mode="not_performed"))
    rid = svc.assess(ATLAS_TASK, DOCS)["report"]["report_id"]
    svc.add_commentary(rid, "Dana", "CFADS should exclude the one-off grant.", True, kind="correction")
    svc.add_commentary(rid, "Dana", "Please provide the FY2026 budget.", True, kind="information_request")
    kinds = [c["kind"] for c in svc.get(rid)["commentary"]]
    assert kinds == ["correction", "information_request"]
    with pytest.raises(ReviewError):
        svc.add_commentary(rid, "Dana", "x", True, kind="approval")
    with pytest.raises(ReviewError):
        svc.approve_standalone(rid, "Dana", acknowledge_not_validated=True, note="Loan approved.")
