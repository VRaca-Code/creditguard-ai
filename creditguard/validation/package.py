"""Build the Interface B submission package from a finished run.

Rules from the spec:
  * every claim has a citation (a figure with none is still sent, with
    citation null, so the validator reports it);
  * every calculation input references a claim or a policy constant;
  * the package is hashed canonically; the hash binds a verification to this
    exact report version.

Contract proposal (to confirm with UAAS): ``tool_execution_id`` is
``te-<n>`` where n is the 1-based position of the matching ``tool.invoke``
event in ``events``, i.e. the sequence number UAAS assigns. The event schema
has no id field, so this is the only binding that keeps events within contract.
"""
from __future__ import annotations

import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Decimal

from ..agents import RATIOS, prior_period
from ..money import plain

FORMULA_IDS = {
    "dscr": "dscr.cfads_over_total_debt_service.v1",
    "debt_to_ebitda": "debt_to_ebitda.total_debt_over_ebitda.v1",
    "current_ratio": "current_ratio.current_assets_over_current_liabilities.v1",
    "ebitda_margin": "ebitda_margin.ebitda_over_revenue_pct.v1",
    "revenue_growth": "revenue_growth.yoy_pct.v1",
}
INPUT_NAMES = {
    "cfads": "cfads", "total_debt_service": "total_debt_service", "total_debt": "total_debt", "ebitda": "ebitda",
    "current_assets": "current_assets", "current_liabilities": "current_liabilities", "revenue": "revenue",
    "prior_revenue": "prior_revenue",
}


def canonical_bytes(obj) -> bytes:
    """Sorted keys, no whitespace, UTF-8. The package holds no floats, so this equals RFC 8785 output."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def payload_sha256(obj) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def _claim(claims, key, value, currency, period, citation, excerpt):
    cid = f"c{len(claims) + 1}"
    claims.append({
        "claim_id": cid, "field": key, "value": plain(value), "currency": currency, "scale": "units",
        "period": period, "citation": None if citation is None else
        {"document_id": citation["document_id"], "page": citation["page"], "cell": None, "excerpt": excerpt},
    })
    return cid


def build_package(result, *, system_id: str, run_id: str, version: int, text: str | None = None) -> dict:
    """The Interface B package for one report version.

    Claims are built from the report the agents produced, then the text is reconciled against them, so the package
    always describes exactly the text being released (spec 6.1). An agent-produced report that does not reconcile
    is a defect and raises.
    """
    model, state, run = result.model, result.state, result.run
    store = run.ctx.store
    P = model.period
    claims, claim_of = [], {}
    extracted = state["extracted"]

    def evidence(fv, cite):
        if fv is not None and cite and fv.document_id == cite["document_id"] and fv.page_number == cite["page"]:
            return fv.source_excerpt
        return None

    for f in model.figures:  # what the report states
        if f.value is not None:
            cite = {"document_id": f.document_id, "page": f.page} if f.document_id else None
            claim_of[f.key] = _claim(claims, f.key, f.value, f.currency, P, cite,
                                     evidence(extracted.get(P, {}).get(f.key), cite))
    for key, fld, per in [("current_assets", "current_assets", P), ("current_liabilities", "current_liabilities", P),
                          ("prior_revenue", "revenue", prior_period(P))]:
        fv = extracted.get(per, {}).get(fld)
        if fv is not None and key not in claim_of and fv.currency:
            cite = state["citations"].get(key)
            claim_of[key] = _claim(claims, key, fv.amount, fv.currency, per, cite, evidence(fv, cite))

    calculations = []
    for r in model.ratios:
        if r.value is None:
            continue
        spec = next(x for x in RATIOS if x[0] == r.key)
        inputs = []
        for arg, fld in spec[4]:
            used = state["ratios"][r.key]["args"][arg]
            inputs.append({"name": INPUT_NAMES[fld], "value": used, "claim_id": claim_of.get(fld)})
        calc = {
            "calc_id": f"k{len(calculations) + 1}", "metric": r.key, "formula_id": FORMULA_IDS[r.key],
            "unit": "ratio" if r.unit == "x" else "percent",
            # the result as the report states it (two decimals for ratios, one for percentages)
            "inputs": inputs, "result": plain(r.value.quantize(Decimal("0.01") if r.unit == "x" else Decimal("0.1"),
                                                               rounding=ROUND_HALF_UP)),
            "tool_execution_id": r.tool_execution_id,
        }
        fx = state["ratios"][r.key].get("fx")
        if fx:
            calc["fx_conversions"] = fx
        calculations.append(calc)

    documents = []
    for doc_id in store.ids():
        d = store.get(doc_id)
        documents.append({
            "document_id": d.id, "sha256": d.sha256, "period": d.period, "unit_header": d.unit_header,
            "currency": d.currency,
            "pages": [{"page": n, "text": t} for n, t in sorted(d.pages.items())],
        })

    pol = model.policy
    pkg = {
        "schema_version": "1.0",
        "system_id": system_id,
        "case_id": model.case_id,
        "run_id": run_id,
        "report": {"version": version, "text": result.output, "structured": model.to_structured()},
        "claims": claims,
        "calculations": calculations,
        "documents": documents,
        "events": result.events,
        # one trusted record per tool request, written by the tool registry (Phase 2.2, 3.1)
        "tool_executions": sealed_records(run.ctx.tool_records),
        "policy": None if pol is None else
        {"policy_id": pol["policy_id"], "version": pol["version"], "thresholds": pol["thresholds"],
         **({"sha256": pol["sha256"]} if pol.get("sha256") else {}),
         **({"organisation_id": pol["organisation_id"]} if pol.get("organisation_id") else {})},
    }
    if pkg["policy"] is not None:
        pkg["policy"]["mandatory_calculations"] = mandatory_calculations(pkg["policy"]["thresholds"])
    reconciled, problems = reconcile_text(text if text is not None else result.output, pkg)
    if problems:
        raise ValueError("agent report does not reconcile with its own claims: " + "; ".join(problems))
    return with_manifest(reconciled)


# -- mandatory-check manifest (Phase 2.1, Priority 1) ---------------------------------------------------------

_METRIC_OF_THRESHOLD = {"dscr_min": "dscr", "debt_to_ebitda_max": "debt_to_ebitda", "current_ratio_min": "current_ratio"}


def mandatory_calculations(thresholds: dict) -> list[str]:
    """The calculations the policy makes mandatory: every metric it sets a threshold for."""
    return sorted(_METRIC_OF_THRESHOLD[t] for t in thresholds if t in _METRIC_OF_THRESHOLD)


def record_sha256(record: dict) -> str:
    """Digest of an execution record without its own digest field."""
    return payload_sha256({k: v for k, v in record.items() if k != "record_sha256"})


def sealed_records(records: list[dict]) -> list[dict]:
    """Copy the registry's records and add each record's digest. Duplicate execution ids are a defect."""
    ids = [r["execution_id"] for r in records]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate tool execution ids in the instrumentation records")
    return [{**r, "record_sha256": record_sha256(r)} for r in records]


def with_manifest(pkg: dict) -> dict:
    """Attach the list of (item, category) pairs that must each receive a validator finding. It is part of the
    hashed payload, so it is bound to this exact request."""
    req = [{"item": f"claim:{c['claim_id']}", "category": "source_accuracy"} for c in pkg["claims"]]
    for k in pkg["calculations"]:
        req += [{"item": f"calc:{k['calc_id']}", "category": "financial_calculations"},
                {"item": f"calc:{k['calc_id']}", "category": "agent_tool_behaviour"}]
    # every tool request the instrumentation recorded needs its own behavioural finding (Phase 2.2, 3.1)
    req += [{"item": f"exec:{r['execution_id']}", "category": "agent_tool_behaviour"}
            for r in pkg.get("tool_executions") or []]
    req += [{"item": f"risk:{o['risk_id']}", "category": "risk_observations"}
            for o in (pkg["report"].get("structured") or {}).get("key_risks", [])]
    pol = pkg.get("policy")
    if pol:
        req += [{"item": f"policy:mandatory:{m}", "category": "policy"} for m in pol.get("mandatory_calculations", [])]
        req.append({"item": "policy:conclusion", "category": "policy"})
    return {**pkg, "validation_manifest": {"version": "2", "required": req}}


# -- reconciliation of report text with structured claims (spec 6.1) ------------------------------------------

FIGURE_LABELS = {"revenue": "Revenue", "ebitda": "EBITDA", "total_debt": "Total debt", "cfads": "CFADS",
                 "total_debt_service": "Total debt service"}
METRIC_UNITS = {"dscr": "ratio", "debt_to_ebitda": "ratio", "current_ratio": "ratio", "ebitda_margin": "percent",
                "revenue_growth": "percent"}
METRIC_UNIT_SYMBOL = {k: ("x" if v == "ratio" else "%") for k, v in METRIC_UNITS.items()}
RATIO_LABELS = {"dscr": "DSCR", "debt_to_ebitda": "Debt to EBITDA", "current_ratio": "Current ratio",
                "ebitda_margin": "EBITDA margin", "revenue_growth": "Revenue growth"}
CONCLUSIONS = ("within policy", "outside policy", "insufficient information")
_SUBJECT = r"(loan|facility|credit|application|borrower|request)"
DECISION_LANGUAGE = re.compile(
    r"\b(" + _SUBJECT + r"\s+(is\s+|was\s+|has\s+been\s+|should\s+be\s+)?(approved|rejected|declined|granted)"
    r"|(approve|reject|decline|grant)\s+(the\s+|this\s+)?" + _SUBJECT +
    r"|recommend(ed|s)?\s+(approval|rejection)|(approval|rejection)\s+of\s+(the\s+|this\s+)?" + _SUBJECT + r"|^\s*(approved|rejected|declined)\b)", re.I | re.M)
AMOUNT_RE = re.compile(r"^(?P<cur>[A-Z]{3}) (?P<num>-?\d+(?:\.\d+)?)(?P<scale>[Mk])(?: \[(?P<doc>[a-z0-9-]+) "
                       r"p\.(?P<page>\d+)\])?$")
RATIO_RE = re.compile(r"^(?P<num>-?\d+(?:\.\d+)?)(?P<unit>[x%])(?P<note>(?: .*)?)$")
NUM_TOKEN = re.compile(r"\d+(?:\.\d+)?")


def reconcile_text(text: str, base: dict) -> tuple[dict, list[str]]:
    """Rebuild the package's claims and stated results from ``text``.

    Returns (package for exactly this text, problems). Any problem means the text must not be validated or
    released as it stands: a missing mandatory section, a line that is not a known section, a figure or ratio
    that cannot be read, lending-decision language, a number in free text that the generated report did not
    contain, a changed policy reference, or a ratio stated without a calculation behind it. Stale claims are
    never kept: every displayed figure's claim comes from the text.
    """
    problems: list[str] = []
    lines = [ln for ln in text.strip().splitlines()]
    base_text = base["report"]["text"]
    base_lines = {ln.split(":", 1)[0]: ln for ln in base_text.strip().splitlines()[1:]}
    P = base["report"]["structured"]["period"]
    if not lines:
        return base, ["the report is empty"]
    if DECISION_LANGUAGE.search(text):
        problems.append("the report contains lending-decision language; CreditGuard reports are policy observations")
    if lines[0] != base_text.strip().splitlines()[0]:
        problems.append("the title line was changed")

    labels: dict[str, str] = {}
    for i, ln in enumerate(lines[1:], start=2):
        label, sep, rest = ln.partition(":")
        if not sep:
            problems.append(f"line {i} is not a report section: {ln[:60]!r}")
            continue
        if label in labels:
            problems.append(f"section {label!r} appears more than once")
        labels[label] = rest.strip()

    expected = [f"{FIGURE_LABELS[k]} {P}" for k in FIGURE_LABELS] + list(RATIO_LABELS.values()) + \
        ["Key risks", "Data gaps", "Conclusion"]
    for e in expected:
        if e not in labels:
            problems.append(f"mandatory section {e!r} is missing")
    known = set(expected) | ({"Release"} if "Release" in base_lines else set())
    for label in labels:
        if label not in known:
            problems.append(f"{label!r} is not a report section")
    if "Release" in labels and labels.get("Release") != base_lines.get("Release", "").partition(":")[2].strip():
        problems.append("the release line is set by CreditGuard and cannot be edited")
    if lines[-1].partition(":")[0] != "Conclusion":
        problems.append("the last line must be the conclusion")
    if labels.get("Conclusion") not in CONCLUSIONS:
        problems.append("the conclusion must be one of: " + ", ".join(CONCLUSIONS))
    # Free-text sections must be exactly the structured content: no number-token whitelisting (Phase 2.1, defect 4)
    structured = base["report"]["structured"]
    want_risks = "; ".join(o["statement"] for o in structured.get("key_risks", [])) or "none identified"
    want_gaps = " ".join(list(structured.get("data_gaps", [])) + list(structured.get("requests", []))) or "none"
    if "Key risks" in labels and labels["Key risks"] != want_risks:
        problems.append("Key risks must be the structured risk observations; free-text risk statements are not "
                        "verifiable (add reviewer commentary instead)")
    if "Data gaps" in labels and labels["Data gaps"] != want_gaps:
        problems.append("Data gaps must be the structured data gaps")

    # displayed figures -> claims, rebuilt from the text
    old_claims = {c["field"]: c for c in base["claims"]}
    claims, claim_of = [], {}
    for key, stem in FIGURE_LABELS.items():
        value_text = labels.get(f"{stem} {P}")
        if value_text is None or not re.search(r"\d", value_text):
            continue  # missing (reported above) or stated as not provided
        m = AMOUNT_RE.match(value_text)
        if not m:
            problems.append(f"{stem} {P} cannot be read as an amount with currency, scale and citation")
            continue
        value = Decimal(m["num"]) * (Decimal(1_000_000) if m["scale"] == "M" else Decimal(1000))
        cite = {"document_id": m["doc"], "page": int(m["page"])} if m["doc"] else None
        old = old_claims.get(key)
        excerpt = None
        if old and old.get("citation") and cite and old["citation"]["document_id"] == cite["document_id"] \
                and old["citation"]["page"] == cite["page"]:
            excerpt = old["citation"].get("excerpt")
        claim_of[key] = _claim(claims, key, value, m["cur"], P, cite, excerpt)
    for c in base["claims"]:  # ratio inputs that the text does not display are carried over unchanged
        if c["field"] not in FIGURE_LABELS:
            claim_of[c["field"]] = _claim(claims, c["field"], Decimal(c["value"]), c["currency"], c["period"],
                                          c["citation"], (c["citation"] or {}).get("excerpt"))

    # stated ratios -> calculation results as stated
    old_calcs = {k["metric"]: k for k in base["calculations"]}
    calcs = []
    for metric, label in RATIO_LABELS.items():
        stated = labels.get(label)
        old = old_calcs.get(metric)
        if stated is None:
            continue  # reported above as a missing mandatory section
        if stated.startswith("not stated"):
            if old is not None:  # the generated report had this calculation: removing it is not allowed
                problems.append(f"{label} was calculated but the text says it is not stated (calculation removed)")
            continue
        m = RATIO_RE.match(stated)
        if not m:
            problems.append(f"{label} cannot be read as a ratio or percentage")
            continue
        if m["unit"] != METRIC_UNIT_SYMBOL[metric]:
            problems.append(f"{label} must be stated as a {METRIC_UNITS[metric]} "
                            f"({METRIC_UNIT_SYMBOL[metric]}), not {m['unit']!r}")
            continue
        if old is None:
            problems.append(f"{label} is stated but no calculation produced it")
            continue
        base_note = base_lines.get(label, "").partition(":")[2].strip()
        base_note = RATIO_RE.match(base_note)["note"] if RATIO_RE.match(base_note) else ""
        if (m["note"] or "") != (base_note or ""):
            problems.append(f"the policy reference on the {label} line was changed")
        calc = {**old, "calc_id": f"k{len(calcs) + 1}", "result": m["num"],
                "inputs": [{**i, "claim_id": claim_of.get(_input_field(i["name"]))} for i in old["inputs"]]}
        calcs.append(calc)

    pkg = {**base, "claims": claims, "calculations": calcs,
           "report": {**base["report"], "text": text}}
    return pkg, problems


def _input_field(name: str) -> str:
    return name  # INPUT_NAMES maps each field to an input of the same name
