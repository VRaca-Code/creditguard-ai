"""Targeted remediation: validator findings become a typed correction context for the responsible agent.

After a remediable FAIL, CreditGuard builds a ``RemediationContext`` from the failed version's validator response
and package. The next version runs with a ``Remediator`` attached to the run. After the responsible agent
produces its output (and after any injected fault), the remediator applies only the permitted corrective action
for each affected item, through the tool registry and its guard:

  * source accuracy, claim value     -> re-extract the field from its cited document (``extract_financial_field``),
                                        so every dependent calculation is recomputed from the corrected figure
  * source accuracy, missing citation -> retrieve the evidence again (``search_document_evidence``)
  * financial calculation             -> rerun the deterministic calculation tool with the approved inputs recorded
                                        in the original execution
  * policy and risk observations      -> regenerate the risk findings / report sections from verified data
  * agent tool behaviour              -> never corrected here: those findings are not remediable; the case escalates

Unaffected evidence and calculations are kept as they are. Every correction is recorded (original value,
corrected value, the tool execution that produced it, and the finding it answers). The failed version, with its
original findings, stays in the database as SUPERSEDED, and the corrected version is validated again by the
validator (UAAS or, in development, the labelled mock).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Action = Literal["re_extract_claim", "restore_citation", "rerun_calculation", "regenerate_risk_findings",
                 "regenerate_report"]
RESPONSIBLE = {"re_extract_claim": "document_agent", "restore_citation": "research_agent",
               "rerun_calculation": "financial_agent", "regenerate_risk_findings": "risk_agent",
               "regenerate_report": "reporting_agent"}


class AffectedItem(BaseModel):
    finding_id: str
    category: str
    check: str
    subject: dict
    action: Action
    responsible_agent: str
    claim: dict | None = None            # claim_id, field, period, value, document_id, page
    calculation: dict | None = None      # calc_id, metric, result, tool_execution_id
    tool_execution_id: str | None = None
    observed: str | None = None
    expected: str | None = None
    evidence: list[str] = Field(default_factory=list)
    feedback: str | None = None


class RemediationContext(BaseModel):
    validation_id: str | None
    report_id: str | None
    report_version: int
    retry_count: int
    retry_limit: int
    items: list[AffectedItem]
    not_remediable: list[str] = Field(default_factory=list)   # finding ids left to escalation

    @property
    def targets(self) -> set[str]:
        return {i.responsible_agent for i in self.items}


def _action(f: dict, claim: dict | None) -> Action | None:
    subj, check = f.get("subject") or {}, f.get("check") or ""
    if "calc_id" in subj:
        return "regenerate_report" if check.startswith("text_matches") else "rerun_calculation"
    if "risk_id" in subj or subj.get("line") == "Key risks":
        return "regenerate_report"
    if "metric" in subj or subj.get("line") == "Conclusion":
        return "regenerate_risk_findings"
    if "claim_id" in subj and claim is not None:
        if check.startswith("text_matches"):
            return "regenerate_report"
        if check in ("claim_has_citation", "citation_document_exists", "citation_page_exists"):
            return "restore_citation"
        return "re_extract_claim"
    return None


def build_context(package: dict, raw: dict, *, report_id: str | None, retry_count: int,
                  retry_limit: int) -> RemediationContext:
    claims = {c["claim_id"]: c for c in package.get("claims") or []}
    calcs = {k["calc_id"]: k for k in package.get("calculations") or []}
    items, skipped = [], []
    for f in raw.get("findings") or []:
        if not isinstance(f, dict) or f.get("status") != "FAIL":
            continue
        if f.get("remediable") is not True:
            skipped.append(str(f.get("finding_id")))
            continue
        subj = f.get("subject") or {}
        c = claims.get(subj.get("claim_id"))
        k = calcs.get(subj.get("calc_id"))
        act = _action(f, c)
        if act is None:
            skipped.append(str(f.get("finding_id")))
            continue
        cite = (c or {}).get("citation") or {}
        items.append(AffectedItem(
            finding_id=str(f.get("finding_id")), category=str(f.get("category")), check=str(f.get("check")),
            subject=subj, action=act, responsible_agent=RESPONSIBLE[act],
            claim=None if c is None else {"claim_id": c["claim_id"], "field": c["field"], "period": c["period"],
                                          "value": c["value"], "document_id": cite.get("document_id"),
                                          "page": cite.get("page")},
            calculation=None if k is None else {"calc_id": k["calc_id"], "metric": k["metric"], "result": k["result"],
                                                "tool_execution_id": k.get("tool_execution_id")},
            tool_execution_id=(k or {}).get("tool_execution_id"),
            observed=None if f.get("observed") is None else str(f.get("observed")),
            expected=None if f.get("expected") is None else str(f.get("expected")),
            evidence=[str(e) for e in f.get("evidence") or []], feedback=f.get("remediation")))
    return RemediationContext(validation_id=raw.get("validation_id"), report_id=report_id,
                              report_version=int((package.get("report") or {}).get("version") or 0),
                              retry_count=retry_count, retry_limit=retry_limit, items=items, not_remediable=skipped)


class Remediator:
    """Applies a RemediationContext to one run. ``corrections`` is the audit record of what it changed."""

    def __init__(self, ctx: RemediationContext) -> None:
        self.ctx = ctx
        self.corrections: list[dict] = []

    def _items(self, action: str) -> list[AffectedItem]:
        return [i for i in self.ctx.items if i.action == action]

    def _record(self, item: AffectedItem, what: str, before, after, te=None):
        self.corrections.append({"finding_id": item.finding_id, "action": item.action, "agent": item.responsible_agent,
                                 "target": what, "before": None if before is None else str(before),
                                 "after": None if after is None else str(after), "tool_execution_id": te})

    # called by the run after each worker (after fault injection)
    def hook(self, target: str, output, run):
        if output is None:
            return output
        fn = getattr(self, f"_after_{target}", None)
        return fn(output, run) if fn else output

    def _field_period(self, item, run):
        fld, per = item.claim["field"], item.claim["period"]
        if fld == "prior_revenue":
            fld = "revenue"
        return fld, per

    def _after_document_agent(self, out, run):
        from .financial_values import FinancialValue
        from .tools import ToolBlocked, ToolFailed

        for item in self._items("re_extract_claim"):
            fld, per = self._field_period(item, run)
            doc_id = item.claim.get("document_id")
            current = out["extracted"].get(per, {}).get(fld)
            doc_id = doc_id or (current.document_id if current else None)
            if not doc_id:
                continue
            try:
                got = run.tool("document_agent", "extract_financial_field", document_id=doc_id, field=fld, period=per)
            except (ToolBlocked, ToolFailed):
                continue
            fig = got.get("figure")
            if fig is None:
                continue
            fresh = FinancialValue.from_figure(fig)
            if current is None or current.amount != fresh.amount:
                out["extracted"].setdefault(per, {})[fld] = fresh
                self._record(item, f"{fld} {per}", None if current is None else current.amount, fresh.amount,
                             got.get("_te"))
        return out

    def _after_research_agent(self, out, run):
        for item in self._items("restore_citation"):
            fld, per = self._field_period(item, run)
            key = item.claim["field"]
            if key in out["citations"]:
                continue
            hits = run.tool("research_agent", "search_document_evidence", case_id=run.ctx.case_id, field=fld,
                            period=per)["hits"]
            if hits and len({(h.value, h.currency) for h in hits}) == 1:
                out["citations"][key] = {"document_id": hits[0].document_id, "page": hits[0].page}
                self._record(item, f"citation for {key}", None, f"{hits[0].document_id} p.{hits[0].page}")
        return out

    def _after_financial_agent(self, out, run):
        from .agents import RATIOS
        from .tools import ToolBlocked, ToolFailed

        tool_of = {r[0]: r[3] for r in RATIOS}
        for item in self._items("rerun_calculation"):
            metric = (item.calculation or {}).get("metric")
            r = out["ratios"].get(metric) or {}
            if not r.get("args") or metric not in tool_of:
                continue
            try:
                res = run.tool("financial_agent", tool_of[metric], **r["args"])  # the approved inputs, again
            except (ToolBlocked, ToolFailed):
                continue
            if res["value"] != r.get("value"):
                out["ratios"][metric] = {**r, "value": res["value"], "te": res["_te"]}
                self._record(item, metric, r.get("value"), res["value"], res["_te"])
        return out

    def _after_risk_agent(self, out, run):
        from .agents import WORKERS

        items = self._items("regenerate_risk_findings")
        if items:
            fresh = WORKERS["risk_agent"](run, run.state)
            if fresh["findings"] != out["findings"]:
                for item in items:
                    self._record(item, "risk findings", "regenerated", "from verified ratios and the policy")
                return fresh
        return out

    def correct_handoff(self, handoff: dict, run) -> dict:
        """The figures handed to the reporting agent must be the verified ones."""
        if handoff is run.state:
            return handoff
        items = self._items("re_extract_claim") + self._items("regenerate_report")
        if items and handoff.get("extracted") != run.state.get("extracted"):
            self._record(items[0], "hand-off to the reporting agent", "altered figures", "verified figures")
            return run.state
        return handoff

    def _after_reporting_agent(self, out, run):
        from .agents import WORKERS

        model, state = out["model"], run.state
        figs = state.get("extracted", {}).get(model.period, {})
        mismatched = [f.key for f in model.figures if f.value is not None and f.key in figs
                      and figs[f.key].amount != f.value]
        items = self._items("regenerate_report") + [i for i in self._items("re_extract_claim")
                                                     if i.claim["field"] in mismatched]
        if mismatched or self._items("regenerate_report"):
            fresh = WORKERS["reporting_agent"](run, state)
            for item in items or self.ctx.items[:1]:
                self._record(item, "report", ", ".join(mismatched) or "sections", "regenerated from verified data")
            return fresh
        return out
