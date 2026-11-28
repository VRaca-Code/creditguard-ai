"""Trusted credit policy registry (spec 6.4)."""
import datetime as dt

import pytest

from conftest import call, settings
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, POLICY
from creditguard.policies import PolicyError, PolicyRegistry
from creditguard.workflow import run_case

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
STRICT = POLICY.replace("DSCR minimum: 1.20x", "DSCR minimum: 1.30x")


def reg(tmp_path):
    return PolicyRegistry(str(tmp_path / "p.sqlite3"))


def _register(r, org="org-a", pid="cp", version="1", text=STRICT, start=dt.date(2025, 1, 1), end=None, by="alice"):
    return r.register(organisation_id=org, policy_id=pid, version=version, name="CP", text=text,
                      effective_from=start, effective_to=end, actor=by, provenance="test")


def test_separation_of_duties_and_history(tmp_path):
    r = reg(tmp_path)
    _register(r)
    with pytest.raises(PolicyError, match="different administrator"):
        r.approve("org-a", "cp", "1", "alice")
    rec = r.approve("org-a", "cp", "1", "bob")
    assert rec.status == "approved" and rec.approved_by == "bob"
    assert [h["event"] for h in rec.history] == ["registered", "approved"]


def test_unapproved_policy_is_not_used(tmp_path):
    r = reg(tmp_path)
    _register(r)
    assert r.active("org-a") is None


def test_expired_policy_is_not_used(tmp_path):
    r = reg(tmp_path)
    _register(r, end=dt.date(2025, 6, 30))
    r.approve("org-a", "cp", "1", "bob")
    assert r.active("org-a", on=dt.date(2026, 1, 1)) is None
    assert r.active("org-a", on=dt.date(2025, 3, 1)) is not None


def test_version_conflict_and_latest_version_wins(tmp_path):
    r = reg(tmp_path)
    _register(r)
    with pytest.raises(PolicyError, match="already exists"):
        _register(r)
    r.approve("org-a", "cp", "1", "bob")
    _register(r, version="2", text=POLICY, start=dt.date(2026, 1, 1))
    r.approve("org-a", "cp", "2", "bob")
    assert r.active("org-a", on=dt.date(2026, 6, 1)).version == "2"
    assert r.active("org-a", on=dt.date(2025, 6, 1)).version == "1"


def test_cross_organisation_access_is_refused(tmp_path):
    r = reg(tmp_path)
    _register(r, org="org-a")
    r.approve("org-a", "cp", "1", "bob")
    assert r.active("org-b") is None and r.list("org-b") == []
    with pytest.raises(PolicyError):
        r.approve("org-b", "cp", "1", "carol")


def test_text_without_thresholds_is_refused(tmp_path):
    with pytest.raises(PolicyError, match="no recognisable thresholds"):
        _register(reg(tmp_path), text="This is our credit policy. Be careful.")


def test_assessment_uses_the_registry_and_records_the_version(tmp_path):
    s = settings(tmp_path, seed_demo_policy=False)
    r = PolicyRegistry(s.db_path)
    _register(r, org=s.organisation_id, pid="strict-policy", version="7")
    r.approve(s.organisation_id, "strict-policy", "7", "bob")
    out = run_case(s, ATLAS_TASK, DOCS)  # the uploaded copy of CP-1 says 1.20x; the approved policy says 1.30x
    assert "minimum 1.30x" in out.output and out.output.strip().endswith("outside policy")
    assert "creditguard-policy looks like a credit policy but is not the approved policy" in out.output
    assert out.run.ctx.policy["version"] == "7" and out.run.ctx.policy["sha256"]


def test_no_approved_policy_means_insufficient_information(tmp_path):
    out = run_case(settings(tmp_path, seed_demo_policy=False), ATLAS_TASK, DOCS)
    assert out.output.strip().endswith("insufficient information")
    assert "No approved credit policy is in effect" in out.output


def test_policy_api_requires_policy_administrators(tmp_path):
    app = create_app(settings(tmp_path, policy_admin_tokens={"tok-alice": "alice", "tok-bob": "bob"}))
    body = {"policy_id": "cp-api", "version": "1", "name": "API", "text": STRICT, "effective_from": "2025-01-01"}
    assert call(app, "POST", "/api/v1/policies", body).status_code == 403  # no administrator token
    assert call(app, "POST", "/api/v1/policies", body, {"authorization": "Bearer tok-alice"}).status_code == 201
    same = call(app, "POST", "/api/v1/policies/cp-api/1/approve", None, {"authorization": "Bearer tok-alice"})
    assert same.status_code == 409  # registrant cannot approve
    ok = call(app, "POST", "/api/v1/policies/cp-api/1/approve", None, {"authorization": "Bearer tok-bob"})
    assert ok.status_code == 200 and ok.json()["approved_by"] == "bob"
    listed = call(app, "GET", "/api/v1/policies").json()
    assert {p["policy_id"] for p in listed} >= {"cp-api"} and all("text" not in p for p in listed)
