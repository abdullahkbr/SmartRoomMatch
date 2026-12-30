"""Limits guessing of coupon codes."""

from __future__ import annotations

import time

from fastapi import HTTPException, Request

MAX_FAILURES = 10
WINDOW_S = 15 * 60
_failures: dict[str, list[float]] = {}


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _recent(client: str, now: float) -> list[float]:
    times = [t for t in _failures.get(client, []) if now - t < WINDOW_S]
    if times:
        _failures[client] = times
    else:
        _failures.pop(client, None)
    return times


def reset() -> None:
    _failures.clear()


def check(request: Request) -> None:
    """Raise 429 if this client has used up its failed attempts."""
    if len(_recent(_client(request), time.time())) >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes and try again.")


def record_failure(request: Request) -> None:
    client, now = _client(request), time.time()
    _failures[client] = _recent(client, now) + [now]
