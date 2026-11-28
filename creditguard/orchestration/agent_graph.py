"""The agent stages as a LangGraph StateGraph: what ``run_case`` and Interface A execute when ORCHESTRATOR is
``langgraph``.

The graph has no checkpointer: an Interface A call is one short, stateless run (UAAS replays cases itself). The
durable, interruptible workflow is ``case_workflow``. The nodes are synchronous so the graph can be invoked from
the existing synchronous service; per-node timeouts (async nodes only in LangGraph) apply in ``case_workflow``.
"""
from __future__ import annotations

import operator
import uuid
from typing import Annotated, Any

from typing_extensions import TypedDict

from . import LangGraphNotInstalled, langgraph_available
from .stages import _LOCK, RUNTIME, Bundle, drop_bundle, run_stage
from .topology import AGENT_STAGES

_COMPILED = None


class AgentState(TypedDict, total=False):
    runtime_key: str
    refused: bool
    output: str
    case_id: str
    period: str
    company: str
    release_requested: bool
    stress_test_requested: bool
    documents_ingested: list[dict[str, Any]]
    completeness: dict[str, Any]
    stages_completed: Annotated[list[str], operator.add]


def _node(name: str):
    def node(state: AgentState) -> dict:
        with _LOCK:
            b = RUNTIME[state["runtime_key"]]
        update = run_stage(b, name)
        return {**update, "stages_completed": [name]}

    node.__name__ = name
    return node


def _after_initialise(state: AgentState) -> str:
    return "refused" if state.get("refused") else "in scope"


def build_agent_graph():
    if not langgraph_available():
        raise LangGraphNotInstalled()
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import RetryPolicy

    from ..llm import LLMError

    def transient(exc: BaseException) -> bool:
        # a model API that is rate limited or briefly unavailable; nothing else is retried
        return isinstance(exc, LLMError) and exc.status in (429, 503)

    g = StateGraph(AgentState)
    names = [n for n, _ in AGENT_STAGES]
    for n in names:
        g.add_node(n, _node(n), retry_policy=RetryPolicy(max_attempts=3, retry_on=transient))
    g.add_edge(START, names[0])
    g.add_conditional_edges(names[0], _after_initialise, {"refused": END, "in scope": names[1]})
    for a, b in zip(names[1:], names[2:]):
        g.add_edge(a, b)
    g.add_edge(names[-1], END)
    return g.compile()


def compiled():
    global _COMPILED
    if _COMPILED is None:
        _COMPILED = build_agent_graph()
    return _COMPILED


def run_agents(run, message: str) -> dict:
    """Run the agent stages for an already-built Run; returns what the legacy orchestrator returned."""
    key = f"agents:{uuid.uuid4().hex}"
    b = Bundle(run=run, message=message)
    with _LOCK:
        RUNTIME[key] = b
    try:
        compiled().invoke({"runtime_key": key, "stages_completed": []},
                          config={"recursion_limit": 50, "run_name": "creditguard.agents",
                                  "tags": ["creditguard", "agents"],
                                  "metadata": {"case_id": run.ctx.case_id}})
        return b.out
    finally:
        drop_bundle(key)
