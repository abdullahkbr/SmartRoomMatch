"""Proof of ownership for a guest order: its number AND the phone it was placed with."""

from __future__ import annotations

import hmac
import re
import time

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.db.models import Order
from app.security.rate_limit import RateLimiter, client_key, limiter_store, memory_counts

MAX_FAILURES = 10
WINDOW_S = 15 * 60
_limiter = RateLimiter(MAX_FAILURES, WINDOW_S, limiter_store("order_access"))
#: The in-process hit times, per client. Kept under its old name for tests.
_failures = memory_counts(_limiter.store)

#: The only message for "no such order" and "wrong phone".
NOT_FOUND = "No order matches that order number and phone number."


def _client(request: Request) -> str:
    return client_key(request)


def reset() -> None:
    """Forget every recorded failure (tests)."""
    _limiter.reset()


def authorized_order(db: Session, request: Request, order_id: int, phone: str) -> Order:
    """The order, if ``phone`` is the one it was placed with; otherwise raise."""
    client = _client(request)
    now = time.time()
    if _limiter.blocked(client, now):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes and try again.")

    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 10:
        raise HTTPException(status_code=400, detail="Enter a valid phone number.")

    order = db.query(Order).filter(Order.id == order_id).first()
    stored = str(order.customer_phone) if order is not None else ""
    # Compared even when there is no order, so both failures take the same path.
    if not hmac.compare_digest(stored, digits) or order is None:
        _limiter.record(client, now)
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return order
