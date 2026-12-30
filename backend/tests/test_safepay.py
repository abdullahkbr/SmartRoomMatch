"""Safepay — signing rules (pure) and the payment routes with a MOCKED Safepay."""

from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.api import payments as payments_api
from app.config import get_settings
from app.db.session import get_db
from app.main import app
from app.security import order_access
from app.services import safepay

PH = {"phone": "03000000000"}          # the phone the fake order was placed with
KEY, SECRET, WEBHOOK_SECRET = "sec_test-key", "test-secret-not-real", "test-webhook-secret"


# ── Pure rules ──────────────────────────────────────────────────────────────

def test_redirect_signature_is_hmac_sha256_of_the_tracker():
    sig = hmac.new(SECRET.encode(), b"track_abc", hashlib.sha256).hexdigest()
    assert safepay.verify_signature("track_abc", sig, SECRET)
    assert safepay.verify_signature("track_abc", sig.upper(), SECRET)
    assert not safepay.verify_signature("track_abd", sig, SECRET)        # another tracker
    assert not safepay.verify_signature("track_abc", sig, "other")       # another key
    assert not safepay.verify_signature("track_abc", "", SECRET)
    assert not safepay.verify_signature("track_abc", sig, "")


def test_webhook_signature_is_hmac_sha512_of_the_data_as_json_stringify_writes_it():
    data = {"tracker": "track_abc", "amount": 10, "note": "ä"}
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    sig = hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha512).hexdigest()
    assert safepay.verify_webhook(data, sig, WEBHOOK_SECRET)
    assert not safepay.verify_webhook({**data, "amount": 1}, sig, WEBHOOK_SECRET)
    assert not safepay.verify_webhook(data, sig, "")


def test_checkout_url_matches_the_sdk():
    url = safepay.checkout_url(checkout_base="https://sandbox.api.getsafepay.com/checkout", token="track_x",
                               environment="sandbox", order_ref="ORDER5",
                               redirect_url="http://r/?order=5", cancel_url="http://c/?order=5")
    u = urlparse(url)
    assert u.path == "/checkout/pay"
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert q == {"beacon": "track_x", "cancel_url": "http://c/?order=5", "env": "sandbox", "order_id": "ORDER5",
                 "redirect_url": "http://r/?order=5", "source": "custom", "webhooks": "false"}


def test_init_body_matches_the_sdk():
    assert safepay.init_body(api_key=KEY, amount_rupees=19000, environment="sandbox") == {
        "amount": 19000.0, "client": KEY, "currency": "PKR", "environment": "sandbox"}


@pytest.mark.parametrize("tracker, problem", [
    ({"client": KEY, "currency": "PKR", "amount": 19000, "state": "PAID"}, ""),
    ({"client": KEY, "currency": "PKR", "amount": 19000, "state": "TRACKER_STARTED"}, "not completed"),
    ({"client": KEY, "currency": "PKR", "amount": 19000, "state": "TRACKER_CANCELLED"}, "not completed"),
    ({"client": KEY, "currency": "PKR", "amount": 19000, "state": ""}, "not completed"),
    ({"client": KEY, "currency": "PKR", "amount": 10, "state": "PAID"}, "amount"),
    ({"client": KEY, "currency": "USD", "amount": 19000, "state": "PAID"}, "currency"),
    ({"client": "sec_other", "currency": "PKR", "amount": 19000, "state": "PAID"}, "merchant"),
])
def test_tracker_must_be_ours_for_this_amount_and_completed(tracker, problem):
    got = safepay.tracker_problem(tracker, api_key=KEY, amount_rupees=19000)
    assert (problem in got) if problem else got == ""


# ── Routes (fake database, mocked Safepay) ──────────────────────────────────

class FakeSafepay:
    """Safepay's order API, in memory."""

    def __init__(self):
        self.trackers = {}
        self.calls = []
        self.down = False

    def create(self, amount_rupees):
        self.calls.append(("init", amount_rupees))
        if self.down:
            raise payments_api.GatewayError("ConnectTimeout")
        token = f"track_{len(self.trackers) + 1:04d}"
        self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR",
                                "amount": amount_rupees, "state": "TRACKER_STARTED"}
        return dict(self.trackers[token])

    def fetch(self, token):
        self.calls.append(("fetch", token))
        if self.down:
            raise payments_api.GatewayError("ConnectTimeout")
        return dict(self.trackers[token])


class _Query:
    def __init__(self, db):
        self.db = db
        self.conds = []

    def filter(self, *conds):
        self.conds.extend(conds)
        return self

    def with_for_update(self):
        return self

    def populate_existing(self):
        return self

    def first(self):
        for o in self.db.orders:
            if all(_match(o, c) for c in self.conds):
                return o
        return None


def _match(order, cond):
    """Evaluate `Order.col == value` against a plain object."""
    col = cond.left.key
    return getattr(order, col) == cond.right.value


def _order(**over):
    base = dict(id=42, payment_method="safepay", payment_status="awaiting", payment_reference=None,
                status="pending", total_amount=19000.0, items=[], customer_name="T",
                customer_email="t@example.com", customer_phone="03000000000", shipping_address="x")
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def api(monkeypatch):
    s = get_settings()
    for k, v in {"SAFEPAY_API_KEY": KEY, "SAFEPAY_SECRET_KEY": SECRET, "SAFEPAY_WEBHOOK_SECRET": "",
                 "SAFEPAY_ENVIRONMENT": "sandbox", "FRONTEND_URL": "http://front",
                 "SAFEPAY_RETURN_URL": "http://back/api/payment/safepay/return",
                 "SAFEPAY_CANCEL_URL": "http://back/api/payment/safepay/cancel"}.items():
        monkeypatch.setattr(s, k, v)
    gw = FakeSafepay()
    monkeypatch.setattr(payments_api, "create_tracker", gw.create)
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    sent = []
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: sent.append(o.id))
    order = _order()
    db = SimpleNamespace(orders=[order], commit=lambda: None)
    db.query = lambda *_: _Query(db)
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(client=TestClient(app), gw=gw, order=order, sent=sent, settings=s)
    app.dependency_overrides.pop(get_db, None)


def _sig(token):
    return hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def _complete(gw, token, amount=None, signature=None):
    """Mark a tracker paid the way the real sandbox reports it (observed):
    state TRACKER_ENDED with a transaction signed HMAC-SHA256(secret, tracker)."""
    t = gw.trackers[token]
    t["state"] = "TRACKER_ENDED"
    t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"] if amount is None else amount,
                        "reference": "607242", "signature": _sig(token) if signature is None else signature}


def _start(api):
    r = api.client.post("/api/payment/safepay/42/start", json=PH)
    assert r.status_code == 200, r.text
    return r.json()


def _return(api, token, sig=None, method="post"):
    data = {"tracker": token, "sig": _sig(token) if sig is None else sig}
    if method == "post":
        r = api.client.post("/api/payment/safepay/return?order=42", data=data, follow_redirects=False)
    else:
        r = api.client.get("/api/payment/safepay/return", params={**data, "order": 42}, follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlparse(r.headers["location"]).query)


def test_start_creates_a_tracker_for_the_order_total_and_returns_the_checkout(api):
    out = _start(api)
    assert api.gw.calls == [("init", 19000.0)]                       # the order's own total
    q = parse_qs(urlparse(out["checkout_url"]).query)
    assert q["beacon"] == ["track_0001"] and q["order_id"] == ["ORDER42"]
    assert q["redirect_url"] == ["http://back/api/payment/safepay/return?order=42"]
    assert api.order.payment_reference == "track_0001" and api.order.payment_status == "awaiting"


def test_start_twice_reuses_the_unpaid_tracker(api):
    _start(api)
    _start(api)
    assert [c for c in api.gw.calls if c[0] == "init"] == [("init", 19000.0)]


def test_signed_return_with_a_completed_tracker_marks_paid_once(api):
    _start(api)
    _complete(api.gw, "track_0001")
    assert _return(api, "track_0001")["status"] == ["success"]
    assert api.order.payment_status == "paid" and api.sent == [42]
    # Duplicate redirect (refresh, back button): still success, no second email.
    assert _return(api, "track_0001", method="get")["status"] == ["success"]
    assert api.sent == [42]


def test_unsigned_or_forged_return_changes_nothing(api):
    _start(api)
    _complete(api.gw, "track_0001")
    assert _return(api, "track_0001", sig="0" * 64)["status"] == ["failed"]
    assert _return(api, "track_0001", sig="")["status"] == ["failed"]
    assert api.order.payment_status == "awaiting"


def test_signature_alone_is_not_enough_if_safepay_says_not_paid(api):
    _start(api)                                                       # still TRACKER_STARTED
    assert _return(api, "track_0001")["status"] == ["pending"]
    assert api.order.payment_status == "awaiting"


def test_failed_or_cancelled_payment_is_not_paid(api):
    _start(api)
    api.gw.trackers["track_0001"]["state"] = "TRACKER_CANCELLED"
    assert _return(api, "track_0001")["status"] == ["failed"]
    assert api.order.payment_status == "rejected"


def test_wrong_amount_is_rejected(api):
    _start(api)
    api.gw.trackers["track_0001"]["amount"] = 1
    _complete(api.gw, "track_0001")
    assert _return(api, "track_0001")["status"] == ["failed"]
    assert api.order.payment_status == "rejected"


def test_a_signed_tracker_that_is_not_this_orders_is_rejected(api):
    _start(api)
    api.gw.create(19000.0)                                             # someone else's tracker
    _complete(api.gw, "track_0002")
    q = _return(api, "track_0002")
    assert q["status"] == ["failed"] and api.order.payment_status == "awaiting"


def test_cancel_changes_nothing(api):
    _start(api)
    r = api.client.get("/api/payment/safepay/cancel?order=42", follow_redirects=False)
    assert "status=cancelled" in r.headers["location"] and api.order.payment_status == "awaiting"


def test_unreachable_safepay_is_reported_safely(api):
    api.gw.down = True
    r = api.client.post("/api/payment/safepay/42/start", json=PH)
    assert r.status_code == 502 and api.order.payment_status == "awaiting"


def test_missing_keys_refuse_safely(api, monkeypatch):
    monkeypatch.setattr(api.settings, "SAFEPAY_SECRET_KEY", "")
    assert api.client.post("/api/payment/safepay/42/start", json=PH).status_code == 503
    assert api.gw.calls == []


def test_cod_and_closed_orders_cannot_start_safepay(api):
    api.order.payment_method = "cod"
    assert api.client.post("/api/payment/safepay/42/start", json=PH).status_code == 400
    api.order.payment_method, api.order.status = "safepay", "cancelled"
    assert api.client.post("/api/payment/safepay/42/start", json=PH).status_code == 409
    assert api.gw.calls == []


def test_paid_order_is_not_sent_to_safepay_again(api):
    api.order.payment_status = "paid"
    out = _start(api)
    assert out["checkout_url"] is None and api.gw.calls == []


def test_webhook_needs_a_valid_signature(api, monkeypatch):
    monkeypatch.setattr(api.settings, "SAFEPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    _start(api)
    _complete(api.gw, "track_0001")
    data = {"tracker": "track_0001"}
    bad = api.client.post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": "00"})
    assert bad.status_code == 401 and api.order.payment_status == "awaiting"
    payload = json.dumps(data, separators=(",", ":")).encode()
    sig = hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha512).hexdigest()
    ok = api.client.post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": sig})
    assert ok.status_code == 200 and api.order.payment_status == "paid"


def test_status_settles_a_payment_whose_customer_never_came_back(api):
    """The real case: paid on Safepay, tab closed, no return to our site."""
    _start(api)
    assert api.client.post("/api/payment/safepay/42/status", json=PH).json()["status"] == "pending"
    _complete(api.gw, "track_0001")
    r = api.client.post("/api/payment/safepay/42/status", json=PH).json()
    assert r["status"] == "paid" and api.order.payment_status == "paid" and api.sent == [42]
    api.client.post("/api/payment/safepay/42/status", json=PH)                  # checked again: no second email
    assert api.sent == [42]


def test_a_transaction_without_safepays_signature_is_not_paid(api):
    _start(api)
    _complete(api.gw, "track_0001", signature="f" * 64)
    assert api.client.post("/api/payment/safepay/42/status", json=PH).json()["status"] == "pending"
    assert api.order.payment_status == "awaiting"


def test_a_transaction_for_another_amount_is_rejected(api):
    _start(api)
    _complete(api.gw, "track_0001", amount=1)
    assert api.client.post("/api/payment/safepay/42/status", json=PH).json()["status"] == "failed"
    assert api.order.payment_status == "rejected"


def test_a_tracker_that_only_says_ended_is_not_enough(api):
    _start(api)
    api.gw.trackers["track_0001"]["state"] = "TRACKER_ENDED"                 # no transaction
    assert api.client.post("/api/payment/safepay/42/status", json=PH).json()["status"] == "pending"


def test_reconcile_only_touches_waiting_safepay_orders(api):
    _complete(api.gw, api.gw.create(19000.0)["token"])
    others = [_order(id=1, payment_method="cod", payment_status="cod", payment_reference="track_0001"),
              _order(id=2, payment_status="awaiting", payment_reference="track_0001", status="shipped"),
              _order(id=3, payment_status="paid", payment_reference="track_0001")]
    waiting = _order(id=4, payment_status="awaiting", payment_reference="track_0001")
    db = SimpleNamespace(orders=[waiting], commit=lambda: None)
    db.query = lambda *_: _Query(db)
    assert payments_api.reconcile(db, others) == 0
    assert payments_api.reconcile(db, [waiting]) == 1 and waiting.payment_status == "paid"


def test_real_sandbox_record_shape_is_accepted():
    """The tracker of a real sandbox payment (secret replaced), as Safepay returned it."""
    token = "track_97b09449-c4de-46c7-871d-73970ca9027c"
    tracker = {"token": token, "client": KEY, "amount": 181500, "currency": "PKR", "state": "TRACKER_ENDED",
               "transaction": {"token": "trans_3e6a0c73", "tracker": token, "currency": "PKR", "amount": 181500,
                               "reference": "607242", "signature": _sig(token)}}
    assert safepay.payment_problem(tracker, token=token, api_key=KEY, secret=SECRET, amount_rupees=181500) == ""


# ── Orders: only COD and Safepay ────────────────────────────────────────────

def test_only_cod_and_safepay_are_accepted_for_new_orders(monkeypatch):
    from app.api import orders as orders_api
    monkeypatch.setattr(orders_api, "send_order_confirmation", lambda o: True)
    added = []
    product = SimpleNamespace(id=7, name="Sofa", price=45_000.0, stock=3, is_hidden=False)
    q = SimpleNamespace(filter=lambda *a: q, with_for_update=lambda: q, first=lambda: product, all=lambda: [])

    def refresh(o):
        o.id = 101
    db = SimpleNamespace(query=lambda *_: q, add=added.append, commit=lambda: None, refresh=refresh)
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app)
        customer = {"customer_name": "Test Buyer", "customer_email": "b@example.com",
                    "customer_phone": "03001234567", "shipping_address": "House 1, Street 2, Lahore"}
        for method in ("jazzcash", "nayapay"):
            r = client.post("/api/orders", json={**customer, "payment_method": method, "payment_reference": "ABC12345",
                                                 "items": [{"product_id": 7}]})
            assert r.status_code == 422
        r = client.post("/api/orders", json={**customer, "payment_method": "cod", "items": [{"product_id": 7, "quantity": 2}]})
        assert r.status_code == 200 and r.json()["total_amount"] == 90_000.0 and r.json()["payment_status"] == "cod"
    finally:
        app.dependency_overrides.pop(get_db, None)
