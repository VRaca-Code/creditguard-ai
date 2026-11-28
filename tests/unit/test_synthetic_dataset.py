"""The ten synthetic companies: statements reconcile, and CreditGuard's results match the ground truth."""
import json
from decimal import Decimal

import pytest

from conftest import ROOT, settings
from creditguard.documents import Document
from creditguard.synthetic import COMPANIES, documents, ground_truth, write_samples
from creditguard.service import UnderwritingService

METRIC_OF = {"dscr": "dscr", "debt_to_ebitda": "gross_debt_to_ebitda", "current_ratio": "current_ratio",
             "ebitda_margin": "ebitda_margin", "revenue_growth": "revenue_growth"}


@pytest.mark.parametrize("c", COMPANIES, ids=lambda c: c.key)
def test_statements_reconcile(c):
    f = c.figures
    assert f["gross_profit"] == f["revenue"] - f["cost_of_sales"]
    assert f["ebitda"] == f["gross_profit"] - f["operating_expenses"]
    assert f["ebit"] == f["ebitda"] - f["depreciation"]
    assert f["net_income"] == f["profit_before_tax"] - f["tax"] == f["ebit"] - f["interest_expense"] - f["tax"]
    assert f["current_assets"] == f["cash"] + f["receivables"] + f["inventory"]
    assert f["total_assets"] == f["current_assets"] + f["fixed_assets"]
    assert f["total_assets"] == f["current_liabilities"] + f["total_debt"] + f["equity"]
    assert f["cfads"] == f["operating_cash_flow"] - f["capex"] == f["free_cash_flow"]
    assert f["total_debt_service"] == f["existing_debt_service"] + f["proposed_debt_service"]


@pytest.mark.parametrize("c", COMPANIES, ids=lambda c: c.key)
def test_every_document_is_marked_synthetic_and_parses(c):
    for d in documents(c):
        assert d["text"].startswith("DEMO DATA.")
        doc = Document.parse(d["id"], d["text"])
        if d["id"] != "credit-policy":
            assert doc.currency in ("EUR", "USD") and doc.scale_name == "thousands"


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    svc = UnderwritingService(settings(tmp_path_factory.mktemp("synthetic")))
    return {c.key: svc.assess(c.task, documents(c))["report"] for c in COMPANIES}


@pytest.mark.parametrize("c", COMPANIES, ids=lambda c: c.key)
def test_assessment_matches_ground_truth(results, c):
    r, g = results[c.key], ground_truth(c)
    # every reported figure is the source figure; nothing missing is filled in
    for claim in r["package"]["claims"]:
        assert Decimal(claim["value"]) == Decimal(g["figures_thousands"][claim["field"]]) * 1000, claim["field"]
        assert claim["field"] not in g["data_gaps"]
    # every reported ratio equals the independently computed ground truth
    for k in r["package"]["calculations"]:
        gt = g["metrics"][METRIC_OF[k["metric"]]]
        assert gt["status"] == "ok", (k["metric"], gt["status"])
        digits = Decimal("0.01") if gt["unit"] == "x" else Decimal("0.1")
        assert Decimal(k["result"]) == Decimal(gt["result"]).quantize(digits), k["metric"]
    # a ratio the ground truth cannot compute is never reported
    reported = {METRIC_OF[k["metric"]] for k in r["package"]["calculations"]}
    for m in METRIC_OF.values():
        if g["metrics"][m]["status"] != "ok":
            assert m not in reported, m
    concl = next(ln for ln in r["text"].splitlines() if ln.startswith("Conclusion:"))
    assert concl == f"Conclusion: {g['expected_conclusion']}"
    want = "investigate" if g["expected_conclusion"] == "insufficient information" else "continue_to_review"
    assert r["decision"]["action"] == want


def test_sample_files_are_written(tmp_path):
    files = write_samples(tmp_path)
    assert len([f for f in files if f.name == "ground_truth.json"]) == 10
    gt = json.loads((tmp_path / "northwind" / "ground_truth.json").read_text())
    assert gt["synthetic"] is True and gt["expected_conclusion"] == "within policy"
    from openpyxl import load_workbook

    ws = load_workbook(tmp_path / "northwind" / "northwind-model.xlsx").active
    assert ws["A1"].value.startswith("DEMO DATA")


def test_checked_in_samples_are_current(tmp_path):
    write_samples(tmp_path)
    for gt in tmp_path.glob("*/ground_truth.json"):
        checked = ROOT / "samples" / "synthetic" / gt.parent.name / "ground_truth.json"
        assert checked.read_text() == gt.read_text(), f"run scripts/generate_synthetic.py ({gt.parent.name})"
