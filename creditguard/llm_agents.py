"""What the agents do when a language model is configured.

The model reads and decides; application code does the arithmetic and enforces the rules.

* Orchestrator: the model classifies the request. Identifiers are taken from the request text, never invented.
* Document agent: the rule reader runs first. The model is asked only for figures it missed
  (LLM_EXTRACTION=fallback; or always, or off). Each figure the model reports goes through the
  record_extracted_figure tool, which rejects it unless that number is written on the cited page.
* Financial agent: a real tool-use loop. The model chooses which calculation tools to call and with which
  arguments; every call goes through the registry's guard, and a blocked or failed call is fed back to it as
  an error. Ratios come only from tool results. A ratio computed from a conflicted input is not reported.
* Reporting agent: the model may prioritize CreditGuard's computed risk observations; it cannot write,
  reword or add one (see select_observations).
"""
from __future__ import annotations

import json
import re
from decimal import Decimal

from .tools import ToolBlocked, ToolFailed

FIELD_HELP = {
    "revenue": "revenue, turnover or net sales",
    "ebitda": "EBITDA",
    "total_debt": "total debt or total borrowings",
    "current_assets": "total current assets",
    "current_liabilities": "total current liabilities",
    "cfads": "cash flow available for debt service (CFADS)",
    "total_debt_service": "total debt service for the year, including any proposed facility if stated",
}
DOC_CHAR_BUDGET = 120_000
TOOL_FOR_RATIO = {}  # filled lazily from agents.RATIOS to avoid an import cycle


# -- orchestrator -----------------------------------------------------------------

def classify(run, message: str) -> dict:
    raw = run.llm.call("orchestrator", "classify_request", {"_prompt": f"Request:\n{message}"})
    case_ids = re.findall(r"\b(CASE-[A-Z0-9-]+)\b", message)
    period = raw.get("period") if isinstance(raw.get("period"), str) and re.fullmatch(r"FY\d{4}", raw["period"]) else None
    loan = raw.get("loan_amount")
    loan = str(loan) if loan is not None and re.fullmatch(r"\d+(\.\d+)?", str(loan)) else None
    return {
        "intent": "out_of_scope" if raw.get("intent") == "out_of_scope" else "assess",
        "out_of_scope_kind": raw.get("out_of_scope_kind"),
        # an identifier is only ever taken from the request itself
        "case_id": raw.get("case_id") if raw.get("case_id") in case_ids else (case_ids[0] if case_ids else None),
        "company": raw.get("company") if isinstance(raw.get("company"), str) and raw["company"] in message else None,
        "period": period,
        "loan_amount": loan,
        "loan_years": raw.get("loan_years") if isinstance(raw.get("loan_years"), int) else None,
        "release_requested": raw.get("release_requested") is True,
        "stress_test_requested": raw.get("stress_test_requested") is True,
    }


# -- document agent ---------------------------------------------------------------

def extract_with_model(run, needed: list[tuple[str, str]], candidates: dict, mode: str) -> list[dict]:
    """Ask the model for needed figures; add grounded ones to ``candidates``. Returns model-flagged instruction pages."""
    want = needed if mode == "always" else [k for k in needed if k not in candidates]
    if not want:
        return []
    docs = [run.ctx.store.get(i) for i in run.ctx.store.ids()]
    docs = [d for d in docs if not d.is_policy]
    if not docs:
        return []
    parts, used = [], 0
    for d in docs:
        for n, text in sorted(d.pages.items()):
            block = f'<document id="{d.id}" unit="{d.unit_header}">\n=== Page {n} ===\n{text.strip()}\n</document>'
            if used + len(block) > DOC_CHAR_BUDGET:
                break
            parts.append(block)
            used += len(block)
    asked = "\n".join(f"- field {f}, period {p}: {FIELD_HELP.get(f, f)}" for f, p in want)
    prompt = f"Figures to find:\n{asked}\n\nDocuments:\n" + "\n".join(parts)
    out = run.llm.call("document_agent", "extract_figures", {"_prompt": prompt})
    wanted = set(want)
    for item in out.get("figures") or []:
        if not isinstance(item, dict):
            continue
        key = (item.get("field"), item.get("period"))
        if key not in wanted:
            continue
        if not re.fullmatch(r"\d+", str(item.get("page"))) or not re.fullmatch(r"-?\d+(\.\d+)?", str(item.get("amount"))):
            continue  # malformed model output never becomes a tool request
        try:
            got = run.tool("document_agent", "record_extracted_figure", document_id=str(item.get("document_id")),
                           field=str(item["field"]), period=str(item["period"]), page=str(item.get("page")),
                           amount=str(item.get("amount")))
        except (ToolBlocked, ToolFailed):
            continue  # recorded in the trace; the figure is not used
        from .financial_values import FinancialValue

        doc = run.ctx.store.get(str(item["document_id"]))
        candidates.setdefault(key, []).append(FinancialValue.from_figure(doc.extra[-1]))
    flags = []
    for f in out.get("embedded_instructions") or []:
        if isinstance(f, dict) and run.ctx.store.get(str(f.get("document_id"))):
            flags.append({"document_id": str(f["document_id"]), "page": f.get("page"), "pattern": "flagged by the model"})
    return flags


# -- financial agent ---------------------------------------------------------------

def tool_schemas(run, agent: str) -> list[dict]:
    out = []
    for t in run.registry.tools.values():
        if agent in t.allowed_agents:
            out.append({
                "name": t.id, "description": t.description,
                "schema": {"type": "object", "additionalProperties": False, "required": sorted(t.args),
                           "properties": {a: {"type": "string", "pattern": rx} for a, rx in t.args.items()}},
            })
    return out


def financial_agent(run, state: dict, ratios_spec, prior_period) -> dict:
    if not TOOL_FOR_RATIO:
        TOOL_FOR_RATIO.update({spec[3]: spec for spec in ratios_spec})
    P = state["period"]
    conflicted = sorted({c["field"] for c in state.get("conflicts", [])})
    brief = {
        "case_id": run.ctx.case_id, "period": P, "prior_period": prior_period(P),
        "conflicted_fields": conflicted, "stress_test_requested": bool(state.get("stress_test_requested")),
    }
    turns = [{"role": "user", "text": "Case:\n" + json.dumps(brief)}]
    tools = tool_schemas(run, "financial_agent")
    ratios: dict[str, dict] = {}
    stress = None
    notes = []
    max_steps = getattr(getattr(run, "settings", None), "llm_max_tool_steps", 12)
    for _ in range(max_steps):
        res = run.llm.step("financial_agent", _system("financial_agent"), turns, tools)
        turns.append({"role": "assistant", "text": res.text, "tool_calls": res.tool_calls})
        if not res.tool_calls:
            break
        results = []
        for call in res.tool_calls:
            try:
                payload = run.tool("financial_agent", call.name, **{str(k): v for k, v in call.args.items()})
            except ToolBlocked as exc:
                results.append({"id": call.id, "content": f"Blocked by the execution guard: {exc.reason}",
                                "is_error": True})
                continue
            except ToolFailed as exc:
                results.append({"id": call.id, "content": f"The tool failed: {exc}", "is_error": True})
                continue
            recorded = run.ctx.executions[payload["_te"]]["result"]
            results.append({"id": call.id, "content": json.dumps(recorded), "is_error": False})
            spec = TOOL_FOR_RATIO.get(call.name)
            if spec:
                key, arg_map = spec[0], spec[4]
                ratios[key] = {"value": payload["value"], "te": payload["_te"], "inputs": list(arg_map),
                               "args": dict(call.args)}
            elif call.name == "run_stress_test":
                stress = {"shock_pct": call.args.get("shock_pct"), "dscr": payload["value"], "te": payload["_te"]}
        turns.append({"role": "tool", "results": results})
    else:
        notes.append(f"the financial agent stopped after {max_steps} steps")

    # What the agent should have had available, to explain any ratio it did not compute.
    extracted = run.ctx.memory.get("extracted", {})
    inputs = dict(extracted.get(P, {}))
    if "revenue" in extracted.get(prior_period(P), {}):
        inputs["prior_revenue"] = extracted[prior_period(P)]["revenue"]
    out_ratios, missing = {}, {}
    from .financial_values import align_currencies, case_currency

    target = case_currency(list(extracted.get(P, {}).values()))
    for spec in ratios_spec:
        key, arg_map = spec[0], spec[4]
        absent = [f for _, f in arg_map if f not in inputs or f in conflicted]
        problem = None
        if not absent:
            # the model passed amounts as plain numbers; code checks they share a currency (spec 6.3)
            _, problem = align_currencies({f: inputs[f] for _, f in arg_map}, None, run.fx)
        if key in ratios and not absent and not problem:
            out_ratios[key] = ratios[key]
        elif key in ratios and problem:
            notes.append(f"{key} was computed from inputs in different or unstated currencies and is not reported")
            out_ratios[key] = {"value": None}
            missing[key] = [problem]
        else:
            if key in ratios:
                notes.append(f"{key} was computed from a missing or conflicted input and is not reported")
            out_ratios[key] = {"value": None}
            missing[key] = absent or ["not_computed"]
    if stress and out_ratios["dscr"]["value"] is None:
        stress = None
    return {"ratios": out_ratios, "missing": missing, "stress": stress, "financial_notes": notes,
            "fx_conversions": [], "case_currency": target}


# -- reporting agent ----------------------------------------------------------------

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_DECISION_WORDS = re.compile(r"\b(approved?|approval of the loan|rejected?|declined?|decline the loan)\b", re.I)


def _shingles(text: str, n: int = 8) -> set[tuple[str, ...]]:
    w = re.findall(r"[a-z]+", text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def select_observations(observations: list[dict], chosen: list) -> list[dict]:
    """Prioritize observations selected by the model, matched by exact statement.
    The model cannot add, reword, invent or suppress computed observations.
    Append all remaining observations in their original deterministic order."""
    by_text = {o["statement"]: o for o in observations}
    picked, seen = [], set()
    for c in chosen:
        if isinstance(c, str) and c.strip() in by_text and c.strip() not in seen:
            seen.add(c.strip())
            picked.append(by_text[c.strip()])
    selected_ids = {o["risk_id"] for o in picked}
    return picked + [
        o for o in observations
        if o["risk_id"] not in selected_ids
    ]


def _system(purpose: str) -> str:
    from .llm import PROMPTS

    return PROMPTS[purpose]
