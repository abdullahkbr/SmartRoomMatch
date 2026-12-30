"""Customer sessions.

Separate from admin sign-in on purpose. Admin tokens are signed with the
admin's secret and checked by signature alone; customer sessions are random
tokens kept (hashed) in the database. A customer token is not an admin token
(it has no signature, and ``require_admin`` rejects it), and an admin token is
not a customer session (it is not in the table).
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.models import Customer, CustomerSession
from app.db.session import get_db
from app.security.rate_limit import RateLimiter, limiter_store

TOKEN_PREFIX = "rfc_"
SESSION_TTL = timedelta(days=30)

#: Wrong passwords: per client address, and per account (so many addresses
#: cannot together guess one account's password). Registrations: per client.
LOGIN_IP_MAX, LOGIN_ACCOUNT_MAX, LOGIN_WINDOW_S = 10, 5, 15 * 60
REGISTER_MAX, REGISTER_WINDOW_S = 5, 3600
login_ip_limiter = RateLimiter(LOGIN_IP_MAX, LOGIN_WINDOW_S, limiter_store("customer_login_ip"))
login_account_limiter = RateLimiter(LOGIN_ACCOUNT_MAX, LOGIN_WINDOW_S, limiter_store("customer_login_acct"))
register_limiter = RateLimiter(REGISTER_MAX, REGISTER_WINDOW_S, limiter_store("customer_register"))

_bearer = HTTPBearer(auto_error=False)


def account_key(email: str) -> str:
    """A bounded key for one account's attempts (the e-mail itself is not stored in the limiter)."""
    return "a:" + hashlib.sha256(email.encode()).hexdigest()[:40]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def issue_session(db: Session, customer: Customer) -> tuple[str, datetime]:
    """Start a session; returns (token, expiry). The token is shown once: only its hash is kept."""
    now = _utcnow()
    # Tidy this customer's finished sessions while here.
    db.query(CustomerSession).filter(CustomerSession.customer_id == customer.id,
                                     CustomerSession.expires_at <= now).delete(synchronize_session=False)
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    expires = now + SESSION_TTL
    db.add(CustomerSession(customer_id=customer.id, token_hash=_hash(token), created_at=now, expires_at=expires))
    db.commit()
    return token, expires


@dataclass
class Authed:
    customer: Customer
    session_id: int


def require_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Authed:
    """Dependency for every account route: the signed-in customer, or 401."""
    unauthorised = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Please sign in.",
                                 headers={"WWW-Authenticate": "Bearer"})
    token = credentials.credentials if credentials else ""
    if not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        raise unauthorised
    row = (db.query(CustomerSession)
           .filter(CustomerSession.token_hash == _hash(token), CustomerSession.expires_at > _utcnow())
           .first())
    if row is None:
        raise unauthorised
    customer = db.get(Customer, row.customer_id)
    if customer is None:
        raise unauthorised
    return Authed(customer=customer, session_id=row.id)
