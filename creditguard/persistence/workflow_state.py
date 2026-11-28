"""Durable workflow state: the material run state is persisted after every agent stage.

Before this, a LangGraph node that ran after a process restart rebuilt the agents' working state by replaying the
earlier stages. With deterministic agents that was harmless. With a live model it repeats paid, non-deterministic
LLM calls and re-executes tools. Now:

* after each stage the complete material state is stored in ``workflow_stage_outputs``: agent state,
  extracted financial values, source evidence, the report model, trace, tool records, guard counters, model usage
  and fault/remediation bookkeeping (``codec`` keeps Decimal amounts and records exact)
* on restart the bundle is restored from the latest snapshot. Completed stages are never executed again, so there
  are no repeated LLM calls and no duplicate tool executions
* ``(run_key, stage)`` is a primary key: if two workers race on the same stage, the second insert is refused and
  that worker adopts the stored result instead of its own
* a lease (``claim``) lets only one worker drive a run at a time; an expired lease can be taken over
* cancellation is a durable flag checked before every stage, so it survives restarts and reaches every worker

The in-process ``RUNTIME`` dict remains only as a cache of the restored bundle.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict

from . import codec


class WorkflowCancelled(Exception):
    pass


class WorkflowConflict(Exception):
    pass


def inputs_sha256(state: dict) -> str:
    keys = ("task", "documents", "seed", "demo_fault", "approval_present", "remediation_context", "version")
    return hashlib.sha256(json.dumps({k: state.get(k) for k in keys}, sort_keys=True, default=str).encode()).hexdigest()


class WorkflowStateStore:
    def __init__(self, db) -> None:
        self.db = db

    # -- runs --------------------------------------------------------------------------------------------------
    def start(self, run_key: str, state: dict, *, organisation_id: str | None = None) -> dict:
        """Register the run (idempotent). The same key with different inputs is refused."""
        digest, now = inputs_sha256(state), time.time()
        with self.db.tx():
            row = self.db.execute("SELECT * FROM workflow_runs WHERE run_key=?", (run_key,)).fetchone()
            if row is None:
                self.db.execute("INSERT INTO workflow_runs (run_key, organisation_id, case_id, status, inputs_sha256, "
                                "created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                                (run_key, organisation_id, state.get("case_id"), "running", digest, now, now))
                row = self.db.execute("SELECT * FROM workflow_runs WHERE run_key=?", (run_key,)).fetchone()
            elif row["inputs_sha256"] != digest:
                raise WorkflowConflict(f"{run_key} already exists with different inputs")
        return dict(row)

    def run(self, run_key: str) -> dict | None:
        row = self.db.execute("SELECT * FROM workflow_runs WHERE run_key=?", (run_key,)).fetchone()
        return dict(row) if row else None

    def claim(self, run_key: str, owner: str, lease_s: float = 300.0) -> bool:
        """Take the run's lease if it is free, expired, or already ours."""
        now = time.time()
        with self.db.tx():
            cur = self.db.execute(
                "UPDATE workflow_runs SET lease_owner=?, lease_until=?, updated_at=? WHERE run_key=? "
                "AND status='running' AND (lease_owner IS NULL OR lease_owner=? OR lease_until < ?)",
                (owner, now + lease_s, now, run_key, owner, now))
            return cur.rowcount == 1

    def release(self, run_key: str, owner: str) -> None:
        with self.db.tx():
            self.db.execute("UPDATE workflow_runs SET lease_owner=NULL, lease_until=NULL WHERE run_key=? "
                            "AND lease_owner=?", (run_key, owner))

    def request_cancel(self, run_key: str, reason: str = "cancelled by user") -> bool:
        with self.db.tx():
            cur = self.db.execute("UPDATE workflow_runs SET cancel_requested=?, cancel_reason=?, updated_at=? "
                                  "WHERE run_key=? AND status='running'",
                                  (self._true(), reason, time.time(), run_key))
            return cur.rowcount == 1

    def cancel_requested(self, run_key: str) -> bool:
        row = self.db.execute("SELECT cancel_requested FROM workflow_runs WHERE run_key=?", (run_key,)).fetchone()
        return bool(row and row[0])

    def finish(self, run_key: str, status: str, error: str | None = None) -> None:
        with self.db.tx():
            self.db.execute("UPDATE workflow_runs SET status=?, error=?, lease_owner=NULL, lease_until=NULL, "
                            "updated_at=? WHERE run_key=?", (status, error, time.time(), run_key))

    def _true(self):
        return True if self.db.dialect == "postgresql" else 1

    # -- stages ------------------------------------------------------------------------------------------------
    def record_stage(self, run_key: str, stage: str, position: int, summary: dict, snapshot: str,
                     llm_calls: int, tool_records: int) -> bool:
        """Store a completed stage once. False when another worker already stored it."""
        with self.db.tx():
            cur = self.db.execute(
                "INSERT INTO workflow_stage_outputs (run_key, stage, position, summary, snapshot, llm_calls, "
                "tool_records, completed_at) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (run_key, stage, position, json.dumps(summary, default=str), snapshot, llm_calls, tool_records,
                 time.time()))
            if cur.rowcount == 1:
                self.db.execute("UPDATE workflow_runs SET last_stage=?, updated_at=? WHERE run_key=?",
                                (stage, time.time(), run_key))
            return cur.rowcount == 1

    def stages(self, run_key: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT stage, position, summary, llm_calls, tool_records, completed_at FROM workflow_stage_outputs "
            "WHERE run_key=? ORDER BY position", (run_key,)).fetchall()]

    def latest_snapshot(self, run_key: str) -> tuple[str, str] | None:
        row = self.db.execute("SELECT stage, snapshot FROM workflow_stage_outputs WHERE run_key=? "
                              "ORDER BY position DESC LIMIT 1", (run_key,)).fetchone()
        return (row["stage"], row["snapshot"]) if row else None


# -- snapshots of the in-process bundle -------------------------------------------------------------------------

def snapshot_of(b) -> str:
    run, ctx = b.run, b.run.ctx
    fault = run.fault
    return codec.dumps({
        "message": b.message, "agent_state": b.agent_state, "model": b.model, "out": b.out, "done": b.done,
        "summaries": b.summaries, "run_state": run.state,
        "ctx": {"case_id": ctx.case_id, "memory": ctx.memory, "call_counts": ctx.call_counts,
                "executions": ctx.executions, "tool_records": ctx.tool_records, "test_store": ctx.test_store,
                "policy": ctx.policy},
        "trace": ctx.trace.events,
        "llm": {"usage": asdict(run.llm.usage), "truncated": run.llm.truncated},
        "fault": None if fault is None else {"applied": getattr(fault, "applied", False),
                                             "detail": getattr(fault, "detail", None)},
        "remediation": None if run.remediation is None else {"corrections": run.remediation.corrections},
    })


def restore_into(b, snapshot: str) -> None:
    """Overwrite a freshly built bundle (same inputs: documents, registry, model client) with the stored state."""
    s = codec.loads(snapshot)
    run, ctx = b.run, b.run.ctx
    b.message, b.agent_state, b.model, b.out = s["message"], s["agent_state"], s["model"], s["out"]
    b.done, b.summaries, run.state = s["done"], s["summaries"], s["run_state"]
    c = s["ctx"]
    ctx.case_id, ctx.memory, ctx.call_counts = c["case_id"], c["memory"], c["call_counts"]
    ctx.executions, ctx.tool_records, ctx.test_store, ctx.policy = (c["executions"], c["tool_records"],
                                                                    c["test_store"], c["policy"])
    ctx.trace.events[:] = s["trace"]
    u = s["llm"]["usage"]
    run.llm.usage.prompt_tokens, run.llm.usage.completion_tokens, run.llm.usage.calls = (
        u["prompt_tokens"], u["completion_tokens"], u["calls"])
    run.llm.truncated = s["llm"]["truncated"]
    if s["fault"] is not None and run.fault is not None:
        run.fault.applied, run.fault.detail = s["fault"]["applied"], s["fault"]["detail"]
    if s["remediation"] is not None and run.remediation is not None:
        run.remediation.corrections[:] = s["remediation"]["corrections"]
