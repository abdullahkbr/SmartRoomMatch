"""Admin authentication."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.security.rate_limit import RateLimiter, limiter_store, memory_counts

logger = logging.getLogger(__name__)

#: How long a login lasts before the operator has to sign in again.
TOKEN_TTL_S = 8 * 60 * 60

MAX_LOGIN_FAILURES = 5
LOGIN_WINDOW_S = 15 * 60
_limiter = RateLimiter(MAX_LOGIN_FAILURES, LOGIN_WINDOW_S, limiter_store("admin_login"))
#: The in-process hit times, per client. Kept under its old name for tests.
_login_failures = memory_counts(_limiter.store)


def login_blocked(client: str) -> bool:
    """Whether this client has used up its failed attempts for now."""
    return _limiter.blocked(client)


def record_login_failure(client: str) -> None:
    _limiter.record(client)


def clear_login_failures(client: str) -> None:
    _limiter.clear(client)

_bearer = HTTPBearer(auto_error=False)


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _secret() -> bytes:
    """Signing key."""
    settings = get_settings()
    key = settings.ADMIN_TOKEN_SECRET or settings.ADMIN_PASSWORD
    return key.encode("utf-8")


def admin_enabled() -> bool:
    """Admin is off unless a password is set — off, not open."""
    return bool(get_settings().ADMIN_PASSWORD)


def verify_password(candidate: str) -> bool:
    """Constant-time comparison, so a wrong guess leaks no timing signal."""
    if not admin_enabled():
        return False
    return hmac.compare_digest(candidate, get_settings().ADMIN_PASSWORD)


def issue_token() -> tuple[str, int]:
    """Return (token, unix expiry)."""
    expires = int(time.time()) + TOKEN_TTL_S
    payload = {"sub": "admin", "iat": int(time.time()), "exp": expires,
               "jti": secrets.token_hex(8)}
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    signature = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}", expires


def _token_is_valid(token: str) -> bool:
    try:
        body, signature = token.split(".", 1)
    except ValueError:
        return False
    expected = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    # Compare before parsing: an unsigned payload is not worth reading.
    if not hmac.compare_digest(signature, expected):
        return False
    try:
        payload = json.loads(_b64d(body))
    except Exception:
        return False
    return int(payload.get("exp", 0)) > time.time()


def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """Dependency guarding every admin route."""
    if not admin_enabled():
        # 503 rather than 401: there is no password that would work, so this
        # is a server that has not been set up, not a rejected credential.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin access is not configured. Set ADMIN_PASSWORD in the backend .env.",
        )
    if credentials is None or not _token_is_valid(credentials.credentials):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )
