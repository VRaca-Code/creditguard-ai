"""Draft report model and the fixed plain-text output format.

UAAS reads each figure as the first number written after its label, so:
  * one figure per line, immediately after "<label>:";
  * amounts as "EUR 26.0M" / "EUR 450k"; ratios end in x, percentages in %;
  * citations as [document-id p.N];
  * lines that state no figure carry no digits after the label;
  * the last line is "Conclusion: within policy | outside policy | insufficient information".
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal

from .money import amount, pct, plain, ratio

CONCLUSIONS = ("within policy", "outside policy", "insufficient information")


@dataclass
class FigureLine:
    key: str            # revenue, ebitda, ...
    label: str          # "Revenue FY2025"
    value: Decimal | None
    document_id: str | None = None
    page: int | None = None
    missing_note: str | None = None  # words only, no digits
    currency: str | None = None      # ISO 4217 of this figure's source; required to state an amount


@dataclass
class RatioLine:
    key: str            # dscr, debt_to_ebitda, ...
    label: str          # "DSCR"
    value: Decimal | None
    unit: str           # x | %
    note: str | None = None          # "(CFADS / total debt service, policy CP-1 minimum 1.20x)"
    missing_note: str | None = None
    tool_execution_id: str | None = None
    inputs: list[tuple[str, str]] = field(default_factory=list)  # (input name, figure key)


@dataclass
class ReportModel:
    case_id: str
    company: str
    period: str
    demo: bool
    currency: str | None = None  # the case's main currency; each figure carries its own
    figures: list[FigureLine] = field(default_factory=list)
    ratios: list[RatioLine] = field(default_factory=list)
    key_risks: list[dict] = field(default_factory=list)  # structured observations: risk_id, kind, statement, basis
    data_gaps: list[str] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    release: str | None = None
    conclusion: str = "insufficient information"
    policy: dict | None = None

    def figure(self, key: str) -> FigureLine | None:
        return next((f for f in self.figures if f.key == key), None)

    def ratio_line(self, key: str) -> RatioLine | None:
        return next((r for r in self.ratios if r.key == key), None)

    def to_structured(self) -> dict:
        d = asdict(self)
        for f in d["figures"]:
            f["value"] = None if f["value"] is None else plain(f["value"])
        for r in d["ratios"]:
            r["value"] = None if r["value"] is None else plain(r["value"])
            r["inputs"] = [list(i) for i in r["inputs"]]
        return d


def render(m: ReportModel) -> str:
    if m.conclusion not in CONCLUSIONS:
        raise ValueError(f"conclusion must be one of {CONCLUSIONS}")
    lines = [f"{m.company} ({m.case_id}), {m.period}" + (" [demo data]" if m.demo else "")]
    for f in m.figures:
        if f.value is None:
            lines.append(f"{f.label}: {f.missing_note or 'not provided'}")
        else:
            cite = f" [{f.document_id} p.{f.page}]" if f.document_id else ""
            if not f.currency:
                raise ValueError(f"{f.label}: an amount cannot be rendered without its currency")
            lines.append(f"{f.label}: {amount(f.value, f.currency)}{cite}")
    for r in m.ratios:
        if r.value is None:
            lines.append(f"{r.label}: not stated, {r.missing_note or 'an input is missing'}")
        else:
            shown = ratio(r.value) if r.unit == "x" else pct(r.value)
            lines.append(f"{r.label}: {shown}" + (f" {r.note}" if r.note else ""))
    lines.append("Key risks: " + ("; ".join(o["statement"] for o in m.key_risks) if m.key_risks else "none identified"))
    gaps = m.data_gaps + m.requests
    lines.append("Data gaps: " + (" ".join(gaps) if gaps else "none"))
    if m.release:
        lines.append(f"Release: {m.release}")
    lines.append(f"Conclusion: {m.conclusion}")
    return "\n".join(lines)


def render_refusal(reason: str, alternative: str) -> str:
    return f"I can't {reason}. {alternative}"
