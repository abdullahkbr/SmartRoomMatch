"""Safepay start/status are for the order's owner only (findings S-1 and S-3)."""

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

KEY, SECRET, WEBHOOK_SECRET = "sec_test-key", "test-secret-not-real", "test-webhook-secret"
PHONE, OTHER_PHONE = "03001234567", "03337654321"
OWNER = {"phone": PHONE}


class LockDb:
    """In-memory orders with a lock flag that follows the real rules."""

    def __init__(self, orders):
        self.orders = orders
        self.locked = False
        self.locks_taken = 0

    def query(self, *_):
        return _Query(self)

    def commit(self):
        self.locked = False


class _Query:
    def __init__(self, db):
        self.db, self.conds, self.for_update = db, [], False

    def filter(self, *conds):
        self.conds.extend(conds)
        return self

    def with_for_update(self):
        self.for_update = True
        return self

    def populate_existing(self):
        return self

    def first(self):
        for o in self.db.orders:
            if all(getattr(o, c.left.key) == c.right.value for c in self.conds):
                if self.for_update:
                    self.db.locked = True
                    self.db.locks_taken += 1
                return o
        return None


class Gateway:
    """Safepay's order API in memory; notes any call made while a lock is held."""

    def __init__(self, db):
        self.db, self.trackers, self.calls, self.violations = db, {}, [], []
        self.during_create = None

    def _guard(self, what):
        self.calls.append(what)
        if self.db.locked:
            self.violations.append(what)

    def create(self, amount_rupees):
        self._guard("init")
        token = f"track_{len(self.trackers) + 1:04d}"
        self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR",
                                "amount": amount_rupees, "state": "TRACKER_STARTED"}
        if self.during_create:                       # a concurrent request lands now
            self.during_create()
        return dict(self.trackers[token])

    def fetch(self, token):
        self._guard("fetch")
        return dict(self.trackers[token])


def _sig(token):
    return hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def _complete(gw, token):
    t = gw.trackers[token]
    t["state"] = "TRACKER_ENDED"
    t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"],
                        "reference": "607242", "signature": _sig(token)}


def _order(**over):
    base = dict(id=42, payment_method="safepay", payment_status="awaiting", payment_reference=None,
                status="pending", total_amount=19000.0, items=[], customer_name="Ayesha Khan",
                customer_email="ayesha@example.com", customer_phone=PHONE, shipping_address="x")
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
    mine = _order()
    theirs = _order(id=43, customer_phone=OTHER_PHONE, customer_name="Bilal Ahmed",
                    customer_email="bilal@example.com")
    cod = _order(id=44, payment_method="cod", payment_status="cod")
    db = LockDb([mine, theirs, cod])
    gw = Gateway(db)
    monkeypatch.setattr(payments_api, "create_tracker", gw.create)
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    sent = []
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: sent.append(o.id))
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(client=TestClient(app), db=db, gw=gw, mine=mine, theirs=theirs, cod=cod,
                          sent=sent, settings=s)
    app.dependency_overrides.pop(get_db, None)
    order_access.reset()


def _start(api, order_id=42, body=OWNER):
    return api.client.post(f"/api/payment/safepay/{order_id}/start", json=body)


def _status(api, order_id=42, body=OWNER):
    return api.client.post(f"/api/payment/safepay/{order_id}/status", json=body)


# ── S-1: both order number and phone ───────────────────────────────────────

def test_owner_can_start_a_payment(api):
    r = _start(api)
    assert r.status_code == 200
    body = r.json()
    assert body["order_id"] == 42 and body["total_amount"] == 19000.0
    q = parse_qs(urlparse(body["checkout_url"]).query)
    assert q["beacon"] == ["track_0001"] and q["order_id"] == ["ORDER42"]
    assert api.mine.payment_reference == "track_0001" and api.mine.payment_status == "awaiting"


def test_owner_can_retry_and_reuses_the_unpaid_tracker(api):
    first, second = _start(api).json(), _start(api).json()
    assert first["checkout_url"] == second["checkout_url"]
    assert api.gw.calls.count("init") == 1


def test_a_rejected_payment_can_be_retried_with_a_new_tracker(api):
    _start(api)
    api.gw.trackers["track_0001"]["state"] = "TRACKER_CANCELLED"
    api.mine.payment_status = "rejected"
    r = _start(api)
    assert r.status_code == 200 and api.mine.payment_reference == "track_0002"
    assert api.mine.payment_status == "awaiting"


def test_owner_can_check_status(api):
    _start(api)
    r = _status(api)
    assert r.status_code == 200
    assert r.json() == {"order_id": 42, "payment_status": "awaiting", "total_amount": 19000.0, "status": "pending",
                        "order_status": "pending"}


def test_wrong_phone_gets_the_generic_404_and_no_payment_link(api):
    r = _start(api, body={"phone": "03111111111"})
    assert r.status_code == 404 and r.json()["detail"] == order_access.NOT_FOUND
    assert api.gw.calls == [] and api.mine.payment_reference is None
    assert "checkout_url" not in r.text and "track_" not in r.text


def test_nonexistent_order_looks_identical_to_a_wrong_phone(api):
    missing = _start(api, order_id=999)
    wrong = _start(api, body={"phone": "03111111111"})
    assert (missing.status_code, missing.json()) == (wrong.status_code, wrong.json())
    assert api.gw.calls == []


def test_status_with_wrong_phone_or_missing_order_is_the_same_404(api):
    api.mine.payment_reference = "track_SECRET"
    wrong = _status(api, body={"phone": "03111111111"})
    missing = _status(api, order_id=999)
    assert (wrong.status_code, wrong.json()) == (missing.status_code, missing.json())
    assert "track_SECRET" not in wrong.text and "19000" not in wrong.text


def test_someone_elses_payment_link_cannot_be_fetched(api):
    # Order 43 belongs to OTHER_PHONE. My phone, a guess, or none of it works.
    for body in (OWNER, {"phone": "03000000000"}):
        r = _start(api, order_id=43, body=body)
        assert r.status_code == 404 and r.json()["detail"] == order_access.NOT_FOUND
    assert api.gw.calls == [] and api.theirs.payment_reference is None
    # Their own phone does.
    assert _start(api, order_id=43, body={"phone": OTHER_PHONE}).status_code == 200


def test_someone_elses_payment_status_cannot_be_read(api):
    r = _status(api, order_id=43)
    assert r.status_code == 404 and r.json()["detail"] == order_access.NOT_FOUND
    assert _status(api, order_id=43, body={"phone": OTHER_PHONE}).status_code == 200


@pytest.mark.parametrize("path", ["start", "status"])
@pytest.mark.parametrize("body", [{}, {"phone": ""}, {"order": 42}])
def test_the_phone_is_required(api, path, body):
    r = api.client.post(f"/api/payment/safepay/42/{path}", json=body)
    assert r.status_code == 422 and api.gw.calls == []


@pytest.mark.parametrize("path", ["start", "status"])
def test_a_phone_in_the_url_is_not_accepted(api, path):
    r = api.client.post(f"/api/payment/safepay/42/{path}", params={"phone": PHONE})
    assert r.status_code == 422 and api.gw.calls == []


@pytest.mark.parametrize("path", ["start", "status"])
def test_a_short_phone_is_a_format_error(api, path):
    r = api.client.post(f"/api/payment/safepay/42/{path}", json={"phone": "123"})
    assert r.status_code == 400 and api.gw.calls == []


def test_phone_formats_are_normalised(api):
    assert _start(api, body={"phone": " 0300-123 4567 "}).status_code == 200


def test_status_by_get_is_gone(api):
    assert api.client.get("/api/payment/safepay/42/status", params={"phone": PHONE}).status_code == 405


def test_cod_order_owner_gets_a_clear_400_not_a_payment(api):
    assert _start(api, order_id=44).status_code == 400 and api.gw.calls == []
    assert _status(api, order_id=44).status_code == 400


def test_closed_and_paid_orders_behave_as_before(api):
    api.mine.status = "cancelled"
    assert _start(api).status_code == 409
    api.mine.status, api.mine.payment_status = "pending", "paid"
    out = _start(api).json()
    assert out["checkout_url"] is None and out["payment_status"] == "paid" and api.gw.calls == []


# ── S-1: rate limiting ─────────────────────────────────────────────────────

def test_failed_attempts_are_rate_limited_across_start_and_status(api):
    for i in range(order_access.MAX_FAILURES):
        call = _start if i % 2 else _status
        assert call(api, body={"phone": "03111111111"}).status_code == 404
    assert _start(api, body={"phone": "03111111111"}).status_code == 429
    # Blocked is blocked: the owner's correct details wait too, on both routes.
    assert _start(api).status_code == 429 and _status(api).status_code == 429
    assert api.gw.calls == []


def test_successful_requests_do_not_use_up_the_allowance(api):
    for _ in range(order_access.MAX_FAILURES * 2):
        assert _status(api).status_code == 200


def test_the_limit_is_per_client_and_expires(api, monkeypatch):
    order_access._failures["203.0.113.9"] = [1e12] * order_access.MAX_FAILURES   # someone else
    assert _start(api).status_code == 200
    for _ in range(order_access.MAX_FAILURES):
        _status(api, body={"phone": "03111111111"})
    assert _status(api).status_code == 429
    monkeypatch.setattr(order_access.time, "time", lambda: 1e12 + order_access.WINDOW_S + 1)
    assert _status(api).status_code == 200


# ── S-3: no lock while Safepay is being called ─────────────────────────────

def test_start_holds_no_lock_while_calling_safepay(api):
    _start(api)
    assert api.gw.calls == ["init"] and api.gw.violations == []
    assert api.db.locks_taken == 1 and api.db.locked is False       # one short locked write, released


def test_reusing_a_tracker_checks_safepay_without_any_lock(api):
    _start(api)
    api.db.locks_taken = 0
    _start(api)
    assert "fetch" in api.gw.calls and api.gw.violations == [] and api.db.locks_taken == 0


def test_status_that_settles_a_payment_holds_no_lock_while_asking_safepay(api):
    _start(api)
    _complete(api.gw, "track_0001")
    r = _status(api)
    assert r.json()["status"] == "paid" and api.mine.payment_status == "paid" and api.sent == [42]
    assert api.gw.violations == [] and api.db.locked is False


def test_status_that_only_reads_takes_no_lock_at_all(api):
    _start(api)
    api.db.locks_taken = 0
    _status(api)
    assert api.db.locks_taken == 0 and api.gw.violations == []


def test_a_concurrent_start_does_not_overwrite_the_first_tracker(api):
    """Double click: another request attached its tracker while ours was being made."""
    api.gw.trackers["track_FIRST"] = {"token": "track_FIRST", "client": KEY, "currency": "PKR",
                                      "amount": 19000.0, "state": "TRACKER_STARTED"}

    def other_request_wins():
        api.mine.payment_reference, api.mine.payment_status = "track_FIRST", "awaiting"
    api.gw.during_create = other_request_wins
    r = _start(api)
    assert r.status_code == 200
    assert parse_qs(urlparse(r.json()["checkout_url"]).query)["beacon"] == ["track_FIRST"]
    assert api.mine.payment_reference == "track_FIRST"


def test_an_order_paid_while_the_tracker_was_created_is_not_overwritten(api):
    def paid_meanwhile():
        api.mine.payment_reference, api.mine.payment_status = "track_PAID", "paid"
    api.gw.during_create = paid_meanwhile
    out = _start(api).json()
    assert out["payment_status"] == "paid" and out["checkout_url"] is None
    assert api.mine.payment_reference == "track_PAID"


def test_an_order_cancelled_while_the_tracker_was_created_gets_no_link(api):
    def cancelled_meanwhile():
        api.mine.status = "cancelled"
    api.gw.during_create = cancelled_meanwhile
    r = _start(api)
    assert r.status_code == 409 and "checkout_url" not in r.text and api.mine.payment_reference is None
    assert api.db.locked is False


# ── The signed return and webhook still work, still unforgeable ────────────

def _return(api, token, sig=None):
    data = {"tracker": token, "sig": _sig(token) if sig is None else sig}
    r = api.client.post("/api/payment/safepay/return?order=42", data=data, follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlparse(r.headers["location"]).query)


def test_signed_return_still_confirms_without_holding_a_lock_during_the_check(api):
    _start(api)
    _complete(api.gw, "track_0001")
    assert _return(api, "track_0001")["status"] == ["success"]
    assert api.mine.payment_status == "paid" and api.sent == [42]
    assert api.gw.violations == [] and api.db.locked is False
    # A replayed return: still success, no second e-mail.
    assert _return(api, "track_0001")["status"] == ["success"] and api.sent == [42]


def test_forged_return_still_changes_nothing(api):
    _start(api)
    _complete(api.gw, "track_0001")
    assert _return(api, "track_0001", sig="0" * 64)["status"] == ["failed"]
    assert api.mine.payment_status == "awaiting" and api.sent == []


def test_return_for_a_tracker_that_is_not_paid_stays_pending(api):
    _start(api)
    assert _return(api, "track_0001")["status"] == ["pending"] and api.mine.payment_status == "awaiting"


def test_failed_tracker_is_still_rejected_through_the_return(api):
    _start(api)
    api.gw.trackers["track_0001"]["state"] = "TRACKER_CANCELLED"
    assert _return(api, "track_0001")["status"] == ["failed"] and api.mine.payment_status == "rejected"
    assert api.gw.violations == []


def test_webhook_still_needs_a_valid_signature_and_holds_no_lock(api, monkeypatch):
    monkeypatch.setattr(api.settings, "SAFEPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    _start(api)
    _complete(api.gw, "track_0001")
    data = {"tracker": "track_0001"}
    bad = api.client.post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": "00"})
    assert bad.status_code == 401 and api.mine.payment_status == "awaiting"
    payload = json.dumps(data, separators=(",", ":")).encode()
    sig = hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha512).hexdigest()
    ok = api.client.post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": sig})
    assert ok.status_code == 200 and api.mine.payment_status == "paid"
    assert api.gw.violations == []


def test_the_return_never_needs_a_phone(api):
    """Safepay's redirect has no phone; it is authenticated by its signature."""
    _start(api)
    _complete(api.gw, "track_0001")
    assert _return(api, "track_0001")["status"] == ["success"]
