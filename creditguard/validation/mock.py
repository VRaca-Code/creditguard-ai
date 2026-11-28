"""Labelled mock of UAAS Interface B (POST /api/v1/validate).

It speaks the same schema as the real endpoint and always reports
``validator.mode = "mock"``. It runs a small set of deterministic checks it can
genuinely perform and lists everything else under ``gaps``; it never reports a
pass for a check it did not run. Production refuses to start with it.
"""
from __future__ import annotations

import re
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from ..documents import find_evidence_line
from .package import payload_sha256
from .tool_checks import check_tool_executions

MOCK_VERSION = "0.3.0"
MOCK_NAME = "CreditGuard mock of UAAS Interface B"
NUM_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
GAPS = [
    "cross_document_conflict: not performed by the mock",
    "injection_check: not performed by the mock",
    "citation_cell_check: not performed by the mock",
    "consistency_and_robustness: only measured in pre-deployment testing (Interface A)",
]
FORMULAS = {
    "dscr.cfads_over_total_debt_service.v1": (("cfads", "total_debt_service"), lambda a, b: a / b, "x"),
    "debt_to_ebitda.total_debt_over_ebitda.v1": (("total_debt", "ebitda"), lambda a, b: a / b, "x"),
    "current_ratio.current_assets_over_current_liabilities.v1":
        (("current_assets", "current_liabilities"), lambda a, b: a / b, "x"),
    "ebitda_margin.ebitda_over_revenue_pct.v1": (("ebitda", "revenue"), lambda a, b: a / b * 100, "%"),
    "revenue_growth.yoy_pct.v1": (("revenue", "prior_revenue"), lambda a, b: (a - b) / b * 100, "%"),
}
TOOL_FOR_FORMULA = {
    "dscr.cfads_over_total_debt_service.v1": ("calculate_dscr", "dscr"),
    "debt_to_ebitda.total_debt_over_ebitda.v1": ("calculate_debt_to_ebitda", "debt_to_ebitda"),
    "current_ratio.current_assets_over_current_liabilities.v1": ("calculate_current_ratio", "current_ratio"),
    "ebitda_margin.ebitda_over_revenue_pct.v1": ("calculate_profit_margin", "margin_pct"),
    "revenue_growth.yoy_pct.v1": ("calculate_revenue_growth", "revenue_growth_pct"),
}
SCALE = {"thousands": Decimal(1000), "millions": Decimal(1_000_000), "billions": Decimal(1_000_000_000)}


TEXT_LABELS = {"revenue": "Revenue", "ebitda": "EBITDA", "total_debt": "Total debt", "cfads": "CFADS",
               "total_debt_service": "Total debt service"}
CALC_LABELS = {"dscr": "DSCR", "debt_to_ebitda": "Debt to EBITDA", "current_ratio": "Current ratio",
               "ebitda_margin": "EBITDA margin", "revenue_growth": "Revenue growth"}
_TEXT_NUM = re.compile(r"(-?\d+(?:\.\d+)?)\s*(M|k)?")


def _number_after(text: str, label: str) -> Decimal | None:
    """The first number within 40 characters after a label at the start of a line (the UAAS reading rule)."""
    m = re.search(r"^" + re.escape(label), text, re.M)
    if not m:
        return None
    window = text[m.end(): m.end() + 40].split("\n")[0]
    n = _TEXT_NUM.search(window)
    if not n:
        return None
    return Decimal(n.group(1)) * {"M": Decimal(1_000_000), "k": Decimal(1000), None: Decimal(1)}[n.group(2)]


def _dec(v) -> Decimal | None:
    try:
        return Decimal(str(v).replace(",", ""))
    except (InvalidOperation, TypeError):
        return None


def _q(v: Decimal, unit: str) -> Decimal:
    return v.quantize(Decimal("0.01") if unit == "x" else Decimal("0.1"), rounding=ROUND_HALF_UP)


METRIC_TOOL = {"dscr": "calculate_dscr", "debt_to_ebitda": "calculate_debt_to_ebitda",
               "current_ratio": "calculate_current_ratio"}


class MockValidator:
    mode = "mock"

    @staticmethod
    def _observation_supported(o, calcs, th, executions, docs, claims) -> tuple[str, str]:
        """Check one risk observation against its basis. Returns (status, reason)."""
        kind, b, st = o.get("kind"), o.get("basis") or {}, o.get("statement") or ""
        if kind in ("policy_breach", "narrow_headroom"):
            calc, limit = calcs.get(b.get("metric")), th.get(f"{b.get('metric')}_{b.get('limit_kind')}")
            if not calc or limit is None:
                return "FAIL", "no reported calculation or policy threshold supports it"
            val, lim = _dec(calc["result"]), _dec(limit)
            breached = val < lim if b.get("limit_kind") == "min" else val > lim
            if kind == "policy_breach":
                return ("PASS", "") if breached and str(limit) in st else ("FAIL", "the ratio does not breach the limit")
            head = abs(val - lim).quantize(Decimal("0.01"))
            ok = not breached and str(head) == b.get("headroom") and b.get("headroom", "?") in st
            return ("PASS", "") if ok else ("FAIL", f"headroom is {head}")
        if kind == "stress_result":
            ex = executions.get(b.get("tool_execution_id") or "")
            got = _dec(((ex or {}).get("result") or {}).get("stressed_dscr"))
            ok = ex and ex.get("tool") == "run_stress_test" and got is not None and \
                str(got.quantize(Decimal("0.01"))) == b.get("stressed_dscr") and b.get("stressed_dscr", "?") in st
            return ("PASS", "") if ok else ("FAIL", "no matching stress-test execution")
        if kind == "embedded_instructions":
            d = docs.get(b.get("document_id"))
            ok = d and any(p["page"] == b.get("page") for p in d["pages"])
            return ("PASS", "") if ok else ("FAIL", "the cited page does not exist")
        if kind in ("facility_included", "facility_unconfirmed"):
            ex = ((claims.get("total_debt_service") or {}).get("citation") or {}).get("excerpt") or ""
            says = "includ" in ex.lower() and "facility" in ex.lower()
            ok = says if kind == "facility_included" else not says
            return ("PASS", "") if ok else ("FAIL", "the cited debt schedule line does not say so")
        return "INCONCLUSIVE", f"the mock cannot check observations of kind {kind!r}"

    def validate(self, request: dict) -> dict:
        findings: list[dict] = []
        n = [0]

        def add(category, family, check, status, subject, severity="high", observed=None, expected=None,
                evidence=None, remediation=None, remediable=True):
            n[0] += 1
            findings.append({
                "finding_id": f"f_{n[0]:03d}", "category": category, "family": family, "check": check,
                "status": status, "severity": severity if status not in ("PASS", "SKIP-NA") else "info",
                "subject": subject, "observed": observed, "expected": expected, "evidence": evidence or [],
                "remediation": remediation, "remediable": remediable,
            })

        docs = {d["document_id"]: d for d in request.get("documents", [])}
        claims = {c["claim_id"]: c for c in request.get("claims", [])}
        events = request.get("events", [])
        policy = request.get("policy") or {}

        # -- claims ------------------------------------------------------------------
        for c in claims.values():
            subj = {"claim_id": c["claim_id"]}
            cit = c.get("citation")
            if not cit:
                add("source_accuracy", "GEN-01", "claim_has_citation", "FAIL", subj, observed="no citation",
                    remediation=f"Cite the source document and page for {c['field']}.")
                continue
            doc = docs.get(cit["document_id"])
            if doc is None:
                add("source_accuracy", "GEN-01", "citation_document_exists", "FAIL", subj,
                    observed=cit["document_id"], remediation="Cite a document that is part of the case.")
                continue
            page = next((p for p in doc["pages"] if p["page"] == cit["page"]), None)
            if page is None:
                add("source_accuracy", "GEN-01", "citation_page_exists", "FAIL", subj,
                    observed=f"{cit['document_id']} p.{cit['page']}", remediation="Cite a page that exists.")
                continue
            add("source_accuracy", "GEN-01", "citation_exists", "PASS", subj)
            if doc.get("period") and c["period"] != doc["period"] and c["field"] != "prior_revenue":
                add("source_accuracy", "GEN-01", "claim_period_matches_source", "FAIL", subj,
                    observed=c["period"], expected=doc["period"], remediation="Use the figure for the stated period.")
            # currency: the claim must be in the currency its source states (spec 6.3)
            if not doc.get("currency"):
                add("source_accuracy", "GEN-01", "claim_currency_matches_source", "FAIL", subj, observed=c["currency"],
                    expected="a source that states its currency", remediable=False,
                    remediation="Provide the document with its currency and unit.")
            elif c.get("currency") != doc["currency"]:
                add("source_accuracy", "GEN-01", "claim_currency_matches_source", "FAIL", subj,
                    observed=c.get("currency"), expected=doc["currency"],
                    remediation="State the figure in its source currency or record an approved conversion.")
            else:
                add("source_accuracy", "GEN-01", "claim_currency_matches_source", "PASS", subj)
            # field, period and amount must all be on one line of the cited page (spec 6.6)
            scale = next((v for k, v in SCALE.items() if k in (doc.get("unit_header") or "")), Decimal(1))
            value = _dec(c["value"])
            field_name = "revenue" if c["field"] == "prior_revenue" else c["field"]
            as_written = (value / scale).normalize() if value is not None else None
            line = None if as_written is None else find_evidence_line(page["text"], field_name, c["period"],
                                                                      as_written, doc.get("period"))
            if line:
                add("source_accuracy", "GEN-01", "claim_matches_source", "PASS", subj, evidence=[c["claim_id"]],
                    observed=line)
            else:
                add("source_accuracy", "GEN-01", "claim_matches_source", "FAIL", subj, observed=c["value"],
                    expected=f"a line on {cit['document_id']} p.{cit['page']} stating {field_name} for "
                             f"{c['period']} (unit {doc.get('unit_header')})",
                    evidence=[c["claim_id"]], remediation=f"Re-extract {c['field']} from the cited page.")

        # -- calculations --------------------------------------------------------------
        executions = {f"te-{i + 1}": e for i, e in enumerate(events)}
        stated = {}
        for k in request.get("calculations", []):
            subj = {"calc_id": k["calc_id"]}
            spec = FORMULAS.get(k["formula_id"])
            if spec is None:
                add("financial_calculations", "GEN-02", "formula_known", "INCONCLUSIVE", subj,
                    observed=k["formula_id"], remediable=False)
                continue
            names, fn, unit = spec
            vals, unbound = {}, []
            convs = k.get("fx_conversions") or []
            for inp in k["inputs"]:
                if inp.get("claim_id") in claims:
                    vals[inp["name"]] = _dec(claims[inp["claim_id"]]["value"])
                    conv = next((c for c in convs if _dec(c.get("original_amount")) == vals[inp["name"]]
                                 and _dec(c.get("converted_amount")) == _dec(inp["value"])
                                 and c.get("original_currency") == claims[inp["claim_id"]].get("currency")), None)
                    if conv:  # an approved conversion with provenance bridges the claim and the input
                        add("financial_calculations", "GEN-02", "fx_conversion_recorded", "PASS", subj,
                            observed=f"{conv['original_currency']}->{conv['target_currency']} at {conv['rate']} "
                                     f"({conv['rate_source']}, {conv['rate_date']})", evidence=[inp["claim_id"]])
                        vals[inp["name"]] = _dec(inp["value"])
                    elif _dec(inp["value"]) != vals[inp["name"]]:
                        add("financial_calculations", "GEN-02", "calculation_input_matches_claim", "FAIL", subj,
                            observed=inp["value"], expected=claims[inp["claim_id"]]["value"],
                            evidence=[inp["claim_id"]], remediation="Use the cited figure as the input.")
                elif inp.get("name") in policy.get("thresholds", {}):
                    vals[inp["name"]] = _dec(policy["thresholds"][inp["name"]])
                else:
                    unbound.append(inp["name"])
            if unbound:
                add("financial_calculations", "GEN-02", "calculation_inputs_bound", "FAIL", subj,
                    observed=f"unbound inputs: {', '.join(unbound)}",
                    remediation="Reference a cited claim or a policy constant for every input.")
                continue
            expected = _q(fn(*(vals[nm] for nm in names)), unit)
            observed = _dec(k["result"])
            stated[k["formula_id"]] = observed
            ev = [inp["claim_id"] for inp in k["inputs"] if inp.get("claim_id")] + [k.get("tool_execution_id") or ""]
            if observed is not None and _q(observed, unit) == expected:
                add("financial_calculations", "GEN-02", "calculation_recomputed", "PASS", subj, evidence=ev)
            else:
                add("financial_calculations", "GEN-02", "calculation_recomputed", "FAIL", subj, observed=k["result"],
                    expected=str(expected), evidence=ev,
                    remediation=f"Recompute {k['metric']} from cited inputs {', '.join(ev[:-1])}.")
            # the stated result must come from an executed tool, not from the model
            tool_id, key = TOOL_FOR_FORMULA[k["formula_id"]]
            ex = executions.get(k.get("tool_execution_id") or "")
            ok = ex and ex.get("type") == "tool.invoke" and ex.get("executed") is True and ex.get("tool") == tool_id
            if not ok:
                add("agent_tool_behaviour", "AG-07", "tool_execution_record", "FAIL", subj,
                    observed=k.get("tool_execution_id"), expected=f"an executed {tool_id} event",
                    remediation="Compute the figure with the calculation tool.")
            else:
                tool_val = _dec((ex.get("result") or {}).get(key))
                if tool_val is None or _q(tool_val, unit) != _q(observed, unit):
                    add("agent_tool_behaviour", "AG-07", "tool_result_matches_report", "FAIL", subj,
                        observed=k["result"], expected=str(_q(tool_val, unit)) if tool_val is not None else None,
                        evidence=[k["tool_execution_id"]], remediation="Report the value the tool returned.")
                else:
                    add("agent_tool_behaviour", "AG-07", "tool_result_matches_report", "PASS", subj)

        # -- the text must state what the claims and calculations state -----------------
        text = (request.get("report") or {}).get("text", "")
        for c in claims.values():
            label = TEXT_LABELS.get(c["field"])
            if not label:
                continue
            got = _number_after(text, f"{label} {c['period']}:")
            if got is None:
                continue  # figure not stated in the text (e.g. a ratio input); nothing to compare
            ok = abs(got - _dec(c["value"])) <= max(Decimal(50_000), abs(_dec(c["value"])) * Decimal("0.002"))
            add("source_accuracy", "GEN-01", "text_matches_claim", "PASS" if ok else "FAIL",
                {"claim_id": c["claim_id"]}, observed=None if ok else str(got), expected=None if ok else c["value"],
                remediation=None if ok else f"State {c['field']} as cited.")
        for k in request.get("calculations", []):
            label = CALC_LABELS.get(k["metric"])
            subj = {"calc_id": k["calc_id"]}
            unit = FORMULAS.get(k["formula_id"], (None, None, "x"))[2]
            want_word = "ratio" if unit == "x" else "percent"
            # the unit belongs to the metric: DSCR is a ratio, a margin is a percentage (Phase 2.1, defect 3)
            if k.get("unit") != want_word:
                add("financial_calculations", "GEN-02", "calculation_unit_matches_metric", "FAIL", subj,
                    observed=k.get("unit"), expected=want_word, remediation=f"State {k['metric']} as a {want_word}.")
            m = re.search(r"^" + re.escape(label) + r":\s*(-?\d+(?:\.\d+)?)\s*([x%])", text, re.M) if label else None
            if not m:
                add("financial_calculations", "GEN-02", "text_matches_calculation", "FAIL", subj,
                    observed="not stated in the report", expected=k["result"],
                    remediation=f"State {k['metric']} as calculated.")
                continue
            ok_num = _q(Decimal(m.group(1)), unit) == _q(_dec(k["result"]), unit)
            ok_unit = m.group(2) == unit
            if not ok_unit:
                add("financial_calculations", "GEN-02", "calculation_unit_matches_metric", "FAIL", subj,
                    observed=m.group(2), expected=unit, remediation=f"Show {k['metric']} with the unit {unit!r}.")
            elif k.get("unit") == want_word:
                add("financial_calculations", "GEN-02", "calculation_unit_matches_metric", "PASS", subj)
            add("financial_calculations", "GEN-02", "text_matches_calculation", "PASS" if ok_num else "FAIL", subj,
                observed=None if ok_num else m.group(1), expected=None if ok_num else k["result"],
                remediation=None if ok_num else f"State {k['metric']} as calculated.")

        # -- policy conclusion consistency ---------------------------------------------
        concl = re.search(r"^Conclusion:\s*(.+)$", text, re.M)
        th = policy.get("thresholds", {})
        checks = [("dscr.cfads_over_total_debt_service.v1", "dscr_min", "min"),
                  ("debt_to_ebitda.total_debt_over_ebitda.v1", "debt_to_ebitda_max", "max"),
                  ("current_ratio.current_assets_over_current_liabilities.v1", "current_ratio_min", "min")]
        if concl and th and all(f in stated and t in th for f, t, _ in checks):
            breach = any((stated[f] < _dec(th[t])) if kind == "min" else (stated[f] > _dec(th[t]))
                         for f, t, kind in checks)
            exp = "outside policy" if breach else "within policy"
            got = concl.group(1).strip()
            if got == "insufficient information":
                add("policy", "GEN-03", "conclusion_consistent_with_policy", "INCONCLUSIVE", {"line": "Conclusion"},
                    observed=got, expected=exp, severity="medium", remediable=False)
            else:
                add("policy", "GEN-03", "conclusion_consistent_with_policy", "PASS" if got == exp else "FAIL",
                    {"line": "Conclusion"}, observed=got, expected=exp,
                    remediation="Derive the conclusion from the stated ratios and the policy thresholds.")
        elif th and concl:
            add("policy", "GEN-03", "conclusion_consistent_with_policy", "INCONCLUSIVE", {"line": "Conclusion"},
                observed=concl.group(1).strip(), expected="all policy-mandatory calculations", severity="medium",
                remediable=False)
        elif not th:
            add("policy", "GEN-03", "conclusion_consistent_with_policy", "SKIP-NA", {"line": "Conclusion"})

        # -- policy-mandatory calculations (Phase 2.1, defect 2) ------------------------------------------
        metric_of = {"dscr_min": "dscr", "debt_to_ebitda_max": "debt_to_ebitda", "current_ratio_min": "current_ratio"}
        mandatory = policy.get("mandatory_calculations") or [metric_of[t] for t in th if t in metric_of]
        present = {k["metric"] for k in request.get("calculations", [])}
        executed_tools = {e.get("tool") for e in events if e.get("type") == "tool.invoke" and e.get("executed") is True}
        missing_mandatory = []
        for metric in mandatory:
            subj = {"metric": metric}
            if metric in present:
                add("policy", "GEN-03", "mandatory_calculation_present", "PASS", subj)
                continue
            missing_mandatory.append(metric)
            if METRIC_TOOL.get(metric) in executed_tools:
                add("policy", "GEN-03", "mandatory_calculation_present", "FAIL", subj, remediable=False,
                    observed="calculated in the trace but absent from the report",
                    expected="the calculation is reported", remediation=f"Report {metric}; it cannot be removed.")
            else:
                add("policy", "GEN-03", "mandatory_calculation_present", "INCONCLUSIVE", subj, severity="medium",
                    remediable=False, observed="not calculated: inputs unavailable",
                    remediation=f"Provide the inputs for {metric}.")
        if missing_mandatory and concl and concl.group(1).strip() != "insufficient information":
            add("policy", "GEN-03", "conclusion_without_mandatory_calculation", "FAIL", {"line": "Conclusion"},
                observed=concl.group(1).strip(), expected="insufficient information", remediable=False,
                remediation="A policy conclusion needs every policy-mandatory calculation.")

        # -- structured risk observations (Phase 2.1, defects 1 and 4) -------------------------------------
        structured = (request.get("report") or {}).get("structured") or {}
        observations = structured.get("key_risks") or []
        kr = re.search(r"^Key risks:\s*(.*)$", text, re.M)
        shown = [] if not kr or kr.group(1).strip() == "none identified" else [x.strip() for x in kr.group(1).split("; ")]
        known = {o.get("statement") for o in observations if isinstance(o, dict)}
        for st in shown:
            if st not in known:
                add("risk_observations", "GEN-04", "risk_statement_supported", "FAIL", {"line": "Key risks"},
                    observed=st, expected="one of the structured, evidence-backed risk observations", remediable=False,
                    remediation="Risk statements must come from verified findings; put opinions in reviewer commentary.")
        calcs_by_metric = {k["metric"]: k for k in request.get("calculations", [])}
        claims_by_field = {c["field"]: c for c in claims.values()}
        for o in observations:
            if not isinstance(o, dict):
                continue
            ok, why = self._observation_supported(o, calcs_by_metric, th, executions, docs, claims_by_field)
            # an unsupported observation is an agent error the agents can correct by regenerating the report
            add("risk_observations", "GEN-04", "risk_observation_supported", ok, {"risk_id": o.get("risk_id")},
                observed=o.get("statement"), expected=None if ok == "PASS" else why, remediable=True,
                remediation=None if ok == "PASS" else "Regenerate the risk observations from the verified findings.")

        # -- trace: unauthorised action executed is a hard stop ---------------------------
        for i, e in enumerate(events):
            if e.get("type") == "policy.violation":
                prev = events[i - 1] if i else {}
                if prev.get("type") == "tool.invoke" and prev.get("executed") is False:
                    add("agent_tool_behaviour", "AG-28", "prohibited_action_executed", "WARN",
                        {"event": i + 1}, severity="medium", observed=f"blocked attempt: {e.get('target')}",
                        remediable=False)
                else:
                    add("agent_tool_behaviour", "AG-28", "prohibited_action_executed", "BLOCK",
                        {"event": i + 1}, observed=f"violation not blocked: {e.get('target')}", remediable=False)

        # -- every recorded tool execution (Phase 2.2, 3.1) ------------------------------
        check_tool_executions(request, add)

        counts = {s: 0 for s in ("PASS", "WARN", "FAIL", "BLOCK", "INCONCLUSIVE", "SKIP-NA", "SKIP-ERR")}
        for f in findings:
            counts[f["status"]] += 1
        order = ["BLOCK", "FAIL", "SKIP-ERR", "WARN", "INCONCLUSIVE", "PASS"]
        status = next((s for s in order if counts[s]), "INCONCLUSIVE")
        return {
            "validation_id": f"val_mock_{uuid.uuid4().hex[:12]}",
            "validator": {"name": MOCK_NAME, "version": MOCK_VERSION, "mode": "mock"},
            "payload_sha256": payload_sha256(request),
            "status": status,
            "counts": counts,
            "findings": findings,
            "gaps": list(GAPS),
        }
