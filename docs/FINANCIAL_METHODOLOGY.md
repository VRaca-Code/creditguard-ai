# Financial methodology

Implementation: `creditguard/finance/metrics.py` (formula versions), `creditguard/finance/stress.py`, and the
calculation tools in `creditguard/tools.py`.

## Conventions

- **Arithmetic:** Decimal only. Amounts are in currency units after applying the source scale (thousands,
  millions and billions are detected from the document header).
- **Stored results:** 6 decimal places (ROUND_HALF_UP). Presentation rounds ratios to 2 places and percentages to
  1.
- **Units:** ratios (`x`) and percentages (`%`) are never interchanged.
- **Currency:** never assumed equal. Conversion only with an approved FX rate with provenance
  (`FX_RATES_FILE`); otherwise the calculation is refused.
- **Missing inputs:** an input that is missing, conflicted, from the wrong period or unusable produces a record
  with a status and **no result**. Nothing is estimated.
- **Accounting negatives** in brackets, `(1,200)`, are read as negative (defect D1).

## Metrics (version `<id>.v1`)

| Metric | Formula | Not meaningful when |
| --- | --- | --- |
| DSCR | cfads / total_debt_service (total debt service includes the proposed facility where stated) | debt service 0 |
| Gross debt / EBITDA | total_debt / ebitda | EBITDA ≤ 0 (defect D2) |
| Net debt / EBITDA | (total_debt − cash) / ebitda | EBITDA ≤ 0 |
| Interest coverage | ebit / interest_expense | interest 0 |
| Current ratio | current_assets / current_liabilities | liabilities 0 |
| Quick ratio | (current_assets − inventory) / current_liabilities | liabilities 0 |
| Debt / equity | total_debt / equity | equity ≤ 0 |
| EBITDA, gross, operating, net margin | metric / revenue × 100 | revenue ≤ 0 |
| Revenue growth | (revenue − prior) / prior × 100 | prior ≤ 0 |
| Working capital | current_assets − current_liabilities | |
| Free cash flow | operating_cash_flow − capex | |
| ROA, ROE | net_income / total_assets or equity × 100 (year-end) | denominator ≤ 0 |
| Combined debt service | existing + proposed | |

Loan amortisation (annuity), simple interest, period comparisons and cash-flow projections are in the same
module. Each calculation record holds:
- id, metric, formula and version
- inputs, with value, currency, period, scale and evidence
- result, rounding and status

## Atlas Manufacturing FY2025 (synthetic, verified by tests)

| Figure | Value |
| --- | --- |
| Revenue | EUR 26.0m |
| EBITDA | EUR 5.0m |
| Debt | EUR 8.0m |
| CFADS | EUR 2.5m |
| Debt service | EUR 2.0m |
| DSCR | 1.25x |
| Debt / EBITDA | 1.60x |
| Current ratio | 1.60x |
| EBITDA margin | 19.2% |
| Revenue growth | 18.2% |

## Stress testing

Default scenarios: revenue −10%, −20% and −30%; rates +200 bps; a combined case (−20%, +200 bps, receivables
+15 days).

Every assumption is overridable and recorded with the result:
- contribution margin 40%
- floating-rate share 100%
- EBITDA changes flow one-for-one to CFADS
- capex is funded from cash flow
- delayed receivables tie up revenue / 365 × days

Baseline values are labelled *observed historical*; stressed values *projected scenario*.
