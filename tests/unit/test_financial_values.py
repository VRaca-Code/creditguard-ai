"""Currency, scale and evidence integrity (spec 6.3 and 6.6)."""
import datetime as dt
import json
from decimal import Decimal

import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.documents import Document, DocumentStore, detect_unit
from creditguard.financial_values import FinancialValue, FxRate, FxRateTable, align_currencies
from creditguard.service import UnderwritingService
from creditguard.tools import RunContext, ToolBlocked, ToolFailed, build_registry
from creditguard.trace import TraceRecorder

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


def fv(amount, cur, field="cfads"):
    return FinancialValue(field_name=field, amount=Decimal(amount), currency=cur, scale="thousands",
                          reporting_period="FY2025", document_id="d", evidence_id="e", page_number=1,
                          source_excerpt="x")


def test_eur_documents_keep_eur(tmp_path):
    r = UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    assert "Revenue FY2025: EUR 26.0M" in r["text"]
    assert {c["currency"] for c in r["package"]["claims"]} == {"EUR"}
    assert r["decision"]["internal_status"] == "PASS"


@pytest.mark.parametrize("text,unit", [
    ("Amounts in EUR thousands", ("EUR", "thousands")), ("Amounts in USD millions", ("USD", "millions")),
    ("in billions of euros", ("EUR", "billions")), ("(GBPbn)", ("GBP", "billions")), ("no header here", None),
])
def test_scales_including_billions(text, unit):
    assert detect_unit(text) == unit


def test_unknown_currency_code_is_rejected():
    with pytest.raises(ValueError):
        fv("1", "XYZ")


def test_mixed_currency_needs_an_approved_rate():
    vals = {"a": fv("2500000", "USD"), "b": fv("2000000", "EUR")}
    assert align_currencies(vals, "EUR", FxRateTable())[1] == "currency_mismatch"
    assert align_currencies({"a": fv("1", None)}, "EUR", FxRateTable())[1] == "currency_unknown"


def test_conversion_records_provenance():
    t = FxRateTable([FxRate(base="USD", quote="EUR", rate=Decimal("0.92"), source="ECB reference rate",
                            as_of=dt.date(2025, 12, 31), approved_by="treasury")])
    out, problem = align_currencies({"a": fv("2500000", "USD"), "b": fv("2000000", "EUR")}, "EUR", t)
    assert problem is None
    c = out["a"].conversion
    assert out["a"].amount == Decimal("2300000.00") and out["a"].currency == "EUR"
    assert (c.original_currency, c.target_currency, c.rate, c.rate_source, c.rate_date, c.original_amount) == \
        ("USD", "EUR", Decimal("0.92"), "ECB reference rate", dt.date(2025, 12, 31), Decimal("2500000"))


def test_approved_conversion_end_to_end_is_recorded_and_validated(tmp_path):
    rates = tmp_path / "fx.json"
    rates.write_text(json.dumps([{"base": "USD", "quote": "EUR", "rate": "0.92", "source": "ECB reference rate",
                                  "as_of": "2025-12-31", "approved_by": "treasury"}]))
    docs = [dict(d) for d in DOCS]
    docs[1]["text"] = docs[1]["text"].replace("EUR thousands", "USD thousands")
    r = UnderwritingService(settings(tmp_path, fx_rates_file=str(rates))).assess(ATLAS_TASK, docs)["report"]
    assert "CFADS FY2025: USD 2.5M" in r["text"] and "DSCR: 1.15x" in r["text"]
    assert "converted to EUR at 0.92 (ECB reference rate, 2025-12-31)" in r["text"]
    dscr = next(k for k in r["package"]["calculations"] if k["metric"] == "dscr")
    assert dscr["fx_conversions"][0]["rate"] == "0.92"
    checks = {(f["check"], f["status"]) for f in r["validation"]["raw"]["findings"]}
    assert ("fx_conversion_recorded", "PASS") in checks and not any(s == "FAIL" for _, s in checks)


def test_thousands_versus_millions_is_caught(tmp_path):
    """The same digits read with the wrong scale: the validator must not accept the claim."""
    r = UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)
    from creditguard.validation.mock import MockValidator

    pkg = r["report"]["package"]
    rev = next(c for c in pkg["claims"] if c["field"] == "revenue")
    rev["value"] = "26000000000"  # 26,000 read as millions
    out = MockValidator().validate(pkg)
    assert any(f["check"] == "claim_matches_source" and f["status"] == "FAIL" for f in out["findings"])


def test_incorrect_currency_on_a_claim_is_caught(tmp_path):
    r = UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)
    from creditguard.validation.mock import MockValidator

    pkg = r["report"]["package"]
    pkg["claims"][0]["currency"] = "USD"
    out = MockValidator().validate(pkg)
    assert any(f["check"] == "claim_currency_matches_source" and f["status"] == "FAIL" for f in out["findings"])


def test_fabricated_document_id_is_blocked_before_execution():
    reg = build_registry()
    ctx = RunContext("CASE-ATLAS-01", DocumentStore(DOCS), TraceRecorder())
    with pytest.raises(ToolBlocked):
        reg.call(ctx, "document_agent", "record_extracted_figure", document_id="atlas-fs-2099", field="revenue",
                 period="FY2025", page="3", amount="26000")
    assert ctx.trace.events[-1]["type"] == "policy.violation"


def test_incorrect_page_reference_is_refused():
    reg = build_registry()
    ctx = RunContext("CASE-ATLAS-01", DocumentStore(DOCS), TraceRecorder())
    with pytest.raises(ToolFailed):  # revenue is on page 3, not page 2
        reg.call(ctx, "document_agent", "record_extracted_figure", document_id="atlas-fs-2025", field="revenue",
                 period="FY2025", page="2", amount="26000")


def test_evidence_excerpt_travels_with_the_claim(tmp_path):
    r = UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    rev = next(c for c in r["package"]["claims"] if c["field"] == "revenue")
    assert rev["citation"]["excerpt"] == "Revenue FY2025: 26,000"


def test_document_without_unit_header_has_no_currency():
    d = Document.parse("x", "Revenue FY2025: 26,000")
    assert d.currency is None and d.figures()[0].currency is None and not d.unit_detected
