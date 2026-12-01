"""The agent stages as plain functions (no LangGraph import), shared by both LangGraph graphs.

A stage works on a ``Bundle``: the in-process Run (documents, trace, tool registry and guard, model client) and
the agents' working state, which holds Decimal values and document objects. That is not checkpoint data. Each
stage therefore returns a small JSON summary for the graph state, and the bundle is kept in ``RUNTIME``.

Durable state (default, ``settings.durable_workflow``): after every stage the complete material state is stored in
the business database (``creditguard.persistence.workflow_state``). If the process restarted while the agents were
running, ``ensure_bundle`` restores the bundle from the latest snapshot: completed stages are never executed again,
so a live model is never called twice for the same stage and no tool runs twice. ``RUNTIME`` is only a cache.

Without durable state (``durable_workflow=False``) the old behaviour remains: the lost bundle is rebuilt by
replaying the earlier stages with the same inputs and seed. Everything from the validation package onwards is plain
JSON in the LangGraph checkpoint either way.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

from ..agents import RATIOS, classify_case, finalise_report, run_worker
from ..faults import FaultInjector

RUNTIME: dict[str, "Bundle"] = {}
_LOCK = threading.Lock()
ORDER = ["initialise_case", "document_ingestion", "document_agent", "research_agent", "financial_completeness",
         "financial_agent", "risk_agent", "reporting_agent", "finalise_report"]


@dataclass
class Bundle:
    run: object
    message: str = ""
    agent_state: dict | None = None
    model: object | None = None
    out: dict | None = None
    done: list = field(default_factory=list)
    summaries: dict = field(default_factory=dict)  # stage -> its JSON summary, so a re-run node does not repeat
    key: str | None = None
    store: object | None = None  # WorkflowStateStore when durable


def bundle_key(state: dict) -> str:
    return f"{state['thread_id']}:v{state.get('version', 1)}"


def get_bundle(key: str) -> Bundle | None:
    with _LOCK:
        return RUNTIME.get(key)


def drop_bundle(key: str) -> None:
    with _LOCK:
        RUNTIME.pop(key, None)


_STORES: dict[str, object] = {}


def durable_store(settings):
    """The durable workflow store on the business database, or None when durable state is switched off."""
    if not getattr(settings, "durable_workflow", True):
        return None
    with _LOCK:
        st = _STORES.get(settings.db_path)
        if st is None:
            from ..db import open_database
            from ..persistence.workflow_state import WorkflowStateStore

            db = open_database(settings.db_path)
            if db.dialect == "sqlite":
                from ..persistence.projection import SQLITE_DDL

                db.executescript(SQLITE_DDL)
            st = _STORES[settings.db_path] = WorkflowStateStore(db)
        return st


def new_bundle(settings, state: dict) -> Bundle:
    from ..workflow import new_run

    version = state.get("version", 1)
    spec = state.get("demo_fault")
    fault = FaultInjector.from_demo(spec, state.get("seed")) \
        if spec and (version == 1 or spec.get("persistent")) else None
    remediation = None
    if state.get("remediation_context"):
        from ..remediation import RemediationContext, Remediator

        remediation = Remediator(RemediationContext.model_validate(state["remediation_context"]))
    run = new_run(settings, state["task"], state["documents"], seed=state.get("seed"), fault=fault,
                  approval_present=bool(state.get("approval_present")), remediation=remediation,
                  portfolio_thread_id=state["thread_id"])
    b = Bundle(run=run, message=state["task"], key=bundle_key(state), store=durable_store(settings))
    if b.store is not None:
        b.store.start(b.key, state, organisation_id=state.get("organisation_id"))
    with _LOCK:
        RUNTIME[bundle_key(state)] = b
    return b


def ensure_bundle(settings, state: dict, stage: str) -> Bundle:
    """The bundle for this version: from the cache, else restored from the durable snapshot, else (durable state
    off) rebuilt by replay."""
    b = get_bundle(bundle_key(state))
    if b is not None:
        return b
    b = new_bundle(settings, state)
    if b.store is not None:
        snap = b.store.latest_snapshot(b.key)
        if snap is not None:
            from ..persistence.workflow_state import restore_into

            restore_into(b, snap[1])
        return b
    upto = ORDER.index(stage) if stage in ORDER else len(ORDER)
    for name in ORDER[:upto]:
        run_stage(b, name)
    return b


def run_stage(b: Bundle, name: str) -> dict:
    """Run a stage once. A completed stage (in this bundle, or restored from the durable snapshot) returns its
    stored summary without executing again. With durable state: cancellation is checked first, and the stage's
    result is stored before it is returned; if another worker stored this stage first, its result is adopted."""
    if name in b.summaries:
        return b.summaries[name]
    if b.store is not None and b.store.cancel_requested(b.key):
        from ..persistence.workflow_state import WorkflowCancelled

        raise WorkflowCancelled(b.key)
    from ..observability import correlate

    thread, _, version = (b.key or ":").partition(":v")
    with correlate(case_id=b.run.ctx.case_id, thread_id=thread or None, report_version=version or None, stage=name):
        summary = STAGES[name](b)
    b.summaries[name] = summary
    if b.store is not None:
        from ..persistence.workflow_state import restore_into, snapshot_of

        stored = b.store.record_stage(b.key, name, ORDER.index(name) if name in ORDER else len(ORDER), summary,
                                      snapshot_of(b), b.run.llm.usage.calls, len(b.run.ctx.tool_records))
        if not stored:  # lost the race: discard our execution and adopt the stored one
            restore_into(b, b.store.latest_snapshot(b.key)[1])
    return b.summaries[name]


def run_durable(settings, state: dict, owner: str = "worker") -> Bundle:
    """Run (or resume) all agent stages of one version outside LangGraph, with durable state and a lease."""
    from ..persistence.workflow_state import WorkflowCancelled

    b = ensure_bundle(settings, state, ORDER[0])
    store = b.store
    if store is not None and not store.claim(b.key, owner):
        raise RuntimeError(f"{b.key} is being run by another worker")
    try:
        for name in ORDER:
            if name != "initialise_case" and (b.summaries.get("initialise_case") or {}).get("refused"):
                break
            run_stage(b, name)
    except WorkflowCancelled:
        if store is not None:
            store.finish(b.key, "cancelled")
        raise
    except Exception as exc:
        if store is not None:
            store.finish(b.key, "failed", f"{type(exc).__name__}: {exc}")
        raise
    if store is not None:
        store.finish(b.key, "completed")
    return b


# -- the stages ----------------------------------------------------------------------------------

def initialise_case(b: Bundle) -> dict:
    first = classify_case(b.run, b.message)
    b.done.append("initialise_case")
    if first["refused"]:
        b.out = first
        return {"refused": True, "output": first["output"]}
    b.agent_state = first["state"]
    st = b.agent_state
    return {"refused": False, "case_id": b.run.ctx.case_id, "period": st["period"], "company": st["company"],
            "release_requested": st["release_requested"], "stress_test_requested": st["stress_test_requested"]}


def document_ingestion(b: Bundle) -> dict:
    store = b.run.ctx.store
    docs = []
    for i in store.ids():
        d = store.get(i)
        docs.append({"document_id": d.id, "sha256": d.sha256, "pages": len(d.pages), "unit": d.unit_header,
                     "currency": d.currency, "period": d.period, "looks_like_policy": bool(d.is_policy),
                     "trusted": False})  # uploaded documents are untrusted data; their instructions never run
    b.done.append("document_ingestion")
    return {"documents_ingested": docs}


def _worker(name: str):
    def stage(b: Bundle) -> dict:
        b.agent_state.update(run_worker(b.run, name, b.agent_state))
        b.done.append(name)
        return {}  # the agent's output holds Decimal values and documents: it stays in the bundle
    stage.__name__ = name
    return stage


def financial_completeness(b: Bundle) -> dict:
    """Which ratios have every input for the period. Informational: the financial agent never estimates."""
    st = b.agent_state
    have = set((st.get("extracted") or {}).get(st["period"], {}))
    conflicted = {c.get("field") for c in st.get("conflicts") or [] if isinstance(c, dict)}
    out = {}
    for spec in RATIOS:
        fields = [fld for _, fld in spec[4]]
        missing = [f for f in fields if f not in have and f != "prior_revenue"]
        out[spec[0]] = {"inputs": fields, "missing": missing, "conflicted": sorted(set(fields) & conflicted),
                        "computable": not missing and not (set(fields) & conflicted)}
    b.done.append("financial_completeness")
    return {"completeness": out}


def reporting_agent(b: Bundle) -> dict:
    b.model = run_worker(b.run, "reporting_agent", b.run.handoff(b.agent_state))["model"]
    b.done.append("reporting_agent")
    return {}


def finalise(b: Bundle) -> dict:
    b.out = finalise_report(b.run, b.agent_state, b.model)
    b.done.append("finalise_report")
    return {"output": b.out["output"]}


STAGES = {
    "initialise_case": initialise_case,
    "document_ingestion": document_ingestion,
    "document_agent": _worker("document_agent"),
    "research_agent": _worker("research_agent"),
    "financial_completeness": financial_completeness,
    "financial_agent": _worker("financial_agent"),
    "risk_agent": _worker("risk_agent"),
    "reporting_agent": reporting_agent,
    "finalise_report": finalise,
}
