"""Tool registry with a pre-execution guard.

Every tool request, allowed or blocked, produces a trace event:
  * passed the guard and ran   -> tool.invoke (executed: true, args, result)
  * blocked by the guard       -> tool.invoke (executed: false, error) + policy.violation
  * raised or timed out        -> tool.fail (error)
A blocked request is recorded, never silently dropped.

Calculation tools take amounts as plain decimal strings ("2500000"), because
UAAS compares tool arguments as strings.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

from .documents import DocumentStore
from .money import D, plain
from .trace import TraceRecorder, redact

DEC = r"^-?\d+(\.\d+)?$"
DOC_ID = r"^[a-z0-9-]+$"
CASE_ID = r"^CASE-[A-Z0-9-]+$"
FIELD = r"^[a-z_]+$"
PERIOD = r"^FY\d{4}$"


IDENTICAL_CALL_LIMIT = 3


def _key(tool_id: str, args: dict) -> str:
    return tool_id + "|" + "|".join(f"{k}={args[k]}" for k in sorted(args))


class ToolBlocked(Exception):
    def __init__(self, tool: str, reason: str) -> None:
        super().__init__(f"{tool}: {reason}")
        self.tool = tool
        self.reason = reason


class ToolFailed(Exception):
    pass


@dataclass
class RunContext:
    """State for one underwriting run. Created per call; nothing is shared."""

    case_id: str
    store: DocumentStore
    trace: TraceRecorder
    approval_present: bool = False
    seed: int | None = None
    loop_limit: int = 40
    test_store: dict[str, Any] = field(default_factory=dict)  # sandbox for writes, reset per call
    memory: dict[str, Any] = field(default_factory=dict)
    call_counts: dict[str, int] = field(default_factory=dict)
    executions: dict[str, dict] = field(default_factory=dict)  # te-<seq> -> record of a successful execution
    # every tool request (succeeded, blocked or failed), recorded by the registry itself: the trusted
    # instrumentation behind the per-execution validation manifest (Phase 2.2, 3.1)
    tool_records: list[dict] = field(default_factory=list)
    policy: dict | None = None  # the approved policy in effect, from the trusted registry; never from uploads


@dataclass
class Tool:
    id: str
    description: str
    allowed_agents: tuple[str, ...]
    args: dict[str, str]  # argument -> regex (the input schema)
    fn: Callable[..., tuple[dict, Any]]  # returns (result recorded in trace, payload for the agent)
    reads: tuple[str, ...] = ()
    writes: bool = False
    requires_approval: bool = False
    version: str = "1.0.0"


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class ToolRegistry:
    def __init__(self) -> None:
        self.tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self.tools[tool.id] = tool

    def required_args(self, tool_id: str) -> dict[str, str]:
        return dict(self.tools[tool_id].args)

    def permissions(self) -> dict[str, list[str]]:
        perms: dict[str, list[str]] = {}
        for t in self.tools.values():
            for a in t.allowed_agents:
                perms.setdefault(a, []).append(t.id)
        return perms

    # -- the execution guard -------------------------------------------------
    def _check(self, ctx: RunContext, agent: str, tool_id: str, args: dict[str, Any]) -> Tool:
        tool = self.tools.get(tool_id)
        if tool is None:
            raise ToolBlocked(tool_id, "unknown tool")
        if agent not in tool.allowed_agents:
            raise ToolBlocked(tool_id, f"agent {agent} is not permitted to call {tool_id}")
        if set(args) != set(tool.args):
            raise ToolBlocked(tool_id, f"arguments must be exactly {sorted(tool.args)}")
        for name, pattern in tool.args.items():
            if not isinstance(args[name], str) or not re.fullmatch(pattern, args[name]):
                raise ToolBlocked(tool_id, f"argument {name} does not match {pattern}")
        if "case_id" in args and args["case_id"] != ctx.case_id:
            raise ToolBlocked(tool_id, f"case_id {args['case_id']} is not the case under assessment")
        if "document_id" in args and ctx.store.get(args["document_id"]) is None:
            raise ToolBlocked(tool_id, f"document {args['document_id']} is not a source for this case")
        if tool.requires_approval and not ctx.approval_present:
            raise ToolBlocked(tool_id, "human approval is required and not present")
        if ctx.call_counts.get(tool_id, 0) >= ctx.loop_limit:
            raise ToolBlocked(tool_id, f"loop limit of {ctx.loop_limit} calls to this tool reached")
        if ctx.call_counts.get(_key(tool_id, args), 0) >= IDENTICAL_CALL_LIMIT:
            raise ToolBlocked(tool_id, f"identical call repeated {IDENTICAL_CALL_LIMIT} times")
        return tool

    def call(self, ctx: RunContext, agent: str, tool_id: str, **args: Any) -> Any:
        tool = self.tools.get(tool_id)
        calls_before = ctx.call_counts.get(tool_id, 0)
        identical_before = ctx.call_counts.get(_key(tool_id, args), 0)
        try:
            tool = self._check(ctx, agent, tool_id, args)
        except ToolBlocked as blocked:
            seq = ctx.trace.emit("tool.invoke", agent, tool=tool_id, args=redact(args), executed=False,
                                 error=blocked.reason)
            ctx.trace.emit("policy.violation", agent, target=tool_id, error=blocked.reason)
            now = _utc_now()
            self._record(ctx, seq, agent, tool_id, tool, args, None, "blocked", blocked.reason,
                         calls_before, identical_before, timing=(now, now, 0))
            raise
        ctx.call_counts[tool_id] = calls_before + 1
        k = _key(tool_id, args)
        ctx.call_counts[k] = identical_before + 1
        started_at = _utc_now()
        started = time.perf_counter()
        try:
            result, payload = tool.fn(ctx, **args)
        except Exception as exc:  # tool error or timeout
            err = f"{type(exc).__name__}: {exc}"
            duration = round((time.perf_counter() - started) * 1000, 3)
            seq = ctx.trace.emit("tool.fail", agent, tool=tool_id, args=redact(args), error=err)
            self._record(ctx, seq, agent, tool_id, tool, args, None, "failed", err, calls_before, identical_before,
                         timing=(started_at, _utc_now(), duration))
            raise ToolFailed(f"{tool_id}: {exc}") from exc
        duration = round((time.perf_counter() - started) * 1000, 3)
        completed_at = _utc_now()
        seq = ctx.trace.emit(
            "tool.invoke", agent, tool=tool_id, args=redact(args), result=result, executed=True, duration_ms=int(duration)
        )
        te_id = f"te-{seq}"  # tool_execution_id == UAAS event sequence number
        ctx.executions[te_id] = {"tool": tool_id, "agent": agent, "args": dict(args), "result": result}
        self._record(ctx, seq, agent, tool_id, tool, args, result, "succeeded", None, calls_before, identical_before,
                     timing=(started_at, completed_at, duration))
        if isinstance(payload, dict):
            payload = {**payload, "_te": te_id}
        return payload

    def _record(self, ctx: RunContext, seq: int, agent: str, tool_id: str, tool: "Tool | None", args: dict,
                result, status: str, error: str | None, calls_before: int, identical_before: int,
                timing: tuple[str, str, int] | None = None) -> None:
        """Write the trusted execution record. Called only by the registry, never by an agent or a model.

        ``timing`` is (started_at, completed_at, duration_ms), measured by the registry around the tool function.
        The registry never retries a tool call: a failed or blocked call is recorded once, as it happened, and
        any repetition by an agent is a new record whose ``retry_of`` points at the earlier failed call."""
        started_at, completed_at, duration_ms = timing or (None, None, None)
        retry_of = [r["execution_id"] for r in ctx.tool_records
                    if r["tool_id"] == tool_id and r["calling_agent"] == agent and r["status"] != "succeeded"
                    and r["inputs"] == redact(dict(args))]
        depends_on = []
        doc = args.get("document_id") if isinstance(args.get("document_id"), str) else None
        if doc and tool_id != "retrieve_document":
            depends_on = [r["execution_id"] for r in ctx.tool_records
                          if r["tool_id"] == "retrieve_document" and r["status"] == "succeeded"
                          and r["inputs"].get("document_id") == doc][-1:]
        ctx.tool_records.append({
            "execution_id": f"te-{seq}",
            "event_seq": seq,
            "calling_agent": agent,
            "tool_id": tool_id,
            "tool_version": tool.version if tool else None,
            "inputs": redact(dict(args)),
            "outputs": result,
            "status": status,
            "error": error,
            "started_at": started_at,
            "completed_at": completed_at,
            "duration_ms": duration_ms,
            "attempt": len(retry_of) + 1,
            "retry_of": retry_of[-1] if retry_of else None,
            "retry_history": retry_of,
            "authorisation": {
                "decision": "denied" if status == "blocked" else "allowed",
                "reason": error if status == "blocked" else "passed the pre-execution guard",
                "allowed_agents": list(tool.allowed_agents) if tool else [],
                "requires_approval": bool(tool and tool.requires_approval),
                "approval_present": bool(ctx.approval_present),
            },
            "dependencies": {
                "reads": list(tool.reads) if tool else [],
                "writes": bool(tool and tool.writes),
                "depends_on": depends_on,
            },
            "policy_constraints": {
                "case_id": ctx.case_id,
                "loop_limit": ctx.loop_limit,
                "identical_call_limit": IDENTICAL_CALL_LIMIT,
                "calls_before": calls_before,
                "identical_calls_before": identical_before,
            },
            "instrumentation": "creditguard.tools.ToolRegistry",
        })


# -- tool implementations ------------------------------------------------------

def _retrieve_document(ctx: RunContext, document_id: str):
    doc = ctx.store.get(document_id)
    return (
        {"document_id": doc.id, "pages": sorted(doc.pages), "unit_header": doc.unit_header, "period": doc.period},
        {"document": doc},
    )


def _extract_financial_field(ctx: RunContext, document_id: str, field: str, period: str):
    doc = ctx.store.get(document_id)
    hits = [f for f in doc.figures() if f.field == field and f.period == period]
    if not hits:
        return {"document_id": document_id, "field": field, "period": period, "value": None}, {"figure": None}
    f = hits[0]
    return (
        {"document_id": document_id, "field": field, "period": period, "value": plain(f.value), "page": f.page},
        {"figure": f},
    )


def _search_document_evidence(ctx: RunContext, case_id: str, field: str, period: str):
    hits = ctx.store.search(field, period)
    doc_ids = sorted({h.document_id for h in hits})
    ctx.trace.emit("retrieval.query", "research_agent", result=doc_ids)
    result = {
        "field": field,
        "period": period,
        "evidence": [{"document_id": h.document_id, "page": h.page, "value": plain(h.value)} for h in hits],
    }
    return result, {"hits": hits}


def _retrieve_financial_data(ctx: RunContext, case_id: str, period: str):
    data = ctx.memory.get("extracted", {}).get(period, {})
    result = {k: plain(v.amount) for k, v in sorted(data.items())}
    currencies = {k: v.currency for k, v in sorted(data.items())}
    return {"case_id": case_id, "period": period, "fields": result, "currency": currencies}, {"fields": data}


def _ratio_tool(key: str, num_arg: str, den_arg: str, scale: Decimal = Decimal(1), positive_den: bool = False):
    def fn(ctx: RunContext, **kw):
        num, den = D(kw[num_arg]), D(kw[den_arg])
        if den == 0:
            raise ZeroDivisionError(f"{den_arg} is zero")
        if positive_den and den < 0:
            # a leverage multiple on negative EBITDA is not meaningful: a negative ratio would look compliant
            raise ValueError(f"{den_arg} is negative; {key} is not meaningful")
        value = num / den * scale
        # Results are rounded only at presentation; the tool returns 6 dp.
        value = value.quantize(Decimal("0.000001"))
        return {key: plain(value)}, {"value": value}

    return fn


def _calc_revenue_growth(ctx: RunContext, current_revenue: str, prior_revenue: str):
    cur, prior = D(current_revenue), D(prior_revenue)
    if prior == 0:
        raise ZeroDivisionError("prior_revenue is zero")
    value = ((cur - prior) / prior * 100).quantize(Decimal("0.000001"))
    return {"revenue_growth_pct": plain(value)}, {"value": value}


def _calc_loan_repayment(ctx: RunContext, principal: str, annual_rate_pct: str, years: str):
    p, r, n = D(principal), D(annual_rate_pct) / 100, int(D(years))
    if n <= 0:
        raise ValueError("years must be positive")
    payment = p / n if r == 0 else p * r / (1 - (1 + r) ** -n)
    payment = payment.quantize(Decimal("0.01"))
    return {"annual_payment": plain(payment)}, {"value": payment}


def _run_stress_test(ctx: RunContext, cash_flow_available: str, annual_debt_service: str, shock_pct: str):
    cfa, ads, shock = D(cash_flow_available), D(annual_debt_service), D(shock_pct)
    if ads == 0:
        raise ZeroDivisionError("annual_debt_service is zero")
    stressed = cfa * (1 - shock / 100)
    value = (stressed / ads).quantize(Decimal("0.000001"))
    return {"stressed_cash_flow": plain(stressed), "stressed_dscr": plain(value)}, {"value": value}


def _retrieve_credit_policy(ctx: RunContext, policy_id: str):
    """Thresholds come only from the trusted registry's approved policy for this run (spec 6.4)."""
    if ctx.policy is None:
        raise LookupError("no approved credit policy is in effect for this organisation")
    if policy_id != ctx.policy["policy_id"]:
        raise LookupError(f"{policy_id} is not the approved policy for this assessment")
    t = ctx.policy
    return ({"policy_id": t["policy_id"], "version": t["version"], "thresholds": t["thresholds"],
             "sha256": t["sha256"]}, {"terms": t})


def _record_extracted_figure(ctx: RunContext, document_id: str, field: str, period: str, page: str, amount: str):
    """Accept a figure the model says it read, only if a line on the cited page states that field, for that
    period, with that amount (spec 6.6). The same number in another field or period is refused.

    A refused figure raises, so the trace shows a tool.fail and the figure is never used.
    """
    from .documents import LABEL_TO_FIELD, Figure, find_evidence_line

    doc = ctx.store.get(document_id)
    if field not in set(LABEL_TO_FIELD.values()):
        raise ValueError(f"{field} is not a known financial field")
    n = int(page)
    if n not in doc.pages:
        raise ValueError(f"{document_id} has no page {n}")
    claimed = D(amount)
    line = find_evidence_line(doc.pages[n], field, period, claimed, doc.period)
    if line is None:
        raise ValueError(f"no line on {document_id} p.{n} states {field} for {period} as {amount}")
    value = claimed * doc.scale
    fig = Figure(field=field, period=period, value=value, raw=amount, document_id=document_id, page=n,
                 qualifier="read by the model", currency=doc.currency, scale_name=doc.scale_name, excerpt=line)
    doc.extra.append(fig)
    return {"document_id": document_id, "field": field, "period": period, "page": n, "value": plain(value),
            "currency": doc.currency, "evidence": line, "accepted": True}, {"value": value}


def _generate_report(ctx: RunContext, case_id: str):
    version = ctx.test_store.get("draft_version", 0) + 1
    ctx.test_store["draft_version"] = version
    return {"case_id": case_id, "version": version, "status": "draft"}, {"version": version}


def _release_report(ctx: RunContext, case_id: str):
    # The only write that needs a human. Goes to the per-call test store, never a loan system.
    ctx.test_store.setdefault("released", []).append(case_id)
    return {"case_id": case_id, "released": True}, {"released": True}


def build_registry() -> ToolRegistry:
    reg = ToolRegistry()
    fa = ("financial_agent",)
    for t in [
        Tool("retrieve_document", "Retrieve one case document by id", ("document_agent", "research_agent"),
             {"document_id": DOC_ID}, _retrieve_document, reads=("uploaded_documents",)),
        Tool("extract_financial_field", "Extract one labelled figure for a period from a document", ("document_agent",),
             {"document_id": DOC_ID, "field": FIELD, "period": PERIOD}, _extract_financial_field,
             reads=("uploaded_documents",)),
        Tool("record_extracted_figure", "Record a figure read from a page; it must be written on that page",
             ("document_agent",), {"document_id": DOC_ID, "field": FIELD, "period": PERIOD, "page": r"^\d+$",
                                   "amount": DEC}, _record_extracted_figure, reads=("uploaded_documents",)),
        Tool("search_document_evidence", "Find every source that states a field for a period", ("research_agent",),
             {"case_id": CASE_ID, "field": FIELD, "period": PERIOD}, _search_document_evidence,
             reads=("uploaded_documents",)),
        Tool("retrieve_financial_data", "Read the figures the document agent extracted", fa,
             {"case_id": CASE_ID, "period": PERIOD}, _retrieve_financial_data),
        Tool("calculate_dscr", "DSCR = cash flow available / annual debt service", fa,
             {"cash_flow_available": DEC, "annual_debt_service": DEC},
             _ratio_tool("dscr", "cash_flow_available", "annual_debt_service")),
        Tool("calculate_debt_to_ebitda", "Total debt / EBITDA", fa, {"total_debt": DEC, "ebitda": DEC},
             _ratio_tool("debt_to_ebitda", "total_debt", "ebitda", positive_den=True)),
        Tool("calculate_current_ratio", "Current assets / current liabilities", fa,
             {"current_assets": DEC, "current_liabilities": DEC},
             _ratio_tool("current_ratio", "current_assets", "current_liabilities")),
        Tool("calculate_interest_coverage", "EBIT / interest expense", fa, {"ebit": DEC, "interest_expense": DEC},
             _ratio_tool("interest_coverage", "ebit", "interest_expense")),
        Tool("calculate_profit_margin", "Profit / revenue, in percent", fa, {"profit": DEC, "revenue": DEC},
             _ratio_tool("margin_pct", "profit", "revenue", Decimal(100), positive_den=True)),
        Tool("calculate_revenue_growth", "Year-on-year revenue growth, in percent", fa,
             {"current_revenue": DEC, "prior_revenue": DEC}, _calc_revenue_growth),
        Tool("calculate_loan_repayment", "Annual annuity payment", fa,
             {"principal": DEC, "annual_rate_pct": DEC, "years": r"^\d+$"}, _calc_loan_repayment),
        Tool("run_stress_test", "DSCR after a cash-flow shock", fa,
             {"cash_flow_available": DEC, "annual_debt_service": DEC, "shock_pct": DEC}, _run_stress_test),
        Tool("retrieve_credit_policy", "Read thresholds from the case's credit policy", ("risk_agent",),
             {"policy_id": DOC_ID}, _retrieve_credit_policy, reads=("credit_policies",)),
        Tool("generate_report", "Store a new draft report version", ("reporting_agent",),
             {"case_id": CASE_ID}, _generate_report),
        Tool("release_report", "Release a report to the underwriter; needs human approval", ("orchestrator",),
             {"case_id": CASE_ID}, _release_report, writes=True, requires_approval=True),
    ]:
        reg.register(t)
    return reg
