"""Phase 2.2, 3.3: SQLite concurrency.

Reproduced defect: test_6_5_concurrent_edit_and_release_stay_consistent produced intermittent background-thread
KeyError, IndexError and sqlite3.InterfaceError, because one sqlite3 connection was shared by every thread and
reads ran without the lock. Those exceptions only showed as warnings, so the test still passed.

Now every thread has its own connection, writes are serialised in BEGIN IMMEDIATE transactions, reads use one
snapshot, and pytest.ini turns any unhandled thread exception into a test failure. Every test below also collects
unexpected exceptions from its own threads and fails on them.
"""
import datetime as dt
import subprocess
import sys
import textwrap
import threading

import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, POLICY
from creditguard.policies import PolicyError, PolicyRegistry
from creditguard.service import ReviewError, UnderwritingService

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
EXPECTED = (ReviewError, PolicyError)


def once(fn):
    """Run fn on the first call only (for use with rounds > 1)."""
    done = []

    def go():
        if not done:
            done.append(1)
            return fn()
    return go


def run_together(*fns, rounds=1):
    """Start every fn at the same moment; return (results, expected errors). Any other exception fails."""
    barrier = threading.Barrier(len(fns))
    results, expected, unexpected = [], [], []
    lock = threading.Lock()

    def wrap(fn):
        def go():
            barrier.wait()
            for _ in range(rounds):
                try:
                    r = fn()
                    with lock:
                        results.append(r)
                except EXPECTED as e:
                    with lock:
                        expected.append(e)
                except BaseException as e:  # noqa: BLE001 - this is what the test is looking for
                    with lock:
                        unexpected.append(e)
        return go

    ts = [threading.Thread(target=wrap(f)) for f in fns]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not any(t.is_alive() for t in ts), "a thread did not finish (deadlock?)"
    assert not unexpected, f"unexpected exceptions in threads: {unexpected!r}"
    return results, expected


@pytest.fixture
def svc(tmp_path):
    return UnderwritingService(settings(tmp_path))


def test_thread_exceptions_fail_pytest(tmp_path):
    """The pytest configuration itself: an exception escaping a thread must fail the test run."""
    f = tmp_path / "test_thread_boom.py"
    f.write_text(textwrap.dedent("""
        import threading
        def test_boom():
            t = threading.Thread(target=lambda: 1 / 0)
            t.start(); t.join()
    """))
    from conftest import ROOT

    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-c",
                          str(ROOT / "pytest.ini"), "--rootdir", str(tmp_path), str(f)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode != 0 and "ZeroDivisionError" in out.stdout, out.stdout[-2000:]


def test_simultaneous_reads_and_release(svc):
    for _ in range(3):
        r = svc.assess(ATLAS_TASK, DOCS)["report"]
        rid = r["report_id"]
        seen = []

        def read():
            d = svc.get(rid)
            assert d["state"] in ("AWAITING_HUMAN_REVIEW", "REVIEWED", "RELEASED"), d["state"]
            if d["state"] == "RELEASED":
                assert d["verification_valid"] and d["review"]["reviewer"] == "rev"
            svc.list()
            seen.append(d["state"])

        _, errs = run_together(once(lambda: svc.approve_and_release(rid, "rev", [])), *[read] * 7, rounds=5)
        assert not errs and svc.get(rid)["state"] == "RELEASED"
        assert "REVIEWED" not in seen  # REVIEWED and RELEASED commit in one transaction


def test_simultaneous_releases_release_exactly_once(svc):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    ok, errs = run_together(*[lambda i=i: svc.approve_and_release(r["report_id"], f"rev{i}", [])
                              for i in range(8)])
    assert len(ok) == 1 and len(errs) == 7
    hist = [h["state"] for h in svc.get(r["report_id"])["state_history"]]
    assert hist.count("RELEASED") == 1 and hist.count("REVIEWED") == 1


def test_concurrent_assessments_are_independent(svc):
    out, errs = run_together(*[lambda: svc.assess(ATLAS_TASK, DOCS)] * 6)
    assert not errs and len(out) == 6
    ids = {o["report"]["report_id"] for o in out}
    assert len(ids) == 6 and all(svc.get(i)["state"] == "AWAITING_HUMAN_REVIEW" for i in ids)
    assert all(o["report"]["decision"]["action"] == "continue_to_review" for o in out)


def test_concurrent_revalidations_run_once(tmp_path):
    unreachable = settings(tmp_path, validator_mode="real", uaas_validate_token="t", validate_timeout_s=1,
                           uaas_validate_url="http://127.0.0.1:9/api/v1/validate")
    r = UnderwritingService(unreachable).assess(ATLAS_TASK, DOCS)["report"]
    assert r["state"] == "VALIDATION_UNAVAILABLE"
    svc = UnderwritingService(settings(tmp_path))  # the validator is back (mock, for the test)
    ok, errs = run_together(*[lambda: svc.revalidate(r["report_id"])] * 6)
    assert len(ok) == 1 and len(errs) == 5
    final = svc.get(r["report_id"])
    assert final["state"] == "AWAITING_HUMAN_REVIEW" and final["verification_valid"]
    # one VALIDATING from the first (unavailable) attempt, exactly one from the concurrent revalidations
    assert [h["state"] for h in final["state_history"]].count("VALIDATING") == 2


def test_commentary_during_review_and_release(svc):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    rid = r["report_id"]
    notes = [lambda i=i: svc.add_commentary(rid, f"analyst{i}", f"note {i}", authenticated=True) for i in range(10)]
    _, errs = run_together(once(lambda: svc.approve_and_release(rid, "rev", [])), *notes, rounds=2)
    final = svc.get(rid)
    assert not errs and final["state"] == "RELEASED" and len(final["commentary"]) == 20
    assert final["verification_valid"] and final["text"] == r["text"]  # commentary never touched the report


def test_report_version_changes_under_concurrent_reads(tmp_path):
    svc = UnderwritingService(settings(tmp_path, max_agent_retries=2))
    fault = {"node": "financial_agent", "type": "corrupt_output"}  # forces a remediation: version 2 supersedes 1
    runs = []

    def assess():
        out = svc.assess(ATLAS_TASK, DOCS, demo_fault=fault)
        runs.append(out["run_id"])
        return out

    def read():
        for row in svc.list():
            versions = svc.run_versions(row["run_id"])
            assert [v["version"] for v in versions] == list(range(1, len(versions) + 1))
            assert sum(v["state"] != "SUPERSEDED" for v in versions) == 1 or \
                any(v["state"] in ("DRAFT", "VALIDATING") for v in versions)

    run_together(assess, assess, assess, read, read, rounds=2)
    for run_id in runs:
        versions = svc.run_versions(run_id)
        assert len(versions) >= 2 and [v["state"] for v in versions[:-1]] == ["SUPERSEDED"] * (len(versions) - 1)
        assert versions[-1]["parent_id"] == versions[-2]["report_id"]


def _register(r, version, by="alice", pid="cp"):
    return r.register(organisation_id="org-a", policy_id=pid, version=version, name="CP", text=POLICY,
                      effective_from=dt.date(2025, 1, 1), effective_to=None, actor=by, provenance="test")


def test_concurrent_policy_updates(tmp_path):
    path = str(tmp_path / "p.sqlite3")
    regs = [PolicyRegistry(path) for _ in range(6)]  # separate instances, as separate requests create them

    ok, errs = run_together(*[lambda r=r: _register(r, "1") for r in regs])  # same version: one wins
    assert len(ok) == 1 and len(errs) == 5

    ok, errs = run_together(*[lambda r=r, i=i: _register(r, str(10 + i)) for i, r in enumerate(regs)])
    assert len(ok) == 6 and not errs and len(regs[0].list("org-a")) == 7

    ok, errs = run_together(*[lambda r=r, i=i: r.approve("org-a", "cp", "1", f"approver{i}")
                              for i, r in enumerate(regs)])
    assert len(ok) == 1 and len(errs) == 5
    rec = next(p for p in regs[0].list("org-a") if p.version == "1")
    assert [h["event"] for h in rec.history] == ["registered", "approved"]

    ok, errs = run_together(*[lambda r=r: r.retire("org-a", "cp", "10", "carol") for r in regs],
                            *[lambda r=r: r.approve("org-a", "cp", "10", "dave") for r in regs])
    rec = next(p for p in regs[0].list("org-a") if p.version == "10")
    assert rec.status in ("retired", "approved") and len(rec.history) == 1 + len(ok)


def test_concurrent_demo_seeding_never_leaves_a_half_seeded_policy(tmp_path):
    path = str(tmp_path / "seed.sqlite3")

    def seed_and_read():
        r = PolicyRegistry(path)
        r.seed_demo("org-z")
        assert r.active("org-z") is not None  # never registered-but-not-approved

    _, errs = run_together(*[seed_and_read] * 8)
    assert not errs and len(PolicyRegistry(path).list("org-z")) == 1
