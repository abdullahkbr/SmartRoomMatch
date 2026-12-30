"""Shared rate limiting.

Four places limit how often one client may try something (admin login, order
look-up, receipt/Safepay access, reviews). They used to keep a private dict
each. They now share one small interface, so where the counts are kept can
change in one place later without touching the endpoints.

Today the only storage is in memory (``MemoryStore``): counts are per process
and are lost on restart, exactly as before.

A "key" is whatever a limit is counted per; today it is always the client's
address, from ``client_key``. A "hit" is one timestamp inside a sliding window.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Protocol

from fastapi import Request
from sqlalchemy import text

logger = logging.getLogger(__name__)


def client_key(request: Request) -> str:
    """Who a limit is counted against: the address the connection came from.

    This is ``request.client.host``, which uvicorn already replaces with the
    forwarded address when (and only when) the connection comes from a proxy
    it was told to trust. Forwarding headers are never read here.
    """
    return request.client.host if request.client else "unknown"


class RateLimitStore(Protocol):
    """Where hits are kept. Every method is one atomic step for its key."""

    def count(self, key: str, window_s: float, now: float, inclusive: bool = False) -> int:
        """Hits for ``key`` still inside the window."""

    def add(self, key: str, window_s: float, now: float, inclusive: bool = False) -> int:
        """Record a hit at ``now``; return how many are now inside the window."""

    def add_if_below(self, key: str, limit: int, window_s: float, now: float, inclusive: bool = False) -> bool:
        """Record a hit only if fewer than ``limit`` are inside the window. True when recorded."""

    def clear(self, key: str) -> None:
        """Forget every hit for ``key``."""

    def reset(self) -> None:
        """Forget everything."""


class MemoryStore:
    """Hits kept in this process's memory, newest last.

    ``data`` maps key -> list of hit times. It is public because tests (and
    older call sites) look at it directly; it is always the same dict object.
    A key with no hits left is removed, so idle clients cost no memory.
    """

    def __init__(self) -> None:
        self.data: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _live(self, key: str, window_s: float, now: float, inclusive: bool) -> list[float]:
        # A hit exactly ``window_s`` old has expired, unless ``inclusive``.
        times = [t for t in self.data.get(key, []) if (now - t <= window_s if inclusive else now - t < window_s)]
        if times:
            self.data[key] = times
        else:
            self.data.pop(key, None)
        return times

    def count(self, key, window_s, now, inclusive=False) -> int:
        with self._lock:
            return len(self._live(key, window_s, now, inclusive))

    def add(self, key, window_s, now, inclusive=False) -> int:
        with self._lock:
            times = self._live(key, window_s, now, inclusive) + [now]
            self.data[key] = times
            return len(times)

    def add_if_below(self, key, limit, window_s, now, inclusive=False) -> bool:
        with self._lock:
            times = self._live(key, window_s, now, inclusive)
            if len(times) >= limit:
                return False
            self.data[key] = times + [now]
            return True

    def clear(self, key) -> None:
        with self._lock:
            self.data.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self.data.clear()


class RateLimiter:
    """One policy ("at most ``max_attempts`` per ``window_s``") over a store.

    Two ways to use it, matching how the existing limits behave:

    * **Failures only** (admin login, order look-up, receipt/Safepay access):
      ``blocked`` first, then ``record`` only when the attempt fails, and
      ``clear`` where a success wipes the slate.
    * **Every attempt** (reviews): ``allow``, which refuses when full and
      otherwise counts the attempt in the same step.
    """

    def __init__(self, max_attempts: int, window_s: float, store: RateLimitStore | None = None,
                 *, inclusive_window: bool = False) -> None:
        self.max_attempts = max_attempts
        self.window_s = window_s
        self.store: RateLimitStore = store if store is not None else MemoryStore()
        self._inclusive = inclusive_window

    def _now(self, now: float | None) -> float:
        return time.time() if now is None else now

    def hits(self, key: str, now: float | None = None) -> int:
        return self.store.count(key, self.window_s, self._now(now), self._inclusive)

    def blocked(self, key: str, now: float | None = None) -> bool:
        """Whether ``key`` has used up its attempts."""
        return self.hits(key, now) >= self.max_attempts

    def record(self, key: str, now: float | None = None) -> None:
        self.store.add(key, self.window_s, self._now(now), self._inclusive)

    def allow(self, key: str, now: float | None = None) -> bool:
        """Count this attempt unless ``key`` is already full. False means refused."""
        return self.store.add_if_below(key, self.max_attempts, self.window_s, self._now(now), self._inclusive)

    def clear(self, key: str) -> None:
        self.store.clear(key)

    def reset(self) -> None:
        self.store.reset()


# ── PostgreSQL storage ────────────────────────────────────────────────────

# Each statement below is one atomic step per (scope, key). The window is
# measured on the database's clock (now()), so several backend workers agree
# whatever their own clocks say; the ``now`` the limiter passes in is ignored.
# A hit exactly ``window`` old has expired unless :inc, as in MemoryStore.

#: The hits still inside the window, oldest first, from the row's array ``h``.
_LIVE = """ARRAY(
    SELECT u.h FROM unnest({h}) WITH ORDINALITY AS u(h, ord)
    WHERE u.h > now() - make_interval(secs => CAST(:w AS double precision))
       OR (:inc AND u.h = now() - make_interval(secs => CAST(:w AS double precision)))
    ORDER BY u.ord)"""

_COUNT = text(f"""
    SELECT cardinality({_LIVE.format(h="hits")}) FROM rate_limits WHERE scope = :s AND key = :k""")

# Create the row or, if it exists, drop the expired hits and append this one,
# in a single statement: the row lock serialises concurrent callers.
_ADD = text(f"""
    INSERT INTO rate_limits (scope, key, hits) VALUES (:s, :k, ARRAY[now()])
    ON CONFLICT (scope, key) DO UPDATE
       SET hits = {_LIVE.format(h="rate_limits.hits")} || now()
    RETURNING cardinality(hits)""")

# Make sure the row exists (a no-op when it does), then lock it, drop the
# expired hits and append this one only if fewer than :lim remain, in one
# UPDATE. Callers queue on the row lock, so none can read a stale count.
_ENSURE_ROW = text("""
    INSERT INTO rate_limits (scope, key, hits) VALUES (:s, :k, '{}') ON CONFLICT (scope, key) DO NOTHING""")
_ADD_IF_BELOW = text(f"""
    WITH locked AS (
        SELECT scope, key, hits FROM rate_limits WHERE scope = :s AND key = :k FOR UPDATE
    ), live AS (
        SELECT scope, key, {_LIVE.format(h="locked.hits")} AS hits FROM locked
    )
    UPDATE rate_limits r
       SET hits = CASE WHEN cardinality(live.hits) >= :lim THEN live.hits ELSE live.hits || now() END
      FROM live
     WHERE r.scope = live.scope AND r.key = live.key
    RETURNING cardinality(live.hits) < :lim AS allowed""")

_CLEAR = text("DELETE FROM rate_limits WHERE scope = :s AND key = :k")
_RESET = text("DELETE FROM rate_limits WHERE scope = :s")


class PostgresStore:
    """Hits kept in the ``rate_limits`` table, so they survive a restart and are shared by every worker.

    One store per limit: ``scope`` names it ("admin_login") and keeps its rows
    apart from the others'. Every call opens its own short connection and
    commits before returning, so a hit is saved even when the request that made
    it fails or rolls back, and no request transaction is held open.

    Raises on a database error; wrap it in ``FallbackStore`` to keep guarded
    endpoints working through one. The table is created at startup with the
    rest (``Base.metadata.create_all``).
    """

    def __init__(self, scope: str, engine: Any = None) -> None:
        if not scope or len(scope) > 40:
            raise ValueError("scope must be 1 to 40 characters")
        self.scope = scope
        self._engine = engine

    @property
    def engine(self):
        if self._engine is None:
            from app.db.session import engine  # the application's engine, resolved on first use
            self._engine = engine
        return self._engine

    def _args(self, key: str, window_s: float, inclusive: bool, **more) -> dict[str, Any]:
        return {"s": self.scope, "k": key, "w": float(window_s), "inc": bool(inclusive), **more}

    # The *_on methods take a connection, so a test can run them inside one
    # transaction (where now() is fixed) to check an exact boundary.
    def _count_on(self, conn, key, window_s, inclusive=False) -> int:
        return int(conn.execute(_COUNT, self._args(key, window_s, inclusive)).scalar() or 0)

    def _add_on(self, conn, key, window_s, inclusive=False) -> int:
        return int(conn.execute(_ADD, self._args(key, window_s, inclusive)).scalar_one())

    def _add_if_below_on(self, conn, key, limit, window_s, inclusive=False) -> bool:
        conn.execute(_ENSURE_ROW, {"s": self.scope, "k": key})
        return bool(conn.execute(_ADD_IF_BELOW, self._args(key, window_s, inclusive, lim=int(limit))).scalar_one())

    def count(self, key, window_s, now, inclusive=False) -> int:
        with self.engine.begin() as conn:
            return self._count_on(conn, key, window_s, inclusive)

    def add(self, key, window_s, now, inclusive=False) -> int:
        with self.engine.begin() as conn:
            return self._add_on(conn, key, window_s, inclusive)

    def add_if_below(self, key, limit, window_s, now, inclusive=False) -> bool:
        with self.engine.begin() as conn:
            return self._add_if_below_on(conn, key, limit, window_s, inclusive)

    def clear(self, key) -> None:
        with self.engine.begin() as conn:
            conn.execute(_CLEAR, {"s": self.scope, "k": key})

    def reset(self) -> None:
        """Forget every hit of this store's scope (other limits' rows stay)."""
        with self.engine.begin() as conn:
            conn.execute(_RESET, {"s": self.scope})


class FallbackStore:
    """Use ``primary``; if it raises, log it and use ``fallback`` instead.

    A guarded endpoint therefore never fails because the rate-limit database
    did, and the limit never silently switches off: the in-memory ``fallback``
    keeps counting, per process. After a failure the primary is left alone for
    ``retry_after_s`` seconds, so a database that is down is not asked (and
    waited on) by every request. Counts kept in the fallback are not copied
    back to the primary when it returns.
    """

    def __init__(self, primary: RateLimitStore, fallback: RateLimitStore | None = None, *,
                 retry_after_s: float = 30.0, clock=time.monotonic) -> None:
        self.primary = primary
        self.fallback: RateLimitStore = fallback if fallback is not None else MemoryStore()
        self.retry_after_s = retry_after_s
        self._clock = clock
        self._down_until = 0.0
        self.using_fallback = False

    def _call(self, name: str, *args, **kwargs):
        if self._clock() >= self._down_until:
            try:
                result = getattr(self.primary, name)(*args, **kwargs)
                if self.using_fallback:
                    logger.warning("Rate limiting: the database store is working again.")
                    self.using_fallback = False
                return result
            except Exception as exc:
                self._down_until = self._clock() + self.retry_after_s
                self.using_fallback = True
                logger.warning("Rate limiting: the database store failed (%s: %s); counting in memory for %ss.",
                               type(exc).__name__, str(exc).strip().splitlines()[0][:160] if str(exc).strip() else "",
                               self.retry_after_s)
        return getattr(self.fallback, name)(*args, **kwargs)

    def count(self, key, window_s, now, inclusive=False) -> int:
        return self._call("count", key, window_s, now, inclusive)

    def add(self, key, window_s, now, inclusive=False) -> int:
        return self._call("add", key, window_s, now, inclusive)

    def add_if_below(self, key, limit, window_s, now, inclusive=False) -> bool:
        return self._call("add_if_below", key, limit, window_s, now, inclusive)

    def clear(self, key) -> None:
        self._call("clear", key)

    def reset(self) -> None:
        self._call("reset")


# ── Choosing the store ────────────────────────────────────────────────────

def limiter_store(scope: str, backend: str | None = None) -> RateLimitStore:
    """The store for one limit, as the application is configured (RATE_LIMIT_BACKEND).

    "postgres": counts live in the ``rate_limits`` table under ``scope``, with an
    in-memory fallback if the database fails. Every such store shares the
    application's one engine (resolved on first use). "memory": this process only.
    The table itself is made at startup with the rest (``Base.metadata.create_all``).
    """
    if backend is None:
        from app.config import get_settings
        backend = get_settings().RATE_LIMIT_BACKEND
    if backend == "memory":
        return MemoryStore()
    if backend == "postgres":
        return FallbackStore(PostgresStore(scope), MemoryStore())
    raise ValueError(f"unknown rate-limit backend {backend!r}")


def memory_counts(store: RateLimitStore) -> dict[str, list[float]]:
    """The in-process hit lists of a store: a MemoryStore's own, or a FallbackStore's fallback."""
    inner = store.fallback if isinstance(store, FallbackStore) else store
    return inner.data


# ── Cleaning up expired rows ──────────────────────────────────────────────

#: How long each scope's hits matter, in seconds: the window of its limiter
#: (a test checks these against the real limiters). A row whose NEWEST hit is
#: older than its scope's window has nothing left to count. A scope that is not
#: listed here is never touched: its window is unknown.
RETENTION_S: dict[str, float] = {
    "admin_login": 900.0,     # app/security/admin_auth.py
    "order_lookup": 900.0,    # app/api/orders.py
    "order_access": 900.0,    # app/security/order_access.py
    "review_post": 3600.0,    # app/api/reviews.py
    "otp_send": 3600.0,       # app/api/verification.py
    "otp_verify": 900.0,      # app/api/verification.py
    "customer_login_ip": 900.0,     # app/security/customer_auth.py
    "customer_login_acct": 900.0,   # app/security/customer_auth.py
    "customer_register": 3600.0,    # app/security/customer_auth.py
}

#: Rows removed per statement and statements per run, so each transaction is short.
CLEANUP_BATCH = 500
CLEANUP_MAX_BATCHES = 20

# The rows of one scope whose newest hit is older than the window (strictly, so a
# hit exactly one window old, which an inclusive limiter still counts, is kept),
# or that hold no hit at all. The inner SELECT locks the rows it picks and skips
# any that a request is using at that moment; the outer condition repeats the
# test, so a row that got a fresh hit meanwhile is not deleted.
_EXPIRED = """(cardinality(hits) = 0
        OR (SELECT max(h) FROM unnest(hits) AS h) < now() - make_interval(secs => CAST(:w AS double precision)))"""
_CLEANUP = text(f"""
    WITH picked AS MATERIALIZED (
        SELECT key FROM rate_limits WHERE scope = :s AND {_EXPIRED}
         LIMIT :n FOR UPDATE SKIP LOCKED
    )
    DELETE FROM rate_limits r USING picked
     WHERE r.scope = :s AND r.key = picked.key AND {_EXPIRED.replace("hits", "r.hits")}""")


def cleanup_expired(engine: Any = None, retention: dict[str, float] | None = None, *,
                    batch: int = CLEANUP_BATCH, max_batches: int = CLEANUP_MAX_BATCHES) -> dict[str, int]:
    """Delete the rate-limit rows that have expired; returns how many went, per scope.

    Uses the database's clock. Only the scopes in ``retention`` (default
    ``RETENTION_S``) are looked at. Safe to run any number of times, together
    or alongside requests: each batch is its own short transaction, rows a
    request holds are skipped, and a database error is logged (not raised) and
    ends the run with what was already deleted.
    """
    retention = RETENTION_S if retention is None else retention
    removed = {scope: 0 for scope in retention}
    if engine is None:
        from app.db.session import engine as app_engine
        engine = app_engine
    try:
        for scope, window_s in retention.items():
            for _ in range(max_batches):
                with engine.begin() as conn:
                    conn.execute(text("SET LOCAL statement_timeout = 5000"))
                    n = conn.execute(_CLEANUP, {"s": scope, "w": float(window_s), "n": int(batch)}).rowcount
                removed[scope] += n
                if n < batch:
                    break
    except Exception as exc:
        logger.warning("Rate-limit cleanup stopped (%s: %s).", type(exc).__name__,
                       str(exc).strip().splitlines()[0][:160] if str(exc).strip() else "")
    return removed


def cleanup_once() -> dict[str, int]:
    """One cleanup for the running application; does nothing unless it uses the PostgreSQL store."""
    from app.config import get_settings
    if get_settings().RATE_LIMIT_BACKEND != "postgres":
        return {}
    removed = cleanup_expired()
    if any(removed.values()):
        logger.info("Rate-limit cleanup removed %s", {k: v for k, v in removed.items() if v})
    return removed
