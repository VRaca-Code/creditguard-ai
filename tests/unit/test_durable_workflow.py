"""Durable workflow state: restart recovery without replay, no repeated model calls or tool executions, durable
cancellation, leases and stage idempotency. Runs on SQLite and, with CREDITGUARD_TEST_BACKEND=postgres, on a real
PostgreSQL server (the restart test then kills a process connected to PostgreSQL)."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.orchestration import stages as S
from creditguard.persistence import codec
from creditguard.persistence.workflow_state import WorkflowCancelled, WorkflowConflict, restore_into, snapshot_of

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
CHILD = Path(__file__).resolve().parents[1] / "support" / "durable_child.py"


def state(thread="t-1", **kw):
    return {"thread_id": thread, "version": 1, "task": ATLAS_TASK, "documents": DOCS, **kw}


def fingerprint(b):
    return {"output": b.out["output"], "llm_calls": b.run.llm.usage.calls,
            "tools": [[t["execution_id"], t["tool_id"], t["status"]] for t in b.run.ctx.tool_records],
            "events": len(b.run.trace.events)}


@pytest.fixture
def s(tmp_path):
    S.RUNTIME.clear()
    S._STORES.clear()
    yield settings(tmp_path, validator_mode="not_performed")
    S.RUNTIME.clear()
    S._STORES.clear()


def test_codec_restores_decimals_records_and_report_models_exactly(s):
    b = S.run_durable(s, state())
    snap = snapshot_of(b)
    again = codec.loads(snap)
    assert codec.dumps(again) == snap
    fv = next(iter(next(iter(b.agent_state["extracted"].values())).values()))
    restored = next(iter(next(iter(again["agent_state"]["extracted"].values())).values()))
    assert type(restored) is type(fv) and restored == fv and restored.amount == fv.amount
    assert type(again["model"]) is type(b.model)
    assert list(again["agent_state"]["extracted"]) == list(b.agent_state["extracted"])  # same iteration order
    with pytest.raises(ValueError, match="only creditguard classes"):
        codec.loads('{"__t":"dc","cls":"os:system","v":{}}')


def test_restore_continues_exactly_like_an_uninterrupted_run(s):
    ref = fingerprint(S.run_durable(s, state("ref")))
    st = state("split")
    b = S.ensure_bundle(s, st, S.ORDER[0])
    for name in S.ORDER[:4]:  # up to and including research_agent
        S.run_stage(b, name)
    S.drop_bundle(S.bundle_key(st))  # the process "lost" its memory
    b2 = S.ensure_bundle(s, st, S.ORDER[4])
    assert set(b2.summaries) == set(S.ORDER[:4])
    for name in S.ORDER:
        S.run_stage(b2, name)
    assert fingerprint(b2) == ref


def _spec(tmp_path, s, **kw):
    spec = {"db_path": s.db_path, "state": state(), "counter": str(tmp_path / "count.txt"), **kw}
    if s.db_path.startswith("postgresql"):
        u = urlparse(s.db_path)
        socket_host = parse_qs(u.query).get("host")
        if socket_host:
            spec["pg"] = {"sock": socket_host[0], "db": u.path.lstrip("/")}
    f = tmp_path / f"spec-{len(list(tmp_path.glob('spec-*')))}.json"
    f.write_text(json.dumps(spec))
    return f


def test_process_killed_after_a_stage_resumes_without_repeating_any_stage(s, tmp_path):
    ref = fingerprint(S.run_durable(s, state("reference")))
    crash = subprocess.run([sys.executable, str(CHILD), str(_spec(tmp_path, s, crash_after="research_agent"))],
                           capture_output=True, text=True, timeout=120)
    expected_exit = 137 if os.name == "nt" else -9
    assert crash.returncode == expected_exit, crash.stderr
    done = subprocess.run([sys.executable, str(CHILD), str(_spec(tmp_path, s))], capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    executed = (tmp_path / "count.txt").read_text().split()
    assert sorted(executed) == sorted(S.ORDER), executed  # every stage ran exactly once across both processes
    assert executed.index("financial_completeness") > executed.index("research_agent")
    assert out == ref  # same output, same number of model calls, same tool executions in the same order
    from creditguard.persistence.workflow_state import WorkflowStateStore

    store = S.durable_store(s)
    assert isinstance(store, WorkflowStateStore)
    assert store.run("t-1:v1")["status"] == "completed"
    assert [x["stage"] for x in store.stages("t-1:v1")] == S.ORDER


def test_cancellation_is_durable_and_stops_before_the_next_stage(s, tmp_path):
    st = state("cancel-me")
    b = S.ensure_bundle(s, st, S.ORDER[0])
    S.run_stage(b, "initialise_case")
    assert b.store.request_cancel(b.key, "analyst cancelled")
    S.drop_bundle(b.key)
    S._STORES.clear()  # as if in a new process
    with pytest.raises(WorkflowCancelled):
        S.run_durable(s, st)
    store = S.durable_store(s)
    r = store.run(b.key)
    assert r["status"] == "cancelled" and bool(r["cancel_requested"]) and r["cancel_reason"] == "analyst cancelled"
    assert [x["stage"] for x in store.stages(b.key)] == ["initialise_case"]
    assert not store.request_cancel(b.key)  # a finished run cannot be cancelled again


def test_only_one_worker_holds_the_lease(s):
    st = state("leased")
    b = S.ensure_bundle(s, st, S.ORDER[0])
    assert b.store.claim(b.key, "worker-a")
    assert not b.store.claim(b.key, "worker-b")
    S.drop_bundle(b.key)
    with pytest.raises(RuntimeError, match="being run by another worker"):
        S.run_durable(s, st, owner="worker-b")
    assert b.store.claim(b.key, "worker-a")  # the holder can renew


def test_a_stage_raced_by_two_workers_is_recorded_once_and_both_agree(s):
    st = state("race")
    b1 = S.ensure_bundle(s, st, S.ORDER[0])
    S.drop_bundle(b1.key)
    b2 = S.ensure_bundle(s, st, S.ORDER[0])
    assert b1 is not b2
    barrier, results, errors = threading.Barrier(2), {}, []

    def go(b, tag):
        try:
            barrier.wait()
            for name in S.ORDER[:3]:
                S.run_stage(b, name)
            results[tag] = fingerprint_partial(b)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    ts = [threading.Thread(target=go, args=(b, t)) for b, t in ((b1, "a"), (b2, "b"))]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errors, errors
    stored = [x["stage"] for x in b1.store.stages(b1.key)]
    assert stored == S.ORDER[:3]  # each stage stored once
    assert results["a"] == results["b"]  # the loser adopted the stored execution


def fingerprint_partial(b):
    return {"tools": [t["execution_id"] for t in b.run.ctx.tool_records], "calls": b.run.llm.usage.calls,
            "summaries": json.dumps(b.summaries, sort_keys=True, default=str)}


def test_the_same_key_with_different_inputs_is_refused(s):
    S.ensure_bundle(s, state("same"), S.ORDER[0])
    S.RUNTIME.clear()
    with pytest.raises(WorkflowConflict):
        S.ensure_bundle(s, state("same", task="something else entirely"), S.ORDER[0])


def test_restore_refuses_nothing_material_is_lost(s):
    b = S.run_durable(s, state("full"))
    fresh = S.Bundle(run=S.new_bundle(s, state("other")).run, message="")
    restore_into(fresh, snapshot_of(b))
    assert fingerprint(fresh) == fingerprint(b)
    assert fresh.run.ctx.executions.keys() == b.run.ctx.executions.keys()
