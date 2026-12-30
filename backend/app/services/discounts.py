"""Product discounts: the one place that validates a discount, decides whether it applies right now and works out the price."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from app.db.models import ProductDiscount
from app.services.coupons import MIN_PAYABLE, compute_discount, money

TYPES = ("percent", "fixed")

# What a discount is doing right now.
ACTIVE, INACTIVE, SCHEDULED, EXPIRED, NOT_APPLICABLE = (
    "active", "inactive", "scheduled", "expired", "not_applicable")


class DiscountError(ValueError):
    """A discount the admin asked for is not allowed; the message says why."""


@dataclass(frozen=True)
class Offer:
    """What a product costs while its discount applies."""
    original: Decimal
    sale: Decimal
    saved: Decimal
    label: str


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def fits_price(price, discount_type: str, value) -> bool:
    """Whether this discount takes something off and leaves at least Rs. 1 to pay."""
    price, value = money(price), Decimal(str(value))
    off = money(price * value / Decimal(100)) if discount_type == "percent" else money(value)
    return Decimal("0.00") < off <= price - MIN_PAYABLE


def validate(price, discount_type: str, value, starts_at=None, ends_at=None) -> None:
    if discount_type not in TYPES:
        raise DiscountError("Discount type must be 'percent' or 'fixed'.")
    value = Decimal(str(value))
    if not value.is_finite() or value <= 0:
        raise DiscountError("Discount value must be more than zero.")
    if value != money(value):
        raise DiscountError("Discount value can have at most two decimal places.")
    if discount_type == "percent" and value > 100:
        raise DiscountError("A percentage discount cannot be more than 100.")
    if discount_type == "fixed" and value > money(price):
        raise DiscountError("A fixed discount cannot be more than the product price.")
    if not fits_price(price, discount_type, value):
        raise DiscountError("The discounted price must be at least Rs. 1 and lower than the original price.")
    if starts_at is not None and ends_at is not None and _aware(ends_at) <= _aware(starts_at):
        raise DiscountError("The expiry date must be after the start date.")


def status_of(discount, price, now: datetime | None = None) -> str:
    now = _aware(now or datetime.now(timezone.utc))
    if not discount.is_active:
        return INACTIVE
    if discount.ends_at is not None and now >= _aware(discount.ends_at):
        return EXPIRED
    if discount.starts_at is not None and now < _aware(discount.starts_at):
        return SCHEDULED
    if discount.discount_type not in TYPES or not fits_price(price, discount.discount_type, discount.value):
        return NOT_APPLICABLE
    return ACTIVE


def label_for(discount_type: str, value) -> str:
    value = money(value)
    number = f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"
    return f"{number}% OFF" if discount_type == "percent" else f"Rs. {number} OFF"


def offers_for(db, products) -> dict[int, Offer]:
    """The discounts applying right now to these products, by product id."""
    by_id = {p.id: p for p in products}
    if not by_id:
        return {}
    rows = db.query(ProductDiscount).filter(ProductDiscount.product_id.in_(list(by_id))).all()
    now = datetime.now(timezone.utc)
    found = {d.product_id: offer_for(by_id[d.product_id].price, d, now) for d in rows if d.product_id in by_id}
    return {pid: offer for pid, offer in found.items() if offer is not None}


def offer_for(price, discount, now: datetime | None = None) -> Offer | None:
    """The discounted price of a product, or None when the full price applies."""
    if discount is None or status_of(discount, price, now) != ACTIVE:
        return None
    original = money(price)
    saved = compute_discount(original, discount.discount_type, discount.value)
    return Offer(original=original, sale=original - saved, saved=saved,
                 label=label_for(discount.discount_type, discount.value))
