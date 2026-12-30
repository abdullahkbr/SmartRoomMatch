"""S-2: a Safepay payment and a cancellation of the same order."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.api import admin as admin_api
from app.api import payments as payments_api
from app.config import get_settings
from app.db.models import Order, Product
from app.db.session import get_db
from app.main import app
from app.security import order_access
from app.security.admin_auth import require_admin
from app.services import mailer

KEY, SECRET, WEBHOOK_SECRET = "sec_test-key", "test-secret-not-real", "test-webhook-secret"
PHONE = "03001234567"
REFUND = payments_api.REFUND_REQUIRED


class LockDb:
    def __init__(self, orders, products):
        self.orders, self.products = orders, products
        self.locked = False

    def query(self, model):
        return _Query(self, model)

    def commit(self):
        self.locked = False

    def refresh(self, _obj):
        pass


class _Query:
    def __init__(self, db, model):
        self.db, self.model, self.conds, self.for_update = db, model, [], False

    def filter(self, *conds):
        self.conds.extend(conds)
        return self

    def with_for_update(self):
        self.for_update = True
        return self

    def populate_existing(self):
        return self

    def first(self):
        rows = self.db.orders if self.model is Order else self.db.products
        for o in rows:
            if all(getattr(o, c.left.key) == c.right.value for c in self.conds):
                if self.for_update:
                    self.db.locked = True
                return o
        return None


class Gateway:
    """Safepay's order API in memory. Notes any call made while a row lock is held."""

    def __init__(self, db):
        self.db, self.trackers, self.calls, self.violations = db, {}, [], []
        self.down = False
        self.on_fetch = None                       # runs after a fetch, before it returns

    def create(self, amount_rupees):
        token = f"track_{len(self.trackers) + 1:04d}"
        self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR",
                                "amount": amount_rupees, "state": "TRACKER_STARTED"}
        return dict(self.trackers[token])

    def fetch(self, token):
        self.calls.append(("fetch", token))
        if self.db.locked:
            self.violations.append(token)
        if self.down:
            raise payments_api.GatewayError("ConnectTimeout")
        snapshot = dict(self.trackers[token])
        if self.on_fetch:
            hook, self.on_fetch = self.on_fetch, None
            hook()
        return snapshot

    def pay(self, token):
        t = self.trackers[token]
        t["state"] = "TRACKER_ENDED"
        t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"], "reference": "607242",
                            "signature": hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()}


def _sig(token):
    return hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def _order(**over):
    base = dict(id=42, payment_method="safepay", payment_status="awaiting", payment_reference="track_0001",
                status="pending", total_amount=19000.0,
                items=[{"product_id": 1, "name": "Oak Sofa", "price": 9500.0, "quantity": 2}],
                customer_name="Ayesha Khan", customer_email="a@example.com", customer_phone=PHONE,
                shipping_address="House 1, Lahore", created_at=datetime(2026, 12, 1))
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
    sofa = SimpleNamespace(id=1, name="Oak Sofa", stock=3)       # 2 units are held by order 42
    order = _order()
    cod = _order(id=50, payment_method="cod", payment_status="cod", payment_reference=None)
    db = LockDb([order, cod], [sofa])
    gw = Gateway(db)
    gw.create(19000.0)                                          # track_0001: the order's tracker
    monkeypatch.setattr(payments_api, "create_tracker", gw.create)
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    payment_mails, status_mails = [], []
    monkeypatch.setattr(payments_api, "send_payment_update",
                        lambda o: payment_mails.append((o.id, o.payment_status)))
    monkeypatch.setattr(admin_api, "send_status_update", lambda o: status_mails.append((o.id, o.payment_status)))
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: None
    yield SimpleNamespace(client=TestClient(app), db=db, gw=gw, order=order, cod=cod, sofa=sofa,
                          payment_mails=payment_mails, status_mails=status_mails, settings=s)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(require_admin, None)
    order_access.reset()


def _cancel(api, order_id=42):
    return api.client.patch(f"/api/admin/orders/{order_id}", json={"status": "cancelled"})


def _return(api, token="track_0001", sig=None):
    data = {"tracker": token, "sig": _sig(token) if sig is None else sig}
    r = api.client.post("/api/payment/safepay/return?order=42", data=data, follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlparse(r.headers["location"]).query)


# ── Cancelling ─────────────────────────────────────────────────────────────

def test_cancelling_an_unpaid_safepay_order_releases_stock_and_stays_unpaid(api):
    r = _cancel(api)
    assert r.status_code == 200
    assert api.order.status == "cancelled" and api.order.payment_status == "awaiting"
    assert api.sofa.stock == 5                                    # 3 + the 2 it held, once
    assert api.gw.calls == [("fetch", "track_0001")]              # Safepay was asked first
    assert api.gw.violations == []                                # and no lock was held meanwhile
    assert api.payment_mails == [] and api.status_mails == [(42, "awaiting")]


def test_cancelling_an_order_whose_payment_never_started_does_not_call_safepay(api):
    api.order.payment_reference = None
    assert _cancel(api).status_code == 200
    assert api.gw.calls == [] and api.order.status == "cancelled" and api.sofa.stock == 5


def test_cancelling_after_safepay_already_confirmed_flags_a_refund(api):
    api.order.payment_status = "paid"
    assert _cancel(api).status_code == 200
    assert api.order.status == "cancelled" and api.order.payment_status == REFUND
    assert api.sofa.stock == 5                                    # the cancellation released it, once
    assert api.gw.calls == []                                     # already verified: no second ask
    assert api.status_mails == [(42, REFUND)] and api.payment_mails == []


def test_a_payment_safepay_has_but_we_never_heard_of_is_recorded_then_flagged(api):
    """The customer paid and closed the tab; the admin cancels before any return/webhook."""
    api.gw.pay("track_0001")
    assert _cancel(api).status_code == 200
    assert api.order.status == "cancelled" and api.order.payment_status == REFUND
    assert api.sofa.stock == 5
    # One e-mail in total, the cancellation one: no "payment received, next in line".
    assert api.payment_mails == [] and api.status_mails == [(42, REFUND)]
    assert api.gw.violations == []


def test_payment_landing_between_the_check_and_the_cancel_is_still_flagged(api):
    """Race: Safepay says 'not paid', then the return commits 'paid' before the cancel gets its lock."""
    def payment_wins():
        api.gw.pay("track_0001")
        api.order.payment_status = "paid"                         # what a concurrent return commits
    api.gw.on_fetch = payment_wins
    assert _cancel(api).status_code == 200
    assert api.order.status == "cancelled" and api.order.payment_status == REFUND
    assert api.sofa.stock == 5                                    # released exactly once


def test_cancelling_twice_releases_stock_once(api):
    assert _cancel(api).status_code == 200
    assert _cancel(api).status_code == 400
    assert api.sofa.stock == 5


def test_an_unreachable_safepay_blocks_the_cancellation_without_changing_anything(api):
    api.gw.down = True
    r = _cancel(api)
    assert r.status_code == 502 and "not cancelled" in r.json()["detail"]
    assert api.order.status == "pending" and api.sofa.stock == 3 and api.status_mails == []


def test_safepay_not_configured_blocks_cancelling_an_order_with_a_payment(api, monkeypatch):
    monkeypatch.setattr(api.settings, "SAFEPAY_SECRET_KEY", "")
    assert _cancel(api).status_code == 503
    assert api.order.status == "pending" and api.sofa.stock == 3


def test_cod_cancellation_is_unchanged(api):
    api.cod.items = [{"product_id": 1, "name": "Oak Sofa", "price": 9500.0, "quantity": 1}]
    r = _cancel(api, order_id=50)
    assert r.status_code == 200
    assert api.cod.status == "cancelled" and api.cod.payment_status == "cod"
    assert api.sofa.stock == 4 and api.gw.calls == []
    assert api.status_mails == [(50, "cod")]


# ── A payment arriving after the cancellation ──────────────────────────────

def _cancelled_with_open_checkout(api):
    assert _cancel(api).status_code == 200                       # tracker still open at Safepay
    api.status_mails.clear()
    api.gw.calls.clear()


def test_payment_confirmed_after_cancellation_is_flagged_not_treated_as_a_sale(api):
    _cancelled_with_open_checkout(api)
    api.gw.pay("track_0001")
    q = _return(api)
    assert q["status"] == ["refund"] and q["order"] == ["42"]
    assert api.order.payment_status == REFUND and api.order.status == "cancelled"
    assert api.sofa.stock == 5                                    # untouched: not re-reserved, not released twice
    assert api.payment_mails == [(42, REFUND)]
    assert api.gw.violations == []


def test_replayed_return_and_webhook_do_not_repeat_the_flag_or_the_email(api, monkeypatch):
    monkeypatch.setattr(api.settings, "SAFEPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    _cancelled_with_open_checkout(api)
    api.gw.pay("track_0001")
    _return(api)
    assert _return(api)["status"] == ["refund"]
    data = {"tracker": "track_0001"}
    sig = hmac.new(WEBHOOK_SECRET.encode(), json.dumps(data, separators=(",", ":")).encode(),
                   hashlib.sha512).hexdigest()
    r = api.client.post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": sig})
    assert r.status_code == 200 and r.json()["result"] == "refund"
    assert api.payment_mails == [(42, REFUND)]                    # exactly one notification
    assert api.order.payment_status == REFUND and api.sofa.stock == 5


def test_cancel_racing_the_confirmation_ends_flagged_with_stock_released_once(api):
    """Race: the return has asked Safepay (paid) when the admin's cancel commits, before the return settles."""
    api.gw.pay("track_0001")

    def admin_cancels_meanwhile():
        api.order.status = "cancelled"
        api.sofa.stock += 2                                       # what the cancel releases
    api.gw.on_fetch = admin_cancels_meanwhile
    q = _return(api)
    assert q["status"] == ["refund"]
    assert api.order.payment_status == REFUND and api.order.status == "cancelled"
    assert api.sofa.stock == 5
    assert api.payment_mails == [(42, REFUND)]


def test_a_legacy_paid_and_cancelled_row_is_flagged_when_its_payment_is_seen_again(api):
    api.order.status, api.order.payment_status = "cancelled", "paid"        # how S-2 used to leave it
    api.gw.pay("track_0001")
    assert _return(api)["status"] == ["refund"]
    assert api.order.payment_status == REFUND and api.payment_mails == [(42, REFUND)]


def test_reconcile_finds_a_payment_on_a_cancelled_order_the_customer_never_returned_from(api):
    _cancelled_with_open_checkout(api)
    api.gw.pay("track_0001")
    assert payments_api.reconcile(api.db, [api.order]) == 0          # not counted as a paid sale
    assert api.order.payment_status == REFUND and api.payment_mails == [(42, REFUND)]


def test_start_refuses_to_open_a_new_payment_for_a_refund_required_order(api):
    api.order.status, api.order.payment_status = "cancelled", REFUND
    r = api.client.post("/api/payment/safepay/42/start", json={"phone": PHONE})
    assert r.status_code == 409 and "refunded" in r.json()["detail"]
    assert r.json().get("checkout_url") is None


def test_status_reports_refund_for_the_owner(api):
    api.order.status, api.order.payment_status = "cancelled", REFUND
    r = api.client.post("/api/payment/safepay/42/status", json={"phone": PHONE})
    assert r.status_code == 200 and r.json()["status"] == "refund" and r.json()["payment_status"] == REFUND


# ── Unverified or invalid responses change nothing ─────────────────────────

def test_a_forged_return_for_a_cancelled_order_changes_nothing(api):
    _cancelled_with_open_checkout(api)
    api.gw.pay("track_0001")
    assert _return(api, sig="0" * 64)["status"] == ["failed"]
    assert api.order.payment_status == "awaiting" and api.payment_mails == []


def test_a_return_before_safepay_has_the_payment_changes_nothing(api):
    _cancelled_with_open_checkout(api)                                 # tracker still STARTED
    assert _return(api)["status"] == ["pending"]
    assert api.order.payment_status == "awaiting" and api.payment_mails == []


@pytest.mark.parametrize("tamper", ["signature", "amount", "state"])
def test_unverified_transactions_are_not_recorded_as_paid(api, tamper):
    _cancelled_with_open_checkout(api)
    api.gw.pay("track_0001")
    t = api.gw.trackers["track_0001"]
    if tamper == "signature":
        t["transaction"]["signature"] = "f" * 64
    elif tamper == "amount":
        t["transaction"]["amount"] = 1
    else:
        t["state"] = "TRACKER_CANCELLED"
    _return(api)
    assert api.order.payment_status in ("awaiting", "rejected") and api.payment_mails == []
    assert api.sofa.stock == 5


# ── What the customer and admin are told ───────────────────────────────────

def _text(msg):
    """The plain-text body, whether the message is plain or multipart."""
    return msg.get_body(preferencelist=("plain",)).get_content()


def _capture_mail(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "is_configured", lambda: True)
    monkeypatch.setattr(mailer, "_deliver", sent.append)
    return sent


def test_the_payment_email_for_a_cancelled_order_does_not_claim_a_refund_was_made(api, monkeypatch):
    sent = _capture_mail(monkeypatch)
    order = _order(status="cancelled", payment_status=REFUND, payment_reference="track_0001")
    assert mailer.send_payment_update(order) is True
    text = _text(sent[0])
    assert "cancelled" in text and "needs to be refunded" in text
    assert "has been refunded" not in text and "have refunded" not in text and "next in line" not in text


def test_the_cancellation_email_for_a_paid_order_asks_the_customer_to_get_in_touch(api, monkeypatch):
    sent = _capture_mail(monkeypatch)
    order = _order(status="cancelled", payment_status=REFUND)
    assert mailer.send_status_update(order) is True
    text = _text(sent[0])
    assert "needs to be refunded" in text and "has been refunded" not in text


def test_a_normal_cancellation_email_is_unchanged(api, monkeypatch):
    sent = _capture_mail(monkeypatch)
    assert mailer.send_status_update(_order(status="cancelled", payment_status="awaiting")) is True
    assert "refund" not in _text(sent[0])


def test_an_ordinary_paid_email_is_unchanged(api, monkeypatch):
    sent = _capture_mail(monkeypatch)
    assert mailer.send_payment_update(_order(payment_status="paid")) is True
    assert "next in line" in _text(sent[0])


def test_the_admin_row_carries_the_refund_flag(api):
    api.order.payment_status = "paid"
    r = _cancel(api)
    assert r.json()["payment_status"] == REFUND and r.json()["status"] == "cancelled"
