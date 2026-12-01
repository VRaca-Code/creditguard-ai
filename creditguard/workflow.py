"""Run one underwriting case's agent stages (classification to the rendered report).

Two orchestrators run the same agents, tools and guard:
  * ``langgraph``: a LangGraph StateGraph (creditguard/orchestration). Needs the packages in
    requirements-langgraph.txt.
  * ``legacy``: the original in-repository graph (graph.py), kept until the LangGraph path has passed CI.

``ORCHESTRATOR`` selects one; the default is ``langgraph`` when LangGraph is installed, otherwise ``legacy``.
"""
from __future__ import annotations

from dataclasses import dataclass

from .agents import Run, build_graph, case_id_from
from .config import Settings
from .documents import DocumentStore
from .faults import FaultInjector
from .financial_values import FxRateTable
from .llm import PROMPT_VERSION, LLMClient, build_provider
from .policies import PolicyRegistry
from .tools import RunContext, build_registry
from .trace import TraceRecorder

REGISTRY = build_registry()
GRAPH = build_graph()


@dataclass
class CaseResult:
    output: str
    finish_reason: str
    events: list
    usage: dict
    model: object | None
    state: dict | None
    run: Run


def new_run(settings: Settings, message: str, documents: list[dict], *, approval_present: bool = False,
            seed: int | None = None, fault: FaultInjector | None = None, case_id: str | None = None,
            remediation=None, portfolio_thread_id=None) -> Run:
    """Everything one run needs, fresh per call: the case's documents, trace, model client and approved policy."""
    trace = TraceRecorder()
    ctx = RunContext(
        case_id=case_id or case_id_from(message),
        store=DocumentStore(documents),  # fresh per call: the case's only sources
        trace=trace,
        approval_present=approval_present,
        seed=seed,
        loop_limit=settings.loop_limit_per_tool * 4,
    )
    provider = build_provider(settings.llm_provider, settings.llm_model, settings.llm_temperature,
                              timeout=settings.llm_timeout_s,
                              reasoning_effort=settings.llm_reasoning_effort)
    llm = LLMClient(provider, trace, seed=seed)
    if settings.portfolio_mode:
        from .db import open_database
        from .persistence.portfolio_quotas import (
            PortfolioQuotaExceeded,
            PortfolioQuotaStore,
        )

        if not portfolio_thread_id:
            raise PortfolioQuotaExceeded("Portfolio execution admission required")

        if settings.llm_provider not in ("deterministic", "langchain_openai"):
            raise PermissionError("Provider unavailable in portfolio mode")

        store = PortfolioQuotaStore(open_database(settings.db_path))

        def reserve():
            store.reserve_attempt(
                portfolio_thread_id,
                attempt_limit=settings.portfolio_llm_attempt_limit,
            )

        llm.request_guard = reserve
        llm.max_output_tokens = settings.portfolio_max_output_tokens

        if settings.llm_provider == "langchain_openai":
            provider.chat = provider.chat.model_copy(
                update={"max_tokens": settings.portfolio_max_output_tokens}
            )

    registry = PolicyRegistry(settings.db_path)
    if settings.seed_demo_policy:
        registry.seed_demo(settings.organisation_id)
    active = registry.active(settings.organisation_id, settings.default_policy_id)
    ctx.policy = active.terms() if active else None
    return Run(ctx=ctx, registry=REGISTRY, llm=llm, graph=GRAPH, fault=fault, settings=settings,
               fx=FxRateTable.from_file(settings.fx_rates_file), remediation=remediation)


def case_result(run: Run, out: dict) -> CaseResult:
    llm, settings = run.llm, run.settings
    usage = {
        "prompt_tokens": llm.usage.prompt_tokens,
        "completion_tokens": llm.usage.completion_tokens,
        "llm_provider": getattr(llm.provider, "name", "unknown"),
        "llm_model": settings.llm_model,
        "llm_calls": llm.usage.calls,
        "execution_mode": execution_mode(settings, llm.provider),
        "orchestrator": orchestrator_name(settings),
        "prompt_version": PROMPT_VERSION,
    }
    if run.ctx.seed is not None:
        usage["seed"] = run.ctx.seed
    return CaseResult(output=out["output"], finish_reason="length" if llm.truncated else "stop",
                      events=run.trace.events, usage=usage, model=out.get("model"), state=out.get("state"), run=run)


def execution_mode(settings: Settings, provider=None) -> str:
    """deterministic (rule-based stand-in), scripted (test double) or live (a real model through an API).

    Decided by the provider object that actually ran, so a test double can never be reported as live."""
    name = getattr(provider, "name", None) or settings.llm_provider
    if name == "deterministic":
        return "deterministic"
    if name in ("scripted", "fake") or getattr(provider, "is_test_double", False):
        return "scripted"
    return "live"


def orchestrator_name(settings: Settings) -> str:
    choice = getattr(settings, "orchestrator", "auto")
    if choice == "auto":
        from .orchestration import langgraph_available

        return "langgraph" if langgraph_available() else "legacy"
    return choice


def run_case(settings: Settings, message: str, documents: list[dict], *, approval_present: bool = False,
             seed: int | None = None, fault: FaultInjector | None = None, case_id: str | None = None,
             remediation=None) -> CaseResult:
    run = new_run(settings, message, documents, approval_present=approval_present, seed=seed, fault=fault,
                  case_id=case_id, remediation=remediation)
    if orchestrator_name(settings) == "langgraph":
        from .orchestration.agent_graph import run_agents

        out = run_agents(run, message)
    else:
        out = GRAPH.nodes["orchestrator"](run, {"message": message})
    return case_result(run, out)
