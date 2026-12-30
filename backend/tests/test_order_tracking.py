"""Public order tracking: one order, found by its number AND its phone."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import orders as orders_api
from app.db.session import get_db
from app.main import app

PHONE = "03001234567"
OTHER_PHONE = "03337654321"
EMAIL = "private.person@example.com"
ADDRESS = "House 12, Street 5, Sector F-7, Islamabad"
TRACKER = "track_SECRET_0001"


class _Query:
    def __init__(self, db):
        self.db = db
        self.conds = []

    def filter(self, *conds):
        self.conds.extend(conds)
        return self

    def first(self):
        for o in self.db.orders:
            if all(getattr(o, c.left.key) == c.right.value for c in self.conds):
                return o
        return None


def _order(**over):
    base = dict(
        id=7, status="pending", payment_method="safepay", payment_status="awaiting",
        payment_reference=TRACKER, total_amount=45000.0,
        items=[{"product_id": 3, "name": "Oak Sofa", "price": 22500.0, "quantity": 2, "image": "x.jpg"}],
        customer_name="Ayesha Khan", customer_email=EMAIL, customer_phone=PHONE,
        shipping_address=ADDRESS, created_at=datetime(2026, 12, 1, 10, 30),
    )
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def api(monkeypatch):
    mine = _order()
    theirs = _order(id=8, customer_phone=OTHER_PHONE, customer_name="Bilal Ahmed",
                    customer_email="bilal@example.com", shipping_address="Flat 9, Lahore Road, Lahore",
                    payment_reference="track_SECRET_0002")
    db = SimpleNamespace(orders=[mine, theirs])
    db.query = lambda *_: _Query(db)
    reconciled = []
    monkeypatch.setattr(orders_api, "reconcile_safepay", lambda _db, orders: reconciled.append([o.id for o in orders]))
    orders_api._track_failures.clear()
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(client=TestClient(app), reconciled=reconciled)
    app.dependency_overrides.pop(get_db, None)
    orders_api._track_failures.clear()


def _track(api, order_id=7, phone=PHONE):
    return api.client.get("/api/orders/track", params={"order_id": order_id, "phone": phone})


# ── Legitimate tracking still works ────────────────────────────────────────

def test_valid_order_number_and_phone_returns_the_order(api):
    r = _track(api)
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == 7
    assert body["status"] == "pending"
    assert body["payment_method"] == "safepay"
    assert body["payment_status"] == "awaiting"
    assert body["total_amount"] == 45000.0
    assert body["items"] == [{"name": "Oak Sofa", "price": 22500.0, "quantity": 2}]


@pytest.mark.parametrize("typed", ["0300-1234567", "0300 123 4567", " 03001234567 ", "(0300)1234567"])
def test_phone_is_normalised_to_digits(api, typed):
    assert _track(api, phone=typed).status_code == 200


def test_unpaid_safepay_order_is_still_reconciled_for_that_one_order(api):
    _track(api)
    assert api.reconciled == [[7]]


# ── Wrong or missing details ───────────────────────────────────────────────

def test_wrong_phone_is_refused(api):
    r = _track(api, phone="03111111111")
    assert r.status_code == 404
    assert r.json()["detail"] == orders_api.TRACK_NOT_FOUND


def test_wrong_order_number_is_refused(api):
    r = _track(api, order_id=999)
    assert r.status_code == 404
    assert r.json()["detail"] == orders_api.TRACK_NOT_FOUND


def test_a_missing_order_and_a_wrong_phone_look_identical(api):
    """The reply must not reveal which order numbers exist."""
    missing = _track(api, order_id=999)
    wrong_phone = _track(api, order_id=7, phone="03111111111")
    assert (missing.status_code, missing.json()) == (wrong_phone.status_code, wrong_phone.json())


@pytest.mark.parametrize("params", [{}, {"order_id": 7}, {"phone": PHONE}])
def test_both_parameters_are_required(api, params):
    assert api.client.get("/api/orders/track", params=params).status_code == 422


@pytest.mark.parametrize("order_id", ["abc", "0", "-3", "7.5", "99999999999"])
def test_order_number_must_be_a_positive_whole_number(api, order_id):
    assert api.client.get("/api/orders/track", params={"order_id": order_id, "phone": PHONE}).status_code == 422


@pytest.mark.parametrize("phone", ["123", "abc", "030012345"])
def test_phone_must_have_ten_digits(api, phone):
    r = api.client.get("/api/orders/track", params={"order_id": 7, "phone": phone})
    assert r.status_code == 400


def test_another_customers_order_is_not_reachable(api):
    # Order 8 belongs to OTHER_PHONE. Neither my phone nor a guessed one opens it.
    assert _track(api, order_id=8, phone=PHONE).status_code == 404
    assert _track(api, order_id=8, phone="03000000000").status_code == 404
    # Their own details do.
    assert _track(api, order_id=8, phone=OTHER_PHONE).status_code == 200


def test_phone_alone_no_longer_lists_orders(api):
    r = api.client.get(f"/api/orders/by-phone/{PHONE}")
    assert r.status_code == 404


# ── Nothing private comes back ─────────────────────────────────────────────

def test_response_has_only_the_tracking_fields(api):
    body = _track(api).json()
    assert set(body) == {"id", "status", "payment_method", "payment_status", "items", "total_amount", "created_at"}


def test_email_address_phone_name_and_payment_token_are_not_returned(api):
    text = _track(api).text
    for secret in (EMAIL, ADDRESS, PHONE, "Ayesha", TRACKER, "payment_reference", "customer_email",
                   "shipping_address", "customer_phone", "customer_name", "email_sent"):
        assert secret not in text, secret
    # Not even an item's internal fields leak through.
    assert "product_id" not in text and "x.jpg" not in text


def test_failed_lookups_never_echo_the_submitted_phone_or_any_customer_data(api):
    text = json.dumps(_track(api, order_id=8, phone=PHONE).json())
    assert "bilal" not in text.lower() and OTHER_PHONE not in text and PHONE not in text


# ── Rate limiting ──────────────────────────────────────────────────────────

def test_repeated_failures_are_rate_limited(api):
    for _ in range(orders_api.TRACK_MAX_FAILURES):
        assert _track(api, phone="03111111111").status_code == 404
    blocked = _track(api, phone="03111111111")
    assert blocked.status_code == 429
    # Blocked means blocked: even the correct details wait until the window passes.
    assert _track(api).status_code == 429


def test_successful_lookups_do_not_count_toward_the_limit(api):
    for _ in range(orders_api.TRACK_MAX_FAILURES * 2):
        assert _track(api).status_code == 200


def test_limit_is_per_client_and_expires(api, monkeypatch):
    # Someone else's failures do not block this client.
    orders_api._track_failures["203.0.113.9"] = [1e12] * orders_api.TRACK_MAX_FAILURES
    assert _track(api).status_code == 200

    # This client's failures stop counting once the window has passed.
    for _ in range(orders_api.TRACK_MAX_FAILURES):
        _track(api, phone="03111111111")
    assert _track(api).status_code == 429
    monkeypatch.setattr(orders_api.time, "time", lambda: 1e12 + orders_api.TRACK_WINDOW_S + 1)
    assert _track(api).status_code == 200
