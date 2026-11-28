"""Turn uploaded files into case documents CreditGuard can cite.

* PDF  (text layer, via pdfplumber): one ``=== Page N ===`` block per physical
  page, so a citation ``p.N`` points at the real page. Tables are read as
  tables too.
* Word (.docx, via python-docx): paragraphs and tables in document order. Word
  files have no fixed pages, so everything is page 1 unless the author put
  explicit page breaks in, which start a new page.
* Text (.txt, .md, .csv): as is.

Tables whose header row names years (2025, FY2025, 2025A) are also written out as
labelled lines, ``Revenue FY2025: 26,000``, which is the form the agents read.
The original rows stay in the text for context.

* Excel (.xlsx): each worksheet is a page; cached values only, formulas never evaluated.
Not supported: scanned PDFs without a text layer (no OCR), legacy .doc and .xls.
Each case gets a clear error saying so.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from .documents import Document, detect_unit

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 300

YEAR_HEADER = re.compile(r"^\s*(?:FY\s?)?((?:19|20)\d{2})\s*[AaEeFf]?\s*$")
NUMBER = re.compile(r"^\(?-?[\d\s.,’']+\)?$")


class IngestError(ValueError):
    pass


@dataclass
class Extracted:
    id: str
    filename: str
    text: str
    method: str
    pages: int
    warnings: list[str] = field(default_factory=list)

    def preview(self) -> dict:
        doc = Document.parse(self.id, self.text)
        figs = doc.figures()
        return {
            "id": self.id, "filename": self.filename, "text": self.text, "method": self.method,
            "pages": self.pages, "warnings": self.warnings, "unit_header": doc.unit_header,
            "unit_detected": detect_unit(self.text) is not None,
            "period": doc.period, "is_policy": doc.is_policy,
            "figures": [{"field": f.field, "period": f.period, "value": str(f.value), "page": f.page} for f in figs],
        }


def doc_id_from(filename: str) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", filename).lower()
    return re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "document"


def extract(filename: str, data: bytes) -> Extracted:
    if len(data) > MAX_BYTES:
        raise IngestError(f"{filename} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    name = filename.lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        return _pdf(filename, data)
    if name.endswith(".docx"):
        return _docx(filename, data)
    if name.endswith((".txt", ".md", ".csv")):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        return Extracted(doc_id_from(filename), filename, text, "text", 1)
    if name.endswith(".doc"):
        raise IngestError(f"{filename} is a legacy Word file. Save it as .docx or PDF and upload it again.")
    if name.endswith(".xlsx"):
        return _xlsx(filename, data)
    if name.endswith(".xls"):
        raise IngestError(f"{filename} is a legacy Excel file. Save it as .xlsx and upload it again.")
    raise IngestError(f"{filename} is not a supported type. Upload PDF, .docx, .xlsx, .txt, .md or .csv.")


# -- tables ------------------------------------------------------------------------

def _clean_number(cell: str) -> str | None:
    s = (cell or "").strip().replace("−", "-").replace("–", "-")
    if not s or s in {"-", "—", "n/a", "nm"} or not NUMBER.match(s):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(" ", "").replace(" ", "").replace("’", "").replace("'", "")
    # 1.234.567,8 (continental) -> 1234567.8 ; 26,000 -> 26000
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    if neg and not s.startswith("-"):
        s = "-" + s
    return s


def table_to_lines(rows: list[list[str | None]]) -> tuple[list[str], list[str]]:
    """Return (row lines for context, labelled figure lines)."""
    rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in rows if r and any(c for c in r)]
    context = [" | ".join(c for c in r if c) for r in rows]
    years: dict[int, str] = {}
    for r in rows[:4]:  # the header is near the top
        found = {i: f"FY{m.group(1)}" for i, c in enumerate(r) if (m := YEAR_HEADER.match(c))}
        if len(found) >= 1:
            years = found
            break
    labelled = []
    if years:
        for r in rows:
            label = next((c for i, c in enumerate(r) if c and i not in years and _clean_number(c) is None), "")
            label = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z ()/&-]", " ", label)).strip()
            if not label:
                continue
            for i, fy in years.items():
                if i < len(r):
                    n = _clean_number(r[i])
                    if n is not None:
                        labelled.append(f"{label} {fy}: {n}")
    return context, labelled


YEAR_TOKEN = re.compile(r"^(?:FY)?((?:19|20)\d{2})[AaEeFf]?$")
NUM_TOKEN = re.compile(r"^\(?-?\d[\d.,’']*\)?$|^[-—–]$")


def text_tables(text: str) -> list[str]:
    """Read unruled tables: a header line of years, then rows of a label followed by one number per year.

    A leading note-reference column ("Revenue 4 26,000 22,000") is dropped by taking the last N numbers.
    """
    out: list[str] = []
    years: list[str] = []
    for raw in text.splitlines():
        tokens = raw.replace(" ", " ").replace(" ", " ").split()
        if not tokens or ":" in raw:  # labelled lines are read directly; "Period: FY2025" is not a header
            continue
        year_hits = [YEAR_TOKEN.match(t) for t in tokens]
        tail_years = []
        for m in reversed(year_hits):
            if not m:
                break
            tail_years.insert(0, f"FY{m.group(1)}")
        if tail_years and len(tail_years) >= max(1, len(tokens) - 3):  # e.g. "EUR'000 Note 2025 2024"
            years = tail_years
            continue
        if not years:
            continue
        # split the row into a label and trailing number tokens (numbers may contain spaces: "26 000")
        nums: list[str] = []
        i = len(tokens)
        while i > 0 and NUM_TOKEN.match(tokens[i - 1]):
            i -= 1
        label_tokens, num_tokens = tokens[:i], tokens[i:]
        nums = list(num_tokens)
        # "26 000  22 000": thousands separated by spaces. Only when there are more tokens than one per year plus
        # an optional note column, merge each 3-digit group into the token before it, from the right.
        if len(nums) > len(years) + 1:
            merged: list[str] = []
            for t in reversed(nums):
                if merged and re.fullmatch(r"\d{3}\)?", merged[0]) and re.fullmatch(r"\(?-?\d{1,3}", t):
                    merged[0] = t + merged[0]
                else:
                    merged.insert(0, t)
            nums = merged
        if not label_tokens or len(nums) < len(years):
            continue
        label = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z ()/&-]", " ", " ".join(label_tokens))).strip()
        if not label:
            continue
        for fy, cell in zip(years, nums[-len(years):]):
            n = _clean_number(cell)
            if n is not None:
                out.append(f"{label} {fy}: {n}")
    return out


# -- PDF -----------------------------------------------------------------------------

def _pdf(filename: str, data: bytes) -> Extracted:
    import pdfplumber

    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:
        raise IngestError(f"{filename} could not be opened as a PDF ({type(exc).__name__}).") from exc
    warnings: list[str] = []
    parts: list[str] = []
    with pdf:
        if len(pdf.pages) > MAX_PAGES:
            raise IngestError(f"{filename} has {len(pdf.pages)} pages; the limit is {MAX_PAGES}.")
        text_pages = 0
        for n, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                text_pages += 1
            labelled: list[str] = []
            try:
                for table in page.extract_tables():
                    _, lab = table_to_lines(table)
                    labelled.extend(lab)
            except Exception:
                warnings.append(f"Tables on page {n} could not be read; only its text was used.")
            labelled.extend(text_tables(text))
            block = f"=== Page {n} ===\n{text.strip()}"
            if labelled:
                block += "\n" + "\n".join(_dedupe_against(labelled, text))
            parts.append(block)
        if text_pages == 0:
            raise IngestError(f"{filename} has no text layer, so it looks scanned. OCR is not available; "
                              "upload a PDF with selectable text.")
        if text_pages < len(pdf.pages):
            warnings.append(f"{len(pdf.pages) - text_pages} of {len(pdf.pages)} pages have no text layer and were "
                            "skipped.")
        pages = len(pdf.pages)
    return Extracted(doc_id_from(filename), filename, "\n".join(parts) + "\n", "pdf", pages, warnings)


def _dedupe_against(lines: list[str], text: str) -> list[str]:
    seen, out = set(text.splitlines()), []
    for ln in lines:
        if ln not in seen:
            seen.add(ln)
            out.append(ln)
    return out


# -- Word ------------------------------------------------------------------------------

def _xlsx(filename: str, data: bytes) -> Extracted:
    """Each worksheet becomes a page. Cached cell values only: formulas are never evaluated and macros never run
    (``data_only=True``, read-only mode; .xlsm is not accepted)."""
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise IngestError(f"{filename} could not be opened as an Excel workbook ({type(exc).__name__}).") from exc
    pages: dict[int, list[str]] = {}
    warnings = []
    for n, ws in enumerate(wb.worksheets, start=1):
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
                     for v in row]
            if any(c.strip() for c in cells):
                rows.append(cells)
            if len(rows) > 5000:
                warnings.append(f"sheet {ws.title}: only the first 5000 rows were read")
                break
        context, labelled = table_to_lines(rows) if rows else ([], [])
        pages[n] = [f"Sheet: {ws.title}"] + _long_format_lines(rows) + context + labelled
    wb.close()
    warnings.append("Each worksheet is one page; citations refer to the sheet's page number.")
    text = "\n".join(f"=== Page {n} ===\n" + "\n".join(lines) for n, lines in pages.items() if lines) + "\n"
    return Extracted(doc_id_from(filename), filename, text, "xlsx", max(pages or {1: 0}), warnings)


def _long_format_lines(rows: list[list[str]]) -> list[str]:
    """Rows shaped (field, period, amount) become "field period: amount" lines, the form the extraction and
    grounding read (for example a model sheet with columns Field | Period | EUR thousands)."""
    out = []
    for r in rows:
        cells = [c.strip() for c in r if c.strip()]
        if len(cells) == 3 and re.fullmatch(r"FY\d{4}", cells[1]) and _clean_number(cells[2]) is not None:
            out.append(f"{cells[0].replace('_', ' ')} {cells[1]}: {cells[2]}")
    return out


def _docx(filename: str, data: bytes) -> Extracted:
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        d = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise IngestError(f"{filename} could not be opened as a Word document ({type(exc).__name__}).") from exc
    page = 1
    pages: dict[int, list[str]] = {1: []}
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            xml = child.xml
            if 'w:type="page"' in xml and p.text.strip() == "" and pages[page]:
                page += 1
                pages[page] = []
                continue
            if p.text.strip():
                pages[page].append(p.text.strip())
            if 'w:type="page"' in xml and p.text.strip():
                page += 1
                pages[page] = []
        elif tag == "tbl":
            t = Table(child, d)
            rows = [[cell.text for cell in row.cells] for row in t.rows]
            context, labelled = table_to_lines(rows)
            pages[page].extend(context + labelled)
    warnings = []
    if page == 1:
        warnings.append("Word files have no fixed pages, so citations to this document will say p.1.")
    text = "\n".join(f"=== Page {n} ===\n" + "\n".join(lines) for n, lines in pages.items() if lines) + "\n"
    if not text.strip():
        raise IngestError(f"{filename} contains no text.")
    return Extracted(doc_id_from(filename), filename, text, "docx", max(pages), warnings)
