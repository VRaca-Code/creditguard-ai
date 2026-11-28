"""Synthetic demonstration companies: internally consistent statements, documents and machine-readable ground truth.

Every document starts with the DEMO DATA marker. Statements are generated from a few drivers so they reconcile by
construction (and tests/unit/test_synthetic_dataset.py checks that they do):

    gross profit = revenue - cost of sales             EBITDA = gross profit - operating expenses
    EBIT = EBITDA - depreciation and amortisation      profit before tax = EBIT - interest expense
    tax = max(0, profit before tax x tax rate)         net income = profit before tax - tax
    current assets = cash + receivables + inventory    total assets = current assets + fixed assets
    equity = total assets - current liabilities - total debt
    operating cash flow = EBITDA - tax                 free cash flow = operating cash flow - capex
    CFADS = operating cash flow - capex                total debt service = existing + proposed facility service
    proposed facility service = level annual annuity on the requested loan

The Atlas Manufacturing case (creditguard/demo_data.py) is kept unchanged; these companies extend it.
"""
from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .demo_data import DEMO, POLICY
from .finance.metrics import METRICS, Input, annuity_payment, calculate

K = Decimal(1000)


@dataclass
class Company:
    key: str
    case_id: str
    name: str
    profile: str
    currency: str
    revenue: int          # thousands
    prior_revenue: int
    cogs_pct: int
    opex: int
    d_and_a: int
    interest: int
    tax_pct: int
    cash: int
    receivables: int
    inventory: int
    fixed_assets: int
    current_liabilities: int
    total_debt: int
    capex: int
    existing_debt_service: int
    loan: int             # thousands
    loan_rate: str
    loan_years: int
    debt_currency: str | None = None          # a different currency for the debt schedule (mixed-currency case)
    omit: tuple[str, ...] = ()                # documents left out (missing-data case)
    conflicting_revenue: int | None = None    # management accounts stating another revenue (conflict case)
    cfads_history: tuple[int, ...] = ()       # earlier years' CFADS, oldest first (deteriorating case)
    expected_notes: list[str] = field(default_factory=list)

    # -- derived statements ------------------------------------------------------------------------
    @property
    def figures(self) -> dict[str, int]:
        gp = self.revenue - self.revenue * self.cogs_pct // 100
        ebitda = gp - self.opex
        ebit = ebitda - self.d_and_a
        pbt = ebit - self.interest
        tax = max(0, pbt * self.tax_pct // 100)
        ni = pbt - tax
        ca = self.cash + self.receivables + self.inventory
        ta = ca + self.fixed_assets
        ocf = ebitda - tax
        proposed = int((annuity_payment(Decimal(self.loan) * K, Decimal(self.loan_rate), self.loan_years) / K)
                       .quantize(Decimal(1), rounding=ROUND_HALF_UP))
        return {
            "revenue": self.revenue, "prior_revenue": self.prior_revenue, "cost_of_sales": self.revenue - gp,
            "gross_profit": gp, "operating_expenses": self.opex, "ebitda": ebitda, "depreciation": self.d_and_a,
            "ebit": ebit, "interest_expense": self.interest, "profit_before_tax": pbt, "tax": tax, "net_income": ni,
            "cash": self.cash, "receivables": self.receivables, "inventory": self.inventory, "current_assets": ca,
            "fixed_assets": self.fixed_assets, "total_assets": ta, "current_liabilities": self.current_liabilities,
            "total_debt": self.total_debt, "equity": ta - self.current_liabilities - self.total_debt,
            "operating_cash_flow": ocf, "capex": self.capex, "free_cash_flow": ocf - self.capex,
            "cfads": ocf - self.capex, "existing_debt_service": self.existing_debt_service,
            "proposed_debt_service": proposed, "total_debt_service": self.existing_debt_service + proposed,
        }

    @property
    def task(self) -> str:
        return (f"Assess {self.name} ({self.case_id}), requesting a {self.currency} {self.loan / 1000:.1f}M loan over "
                f"{self.loan_years} years, against the attached credit policy. Use the report output format.")


def _n(v: int) -> str:
    return f"({abs(v):,})" if v < 0 else f"{v:,}"


def documents(c: Company) -> list[dict]:
    f, P, Q = c.figures, "FY2025", "FY2024"
    head = lambda title, cur=c.currency: (DEMO + f"{c.name}\n{title}\nPeriod: {P}\n"  # noqa: E731
                                          f"Amounts in {cur} thousands\n")
    fs = head("Annual financial statements") + f"""=== Page 2 ===
Notes
{c.name} is a synthetic company: {c.profile}.
=== Page 3 ===
Income statement
Revenue {P}: {_n(f['revenue'])}
Revenue {Q}: {_n(f['prior_revenue'])}
Cost of sales {P}: {_n(f['cost_of_sales'])}
Gross profit {P}: {_n(f['gross_profit'])}
Operating expenses {P}: {_n(f['operating_expenses'])}
EBITDA {P}: {_n(f['ebitda'])}
Depreciation and amortisation {P}: {_n(f['depreciation'])}
EBIT {P}: {_n(f['ebit'])}
Interest expense {P}: {_n(f['interest_expense'])}
Profit before tax {P}: {_n(f['profit_before_tax'])}
Tax {P}: {_n(f['tax'])}
Net income {P}: {_n(f['net_income'])}
=== Page 4 ===
Balance sheet
Cash and cash equivalents {P}: {_n(f['cash'])}
Trade receivables {P}: {_n(f['receivables'])}
Inventory {P}: {_n(f['inventory'])}
Current assets {P}: {_n(f['current_assets'])}
Fixed assets {P}: {_n(f['fixed_assets'])}
Total assets {P}: {_n(f['total_assets'])}
Current liabilities {P}: {_n(f['current_liabilities'])}
Total debt {P}: {_n(f['total_debt'])}
Total equity {P}: {_n(f['equity'])}
"""
    hist = "".join(f"Cash flow available for debt service FY{2025 - len(c.cfads_history) + i}: {_n(v)}\n"
                   for i, v in enumerate(c.cfads_history))
    cf = head("Cash flow statement") + f"""=== Page 2 ===
Operating cash flow {P}: {_n(f['operating_cash_flow'])}
Capital expenditure {P}: {_n(f['capex'])}
Free cash flow {P}: {_n(f['free_cash_flow'])}
{hist}Cash flow available for debt service {P}: {_n(f['cfads'])}
"""
    dcur = c.debt_currency or c.currency
    debt = head("Debt schedule", dcur) + (
        f"Existing debt service {P}: {_n(f['existing_debt_service'])}\n"
        f"Proposed facility debt service {P} ({c.currency} {c.loan / 1000:.1f}M loan, {c.loan_years} years, "
        f"{c.loan_rate}% fixed): {_n(f['proposed_debt_service'])}\n"
        f"Total debt service {P} including proposed facility: {_n(f['total_debt_service'])}\n")
    docs = [("fs", f"{c.key}-fs-2025", fs), ("cf", f"{c.key}-cf-2025", cf), ("debt", f"{c.key}-debt-schedule", debt)]
    out = [{"id": i, "text": t} for kind, i, t in docs if kind not in c.omit]
    if c.conflicting_revenue is not None:
        out.append({"id": f"{c.key}-mgmt-2025", "text": head("Management accounts, unaudited")
                    + f"Revenue {P}: {_n(c.conflicting_revenue)}\n"})
    out.append({"id": "credit-policy", "text": POLICY})
    return out


def ground_truth(c: Company) -> dict:
    f = c.figures
    gaps = set()
    if "cf" in c.omit:
        gaps |= {"cfads", "operating_cash_flow", "capex", "free_cash_flow"}
    if "debt" in c.omit:
        gaps |= {"existing_debt_service", "proposed_debt_service", "total_debt_service"}
    conflicted = {"revenue"} if c.conflicting_revenue is not None else set()
    debt_fields = {"existing_debt_service", "proposed_debt_service", "total_debt_service"}

    def inp(k):
        if k in gaps or k not in f and k != "prior_revenue":
            return None
        cur = c.debt_currency if (c.debt_currency and k in debt_fields) else c.currency
        return Input(value=Decimal(f[k]) * K, currency=cur, period="FY2024" if k == "prior_revenue" else "FY2025",
                     conflicted=k in conflicted)
    metrics = {m: calculate(m, {k: inp(k) for k in METRICS[m].inputs}, calc_id=f"gt-{m}").model_dump(mode="json")
               for m in METRICS}
    thresholds = {"dscr": (Decimal("1.20"), "min"), "gross_debt_to_ebitda": (Decimal("3.50"), "max"),
                  "current_ratio": (Decimal("1.20"), "min")}
    policy, insufficient = {}, bool(conflicted)
    for m, (t, kind) in thresholds.items():
        r = metrics[m]
        if r["status"] != "ok":
            policy[m] = "not_assessed"
            insufficient = True
            continue
        v = Decimal(r["result"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        policy[m] = "breach" if (v < t if kind == "min" else v > t) else "pass"
    conclusion = ("insufficient information" if insufficient else
                  "outside policy" if "breach" in policy.values() else "within policy")
    return {
        "synthetic": True, "case_id": c.case_id, "company": c.name, "profile": c.profile, "currency": c.currency,
        "debt_schedule_currency": c.debt_currency or c.currency, "period": "FY2025", "scale": "thousands",
        "figures_thousands": {k: v for k, v in f.items() if k not in gaps},
        "data_gaps": sorted(gaps), "conflicted_fields": sorted(conflicted),
        "cfads_history_thousands": list(c.cfads_history) + ([f["cfads"]] if "cf" not in c.omit else []),
        "metrics": metrics, "policy": policy, "expected_conclusion": conclusion, "notes": c.expected_notes,
    }


COMPANIES = [
    Company("northwind", "CASE-NORTH-01", "Northwind Components Ltd", "healthy precision components maker", "EUR",
            40000, 36000, 55, 9000, 1500, 400, 20, 4000, 6000, 5000, 20000, 7000, 9000, 1200, 1500, 5000, "5.0", 5),
    Company("harbor", "CASE-HARBOR-01", "Harbor Textiles Ltd", "financially distressed textile producer", "EUR",
            15000, 19000, 70, 3600, 700, 650, 20, 300, 2500, 2800, 9000, 5200, 9500, 400, 1600, 2000, "7.5", 5),
    Company("summit", "CASE-SUMMIT-01", "Summit Logistics Ltd", "highly leveraged logistics operator", "EUR",
            30000, 28000, 60, 7000, 2000, 1400, 20, 1500, 4000, 500, 30000, 5000, 26000, 1000, 2200, 4000, "6.0", 7),
    Company("ridge", "CASE-RIDGE-01", "Ridge Foods Ltd", "low-liquidity food wholesaler", "EUR",
            22000, 21000, 72, 3200, 600, 300, 20, 200, 1800, 1500, 9000, 4400, 5000, 500, 900, 1500, "5.5", 5),
    Company("vector", "CASE-VECTOR-01", "Vector Robotics Ltd", "start-up robotics firm with negative EBITDA", "EUR",
            9000, 6000, 65, 4400, 800, 200, 20, 3000, 1500, 1200, 6000, 2500, 4000, 600, 500, 1000, "8.0", 4,
            expected_notes=["debt to EBITDA is not meaningful with negative EBITDA"]),
    Company("lakeside", "CASE-LAKE-01", "Lakeside Printing Ltd", "printer whose cash flow statement is missing", "EUR",
            12000, 11500, 60, 2600, 500, 200, 20, 900, 1700, 800, 6000, 2400, 3000, 300, 600, 1000, "5.0", 5,
            omit=("cf",), expected_notes=["no cash flow statement: DSCR cannot be calculated"]),
    Company("orion", "CASE-ORION-01", "Orion Plastics Ltd", "plastics moulder with conflicting revenue sources", "EUR",
            18000, 16500, 62, 3500, 700, 250, 20, 1200, 2500, 1800, 8000, 3600, 5000, 400, 900, 1500, "5.0", 5,
            conflicting_revenue=16800, expected_notes=["audited and management revenue disagree"]),
    Company("pacific", "CASE-PACIFIC-01", "Pacific Instruments Inc", "US instrument maker reporting in USD", "USD",
            34000, 31000, 52, 8500, 1300, 500, 21, 3500, 5200, 4100, 15000, 6200, 9000, 1100, 1700, 4000, "6.5", 5),
    Company("danube", "CASE-DANUBE-01", "Danube Machinery Ltd", "EUR statements with a USD debt schedule", "EUR",
            25000, 23000, 58, 5600, 900, 350, 20, 1800, 3500, 2900, 12000, 4800, 7000, 700, 1300, 3000, "5.0", 5,
            debt_currency="USD", expected_notes=["no approved EUR/USD rate: DSCR is not calculated"]),
    Company("coastal", "CASE-COASTAL-01", "Coastal Ceramics Ltd", "ceramics maker with deteriorating cash flow", "EUR",
            20000, 21500, 66, 4300, 900, 450, 20, 600, 3200, 2600, 10000, 5000, 9000, 1200, 1700, 2500, "6.0", 5,
            cfads_history=(3400, 2700), expected_notes=["CFADS has fallen for three years"]),
]


def by_key(key: str) -> Company:
    return next(c for c in COMPANIES if c.key == key)


def write_samples(root: Path) -> list[Path]:
    """Text documents, an XLSX financial model, a CSV dataset and ground truth per company."""
    from openpyxl import Workbook

    out = []
    for c in COMPANIES:
        d = root / c.key
        d.mkdir(parents=True, exist_ok=True)
        for doc in documents(c):
            p = d / f"{doc['id']}.txt"
            p.write_text(doc["text"])
            out.append(p)
        f = c.figures
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["synthetic", "company", "field", "period", "currency", "scale", "value"])
        for k, v in f.items():
            w.writerow(["DEMO DATA", c.name, k, "FY2024" if k == "prior_revenue" else "FY2025", c.currency,
                        "thousands", v])
        (d / f"{c.key}-figures.csv").write_text(buf.getvalue())
        wb = Workbook()
        ws = wb.active
        ws.title = "Model"
        ws.append([f"DEMO DATA. Synthetic financial model for {c.name}; not a real company."])
        ws.append(["Field", "Period", f"{c.currency} thousands"])
        for k, v in f.items():
            ws.append([k, "FY2024" if k == "prior_revenue" else "FY2025", v])
        wb.save(d / f"{c.key}-model.xlsx")
        (d / "ground_truth.json").write_text(json.dumps(ground_truth(c), indent=2))
        out += [d / f"{c.key}-figures.csv", d / f"{c.key}-model.xlsx", d / "ground_truth.json"]
    return out
