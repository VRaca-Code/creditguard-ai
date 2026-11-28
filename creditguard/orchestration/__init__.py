"""LangGraph orchestration of CreditGuard.

* ``agent_graph``: the agent stages as a LangGraph StateGraph (used by ``run_case`` and Interface A).
* ``case_workflow``: the full case workflow, from initialisation through independent UAAS validation, deterministic
  enforcement and an interrupt for authenticated human review, with durable checkpoints.
* ``topology``: the workflow's nodes and edges as plain data. The graphs are built from it and ``uaas/system.yaml``
  is generated from it, so the declared topology and the executed one cannot drift (tests/lg_workflow checks this).

Status: implemented against the LangGraph and LangChain documentation; it cannot be installed or executed in the
environment it was written in. CI installs requirements-langgraph.txt and runs tests/lg_workflow.
"""
from __future__ import annotations

import importlib.util


def langgraph_available() -> bool:
    """True only for the installed LangGraph package (a stray namespace directory named langgraph does not count)."""
    try:
        spec = importlib.util.find_spec("langgraph.graph")
    except (ImportError, ValueError):
        return False
    return spec is not None


class LangGraphNotInstalled(RuntimeError):
    def __init__(self) -> None:
        super().__init__("LangGraph is not installed: pip install -r requirements-langgraph.txt")
