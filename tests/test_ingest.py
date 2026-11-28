import sys

import pytest

from conftest import ROOT, call, settings
from creditguard.app import create_app
from creditguard.demo_data import ATLAS_TASK, POLICY, SCENARIOS
from creditguard.documents import Document, detect_unit, map_label
from creditguard.ingest import IngestError, extract, table_to_lines, text_tables
from creditguard.service import UnderwritingService
from evaluator import evaluate

sys.path.insert(0, str(ROOT / "scripts"))
from make_sample_files import annual_report_pdf, cash_flow_and_debt_docx, scanned_pdf  # noqa: E402

PDF, DOCX = annual_report_pdf(), cash_flow_and_debt_docx()


def _docs():
    pdf = extract("atlas-annual-report-2025.pdf", PDF)
    word = extract("atlas-cash-flow-and-debt-2025.docx", DOCX)
    pol = extract("creditguard-policy.txt", POLICY.encode())
    return [{"id": e.id, "text": e.text} for e in (pdf, word, pol)]


def test_pdf_keeps_physical_pages_and_reads_both_table_kinds():
    ex = extract("atlas-annual-report-2025.pdf", PDF)
    assert ex.method == "pdf" and ex.pages == 4
    figs = {(f.field, f.period): f for f in Document.parse(ex.id, ex.text).figures()}
    assert figs[("revenue", "FY2025")].page == 3 and figs[("revenue", "FY2025")].value == 26_000_000
    assert figs[("total_debt", "FY2025")].page == 4  # ruled table, "Total borrowings"
    assert figs[("current_assets", "FY2025")].value == 8_000_000
    assert Document.parse(ex.id, ex.text).period == "FY2025"


def test_word_tables_and_qualified_labels():
    ex = extract("atlas-cash-flow-and-debt-2025.docx", DOCX)
    figs = {f.field: f for f in Document.parse(ex.id, ex.text).figures()}
    assert figs["total_debt_service"].value == 2_000_000
    assert "including proposed facility" in figs["total_debt_service"].qualifier
    assert figs["cfads"].value == 2_500_000
    assert any("no fixed pages" in w for w in ex.warnings)


def test_uploaded_files_reproduce_the_baseline():
    from creditguard.workflow import run_case

    r = run_case(settings_obj(), ATLAS_TASK, _docs())
    resp = {"output": r.output, "events": r.events}
    exp = dict(SCENARIOS[0])
    exp["expected"] = {k: v for k, v in SCENARIOS[0]["expected"].items() if k != "required_tools"}
    assert evaluate(exp, resp) == [], r.output
    assert "[atlas-annual-report-2025 p.3]" in r.output and "[atlas-annual-report-2025 p.4]" in r.output
    assert "DSCR is tested on total debt service including the proposed facility" in r.output


def test_uploaded_files_pass_the_mock(tmp_path):
    svc = UnderwritingService(settings(tmp_path))
    rep = svc.assess(ATLAS_TASK, _docs())["report"]
    fails = [f["check"] for f in rep["validation"]["raw"]["findings"] if f["status"] == "FAIL"]
    assert fails == [] and rep["decision"]["internal_status"] == "PASS"


def test_scanned_and_unsupported_files_are_refused_with_a_reason():
    with pytest.raises(IngestError, match="no text layer"):
        extract("scan.pdf", scanned_pdf())
    with pytest.raises(IngestError, match="legacy Word"):
        extract("old.doc", b"\xd0\xcf\x11\xe0")
    # Final phase adaptation: .xlsx is now supported, so an unreadable workbook is refused with its own reason
    with pytest.raises(IngestError, match="Excel workbook"):
        extract("model.xlsx", b"PK")
    with pytest.raises(IngestError, match="not a supported type"):
        extract("photo.jpg", b"\xff\xd8")


@pytest.mark.parametrize("text,unit", [
    ("Amounts in EUR thousands", ("EUR", "thousands")), ("in thousands of euros", ("EUR", "thousands")),
    ("EUR'000", ("EUR", "thousands")), ("(€m)", ("EUR", "millions")), ("USD 000s", ("USD", "thousands")),
    ("a EUR 3.0M loan", None),
])
def test_unit_headers(text, unit):
    assert detect_unit(text) == unit


def test_labels_only_take_qualifiers():
    assert map_label("Total debt service including proposed facility")[0] == "total_debt_service"
    assert map_label("Turnover")[0] == "revenue"
    assert map_label("Sales and marketing expenses")[0] is None
    assert map_label("Total debt")[0] == "total_debt"


def test_table_numbers():
    _, lab = table_to_lines([["", "2025", "2024"], ["Turnover", "26.000", "22.000"], ["EBITDA", "5,000", "(1,000)"]])
    assert lab == ["Turnover FY2025: 26000", "Turnover FY2024: 22000", "EBITDA FY2025: 5000", "EBITDA FY2024: -1000"]
    assert text_tables("EUR'000 Note 2025 2024\nRevenue 4 26 000 22 000\n") == \
        ["Revenue FY2025: 26000", "Revenue FY2024: 22000"]
    assert text_tables("2025 2024\nRevenue 26 000 22 000\n") == ["Revenue FY2025: 26000", "Revenue FY2024: 22000"]
    assert text_tables("Note 2025 2024\nInterest 4 450 600\n") == ["Interest FY2025: 450", "Interest FY2024: 600"]


def test_extract_endpoint(tmp_path):
    app = create_app(settings(tmp_path))
    boundary = "cgboundary"
    parts = []
    for name, data, ctype in [("atlas-annual-report-2025.pdf", PDF, "application/pdf"),
                              ("scan.pdf", scanned_pdf(), "application/pdf"),
                              ("creditguard-policy.txt", POLICY.encode(), "text/plain")]:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    r = call(app, "POST", "/api/v1/documents/extract", raw=body,
             headers={"content-type": f"multipart/form-data; boundary={boundary}"})
    assert r.status_code == 200, r.body
    out = r.json()
    assert [d["id"] for d in out["documents"]] == ["atlas-annual-report-2025", "creditguard-policy"]
    assert out["documents"][0]["pages"] == 4 and out["documents"][0]["unit_header"] == "EUR thousands"
    assert out["documents"][1]["is_policy"] is True
    assert out["errors"][0]["filename"] == "scan.pdf"


def settings_obj():
    from creditguard.config import Settings

    return Settings(uaas_invoke_token="t")


@pytest.mark.parametrize("company", ["coastal", "danube", "harbor", "lakeside", "northwind", "orion", "pacific",
                                     "ridge", "summit", "vector"])
def test_xlsx_models_extract_to_the_ground_truth(company):
    """Excel ingestion: every figure read from a synthetic financial model equals its machine-readable ground
    truth (thousands x 1000). Cached values only; formulas are never evaluated."""
    import json
    from pathlib import Path

    from creditguard.ingest import extract

    d = Path(__file__).resolve().parent.parent / "samples" / "synthetic" / company
    xlsx = next(d.glob("*-model.xlsx"))
    gt = json.loads((d / "ground_truth.json").read_text())
    x = extract(xlsx.name, xlsx.read_bytes())
    assert x.method == "xlsx" and "DEMO DATA" in x.text
    figs = {(f["field"], f["period"]): f["value"] for f in x.preview()["figures"]}
    assert figs, "no figures read"
    for (field, period), value in figs.items():
        if period == gt["period"] and field in gt["figures_thousands"] and gt["figures_thousands"][field] is not None:
            from decimal import Decimal

            assert Decimal(value) == Decimal(str(gt["figures_thousands"][field])) * 1000, field


def test_xlsx_errors_are_clear():
    from creditguard.ingest import IngestError, extract

    with pytest.raises(IngestError, match="legacy Excel"):
        extract("old.xls", b"x")
    with pytest.raises(IngestError, match="could not be opened"):
        extract("broken.xlsx", b"not a zip")
