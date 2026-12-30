"""Signals that help an admin decide which orders deserve a second look.

A signal is a REASON TO LOOK, never a finding. Plenty of honest customers share
a phone with family, order twice, or send gifts to one address, so nothing here
labels anyone as fake, blocks an order, or changes its status. The admin sees
the signals next to the order and decides. Phone verification is shown on its
own: "verified" means the customer received a text code at that number when
ordering; "not verified" means nobody checked (every order from before this
feature, and any order placed while verification was off).

``review_signals`` is a pure function over order objects, so it is simple to test.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, Iterable

NOTE = ("Signals are prompts for a manual check. They are not proof that a customer or an identity is fake.")

#: How far back, and how many, before a pattern is worth a look.
SAME_PHONE_WINDOW = timedelta(hours=24)
SAME_PHONE_ORDERS = 3
SHARED_WINDOW = timedelta(days=7)
PHONE_WITH_EMAILS = 3          # one phone used with this many different e-mail addresses
ADDRESS_WITH_PHONES = 3        # one address used with this many different phone numbers
LARGE_COD_RUPEES = 50_000      # cash on delivery, from an unverified phone, at or above this

LABELS = {
    "phone_not_verified": "Phone number was not verified by a text code.",
    "many_orders_same_phone": f"{SAME_PHONE_ORDERS} or more orders from this phone within 24 hours.",
    "phone_with_many_emails": f"This phone was used with {PHONE_WITH_EMAILS} or more different e-mail addresses within 7 days.",
    "address_with_many_phones": f"This address was used with {ADDRESS_WITH_PHONES} or more different phone numbers within 7 days.",
    "large_unverified_cod": f"Cash on delivery of Rs.{LARGE_COD_RUPEES:,} or more from an unverified phone.",
}


def verification_status(order: Any) -> str:
    return "phone_verified" if getattr(order, "phone_verified", False) else "phone_not_verified"


def _address_key(address: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (address or "").lower()).strip()


def _email_key(email: str | None) -> str:
    return (email or "").strip().lower()


def _recent(others: Iterable[Any], order: Any, window: timedelta) -> list[Any]:
    """Orders (the order itself included) placed in the ``window`` up to this order's time."""
    t = getattr(order, "created_at", None)
    if t is None:
        return [order]
    return [o for o in others if getattr(o, "created_at", None) is not None and t - window <= o.created_at <= t]


def review_signals(orders: list[Any]) -> dict[int, list[dict[str, str]]]:
    """For each order, the signals worth an admin's attention: ``{order_id: [{"code", "label"}]}``.

    ``orders`` should be the recent orders; an order is compared with the others
    in the list that were placed before it, inside each window.
    """
    by_phone: dict[str, list[Any]] = {}
    by_address: dict[str, list[Any]] = {}
    for o in orders:
        by_phone.setdefault(getattr(o, "customer_phone", ""), []).append(o)
        key = _address_key(getattr(o, "shipping_address", None))
        if key:
            by_address.setdefault(key, []).append(o)

    result: dict[int, list[dict[str, str]]] = {}
    for o in orders:
        codes: list[str] = []
        verified = bool(getattr(o, "phone_verified", False))
        if not verified:
            codes.append("phone_not_verified")
        same_phone_day = _recent(by_phone.get(o.customer_phone, []), o, SAME_PHONE_WINDOW)
        if len(same_phone_day) >= SAME_PHONE_ORDERS:
            codes.append("many_orders_same_phone")
        same_phone_week = _recent(by_phone.get(o.customer_phone, []), o, SHARED_WINDOW)
        if len({_email_key(x.customer_email) for x in same_phone_week}) >= PHONE_WITH_EMAILS:
            codes.append("phone_with_many_emails")
        akey = _address_key(getattr(o, "shipping_address", None))
        if akey:
            same_address = _recent(by_address.get(akey, []), o, SHARED_WINDOW)
            if len({x.customer_phone for x in same_address}) >= ADDRESS_WITH_PHONES:
                codes.append("address_with_many_phones")
        if (not verified and o.payment_method == "cod" and (o.total_amount or 0) >= LARGE_COD_RUPEES):
            codes.append("large_unverified_cod")
        result[o.id] = [{"code": c, "label": LABELS[c]} for c in codes]
    return result


def needs_review(signals: list[dict[str, str]]) -> bool:
    """True when something beyond the plain "phone not verified" is present.

    Not being verified is shown separately (it is true of every older order),
    so on its own it does not put an order in the "needs review" list.
    """
    return any(s["code"] != "phone_not_verified" for s in signals)
