"""REAL PostgreSQL integration tests for the Safepay order lifecycle (finding S-8, and the S-7 index)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.api import admin as admin_api
from app.api import orders as orders_api
from app.api import payments as payments_api
from app.config import get_settings
from app.db import seed
from app.db.models import Coupon, Order, Product, ProductDiscount
from app.db.session import Base, get_db
from app.main import app
from app.security import coupon_access, order_access
from app.security.admin_auth import require_admin
from app.services import order_expiry

KEY, SECRET, WEBHOOK_SECRET = "sec_test-key", "test-secret-not-real", "test-webhook-secret"
PHONE = "03001234567"
REFUND = payments_api.REFUND_REQUIRED


# ── A private schema in the real database ──────────────────────────────────

def _connect():
    if os.environ.get("ROOMFIT_SKIP_PG_TESTS"):
        return None, "ROOMFIT_SKIP_PG_TESTS is set"
    url = get_settings().DATABASE_URL
    if not url.startswith("postgresql"):
        return None, "DATABASE_URL is not PostgreSQL"
    try:
        base = create_engine(url, connect_args={"connect_timeout": 3})
        with base.connect() as c:
            c.execute(text("select 1"))
        return base, ""
    except Exception as exc:
        return None, f"PostgreSQL not reachable ({type(exc).__name__})"


@pytest.fixture(scope="module")
def pg():
    base, why = _connect()
    if base is None:
        pytest.skip(why)
    schema = "it_s8_" + secrets.token_hex(4)
    try:
        with base.begin() as c:
            c.execute(text(f'CREATE SCHEMA "{schema}"'))
    except Exception as exc:
        base.dispose()
        pytest.skip(f"cannot create a test schema ({type(exc).__name__})")
    eng = create_engine(get_settings().DATABASE_URL, pool_size=30, max_overflow=30,
                        connect_args={"connect_timeout": 3,
                                      # A test can fail or stall, never hang the suite: a lock wait gives up after 20 s and
                                      # a session left idle inside a transaction is ended by the server after 60 s.
                                      "options": f"-csearch_path={schema} -clock_timeout=20000 "
                                                 f"-cidle_in_transaction_session_timeout=60000"})
    try:
        Base.metadata.create_all(eng, tables=[Product.__table__, Order.__table__, Coupon.__table__, ProductDiscount.__table__])
        with eng.connect() as c:
            # The guard that makes this safe: the tables we use live in the private schema, nowhere else.
            assert c.execute(text("select current_schema()")).scalar() == schema
            for table in ("orders", "products"):
                resolved = c.execute(text(
                    "select n.nspname from pg_class k join pg_namespace n on n.oid = k.relnamespace "
                    "where k.oid = to_regclass(:t)"), {"t": table}).scalar()
                assert resolved == schema, (table, resolved)
        probe = create_engine(get_settings().DATABASE_URL, pool_size=5, connect_args={"connect_timeout": 3})

        @event.listens_for(eng, "checkout")
        def remember_backend(dbapi_connection, record, proxy):
            _THREAD_PID.pid = dbapi_connection.info.backend_pid

        yield SimpleNamespace(eng=eng, schema=schema, probe=probe)
    finally:
        probe.dispose()
        eng.dispose()
        with base.begin() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base.dispose()


#: Which PostgreSQL backend the current thread last checked a connection out as.
_THREAD_PID = threading.local()


class Gateway:
    """Safepay in memory."""

    def __init__(self, eng, probe):
        self.eng, self.probe, self.trackers, self.order_of = eng, probe, {}, {}
        self.violations, self.calls, self.mu = [], [], threading.Lock()
        self.unpaid_for_threads_named = None      # threads whose name starts with this see trackers as unpaid
        self.down = False

    def new(self, order_id, amount=19000.0):
        token = "track_" + secrets.token_hex(8)
        with self.mu:
            self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR", "amount": amount,
                                    "state": "TRACKER_STARTED"}
            self.order_of[token] = order_id
        return token

    def pay(self, token):
        t = self.trackers[token]
        t["state"] = "TRACKER_ENDED"
        t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"], "reference": "1",
                            "signature": hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()}

    def _check_unlocked(self, order_id):
        pid = getattr(_THREAD_PID, "pid", None)
        if pid is None:
            return
        with self.probe.connect() as c:
            held = c.execute(text("SELECT count(*) FROM pg_locks WHERE pid = :p AND locktype = 'transactionid' "
                                  "AND granted"), {"p": pid}).scalar()
        if held:
            self.violations.append(order_id)       # this request is holding row locks during a Safepay call

    def fetch(self, token):
        self.calls.append("fetch")
        self._check_unlocked(self.order_of.get(token))
        if self.down:
            raise payments_api.GatewayError("ConnectTimeout")
        snapshot = dict(self.trackers[token])
        if self.unpaid_for_threads_named and threading.current_thread().name.startswith(self.unpaid_for_threads_named):
            snapshot.update(state="TRACKER_STARTED")
            snapshot.pop("transaction", None)
        return snapshot

    def create(self, amount_rupees):
        self.calls.append("init")
        return {"token": self.new(None, amount_rupees)}


@pytest.fixture
def world(pg, monkeypatch):
    eng = pg.eng
    with eng.begin() as c:
        c.execute(text("TRUNCATE orders, products, coupons, product_discounts RESTART IDENTITY"))
    s = get_settings()
    for k, v in {"SAFEPAY_API_KEY": KEY, "SAFEPAY_SECRET_KEY": SECRET, "SAFEPAY_WEBHOOK_SECRET": WEBHOOK_SECRET,
                 "SAFEPAY_ENVIRONMENT": "sandbox", "FRONTEND_URL": "http://front", "ORDER_EXPIRY_MINUTES": 30,
                 "SAFEPAY_RETURN_URL": "http://back/api/payment/safepay/return",
                 "SAFEPAY_CANCEL_URL": "http://back/api/payment/safepay/cancel"}.items():
        monkeypatch.setattr(s, k, v)
    gw = Gateway(eng, pg.probe)
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    monkeypatch.setattr(payments_api, "create_tracker", gw.create)
    payment_mails, status_mails, order_mails = [], [], []
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: payment_mails.append(o.id))
    monkeypatch.setattr(admin_api, "send_status_update", lambda o: status_mails.append(o.id))
    monkeypatch.setattr(orders_api, "send_order_confirmation", lambda o: order_mails.append(o.id) or True)
    order_access.reset()
    coupon_access.reset()

    def override_db():
        session = Session(bind=eng)
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[require_admin] = lambda: None

    def product(stock, name="Oak Sofa"):
        with Session(eng) as s_:
            p = Product(name=name, category="Living Room", subcategory="sofas", price=9500.0, image_url="x.jpg", stock=stock)
            s_.add(p)
            s_.commit()
            return p.id

    def order(product_id, *, qty=1, age_min=45, method="safepay", pay="awaiting", status="pending",
              tracker=True, phone=PHONE, ref=None):
        """An order that already holds ``qty`` units (the caller sets the product's stock net of them)."""
        with Session(eng) as s_:
            o = Order(customer_name="Ayesha Khan", customer_email="a@example.com", customer_phone=phone,
                      shipping_address="House 1, Lahore", payment_method=method, payment_status=pay,
                      items=[{"product_id": product_id, "name": "Oak Sofa", "price": 9500.0, "quantity": qty}],
                      total_amount=9500.0 * qty, status=status,
                      created_at=datetime.now(timezone.utc) - timedelta(minutes=age_min))
            s_.add(o)
            s_.commit()
            oid = o.id
        if tracker and method == "safepay":
            token = ref or gw.new(oid, 9500.0 * qty)
            with Session(eng) as s_:
                s_.get(Order, oid).payment_reference = token
                s_.commit()
            return oid, token
        return oid, None

    def snapshot(oid, pid):
        with Session(eng) as s_:
            o, p = s_.get(Order, oid), s_.get(Product, pid)
            return SimpleNamespace(status=o.status, pay=o.payment_status, ref=o.payment_reference, stock=p.stock)

    yield SimpleNamespace(eng=eng, gw=gw, product=product, order=order, snapshot=snapshot, s=s,
                          payment_mails=payment_mails, status_mails=status_mails, order_mails=order_mails)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(require_admin, None)
    order_access.reset()


def _fingerprint(eng):
    with eng.connect() as c:                         # closed afterwards: an open one would sit holding table locks
        return tuple(c.execute(text("select count(*), md5(string_agg(id::text||payment_reference, ',' order by id)) "
                                    "from orders")).one())


def _expire(eng, order_id):
    """expire_order in its own session, closed afterwards (an open one would sit holding table locks)."""
    with Session(bind=eng) as session:
        return payments_api.expire_order(session, order_id)


def _return(token):
    sig = hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()
    r = TestClient(app).post("/api/payment/safepay/return", data={"tracker": token, "sig": sig},
                             follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlparse(r.headers["location"]).query)["status"][0]


def _webhook(data):
    payload = json.dumps(data, separators=(",", ":")).encode()
    sig = hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha512).hexdigest()
    return TestClient(app).post("/api/payment/safepay/webhook", json={"data": data}, headers={"X-SFPY-SIGNATURE": sig})


def _cancel(oid):
    return TestClient(app).patch(f"/api/admin/orders/{oid}", json={"status": "cancelled"})


def _together(jobs):
    """Run callables at the same moment, each in its own thread (named by its key); return their results."""
    barrier = threading.Barrier(len(jobs))
    out, errors = {}, []

    def run(name, fn):
        threading.current_thread().name = name
        barrier.wait(timeout=20)
        try:
            out[name] = fn()
        except Exception as exc:                          # a deadlock or any server error shows up here
            errors.append((name, repr(exc)))
    threads = [threading.Thread(target=run, args=(n, f)) for n, f in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors, errors
    return out


def test_the_lock_probe_really_detects_a_lock_held_during_a_safepay_call(world):
    """The probe behind every "no lock held" assertion must be able to fail."""
    pid = world.product(5)
    oid, token = world.order(pid)
    with Session(world.eng) as session:
        payments_api.lock_order(session, oid)                    # a request that keeps its row lock...
        world.gw.fetch(token)                                    # ...while it asks Safepay
        session.rollback()
    assert world.gw.violations == [oid]
    world.gw.violations.clear()
    world.gw.fetch(token)                                        # and with nothing held it stays quiet
    assert world.gw.violations == []


# ── S-7: the database keeps one payment to one order ───────────────────────

def test_the_database_refuses_one_safepay_payment_on_two_orders(world):
    pid = world.product(10)
    _, token = world.order(pid)
    with pytest.raises(IntegrityError):
        world.order(pid, ref=token)                               # same tracker, second Safepay order


def test_the_rule_is_only_for_safepay_payments_that_exist(world):
    pid = world.product(10)
    world.order(pid, tracker=False)
    world.order(pid, tracker=False)                               # no payment yet: many allowed
    with Session(world.eng) as s:                                  # legacy methods keep their old freedom
        for _ in range(2):
            s.add(Order(customer_name="x", customer_email="x@x.com", customer_phone=PHONE, items=[],
                        total_amount=1.0, payment_method="nayapay", payment_reference="SAMEREF1234",
                        payment_status="awaiting", status="pending"))
        s.commit()
    assert True


def test_adding_the_index_to_an_existing_database_never_touches_rows_and_skips_on_duplicates(world):
    pid = world.product(10)
    a, token = world.order(pid)
    with world.eng.begin() as c:
        c.execute(text("DROP INDEX uq_orders_safepay_reference"))
        b = c.execute(text("INSERT INTO orders (customer_name, customer_email, customer_phone, payment_method, "
                           "payment_status, payment_reference, items, total_amount, status) VALUES "
                           "('d','d@d.com','03001234567','safepay','awaiting', :r, '[]', 1, 'pending') RETURNING id"),
                      {"r": token}).scalar()
    before = _fingerprint(world.eng)
    assert seed.ensure_order_indexes(world.eng) == "skipped"                # duplicates: leave everything alone
    after = _fingerprint(world.eng)
    assert before == after
    with world.eng.begin() as c:
        c.execute(text("UPDATE orders SET payment_reference = 'track_resolved_by_hand' WHERE id = :i"), {"i": b})
    assert seed.ensure_order_indexes(world.eng) == "created"
    assert seed.ensure_order_indexes(world.eng) == "exists"
    assert a != b


# ── S-8: overselling and deadlocks ─────────────────────────────────────────

def _place(pid, qty=1):
    return TestClient(app).post("/api/orders", json={
        "customer_name": "Test Buyer", "customer_email": "b@example.com", "customer_phone": PHONE,
        "shipping_address": "House 1, Street 2, Lahore", "payment_method": "cod",
        "items": [{"product_id": p, "quantity": qty} for p in (pid if isinstance(pid, list) else [pid])]})


def test_concurrent_orders_for_the_last_units_cannot_oversell(world):
    pid = world.product(3)
    results = _together([(f"buyer-{i}", lambda: _place(pid).status_code) for i in range(12)])
    codes = sorted(results.values())
    assert codes.count(200) == 3 and codes.count(409) == 9, codes
    with Session(world.eng) as s:
        assert s.get(Product, pid).stock == 0
        assert s.query(Order).count() == 3


def test_orders_listing_the_same_products_in_opposite_order_do_not_deadlock(world):
    a, b = world.product(500, "A"), world.product(500, "B")
    jobs = [(f"fwd-{i}", lambda: [_place([a, b]).status_code for _ in range(6)]) for i in range(4)]
    jobs += [(f"rev-{i}", lambda: [_place([b, a]).status_code for _ in range(6)]) for i in range(4)]
    results = _together(jobs)
    assert all(code == 200 for codes in results.values() for code in codes)
    with Session(world.eng) as s:
        assert s.get(Product, a).stock == 500 - 48 and s.get(Product, b).stock == 500 - 48


# ── S-8: payment callbacks ─────────────────────────────────────────────────

def test_concurrent_returns_for_one_order_settle_it_exactly_once(world):
    pid = world.product(5)
    oid, token = world.order(pid)
    world.gw.pay(token)
    results = _together([(f"ret-{i}", lambda: _return(token)) for i in range(10)])
    assert set(results.values()) == {"success"}
    snap = world.snapshot(oid, pid)
    assert (snap.status, snap.pay, snap.stock) == ("pending", "paid", 5)
    assert world.payment_mails == [oid]                             # one e-mail, not ten
    assert world.gw.violations == []


def test_duplicate_webhook_deliveries_are_idempotent_under_concurrency(world):
    pid = world.product(5)
    oid, token = world.order(pid)
    world.gw.pay(token)
    results = _together([(f"hook-{i}", lambda: _webhook({"tracker": token}).json()["result"]) for i in range(10)])
    assert set(results.values()) == {"success"}
    assert world.snapshot(oid, pid).pay == "paid" and world.payment_mails == [oid]
    assert world.gw.violations == []


def test_a_return_and_a_webhook_together_settle_once(world):
    pid = world.product(5)
    oid, token = world.order(pid)
    world.gw.pay(token)
    _together([("ret", lambda: _return(token)), ("hook", lambda: _webhook({"tracker": token}).status_code)])
    assert world.snapshot(oid, pid).pay == "paid" and world.payment_mails == [oid]


# ── S-8: cancellation, expiry and payment racing each other ────────────────

@pytest.mark.parametrize("round_", range(12))
def test_cancellation_racing_a_confirmed_payment_always_ends_flagged_with_stock_released_once(world, round_):
    pid = world.product(5)                          # 5 on the shelf after this order's unit was taken
    oid, token = world.order(pid, age_min=5)
    world.gw.pay(token)
    _together([("cancel", lambda: _cancel(oid).status_code), ("ret", lambda: _return(token))])
    snap = world.snapshot(oid, pid)
    assert (snap.status, snap.pay) == ("cancelled", REFUND)       # in every ordering
    assert snap.stock == 6                                          # released exactly once
    assert len(world.payment_mails) <= 1 and len(world.status_mails) <= 1
    assert world.gw.violations == []


@pytest.mark.parametrize("round_", range(12))
def test_expiry_racing_a_payment_confirmation_is_consistent(world, round_):
    pid = world.product(5)
    oid, token = world.order(pid, age_min=45)
    world.gw.pay(token)                              # really paid at Safepay...
    world.gw.unpaid_for_threads_named = "expiry"     # ...but the expiry job's look-up happens before that
    _together([("expiry", lambda: _expire(world.eng, oid)),
               ("ret", lambda: _return(token))])
    snap = world.snapshot(oid, pid)
    sold = (snap.status, snap.pay, snap.stock) == ("pending", "paid", 5)               # payment won
    late = (snap.status, snap.pay, snap.stock) == ("expired", REFUND, 6)               # expiry won
    assert sold or late, (snap.status, snap.pay, snap.stock)
    assert len(world.payment_mails) == 1                                              # exactly one notification
    assert world.gw.violations == []


def test_expiry_and_cancellation_and_repeated_expiry_release_stock_once(world):
    pid = world.product(5)
    oid, _ = world.order(pid, tracker=False)
    jobs = [(f"expiry-{i}", lambda: _expire(world.eng, oid)) for i in range(4)]
    jobs += [(f"cancel-{i}", lambda: _cancel(oid).status_code) for i in range(3)]
    _together(jobs)
    snap = world.snapshot(oid, pid)
    assert snap.status in ("expired", "cancelled") and snap.stock == 6, (snap.status, snap.stock)


def test_several_workers_sweeping_together_expire_every_order_once(world):
    pid = world.product(0)
    ids = [world.order(pid, tracker=False)[0] for _ in range(20)]
    with Session(world.eng) as s:
        s.get(Product, pid).stock = 0                                    # all 20 units are held by the orders
        s.commit()

    def sweep():
        with Session(world.eng) as s:
            return order_expiry.expire_due_orders(s)
    results = _together([(f"worker-{i}", sweep) for i in range(4)])
    assert sum(r["expired"] for r in results.values()) == 20
    with Session(world.eng) as s:
        assert s.get(Product, pid).stock == 20
        assert {o.status for o in s.query(Order).all()} == {"expired"}
    assert sum(sum(r.values()) for r in results.values()) >= 20


def test_a_late_payment_on_an_expired_order_is_flagged_and_stock_is_not_touched(world):
    pid = world.product(5)
    oid, token = world.order(pid)
    with Session(world.eng) as s:
        assert payments_api.expire_order(s, oid) == "expired"
    assert world.snapshot(oid, pid).stock == 6
    world.gw.pay(token)
    assert _return(token) == "refund" and _return(token) == "refund"
    snap = world.snapshot(oid, pid)
    assert (snap.status, snap.pay, snap.stock) == ("expired", REFUND, 6)
    assert world.payment_mails == [oid]


# ── S-8: failures ──────────────────────────────────────────────────────────

def test_a_database_failure_midway_rolls_everything_back(world):
    pid = world.product(5)
    oid, _ = world.order(pid, tracker=False)

    class Failing(Session):
        def commit(self):                            # the commit that would make expiry final fails
            raise DBAPIError("COMMIT", {}, Exception("connection lost"))
    session = Failing(bind=world.eng)
    with pytest.raises(DBAPIError):
        payments_api.expire_order(session, oid)
    session.close()
    snap = world.snapshot(oid, pid)
    assert (snap.status, snap.stock) == ("pending", 5)               # nothing half-done: no status, no stock
    with Session(world.eng) as s:                                     # and the order can still be expired later
        assert payments_api.expire_order(s, oid) == "expired"
    assert world.snapshot(oid, pid).stock == 6


def test_safepay_down_changes_nothing_and_holds_no_lock(world):
    pid = world.product(5)
    oid, token = world.order(pid, age_min=45)
    world.gw.down = True
    with Session(world.eng) as s:
        assert payments_api.expire_order(s, oid) == "unchecked"
    assert _return(token) == "pending"
    assert _cancel(oid).status_code == 502
    snap = world.snapshot(oid, pid)
    assert (snap.status, snap.pay, snap.stock) == ("pending", "awaiting", 5)
    assert world.gw.violations == []
    world.gw.down = False                                              # and it recovers
    with Session(world.eng) as s:
        assert payments_api.expire_order(s, oid) == "expired"


def test_no_row_lock_is_held_while_safepay_is_called_anywhere(world):
    pid = world.product(20)
    oid, token = world.order(pid, age_min=5)
    client = TestClient(app)
    assert client.post(f"/api/payment/safepay/{oid}/start", json={"phone": PHONE}).status_code == 200      # reuse look-up
    assert client.post(f"/api/payment/safepay/{oid}/status", json={"phone": PHONE}).status_code == 200
    _return(token)
    assert _cancel(oid).status_code == 200
    old, old_token = world.order(pid, age_min=45)
    with Session(world.eng) as s:
        payments_api.expire_order(s, old)
    assert world.gw.calls and world.gw.violations == []


# ── The whole lifecycle on the real database ───────────────────────────────

def test_order_to_paid_lifecycle(world):
    pid = world.product(4)
    client = TestClient(app)
    r = client.post("/api/orders", json={
        "customer_name": "Test Buyer", "customer_email": "b@example.com", "customer_phone": PHONE,
        "shipping_address": "House 1, Street 2, Lahore", "payment_method": "safepay", "items": [{"product_id": pid}]})
    assert r.status_code == 200
    oid = r.json()["id"]
    started = client.post(f"/api/payment/safepay/{oid}/start", json={"phone": PHONE})
    assert started.status_code == 200
    token = parse_qs(urlparse(started.json()["checkout_url"]).query)["beacon"][0]
    assert client.post(f"/api/payment/safepay/{oid}/status", json={"phone": PHONE}).json()["status"] == "pending"
    world.gw.pay(token)
    assert _return(token) == "success"
    body = client.post(f"/api/payment/safepay/{oid}/status", json={"phone": PHONE}).json()
    assert (body["status"], body["payment_status"], body["order_status"]) == ("paid", "paid", "pending")
    assert world.snapshot(oid, pid).stock == 3


# ── UC-14: receipts on the real database ───────────────────────────────────

def _place_order(client, items, method="cod", phone=PHONE):
    r = client.post("/api/orders", json={
        "customer_name": "Test Buyer", "customer_email": "b@example.com", "customer_phone": phone,
        "shipping_address": "House 1, Street 2, Lahore", "payment_method": method, "items": items})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _receipt(client, oid, phone=PHONE):
    return client.post(f"/api/orders/{oid}/receipt", json={"phone": phone})


def test_cod_receipt_is_stored_with_the_order_and_keeps_historical_prices(world):
    a, b = world.product(10, "Oak Sofa"), world.product(10, "Side Lamp")
    client = TestClient(app)
    oid = _place_order(client, [{"product_id": a, "quantity": 2}, {"product_id": b, "quantity": 3}])
    first = _receipt(client, oid)
    assert first.status_code == 200
    r = first.json()
    assert r["receipt_number"] == f"RF-{oid:06d}"
    assert [(i["name"], i["quantity"], i["unit_price"], i["line_total"]) for i in r["items"]] == [
        ("Oak Sofa", 2, 9500.0, 19000.0), ("Side Lamp", 3, 9500.0, 28500.0)]
    assert (r["subtotal"], r["total"], r["adjustments"]) == (47500.0, 47500.0, 0.0)
    assert (r["payment"]["key"], r["payment"]["is_paid"], r["title"]) == ("cod_due", False, "Order receipt")
    assert r["order_date"]

    # The shop changes the product afterwards: the receipt must not move.
    with Session(world.eng) as s:
        for pid in (a, b):
            p = s.get(Product, pid)
            p.price, p.name = 99999.0, "Renamed"
        s.commit()
    again = _receipt(TestClient(app), oid).json()
    assert again == r


def test_safepay_receipt_follows_the_real_payment_state(world):
    pid = world.product(10)
    client = TestClient(app)
    oid = _place_order(client, [{"product_id": pid}], method="safepay")
    assert _receipt(client, oid).json()["payment"]["key"] == "awaiting"

    started = client.post(f"/api/payment/safepay/{oid}/start", json={"phone": PHONE})
    token = parse_qs(urlparse(started.json()["checkout_url"]).query)["beacon"][0]
    pending = _receipt(client, oid).json()
    assert (pending["payment"]["is_paid"], pending["title"]) == (False, "Order summary")

    world.gw.pay(token)
    assert _return(token) == "success"
    paid = _receipt(client, oid)
    assert paid.json()["payment"]["key"] == "paid" and paid.json()["title"] == "Payment receipt"
    assert token not in paid.text and "payment_reference" not in paid.text

    assert _cancel(oid).status_code == 200                   # cancelling a paid order
    after = _receipt(client, oid).json()
    assert (after["payment"]["key"], after["payment"]["is_paid"], after["title"]) == ("refund_pending", False, "Order summary")


def test_unpaid_expired_and_failed_safepay_orders_are_never_shown_as_paid(world):
    pid = world.product(5)
    client = TestClient(app)
    old, _t = world.order(pid, age_min=45)
    with Session(world.eng) as s:
        payments_api.expire_order(s, old)
    assert _receipt(client, old).json()["payment"]["key"] == "not_paid_closed"
    rejected, _t = world.order(pid, age_min=1, pay="rejected")
    assert _receipt(client, rejected).json()["payment"]["key"] == "failed"


def test_receipts_are_private_to_the_phone_that_placed_the_order(world):
    pid = world.product(5)
    client = TestClient(app)
    mine = _place_order(client, [{"product_id": pid}])
    theirs = _place_order(client, [{"product_id": pid}], phone="03337654321")
    wrong, absent = _receipt(client, mine, "03337654321"), _receipt(client, 99999)
    assert wrong.status_code == absent.status_code == 404 and wrong.json() == absent.json()
    assert "Test Buyer" not in wrong.text
    assert _receipt(client, theirs, "03337654321").status_code == 200      # each phone opens only its own
    assert _receipt(client, theirs, PHONE).status_code == 404


# ── UC-12: coupons on the real database ────────────────────────────────────

from decimal import Decimal   # noqa: E402


def _coupon(eng, code="SAVE10", kind="percent", value="10", active=True):
    with Session(eng) as s_:
        s_.add(Coupon(code=code, discount_type=kind, value=Decimal(value), is_active=active))
        s_.commit()


def _order_row(eng, oid):
    with Session(eng) as s_:
        o = s_.get(Order, oid)
        return SimpleNamespace(total=o.total_amount, code=o.discount_code, discount=o.discount_amount, status=o.status,
                               pay=o.payment_status)


def _place_with(client, pid, code=None, method="cod", qty=2):
    body = {"customer_name": "Test Buyer", "customer_email": "b@example.com", "customer_phone": PHONE,
            "shipping_address": "House 1, Street 2, Lahore", "payment_method": method,
            "items": [{"product_id": pid, "quantity": qty}]}
    if code is not None:
        body["discount_code"] = code
    return client.post("/api/orders", json=body)


def test_coupon_table_rules_are_enforced_by_the_database_itself(world):
    from sqlalchemy.exc import DataError, IntegrityError
    IE = (IntegrityError, DataError)          # too long is refused by the column type, the rest by CHECK/UNIQUE
    _coupon(world.eng, "GOOD-1")
    for code, kind, value in [("lower", "percent", "10"), ("AB", "percent", "10"), ("A" * 33, "fixed", "5"),
                              ("BAD CODE", "fixed", "5"), ("PCT150", "percent", "150"), ("ZERO", "fixed", "0"),
                              ("NEG", "fixed", "-5"), ("ODD", "bogus", "5"), ("GOOD-1", "fixed", "5")]:
        with pytest.raises(IE):
            _coupon(world.eng, code, kind, value)


def _discount(eng, pid, value="10", kind="percent"):
    with Session(eng) as s_:
        s_.add(ProductDiscount(product_id=pid, discount_type=kind, value=Decimal(value)))
        s_.commit()


def test_a_discounted_order_stores_the_payable_price_and_no_coupon(world):
    pid = world.product(10)                              # price 9,500
    _discount(world.eng, pid)
    r = _place_with(TestClient(app), pid, qty=2)
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    row = _order_row(world.eng, oid)
    assert (row.total, row.code, row.discount) == (17100.0, None, None)
    assert r.json()["items"][0]["price"] == 8550.0 and r.json()["items"][0]["original_price"] == 9500.0
    assert world.snapshot(oid, pid).stock == 8


def test_an_order_without_a_coupon_stores_nulls_and_the_full_total(world):
    pid = world.product(10)
    oid = _place_with(TestClient(app), pid, None).json()["id"]
    row = _order_row(world.eng, oid)
    assert (row.total, row.code, row.discount) == (19000.0, None, None)
    receipt = TestClient(app).post(f"/api/orders/{oid}/receipt", json={"phone": PHONE}).json()
    assert receipt["discount"] is None and receipt["total"] == 19000.0 and receipt["adjustments"] == 0.0


def test_a_coupon_code_places_no_order_and_takes_no_stock(world):
    pid = world.product(10)
    _coupon(world.eng, "SAVE10", "percent", "10")         # even a code that used to work
    r = _place_with(TestClient(app), pid, "SAVE10")
    assert r.status_code == 400 and r.json() == {"detail": orders_api.COUPONS_CLOSED}
    with Session(world.eng) as s_:
        assert s_.query(Order).count() == 0 and s_.get(Product, pid).stock == 10


def test_a_past_coupon_order_keeps_its_code_and_discount(world):
    pid = world.product(5)
    with Session(world.eng) as s_:
        o = Order(customer_name="Ayesha Khan", customer_email="a@example.com", customer_phone=PHONE,
                  shipping_address="House 1, Lahore", payment_method="cod", payment_status="cod",
                  items=[{"product_id": pid, "name": "Oak Sofa", "price": 9500.0, "quantity": 2}],
                  total_amount=17100.0, status="pending", discount_code="SAVE10", discount_amount=Decimal("1900.00"))
        s_.add(o)
        s_.commit()
        oid = o.id
    receipt = TestClient(app).post(f"/api/orders/{oid}/receipt", json={"phone": PHONE}).json()
    assert (receipt["subtotal"], receipt["discount"], receipt["total"]) == (
        19000.0, {"code": "SAVE10", "amount": 1900.0}, 17100.0)


def test_safepay_receives_and_verifies_the_discounted_amount(world):
    pid = world.product(10)
    _discount(world.eng, pid)
    client = TestClient(app)
    oid = _place_with(client, pid, method="safepay", qty=2).json()["id"]
    started = client.post(f"/api/payment/safepay/{oid}/start", json={"phone": PHONE})
    assert started.status_code == 200 and started.json()["total_amount"] == 17100.0
    token = parse_qs(urlparse(started.json()["checkout_url"]).query)["beacon"][0]
    assert world.gw.trackers[token]["amount"] == 17100.0                  # what Safepay was asked to charge
    world.gw.pay(token)
    assert _return(token) == "success"
    assert _order_row(world.eng, oid).pay == "paid"
    receipt = client.post(f"/api/orders/{oid}/receipt", json={"phone": PHONE}).json()
    assert (receipt["subtotal"], receipt["discount"], receipt["total"], receipt["title"]) == (
        17100.0, None, 17100.0, "Payment receipt")
    assert client.get("/api/orders/track", params={"order_id": oid, "phone": PHONE}).json()["total_amount"] == 17100.0


def test_a_payment_for_the_full_price_does_not_settle_a_discounted_order(world):
    pid = world.product(10)
    _discount(world.eng, pid)
    client = TestClient(app)
    oid = _place_with(client, pid, method="safepay", qty=2).json()["id"]
    token = parse_qs(urlparse(client.post(f"/api/payment/safepay/{oid}/start", json={"phone": PHONE}).json()["checkout_url"]).query)["beacon"][0]
    world.gw.trackers[token]["amount"] = 19000.0                         # the customer paid the undiscounted price
    world.gw.pay(token)
    assert _return(token) != "success"
    assert _order_row(world.eng, oid).pay != "paid"


def test_cancelling_a_paid_discounted_order_flags_a_refund_of_the_amount_paid(world):
    pid = world.product(10)
    _discount(world.eng, pid)
    client = TestClient(app)
    oid = _place_with(client, pid, method="safepay", qty=2).json()["id"]
    token = parse_qs(urlparse(client.post(f"/api/payment/safepay/{oid}/start", json={"phone": PHONE}).json()["checkout_url"]).query)["beacon"][0]
    world.gw.pay(token)
    _return(token)
    assert _cancel(oid).status_code == 200
    assert _order_row(world.eng, oid).pay == REFUND
    r = client.post(f"/api/orders/{oid}/receipt", json={"phone": PHONE}).json()
    assert (r["payment"]["key"], r["refund_due"], r["total"]) == ("refund_pending", 17100.0, 17100.0)


def test_admin_revenue_counts_the_discounted_totals_only(world):
    pid, full = world.product(20), world.product(20, name="Teak Desk")
    _discount(world.eng, pid)
    client = TestClient(app)
    _place_with(client, pid, qty=2)                       # 17,100
    _place_with(client, full, qty=1)                      # 9,500
    cancelled = _place_with(client, pid, qty=1).json()["id"]
    assert _cancel(cancelled).status_code == 200          # excluded as before
    assert client.get("/api/admin/stats").json()["revenue"] == 26600.0


def test_orders_that_existed_before_coupons_are_untouched(world):
    pid = world.product(5)
    old, _ = world.order(pid, method="cod", pay="cod", tracker=False)
    row = _order_row(world.eng, old)
    assert (row.code, row.discount, row.total) == (None, None, 9500.0)
    assert TestClient(app).post(f"/api/orders/{old}/receipt", json={"phone": PHONE}).json()["total"] == 9500.0
    assert TestClient(app).get("/api/admin/orders").status_code == 200


def test_ensure_order_columns_adds_the_new_columns_without_touching_rows(pg):
    """The startup helper on an orders table created before UC-12 (no discount columns)."""
    schema = "it_s8_" + secrets.token_hex(4)
    base = create_engine(get_settings().DATABASE_URL)
    with base.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
    eng = create_engine(get_settings().DATABASE_URL, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with eng.begin() as c:
            c.execute(text("CREATE TABLE orders (id serial primary key, customer_name varchar(200) not null, "
                           "customer_email varchar(200) not null, customer_phone varchar(50) not null, "
                           "payment_method varchar(50) not null, payment_status varchar(20) not null default 'cod', "
                           "payment_reference varchar(60), shipping_address text, items jsonb not null, "
                           "total_amount double precision not null, status varchar(30) not null default 'pending', "
                           "created_at timestamptz)"))
            c.execute(text("INSERT INTO orders (customer_name, customer_email, customer_phone, payment_method, items, total_amount) "
                           "VALUES ('A', 'a@x.com', '03001234567', 'cod', '[]', 12345.5)"))
        from sqlalchemy import inspect
        names = {c["name"] for c in inspect(eng).get_columns("orders")}
        assert "discount_code" not in names
        monkey_engine = seed.engine
        seed.engine = eng
        try:
            seed.ensure_order_columns()
            seed.ensure_order_columns()                   # idempotent
        finally:
            seed.engine = monkey_engine
        assert {"discount_code", "discount_amount"} <= {c["name"] for c in inspect(eng).get_columns("orders")}
        with eng.connect() as c:
            assert c.execute(text("select total_amount, discount_code, discount_amount from orders")).one() == (12345.5, None, None)
    finally:
        eng.dispose()
        with base.begin() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base.dispose()


# ── CLIP cache: the real catalogue, seeded into the isolated schema ────────

def test_the_real_catalogue_seeded_into_an_isolated_schema_builds_a_complete_cache(pg, tmp_path, monkeypatch):
    """Real product rows (from the manifests) and real thumbnails, real PostgreSQL schema, fake embedder, temp cache."""
    import numpy as np
    from app.services import recommendation_service as rs
    rows, missing = seed.build_products(seed.load_manifest())
    assert not missing and len(rows) == 293
    with pg.eng.begin() as c:
        c.execute(text("TRUNCATE products, orders, coupons, product_discounts RESTART IDENTITY"))
    with Session(pg.eng) as s_:
        s_.bulk_insert_mappings(Product, rows)
        s_.commit()

    class Embedder:
        def embed_images(self, images, batch_size=32):
            v = np.random.default_rng(0).normal(size=(len(images), rs.EMBEDDING_DIM)).astype(np.float32)
            return v / np.linalg.norm(v, axis=1, keepdims=True)

    monkeypatch.setattr(rs, "SessionLocal", lambda: Session(pg.eng))
    cache = tmp_path / "clip_cache.npz"
    service = rs.RecommendationService(Embedder(), cache_path=cache)
    service.ensure_catalog_embeddings()

    with Session(pg.eng) as s_:
        live = {(p.id, p.image_url) for p in s_.query(Product).all()}
    summary = rs.read_cache_summary(cache)
    assert summary["count"] == 293 and summary["ids"] == {i for i, _ in live}
    assert summary["fingerprint"] == rs.catalogue_fingerprint(live)
    data = np.load(cache)
    assert data["embeddings"].shape == (293, 512) and rs.validate_embeddings(
        data["product_ids"], data["embeddings"], data["colours"], data["lumas"]) is None
    # A second start reads it back instead of rebuilding.
    again = rs.RecommendationService(Embedder(), cache_path=cache)
    again.ensure_catalog_embeddings()
    assert again._embeddings.shape == (293, 512)
    assert rs._CACHE_PATH != cache and cache.parent == tmp_path        # the project's cache was not involved
