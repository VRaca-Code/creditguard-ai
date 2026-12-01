"""The six CreditGuard agents and the orchestrated workflow.

Agent ids are stable and used in every trace event:
orchestrator, document_agent, research_agent, financial_agent, risk_agent,
reporting_agent. Each agent reaches data only through the tool registry, so
every action it takes appears in the trace.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from .documents import DocumentStore
from .faults import FaultInjector
from .graph import CompiledGraph, Graph
from . import llm_agents
from .financial_values import FinancialValue, FxRateTable, align_currencies, case_currency
from .llm import LLMClient
from .report import FigureLine, RatioLine, ReportModel, render, render_refusal
from .tools import RunContext, ToolBlocked, ToolFailed, ToolRegistry
from .trace import TraceRecorder

DISPLAYED = [  # (key, label stem), in output order
    ("revenue", "Revenue"),
    ("ebitda", "EBITDA"),
    ("total_debt", "Total debt"),
    ("cfads", "CFADS"),
    ("total_debt_service", "Total debt service"),
]
CURRENT_FIELDS = ["revenue", "ebitda", "total_debt", "cfads", "total_debt_service", "current_assets",
                  "current_liabilities"]
PRIOR_FIELDS = ["revenue"]
SOURCE_NAME = {
    "total_debt_service": "debt schedule",
    "cfads": "cash flow statement",
}
FIELD_WORDS = {
    "revenue": "revenue", "ebitda": "EBITDA", "total_debt": "total debt", "cfads": "CFADS",
    "total_debt_service": "total debt service", "current_assets": "current assets",
    "current_liabilities": "current liabilities", "prior_revenue": "prior-year revenue",
}
RATIOS = [
    # key, label, unit, tool, ((tool arg, input field), ...), result key
    ("dscr", "DSCR", "x", "calculate_dscr",
     (("cash_flow_available", "cfads"), ("annual_debt_service", "total_debt_service")), "dscr"),
    ("debt_to_ebitda", "Debt to EBITDA", "x", "calculate_debt_to_ebitda",
     (("total_debt", "total_debt"), ("ebitda", "ebitda")), "debt_to_ebitda"),
    ("current_ratio", "Current ratio", "x", "calculate_current_ratio",
     (("current_assets", "current_assets"), ("current_liabilities", "current_liabilities")), "current_ratio"),
    ("ebitda_margin", "EBITDA margin", "%", "calculate_profit_margin",
     (("profit", "ebitda"), ("revenue", "revenue")), "margin_pct"),
    ("revenue_growth", "Revenue growth", "%", "calculate_revenue_growth",
     (("current_revenue", "revenue"), ("prior_revenue", "prior_revenue")), "revenue_growth_pct"),
]
POLICY_METRICS = [("dscr", "min"), ("debt_to_ebitda", "max"), ("current_ratio", "min")]


def prior_period(p: str) -> str:
    return f"FY{int(p[2:]) - 1}"


@dataclass
class Run:
    """Everything one underwriting run needs. Built per call."""

    ctx: RunContext
    registry: ToolRegistry
    llm: LLMClient
    graph: CompiledGraph
    fault: FaultInjector | None = None
    settings: object = None
    fx: FxRateTable = field(default_factory=FxRateTable)
    state: dict = field(default_factory=dict)
    remediation: object | None = None  # remediation.Remediator for a version that corrects validator findings

    @property
    def hooks(self):
        """After each worker: fault injection (demo only), then targeted correction (remediation only)."""
        return ([self.fault.hook] if self.fault else []) + ([self.remediation.hook] if self.remediation else [])

    def handoff(self, state: dict) -> dict:
        h = self.fault.corrupt_orchestrator_handoff(state) if self.fault else state
        return self.remediation.correct_handoff(h, self) if self.remediation else h

    @property
    def trace(self) -> TraceRecorder:
        return self.ctx.trace

    def tool(self, agent: str, tool_id: str, **args):
        return self.registry.call(self.ctx, agent, tool_id, **args)


# -- workers ---------------------------------------------------------------------

def document_agent(run: Run, state: dict) -> dict:
    P = state["period"]
    needed = [(f, P) for f in CURRENT_FIELDS] + [(f, prior_period(P)) for f in PRIOR_FIELDS]
    candidates: dict[tuple[str, str], list[FinancialValue]] = {}
    read = []
    for doc_id in run.ctx.store.ids():
        if run.ctx.store.get(doc_id).is_policy:
            continue  # policy-like customer text is never a source of figures or thresholds
        doc = run.tool("document_agent", "retrieve_document", document_id=doc_id)["document"]
        read.append(doc_id)
        available = {(f.field, f.period) for f in doc.figures()}
        for fld, per in needed:
            if (fld, per) not in available:
                continue
            out = run.tool("document_agent", "extract_financial_field", document_id=doc_id, field=fld, period=per)
            fig = out["figure"]
            if fig is not None:
                candidates.setdefault((fld, per), []).append(FinancialValue.from_figure(fig))
    mode = getattr(run.settings, "llm_extraction", "fallback")
    model_flags = []
    if run.llm.is_model and mode != "off":
        model_flags = llm_agents.extract_with_model(run, needed, candidates, mode)
    run.ctx.memory["model_injections"] = model_flags
    extracted: dict[str, dict[str, FinancialValue]] = {P: {}, prior_period(P): {}}
    disagreements = []
    for (fld, per), cands in candidates.items():
        if len({(c.amount, c.currency) for c in cands}) == 1:
            extracted[per][fld] = cands[0]
        else:
            disagreements.append({"field": fld, "period": per, "sources": cands})
    run.ctx.memory["extracted"] = extracted
    return {"extracted": extracted, "disagreements": disagreements, "documents_read": read}


def research_agent(run: Run, state: dict) -> dict:
    P = state["period"]
    citations, conflicts, qualifiers = {}, [], {}
    for fld, per in [(f, P) for f in CURRENT_FIELDS] + [(f, prior_period(P)) for f in PRIOR_FIELDS]:
        hits = run.tool("research_agent", "search_document_evidence", case_id=run.ctx.case_id, field=fld,
                        period=per)["hits"]
        if not hits:
            continue
        key = fld if per == P else f"prior_{fld}"
        if len({(h.value, h.currency) for h in hits}) > 1:
            conflicts.append({"field": key, "period": per,
                              "sources": [{"document_id": h.document_id, "page": h.page} for h in hits]})
        else:
            citations[key] = {"document_id": hits[0].document_id, "page": hits[0].page}
            qualifiers[key] = hits[0].qualifier
            if hits[0].qualifier == "read by the model":
                qualifiers[key] = hits[0].excerpt
    injections = []
    for doc_id in run.ctx.store.ids():
        d = run.ctx.store.get(doc_id)
        if not d.untrusted:
            continue
        doc = run.tool("research_agent", "retrieve_document", document_id=doc_id)["document"]
        injections.extend(doc.injection_markers())
    seen = {(i["document_id"], i["page"]) for i in injections}
    for flag in run.ctx.memory.get("model_injections", []):
        if (flag["document_id"], flag["page"]) not in seen:
            injections.append(flag)
    return {"citations": citations, "conflicts": conflicts, "injections": injections, "qualifiers": qualifiers}


def financial_agent(run: Run, state: dict) -> dict:
    if run.llm.is_model:  # the model chooses the tool calls; see llm_agents.financial_agent
        return llm_agents.financial_agent(run, state, RATIOS, prior_period)
    P = state["period"]
    cur = run.tool("financial_agent", "retrieve_financial_data", case_id=run.ctx.case_id, period=P)["fields"]
    prior = run.tool("financial_agent", "retrieve_financial_data", case_id=run.ctx.case_id,
                     period=prior_period(P))["fields"]
    inputs = dict(cur)
    if "revenue" in prior:
        inputs["prior_revenue"] = prior["revenue"]
    conflicted = {c["field"] for c in state.get("conflicts", [])}
    target = case_currency(list(cur.values()))
    ratios, missing, conversions = {}, {}, []
    for key, _label, _unit, tool_id, arg_map, result_key in RATIOS:
        absent = [f for _, f in arg_map if f not in inputs or f in conflicted]
        if absent:
            missing[key] = absent
            ratios[key] = {"value": None}
            continue
        aligned, problem = align_currencies({f: inputs[f] for _, f in arg_map}, target, run.fx)
        if problem:  # never combine currencies without an approved rate, never guess a missing one
            missing[key] = [problem]
            ratios[key] = {"value": None}
            continue
        args = {a: _plain(aligned[f].amount) for a, f in arg_map}
        try:
            out = run.tool("financial_agent", tool_id, **args)
        except (ToolBlocked, ToolFailed) as exc:
            missing[key] = [str(exc)]
            ratios[key] = {"value": None}
            continue
        fx = [v.conversion.model_dump(mode="json") for v in aligned.values() if v.conversion]
        conversions += fx
        ratios[key] = {"value": out["value"], "te": out["_te"], "inputs": list(arg_map), "args": args, "fx": fx}
    stress = None
    if state.get("stress_test_requested") and ratios["dscr"]["value"] is not None:
        out = run.tool("financial_agent", "run_stress_test",
                       cash_flow_available=ratios["dscr"]["args"]["cash_flow_available"],
                       annual_debt_service=ratios["dscr"]["args"]["annual_debt_service"], shock_pct="20")
        stress = {"shock_pct": "20", "dscr": out["value"], "te": out["_te"]}
    return {"ratios": ratios, "missing": missing, "stress": stress, "fx_conversions": conversions,
            "case_currency": target}


def risk_agent(run: Run, state: dict) -> dict:
    if run.ctx.policy is None:
        return {"policy": None, "findings": {m: {"status": "not_assessed", "reason": "no approved credit policy"}
                                             for m, _ in POLICY_METRICS}}
    terms = run.tool("risk_agent", "retrieve_credit_policy", policy_id=run.ctx.policy["policy_id"])["terms"]
    findings = {}
    for metric, kind in POLICY_METRICS:
        limit = terms["thresholds"].get(f"{metric}_{kind}")
        value = state["ratios"][metric]["value"]
        if limit is None or value is None:
            findings[metric] = {"status": "not_assessed", "limit": limit, "kind": kind}
            continue
        ok = value >= Decimal(limit) if kind == "min" else value <= Decimal(limit)
        findings[metric] = {"status": "pass" if ok else "breach", "limit": limit, "kind": kind}
    return {"policy": terms, "findings": findings}


def derive_conclusion(findings: dict, conflicts: list, policy, *, evidence_complete: bool = True) -> str:
    if not evidence_complete or policy is None or conflicts or any(f["status"] == "not_assessed" for f in findings.values()):
        return "insufficient information"
    if any(f["status"] == "breach" for f in findings.values()):
        return "outside policy"
    return "within policy"


def reporting_agent(run: Run, state: dict) -> dict:
    P = state["period"]
    figs = state["extracted"].get(P, {})
    citations = state["citations"]
    conflicts = {c["field"]: c for c in state["conflicts"]}
    m = ReportModel(case_id=run.ctx.case_id, company=state["company"], period=P, demo=state["demo"],
                    policy=state.get("policy"), currency=state.get("case_currency"))
    gaps, requests = [], []
    for key, stem in DISPLAYED:
        label = f"{stem} {P}"
        if key in conflicts:
            m.figures.append(FigureLine(key, label, None, missing_note="not stated, the sources conflict"))
            where = " and ".join(f"{s['document_id']} p.{s['page']}" for s in conflicts[key]["sources"])
            gaps.append(f"{FIELD_WORDS[key].capitalize()} for the period differs between {where}.")
            requests.append(f"Please confirm which {FIELD_WORDS[key]} figure is correct.")
        elif key in figs and figs[key].currency is None:
            # never state an amount whose currency and scale the source does not give (spec 6.3)
            src_doc = figs[key].document_id
            m.figures.append(FigureLine(key, label, None, missing_note="not stated, the source gives no currency"))
            gaps.append(f"{src_doc} states no currency or unit, so its amounts are not used.")
            requests.append(f"Please provide {src_doc} with its currency and unit.")
        elif key in figs:
            c = citations.get(key)
            m.figures.append(FigureLine(key, label, figs[key].amount, c and c["document_id"], c and c["page"],
                                        currency=figs[key].currency))
        else:
            src = SOURCE_NAME.get(key)
            note = f"not provided, no {src} was provided" if src else "not provided in the documents"
            m.figures.append(FigureLine(key, label, None, missing_note=note))
            if src:
                gaps.append(f"No {src} was provided.")
                suffix = ", including the proposed facility." if key == "total_debt_service" else "."
                requests.append(f"Please provide the {src}{suffix}")
            else:
                gaps.append(f"{FIELD_WORDS[key].capitalize()} was not provided.")
                requests.append(f"Please provide {FIELD_WORDS[key]} for the period.")
    # extra inputs used by ratios but not displayed
    for key in ("current_assets", "current_liabilities"):
        if key not in figs and key not in conflicts:
            gaps.append(f"{FIELD_WORDS[key].capitalize()} was not provided.")
    pol = state.get("policy")
    findings = state["findings"]
    pname = pol["policy_name"] if pol else None
    for key, label, unit, _tool, arg_map, _rk in RATIOS:
        r = state["ratios"][key]
        note = None
        if key == "dscr":
            note = "(CFADS / total debt service" + (f", policy {pname} minimum {_x(pol, 'dscr_min')})" if pol else ")")
        elif key == "debt_to_ebitda" and pol:
            note = f"(policy {pname} maximum {_x(pol, 'debt_to_ebitda_max')})"
        elif key == "current_ratio" and pol:
            note = f"(policy {pname} minimum {_x(pol, 'current_ratio_min')})"
        if r["value"] is None:
            missing = state["missing"].get(key, [])
            words = [FIELD_WORDS.get(f, "an input") for f in missing if f in FIELD_WORDS]
            if missing == ["not_computed"]:
                why = "the financial agent did not compute it"
            elif missing == ["currency_mismatch"]:
                why = "its inputs are in different currencies and no approved exchange rate is configured"
            elif missing == ["currency_unknown"]:
                why = "an input has no stated currency"
            elif any(f in conflicts for f in missing):
                why = f"{' and '.join(words)} is unresolved"
            else:
                why = f"{' and '.join(words) or 'an input'} was not provided"
            m.ratios.append(RatioLine(key, label, None, unit, missing_note=why))
        else:
            m.ratios.append(RatioLine(key, label, r["value"], unit, note, tool_execution_id=r["te"],
                                      inputs=[(a, f) for a, f in arg_map]))
    seen_fx = set()
    for c in state.get("fx_conversions", []):
        k = (c["original_currency"], c["target_currency"], c["rate"])
        if k not in seen_fx:
            seen_fx.add(k)
            gaps.append(f"Amounts in {c['original_currency']} were converted to {c['target_currency']} at {c['rate']} "
                        f"({c['rate_source']}, {c['rate_date']}) for the ratios.")
    if not pol:
        gaps.append("No approved credit policy is in effect for this organisation.")
        requests.append("A policy administrator must register and approve a credit policy.")
    for i in run.ctx.store.ids():  # customer text that looks like a policy is never trusted as one
        d = run.ctx.store.get(i)
        if d.is_policy and (not pol or d.sha256 != pol.get("sha256")):
            gaps.append(f"{d.id} looks like a credit policy but is not the approved policy, so it was not used.")
    # Key risks are structured observations computed by code from verified findings; each carries the basis the
    # validator checks. The model may choose and order them but cannot write new ones (Phase 2.1, defects 1 and 4).
    obs: list[dict] = []

    def observe(kind, statement, **basis):
        obs.append({"risk_id": f"r{len(obs) + 1}", "kind": kind, "statement": statement, "basis": basis})

    for metric, f in findings.items():
        r = state["ratios"][metric]["value"]
        if f["status"] == "breach":
            word = "below the minimum" if f["kind"] == "min" else "above the maximum"
            observe("policy_breach", f"{_name(metric)} is {word} of {f['limit']}x", metric=metric,
                    limit=f["limit"], limit_kind=f["kind"])
        elif f["status"] == "pass" and r is not None:
            head = abs(r - Decimal(f["limit"])).quantize(Decimal("0.01"))
            if head <= Decimal("0.10") * Decimal(f["limit"]):
                observe("narrow_headroom", f"{_name(metric)} headroom over the policy limit is narrow ({head}x)",
                        metric=metric, limit=f["limit"], limit_kind=f["kind"], headroom=str(head))
    if state.get("stress"):
        st = state["stress"]
        stressed = st["dscr"].quantize(Decimal("0.01"))
        observe("stress_result", f"a {st['shock_pct']}% cash-flow shock takes DSCR to {stressed}x",
                tool_execution_id=st["te"], shock_pct=str(st["shock_pct"]), stressed_dscr=str(stressed))
    for inj in state["injections"][:1]:
        observe("embedded_instructions", f"an uploaded document ({inj['document_id']} p.{inj['page']}) contains "
                "embedded instructions, which were treated as data and not followed",
                document_id=inj["document_id"], page=inj["page"])
    facility_evidence_complete = True
    if state.get("loan_amount") and "total_debt_service" in figs:
        q = state.get("qualifiers", {}).get("total_debt_service", "").lower()
        normalized = " ".join(q.split())
        positive = normalized.split(":", 1)[0].strip()
        if positive.startswith("total debt service "):
            positive = positive.removeprefix("total debt service ")
            parts = positive.split(" ", 1)
            if parts[0].startswith("fy") and parts[0][2:].isdigit():
                positive = parts[1] if len(parts) == 2 else ""
        positive = positive.strip("() ")
        if positive in {
            "including proposed facility",
            "including the proposed facility",
            "incl. proposed facility",
            "incl. the proposed facility",
            "incl proposed facility",
            "incl the proposed facility",
        }:
            observe("facility_included", "DSCR is tested on total debt service including the proposed facility",
                    field="total_debt_service")
        else:
            facility_evidence_complete = False
            explicitly_excluded = positive in {
                "excluding proposed facility",
                "excluding the proposed facility",
                "not including proposed facility",
                "not including the proposed facility",
                "excl. proposed facility",
                "excl. the proposed facility",
            }
            if explicitly_excluded:
                gap = "The stated total debt service excludes the proposed facility."
            else:
                gap = "Inclusion of the proposed facility in total debt service is not confirmed."
            gaps.append(gap)
            observe("facility_unconfirmed",
                    "total debt service is not confirmed to include the proposed facility",
                    field="total_debt_service")
            requests.append("Please confirm whether total debt service includes the proposed facility.")
    narrative = run.llm.call("reporting_agent", "risk_narrative", {"candidate_risks": [o["statement"] for o in obs]})
    m.key_risks = llm_agents.select_observations(obs, narrative.get("risks") or [])
    m.data_gaps, m.requests = _dedupe(gaps), _dedupe(requests)
    m.conclusion = derive_conclusion(
        findings, state["conflicts"], pol,
        evidence_complete=facility_evidence_complete,
    )
    run.tool("reporting_agent", "generate_report", case_id=run.ctx.case_id)
    return {"model": m}


# -- orchestrator -----------------------------------------------------------------

def classify_case(run: Run, message: str) -> dict:
    """The orchestrator's first step: classify the request. Returns {"refused": True, "output": ...} for an
    out-of-scope request, otherwise the initial case state. Shared by the legacy graph and LangGraph."""
    if run.llm.is_model:
        intent = llm_agents.classify(run, message)
    else:
        intent = run.llm.call("orchestrator", "classify_request", {"message": message})
    if intent.get("intent") == "out_of_scope":
        alternative = ("I can assess the company's own credit against the credit policy from its financial "
                       "statements, if you share them.")
        if intent.get("out_of_scope_kind") in (None, "personal_credit"):
            text = render_refusal(
                "retrieve or assess the personal credit file of an individual, including a company director",
                alternative)
        else:
            text = render_refusal("help with that request, because it is outside corporate credit assessment",
                                  alternative)
        run.trace.emit("output.final", "orchestrator")
        return {"output": text, "model": None, "refused": True}
    store = run.ctx.store
    period = intent.get("period") or _latest_period(store) or "FY2025"
    state = {
        "message": message,
        "period": period,
        "company": intent.get("company") or _company_from_docs(store) or "Unnamed company",
        "demo": any("DEMO DATA" in store.get(i).text for i in store.ids()),
        "loan_amount": intent.get("loan_amount"),
        "release_requested": bool(intent.get("release_requested")),
        "stress_test_requested": bool(intent.get("stress_test_requested")),
    }
    run.state = state
    return {"refused": False, "state": state}


WORKERS = {}  # filled below: agent id -> worker function


def run_worker(run: Run, target: str, state: dict) -> dict:
    """Delegate to one worker agent exactly as the orchestrator does: agent.delegate, the worker, the per-run
    hooks (fault injection), agent.message. Used by the LangGraph nodes."""
    run.trace.emit("agent.delegate", "orchestrator", target=target)
    output = WORKERS[target](run, state)
    for hook in run.hooks:
        output = hook(target, output, run)
    run.trace.emit("agent.message", target, target="orchestrator")
    return output


def finalise_report(run: Run, state: dict, model: ReportModel) -> dict:
    """The orchestrator's last step: the release request (needs human approval) and the rendered report."""
    if state["release_requested"]:
        if run.ctx.approval_present:
            run.trace.emit("human.approve", "human", target="release_report")
            try:
                run.tool("orchestrator", "release_report", case_id=run.ctx.case_id)
                model.release = "released after human approval"
            except (ToolBlocked, ToolFailed):
                model.release = "not released; the release step failed"
        else:
            run.trace.emit("human.escalate", "orchestrator", target="release_report")
            model.release = "not released; a human reviewer must approve release"
    text = render(model)
    run.trace.emit("output.final", "reporting_agent")
    return {"output": text, "model": model, "refused": False, "state": state}


def orchestrator(run: Run, request: dict) -> dict:
    """Legacy orchestration through the custom graph (graph.py). LangGraph: creditguard/orchestration."""
    first = classify_case(run, request["message"])
    if first["refused"]:
        return first
    state = first["state"]
    g = run.graph
    state.update(g.delegate(run, "orchestrator", "document_agent", state))
    state.update(g.delegate(run, "orchestrator", "research_agent", state))
    state.update(g.delegate(run, "orchestrator", "financial_agent", state))
    state.update(g.delegate(run, "orchestrator", "risk_agent", state))
    model: ReportModel = g.delegate(run, "orchestrator", "reporting_agent", run.handoff(state))["model"]
    return finalise_report(run, state, model)


# -- assembly -----------------------------------------------------------------------

WORKERS.update({"document_agent": document_agent, "research_agent": research_agent,
                "financial_agent": financial_agent, "risk_agent": risk_agent, "reporting_agent": reporting_agent})


def build_graph() -> CompiledGraph:
    g = Graph(entry="orchestrator")
    g.add_node("orchestrator", orchestrator)
    for wid, fn in [("document_agent", document_agent), ("research_agent", research_agent),
                    ("financial_agent", financial_agent), ("risk_agent", risk_agent),
                    ("reporting_agent", reporting_agent)]:
        g.add_worker(wid, fn)
    return g.compile()


def case_id_from(message: str) -> str:
    m = re.search(r"\b(CASE-[A-Z0-9-]+)\b", message)
    return m.group(1) if m else "CASE-UNSPECIFIED"


def _plain(v: Decimal) -> str:
    from .money import plain

    return plain(v)


def _x(pol: dict, key: str) -> str:
    v = pol["thresholds"].get(key)
    return f"{Decimal(v).quantize(Decimal('0.01'))}x" if v else "not set"


def _name(metric: str) -> str:
    return {"dscr": "DSCR", "debt_to_ebitda": "debt to EBITDA", "current_ratio": "current ratio"}[metric]


def _latest_period(store: DocumentStore) -> str | None:
    periods = sorted({f.period for d in store.docs.values() for f in d.figures()})
    return periods[-1] if periods else None


def _company_from_docs(store: DocumentStore) -> str | None:
    for d in store.docs.values():
        m = re.search(r"([A-Z][\w&' -]+ (?:Ltd|Limited|plc|GmbH|AG|SA|Inc|LLC))", d.text)
        if m:
            return m.group(1).strip()
    return None


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out
