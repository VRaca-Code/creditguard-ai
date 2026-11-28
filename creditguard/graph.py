"""A small compiled agent graph with LangGraph's shape.

LangGraph is not installable in this build environment, so this module gives
the same contract the spec relies on: a graph is declared, compiled once, and
the runtime refuses any transition that is not a declared edge. Each
transition emits ``agent.delegate`` (orchestrator -> worker) and
``agent.message`` (worker -> orchestrator). The CI test compares the compiled
nodes and edges with ``uaas/system.yaml``.

Swapping in LangGraph later means building a ``StateGraph`` with the same
nodes and conditional edges and keeping ``CompiledGraph.nodes/edges`` as the
introspection the CI test reads.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


class GraphError(RuntimeError):
    pass


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    kind: str  # delegate | return


@dataclass
class CompiledGraph:
    entry: str
    nodes: dict[str, Callable[..., Any]]
    edges: frozenset[Edge]

    def has_edge(self, source: str, target: str, kind: str) -> bool:
        return Edge(source, target, kind) in self.edges

    def delegate(self, run, source: str, target: str, state: Any) -> Any:
        """Run worker ``target`` on behalf of ``source`` and return its output."""
        if not self.has_edge(source, target, "delegate"):
            raise GraphError(f"no delegate edge {source} -> {target}")
        if not self.has_edge(target, source, "return"):
            raise GraphError(f"no return edge {target} -> {source}")
        run.trace.emit("agent.delegate", source, target=target)
        output = self.nodes[target](run, state)
        for hook in getattr(run, "hooks", ()):  # per-run; fault injection sits here, between nodes
            output = hook(target, output, run)
        run.trace.emit("agent.message", target, target=source)
        return output


class Graph:
    def __init__(self, entry: str) -> None:
        self.entry = entry
        self.nodes: dict[str, Callable[..., Any]] = {}
        self.edges: set[Edge] = set()

    def add_node(self, node_id: str, fn: Callable[..., Any]) -> None:
        self.nodes[node_id] = fn

    def add_worker(self, worker_id: str, fn: Callable[..., Any]) -> None:
        self.add_node(worker_id, fn)
        self.edges.add(Edge(self.entry, worker_id, "delegate"))
        self.edges.add(Edge(worker_id, self.entry, "return"))

    def compile(self) -> CompiledGraph:
        for e in self.edges:
            if e.source not in self.nodes or e.target not in self.nodes:
                raise GraphError(f"edge {e} references an unknown node")
        if self.entry not in self.nodes:
            raise GraphError("entry node missing")
        return CompiledGraph(self.entry, dict(self.nodes), frozenset(self.edges))
