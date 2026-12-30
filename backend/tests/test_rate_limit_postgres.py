"""The PostgreSQL rate-limit store (app/security/rate_limit.py: PostgresStore, FallbackStore).

The tests that need a real PostgreSQL run ONLY against a database you name in
ROOMFIT_TEST_PG_URL, which must be a throwaway database (its name must contain
"test"). They never use DATABASE_URL, so they cannot touch the application's
data. Without that variable they are skipped. Tests that need no database
(interface, fallback) always run.
"""

import inspect
import logging
import os
import threading
import time

import pytest
from sqlalchemy import create_engine, inspect as sa_inspect, text
from sqlalchemy.engine import make_url

from app.db.models import RateLimit
from app.db.session import Base
from app.security.rate_limit import FallbackStore, MemoryStore, PostgresStore, RateLimiter

URL = os.environ.get("ROOMFIT_TEST_PG_URL", "")


# ── Needs no database ─────────────────────────────────────────────────────

@pytest.mark.parametrize("cls", [PostgresStore, FallbackStore])
@pytest.mark.parametrize("method", ["count", "add", "add_if_below", "clear", "reset"])
def test_stores_have_the_memory_stores_method_signatures(cls, method):
    mine = inspect.signature(getattr(cls, method))
    reference = inspect.signature(getattr(MemoryStore, method))
    assert list(mine.parameters) == list(reference.parameters)
    assert [p.default for p in mine.parameters.values()] == [p.default for p in reference.parameters.values()]


def test_the_table_is_registered_so_startup_create_all_makes_it():
    table = Base.metadata.tables["rate_limits"]
    assert [c.name for c in table.primary_key.columns] == ["scope", "key"]
    assert {c.name for c in table.columns} == {"scope", "key", "hits"}
    assert not table.c.hits.nullable


def test_a_scope_is_required_and_bounded():
    for bad in ("", "x" * 41):
        with pytest.raises(ValueError):
            PostgresStore(bad)


class _Flaky:
    """A primary that fails on demand, counting how often it is asked."""

    def __init__(self):
        self.down, self.calls = True, 0
        self.inner = MemoryStore()

    def _go(self, name, *a):
        self.calls += 1
        if self.down:
            raise RuntimeError("connection refused\nsecret detail on a second line")
        return getattr(self.inner, name)(*a)

    def count(self, key, window_s, now, inclusive=False):
        return self._go("count", key, window_s, now, inclusive)

    def add(self, key, window_s, now, inclusive=False):
        return self._go("add", key, window_s, now, inclusive)

    def add_if_below(self, key, limit, window_s, now, inclusive=False):
        return self._go("add_if_below", key, limit, window_s, now, inclusive)

    def clear(self, key):
        return self._go("clear", key)

    def reset(self):
        return self._go("reset")


class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_a_database_failure_does_not_raise_and_the_limit_still_applies(caplog):
    store = FallbackStore(_Flaky(), MemoryStore(), retry_after_s=30, clock=_Clock())
    limiter = RateLimiter(3, 60, store)
    with caplog.at_level(logging.WARNING, logger="app.security.rate_limit"):
        for _ in range(3):
            assert not limiter.blocked("c", now=1)
            limiter.record("c", now=1)
        assert limiter.blocked("c", now=2)                 # counted in memory, so still enforced
        assert limiter.allow("other", now=2) is True
    assert store.using_fallback is True
    text_ = "\n".join(r.getMessage() for r in caplog.records)
    assert "database store failed" in text_ and "RuntimeError" in text_
    assert "secret detail" not in text_                    # only the first line of the error is logged


def test_the_failure_is_logged_once_and_the_primary_is_left_alone_until_the_retry_time(caplog):
    clock, primary = _Clock(), _Flaky()
    store = FallbackStore(primary, MemoryStore(), retry_after_s=30, clock=clock)
    with caplog.at_level(logging.WARNING, logger="app.security.rate_limit"):
        for _ in range(5):
            store.add("c", 60, 1)
    assert primary.calls == 1                              # not asked again within the retry window
    assert len([r for r in caplog.records if "failed" in r.getMessage()]) == 1
    clock.t += 31
    store.add("c", 60, 1)
    assert primary.calls == 2                              # asked again once the time is up


def test_the_primary_is_used_again_when_it_recovers(caplog):
    clock, primary = _Clock(), _Flaky()
    store = FallbackStore(primary, MemoryStore(), retry_after_s=10, clock=clock)
    store.add("c", 60, 1)
    assert store.using_fallback
    primary.down = False
    clock.t += 11
    with caplog.at_level(logging.WARNING, logger="app.security.rate_limit"):
        assert store.add("c", 60, 1) == 1                  # the primary's own count: the memory ones are not copied
    assert store.using_fallback is False
    assert any("working again" in r.getMessage() for r in caplog.records)
    assert primary.inner.count("c", 60, 1) == 1


def test_a_healthy_primary_is_used_and_the_fallback_is_untouched():
    primary, fallback = _Flaky(), MemoryStore()
    primary.down = False
    store = FallbackStore(primary, fallback)
    store.add("c", 60, 1)
    assert primary.inner.count("c", 60, 1) == 1 and fallback.data == {}


def test_an_unreachable_database_falls_back_instead_of_raising():
    dead = create_engine("postgresql+psycopg2://nobody:nopass@127.0.0.1:1/none", connect_args={"connect_timeout": 1})
    store = FallbackStore(PostgresStore("t_dead", engine=dead), MemoryStore())
    limiter = RateLimiter(2, 60, store)
    limiter.record("c")
    limiter.record("c")
    assert limiter.blocked("c")
    assert store.using_fallback is True
    dead.dispose()


def test_the_memory_store_is_still_the_default_and_unchanged():
    limiter = RateLimiter(2, 60)
    assert isinstance(limiter.store, MemoryStore)
    limiter.record("c", now=0)
    limiter.record("c", now=1)
    assert limiter.blocked("c", now=2) and not limiter.blocked("c", now=61)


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
    engine = create_engine(url, pool_size=40, max_overflow=40, connect_args={"connect_timeout": 3})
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


@pytest.fixture
def store(eng):
    with eng.begin() as c:
        c.execute(text("DELETE FROM rate_limits"))
    return PostgresStore("t_scope", engine=eng)


def test_create_all_makes_only_the_new_table_and_is_repeatable(eng):
    names = set(sa_inspect(eng).get_table_names())
    assert "rate_limits" in names
    Base.metadata.create_all(eng, tables=[RateLimit.__table__])       # a second startup: nothing changes
    cols = {c["name"]: c for c in sa_inspect(eng).get_columns("rate_limits")}
    assert set(cols) == {"scope", "key", "hits"} and not cols["hits"]["nullable"]
    assert sa_inspect(eng).get_pk_constraint("rate_limits")["constrained_columns"] == ["scope", "key"]


def test_count_add_clear_and_reset(store, eng):
    assert store.count("a", 60, 0) == 0
    assert store.add("a", 60, 0) == 1 and store.add("a", 60, 0) == 2
    assert store.count("a", 60, 0) == 2
    store.add("b", 60, 0)
    store.clear("a")
    assert store.count("a", 60, 0) == 0 and store.count("b", 60, 0) == 1
    store.clear("missing")                                            # not an error
    other = PostgresStore("t_other", engine=eng)
    other.add("b", 60, 0)
    store.reset()                                                     # only its own scope
    assert store.count("b", 60, 0) == 0 and other.count("b", 60, 0) == 1


def test_scopes_do_not_share_counts(store, eng):
    other = PostgresStore("t_other", engine=eng)
    store.add("same-key", 60, 0)
    assert other.count("same-key", 60, 0) == 0
    other.reset()


def test_hits_are_kept_oldest_first(store, eng):
    for _ in range(4):
        store.add("a", 60, 0)
        time.sleep(0.02)
    with eng.connect() as c:
        hits = c.execute(text("select hits from rate_limits where scope='t_scope' and key='a'")).scalar_one()
    assert len(hits) == 4 and hits == sorted(hits)


def test_hits_expire_on_the_database_clock(store):
    store.add("a", 1.0, now=0)
    assert store.count("a", 1.0, now=0) == 1
    time.sleep(1.3)
    assert store.count("a", 1.0, now=0) == 0                          # the `now` argument plays no part
    assert store.add("a", 1.0, now=0) == 1                            # the expired hit is dropped when adding


def test_the_exact_window_boundary_matches_the_memory_store(store, eng):
    """Inside one transaction now() is fixed, so a hit can sit exactly one window old."""
    with eng.begin() as c:
        c.execute(text("INSERT INTO rate_limits (scope, key, hits) VALUES ('t_scope', 'edge', "
                       "ARRAY[now() - interval '10 seconds'])"))
        assert store._count_on(c, "edge", 10, inclusive=False) == 0          # exactly a window old: expired
        assert store._count_on(c, "edge", 10, inclusive=True) == 1           # unless inclusive (reviews)
        assert store._count_on(c, "edge", 10.001) == 1                       # a hair inside the window
        c.rollback()
    with eng.begin() as c:
        c.execute(text("INSERT INTO rate_limits (scope, key, hits) VALUES ('t_scope', 'edge2', "
                       "ARRAY[now() - interval '10 seconds'])"))
        assert store._add_if_below_on(c, "edge2", 1, 10, inclusive=True) is False   # still counts: full
        c.rollback()
    with eng.begin() as c:
        c.execute(text("INSERT INTO rate_limits (scope, key, hits) VALUES ('t_scope', 'edge3', "
                       "ARRAY[now() - interval '10 seconds'])"))
        assert store._add_if_below_on(c, "edge3", 1, 10, inclusive=False) is True   # expired: room again
        c.rollback()


def test_add_if_below_counts_only_what_it_allows(store):
    assert [store.add_if_below("a", 2, 60, 0) for _ in range(4)] == [True, True, False, False]
    assert store.count("a", 60, 0) == 2


def test_many_concurrent_adds_lose_no_increment(store):
    errors = []

    def go():
        try:
            store.add("hot", 3600, 0)
        except Exception as exc:                                      # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(120)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert store.count("hot", 3600, 0) == 120


@pytest.mark.parametrize("key", ["brand-new-key", "existing-key"])
def test_concurrent_add_if_below_lets_exactly_the_limit_through(store, key):
    """Including the very first hit on a key, when the row has to be created."""
    if key == "existing-key":
        store.add(key, 3600, 0)
        limit, expected_new = 7, 6
    else:
        limit, expected_new = 7, 7
    allowed, errors = [], []
    gate = threading.Barrier(80)

    def go():
        try:
            gate.wait()
            if store.add_if_below(key, limit, 3600, 0):
                allowed.append(1)
        except Exception as exc:                                      # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(80)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(allowed) == expected_new
    assert store.count(key, 3600, 0) == limit


def test_counts_survive_new_store_instances_and_a_new_engine(store, eng):
    for _ in range(3):
        store.add("a", 3600, 0)
    again = PostgresStore("t_scope", engine=eng)
    assert again.count("a", 3600, 0) == 3
    fresh_engine = create_engine(eng.url, connect_args={"connect_timeout": 3})      # as after a backend restart
    try:
        assert PostgresStore("t_scope", engine=fresh_engine).count("a", 3600, 0) == 3
    finally:
        fresh_engine.dispose()


def test_a_hit_is_saved_even_when_the_requests_own_transaction_rolls_back(store, eng):
    from sqlalchemy.orm import sessionmaker
    request_db = sessionmaker(bind=eng)()
    request_db.execute(text("select 1"))                              # the request's transaction is open
    store.add("a", 3600, 0)                                           # its own connection, committed at once
    request_db.rollback()
    request_db.close()
    assert store.count("a", 3600, 0) == 1


def test_a_hostile_key_is_just_text(store, eng):
    nasty = "x'; DROP TABLE rate_limits; --"
    store.add(nasty, 60, 0)
    assert store.count(nasty, 60, 0) == 1
    assert "rate_limits" in sa_inspect(eng).get_table_names()


def test_a_key_too_long_for_the_column_falls_back_instead_of_failing(eng):
    store = FallbackStore(PostgresStore("t_scope", engine=eng), MemoryStore())
    long_key = "k" * 500
    assert store.add(long_key, 60, 0) == 1                            # the database refuses it; memory counts it
    assert store.using_fallback is True


def test_all_four_policies_work_over_the_database_store(eng):
    for scope, limit, window, inclusive in [("admin_login", 5, 900, False), ("order_lookup", 10, 900, False),
                                            ("order_access", 10, 900, False), ("review_post", 3, 3600, True)]:
        s = PostgresStore(scope, engine=eng)
        s.reset()
        limiter = RateLimiter(limit, window, s, inclusive_window=inclusive)
        for _ in range(limit):
            assert not limiter.blocked("203.0.113.9")
            limiter.record("203.0.113.9")
        assert limiter.blocked("203.0.113.9") and not limiter.blocked("203.0.113.10")
        limiter.clear("203.0.113.9")                                  # admin login: a success wipes the slate
        assert not limiter.blocked("203.0.113.9")
        assert [limiter.allow("rv") for _ in range(limit + 1)] == [True] * limit + [False]
        s.reset()
