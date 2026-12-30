"""S-4: unpaid Safepay orders expire 30 minutes after they were placed."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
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
from app.services import mailer, order_expiry, safepay

KEY, SECRET, WEBHOOK_SECRET = "sec_test-key", "test-secret-not-real", "test-webhook-secret"
PHONE = "03001234567"
NOW = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
REFUND = payments_api.REFUND_REQUIRED


def _age(minutes=0, seconds=0):
    return NOW - timedelta(minutes=minutes, seconds=seconds)


class LockDb:
    """Rows, a lock flag and a tiny evaluator for the filters the code uses."""

    def __init__(self, orders, products):
        self.orders, self.products = orders, products
        self.locked = False

    def query(self, what):
        if what is Order:
            return _Query(self, self.orders, lambda o: o)
        if what is Product:
            return _Query(self, self.products, lambda o: o)
        return _Query(self, self.orders, lambda o: (o.id,))        # db.query(Order.id)

    def commit(self):
        self.locked = False

    def rollback(self):
        self.locked = False


class _Query:
    def __init__(self, db, rows, shape):
        self.db, self.rows, self.shape = db, rows, shape
        self.conds, self.for_update, self._limit, self._order = [], False, None, None

    def filter(self, *conds):
        self.conds.extend(conds)
        return self

    def with_for_update(self):
        self.for_update = True
        return self

    def populate_existing(self):
        return self

    def order_by(self, col):
        self._order = col.key
        return self

    def limit(self, n):
        self._limit = n
        return self

    @staticmethod
    def _holds(row, cond):
        value, op, want = getattr(row, cond.left.key), cond.operator.__name__, cond.right.value
        if op == "eq":
            return value == want
        if op == "le":
            return value is not None and value <= want
        if op == "in_op":
            return value in want
        raise AssertionError(f"filter operator {op} is not modelled by the fake")

    def _matching(self):
        rows = [r for r in self.rows if all(self._holds(r, c) for c in self.conds)]
        if self._order:
            rows.sort(key=lambda r: getattr(r, self._order))
        return rows[: self._limit] if self._limit else rows

    def first(self):
        rows = self._matching()
        if not rows:
            return None
        if self.for_update:
            self.db.locked = True
        return self.shape(rows[0])

    def all(self):
        return [self.shape(r) for r in self._matching()]


class Gateway:
    """Safepay's order API in memory; notes any call made while a row lock is held."""

    def __init__(self, db):
        self.db, self.trackers, self.calls, self.violations = db, {}, [], []
        self.down, self.on_fetch = False, None

    def create(self, amount_rupees):
        self.calls.append("init")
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


def _order(id, **over):
    base = dict(id=id, payment_method="safepay", payment_status="awaiting", payment_reference=None,
                status="pending", total_amount=19000.0,
                items=[{"product_id": 1, "name": "Oak Sofa", "price": 9500.0, "quantity": 2}],
                customer_name="Ayesha Khan", customer_email="a@example.com", customer_phone=PHONE,
                shipping_address="House 1, Lahore", created_at=_age(45))
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def world(monkeypatch):
    s = get_settings()
    for k, v in {"SAFEPAY_API_KEY": KEY, "SAFEPAY_SECRET_KEY": SECRET, "SAFEPAY_WEBHOOK_SECRET": "",
                 "SAFEPAY_ENVIRONMENT": "sandbox", "FRONTEND_URL": "http://front", "ORDER_EXPIRY_MINUTES": 30,
                 "SAFEPAY_RETURN_URL": "http://back/api/payment/safepay/return",
                 "SAFEPAY_CANCEL_URL": "http://back/api/payment/safepay/cancel"}.items():
        monkeypatch.setattr(s, k, v)
    sofa = SimpleNamespace(id=1, name="Oak Sofa", stock=3)           # each order below holds 2
    db = LockDb([], [sofa])
    gw = Gateway(db)
    monkeypatch.setattr(payments_api, "create_tracker", gw.create)
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    mails, status_mails = [], []
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: mails.append((o.id, o.payment_status)))
    monkeypatch.setattr(admin_api, "send_status_update", lambda o: status_mails.append(o.id))
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: None

    def add(id, **over):
        o = _order(id, **over)
        db.orders.append(o)
        if o.payment_reference and o.payment_reference not in gw.trackers:
            gw.trackers[o.payment_reference] = {"token": o.payment_reference, "client": KEY, "currency": "PKR",
                                                "amount": o.total_amount, "state": "TRACKER_STARTED"}
        return o

    yield SimpleNamespace(client=TestClient(app), db=db, gw=gw, sofa=sofa, add=add, mails=mails,
                          status_mails=status_mails, settings=s)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(require_admin, None)
    order_access.reset()


def _sweep(w, now=NOW):
    return order_expiry.expire_due_orders(w.db, now=now)


# ── The 30-minute rule ─────────────────────────────────────────────────────

def test_the_boundary_is_inclusive_and_exact():
    t = NOW
    assert safepay.expiry_due(t - timedelta(minutes=30), t, 30) is True              # 30:00 is due
    assert safepay.expiry_due(t - timedelta(minutes=29, seconds=59), t, 30) is False  # 29:59 is not
    assert safepay.expiry_due(t - timedelta(hours=5), t, 30) is True
    assert safepay.expiry_due(None, t, 30) is False                                  # unknown age: never due
    assert safepay.expiry_due(datetime(2026, 12, 14, 11, 0), t, 30) is True          # naive = UTC


def test_young_boundary_and_old_orders(world):
    young = world.add(1, created_at=_age(29, 59), payment_reference="track_Y")
    edge = world.add(2, created_at=_age(30), payment_reference="track_E")
    old = world.add(3, created_at=_age(31), payment_reference="track_O")
    counts = _sweep(world)
    assert (young.status, edge.status, old.status) == ("pending", "expired", "expired")
    assert counts["expired"] == 2
    assert world.sofa.stock == 3 + 2 + 2                           # two orders released two units each, once


def test_a_failed_attempt_that_was_never_retried_expires_too(world):
    rejected = world.add(1, payment_status="rejected", payment_reference="track_R")
    world.gw.trackers["track_R"]["state"] = "TRACKER_CANCELLED"
    _sweep(world)
    assert rejected.status == "expired" and rejected.payment_status == "rejected" and world.sofa.stock == 5


def test_an_order_whose_payment_never_started_expires_without_calling_safepay(world):
    order = world.add(1)
    _sweep(world)
    assert order.status == "expired" and world.gw.calls == [] and world.sofa.stock == 5


# ── What is never expired ──────────────────────────────────────────────────

def test_cod_orders_are_never_touched_however_old(world):
    cod = world.add(1, payment_method="cod", payment_status="cod", created_at=_age(60 * 24 * 7))
    assert _sweep(world) == {"expired": 0, "paid": 0, "unchecked": 0, "not_due": 0}
    assert cod.status == "pending" and cod.payment_status == "cod" and world.sofa.stock == 3
    # And the lazy path (a page that lists the order) leaves it alone as well.
    assert payments_api.reconcile(world.db, [cod]) == 0 and cod.status == "pending"
    assert payments_api.expire_order(world.db, 1, now=NOW) == "not_due"


@pytest.mark.parametrize("over", [
    {"payment_status": "paid"},
    {"payment_status": REFUND, "status": "cancelled"},
    {"status": "cancelled"},
    {"status": "confirmed", "payment_status": "paid"},
    {"status": "shipped", "payment_status": "paid"},
    {"status": "delivered", "payment_status": "paid"},
    {"status": "expired"},
])
def test_orders_that_are_paid_closed_or_past_pending_are_never_expired(world, over):
    order = world.add(1, payment_reference="track_X", **over)
    before = (order.status, order.payment_status)
    assert _sweep(world)["expired"] == 0
    assert (order.status, order.payment_status) == before and world.sofa.stock == 3
    assert world.gw.calls == []                                    # not even a Safepay call


def test_running_the_sweep_again_changes_nothing(world):
    world.add(1)
    assert _sweep(world)["expired"] == 1
    assert _sweep(world) == {"expired": 0, "paid": 0, "unchecked": 0, "not_due": 0}
    assert world.sofa.stock == 5                                   # released once, not twice
    assert payments_api.expire_order(world.db, 1, now=NOW) == "not_due" and world.sofa.stock == 5


# ── Safepay is asked before anything is expired ────────────────────────────

def test_an_order_safepay_shows_as_paid_is_a_sale_not_an_expiry(world):
    order = world.add(1, payment_reference="track_P")
    world.gw.pay("track_P")
    counts = _sweep(world)
    assert counts["paid"] == 1 and counts["expired"] == 0
    assert order.status == "pending" and order.payment_status == "paid" and world.sofa.stock == 3
    assert world.mails == [(1, "paid")]
    assert world.gw.violations == []


def test_when_safepay_cannot_be_asked_the_order_is_left_for_the_next_sweep(world):
    order = world.add(1, payment_reference="track_D")
    world.gw.down = True
    assert _sweep(world)["unchecked"] == 1
    assert order.status == "pending" and world.sofa.stock == 3
    world.gw.down = False
    assert _sweep(world)["expired"] == 1 and order.status == "expired" and world.sofa.stock == 5


def test_without_safepay_configured_an_order_with_a_payment_is_not_expired_blind(world, monkeypatch):
    order = world.add(1, payment_reference="track_N")
    monkeypatch.setattr(world.settings, "SAFEPAY_SECRET_KEY", "")
    assert _sweep(world)["unchecked"] == 1 and order.status == "pending"


def test_no_lock_is_held_while_safepay_is_called(world):
    world.add(1, payment_reference="track_L")
    _sweep(world)
    assert ("fetch", "track_L") in world.gw.calls and world.gw.violations == []


def test_one_failing_order_does_not_stop_the_others(world, monkeypatch):
    world.add(1)
    world.add(2)
    real = payments_api.expire_order

    def flaky(db, order_id, **kw):
        if order_id == 1:
            raise RuntimeError("boom")
        return real(db, order_id, **kw)
    monkeypatch.setattr(payments_api, "expire_order", flaky)
    counts = _sweep(world)
    assert counts["expired"] == 1 and world.sofa.stock == 5


# ── Races (staged on the fake database) ────────────────────────────────────

def test_expiry_racing_a_payment_confirmation_never_expires_a_paid_order(world):
    """The return commits 'paid' after expiry asked Safepay and before it got the lock."""
    order = world.add(1, payment_reference="track_R1")

    def payment_commits_first():
        world.gw.pay("track_R1")
        order.payment_status = "paid"
    world.gw.on_fetch = payment_commits_first
    # It was paid while expiry was deciding, so it is a sale: not expired, stock stays held.
    assert payments_api.expire_order(world.db, 1, now=NOW) == "paid"
    assert order.status == "pending" and order.payment_status == "paid" and world.sofa.stock == 3


def test_expiry_racing_a_cancellation_releases_stock_once(world):
    """The admin's cancel commits (and releases stock) while expiry is waiting on Safepay."""
    order = world.add(1, payment_reference="track_R2")

    def cancel_commits_first():
        order.status = "cancelled"
        world.sofa.stock += 2
    world.gw.on_fetch = cancel_commits_first
    assert payments_api.expire_order(world.db, 1, now=NOW) == "not_due"
    assert order.status == "cancelled" and world.sofa.stock == 5


def test_a_cancel_after_expiry_cannot_release_the_stock_again(world):
    world.add(1, payment_reference="track_R3")
    _sweep(world)
    assert world.sofa.stock == 5
    r = world.client.patch("/api/admin/orders/1", json={"status": "cancelled"})
    assert r.status_code == 400 and "expired" in r.json()["detail"]
    assert world.sofa.stock == 5 and world.status_mails == []


def test_a_confirmation_racing_expiry_after_the_check_is_flagged_not_sold(world):
    """Expiry commits between the return's check with Safepay and its write."""
    order = world.add(1, payment_reference="track_R4")
    world.gw.pay("track_R4")

    def expiry_commits_first():
        order.status = "expired"
        world.sofa.stock += 2
    world.gw.on_fetch = expiry_commits_first
    q = _return(world, "track_R4")
    assert q["status"] == ["refund"]
    assert order.status == "expired" and order.payment_status == REFUND and world.sofa.stock == 5


# ── Expired orders cannot be paid ──────────────────────────────────────────

def _start(w, order_id=1):
    return w.client.post(f"/api/payment/safepay/{order_id}/start", json={"phone": PHONE})


def test_an_expired_order_cannot_start_or_retry_a_payment(world):
    order = world.add(1, payment_reference="track_X1", status="expired")
    r = _start(world)
    assert r.status_code == 409 and "expired" in r.json()["detail"] and "checkout_url" not in r.text
    assert "init" not in world.gw.calls and order.payment_reference == "track_X1"
    order.payment_status = "rejected"                                  # and not as a retry either
    assert _start(world).status_code == 409 and "init" not in world.gw.calls


def test_an_order_past_its_limit_cannot_start_even_before_the_sweep_ran(world, monkeypatch):
    monkeypatch.setattr(payments_api, "datetime", SimpleNamespace(now=lambda tz=None: NOW))
    order = world.add(1, created_at=_age(31))
    r = _start(world)
    assert r.status_code == 409 and order.status == "expired" and world.sofa.stock == 5
    assert "init" not in world.gw.calls


def test_starting_in_time_still_works(world, monkeypatch):
    monkeypatch.setattr(payments_api, "datetime", SimpleNamespace(now=lambda tz=None: NOW))
    world.add(1, created_at=_age(29))
    r = _start(world)
    assert r.status_code == 200 and parse_qs(urlparse(r.json()["checkout_url"]).query)["beacon"] == ["track_0001"]


def test_starting_after_the_limit_but_already_paid_reports_paid(world, monkeypatch):
    monkeypatch.setattr(payments_api, "datetime", SimpleNamespace(now=lambda tz=None: NOW))
    world.add(1, created_at=_age(40), payment_reference="track_Z")
    world.gw.pay("track_Z")
    out = _start(world).json() if _start(world).status_code == 200 else None
    assert out and out["payment_status"] == "paid" and out["checkout_url"] is None


# ── A payment that arrives after expiry ────────────────────────────────────

def _return(w, token, sig=None):
    data = {"tracker": token, "sig": _sig(token) if sig is None else sig}
    r = w.client.post("/api/payment/safepay/return?order=1", data=data, follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlparse(r.headers["location"]).query)


def _expired_with_open_checkout(w, token="track_LATE"):
    order = w.add(1, payment_reference=token)
    _sweep(w)
    assert order.status == "expired"
    w.mails.clear()
    w.gw.calls.clear()
    return order


def test_a_late_verified_payment_is_flagged_for_refund_and_never_a_sale(world):
    order = _expired_with_open_checkout(world)
    world.gw.pay("track_LATE")
    assert _return(world, "track_LATE")["status"] == ["refund"]
    assert order.status == "expired" and order.payment_status == REFUND
    assert world.sofa.stock == 5                                       # not reserved again, not released twice
    assert world.mails == [(1, REFUND)]
    assert world.gw.violations == []


def test_a_late_payment_is_notified_once_even_if_return_and_webhook_repeat(world, monkeypatch):
    monkeypatch.setattr(world.settings, "SAFEPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    order = _expired_with_open_checkout(world)
    world.gw.pay("track_LATE")
    _return(world, "track_LATE")
    assert _return(world, "track_LATE")["status"] == ["refund"]
    data = {"tracker": "track_LATE"}
    sig = hmac.new(WEBHOOK_SECRET.encode(), json.dumps(data, separators=(",", ":")).encode(),
                   hashlib.sha512).hexdigest()
    r = world.client.post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": sig})
    assert r.status_code == 200 and r.json()["result"] == "refund"
    assert world.mails == [(1, REFUND)] and order.payment_status == REFUND and world.sofa.stock == 5


def test_reconciliation_finds_a_late_payment_the_customer_never_returned_from(world):
    order = _expired_with_open_checkout(world)
    world.gw.pay("track_LATE")
    assert payments_api.reconcile(world.db, [order]) == 0               # found, but not counted as a sale
    assert order.payment_status == REFUND and world.mails == [(1, REFUND)]


def test_reconciliation_also_expires_what_is_due_when_a_list_is_loaded(world, monkeypatch):
    monkeypatch.setattr(payments_api, "datetime", SimpleNamespace(now=lambda tz=None: NOW))
    due = world.add(1)
    fresh = world.add(2, created_at=_age(5))
    payments_api.reconcile(world.db, [due, fresh])
    assert due.status == "expired" and fresh.status == "pending" and world.sofa.stock == 5


def test_the_status_endpoint_reports_a_late_payment_to_its_owner(world):
    order = _expired_with_open_checkout(world)
    world.gw.pay("track_LATE")
    r = world.client.post("/api/payment/safepay/1/status", json={"phone": PHONE})
    assert r.status_code == 200 and r.json()["status"] == "refund" and r.json()["payment_status"] == REFUND
    assert order.status == "expired"


@pytest.mark.parametrize("tamper", ["signature", "amount", "state", "forged_return"])
def test_invalid_safepay_responses_cannot_mark_an_expired_order_paid(world, tamper):
    order = _expired_with_open_checkout(world)
    world.gw.pay("track_LATE")
    t = world.gw.trackers["track_LATE"]
    sig = None
    if tamper == "signature":
        t["transaction"]["signature"] = "f" * 64
    elif tamper == "amount":
        t["transaction"]["amount"] = 1
    elif tamper == "state":
        t["state"] = "TRACKER_CANCELLED"
    else:
        sig = "0" * 64
    _return(world, "track_LATE", sig=sig)
    assert order.payment_status in ("awaiting", "rejected") and order.status == "expired"
    assert world.mails == [] and world.sofa.stock == 5


def test_a_return_before_safepay_has_the_payment_changes_nothing(world):
    order = _expired_with_open_checkout(world)
    assert _return(world, "track_LATE")["status"] == ["pending"]
    assert order.payment_status == "awaiting" and world.mails == []


def test_the_late_payment_email_says_expired_and_never_claims_a_refund(world, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "is_configured", lambda: True)
    monkeypatch.setattr(mailer, "_deliver", sent.append)
    order = _order(1, status="expired", payment_status=REFUND, payment_reference="track_LATE")
    assert mailer.send_payment_update(order) is True
    text = sent[0].get_body(preferencelist=("plain",)).get_content()
    assert "expired" in text and "needs to be refunded" in text
    assert "has been refunded" not in text and "next in line" not in text


# ── Scheduling ─────────────────────────────────────────────────────────────

def test_the_sweeper_runs_immediately_and_survives_a_failing_sweep(monkeypatch):
    calls = []

    def failing_sweep():
        calls.append(1)
        raise RuntimeError("database is down")
    monkeypatch.setattr(order_expiry, "sweep_once", failing_sweep)

    async def go():
        task = asyncio.create_task(order_expiry.sweep_forever(60))
        await asyncio.sleep(0.3)
        alive = not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return alive
    assert asyncio.run(go()) is True and len(calls) == 1


def test_the_sweep_is_registered_with_the_application_and_can_be_turned_off():
    import inspect
    from app import main
    src = inspect.getsource(main)
    assert "sweep_forever" in src and "ORDER_EXPIRY_SWEEP_S" in src
    assert get_settings().ORDER_EXPIRY_MINUTES == 30


def test_admin_can_see_expired_orders_and_they_are_final(world):
    world.add(1)
    _sweep(world)
    r = world.client.patch("/api/admin/orders/1", json={"status": "confirmed"})
    assert r.status_code == 400
