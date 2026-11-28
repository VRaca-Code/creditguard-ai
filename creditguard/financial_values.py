"""Typed financial values with currency, scale, period and source evidence (spec 6.3 and 6.6).

Every extracted figure becomes a ``FinancialValue``. Currency is never defaulted: ``None`` means the source states
no currency, and such a value cannot enter a calculation or be reported as an amount. Values in different
currencies are only combined after a conversion with an approved rate, and the conversion is recorded with its
provenance.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ISO 4217 codes accepted for financial statements. Extend as needed; unknown codes are rejected, not guessed.
ISO_CURRENCIES = frozenset(
    "EUR USD GBP CHF JPY CNY CAD AUD NZD SEK NOK DKK PLN CZK HUF RON BGN ISK TRY ZAR SGD HKD INR BRL MXN AED SAR".split()
)
Scale = Literal["units", "thousands", "millions", "billions"]


def _iso(v: str | None) -> str | None:
    if v is None:
        return None
    if v not in ISO_CURRENCIES:
        raise ValueError(f"{v!r} is not a supported ISO 4217 currency code")
    return v


class FxConversion(BaseModel):
    model_config = ConfigDict(frozen=True)

    original_currency: str
    target_currency: str
    rate: Decimal = Field(gt=0, description="units of target currency per one unit of original currency")
    rate_source: str
    rate_date: dt.date
    original_amount: Decimal
    converted_amount: Decimal
    methodology: str = "original amount multiplied by an approved rate for the reporting period end"
    approved_by: str


class FinancialValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    field_name: str
    amount: Decimal                      # in currency units, the source scale already applied
    currency: str | None                 # ISO 4217; None when the source states no currency
    scale: Scale                         # the scale the source reports in
    reporting_period: str = Field(pattern=r"^FY\d{4}$")
    document_id: str
    evidence_id: str
    page_number: int | None
    source_excerpt: str
    origin: Literal["rule_reader", "model_grounded"] = "rule_reader"
    conversion: FxConversion | None = None

    _check_currency = field_validator("currency")(classmethod(lambda cls, v: _iso(v)))

    @classmethod
    def from_figure(cls, fig) -> "FinancialValue":
        return cls(
            field_name=fig.field, amount=fig.value, currency=fig.currency, scale=fig.scale_name,
            reporting_period=fig.period, document_id=fig.document_id, evidence_id=fig.evidence_id,
            page_number=fig.page, source_excerpt=fig.excerpt,
            origin="model_grounded" if fig.qualifier == "read by the model" else "rule_reader",
        )


class FxRate(BaseModel):
    model_config = ConfigDict(frozen=True)

    base: str
    quote: str
    rate: Decimal = Field(gt=0)          # quote units per one base unit
    source: str
    as_of: dt.date
    approved_by: str

    _check_base = field_validator("base", "quote")(classmethod(lambda cls, v: _iso(v)))


class FxRateTable:
    """Approved exchange rates, maintained by an authorised administrator. Empty unless configured: CreditGuard
    never fetches or invents a rate."""

    def __init__(self, rates: list[FxRate] | None = None) -> None:
        self.rates = {(r.base, r.quote): r for r in rates or []}

    @classmethod
    def from_file(cls, path: str | None) -> "FxRateTable":
        if not path:
            return cls()
        data = json.loads(Path(path).read_text())
        return cls([FxRate(**r) for r in data])

    def convert(self, v: FinancialValue, target: str) -> FinancialValue | None:
        if v.currency is None:
            return None
        if v.currency == target:
            return v
        r = self.rates.get((v.currency, target))
        if r is None:
            return None
        converted = (v.amount * r.rate).quantize(Decimal("0.01"))
        conv = FxConversion(original_currency=v.currency, target_currency=target, rate=r.rate, rate_source=r.source,
                            rate_date=r.as_of, original_amount=v.amount, converted_amount=converted,
                            approved_by=r.approved_by)
        return v.model_copy(update={"amount": converted, "currency": target, "conversion": conv})


def case_currency(values: list[FinancialValue]) -> str | None:
    """The currency most of the case's figures are stated in; None if none states a currency."""
    counts = Counter(v.currency for v in values if v.currency)
    return counts.most_common(1)[0][0] if counts else None


def align_currencies(values: dict[str, FinancialValue], target: str | None, fx: FxRateTable):
    """Bring calculation inputs to one currency. Returns (aligned values, problem): problem is None,
    'currency_unknown' (an input states no currency) or 'currency_mismatch' (no approved rate)."""
    if any(v.currency is None for v in values.values()):
        return None, "currency_unknown"
    currencies = {v.currency for v in values.values()}
    if len(currencies) == 1:
        return values, None
    if target is None:
        return None, "currency_mismatch"
    out = {}
    for k, v in values.items():
        c = fx.convert(v, target)
        if c is None:
            return None, "currency_mismatch"
        out[k] = c
    return out, None
