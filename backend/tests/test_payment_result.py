"""S-5: the payment-result page may show "paid" only when the backend says so."""

from __future__ import annotations

import hashlib
import hmac
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.api import payments as payments_api
from app.config import get_settings
from app.db.session import get_db
from app.main import app
from app.security import order_access

KEY, SECRET = "sec_test-key", "test-secret-not-real"
PHONE = "03001234567"
REFUND = payments_api.REFUND_REQUIRED


class _Query:
    def __init__(self, db):
        self.db, self.conds = db, []

    def filter(self, *conds):
        self.conds.extend(conds)
        return self

    def with_for_update(self):
        return self

    def populate_existing(self):
        return self

    def first(self):
        for o in self.db.orders:
            if all(getattr(o, c.left.key) == c.right.value for c in self.conds):
                return o
        return None


class Gateway:
    def __init__(self):
        self.trackers, self.down = {}, False

    def fetch(self, token):
        if self.down:
            raise payments_api.GatewayError("ConnectTimeout")
        return dict(self.trackers[token])

    def add(self, token, amount=19000.0):
        self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR", "amount": amount,
                                "state": "TRACKER_STARTED"}

    def pay(self, token):
        t = self.trackers[token]
        t["state"] = "TRACKER_ENDED"
        t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"], "reference": "1",
                            "signature": hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()}


def _order(**over):
    base = dict(id=7, payment_method="safepay", payment_status="awaiting", payment_reference="track_0001",
                status="pending", total_amount=19000.0, items=[], customer_name="Ayesha Khan",
                customer_email="a@example.com", customer_phone=PHONE, shipping_address="x", created_at=None)
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def api(monkeypatch):
    s = get_settings()
    for k, v in {"SAFEPAY_API_KEY": KEY, "SAFEPAY_SECRET_KEY": SECRET, "SAFEPAY_WEBHOOK_SECRET": "",
                 "FRONTEND_URL": "http://front"}.items():
        monkeypatch.setattr(s, k, v)
    order = _order()
    db = SimpleNamespace(orders=[order], commit=lambda: None)
    db.query = lambda *_: _Query(db)
    gw = Gateway()
    gw.add("track_0001")
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: None)
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(client=TestClient(app), order=order, gw=gw)
    app.dependency_overrides.pop(get_db, None)
    order_access.reset()


def _status(api, order_id=7, phone=PHONE):
    return api.client.post(f"/api/payment/safepay/{order_id}/status", json={"phone": phone})


def _return(api, token="track_0001", sig=None, method="post", extra=None):
    data = {"tracker": token, "sig": hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()
            if sig is None else sig, **(extra or {})}
    if method == "post":
        r = api.client.post("/api/payment/safepay/return?order=7", data=data, follow_redirects=False)
    else:
        r = api.client.get("/api/payment/safepay/return", params={**data, "order": 7}, follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlparse(r.headers["location"]).query)


# ── What the page is told, per state ───────────────────────────────────────

def test_an_unpaid_order_is_reported_unpaid_whatever_a_crafted_url_claims(api):
    # The URL a stranger types: success. The backend has its own record.
    body = _status(api).json()
    assert body["status"] == "pending" and body["payment_status"] == "awaiting" and body["order_status"] == "pending"


def test_a_failed_payment_is_reported_failed(api):
    api.order.payment_status = "rejected"
    body = _status(api).json()
    assert body["status"] == "failed" and body["payment_status"] == "rejected"


def test_a_genuinely_confirmed_payment_is_reported_paid_with_both_fields_agreeing(api):
    api.gw.pay("track_0001")
    q = _return(api)                                       # the legitimate signed return
    assert q["status"] == ["success"]
    body = _status(api).json()
    assert body["status"] == "paid" and body["payment_status"] == "paid" and body["order_status"] == "pending"


def test_a_payment_safepay_has_but_the_customer_never_returned_from_is_found_when_asked(api):
    api.gw.pay("track_0001")
    body = _status(api).json()                             # reconcile settles it
    assert body["status"] == "paid" and api.order.payment_status == "paid"


def test_an_expired_order_is_reported_closed_and_expired(api):
    api.order.status = "expired"
    body = _status(api).json()
    assert body["status"] == "closed" and body["order_status"] == "expired"


def test_a_cancelled_order_is_reported_closed_and_cancelled(api):
    api.order.status = "cancelled"
    body = _status(api).json()
    assert body["status"] == "closed" and body["order_status"] == "cancelled"


@pytest.mark.parametrize("closed", ["cancelled", "expired"])
def test_a_refund_required_order_is_reported_as_refund(api, closed):
    api.order.status, api.order.payment_status = closed, REFUND
    body = _status(api).json()
    assert body["status"] == "refund" and body["payment_status"] == REFUND and body["order_status"] == closed


@pytest.mark.parametrize("closed", ["cancelled", "expired"])
def test_a_paid_row_on_a_closed_order_is_never_reported_as_paid(api, closed):
    """A row left 'paid' + closed (before the refund flag existed) must not look like a sale."""
    api.order.status, api.order.payment_status = closed, "paid"
    body = _status(api).json()
    assert body["status"] == "refund"


# ── Missing, invalid or wrong references ───────────────────────────────────

def test_a_wrong_phone_or_unknown_order_gets_the_same_404_and_no_state(api):
    wrong = _status(api, phone="03111111111")
    missing = _status(api, order_id=999)
    assert (wrong.status_code, wrong.json()) == (missing.status_code, missing.json())
    assert wrong.status_code == 404 and "status" not in wrong.json()


@pytest.mark.parametrize("path", ["abc", "-3", "0", "7.5"])
def test_an_invalid_order_reference_is_a_validation_error(api, path):
    r = api.client.post(f"/api/payment/safepay/{path}/status", json={"phone": PHONE})
    assert r.status_code in (404, 422)


def test_no_phone_no_answer(api):
    assert api.client.post("/api/payment/safepay/7/status", json={}).status_code == 422
    assert api.client.get("/api/payment/safepay/7/status").status_code == 405       # nothing readable by URL


# ── Verification failing must never read as paid ───────────────────────────

def test_when_safepay_cannot_be_asked_the_answer_is_not_paid(api):
    api.gw.pay("track_0001")                               # it really was paid at Safepay...
    api.gw.down = True                                     # ...but we cannot verify right now
    body = _status(api).json()
    assert body["status"] == "pending" and body["payment_status"] == "awaiting"


@pytest.mark.parametrize("tamper", ["signature", "amount", "state"])
def test_an_unverifiable_payment_is_not_reported_paid(api, tamper):
    api.gw.pay("track_0001")
    t = api.gw.trackers["track_0001"]
    if tamper == "signature":
        t["transaction"]["signature"] = "f" * 64
    elif tamper == "amount":
        t["transaction"]["amount"] = 1
    else:
        t["state"] = "TRACKER_STARTED"
        del t["transaction"]
    assert _status(api).json()["status"] != "paid"
    assert api.order.payment_status != "paid"


# ── The return redirect: a pointer, never proof, and no secrets in it ──────

def test_a_forged_success_return_is_reported_failed_and_changes_nothing(api):
    q = _return(api, sig="0" * 64)
    assert q["status"] == ["failed"] and api.order.payment_status == "awaiting"


def test_a_return_with_no_signature_at_all_is_failed(api):
    r = api.client.get("/api/payment/safepay/return?status=success&order=7", follow_redirects=False)
    assert r.status_code == 303 and parse_qs(urlparse(r.headers["location"]).query)["status"] == ["failed"]
    assert api.order.payment_status == "awaiting"


@pytest.mark.parametrize("method", ["post", "get"])
def test_the_redirect_carries_no_tracker_phone_or_other_secret(api, method):
    api.gw.pay("track_0001")
    r = api.client.post("/api/payment/safepay/return?order=7", data={
        "tracker": "track_0001", "sig": hmac.new(SECRET.encode(), b"track_0001", hashlib.sha256).hexdigest()},
        follow_redirects=False) if method == "post" else api.client.get(
        "/api/payment/safepay/return", params={"tracker": "track_0001", "order": 7, "sig": hmac.new(
            SECRET.encode(), b"track_0001", hashlib.sha256).hexdigest()}, follow_redirects=False)
    location = r.headers["location"]
    query = parse_qs(urlparse(location).query)
    assert set(query) <= {"status", "order", "message"}
    for secret in ("track_0001", PHONE, "a@example.com", SECRET, KEY, "sig="):
        assert secret not in location


def test_a_return_for_an_unpaid_tracker_is_pending_not_success(api):
    assert _return(api)["status"] == ["pending"] and api.order.payment_status == "awaiting"


def test_the_result_page_no_longer_reads_its_verdict_from_the_url():
    """Static guard on the page itself: it must ask the backend and use the pure decision module."""
    import pathlib
    page = (pathlib.Path(__file__).resolve().parents[2] / "frontend" / "pages" / "payment-result.html").read_text(
        encoding="utf8")
    assert "fetchSafepayStatus" in page and "viewFor(" in page and "paymentResult.js" in page
    assert "COPY[status]" not in page and "COPY.failed" not in page      # the old URL-driven lookup is gone
    assert "innerHTML = `" in page and "textContent" in page             # text from data is set as text
