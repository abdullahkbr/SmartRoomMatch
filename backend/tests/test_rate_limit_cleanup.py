"""Cleanup of expired rate-limit rows (app/security/rate_limit.py: cleanup_expired, cleanup_once).

Tests that need a real PostgreSQL run ONLY against a database named in
ROOMFIT_TEST_PG_URL, whose name must contain "test". They never use DATABASE_URL.
Without that variable they are skipped; the rest need no database.
"""

import asyncio
import os
import threading
import time

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.db.models import RateLimit
from app.db.session import Base
from app.security import rate_limit
from app.security.rate_limit import (PostgresStore, RETENTION_S, RateLimiter, cleanup_expired, cleanup_once)

URL = os.environ.get("ROOMFIT_TEST_PG_URL", "")


# ── Needs no database ─────────────────────────────────────────────────────

def test_retention_matches_the_real_limiter_windows():
    from app.api import orders, reviews
    from app.api import verification
    from app.security import admin_auth, customer_auth, order_access
    assert RETENTION_S == {
        "admin_login": admin_auth._limiter.window_s,
        "order_lookup": orders._track_limiter.window_s,
        "order_access": order_access._limiter.window_s,
        "review_post": reviews._limiter.window_s,
        "otp_send": verification._send_limiter.window_s,        # added with phone verification
        "otp_verify": verification._verify_limiter.window_s,
        "customer_login_ip": customer_auth.login_ip_limiter.window_s,       # added with customer accounts
        "customer_login_acct": customer_auth.login_account_limiter.window_s,
        "customer_register": customer_auth.register_limiter.window_s,
    }
    assert RETENTION_S == {"admin_login": 900, "order_lookup": 900, "order_access": 900, "review_post": 3600,
                           "otp_send": 3600, "otp_verify": 900,
                           "customer_login_ip": 900, "customer_login_acct": 900, "customer_register": 3600}


def test_the_scopes_are_the_ones_the_limiters_use():
    from app.api import orders, reviews
    from app.security import admin_auth, order_access
    for limiter in (admin_auth._limiter, orders._track_limiter, order_access._limiter, reviews._limiter):
        assert limiter.store.__class__.__name__ in ("MemoryStore", "FallbackStore")
    # the scope strings the wiring uses (Task 2C-3) are the retention keys
    import inspect
    for module, scope in ((admin_auth, "admin_login"), (orders, "order_lookup"),
                          (order_access, "order_access"), (reviews, "review_post")):
        assert f'limiter_store("{scope}")' in inspect.getsource(module)


def test_a_database_error_is_logged_not_raised(caplog):
    dead = create_engine("postgresql+psycopg2://nobody:nopass@127.0.0.1:1/none", connect_args={"connect_timeout": 1})
    with caplog.at_level("WARNING", logger="app.security.rate_limit"):
        result = cleanup_expired(dead)
    dead.dispose()
    assert result == {s: 0 for s in RETENTION_S}
    assert any("cleanup stopped" in r.getMessage() for r in caplog.records)


def test_cleanup_once_does_nothing_on_the_memory_backend(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the database must not be touched")
    monkeypatch.setattr(rate_limit, "cleanup_expired", boom)
    assert cleanup_once() == {}                       # conftest sets RATE_LIMIT_BACKEND=memory


def test_the_order_loop_runs_cleanup_and_neither_breaks_the_other(monkeypatch):
    from app.services import order_expiry
    calls = {"sweep": 0, "cleanup": 0}

    def failing_sweep():
        calls["sweep"] += 1
        raise RuntimeError("orders down")

    def failing_cleanup():
        calls["cleanup"] += 1
        raise RuntimeError("cleanup down")
    monkeypatch.setattr(order_expiry, "sweep_once", failing_sweep)
    monkeypatch.setattr(rate_limit, "cleanup_once", failing_cleanup)

    async def go():
        task = asyncio.create_task(order_expiry.sweep_forever(60))
        await asyncio.sleep(0.3)
        alive = not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return alive
    assert asyncio.run(go()) is True
    assert calls == {"sweep": 1, "cleanup": 1}


def test_cleanup_is_throttled_not_run_every_sweep(monkeypatch):
    from app.services import order_expiry
    runs = []
    monkeypatch.setattr(order_expiry, "sweep_once", lambda: {})
    monkeypatch.setattr(rate_limit, "cleanup_once", lambda: runs.append(1) or {})
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", _fast_sleep(real_sleep))

    async def go():
        task = asyncio.create_task(order_expiry.sweep_forever(5))
        await real_sleep(0.5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(go())
    assert len(runs) == 1                              # many sweeps, one cleanup (interval is 15 min)
    assert order_expiry.RATE_LIMIT_CLEANUP_EVERY_S == 900


def _fast_sleep(real):
    async def sleep(_seconds):
        await real(0.01)
    return sleep


def test_order_expiry_schedule_is_unchanged():
    from app.config import get_settings
    assert get_settings().ORDER_EXPIRY_SWEEP_S == 60 and get_settings().ORDER_EXPIRY_MINUTES == 30


# ── Needs an isolated PostgreSQL ──────────────────────────────────────────

def _safe_url():
    if not URL.startswith("postgresql"):
        return None, "ROOMFIT_TEST_PG_URL is not set to a PostgreSQL URL"
    url = make_url(URL)
    if "test" not in (url.database or "").lower():
        return None, "ROOMFIT_TEST_PG_URL must name a throwaway database (its name must contain 'test')"
    return url, ""


@pytest.fixture(scope="module")
def eng():
    url, why = _safe_url()
    if url is None:
        pytest.skip(why)
    engine = create_engine(url, pool_size=20, max_overflow=20, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"test PostgreSQL not reachable ({type(exc).__name__})")
    Base.metadata.create_all(engine, tables=[RateLimit.__table__])
    yield engine
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS rate_limits"))
    engine.dispose()


@pytest.fixture(autouse=True)
def _empty(request):
    if "eng" in request.fixturenames:
        eng = request.getfixturevalue("eng")
        with eng.begin() as c:
            c.execute(text("DELETE FROM rate_limits"))


def put(eng, scope, key, ages_s):
    """A row whose hits are ``ages_s`` seconds old (database clock)."""
    with eng.begin() as c:
        c.execute(text("""INSERT INTO rate_limits (scope, key, hits)
                          VALUES (:s, :k, ARRAY(SELECT now() - make_interval(secs => a) FROM unnest(CAST(:a AS double precision[])) AS a))"""),
                  {"s": scope, "k": key, "a": [float(a) for a in ages_s]})


def keys(eng, scope=None):
    with eng.connect() as c:
        rows = c.execute(text("SELECT scope, key FROM rate_limits" + (" WHERE scope = :s" if scope else "")),
                         {"s": scope} if scope else {}).all()
    return sorted(f"{s}:{k}" for s, k in rows)


def test_expired_admin_login_rows_are_deleted(eng):
    put(eng, "admin_login", "old", [901, 1500])
    put(eng, "admin_login", "fresh", [10])
    assert cleanup_expired(eng)["admin_login"] == 1
    assert keys(eng) == ["admin_login:fresh"]


@pytest.mark.parametrize("scope", ["order_lookup", "order_access"])
def test_expired_tracking_and_order_access_rows_are_deleted(eng, scope):
    put(eng, scope, "old", [901])
    put(eng, scope, "fresh", [899])
    assert cleanup_expired(eng)[scope] == 1
    assert keys(eng) == [f"{scope}:fresh"]


def test_review_rows_are_deleted_only_after_one_hour(eng):
    put(eng, "review_post", "30min", [1800])
    put(eng, "review_post", "59min", [3540])
    put(eng, "review_post", "61min", [3660])
    cleanup_expired(eng)
    assert keys(eng) == ["review_post:30min", "review_post:59min"]


def test_each_scope_uses_its_own_window(eng):
    for scope in RETENTION_S:
        put(eng, scope, "k", [1000])                  # 16.7 min old: past 15 min, inside 1 h
    cleanup_expired(eng)
    assert keys(eng) == ["customer_register:k", "otp_send:k", "review_post:k"]   # the one-hour windows


def test_a_row_is_kept_while_any_hit_is_still_active(eng):
    put(eng, "admin_login", "mixed", [5000, 3000, 20])
    put(eng, "review_post", "mixed", [9000, 100])
    assert sum(cleanup_expired(eng).values()) == 0
    assert keys(eng) == ["admin_login:mixed", "review_post:mixed"]


def test_hits_are_not_assumed_to_be_in_order(eng):
    put(eng, "admin_login", "shuffled", [20, 5000, 3000])        # newest first
    put(eng, "admin_login", "shuffled2", [5000, 20, 3000])
    assert sum(cleanup_expired(eng).values()) == 0


def test_a_hit_exactly_at_the_window_is_kept_and_just_past_it_goes(eng):
    with eng.begin() as c:                                        # one transaction: now() is fixed
        c.execute(text("INSERT INTO rate_limits VALUES ('review_post', 'edge', ARRAY[now() - interval '3600 seconds'])"))
        n = c.execute(rate_limit._CLEANUP, {"s": "review_post", "w": 3600.0, "n": 10}).rowcount
        assert n == 0                                             # an inclusive limiter still counts it
        n = c.execute(rate_limit._CLEANUP, {"s": "review_post", "w": 3599.0, "n": 10}).rowcount
        assert n == 1


def test_empty_hit_arrays_are_handled_and_removed_only_in_known_scopes(eng):
    with eng.begin() as c:
        c.execute(text("INSERT INTO rate_limits VALUES ('admin_login', 'empty', '{}'), ('mystery', 'empty', '{}')"))
    assert cleanup_expired(eng)["admin_login"] == 1
    assert keys(eng) == ["mystery:empty"]


def test_unknown_scopes_are_never_deleted(eng):
    put(eng, "mystery", "ancient", [10_000_000])
    put(eng, "future_limit", "ancient", [10_000_000])
    result = cleanup_expired(eng)
    assert set(result) == set(RETENTION_S) and sum(result.values()) == 0
    assert keys(eng) == ["future_limit:ancient", "mystery:ancient"]


def test_running_cleanup_repeatedly_is_safe(eng):
    put(eng, "admin_login", "old", [2000])
    put(eng, "admin_login", "fresh", [5])
    first = cleanup_expired(eng)
    second = cleanup_expired(eng)
    third = cleanup_expired(eng)
    assert first["admin_login"] == 1 and sum(second.values()) == 0 and sum(third.values()) == 0
    assert keys(eng) == ["admin_login:fresh"]


def test_deletion_is_done_in_bounded_batches(eng):
    with eng.begin() as c:
        c.execute(text("""INSERT INTO rate_limits (scope, key, hits)
                          SELECT 'order_lookup', 'k' || g, ARRAY[now() - interval '2 hours'] FROM generate_series(1, 25) g"""))
    stats = []
    real = eng.begin

    class Counting:
        def begin(self):
            stats.append(1)
            return real()

        def __getattr__(self, name):
            return getattr(eng, name)
    assert cleanup_expired(Counting(), {"order_lookup": 900}, batch=10)["order_lookup"] == 25
    assert len(stats) == 3                                         # 10 + 10 + 5: the short batch ends the run
    with eng.begin() as c:
        c.execute(text("""INSERT INTO rate_limits (scope, key, hits)
                          SELECT 'order_lookup', 'm' || g, ARRAY[now() - interval '2 hours'] FROM generate_series(1, 25) g"""))
    assert cleanup_expired(eng, {"order_lookup": 900}, batch=10, max_batches=2)["order_lookup"] == 20
    assert len(keys(eng)) == 5                                     # the cap bounds one run; the next run continues
    assert cleanup_expired(eng, {"order_lookup": 900}, batch=10, max_batches=2)["order_lookup"] == 5


def test_a_row_locked_by_a_request_is_skipped_not_waited_on(eng):
    put(eng, "admin_login", "busy", [2000])
    put(eng, "admin_login", "idle", [2000])
    holder = eng.connect()
    tx = holder.begin()
    holder.execute(text("SELECT 1 FROM rate_limits WHERE scope='admin_login' AND key='busy' FOR UPDATE"))
    try:
        started = time.monotonic()
        assert cleanup_expired(eng)["admin_login"] == 1
        assert time.monotonic() - started < 3                      # did not wait for the lock
        assert keys(eng) == ["admin_login:busy"]
    finally:
        tx.rollback()
        holder.close()
    assert cleanup_expired(eng)["admin_login"] == 1                # once released, the next run takes it
    assert keys(eng) == []


def test_a_hit_added_while_cleanup_runs_is_not_lost(eng):
    """A request that records a fresh hit on an expired row, just as cleanup starts, keeps it."""
    put(eng, "admin_login", "k", [2000])
    holder = eng.connect()
    tx = holder.begin()
    holder.execute(text("UPDATE rate_limits SET hits = hits || now() WHERE scope='admin_login' AND key='k'"))
    cleanup_expired(eng)                                           # skips the locked row
    tx.commit()
    holder.close()
    cleanup_expired(eng)                                           # now sees a fresh hit
    assert keys(eng) == ["admin_login:k"]


def test_cleanup_racing_real_limiter_traffic_never_loses_an_active_count(eng):
    """Live limiter calls and repeated cleanups together: every recorded hit that is still
    inside the window is counted afterwards, and no request fails."""
    store = PostgresStore("admin_login", engine=eng)
    for i in range(10):
        put(eng, "admin_login", f"stale{i}", [5000])               # expired rows for cleanup to chew on
    errors, recorded = [], []
    stop = threading.Event()

    def traffic(n):
        limiter = RateLimiter(10_000, 900, store)
        try:
            for i in range(60):
                limiter.record(f"live{n}")
                recorded.append(n)
        except Exception as exc:                                   # noqa: BLE001
            errors.append(exc)

    def cleaner():
        while not stop.is_set():
            cleanup_expired(eng)

    workers = [threading.Thread(target=traffic, args=(n,)) for n in range(8)]
    sweepers = [threading.Thread(target=cleaner) for _ in range(2)]
    for t in workers + sweepers:
        t.start()
    for t in workers:
        t.join()
    stop.set()
    for t in sweepers:
        t.join()
    assert errors == [] and len(recorded) == 8 * 60
    for n in range(8):
        assert store.count(f"live{n}", 900, 0) == 60
    assert not [k for k in keys(eng) if k.startswith("admin_login:stale")]


def test_the_limiter_still_blocks_after_cleanup_ran(eng):
    store = PostgresStore("admin_login", engine=eng)
    limiter = RateLimiter(3, 900, store)
    for _ in range(3):
        limiter.record("ip")
    cleanup_expired(eng)
    assert limiter.blocked("ip") and store.count("ip", 900, 0) == 3


def test_database_work_is_a_short_bounded_transaction(eng):
    put(eng, "admin_login", "old", [2000])
    seen = []
    real = eng.begin

    class Spy:
        def begin(self):
            cm = real()
            seen.append(cm)
            return cm

        def __getattr__(self, name):
            return getattr(eng, name)
    cleanup_expired(Spy())
    assert len(seen) == len(RETENTION_S)                           # one short transaction per scope here
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM pg_stat_activity WHERE state LIKE 'idle in transaction%' "
                              "AND datname = current_database()")).scalar() == 0


def test_cleanup_once_runs_on_the_postgres_backend_and_reports(eng, monkeypatch):
    import types
    from app import config
    put(eng, "order_access", "old", [5000])
    monkeypatch.setattr(config, "get_settings", lambda: types.SimpleNamespace(RATE_LIMIT_BACKEND="postgres"))
    real = rate_limit.cleanup_expired
    monkeypatch.setattr(rate_limit, "cleanup_expired", lambda: real(eng))   # the throwaway engine, never the app's
    assert cleanup_once()["order_access"] == 1
    assert keys(eng) == []
