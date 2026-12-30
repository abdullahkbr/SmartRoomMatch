"""Interaction logging — the data behind the admin dashboard's charts."""

import logging
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.db.models import Event
from app.db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/events", tags=["analytics"])

KINDS = {"view", "click", "search", "visit"}

#: Long queries are pastes, not searches, and bloat the grouping.
_MAX_QUERY = 120
_MAX_PATH = 200


class EventIn(BaseModel):
    kind: str
    product_id: int | None = None
    query: str | None = None
    referrer: str | None = None
    path: str | None = None

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in KINDS:
            raise ValueError(f"kind must be one of {sorted(KINDS)}")
        return v


def _host_of(referrer: str | None) -> str | None:
    """Reduce a referrer to its host, or None for same-site and direct."""
    if not referrer:
        return None
    try:
        host = urlparse(referrer).netloc.lower()
    except Exception:
        return None
    if not host:
        return None
    # Our own pages are not a traffic source.
    if host.startswith(("127.0.0.1", "localhost")):
        return None
    return host[:120].removeprefix("www.")


@router.post("", status_code=204, summary="Record one interaction")
def record(payload: EventIn, request: Request, db: Session = Depends(get_db)):
    try:
        event = Event(
            kind=payload.kind,
            product_id=payload.product_id,
            query=(payload.query or "").strip()[:_MAX_QUERY].lower() or None,
            # Prefer what the page reported; fall back to the browser's own
            # header, which is absent on direct visits.
            referrer=_host_of(payload.referrer or request.headers.get("referer")),
            path=(payload.path or "")[:_MAX_PATH] or None,
        )
        db.add(event)
        db.commit()
    except Exception as exc:
        db.rollback()
        # Never surfaced: the shopper's page must not care that a chart lost
        # a row. 204 either way.
        logger.warning("Event not recorded (non-fatal): %s", exc)
    return None
