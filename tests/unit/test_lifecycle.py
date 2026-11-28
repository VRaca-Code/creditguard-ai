"""Report lifecycle and transactional versioning (spec 6.5)."""
import json
import sqlite3

import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.service import EDITABLE, STATES, TRANSITIONS, ReviewError, UnderwritingService

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


@pytest.fixture
def svc(tmp_path):
    return UnderwritingService(settings(tmp_path))


def test_transition_table_is_closed_and_terminal_states_are_final():
    assert set(TRANSITIONS) == set(STATES)
    assert all(t <= set(STATES) for t in TRANSITIONS.values())
    assert TRANSITIONS["RELEASED"] == {"ARCHIVED"} and TRANSITIONS["ARCHIVED"] == set()
    assert "RELEASED" not in EDITABLE and "SUPERSEDED" not in EDITABLE and "REVIEWED" not in EDITABLE


def test_state_history_is_recorded(svc):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    assert [h["state"] for h in r["state_history"]] == ["DRAFT", "AWAITING_VALIDATION", "VALIDATING", "VALIDATED",
                                                       "AWAITING_HUMAN_REVIEW"]
    done = svc.approve_and_release(r["report_id"], "rev", [])
    assert [h["state"] for h in done["state_history"]][-2:] == ["REVIEWED", "RELEASED"]
    assert done["state_history"][-1]["by"] == "rev"


def test_superseded_version_is_immutable_and_preserved(svc):
    # versions are superseded by agent retries (edits are disabled since Phase 2.1)
    out = svc.assess(ATLAS_TASK, DOCS, demo_fault={"node": "financial_agent", "type": "corrupt_output"}, seed=0)
    old = svc.get(out["versions"][0])
    assert old["state"] == "SUPERSEDED" and old["superseded_by"] == out["versions"][1]
    with pytest.raises(ReviewError):
        svc.edit_text(old["report_id"], "anything")
    with pytest.raises(ReviewError):
        svc.approve_and_release(old["report_id"], "rev", [])


def test_validator_switch_requires_and_allows_fresh_validation(tmp_path):
    a = UnderwritingService(settings(tmp_path))
    r = a.assess(ATLAS_TASK, DOCS)["report"]
    b = UnderwritingService(settings(tmp_path, validator_mode="real", uaas_validate_token="t",
                                     uaas_validate_url="http://127.0.0.1:9/api/v1/validate", validate_timeout_s=1))
    with pytest.raises(ReviewError, match="validate it again"):
        b.approve_and_release(r["report_id"], "rev", [])
    out = b.revalidate(r["report_id"])  # same content, sent to the now-configured validator (unreachable here)
    assert out["state"] == "VALIDATION_UNAVAILABLE" and out["validation"]["mode"] == "real"
    assert out["text"] == r["text"]


def test_reconciliation_rejects_free_text_and_is_not_a_validator_result(svc):
    from creditguard.validation.package import reconcile_text

    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    _, problems = reconcile_text("Loan approved. Revenue is EUR 999 million.", r["package"])
    assert any("lending-decision language" in p for p in problems)


def test_existing_databases_are_migrated(tmp_path):
    path = tmp_path / "old.sqlite3"
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE reports (report_id TEXT PRIMARY KEY, case_id TEXT, run_id TEXT, version INTEGER,
        created REAL, text TEXT, package TEXT, validation TEXT, request_sha256 TEXT, verified_sha256 TEXT,
        decision TEXT, superseded_by TEXT, review TEXT, released INTEGER DEFAULT 0, events TEXT)""")
    db.execute("INSERT INTO reports (report_id, released, decision) VALUES ('rpt_old', 1, ?)",
               (json.dumps({"action": "continue_to_review"}),))
    db.commit()
    db.close()
    svc = UnderwritingService(settings(tmp_path, db_path=str(path)))
    row = svc.db.execute("SELECT state FROM reports WHERE report_id='rpt_old'").fetchone()
    assert row["state"] == "RELEASED"
