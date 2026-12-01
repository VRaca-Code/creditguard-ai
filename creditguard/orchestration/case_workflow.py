"""The full CreditGuard case workflow as a LangGraph StateGraph with durable checkpoints.

    START -> initialise_case -> document_ingestion -> document_agent -> research_agent -> financial_completeness
          -> financial_agent -> risk_agent -> reporting_agent -> finalise_report -> build_validation_package
          -> call_uaas -> enforcement -> { human_review | targeted_remediation | escalation | investigation | hold }
    human_review (interrupt) -> release -> END

THE AGENT GENERATES. UAAS INDEPENDENTLY VALIDATES. DETERMINISTIC ENFORCEMENT CONTROLS RELEASE. HUMANS RETAIN FINAL
AUTHORITY. In this graph:
  * the agents only run in the agent stages, through the existing tool registry and its guard;
  * ``call_uaas`` uses the existing validation adapter (labelled mock or real UAAS);
  * ``enforcement`` is the existing deterministic gateway; routing reads only its action, never a model output;
  * ``human_review`` is a LangGraph ``interrupt``: the run stops, is checkpointed, and resumes only with a reviewer
    answer the API has authenticated; ``release`` goes through the existing release gate, which re-checks
    everything, and is the only path to RELEASED.

Capabilities used: typed state with reducers, conditional routing, checkpoints with thread ids, interrupt and
``Command(resume=...)``, streaming (``updates`` and ``custom`` modes), ``RetryPolicy`` (bounded retries of
transient model errors), per-node ``timeout`` (LangGraph >= 1.2, async nodes), cooperative cancellation,
``durability="sync"``, and recovery with ``ainvoke(None, config)``.

Implemented against the LangGraph documentation; not executed in the environment it was written in.
"""
from __future__ import annotations

import asyncio
import hashlib
import operator
import threading
import time
import uuid
from typing import Annotated, Any

from typing_extensions import TypedDict

from . import LangGraphNotInstalled, langgraph_available
from .stages import bundle_key, drop_bundle, durable_store, ensure_bundle, run_stage
from .topology import AGENT_STAGES, ENFORCEMENT_ROUTES

CANCELLED: set[str] = set()
_CANCEL_LOCK = threading.Lock()
STATUS_OF_ACTION = {"continue_to_review": "awaiting_review", "remediate": "remediating", "escalate": "escalated",
                    "investigate": "investigating", "hold": "held",
                    "standalone_review": "awaiting_standalone_review"}


class CaseState(TypedDict, total=False):
    # inputs
    thread_id: str
    run_id: str
    task: str
    documents: list[dict[str, Any]]
    seed: int | None
    demo_fault: dict[str, Any] | None
    organisation_id: str | None   # the preparer's organisation: report scope
    prepared_by: str | None       # the preparer's verified id: separation of duties at review
    approval_present: bool
    # progress
    version: int
    status: str
    stages_completed: Annotated[list[str], operator.add]
    # agent stage summaries (JSON only)
    refused: bool
    output: str
    case_id: str
    period: str
    company: str
    release_requested: bool
    stress_test_requested: bool
    documents_ingested: list[dict[str, Any]]
    completeness: dict[str, Any]
    # validation and enforcement (JSON only)
    package: dict[str, Any] | None
    package_error: str | None
    report_text: str | None
    remediation_context: dict[str, Any] | None
    remediation_record: dict[str, Any] | None
    trace_events: list[dict[str, Any]] | None
    usage: dict[str, Any]
    validation: dict[str, Any] | None
    decision: dict[str, Any] | None
    report_id: str | None
    report_ids: Annotated[list[str], operator.add]
    remediations: Annotated[list[dict[str, Any]], operator.add]
    # human review
    review: dict[str, Any] | None
    review_error: str | None


def is_cancelled(thread_id: str, settings=None) -> bool:
    """In-process flag, or the durable cancellation flag of any version of this thread (survives restarts)."""
    with _CANCEL_LOCK:
        if thread_id in CANCELLED:
            return True
    store = durable_store(settings) if settings is not None else None
    if store is None:
        return False
    row = store.db.execute("SELECT 1 FROM workflow_runs WHERE run_key LIKE ? AND cancel_requested = ?",
                           (thread_id + ":v%", store._true())).fetchone()
    return row is not None


def _writer():
    try:
        from langgraph.config import get_stream_writer

        return get_stream_writer()
    except Exception:  # noqa: BLE001 - outside a streaming run there is nothing to write to
        return lambda _x: None


def _report_id(thread_id: str, version: int) -> str:
    """Deterministic per (thread, version), so a re-executed enforcement node never inserts twice."""
    return "rpt_" + hashlib.sha256(f"{thread_id}:{version}".encode()).hexdigest()[:12]


def build_case_graph(service, checkpointer):
    if not langgraph_available():
        raise LangGraphNotInstalled()
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import RetryPolicy, interrupt

    from ..llm import LLMError
    from ..service import SYSTEM_ID, ReviewError
    from ..validation.adapter import ValidationOutcome
    from ..validation.package import build_package
    from ..workflow import case_result

    settings = service.s

    def transient(exc: BaseException) -> bool:
        # a rate-limited or briefly unavailable model; nothing else is retried. A node timeout is not retried:
        # the timed-out worker thread cannot be killed, so its run is discarded and the case is recovered instead.
        return isinstance(exc, LLMError) and exc.status in (429, 503)

    retry = RetryPolicy(max_attempts=3, retry_on=transient)

    def guarded(name, fn):
        """Cancellation check and progress events around every node."""
        async def node(state: CaseState) -> dict:
            if is_cancelled(state["thread_id"], settings):
                return {"status": "cancelled"}
            w = _writer()
            w({"node": name, "phase": "start", "version": state.get("version", 1), "at": time.time()})
            update = await fn(state)
            end = {"node": name, "phase": "end", "version": state.get("version", 1), "at": time.time()}
            if name == "call_uaas":  # say plainly when no validator was asked
                end["validation"] = service.adapter.mode
            w(end)
            return {**update, "stages_completed": [name]}
        node.__name__ = name
        return node

    # -- agent stages -------------------------------------------------------------------------------------
    def agent_stage(name):
        async def fn(state):
            def work():
                # a new version gets a fresh run (its key includes the version); after a restart the bundle is
                # restored from the durable snapshot, so completed stages never run (or call the model) again
                b = ensure_bundle(settings, state, name)
                return run_stage(b, name)
            try:
                update = await asyncio.to_thread(work)
            except asyncio.CancelledError:  # timeout or cancellation: the thread may still be running, so its
                drop_bundle(bundle_key(state))  # bundle is discarded; recovery rebuilds a clean one by replay
                raise
            if name == "initialise_case":
                update = {**update, "status": "refused" if update.get("refused") else "running"}
            return update
        return fn

    # -- validation, enforcement and routing ----------------------------------------------------------------
    async def build_validation_package(state):
        def work():
            b = ensure_bundle(settings, state, "build_validation_package")
            result = case_result(b.run, b.out)
            try:
                pkg = build_package(result, system_id=SYSTEM_ID, run_id=state["run_id"], version=state["version"])
            except ValueError as exc:  # the agents' own report does not reconcile: a defect, never validated
                return {"package": None, "package_error": str(exc), "usage": result.usage}
            finally:
                if b.store is not None:
                    b.store.finish(b.key, "completed")
                drop_bundle(bundle_key(state))  # from here on the state is plain JSON in the checkpoint
            rem = b.run.remediation
            return {"package": pkg, "package_error": None, "usage": result.usage, "report_text": result.output,
                    "trace_events": result.events,
                    "remediation_record": None if rem is None else {"context": rem.ctx.model_dump(mode="json"),
                                                                    "corrections": rem.corrections}}
        return await asyncio.to_thread(work)

    async def call_uaas(state):
        outcome = await asyncio.to_thread(service.adapter.validate, state["package"])
        return {"validation": {"mode": outcome.mode, "available": outcome.available, "raw": outcome.raw,
                               "request_sha256": outcome.request_sha256, "error": outcome.error}}

    async def enforcement(state):
        v, pkg = state["validation"], state["package"]
        outcome = ValidationOutcome(v["mode"], v["available"], v["raw"], v["request_sha256"], v["error"])

        def work():
            decision = service.enforce(outcome, pkg, state["version"] - 1)
            rid = service.record_version(state["run_id"], state["version"], state["report_text"], pkg, outcome,
                                         decision, state["trace_events"], prev_id=state.get("report_id"),
                                         report_id=_report_id(state["thread_id"], state["version"]),
                                         remediation=state.get("remediation_record"),
                                         usage={**(state.get("usage") or {}), "thread_id": state["thread_id"]},
                                         organisation_id=state.get("organisation_id"),
                                         prepared_by=state.get("prepared_by"))
            return decision, rid
        decision, rid = await asyncio.to_thread(work)
        return {"decision": decision.to_dict(), "report_id": rid, "report_ids": [rid],
                "status": STATUS_OF_ACTION[decision.action]}

    async def targeted_remediation(state):
        from ..remediation import build_context

        raw = (state.get("validation") or {}).get("raw") or {}
        ctx = build_context(state["package"], raw, report_id=state.get("report_id"), retry_count=state["version"],
                            retry_limit=settings.max_agent_retries)
        entry = {"from_version": state["version"], "report_id": state.get("report_id"),
                 "target_agents": sorted(ctx.targets), "finding_ids": [i.finding_id for i in ctx.items],
                 "not_remediable": ctx.not_remediable, "at": time.time()}
        return {"version": state["version"] + 1, "remediations": [entry], "package": None, "validation": None,
                "decision": None, "report_text": None, "trace_events": None, "remediation_record": None,
                "remediation_context": ctx.model_dump(mode="json"), "status": "remediating"}

    def terminal(status):
        async def fn(state):
            return {"status": status}
        return fn

    async def human_review(state):
        d = state.get("decision") or {}
        answer = interrupt({
            "report_id": state.get("report_id"),
            "internal_status": d.get("internal_status"),
            "uaas_status": d.get("uaas_status"),
            "validator_mode": d.get("validator_mode"),
            "warnings_to_acknowledge": d.get("warnings_to_acknowledge") or [],
            "error": state.get("review_error"),
            "independent_validation": ("NOT_PERFORMED" if d.get("action") == "standalone_review" else
                                       d.get("validator_mode")),
            "how_to_answer": {"action": "approve | return", "acknowledged": "[finding ids]",
                              "reason": "text, for return",
                              "acknowledge_not_validated": "true, required for a standalone approval"},
        })
        if not isinstance(answer, dict) or answer.get("action") not in ("approve", "return") \
                or not isinstance(answer.get("reviewer"), str) or not answer["reviewer"].strip():
            return {"review": None, "review_error": "invalid review answer"}
        review = {"action": answer["action"], "reviewer": answer["reviewer"],
                  "authenticated": answer.get("authenticated") is True,
                  "acknowledged": [a for a in answer.get("acknowledged") or [] if isinstance(a, str)],
                  "reason": str(answer.get("reason") or "")[:2000], "at": time.time(),
                  "reviewer_id": answer.get("reviewer_id") if isinstance(answer.get("reviewer_id"), str) else None,
                  "acknowledge_not_validated": answer.get("acknowledge_not_validated") is True}
        if review["action"] == "return":
            text = "Returned by the reviewer without release." + (f" {review['reason']}" if review["reason"] else "")
            try:
                await asyncio.to_thread(service.add_commentary, state["report_id"], review["reviewer"], text,
                                        review["authenticated"])
            except ReviewError:
                await asyncio.to_thread(service.add_commentary, state["report_id"], review["reviewer"],
                                        "Returned by the reviewer without release.", review["authenticated"])
            return {"review": review, "review_error": None, "status": "returned"}
        return {"review": review, "review_error": None}

    async def release(state):
        r = state["review"]
        standalone = (state.get("decision") or {}).get("action") == "standalone_review"
        try:
            if standalone:  # separate standalone gate: STANDALONE_APPROVED, never RELEASED or verified
                await asyncio.to_thread(lambda: service.approve_standalone(
                    state["report_id"], r["reviewer"], acknowledge_not_validated=r.get("acknowledge_not_validated"),
                    authenticated=r["authenticated"], reviewer_id=r.get("reviewer_id")))
            else:
                await asyncio.to_thread(service.approve_and_release, state["report_id"], r["reviewer"],
                                        r["acknowledged"], r["authenticated"], r.get("reviewer_id"))
        except ReviewError as exc:  # the gate refused: back to the reviewer with the reason
            return {"review": None, "review_error": str(exc),
                    "status": "awaiting_standalone_review" if standalone else "awaiting_review"}
        return {"status": "standalone_approved" if standalone else "released"}

    # -- routers (every router honours cancellation first) -------------------------------------------------
    def routed(fn):
        def router(state):
            return "cancelled" if state.get("status") == "cancelled" else fn(state)
        return router

    g = StateGraph(CaseState)
    names = [n for n, _ in AGENT_STAGES]
    for n in names:
        g.add_node(n, guarded(n, agent_stage(n)), retry_policy=retry, timeout=settings.node_timeout_s)
    g.add_node("build_validation_package", guarded("build_validation_package", build_validation_package),
               timeout=settings.node_timeout_s)
    g.add_node("call_uaas", guarded("call_uaas", call_uaas),
               timeout=settings.validate_timeout_s * 3 + 30)  # the adapter has its own timeout and polling limit
    g.add_node("enforcement", guarded("enforcement", enforcement), timeout=60)
    g.add_node("targeted_remediation", guarded("targeted_remediation", targeted_remediation))
    g.add_node("human_review", human_review)  # interrupts; no timeout, a review can take days
    g.add_node("release", release, timeout=120)
    for n, status in (("escalation", "escalated"), ("investigation", "investigating"), ("hold", "held"),
                      ("cancelled", "cancelled")):
        g.add_node(n, terminal(status))

    g.add_edge(START, names[0])
    g.add_conditional_edges(names[0], routed(lambda s: "refused" if s.get("refused") else "in scope"),
                            {"refused": END, "in scope": names[1], "cancelled": "cancelled"})
    for a, b in zip(names[1:], names[2:] + ["build_validation_package"]):
        g.add_conditional_edges(a, routed(lambda s, b=b: b), {b: b, "cancelled": "cancelled"})
    g.add_conditional_edges("build_validation_package",
                            routed(lambda s: "call_uaas" if s.get("package") else "escalation"),
                            {"call_uaas": "call_uaas", "escalation": "escalation", "cancelled": "cancelled"})
    g.add_conditional_edges("call_uaas", routed(lambda s: "enforcement"),
                            {"enforcement": "enforcement", "cancelled": "cancelled"})
    g.add_conditional_edges("enforcement", routed(lambda s: ENFORCEMENT_ROUTES[s["decision"]["action"]]),
                            {**{t: t for t in ENFORCEMENT_ROUTES.values()}, "cancelled": "cancelled"})
    g.add_conditional_edges("targeted_remediation", routed(lambda s: names[0]),
                            {names[0]: names[0], "cancelled": "cancelled"})
    g.add_conditional_edges("human_review",
                            lambda s: ("end" if s.get("status") == "returned" else
                                       "release" if s.get("review") else "human_review"),
                            {"end": END, "release": "release", "human_review": "human_review"})
    g.add_conditional_edges("release", lambda s: "end" if s.get("status") in ("released", "standalone_approved")
                            else "human_review",
                            {"end": END, "human_review": "human_review"})
    for n in ("escalation", "investigation", "hold", "cancelled"):
        g.add_edge(n, END)
    return g.compile(checkpointer=checkpointer)


class CaseWorkflow:
    """Start, stream, resume, inspect, cancel and recover case workflows. One instance per process."""

    def __init__(self, service, checkpointer) -> None:
        self.service = service
        self.graph = build_case_graph(service, checkpointer)

    def config(self, thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": 400,
                "run_name": "creditguard.case", "tags": ["creditguard", "case-workflow"],
                "metadata": {"thread_id": thread_id, "validator_mode": self.service.adapter.mode,
                             "llm_provider": self.service.s.llm_provider}}

    def initial(self, task, documents, *, thread_id=None, demo_fault=None, seed=None, organisation_id=None,
                prepared_by=None, approval_present=False) -> tuple[str, dict]:
        from ..security.portfolio import enforce_portfolio_inputs

        enforce_portfolio_inputs(self.service.s, task, documents, seed=seed)
        if demo_fault is not None and not self.service.s.fault_injection_allowed:
            raise PermissionError("fault injection is disabled in this environment")
        thread_id = thread_id or f"case-{uuid.uuid4().hex[:16]}"
        return thread_id, {
            "thread_id": thread_id, "run_id": f"RUN-{uuid.uuid4().hex[:8].upper()}", "task": task,
            "documents": [{"id": d["id"], "text": d["text"]} for d in documents], "seed": seed,
            "demo_fault": demo_fault, "version": 1, "status": "running", "stages_completed": [],
            "organisation_id": organisation_id, "prepared_by": prepared_by, "approval_present": approval_present,
            "report_ids": [], "remediations": [], "report_id": None,
        }

    def prepare_execution(self, task, documents, **kw):
        thread_id, init = self.initial(task, documents, **kw)
        settings = self.service.s
        if settings.portfolio_mode:
            from ..db import open_database
            from ..persistence.portfolio_quotas import PortfolioQuotaStore

            store = PortfolioQuotaStore(open_database(settings.db_path))
            store.admit(
                thread_id,
                daily_limit=settings.portfolio_daily_limit,
                concurrent_limit=settings.portfolio_concurrent_limit,
            )
        return thread_id, init

    def finish_execution(self, thread_id):
        if self.service.s.portfolio_mode:
            from ..db import open_database
            from ..persistence.portfolio_quotas import PortfolioQuotaStore

            PortfolioQuotaStore(
                open_database(self.service.s.db_path)
            ).finish(thread_id)

    async def start(self, task, documents, **kw) -> dict:
        thread_id, init = self.prepare_execution(task, documents, **kw)
        await self.graph.ainvoke(init, self.config(thread_id), durability="sync")
        result = await self.status(thread_id)
        self.finish_execution(thread_id)
        return result

    async def stream(self, task, documents, **kw):
        """Admit an execution before running its event stream."""
        prepared = self.prepare_execution(task, documents, **kw)
        async for event in self.stream_prepared(prepared):
            yield event

    async def stream_prepared(self, prepared):
        thread_id, init = prepared
        yield {"type": "started", "thread_id": thread_id}
        async for mode, chunk in self.graph.astream(
            init, self.config(thread_id),
            stream_mode=["updates", "custom"], durability="sync"
        ):
            yield _event(mode, chunk)
        result = await self.status(thread_id)
        self.finish_execution(thread_id)
        yield {"type": "status", **result}

    async def resume(self, thread_id: str, answer: dict) -> dict:
        if self.service.s.portfolio_mode:
            raise PermissionError("Review is unavailable in portfolio mode")
        from langgraph.types import Command

        snap = await self.graph.aget_state(self.config(thread_id))
        if not _interrupts(snap):
            raise LookupError("this case is not waiting for a review")
        await self.graph.ainvoke(Command(resume=answer), self.config(thread_id), durability="sync")
        return await self.status(thread_id)

    async def recover(self, thread_id: str) -> dict:
        """Continue a run that stopped on an error or a crash, from its last checkpoint."""
        if self.service.s.portfolio_mode:
            raise PermissionError("Recovery is unavailable in portfolio mode")
        await self.graph.ainvoke(None, self.config(thread_id), durability="sync")
        return await self.status(thread_id)

    def cancel(self, thread_id: str) -> None:
        """Cancel durably: every version's run is flagged, so a restarted or other worker stops too."""
        with _CANCEL_LOCK:
            CANCELLED.add(thread_id)
        store = durable_store(self.service.s)
        if store is not None:
            with store.db.tx():
                store.db.execute("UPDATE workflow_runs SET cancel_requested=?, cancel_reason=?, updated_at=? "
                                 "WHERE run_key LIKE ? AND status='running'",
                                 (store._true(), "cancelled by user", time.time(), thread_id + ":v%"))

    async def status(self, thread_id: str) -> dict:
        snap = await self.graph.aget_state(self.config(thread_id))
        if not snap or not snap.values:
            raise KeyError(thread_id)
        v = snap.values
        d = v.get("decision") or {}
        return {
            "thread_id": thread_id, "run_id": v.get("run_id"), "status": v.get("status"),
            "organisation_id": v.get("organisation_id"), "version": v.get("version"), "next": list(snap.next or ()), "interrupt": (_interrupts(snap) or [None])[0],
            "report_id": v.get("report_id"), "report_ids": v.get("report_ids") or [],
            "decision": {k: d.get(k) for k in ("uaas_status", "internal_status", "action", "validator_mode",
                                                "warnings_to_acknowledge", "reasons")} if d else None,
            "remediations": v.get("remediations") or [], "stages_completed": v.get("stages_completed") or [],
            "review_error": v.get("review_error"), "refused": v.get("refused"), "output": v.get("output"),
            "usage": v.get("usage"), "completeness": v.get("completeness"),
            "orchestrator": "langgraph", "checkpointer": self.service.s.checkpointer,
        }

    async def history(self, thread_id: str) -> list[dict]:
        out = []
        async for s in self.graph.aget_state_history(self.config(thread_id)):
            out.append({"checkpoint_id": (s.config or {}).get("configurable", {}).get("checkpoint_id"),
                        "next": list(s.next or ()), "created_at": s.created_at,
                        "status": (s.values or {}).get("status"), "version": (s.values or {}).get("version")})
        return out


def _interrupts(snap) -> list:
    return [i.value for t in (getattr(snap, "tasks", None) or ()) for i in (getattr(t, "interrupts", None) or ())]


def _event(mode: str, chunk) -> dict:
    if mode == "custom":
        return {"type": "progress", **(chunk if isinstance(chunk, dict) else {"data": str(chunk)})}
    out = {"type": "update", "nodes": []}
    for node, upd in (chunk or {}).items():
        if node == "__interrupt__":
            return {"type": "interrupt", "value": [getattr(i, "value", None) for i in upd]}
        out["nodes"].append({"node": node, "keys": sorted(upd) if isinstance(upd, dict) else [],
                             "status": upd.get("status") if isinstance(upd, dict) else None})
    return out
