"""The deterministic financial engine: every metric, every edge case, debt schedules, projections, stress tests."""
from decimal import Decimal

import pytest

from creditguard.finance.metrics import (METRICS, Input, amortisation_schedule, annuity_payment, breach, calculate,
                                         compare_periods, project_cash_flows, simple_interest)
from creditguard.finance.stress import DEFAULT_SCENARIOS, Baseline, Scenario, Thresholds, run_scenario, run_scenarios

M = Decimal(1_000_000)


def I(v, cur="EUR", per="FY2025", **kw):  # noqa: E743
    return Input(value=Decimal(str(v)), currency=cur, period=per, **kw)


ATLAS = {"revenue": I(26 * M), "prior_revenue": I(22 * M, per="FY2024"), "ebitda": I(5 * M), "ebit": I("3800000"),
         "interest_expense": I(450000), "total_debt": I(8 * M), "current_assets": I(8 * M),
         "current_liabilities": I(5 * M), "cfads": I("2500000"), "total_debt_service": I(2 * M)}


@pytest.mark.parametrize("metric,expected,presented", [
    ("dscr", "1.250000", "1.25x"),
    ("gross_debt_to_ebitda", "1.600000", "1.60x"),
    ("current_ratio", "1.600000", "1.60x"),
    ("ebitda_margin", "19.230769", "19.2%"),
    ("revenue_growth", "18.181818", "18.2%"),
    ("interest_coverage", "8.444444", "8.44x"),
    ("operating_margin", "14.615385", "14.6%"),
    ("working_capital", "3000000.000000", "3000000"),
])
def test_atlas_ground_truth(metric, expected, presented):
    r = calculate(metric, ATLAS)
    assert r.status == "ok" and r.result == expected and r.presented == presented
    assert r.formula == METRICS[metric].formula and r.formula_version.endswith(".v1")
    assert r.currency == "EUR" and set(r.inputs) == set(METRICS[metric].inputs)


def test_every_metric_has_a_formula_version_and_a_unit():
    assert len(METRICS) == 17
    for m in METRICS.values():
        assert m.formula and m.version.startswith(m.id) and m.unit in ("x", "%", "amount")


@pytest.mark.parametrize("metric,inputs,status", [
    ("dscr", {"cfads": I(1)}, "missing_input"),
    ("dscr", {"cfads": I(1), "total_debt_service": I(0)}, "zero_denominator"),
    ("gross_debt_to_ebitda", {"total_debt": I(5), "ebitda": I(-2)}, "not_meaningful"),
    ("net_debt_to_ebitda", {"total_debt": I(5), "cash": I(1), "ebitda": I(0)}, "zero_denominator"),
    ("debt_to_equity", {"total_debt": I(5), "equity": I(-3)}, "not_meaningful"),
    ("return_on_equity", {"net_income": I(1), "equity": I(-3)}, "not_meaningful"),
    ("dscr", {"cfads": I(1, "USD"), "total_debt_service": I(1)}, "currency_mismatch"),
    ("current_ratio", {"current_assets": I(1), "current_liabilities": I(1, per="FY2024")}, "period_mismatch"),
    ("dscr", {"cfads": I(1, conflicted=True), "total_debt_service": I(1)}, "conflicting_sources"),
    ("revenue_growth", {"revenue": I(5), "prior_revenue": I(0, per="FY2024")}, "zero_denominator"),
])
def test_edge_cases_never_produce_a_number(metric, inputs, status):
    r = calculate(metric, inputs)
    assert r.status == status and r.result is None and r.presented is None


def test_negative_cash_flow_is_a_real_result():
    r = calculate("dscr", {"cfads": I(-500000), "total_debt_service": I(1000000)})
    assert r.status == "ok" and r.result == "-0.500000"
    fcf = calculate("free_cash_flow", {"operating_cash_flow": I(100), "capex": I(250)})
    assert fcf.result == "-150.000000"


def test_net_cash_gives_negative_net_leverage():
    r = calculate("net_debt_to_ebitda", {"total_debt": I(2), "cash": I(5), "ebitda": I(3)})
    assert r.status == "ok" and Decimal(r.result) == Decimal("-1")


def test_remaining_metrics():
    assert calculate("quick_ratio", {"current_assets": I(8), "inventory": I(3), "current_liabilities": I(5)}).result == "1.000000"
    assert calculate("debt_to_equity", {"total_debt": I(8), "equity": I(10)}).result == "0.800000"
    assert calculate("gross_margin", {"gross_profit": I(9), "revenue": I(26)}).presented == "34.6%"
    assert calculate("net_margin", {"net_income": I(2), "revenue": I(26)}).presented == "7.7%"
    assert calculate("return_on_assets", {"net_income": I(2), "total_assets": I(20)}).presented == "10.0%"
    assert calculate("combined_debt_service", {"existing_debt_service": I(1300000),
                                               "proposed_debt_service": I(700000)}).result == "2000000.000000"


def test_policy_breach():
    assert breach(calculate("dscr", ATLAS), Decimal("1.20"), "min") is False
    assert breach(calculate("dscr", ATLAS), Decimal("1.30"), "min") is True
    assert breach(calculate("dscr", {"cfads": I(1)}), Decimal("1.2"), "min") is None


def test_amortisation_matches_the_debt_schedule_and_repays_exactly():
    pay = annuity_payment(Decimal(3 * M), Decimal("5.2"), 5)
    assert pay == Decimal("696759.73")  # the Atlas debt schedule states EUR 700k (rounded)
    rows = amortisation_schedule(Decimal(3 * M), Decimal("5.2"), 5)
    assert len(rows) == 5 and Decimal(rows[-1].closing_balance) == 0
    assert sum(Decimal(r.principal) for r in rows) == Decimal(3 * M)
    assert annuity_payment(Decimal(1000), Decimal(0), 4) == Decimal("250.00")
    assert simple_interest(Decimal(3 * M), Decimal("5.2")) == Decimal("156000.00")


def test_history_and_projection_are_deterministic():
    cmp = compare_periods({"FY2023": Decimal(20), "FY2024": Decimal(22), "FY2025": Decimal(26)})
    assert [c.change_pct for c in cmp] == [None, "10.0", "18.2"]
    rows = project_cash_flows(Decimal(2500000), [Decimal(-10), Decimal(5)], [Decimal(2000000), Decimal(2000000)])
    assert [r.dscr for r in rows] == ["1.13", "1.18"] and rows[0].basis == "projected scenario"
    assert project_cash_flows(Decimal(1), [Decimal(1)], [Decimal(1)]) == project_cash_flows(Decimal(1), [Decimal(1)], [Decimal(1)])


ATLAS_BASE = Baseline(currency="EUR", period="FY2025", cfads=Decimal(2500000), total_debt_service=Decimal(2000000),
                      revenue=Decimal(26000000), ebitda=Decimal(5000000), ebit=Decimal(3800000),
                      interest_expense=Decimal(450000), total_debt=Decimal(8000000))
CP1 = Thresholds(dscr_min=Decimal("1.20"), debt_to_ebitda_max=Decimal("3.50"))


def test_default_scenarios_on_atlas():
    out = {r["scenario"]["scenario_id"]: r for r in run_scenarios(ATLAS_BASE, CP1)["results"]}
    assert [s.scenario_id for s in DEFAULT_SCENARIOS] == ["rev-10", "rev-20", "rev-30", "rate+200", "combined"]
    dscr = {k: next(m for m in v["metrics"] if m["metric"] == "dscr")["stressed"] for k, v in out.items()}
    # revenue -10%: EBITDA and CFADS fall by 26M x 10% x 40% = 1.04M -> CFADS 1.46M / 2.0M
    assert dscr["rev-10"] == "0.73" and out["rev-10"]["deltas"]["cfads"] == "-1040000.00"
    # +200 bps on 8M of debt: +160k debt service -> 2.5M / 2.16M
    assert dscr["rate+200"] == "1.16" and out["rate+200"]["breaches"]
    assert all(r["basis"] == "projected scenario" for r in out.values())


def test_scenarios_are_reproducible_and_configurable():
    s = Scenario(scenario_id="custom", name="EBITDA -15%, capex +200k", ebitda_change_pct=Decimal(-15),
                 capex_increase=Decimal(200000))
    a, b = run_scenario(ATLAS_BASE, s, CP1), run_scenario(ATLAS_BASE, s, CP1)
    assert a == b
    # EBITDA -750k, capex -200k -> CFADS 1.55M / 2.0M = 0.78 (breach)
    assert next(m for m in a.metrics if m.metric == "dscr").stressed == "0.78" and a.breaches


def test_stress_without_optional_inputs_reports_missing_not_zero():
    base = Baseline(currency="EUR", period="FY2025", cfads=Decimal(100), total_debt_service=Decimal(80))
    r = run_scenario(base, DEFAULT_SCENARIOS[0], CP1)
    ic = next(m for m in r.metrics if m.metric == "interest_coverage")
    assert ic.stressed is None and ic.status == "missing_input"
