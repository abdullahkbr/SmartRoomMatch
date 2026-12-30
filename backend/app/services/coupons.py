"""Coupons (UC-12): one place that validates a code and works out the discount."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

#: The one message for every kind of failure: malformed, unknown, switched off.
INVALID_MESSAGE = "Invalid coupon code"

#: Least a customer can be asked to pay.
MIN_PAYABLE = Decimal("1.00")

_CODE = re.compile(r"^[A-Za-z0-9-]{3,32}$")
_CENT = Decimal("0.01")


def money(value) -> Decimal:
    """Any number-like value as a Decimal rounded half-up to two places."""
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def normalize_code(raw) -> str | None:
    """The canonical (upper-case) code, or None when it cannot be a code."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text.upper() if _CODE.fullmatch(text) else None


@dataclass(frozen=True)
class Quote:
    code: str
    discount_type: str
    subtotal: Decimal
    discount: Decimal
    total: Decimal


def compute_discount(subtotal: Decimal, discount_type: str, value) -> Decimal:
    """The rupees taken off ``subtotal``, rounded and capped (never negative)."""
    subtotal = money(subtotal)
    value = Decimal(str(value))
    if discount_type == "percent":
        raw = (subtotal * value / Decimal(100)).quantize(_CENT, rounding=ROUND_HALF_UP)
    elif discount_type == "fixed":
        raw = money(value)
    else:
        return Decimal("0.00")
    # Cannot exceed the subtotal, and must leave at least MIN_PAYABLE to pay.
    ceiling = max(subtotal - MIN_PAYABLE, Decimal("0.00"))
    return max(Decimal("0.00"), min(raw, ceiling))


def quote(subtotal, coupon) -> Quote | None:
    """Apply ``coupon`` (a row, or None) to ``subtotal``; None means "invalid"."""
    if coupon is None or not getattr(coupon, "is_active", False):
        return None
    sub = money(subtotal)
    discount = compute_discount(sub, coupon.discount_type, coupon.value)
    return Quote(code=coupon.code, discount_type=coupon.discount_type,
                 subtotal=sub, discount=discount, total=sub - discount)
