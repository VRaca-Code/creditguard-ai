"""Subprocess for the durable-workflow restart tests. Runs (or resumes) one version's agent stages with durable
state, records every real stage execution in a counter file, and can SIGKILL itself right after a given stage has
been stored, to simulate a crash at the worst moment."""
import json
import os
import signal
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]


def main():
    spec = json.loads(open(sys.argv[1]).read())
    if spec.get("pg"):
        from creditguard.persistence.pg import PgDatabase

        try:
            import psycopg
            connect = lambda: psycopg.connect(host=spec["pg"]["sock"], user="cg", dbname=spec["pg"]["db"],  # noqa
                                              autocommit=True)
        except ImportError:
            from support import pgwire
            connect = lambda: pgwire.connect(spec["pg"]["sock"], "cg", spec["pg"]["db"])  # noqa: E731
        PgDatabase.for_url(spec["db_path"], connect=connect)

    from creditguard.config import Settings
    from creditguard.orchestration import stages
    from creditguard.persistence.workflow_state import WorkflowCancelled, WorkflowStateStore

    counter = spec["counter"]
    for name, fn in list(stages.STAGES.items()):
        def counted(b, _fn=fn, _name=name):
            with open(counter, "a") as f:
                f.write(_name + "\n")
            return _fn(b)
        stages.STAGES[name] = counted
    crash_after = spec.get("crash_after")
    original = WorkflowStateStore.record_stage

    def record(self, run_key, stage, *a, **k):
        ok = original(self, run_key, stage, *a, **k)
        if ok and stage == crash_after:
            # The stage is committed; terminate without Python cleanup.
            if os.name == "nt":
                os.kill(os.getpid(), 137)
            else:
                os.kill(os.getpid(), signal.SIGKILL)
        return ok
    WorkflowStateStore.record_stage = record
    settings = Settings(db_path=spec["db_path"], validator_mode="not_performed", app_env="development")
    try:
        b = stages.run_durable(settings, spec["state"], owner=spec.get("owner", "w"))
    except WorkflowCancelled:
        print(json.dumps({"cancelled": True}))
        return
    print(json.dumps({"output": b.out["output"], "llm_calls": b.run.llm.usage.calls,
                      "tools": [[t["execution_id"], t["tool_id"], t["status"]] for t in b.run.ctx.tool_records],
                      "events": len(b.run.trace.events)}))


if __name__ == "__main__":
    main()
