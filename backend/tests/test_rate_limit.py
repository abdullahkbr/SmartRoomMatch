"""The shared rate-limit module, and that the four limiters moved onto it behave as they did.

No database, network or models. The "old" classes below are copies of the
code the limiters used before they were moved, kept as the reference.
"""

import random
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from types import SimpleNamespace as NS

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import orders as orders_api
from app.api import reviews as reviews_api
from app.db.session import get_db
from app.security import admin_auth, order_access
from app.security.rate_limit import MemoryStore, RateLimiter, client_key

real_now = time.time


# ── client_key ────────────────────────────────────────────────────────────

def test_client_key_is_the_connection_address_or_unknown():
    assert client_key(NS(client=NS(host="203.0.113.9"))) == "203.0.113.9"
    assert client_key(NS(client=None)) == "unknown"


def test_client_key_ignores_forwarding_headers():
    request = NS(client=NS(host="10.0.0.1"), headers={"x-forwarded-for": "1.2.3.4"})
    assert client_key(request) == "10.0.0.1"


# ── The in-memory store ───────────────────────────────────────────────────

def test_hits_expire_exactly_at_the_window_unless_inclusive():
    store = MemoryStore()
    store.add("a", 100, now=0)
    assert store.count("a", 100, now=99.9) == 1
    assert store.count("a", 100, now=100) == 0              # exactly a window old: gone
    store.add("b", 100, now=0, inclusive=True)
    assert store.count("b", 100, now=100, inclusive=True) == 1   # still counts at exactly 100
    assert store.count("b", 100, now=100.1, inclusive=True) == 0


def test_a_key_with_no_hits_left_is_removed():
    store = MemoryStore()
    store.add("a", 10, now=0)
    assert store.count("a", 10, now=50) == 0
    assert "a" not in store.data
    store.count("never-seen", 10, now=0)                    # reading does not create entries
    assert "never-seen" not in store.data


def test_clear_and_reset():
    store = MemoryStore()
    store.add("a", 10, now=0)
    store.add("b", 10, now=0)
    store.clear("a")
    assert list(store.data) == ["b"]
    store.clear("missing")                                  # not an error
    store.reset()
    assert store.data == {}


def test_data_is_always_the_same_dict_object():
    store = MemoryStore()
    seen = store.data
    store.add("a", 10, now=0)
    store.reset()
    assert store.data is seen


def test_add_if_below_is_atomic_under_concurrent_callers():
    store = MemoryStore()
    allowed = []

    def attempt():
        if store.add_if_below("k", 3, 3600, real_now()):
            allowed.append(1)

    threads = [threading.Thread(target=attempt) for _ in range(200)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(allowed) == 3


# ── The policy object ─────────────────────────────────────────────────────

def test_blocked_only_after_the_limit_is_reached():
    limiter = RateLimiter(3, 60)
    for i in range(3):
        assert not limiter.blocked("c", now=i)
        limiter.record("c", now=i)
    assert limiter.blocked("c", now=3)
    assert not limiter.blocked("other", now=3)              # per key
    assert not limiter.blocked("c", now=60 + 1)             # the window passes


def test_allow_refuses_when_full_and_counts_only_what_it_allows():
    limiter = RateLimiter(2, 60)
    assert limiter.allow("c", now=0) and limiter.allow("c", now=1)
    assert not limiter.allow("c", now=2)
    assert limiter.hits("c", now=2) == 2                    # the refused attempt was not counted


def test_clear_wipes_one_key_and_reset_wipes_all():
    limiter = RateLimiter(2, 60)
    limiter.record("a", now=0)
    limiter.record("b", now=0)
    limiter.clear("a")
    assert limiter.hits("a", now=1) == 0 and limiter.hits("b", now=1) == 1
    limiter.reset()
    assert limiter.hits("b", now=1) == 0


# ── The reference: the code each limiter had before ───────────────────────

class OldFailureLimiter:
    """admin_auth / orders.track / order_access, as they were."""

    def __init__(self, max_failures, window):
        self.max, self.window, self.data = max_failures, window, {}

    def _recent(self, client, now):
        times = [t for t in self.data.get(client, []) if now - t < self.window]
        if times:
            self.data[client] = times
        else:
            self.data.pop(client, None)
        return times

    def blocked(self, client, now):
        return len(self._recent(client, now)) >= self.max

    def record(self, client, now):
        self.data[client] = self._recent(client, now) + [now]

    def clear(self, client):
        self.data.pop(client, None)


class OldReviewLimiter:
    """reviews._rate_limited, as it was."""

    def __init__(self, per_hour, window):
        self.max, self.window, self.recent = per_hour, window, defaultdict(deque)

    def limited(self, client, now):
        q = self.recent[client]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max:
            return True
        q.append(now)
        return False


def _times(rng, n, window):
    """Increasing times, with many landing right on a window boundary."""
    t, out = 1_000_000.0, []
    for _ in range(n):
        t += rng.choice([0, 0.5, 1, window / 3, window - 1, window, window + 1, window * 2])
        out.append(t)
    return out


@pytest.mark.parametrize("max_failures,window", [
    (admin_auth.MAX_LOGIN_FAILURES, admin_auth.LOGIN_WINDOW_S),
    (orders_api.TRACK_MAX_FAILURES, orders_api.TRACK_WINDOW_S),
    (order_access.MAX_FAILURES, order_access.WINDOW_S),
])
def test_failure_limiters_match_the_old_behaviour_step_for_step(max_failures, window):
    rng = random.Random(7)
    old, new = OldFailureLimiter(max_failures, window), RateLimiter(max_failures, window)
    for now in _times(rng, 3000, window):
        client = rng.choice(["a", "b", "c"])
        action = rng.choice(["check", "fail", "fail", "clear"])
        if action == "check":
            assert new.blocked(client, now) == old.blocked(client, now)
        elif action == "fail":
            old.record(client, now)
            new.record(client, now)
        else:
            old.clear(client)
            new.clear(client)
        assert new.store.data == old.data


def test_review_limiter_matches_the_old_behaviour_step_for_step():
    rng = random.Random(11)
    old = OldReviewLimiter(reviews_api.MAX_PER_HOUR, reviews_api._WINDOW_S)
    new = RateLimiter(reviews_api.MAX_PER_HOUR, reviews_api._WINDOW_S, inclusive_window=True)
    for now in _times(rng, 3000, reviews_api._WINDOW_S):
        client = rng.choice(["a", "b", "c"])
        assert (not new.allow(client, now)) == old.limited(client, now)
        # The old one left an empty deque behind for idle clients; ignore those.
        assert new.store.data == {k: list(q) for k, q in old.recent.items() if q}


# ── The policies, unchanged ───────────────────────────────────────────────

def test_the_policies_are_unchanged():
    assert (admin_auth.MAX_LOGIN_FAILURES, admin_auth.LOGIN_WINDOW_S) == (5, 15 * 60)
    assert (orders_api.TRACK_MAX_FAILURES, orders_api.TRACK_WINDOW_S) == (10, 15 * 60)
    assert (order_access.MAX_FAILURES, order_access.WINDOW_S) == (10, 15 * 60)
    assert (reviews_api.MAX_PER_HOUR, reviews_api._WINDOW_S) == (3, 3600)
    assert (admin_auth._limiter.max_attempts, admin_auth._limiter.window_s) == (5, 15 * 60)
    assert (orders_api._track_limiter.max_attempts, orders_api._track_limiter.window_s) == (10, 15 * 60)
    assert (order_access._limiter.max_attempts, order_access._limiter.window_s) == (10, 15 * 60)
    assert (reviews_api._limiter.max_attempts, reviews_api._limiter.window_s) == (3, 3600)


def test_the_old_names_still_point_at_the_live_data():
    assert admin_auth._login_failures is admin_auth._limiter.store.data
    assert orders_api._track_failures is orders_api._track_limiter.store.data
    assert order_access._failures is order_access._limiter.store.data
    assert reviews_api._recent is reviews_api._limiter.store.data


def test_the_limiters_do_not_share_counts():
    for limiter in (admin_auth._limiter, orders_api._track_limiter, order_access._limiter, reviews_api._limiter):
        limiter.reset()
    admin_auth.record_login_failure("1.1.1.1")
    assert "1.1.1.1" in admin_auth._login_failures
    assert "1.1.1.1" not in orders_api._track_failures
    assert "1.1.1.1" not in order_access._failures
    assert "1.1.1.1" not in reviews_api._recent
    admin_auth.clear_login_failures("1.1.1.1")
    assert admin_auth._login_failures == {}


def test_order_access_reset_still_forgets_failures():
    order_access._limiter.record("9.9.9.9")
    assert order_access._failures
    order_access.reset()
    assert order_access._failures == {}


# ── Reviews, through the endpoint (no test covered its limit before) ──────

class _ReviewsDb:
    def __init__(self):
        self.added = []

    def add(self, row):
        row.id = len(self.added) + 1
        self.added.append(row)

    def commit(self):
        pass

    def refresh(self, row):
        row.created_at = datetime(2026, 12, 1)

    def query(self, *_):
        return NS(filter=lambda *a: NS(first=lambda: None))


@pytest.fixture
def reviews_client(monkeypatch):
    reviews_api._limiter.reset()
    monkeypatch.setattr(reviews_api, "_product_or_404", lambda db, pid: None)
    db = _ReviewsDb()
    app = FastAPI()
    app.include_router(reviews_api.router)
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    reviews_api._limiter.reset()


def _review(client, n):
    return client.post("/api/products/3/reviews", json={"author": "Ayesha", "rating": 5, "comment": f"Lovely {n}"})


def test_the_fourth_review_in_an_hour_from_one_connection_is_refused(reviews_client):
    for n in range(reviews_api.MAX_PER_HOUR):
        assert _review(reviews_client, n).status_code == 201
    blocked = _review(reviews_client, 99)
    assert blocked.status_code == 429
    assert "Too many reviews" in blocked.json()["detail"]
    assert "testclient" in reviews_api._recent                # counted per connection address


def test_reviews_are_allowed_again_after_the_hour(reviews_client, monkeypatch):
    for n in range(reviews_api.MAX_PER_HOUR):
        _review(reviews_client, n)
    assert _review(reviews_client, 50).status_code == 429
    monkeypatch.setattr(time, "time", lambda: real_now() + reviews_api._WINDOW_S + 5)
    assert _review(reviews_client, 51).status_code == 201
