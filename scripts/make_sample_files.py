"""Write synthetic Atlas files in real formats to samples/, for trying PDF and Word upload.

  samples/atlas-annual-report-2025.pdf    4 pages: an unruled income statement table (p.3) and a ruled
                                           balance sheet table (p.4), unit header "EUR'000"
  samples/atlas-cash-flow-and-debt-2025.docx  Word tables: cash flow and debt schedule
  samples/creditguard-policy.txt           the synthetic credit policy

All DEMO DATA. Uploading the three with the CG-ATLAS-001 task gives the same figures as the baseline scenario.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from creditguard.demo_data import POLICY  # noqa: E402


def annual_report_pdf() -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    st = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="Atlas Manufacturing Ltd annual report 2025")
    P = lambda t, s="BodyText": Paragraph(t, st[s])  # noqa: E731
    plain = TableStyle([("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 10)])
    ruled = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("ALIGN", (1, 0), (-1, -1), "RIGHT")])
    story = [
        P("DEMO DATA. Synthetic document for CreditGuard demonstrations; not a real company."),
        P("Atlas Manufacturing Ltd", "Title"),
        P("Annual report and financial statements for the year ended 31 December 2025"),
        P("All amounts in the financial statements are presented in EUR'000 unless stated otherwise."),
        PageBreak(),
        P("Directors' report", "Heading1"),
        P("Atlas Manufacturing Ltd makes industrial fasteners and pressed steel parts in two plants. Revenue grew "
          "on new automotive contracts."),
        PageBreak(),
        P("Consolidated income statement", "Heading1"),
        Table([["EUR'000", "Note", "2025", "2024"],
               ["Revenue", "4", "26,000", "22,000"],
               ["Cost of sales", "", "(18,500)", "(16,100)"],
               ["EBITDA", "5", "5,000", "4,100"],
               ["Operating profit", "", "3,800", "3,000"],
               ["Finance costs", "", "(450)", "(410)"]], style=plain, colWidths=[200, 50, 80, 80]),
        PageBreak(),
        P("Consolidated balance sheet", "Heading1"),
        Spacer(1, 6),
        Table([["EUR'000", "2025", "2024"],
               ["Total current assets", "8,000", "7,100"],
               ["Total current liabilities", "5,000", "4,800"],
               ["Total borrowings", "8,000", "7,200"]], style=ruled, colWidths=[200, 80, 80]),
    ]
    doc.build(story)
    return buf.getvalue()


def cash_flow_and_debt_docx() -> bytes:
    import docx

    d = docx.Document()
    d.add_paragraph("DEMO DATA. Synthetic document for CreditGuard demonstrations; not a real company.")
    d.add_heading("Atlas Manufacturing Ltd: cash flow and debt schedule", level=1)
    d.add_paragraph("For the year ended 31 December 2025. Amounts in EUR thousands.")
    rows = [("EUR'000", "FY2025"),
            ("Cash flow available for debt service", "2,500"),
            ("Existing debt service", "1,300"),
            ("Proposed facility debt service (EUR 3.0M equipment loan, five years, 5.2% fixed)", "700"),
            ("Total debt service including proposed facility", "2,000")]
    t = d.add_table(rows=len(rows), cols=2)
    for r, (a, b) in enumerate(rows):
        t.cell(r, 0).text, t.cell(r, 1).text = a, b
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def scanned_pdf() -> bytes:
    """An image-only PDF, as a scanner produces: no text layer."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.rect(72, 600, 300, 120, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()


if __name__ == "__main__":
    out = ROOT / "samples"
    out.mkdir(exist_ok=True)
    (out / "atlas-annual-report-2025.pdf").write_bytes(annual_report_pdf())
    (out / "atlas-cash-flow-and-debt-2025.docx").write_bytes(cash_flow_and_debt_docx())
    (out / "creditguard-policy.txt").write_text(POLICY)
    print("wrote", *sorted(p.name for p in out.iterdir()))
