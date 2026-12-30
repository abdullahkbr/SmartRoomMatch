"""Automatic expiry of unpaid Safepay orders (finding S-4)."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.api import payments
from app.config import get_settings
from app.db.models import Order

logger = logging.getLogger(__name__)

#: Orders handled per sweep, so one sweep stays short; the next picks up the rest.
SWEEP_BATCH = 50

#: Expired rate-limit rows are cleaned up at most this often, riding on this loop.
RATE_LIMIT_CLEANUP_EVERY_S = 900


def expire_due_orders(db: Session, *, now: datetime | None = None, limit: int = SWEEP_BATCH) -> dict[str, int]:
    """Expire every unpaid Safepay order past its limit."""
    now = now or datetime.now(timezone.utc)
    minutes = get_settings().ORDER_EXPIRY_MINUTES
    cutoff = now - timedelta(minutes=minutes)
    ids = [row[0] for row in (
        db.query(Order.id)
        .filter(Order.payment_method == "safepay", Order.status == "pending",
                Order.payment_status.in_(payments.UNPAID_STATUSES), Order.created_at <= cutoff)
        .order_by(Order.created_at)
        .limit(limit)
        .all())]
    db.commit()
    counts = {"expired": 0, "paid": 0, "unchecked": 0, "not_due": 0}
    for order_id in ids:
        try:
            counts[payments.expire_order(db, order_id, now=now)] += 1
        except Exception as exc:                            # one bad order must not stop the rest
            db.rollback()
            logger.warning("Order #%s: expiry failed (%s).", order_id, exc)
    return counts


def sweep_once() -> dict[str, int]:
    """One sweep in its own database session."""
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        counts = expire_due_orders(db)
        if counts["expired"] or counts["paid"]:
            logger.info("Order expiry sweep: %s", counts)
        return counts
    finally:
        db.close()


async def sweep_forever(interval_s: int) -> None:
    """Sweep now and then every ``interval_s`` seconds, until cancelled."""
    last_cleanup: float | None = None
    while True:
        try:
            await asyncio.to_thread(sweep_once)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Order expiry sweep failed: %s", exc)
        if last_cleanup is None or time.monotonic() - last_cleanup >= RATE_LIMIT_CLEANUP_EVERY_S:
            last_cleanup = time.monotonic()
            try:                                    # apart from the order sweep: neither can break the other
                from app.security.rate_limit import cleanup_once
                await asyncio.to_thread(cleanup_once)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Rate-limit cleanup failed: %s", exc)
        await asyncio.sleep(max(5, int(interval_s)))
