"""Decimal arithmetic and the fixed output formatting rules."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TWO = Decimal("0.01")
ONE = Decimal("0.1")


def D(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise TypeError("floats are not accepted for money; pass a decimal string")
    try:
        return Decimal(str(value).replace(",", "").strip())
    except InvalidOperation as exc:
        raise ValueError(f"not a decimal number: {value!r}") from exc


def plain(value: Decimal) -> str:
    """Plain decimal string with no separators or exponent: '2500000', '1.25'."""
    value = D(value)
    if value == value.to_integral():
        return str(value.quantize(Decimal(1)))
    s = format(value.normalize(), "f")
    return s


def ratio(value: Decimal) -> str:
    return f"{D(value).quantize(TWO, rounding=ROUND_HALF_UP)}x"


def ratio_value(value: Decimal) -> Decimal:
    return D(value).quantize(TWO, rounding=ROUND_HALF_UP)


def pct(value: Decimal) -> str:
    return f"{D(value).quantize(ONE, rounding=ROUND_HALF_UP)}%"


def amount(value: Decimal, currency: str = "EUR") -> str:
    """EUR 26.0M, EUR 450k, EUR 1.25M. Always a currency code and a scale."""
    v = D(value)
    a = abs(v)
    if a >= Decimal(1_000_000):
        scaled, suffix = v / Decimal(1_000_000), "M"
    else:
        scaled, suffix = v / Decimal(1_000), "k"
    q = scaled.quantize(ONE, rounding=ROUND_HALF_UP)
    if q != scaled:  # keep precision rather than silently rounding a figure
        q = scaled.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP).normalize()
        q = q if q.as_tuple().exponent <= -1 else q.quantize(ONE)
    return f"{currency} {format(q, 'f')}{suffix}"
