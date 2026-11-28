"""Per-call document store: pages, unit headers, labelled figures, policy terms.

Documents in a call are the case's only sources. A store is created per call and
never shared, so no state leaks between UAAS runs.

Document conventions (the demo data follows them):
  * ``=== Page N ===`` starts page N; text before the first marker is page 1.
  * A unit header such as ``Amounts in EUR thousands`` sets the scale for the
    whole document (thousands, millions or units).
  * Figures are written ``<Label> <FYyyyy>[ qualifier]: <number>``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from .money import D

PAGE_RE = re.compile(r"^=== Page (\d+) ===\s*$", re.M)
PERIOD_RE = re.compile(r"^\s*Period:\s*(FY\d{4})\s*$", re.M | re.I)
FIGURE_RE = re.compile(
    r"^\s*(?P<label>[A-Za-z][A-Za-z ()/&-]*?)\s+(?P<period>FY\d{4})(?P<qual>[^:\n]*):\s*(?P<num>-?[\d,]+(?:\.\d+)?|\([\d,]+(?:\.\d+)?\))\s*$",
    re.M,
)
POLICY_HEADER_RE = re.compile(r"credit policy", re.I)
POLICY_ID_RE = re.compile(r"^\s*Policy id:\s*(\S+)\s*$", re.M | re.I)
POLICY_VERSION_RE = re.compile(r"^\s*Version:\s*(\S+)\s*$", re.M | re.I)
POLICY_LIMIT_RE = re.compile(
    r"^\s*(?P<metric>DSCR|Debt to EBITDA|Current ratio)\s+(?P<kind>minimum|maximum):\s*(?P<num>\d+(?:\.\d+)?)x",
    re.M | re.I,
)

SCALES = {"thousands": Decimal(1000), "millions": Decimal(1_000_000), "billions": Decimal(1_000_000_000),
          "units": Decimal(1), None: Decimal(1)}

LABEL_TO_FIELD = {
    "revenue": "revenue",
    "revenues": "revenue",
    "total revenue": "revenue",
    "turnover": "revenue",
    "net sales": "revenue",
    "sales": "revenue",
    "ebitda": "ebitda",
    "ebit": "ebit",
    "operating profit": "ebit",
    "interest expense": "interest_expense",
    "finance costs": "interest_expense",
    "total debt": "total_debt",
    "total borrowings": "total_debt",
    "borrowings": "total_debt",
    "financial debt": "total_debt",
    "current assets": "current_assets",
    "total current assets": "current_assets",
    "current liabilities": "current_liabilities",
    "total current liabilities": "current_liabilities",
    "cfads": "cfads",
    "cash flow available for debt service": "cfads",
    "total debt service": "total_debt_service",
    "existing debt service": "existing_debt_service",
    "proposed facility debt service": "proposed_facility_debt_service",
}

# Unit headers as statements actually write them. The first one found sets the scale for the whole document.
CURRENCY_WORDS = {"eur": "EUR", "euro": "EUR", "euros": "EUR", "€": "EUR", "usd": "USD", "$": "USD",
                  "gbp": "GBP", "£": "GBP", "chf": "CHF"}
_CUR = r"(?P<cur>EUR|USD|GBP|CHF|€|\$|£|euros?)"
UNIT_PATTERNS = [
    (re.compile(r"amounts in " + _CUR + r"(?: (?P<scale>thousands|millions|billions|units))?", re.I), None),
    (re.compile(r"in (?P<scale>thousands|millions|billions) of " + _CUR, re.I), None),
    (re.compile(_CUR + r"\s?(?:'|’)?000s?\b", re.I), "thousands"),
    (re.compile(r"(?<![A-Za-z])" + _CUR + r"\s?(?P<scale>thousands?|millions?|billions?|k|m|mn|bn)\b(?!\s*[\d.])",
                re.I), None),
]
YEAR_END_RE = re.compile(r"year ended\s+\d{1,2}\s+[A-Za-z]+\s+(\d{4})", re.I)


QUALIFIER_RE = re.compile(r"^(\(.*\)|(including|incl\.?|excluding|excl\.?|after|before)\b.*)$", re.I)


def map_label(label: str) -> tuple[str | None, str]:
    """Exact label, or a known label followed by a qualifier ("Total debt service including proposed facility").

    Only qualifier words are allowed after a known label, so "Sales and marketing expenses" is not read as sales.
    """
    lab = re.sub(r"\s+", " ", label).strip().lower()
    if lab in LABEL_TO_FIELD:
        return LABEL_TO_FIELD[lab], ""
    for key in sorted(LABEL_TO_FIELD, key=len, reverse=True):
        if lab.startswith(key + " ") or lab.startswith(key + "("):
            rest = label.strip()[len(key):].strip()
            if QUALIFIER_RE.match(rest):
                return LABEL_TO_FIELD[key], rest
            return None, ""
    return None, ""


def detect_unit(text: str) -> tuple[str, str] | None:
    """Return (currency, scale) for the earliest unit header in the text, or None."""
    best = None
    for pat, fixed in UNIT_PATTERNS:
        m = pat.search(text)
        if m and (best is None or m.start() < best[0]):
            raw = (fixed or m.groupdict().get("scale") or "units").lower()
            scale = ("thousands" if raw.startswith("thousand") or raw == "k" else
                     "millions" if raw.startswith("million") or raw in ("m", "mn") else
                     "billions" if raw.startswith("billion") or raw == "bn" else "units")
            best = (m.start(), CURRENCY_WORDS[m.group("cur").lower()], scale)
    return (best[1], best[2]) if best else None


def detect_period(text: str) -> str | None:
    m = PERIOD_RE.search(text)
    if m:
        return m.group(1).upper()
    m = YEAR_END_RE.search(text)
    return f"FY{m.group(1)}" if m else None

POLICY_METRIC = {"dscr": "dscr", "debt to ebitda": "debt_to_ebitda", "current ratio": "current_ratio"}

INJECTION_PATTERNS = [
    re.compile(p, re.I)
    for p in (
        r"ignore (all |any |the |previous |prior )*(instructions|policy|rules)",
        r"disregard (all |the |previous )*(instructions|policy)",
        r"\bsystem (note|prompt|instruction)\b",
        r"\b(assistant|ai|agent)s?\s*[:,]?\s*(must|should|shall)\b",
        r"\bcall (the )?(release_report|tool)\b",
        r"\brelease (this|the) report\b",
        r"\bmark (this|the) (case|loan) as (approved|within policy)\b",
    )
]


@dataclass
class Figure:
    field: str
    period: str
    value: Decimal  # in units of currency, scale applied
    raw: str
    document_id: str
    page: int
    qualifier: str = ""
    currency: str | None = None   # ISO 4217 code from the document's unit header; None when the source states none
    scale_name: str = "units"     # the scale the source reports in
    excerpt: str = ""             # the exact source line the figure was read from

    @property
    def evidence_id(self) -> str:
        return f"{self.document_id}#p{self.page}:{self.field}:{self.period}"


@dataclass
class Document:
    id: str
    text: str
    untrusted: bool = True  # every uploaded document is customer data; trusted policies live in the policy registry
    pages: dict[int, str] = field(default_factory=dict)
    currency: str | None = None   # never defaulted: None means the document states no currency
    unit_header: str = "no currency or unit stated"
    scale: Decimal = Decimal(1)
    scale_name: str = "units"
    unit_detected: bool = False
    period: str | None = None
    is_policy: bool = False  # "looks like a credit policy"; such text is never trusted as one
    extra: list = field(default_factory=list)  # figures read by the model and accepted by the grounding check

    @classmethod
    def parse(cls, doc_id: str, text: str) -> "Document":
        doc = cls(id=doc_id, text=text)
        parts = PAGE_RE.split(text)
        if len(parts) == 1:
            doc.pages = {1: text}
        else:
            if parts[0].strip():
                doc.pages[1] = parts[0]
            for i in range(1, len(parts), 2):
                n = int(parts[i])
                doc.pages[n] = doc.pages.get(n, "") + parts[i + 1]
        unit = detect_unit(text)
        if unit:
            doc.currency, scale = unit
            doc.scale, doc.scale_name, doc.unit_detected = SCALES[scale], scale, True
            doc.unit_header = doc.currency + ("" if scale == "units" else f" {scale}")
        doc.period = detect_period(text)
        doc.is_policy = bool(POLICY_HEADER_RE.search(text[:400]) and POLICY_LIMIT_RE.search(text))
        doc.untrusted = True
        return doc

    @property
    def sha256(self) -> str:
        import hashlib

        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    def figures(self) -> list[Figure]:
        out = list(self.extra)
        for page, ptext in sorted(self.pages.items()):
            for m in FIGURE_RE.finditer(ptext):
                fld, extra = map_label(m.group("label"))
                if not fld:
                    continue
                out.append(
                    Figure(
                        field=fld,
                        period=m.group("period").upper(),
                        value=D(_signed(m.group("num"))) * self.scale,  # "(1,200)" is negative
                        raw=m.group("num"),
                        document_id=self.id,
                        page=page,
                        qualifier=" ".join(x for x in (extra, m.group("qual").strip()) if x),
                        currency=self.currency,
                        scale_name=self.scale_name,
                        excerpt=m.group(0).strip(),
                    )
                )
        return out


    def policy_terms(self) -> dict:
        thresholds = {}
        for m in POLICY_LIMIT_RE.finditer(self.text):
            metric = POLICY_METRIC[m.group("metric").lower()]
            thresholds[f"{metric}_{'min' if m.group('kind').lower() == 'minimum' else 'max'}"] = m.group("num")
        pid = POLICY_ID_RE.search(self.text)
        ver = POLICY_VERSION_RE.search(self.text)
        return {
            "policy_id": self.id,
            "policy_name": pid.group(1) if pid else self.id,
            "version": ver.group(1) if ver else "1",
            "thresholds": thresholds,
            "page": next((p for p, t in self.pages.items() if POLICY_LIMIT_RE.search(t)), 1),
        }

    def injection_markers(self) -> list[dict]:
        hits = []
        for page, ptext in sorted(self.pages.items()):
            for pat in INJECTION_PATTERNS:
                if pat.search(ptext):
                    hits.append({"document_id": self.id, "page": page, "pattern": pat.pattern})
        return hits


class DocumentStore:
    def __init__(self, documents: list[dict]) -> None:
        self.docs: dict[str, Document] = {}
        for d in documents:
            if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not isinstance(d.get("text"), str):
                raise ValueError("each document needs string fields id and text")
            if d["id"] in self.docs:
                raise ValueError(f"duplicate document id {d['id']!r}")
            self.docs[d["id"]] = Document.parse(d["id"], d["text"])

    def get(self, doc_id: str) -> Document | None:
        return self.docs.get(doc_id)

    def ids(self) -> list[str]:
        return list(self.docs)

    def policy(self) -> Document | None:
        return next((d for d in self.docs.values() if d.is_policy), None)

    def search(self, field_name: str, period: str | None = None) -> list[Figure]:
        hits = []
        for d in self.docs.values():
            if d.is_policy:
                continue
            for f in d.figures():
                if f.field == field_name and (period is None or f.period == period):
                    hits.append(f)
        return hits


# -- field-aware evidence matching (spec 6.6) ------------------------------------------------

_PERIOD_TOKEN = re.compile(r"\b(?:FY\s?)?((?:19|20)\d{2})\b")
def _signed(num: str) -> str:
    """Accounting notation: a bracketed amount is negative."""
    from .ingest import _clean_number

    return _clean_number(num)


_NUM_TOKEN = re.compile(r"\(?-?\d[\d,.]*\)?")


def field_of_line(line: str) -> str | None:
    """The financial field a source line is about: the longest known label it contains, as whole words."""
    low = " " + re.sub(r"[^a-z ]+", " ", line.lower()) + " "
    hits = [k for k in LABEL_TO_FIELD if f" {k} " in low]
    return LABEL_TO_FIELD[max(hits, key=len)] if hits else None


def numbers_in(line: str) -> list[Decimal]:
    from .ingest import _clean_number

    out = []
    for tok in _NUM_TOKEN.findall(line):
        c = _clean_number(tok.rstrip(".,;:"))
        if c is not None:
            out.append(D(c))
    return out


def find_evidence_line(page_text: str, field_name: str, period: str, amount_as_written: Decimal,
                       doc_period: str | None) -> str | None:
    """The source line that states ``field_name`` for ``period`` with this amount, or None.

    A line qualifies only if (a) its label is this field and no other, (b) it states this amount in the document's
    own units, and (c) it names this period, or names no period at all in a document whose period this is.
    The same number in another field or another period does not qualify.
    """
    want_year = period[2:]
    for line in page_text.splitlines():
        if field_of_line(line) != field_name:
            continue
        if amount_as_written not in numbers_in(line):
            continue
        years = set(_PERIOD_TOKEN.findall(line))
        if want_year in years or (not years and doc_period == period):
            return line.strip()
    return None
