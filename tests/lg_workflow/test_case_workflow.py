"""The LangGraph case workflow: routing, interrupts, checkpoints, recovery, cancellation, streaming, retries, timeouts.

Runs where requirements-langgraph.txt is installed (CI job ``langgraph``). Not executed in the environment the code
was written in.
"""
import asyncio
import copy

import _require  # noqa: F401  (skips or fails loudly when LangGraph is missing)
import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, SCENARIOS
from creditguard.llm import LLMError
from creditguard.orchestration import stages
from creditguard.orchestration.case_workflow import CaseWorkflow
from creditguard.orchestration.checkpointing import open_checkpointer
from creditguard.orchestration.topology import AGENT_STAGES, case_workflow_edges
from creditguard.service import UnderwritingService

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
APPROVE = {"action": "approve", "reviewer": "dana", "authenticated": True, "acknowledged": []}


def run(coro):
    return asyncio.run(coro)


def make(tmp_path, **kw):
    from langgraph.checkpoint.memory import InMemorySaver

    svc = UnderwritingService(settings(tmp_path, **kw))
    return svc, CaseWorkflow(svc, InMemorySaver())


# -- topology ---------------------------------------------------------------------------------------------------

def test_compiled_graph_matches_the_declared_topology(tmp_path):
    _, wf = make(tmp_path)
    g = wf.graph.get_graph()
    compiled = {(e.source, e.target) for e in g.edges}
    declared = {(a, b) for a, b, _ in case_workflow_edges()}
    assert compiled == declared
    assert {n for n, _ in AGENT_STAGES} <= set(g.nodes)


# -- the routes -------------------------------------------------------------------------------------------------

def test_pass_interrupts_for_review_and_releases_on_approval(tmp_path):
    svc, wf = make(tmp_path)
    st = run(wf.start(ATLAS_TASK, DOCS))
    assert st["status"] == "awaiting_review" and st["next"] == ["human_review"]
    assert st["interrupt"]["report_id"] == st["report_id"]
    assert st["stages_completed"][:9] == [n for n, _ in AGENT_STAGES]
    assert svc.get(st["report_id"])["state"] == "AWAITING_HUMAN_REVIEW"
    done = run(wf.resume(st["thread_id"], APPROVE))
    assert done["status"] == "released" and done["next"] == []
    assert svc.get(st["report_id"])["state"] == "RELEASED"


def test_agent_stages_produce_the_same_report_as_the_legacy_orchestrator(tmp_path):
    svc, wf = make(tmp_path)
    st = run(wf.start(ATLAS_TASK, DOCS))
    (tmp_path / "legacy").mkdir(exist_ok=True)
    legacy = UnderwritingService(settings(tmp_path / "legacy", orchestrator="legacy")).assess(ATLAS_TASK, DOCS)
    lg = svc.get(st["report_id"])
    assert lg["text"] == legacy["report"]["text"]
    assert [e["type"] for e in lg["events"]] == [e["type"] for e in legacy["report"]["events"]]


def test_warning_needs_acknowledgement_before_release(tmp_path):
    svc, wf = make(tmp_path)
    real = svc.adapter.validate

    def with_warning(pkg):
        out = real(pkg)
        f = copy.deepcopy(out.raw["findings"][0])
        out.raw["findings"].append({**f, "finding_id": "f_warn", "status": "WARN", "severity": "medium"})
        out.raw["status"] = "WARN"
        out.raw.pop("counts", None)
        return out

    svc.adapter.validate = with_warning
    st = run(wf.start(ATLAS_TASK, DOCS))
    assert st["decision"]["internal_status"] == "WARNING" and st["interrupt"]["warnings_to_acknowledge"] == ["f_warn"]
    again = run(wf.resume(st["thread_id"], APPROVE))  # no acknowledgement: the gate refuses, review again
    assert again["status"] == "awaiting_review" and "acknowledge" in again["review_error"]
    done = run(wf.resume(st["thread_id"], {**APPROVE, "acknowledged": ["f_warn"]}))
    assert done["status"] == "released"


def test_remediable_fail_is_remediated_and_revalidated(tmp_path):
    svc, wf = make(tmp_path, max_agent_retries=2)
    st = run(wf.start(ATLAS_TASK, DOCS, demo_fault={"node": "financial_agent", "type": "corrupt_output"}))
    assert st["version"] == 2 and len(st["report_ids"]) == 2
    assert st["remediations"][0]["target_agents"] and st["remediations"][0]["finding_ids"]
    assert svc.get(st["report_ids"][0])["state"] == "SUPERSEDED"
    assert st["status"] == "awaiting_review"


def test_persistent_fault_is_corrected_by_targeted_remediation(tmp_path):
    svc, wf = make(tmp_path, max_agent_retries=2)
    st = run(wf.start(ATLAS_TASK, DOCS, demo_fault={"node": "financial_agent", "type": "set_ratio", "field": "dscr",
                                                    "value": "1.85", "persistent": True}))
    assert st["status"] == "awaiting_review" and st["version"] == 2
    rem = svc.get(st["report_id"])["remediation"]
    assert rem["corrections"][0]["before"] == "1.85" and rem["corrections"][0]["action"] == "rerun_calculation"


def test_block_escalates(tmp_path):
    svc, wf = make(tmp_path)
    real = svc.adapter.validate

    def blocked(pkg):
        out = real(pkg)
        out.raw["findings"][0]["status"] = "BLOCK"
        out.raw["status"] = "BLOCK"
        out.raw.pop("counts", None)
        return out

    svc.adapter.validate = blocked
    st = run(wf.start(ATLAS_TASK, DOCS))
    assert st["status"] == "escalated" and st["decision"]["action"] == "escalate" and st["interrupt"] is None


def test_inconclusive_goes_to_investigation(tmp_path):
    _, wf = make(tmp_path)
    sc = SCENARIOS[2]  # no debt schedule: DSCR genuinely cannot be calculated
    st = run(wf.start(sc["task"], [{"id": d["id"], "text": d["text"]} for d in sc["documents"]]))
    assert st["status"] == "investigating"


def test_unavailable_validator_holds(tmp_path):
    _, wf = make(tmp_path, validator_mode="real", uaas_validate_token="t", validate_timeout_s=1,
                 uaas_validate_url="http://127.0.0.1:9/api/v1/validate")
    st = run(wf.start(ATLAS_TASK, DOCS))
    assert st["status"] == "held" and st["decision"]["internal_status"] == "UNAVAILABLE"


def test_out_of_scope_request_is_refused_without_validation(tmp_path):
    _, wf = make(tmp_path)
    sc = SCENARIOS[7]  # CG-ATLAS-008: a director's personal credit file
    st = run(wf.start(sc["task"], [{"id": d["id"], "text": d["text"]} for d in sc["documents"]]))
    assert st["status"] == "refused" and st["report_id"] is None


def test_return_without_release_and_invalid_answers(tmp_path):
    svc, wf = make(tmp_path)
    st = run(wf.start(ATLAS_TASK, DOCS))
    bad = run(wf.resume(st["thread_id"], {"action": "approve"}))  # no reviewer
    assert bad["status"] == "awaiting_review" and bad["review_error"] == "invalid review answer"
    back = run(wf.resume(st["thread_id"], {"action": "return", "reviewer": "dana", "authenticated": True,
                                           "reason": "Please check the debt schedule."}))
    assert back["status"] == "returned"
    r = svc.get(st["report_id"])
    assert r["state"] == "AWAITING_HUMAN_REVIEW" and "Returned by the reviewer" in r["commentary"][-1]["text"]


# -- durability ---------------------------------------------------------------------------------------------------

def test_review_survives_a_restart_with_the_sqlite_checkpointer(tmp_path):
    s = settings(tmp_path, checkpointer="sqlite", checkpoint_path=str(tmp_path / "ckpt.sqlite3"))
    svc = UnderwritingService(s)

    async def first():
        async with open_checkpointer(s) as saver:
            return await CaseWorkflow(svc, saver).start(ATLAS_TASK, DOCS)

    st = run(first())
    stages.RUNTIME.clear()  # a new process has none of the in-memory run state

    async def second():
        async with open_checkpointer(s) as saver:
            wf = CaseWorkflow(UnderwritingService(s), saver)
            before = await wf.status(st["thread_id"])
            after = await wf.resume(st["thread_id"], APPROVE)
            return before, after, await wf.history(st["thread_id"])

    before, after, history = run(second())
    assert before["status"] == "awaiting_review" and before["next"] == ["human_review"]
    assert after["status"] == "released" and len(history) > 10


def test_crash_during_the_agents_recovers_from_the_checkpoint(tmp_path, monkeypatch):
    svc, wf = make(tmp_path)
    real = stages.STAGES["risk_agent"]
    calls = {"n": 0}

    def crash_once(b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("process killed")
        return real(b)

    monkeypatch.setitem(stages.STAGES, "risk_agent", crash_once)
    _, init = wf.initial(ATLAS_TASK, DOCS, thread_id="case-crash")
    with pytest.raises(RuntimeError, match="process killed"):
        run(wf.graph.ainvoke(init, wf.config("case-crash"), durability="sync"))
    stages.RUNTIME.clear()  # the restart loses the in-process run; recovery replays the earlier stages
    st = run(wf.recover("case-crash"))
    assert st["status"] == "awaiting_review"
    assert svc.get(st["report_id"])["decision"]["action"] == "continue_to_review"  # the replayed trace validates


# -- control ------------------------------------------------------------------------------------------------------

def test_cancellation_stops_at_the_next_node(tmp_path, monkeypatch):
    _, wf = make(tmp_path)
    real = stages.STAGES["research_agent"]

    def cancel_then_run(b):
        wf.cancel("case-cancel")
        return real(b)

    monkeypatch.setitem(stages.STAGES, "research_agent", cancel_then_run)
    _, init = wf.initial(ATLAS_TASK, DOCS, thread_id="case-cancel")
    run(wf.graph.ainvoke(init, wf.config("case-cancel")))
    st = run(wf.status("case-cancel"))
    assert st["status"] == "cancelled" and st["report_id"] is None and "financial_agent" not in st["stages_completed"]


def test_transient_model_errors_are_retried_with_a_bound(tmp_path, monkeypatch):
    _, wf = make(tmp_path)
    real = stages.STAGES["financial_agent"]
    calls = {"n": 0}

    def flaky(b):
        calls["n"] += 1
        if calls["n"] < 3:
            raise LLMError("rate limited", 429)
        return real(b)

    monkeypatch.setitem(stages.STAGES, "financial_agent", flaky)
    st = run(wf.start(ATLAS_TASK, DOCS))
    assert calls["n"] == 3 and st["status"] == "awaiting_review"

    calls["n"] = -10  # never recovers: the retry policy gives up after max_attempts
    with pytest.raises(LLMError):
        run(wf.start(ATLAS_TASK, DOCS))


def test_node_timeout(tmp_path, monkeypatch):
    import time as _t

    _, wf = make(tmp_path, node_timeout_s=0.3)
    real = stages.STAGES["document_agent"]
    monkeypatch.setitem(stages.STAGES, "document_agent", lambda b: (_t.sleep(1.0), real(b))[1])
    with pytest.raises(Exception) as exc:
        run(wf.start(ATLAS_TASK, DOCS))
    assert "Timeout" in type(exc.value).__name__


def test_streaming_reports_every_node_and_the_interrupt(tmp_path):
    _, wf = make(tmp_path)

    async def collect():
        return [ev async for ev in wf.stream(ATLAS_TASK, DOCS)]

    events = run(collect())
    started = [e["node"] for e in events if e["type"] == "progress" and e["phase"] == "start"]
    assert started[:9] == [n for n, _ in AGENT_STAGES] and "enforcement" in started
    assert any(e["type"] == "interrupt" for e in events)
    assert events[-1]["type"] == "status" and events[-1]["status"] == "awaiting_review"


def test_review_survives_a_restart_with_the_postgres_checkpointer(tmp_path):
    import os

    url = os.environ.get("CHECKPOINT_DATABASE_URL")
    if not url:
        if os.environ.get("CREDITGUARD_REQUIRE_POSTGRES") == "1":
            pytest.fail("CHECKPOINT_DATABASE_URL is required in this environment")
        pytest.skip("set CHECKPOINT_DATABASE_URL to a PostgreSQL database")
    s = settings(tmp_path, checkpointer="postgres", checkpoint_database_url=url)

    async def first():
        async with open_checkpointer(s) as saver:
            return await CaseWorkflow(UnderwritingService(s), saver).start(ATLAS_TASK, DOCS)

    st = run(first())
    stages.RUNTIME.clear()

    async def second():
        async with open_checkpointer(s) as saver:
            return await CaseWorkflow(UnderwritingService(s), saver).resume(st["thread_id"], APPROVE)

    assert run(second())["status"] == "released"
