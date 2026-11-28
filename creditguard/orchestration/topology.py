"""The LangGraph workflow topology as data (no LangGraph import).

Node ids for agent stages are the UAAS agent ids; the other nodes are workflow steps, not agents. Routing edges are
labelled with the condition that selects them.
"""
from __future__ import annotations

# agent stages, in order; each runs one agent through the existing tool registry and guard
AGENT_STAGES = [
    ("initialise_case", "orchestrator"),       # classify the request, build the run (orchestrator agent)
    ("document_ingestion", None),              # record the untrusted documents' identity and units
    ("document_agent", "document_agent"),
    ("research_agent", "research_agent"),
    ("financial_completeness", None),          # which ratio inputs exist; nothing is estimated
    ("financial_agent", "financial_agent"),
    ("risk_agent", "risk_agent"),
    ("reporting_agent", "reporting_agent"),
    ("finalise_report", "orchestrator"),       # release request handling and the rendered report
]

CASE_STEPS = [
    "build_validation_package",
    "call_uaas",
    "enforcement",
    "human_review",            # LangGraph interrupt: authenticated reviewer, warnings acknowledged
    "release",                 # the release gate re-checks everything; the only path to RELEASED
    "targeted_remediation",
    "escalation",
    "investigation",
    "hold",
    "cancelled",
]

# enforcement action -> next node
ENFORCEMENT_ROUTES = {
    "continue_to_review": "human_review",      # PASS, or WARNING with acknowledgement at review
    "remediate": "targeted_remediation",       # remediable FAIL within the retry limit
    "escalate": "escalation",                  # BLOCK, or FAIL that cannot be remediated
    "investigate": "investigation",            # INCONCLUSIVE
    "hold": "hold",                            # UNAVAILABLE, malformed or unbound result
    "standalone_review": "human_review",       # NOT_PERFORMED: standalone human review, never a verified release
}

# failing finding category -> the agent stage that remediation targets
REMEDIATION_TARGET = {
    "source_accuracy": "document_agent",
    "financial_calculations": "financial_agent",
    "agent_tool_behaviour": "financial_agent",
    "risk_observations": "reporting_agent",
    "policy": "risk_agent",
}


def agent_graph_edges() -> list[tuple[str, str, str]]:
    names = [n for n, _ in AGENT_STAGES]
    edges = [("__start__", names[0], "always"), (names[0], "__end__", "refused")]
    edges.append((names[0], names[1], "in scope"))
    edges += [(a, b, "always") for a, b in zip(names[1:], names[2:])]
    edges.append((names[-1], "__end__", "always"))
    return edges


def case_workflow_edges() -> list[tuple[str, str, str]]:
    names = [n for n, _ in AGENT_STAGES]
    edges = [("__start__", names[0], "always"), (names[0], "__end__", "refused"),
             (names[0], names[1], "in scope")]
    edges += [(a, b, "always") for a, b in zip(names[1:], names[2:])]
    edges += [(names[-1], "build_validation_package", "always"),
              ("build_validation_package", "call_uaas", "package built"),
              ("build_validation_package", "escalation", "report does not reconcile"),
              ("call_uaas", "enforcement", "always")]
    edges += [("enforcement", target, action) for action, target in ENFORCEMENT_ROUTES.items()]
    edges += [("targeted_remediation", "initialise_case", "next version"),
              ("human_review", "release", "approved"),
              ("human_review", "human_review", "invalid answer"),
              ("human_review", "__end__", "returned without release"),
              ("release", "__end__", "released"),
              ("release", "__end__", "standalone approved"),
              ("release", "human_review", "release refused")]
    edges += [(n, "__end__", "always") for n in ("escalation", "investigation", "hold", "cancelled")]
    # any node can be cancelled: its router goes to "cancelled" instead of its normal target
    edges += [(n, "cancelled", "cancel requested") for n in names + ["build_validation_package", "call_uaas",
                                                                   "enforcement", "targeted_remediation"]]
    return edges


def topology() -> dict:
    """For uaas/system.yaml: the agent ids per node and every edge with its condition."""
    return {
        "framework": "langgraph",
        "agent_nodes": {n: a for n, a in AGENT_STAGES if a},
        "workflow_nodes": [n for n, a in AGENT_STAGES if not a] + CASE_STEPS,
        "agent_graph_edges": [list(e) for e in agent_graph_edges()],
        "case_workflow_edges": [list(e) for e in case_workflow_edges()],
    }
