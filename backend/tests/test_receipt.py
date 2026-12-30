"""UC-14: the receipt of an order."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import orders as orders_api
from app.db.session import get_db
from app.main import app
from app.security import order_access
from app.services import receipt as receipt_svc

PHONE = "03001234567"
TRACKER = "track_SECRET_0001"


def _order(**over):
    base = dict(
        id=7, status="pending", payment_method="safepay", payment_status="awaiting",
        payment_reference=TRACKER, total_amount=2 * 22500.0 + 3 * 1500.0,
        items=[{"product_id": 3, "name": "Oak Sofa", "price": 22500.0, "quantity": 2},
               {"product_id": 4, "name": "Side Lamp", "price": 1500.0, "quantity": 3}],
        customer_name="Ayesha Khan", customer_email="ayesha@example.com", customer_phone=PHONE,
        shipping_address="House 12, Street 5, Sector F-7, Islamabad",
        created_at=datetime(2026, 12, 1, 10, 30, tzinfo=timezone.utc),
    )
    base.update(over)
    return SimpleNamespace(**base)


class _Query:
    def __init__(self, db):
        self.db, self.conds = db, []

    def filter(self, *c):
        self.conds.extend(c)
        return self

    def first(self):
        for o in self.db.orders:
            if all(getattr(o, c.left.key) == c.right.value for c in self.conds):
                return o
        return None


@pytest.fixture
def api(monkeypatch):
    orders = [_order(), _order(id=8, customer_phone="03337654321", customer_name="Bilal Ahmed",
                               customer_email="bilal@example.com", payment_reference="track_SECRET_0002")]
    db = SimpleNamespace(orders=orders)
    db.query = lambda *_: _Query(db)
    reconciled = []
    monkeypatch.setattr(orders_api, "reconcile_safepay", lambda _db, os: reconciled.append([o.id for o in os]))
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(client=TestClient(app), db=db, reconciled=reconciled)
    app.dependency_overrides.pop(get_db, None)
    order_access.reset()


def _get(api, order_id=7, phone=PHONE):
    return api.client.post(f"/api/orders/{order_id}/receipt", json={"phone": phone})


# ── Content ────────────────────────────────────────────────────────────────

def test_receipt_shows_order_number_date_items_and_totals(api):
    r = _get(api)
    assert r.status_code == 200
    b = r.json()
    assert b["receipt_number"] == "RF-000007" and b["order_id"] == 7
    assert b["order_date"].startswith("2026-12-01T10:30")
    assert [(i["name"], i["quantity"], i["unit_price"], i["line_total"]) for i in b["items"]] == [
        ("Oak Sofa", 2, 22500.0, 45000.0), ("Side Lamp", 3, 1500.0, 4500.0)]
    assert b["subtotal"] == 49500.0 and b["total"] == 49500.0 and b["adjustments"] == 0.0
    assert b["currency"] == "PKR"
    assert b["customer"] == {"name": "Ayesha Khan", "email": "ayesha@example.com", "phone": PHONE,
                             "address": "House 12, Street 5, Sector F-7, Islamabad"}


def test_receipt_is_persistent_and_identical_on_every_request(api):
    first, second = _get(api).json(), _get(api).json()
    assert first == second
    assert receipt_svc.receipt_number(7) == first["receipt_number"]


def test_historical_prices_do_not_follow_the_product_table(api):
    """The receipt never reads Product: only the order's own snapshot."""
    import inspect
    assert "Product" not in inspect.getsource(receipt_svc)
    api.db.orders[0].items[0]["price"] = 22500.0      # snapshot stays the snapshot
    assert _get(api).json()["items"][0]["unit_price"] == 22500.0


def test_total_is_the_stored_total_and_a_mismatch_is_shown_not_hidden(api):
    api.db.orders[0].total_amount = 50000.0           # an older row whose total differs from its lines
    b = _get(api).json()
    assert b["total"] == 50000.0 and b["subtotal"] == 49500.0 and b["adjustments"] == 500.0


def test_no_secrets_and_no_other_customer_in_the_response(api):
    text = _get(api).text
    for secret in (TRACKER, "payment_reference", "track_SECRET_0002", "Bilal", "bilal@example.com", "03337654321"):
        assert secret not in text


def test_a_missing_quantity_is_one(api):
    api.db.orders[0].items = [{"name": "Rug", "price": 100.0}]
    api.db.orders[0].total_amount = 100.0
    assert _get(api).json()["items"][0]["quantity"] == 1


# ── Payment state: never overstated ────────────────────────────────────────

CASES = [
    # method, payment_status, order status -> key, is_paid
    ("safepay", "awaiting", "pending", "awaiting", False),
    ("safepay", "rejected", "pending", "failed", False),
    ("safepay", "paid", "pending", "paid", True),
    ("safepay", "paid", "confirmed", "paid", True),
    ("safepay", "paid", "delivered", "paid", True),
    ("safepay", "awaiting", "cancelled", "not_paid_closed", False),
    ("safepay", "awaiting", "expired", "not_paid_closed", False),
    ("safepay", "rejected", "expired", "not_paid_closed", False),
    ("safepay", "refund_required", "cancelled", "refund_pending", False),
    ("safepay", "refund_required", "expired", "refund_pending", False),
    ("safepay", "paid", "cancelled", "refund_pending", False),      # never "paid" on a closed order
    ("safepay", "paid", "expired", "refund_pending", False),
    ("cod", "cod", "pending", "cod_due", False),
    ("cod", "cod", "shipped", "cod_due", False),
    ("cod", "cod", "delivered", "cod_due", False),                  # delivery is not a record of collection
    ("cod", "cod", "cancelled", "cancelled", False),
    ("jazzcash", "paid", "cancelled", "refund_pending", False),     # the legacy paid+cancelled rows
    ("nayapay", "awaiting", "pending", "awaiting", False),
    ("nayapay", "unpaid", "pending", "unconfirmed", False),
]


@pytest.mark.parametrize("method,pay,status,key,paid", CASES)
def test_payment_status_is_truthful(api, method, pay, status, key, paid):
    api.db.orders[0].payment_method, api.db.orders[0].payment_status = method, pay
    api.db.orders[0].status = status
    p = _get(api).json()["payment"]
    assert (p["key"], p["is_paid"]) == (key, paid)
    if not paid:
        assert "Paid via" not in p["label"] and p["notice"]
    else:
        assert "Paid via Safepay" in p["label"] and p["notice"] == ""


def test_only_a_paid_order_gets_the_receipt_title(api):
    titles = {}
    for (m, ps, st, key, paid) in CASES:
        api.db.orders[0].payment_method, api.db.orders[0].payment_status, api.db.orders[0].status = m, ps, st
        titles.setdefault(key, set()).add(_get(api).json()["title"])
    assert titles["paid"] == {"Payment receipt"}
    assert titles["cod_due"] == {"Order receipt"}
    for k in ("awaiting", "failed", "refund_pending", "not_paid_closed", "cancelled", "unconfirmed"):
        assert titles[k] == {"Order summary"}, k


def test_no_wording_claims_a_refund_was_made(api):
    for (m, ps, st, *_r) in CASES:
        api.db.orders[0].payment_method, api.db.orders[0].payment_status, api.db.orders[0].status = m, ps, st
        label = _get(api).json()["payment"]["label"].lower()
        assert "refunded" not in label and "has been refunded" not in label


def test_a_safepay_payment_is_settled_before_the_receipt_is_built(api):
    _get(api)
    assert api.reconciled == [[7]]


# ── Access ─────────────────────────────────────────────────────────────────

def test_wrong_phone_and_missing_order_get_the_same_404(api):
    wrong, missing = _get(api, 7, "03111111111"), _get(api, 999)
    assert wrong.status_code == missing.status_code == 404
    assert wrong.json() == missing.json()
    assert "Ayesha" not in wrong.text


@pytest.mark.parametrize("oid", [0, -1, 2147483648])
def test_out_of_range_ids_are_404(api, oid):
    assert _get(api, oid).status_code == 404


def test_a_non_numeric_order_id_is_refused(api):
    assert api.client.post("/api/orders/abc/receipt", json={"phone": PHONE}).status_code == 422


@pytest.mark.parametrize("body", [{}, {"phone": None}, {"phone": "x" * 41}])
def test_bad_bodies_are_refused(api, body):
    assert api.client.post("/api/orders/7/receipt", json=body).status_code == 422


def test_a_short_phone_is_a_format_error_not_an_oracle(api):
    assert _get(api, 7, "123").status_code == 400
    assert _get(api, 999, "123").status_code == 400


def test_guessing_is_limited_then_the_owner_is_also_held_off(api):
    for _ in range(order_access.MAX_FAILURES):
        assert _get(api, 7, "03111111111").status_code == 404
    assert _get(api, 7, "03111111111").status_code == 429


def test_a_get_cannot_carry_the_phone(api):
    assert api.client.get("/api/orders/7/receipt", params={"phone": PHONE}).status_code in (404, 405)


# ── Regression: order creation and tracking untouched ──────────────────────

def test_tracking_route_still_works(api):
    r = api.client.get("/api/orders/track", params={"order_id": 7, "phone": PHONE})
    assert r.status_code == 200 and r.json()["id"] == 7
