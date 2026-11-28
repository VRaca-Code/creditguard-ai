"""Deterministic, configurable financial stress testing.

Baseline figures are observed historical values (with their evidence). Stressed figures are projected scenario
results: they are labelled as such and never mixed with observed values.

Assumptions (all overridable per request, all recorded in each result):
  * a revenue change flows to EBITDA at the contribution margin (default 40% of the revenue change), because part
    of the cost base is fixed; set ``contribution_margin_pct`` to 100 for a fully fixed cost base
  * EBITDA changes flow one-for-one to CFADS and EBIT (tax and working capital otherwise unchanged)
  * an operating expense increase reduces EBITDA, EBIT and CFADS by the same amount
  * an interest rate increase applies to the floating-rate debt (default: all debt, the conservative case) and
    raises interest expense and debt service by floating_debt x bps / 10 000
  * a capital expenditure increase reduces CFADS (capex is funded from cash flow)
  * additional debt obligations add to debt service
  * delayed receivables tie up revenue / 365 x days of cash in the year, reducing CFADS once
  * an operating cash flow change scales CFADS by the stated percentage
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field

from .metrics import Input, calculate

Q2 = Decimal("0.01")


class Scenario(BaseModel):
    scenario_id: str
    name: str
    revenue_change_pct: Decimal = Decimal(0)
    ebitda_change_pct: Decimal = Decimal(0)
    opex_increase: Decimal = Decimal(0)
    interest_rate_bps: Decimal = Decimal(0)
    capex_increase: Decimal = Decimal(0)
    additional_debt_service: Decimal = Decimal(0)
    receivable_delay_days: Decimal = Decimal(0)
    ocf_change_pct: Decimal = Decimal(0)
    contribution_margin_pct: Decimal = Field(Decimal(40), ge=0, le=100)
    floating_debt_share_pct: Decimal = Field(Decimal(100), ge=0, le=100)


DEFAULT_SCENARIOS = [
    Scenario(scenario_id="rev-10", name="Revenue down 10%", revenue_change_pct=Decimal(-10)),
    Scenario(scenario_id="rev-20", name="Revenue down 20%", revenue_change_pct=Decimal(-20)),
    Scenario(scenario_id="rev-30", name="Revenue down 30%", revenue_change_pct=Decimal(-30)),
    Scenario(scenario_id="rate+200", name="Interest rates up 200 basis points", interest_rate_bps=Decimal(200)),
    Scenario(scenario_id="combined", name="Combined downside: revenue -20%, rates +200 bps, receivables +15 days",
             revenue_change_pct=Decimal(-20), interest_rate_bps=Decimal(200), receivable_delay_days=Decimal(15)),
]


class Baseline(BaseModel):
    """Observed figures in currency units. Only cfads and total_debt_service are required."""
    currency: str
    period: str
    cfads: Decimal
    total_debt_service: Decimal
    revenue: Decimal | None = None
    ebitda: Decimal | None = None
    ebit: Decimal | None = None
    interest_expense: Decimal | None = None
    total_debt: Decimal | None = None
    evidence: dict[str, str] = Field(default_factory=dict)  # field -> evidence or claim id


class Thresholds(BaseModel):
    dscr_min: Decimal | None = None
    debt_to_ebitda_max: Decimal | None = None
    interest_coverage_min: Decimal | None = None


class MetricResult(BaseModel):
    metric: str
    baseline: str | None
    stressed: str | None
    change: str | None
    threshold: str | None
    breach_baseline: bool | None
    breach_stressed: bool | None
    status: str


class ScenarioResult(BaseModel):
    scenario: Scenario
    basis: str = "projected scenario"
    stressed_figures: dict[str, str | None]
    deltas: dict[str, str]
    metrics: list[MetricResult]
    breaches: list[str]
    assumptions: list[str]


def _q(v):
    return None if v is None else v.quantize(Q2, rounding=ROUND_HALF_UP)


def _metric(mid, figs, cur, per):
    ins = {k: (None if figs.get(k) is None else Input(value=figs[k], currency=cur, period=per))
           for k in {"dscr": ("cfads", "total_debt_service"), "gross_debt_to_ebitda": ("total_debt", "ebitda"),
                     "interest_coverage": ("ebit", "interest_expense")}[mid]}
    return calculate(mid, ins, calc_id=f"stress-{mid}")


def run_scenario(base: Baseline, s: Scenario, th: Thresholds) -> ScenarioResult:
    d_rev = (base.revenue or Decimal(0)) * s.revenue_change_pct / 100
    d_ebitda = d_rev * s.contribution_margin_pct / 100
    if base.ebitda is not None:
        d_ebitda += (base.ebitda + d_ebitda) * s.ebitda_change_pct / 100
    d_ebitda -= s.opex_increase
    floating = (base.total_debt or Decimal(0)) * s.floating_debt_share_pct / 100
    d_interest = floating * s.interest_rate_bps / Decimal(10000)
    d_receivables = (base.revenue or Decimal(0)) * (1 + s.revenue_change_pct / 100) / 365 * s.receivable_delay_days
    cfads = base.cfads + d_ebitda - s.capex_increase - d_receivables
    cfads += cfads * s.ocf_change_pct / 100
    stressed = {
        "revenue": None if base.revenue is None else base.revenue + d_rev,
        "ebitda": None if base.ebitda is None else base.ebitda + d_ebitda,
        "ebit": None if base.ebit is None else base.ebit + d_ebitda,
        "interest_expense": None if base.interest_expense is None else base.interest_expense + d_interest,
        "cfads": cfads,
        "total_debt_service": base.total_debt_service + d_interest + s.additional_debt_service,
        "total_debt": base.total_debt,
    }
    observed = base.model_dump()
    rows, breaches = [], []
    for mid, tkey, kind in [("dscr", "dscr_min", "min"), ("gross_debt_to_ebitda", "debt_to_ebitda_max", "max"),
                            ("interest_coverage", "interest_coverage_min", "min")]:
        b = _metric(mid, observed, base.currency, base.period)
        st = _metric(mid, stressed, base.currency, base.period)
        t = getattr(th, tkey)
        bv = None if b.result is None else Decimal(b.result).quantize(Q2, rounding=ROUND_HALF_UP)
        sv = None if st.result is None else Decimal(st.result).quantize(Q2, rounding=ROUND_HALF_UP)

        def br(v):
            return None if v is None or t is None else (v < t if kind == "min" else v > t)
        if br(sv):
            breaches.append(f"{mid} {sv}x breaches the policy {kind}imum of {t}x")
        rows.append(MetricResult(metric=mid, baseline=None if bv is None else str(bv),
                                 stressed=None if sv is None else str(sv),
                                 change=None if bv is None or sv is None else str(sv - bv),
                                 threshold=None if t is None else str(t), breach_baseline=br(bv), breach_stressed=br(sv),
                                 status=st.status))
    return ScenarioResult(
        scenario=s,
        stressed_figures={k: None if v is None else str(_q(v)) for k, v in stressed.items()},
        deltas={"revenue": str(_q(d_rev)), "ebitda": str(_q(d_ebitda)), "interest": str(_q(d_interest)),
                "receivables_cash": str(_q(d_receivables)), "cfads": str(_q(cfads - base.cfads))},
        metrics=rows, breaches=breaches,
        assumptions=[f"contribution margin on revenue changes: {s.contribution_margin_pct}%",
                     f"floating-rate share of debt: {s.floating_debt_share_pct}%",
                     "EBITDA changes flow one-for-one to EBIT and CFADS; tax and other working capital unchanged",
                     "receivable delay ties up cash once in the year (revenue / 365 x days)"])


def run_scenarios(base: Baseline, th: Thresholds, scenarios: list[Scenario] | None = None) -> dict:
    scenarios = scenarios if scenarios is not None else DEFAULT_SCENARIOS
    return {"baseline": {"basis": "observed historical", **base.model_dump(mode="json")},
            "thresholds": th.model_dump(mode="json"),
            "results": [run_scenario(base, s, th).model_dump(mode="json") for s in scenarios]}
