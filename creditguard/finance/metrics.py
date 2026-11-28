"""Financial metrics with full calculation records.

Each metric declares its formula, version, inputs, unit and the conditions under which it is not meaningful. A
calculation returns a ``CalculationRecord`` whatever happens: a missing input, a zero denominator, a negative
EBITDA or equity, mixed currencies or periods produce a record with a status and no result, never a guessed number.

Conventions:
  * amounts are in currency units (the source scale already applied); the record keeps each input's scale
  * the stored result has 6 decimal places (ROUND_HALF_UP); presentation rounds ratios to 2 and percentages to 1
  * ratios (unit ``x``) and percentages (unit ``%``) are different units and are never interchanged
  * currencies are never assumed equal; inputs in different currencies need an approved FX conversion first
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Literal

from pydantic import BaseModel, Field

SIX = Decimal("0.000001")
Status = Literal["ok", "missing_input", "zero_denominator", "not_meaningful", "currency_mismatch",
                 "period_mismatch", "conflicting_sources"]
Unit = Literal["x", "%", "amount"]


class Input(BaseModel):
    """One calculation input, with its provenance."""
    value: Decimal
    currency: str | None = None
    period: str | None = None
    scale: str = "units"
    evidence_id: str | None = None
    conflicted: bool = False


class CalculationRecord(BaseModel):
    calc_id: str
    metric: str
    name: str
    formula: str
    formula_version: str
    unit: Unit
    inputs: dict[str, dict]
    currency: str | None
    period: str | None
    result: str | None = Field(None, description="6 decimal places, ROUND_HALF_UP; None unless status is ok")
    presented: str | None = None
    rounding: str = "stored at 6 dp ROUND_HALF_UP; ratios shown at 2 dp, percentages at 1 dp, amounts at 0 dp"
    status: Status
    note: str | None = None


@dataclass(frozen=True)
class Metric:
    id: str
    name: str
    formula: str
    version: str
    inputs: tuple[str, ...]
    unit: Unit
    fn: Callable[..., Decimal]
    denominator: str | None = None              # zero -> zero_denominator
    positive_required: tuple[str, ...] = ()     # <= 0 -> not_meaningful (e.g. EBITDA for leverage)
    note: str = ""


def _div(a, b):
    return a / b


METRICS: dict[str, Metric] = {m.id: m for m in [
    Metric("dscr", "Debt service coverage ratio", "cfads / total_debt_service", "dscr.v1",
           ("cfads", "total_debt_service"), "x", _div, denominator="total_debt_service",
           note="total debt service includes the proposed facility where the debt schedule states it"),
    Metric("gross_debt_to_ebitda", "Gross debt to EBITDA", "total_debt / ebitda", "gross_debt_to_ebitda.v1",
           ("total_debt", "ebitda"), "x", _div, denominator="ebitda", positive_required=("ebitda",),
           note="not meaningful when EBITDA is zero or negative"),
    Metric("net_debt_to_ebitda", "Net debt to EBITDA", "(total_debt - cash) / ebitda", "net_debt_to_ebitda.v1",
           ("total_debt", "cash", "ebitda"), "x", lambda d, c, e: (d - c) / e, denominator="ebitda",
           positive_required=("ebitda",), note="net debt can be negative (net cash); EBITDA must be positive"),
    Metric("interest_coverage", "Interest coverage", "ebit / interest_expense", "interest_coverage.v1",
           ("ebit", "interest_expense"), "x", _div, denominator="interest_expense"),
    Metric("current_ratio", "Current ratio", "current_assets / current_liabilities", "current_ratio.v1",
           ("current_assets", "current_liabilities"), "x", _div, denominator="current_liabilities"),
    Metric("quick_ratio", "Quick ratio", "(current_assets - inventory) / current_liabilities", "quick_ratio.v1",
           ("current_assets", "inventory", "current_liabilities"), "x", lambda a, i, l: (a - i) / l,
           denominator="current_liabilities"),
    Metric("debt_to_equity", "Debt to equity", "total_debt / equity", "debt_to_equity.v1",
           ("total_debt", "equity"), "x", _div, denominator="equity", positive_required=("equity",),
           note="not meaningful with zero or negative equity"),
    Metric("ebitda_margin", "EBITDA margin", "ebitda / revenue * 100", "ebitda_margin.v1",
           ("ebitda", "revenue"), "%", lambda e, r: e / r * 100, denominator="revenue", positive_required=("revenue",)),
    Metric("gross_margin", "Gross profit margin", "gross_profit / revenue * 100", "gross_margin.v1",
           ("gross_profit", "revenue"), "%", lambda g, r: g / r * 100, denominator="revenue",
           positive_required=("revenue",)),
    Metric("operating_margin", "Operating profit margin", "ebit / revenue * 100", "operating_margin.v1",
           ("ebit", "revenue"), "%", lambda e, r: e / r * 100, denominator="revenue", positive_required=("revenue",)),
    Metric("net_margin", "Net profit margin", "net_income / revenue * 100", "net_margin.v1",
           ("net_income", "revenue"), "%", lambda n, r: n / r * 100, denominator="revenue",
           positive_required=("revenue",)),
    Metric("revenue_growth", "Revenue growth", "(revenue - prior_revenue) / prior_revenue * 100",
           "revenue_growth.v1", ("revenue", "prior_revenue"), "%", lambda r, p: (r - p) / p * 100,
           denominator="prior_revenue", positive_required=("prior_revenue",)),
    Metric("working_capital", "Working capital", "current_assets - current_liabilities", "working_capital.v1",
           ("current_assets", "current_liabilities"), "amount", lambda a, l: a - l),
    Metric("free_cash_flow", "Free cash flow", "operating_cash_flow - capex", "free_cash_flow.v1",
           ("operating_cash_flow", "capex"), "amount", lambda o, c: o - c,
           note="capex is a positive outflow amount"),
    Metric("return_on_assets", "Return on assets", "net_income / total_assets * 100", "return_on_assets.v1",
           ("net_income", "total_assets"), "%", lambda n, a: n / a * 100, denominator="total_assets",
           positive_required=("total_assets",), note="year-end total assets (no averaging)"),
    Metric("return_on_equity", "Return on equity", "net_income / equity * 100", "return_on_equity.v1",
           ("net_income", "equity"), "%", lambda n, e: n / e * 100, denominator="equity",
           positive_required=("equity",), note="year-end equity; not meaningful with zero or negative equity"),
    Metric("combined_debt_service", "Combined debt service", "existing_debt_service + proposed_debt_service",
           "combined_debt_service.v1", ("existing_debt_service", "proposed_debt_service"), "amount",
           lambda e, p: e + p),
]}


def _present(v: Decimal, unit: Unit) -> str:
    if unit == "x":
        return f"{v.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}x"
    if unit == "%":
        return f"{v.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"
    return str(v.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def calculate(metric_id: str, inputs: dict[str, Input | None], *, calc_id: str | None = None) -> CalculationRecord:
    m = METRICS[metric_id]
    given = {k: v for k, v in inputs.items() if v is not None and k in m.inputs}
    rec = dict(calc_id=calc_id or f"calc_{uuid.uuid4().hex[:10]}", metric=m.id, name=m.name, formula=m.formula,
               formula_version=m.version, unit=m.unit,
               inputs={k: {**v.model_dump(mode="json")} for k, v in given.items()}, currency=None, period=None)

    def out(status, note=None, result=None, currency=None, period=None):
        return CalculationRecord(**{**rec, "currency": currency, "period": period}, status=status,
                                 note=note or (m.note or None),
                                 result=None if result is None else str(result.quantize(SIX, rounding=ROUND_HALF_UP)),
                                 presented=None if result is None else _present(result, m.unit))

    missing = [k for k in m.inputs if k not in given]
    if missing:
        return out("missing_input", f"missing: {', '.join(missing)}; the metric is not estimated")
    if any(given[k].conflicted for k in m.inputs):
        return out("conflicting_sources", "an input has conflicting sources; resolve the conflict first")
    currencies = {given[k].currency for k in m.inputs}
    if len(currencies) > 1:
        return out("currency_mismatch", "inputs are in different currencies; convert with an approved rate first")
    if m.id != "revenue_growth":  # growth compares two periods by design
        periods = {given[k].period for k in m.inputs if given[k].period}
        if len(periods) > 1:
            return out("period_mismatch", f"inputs from different periods: {sorted(periods)}")
    currency = currencies.pop()
    period = given[m.inputs[0]].period
    if m.denominator and given[m.denominator].value == 0:
        return out("zero_denominator", f"{m.denominator} is zero", currency=currency, period=period)
    for k in m.positive_required:
        if given[k].value <= 0:
            return out("not_meaningful", f"{k} is {'zero' if given[k].value == 0 else 'negative'}; "
                                         f"{m.name.lower()} is not meaningful", currency=currency, period=period)
    value = m.fn(*(given[k].value for k in m.inputs))
    return out("ok", result=value, currency=currency, period=period)


def breach(record: CalculationRecord, threshold: Decimal, kind: Literal["min", "max"]) -> bool | None:
    """True if the metric breaches the policy threshold; None if there is no result to compare."""
    if record.status != "ok" or record.result is None:
        return None
    v = Decimal(record.result).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return v < threshold if kind == "min" else v > threshold


# -- debt, interest, history and projections -------------------------------------------------------------------

class AmortisationRow(BaseModel):
    year: int
    opening_balance: str
    payment: str
    interest: str
    principal: str
    closing_balance: str


def annuity_payment(principal: Decimal, annual_rate_pct: Decimal, years: int) -> Decimal:
    """Level annual payment; zero rate repays in equal instalments."""
    if years <= 0:
        raise ValueError("years must be positive")
    r = annual_rate_pct / 100
    p = principal / years if r == 0 else principal * r / (1 - (1 + r) ** -years)
    return p.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def amortisation_schedule(principal: Decimal, annual_rate_pct: Decimal, years: int) -> list[AmortisationRow]:
    """Annual annuity schedule; the final payment absorbs rounding so the closing balance is exactly zero."""
    pay = annuity_payment(principal, annual_rate_pct, years)
    r, bal, rows = annual_rate_pct / 100, principal, []
    for y in range(1, years + 1):
        interest = (bal * r).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        payment = pay if y < years else bal + interest
        princ = payment - interest
        close = bal - princ
        rows.append(AmortisationRow(year=y, opening_balance=str(bal), payment=str(payment), interest=str(interest),
                                    principal=str(princ), closing_balance=str(close)))
        bal = close
    return rows


def simple_interest(principal: Decimal, annual_rate_pct: Decimal, years: Decimal = Decimal(1)) -> Decimal:
    return (principal * annual_rate_pct / 100 * years).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Comparison(BaseModel):
    period: str
    value: str
    change: str | None
    change_pct: str | None


def compare_periods(values: dict[str, Decimal]) -> list[Comparison]:
    """Period-on-period changes for one figure, oldest first. A change against zero has no percentage."""
    out, prev = [], None
    for period in sorted(values):
        v = values[period]
        ch = None if prev is None else v - prev
        pct = None if prev in (None, Decimal(0)) else ((v - prev) / abs(prev) * 100).quantize(Decimal("0.1"))
        out.append(Comparison(period=period, value=str(v), change=None if ch is None else str(ch),
                              change_pct=None if pct is None else str(pct)))
        prev = v
    return out


class ProjectionRow(BaseModel):
    year: int
    cfads: str
    debt_service: str
    dscr: str | None
    basis: Literal["projected scenario"] = "projected scenario"


def project_cash_flows(base_cfads: Decimal, growth_pct: list[Decimal], debt_service: list[Decimal]) -> list[ProjectionRow]:
    """CFADS grown by the stated rate each year, against the stated debt service. A projection, not a fact."""
    if len(growth_pct) != len(debt_service):
        raise ValueError("one growth rate and one debt service amount per projected year")
    rows, cf = [], base_cfads
    for y, (g, ds) in enumerate(zip(growth_pct, debt_service), start=1):
        cf = (cf * (1 + g / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        dscr = None if ds == 0 else str((cf / ds).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        rows.append(ProjectionRow(year=y, cfads=str(cf), debt_service=str(ds), dscr=dscr))
    return rows
