"""S-7: payment references, refund states, and payment secrets in logs."""

from __future__ import annotations

import hashlib
import hmac
import io
import logging
import pathlib
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex

from app.api import payments as payments_api
from app.config import get_settings
from app.core import log_redaction
from app.core.log_redaction import RedactingFilter, redact
from app.db.models import Order
from app.db.session import get_db
from app.main import app
from app.security import order_access
from app.security.admin_auth import require_admin
from app.services import mailer, safepay

KEY, SECRET = "sec_test-key-ABC123", "test-secret-not-real"
PHONE = "03001234567"
TOKEN = "track_SECRETTOKEN00000001"
SIG64 = "a1" * 32
SIG128 = "b2" * 64
REFUND = payments_api.REFUND_REQUIRED
ROOT = pathlib.Path(__file__).resolve().parents[2]


# ── Redaction ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, secret", [
    (f"GET /api/payment/safepay/return?tracker={TOKEN}&sig={SIG64}&order=7", TOKEN),
    (f"GET /api/payment/safepay/return?tracker={TOKEN}&sig={SIG64}&order=7", SIG64),
    (f'HTTP Request: GET https://sandbox.api.getsafepay.com/order/v1/{TOKEN} "HTTP/1.1 200 OK"', TOKEN),
    (f"client={KEY}", KEY),
    (f"using key {KEY} for init", KEY),
    (f"X-SFPY-SIGNATURE: {SIG128}", SIG128),
    (f"headers={{'x-sfpy-signature': '{SIG128}'}}", SIG128),
    (f"beacon={TOKEN}&env=sandbox", TOKEN),
    ("transaction trans_9f8e7d6c5b4a was seen", "trans_9f8e7d6c5b4a"),
    (f"hmac {SIG128} computed", SIG128),
])
def test_credentials_are_redacted(text, secret):
    out = redact(text)
    assert secret not in out and "***" in out


def test_useful_context_survives_redaction():
    out = redact(f"Safepay: order #42 tracker {safepay.mask_ref(TOKEN)} state TRACKER_ENDED Rs.19000.00")
    assert "#42" in out and "TRACKER_ENDED" in out and "Rs.19000.00" in out and "track_...0001" in out
    assert redact("GET /api/products?q=sofa&order=7&status=success") == "GET /api/products?q=sofa&order=7&status=success"


def test_mask_ref_tells_two_trackers_apart_without_revealing_them():
    assert safepay.mask_ref(TOKEN) == "track_...0001"
    assert TOKEN not in safepay.mask_ref(TOKEN)
    assert safepay.mask_ref(None) == "-" and safepay.mask_ref("") == "-" and safepay.mask_ref("short") == "..."


def _logger_with_buffer(name):
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(logging.Formatter("%(message)s"))
    return logging.getLogger(name), handler, buffer


def test_the_filter_rewrites_records_that_use_format_arguments():
    log, handler, buffer = _logger_with_buffer("s7.test.args")
    handler.addFilter(RedactingFilter())
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        log.info("Safepay return %s with %r and sig=%s", TOKEN, {"sig": SIG64}, SIG64)
    finally:
        log.removeHandler(handler)
    assert TOKEN not in buffer.getvalue() and SIG64 not in buffer.getvalue()


def test_uvicorns_access_log_and_httpxs_request_log_are_covered_once_installed():
    root = logging.getLogger()
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(logging.Formatter("%(name)s %(message)s"))
    root.addHandler(handler)
    access, access_handler, access_buffer = _logger_with_buffer("uvicorn.access")
    access.addHandler(access_handler)
    try:
        log_redaction.install()
        log_redaction.install()                                         # twice: still one filter
        assert sum(isinstance(f, RedactingFilter) for f in handler.filters) == 1
        old_level = logging.getLogger("httpx").level
        logging.getLogger("httpx").setLevel(logging.INFO)
        logging.getLogger("httpx").info('HTTP Request: GET https://x.getsafepay.com/order/v1/%s "HTTP/1.1 200 OK"', TOKEN)
        logging.getLogger("httpx").setLevel(old_level)
        access.setLevel(logging.INFO)
        access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET",
                    f"/api/payment/safepay/return?tracker={TOKEN}&sig={SIG64}&order=7", "1.1", 303)
    finally:
        root.removeHandler(handler)
        access.removeHandler(access_handler)
    assert TOKEN not in buffer.getvalue() and SIG64 not in buffer.getvalue()
    assert TOKEN not in access_buffer.getvalue() and SIG64 not in access_buffer.getvalue()
    assert "order=7" in access_buffer.getvalue() and "303" in access_buffer.getvalue()      # the diagnostics stay


def test_the_application_installs_the_filter_when_it_configures_logging():
    from app import main
    assert "log_redaction.install()" in __import__("inspect").getsource(main._configure_logging)


def test_the_payment_code_never_logs_a_raw_tracker():
    """Static guard over every log call in the payment code: a tracker is logged only through mask_ref."""
    for name in ("app/api/payments.py", "app/api/admin.py", "app/api/orders.py"):
        text = (ROOT / "backend" / name).read_text(encoding="utf8")
        for call in re.findall(r"logger\.(?:info|warning|error|exception|debug)\((?:.|\n)*?\)\n", text):
            raw = re.search(r"\b(token|new_token|order\.payment_reference|payment_reference)\b(?!\))", call)
            if raw and "mask_ref" not in call:
                # allowed only if the identifier is not an argument of this log call
                args = call.split("%", 1)[-1]
                assert not re.search(r",\s*(token|new_token|order\.payment_reference|locked\.payment_reference)\s*[,)]", args), call


# ── Fake database for the flows below ──────────────────────────────────────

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


class Db:
    def __init__(self, orders):
        self.orders, self.fail_next_commit = orders, False

    def query(self, *_):
        return _Query(self)

    def commit(self):
        if self.fail_next_commit:
            self.fail_next_commit = False
            raise IntegrityError("INSERT", {}, Exception("duplicate key value violates uq_orders_safepay_reference"))

    def rollback(self):
        pass

    def refresh(self, _obj):
        pass


class Gateway:
    def __init__(self):
        self.trackers, self.n = {}, 0

    def create(self, amount):
        self.n += 1
        token = TOKEN if self.n == 1 else f"track_SECRETTOKEN0000000{self.n}"
        self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR", "amount": amount,
                                "state": "TRACKER_STARTED"}
        return dict(self.trackers[token])

    def fetch(self, token):
        return dict(self.trackers[token])

    def pay(self, token):
        t = self.trackers[token]
        t["state"] = "TRACKER_ENDED"
        t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"], "reference": "REF-SECRET-1",
                            "signature": hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()}


def _order(**over):
    base = dict(id=7, payment_method="safepay", payment_status="awaiting", payment_reference=None,
                status="pending", total_amount=19000.0,
                items=[{"product_id": 1, "name": "Oak Sofa", "price": 9500.0, "quantity": 2}],
                customer_name="Ayesha Khan", customer_email="a@example.com", customer_phone=PHONE,
                shipping_address="House 1, Lahore", created_at=None)
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def api(monkeypatch):
    s = get_settings()
    for k, v in {"SAFEPAY_API_KEY": KEY, "SAFEPAY_SECRET_KEY": SECRET, "SAFEPAY_WEBHOOK_SECRET": "wh-secret",
                 "SAFEPAY_ENVIRONMENT": "sandbox", "FRONTEND_URL": "http://front"}.items():
        monkeypatch.setattr(s, k, v)
    order = _order()
    db = Db([order])
    gw = Gateway()
    monkeypatch.setattr(payments_api, "create_tracker", gw.create)
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    mails = []
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: mails.append((o.id, o.payment_status)))
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: None
    yield SimpleNamespace(client=TestClient(app), db=db, gw=gw, order=order, mails=mails, settings=s)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(require_admin, None)
    order_access.reset()


def _start(api):
    return api.client.post("/api/payment/safepay/7/start", json={"phone": PHONE})


def _return(api, token=TOKEN):
    sig = hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()
    return api.client.post("/api/payment/safepay/return?order=7", data={"tracker": token, "sig": sig},
                           follow_redirects=False)


def _all_logs(caplog):
    return "\n".join(r.getMessage() for r in caplog.records)


# ── Payment references ─────────────────────────────────────────────────────

def test_the_model_declares_a_unique_partial_index_for_safepay_references():
    index = next(i for i in Order.__table__.indexes if i.name == "uq_orders_safepay_reference")
    ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
    assert index.unique and "payment_reference" in ddl
    assert "payment_method = 'safepay'" in ddl and "payment_reference IS NOT NULL" in ddl


def test_a_reference_the_database_refuses_is_never_handed_to_the_customer(api, caplog):
    caplog.set_level(logging.DEBUG)
    api.db.fail_next_commit = True                         # the unique index says this tracker is already used
    r = _start(api)
    assert r.status_code == 502 and "checkout_url" not in r.text
    assert TOKEN not in r.text and TOKEN not in _all_logs(caplog)
    assert "already attached to another order" in _all_logs(caplog)


def test_a_second_start_reuses_the_reference_and_creates_no_second_payment(api):
    _start(api)
    _start(api)
    assert api.gw.n == 1 and api.order.payment_reference == TOKEN


# ── Refund states ──────────────────────────────────────────────────────────

def _closed_refund(api, status="cancelled"):
    api.order.payment_reference, api.order.payment_status, api.order.status = TOKEN, REFUND, status
    api.gw.create(19000.0)
    api.gw.pay(TOKEN)


@pytest.mark.parametrize("status", ["cancelled", "expired"])
def test_a_refund_required_order_is_never_changed_by_the_payment_flows(api, status):
    _closed_refund(api, status)
    before = (api.order.status, api.order.payment_status, api.order.payment_reference)
    assert _start(api).status_code == 409                                              # no new payment
    assert _return(api).status_code == 303                                             # a replayed return
    assert api.client.post("/api/payment/safepay/webhook", json={"data": {"tracker": TOKEN}},
                           headers={"X-SFPY-SIGNATURE": "0" * 128}).status_code == 401
    assert payments_api.reconcile(api.db, [api.order]) == 0
    assert payments_api._settle(api.db, api.order, TOKEN, "rejected") == "refund"      # a failed result cannot overwrite it
    assert payments_api._settle(api.db, api.order, TOKEN, "paid") == "refund"          # nor a second "paid"
    assert (api.order.status, api.order.payment_status, api.order.payment_reference) == before
    assert api.mails == []


def test_the_nayapay_admin_endpoint_cannot_touch_a_safepay_refund(api):
    _closed_refund(api)
    r = api.client.patch("/api/admin/orders/7/payment", json={"payment_status": "paid"})
    assert r.status_code == 400 and api.order.payment_status == REFUND


def test_a_refund_required_order_cannot_be_confirmed_or_cancelled_again(api):
    _closed_refund(api)
    assert api.client.patch("/api/admin/orders/7", json={"status": "confirmed"}).status_code == 400
    assert api.client.patch("/api/admin/orders/7", json={"status": "cancelled"}).status_code == 400
    assert api.order.status == "cancelled" and api.order.payment_status == REFUND


def test_the_status_endpoint_says_refund_and_nothing_stronger(api):
    _closed_refund(api)
    body = api.client.post("/api/payment/safepay/7/status", json={"phone": PHONE}).json()
    assert body["status"] == "refund" and body["payment_status"] == REFUND


def test_nothing_in_the_code_or_the_customer_texts_claims_a_refund_was_made():
    """No wording may say a refund happened; the system only flags that one is needed."""
    claims = re.compile(r"(has|have|was|were|been|is|are)\s+(been\s+)?(refunded|reimbursed)|refund(ed)?\s+(has\s+been\s+)?"
                        r"(issued|processed|completed|sent|made)|we\s+(have\s+)?refunded|money\s+back", re.I)
    files = [*(ROOT / "backend" / "app").rglob("*.py"), *(ROOT / "frontend" / "assets" / "js" / "utils").glob("*.js"),
             ROOT / "frontend" / "pages" / "payment-result.html", ROOT / "frontend" / "pages" / "track-order.html",
             ROOT / "frontend" / "assets" / "js" / "pages" / "adminPage.js"]
    for path in files:
        for n, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
            if claims.search(line) and "needs to be refunded" not in line and "not been refunded" not in line \
                    and "never" not in line.lower() and not line.lstrip().startswith(("#", "//", "*", '"""')):
                pytest.fail(f"{path.name}:{n} may claim a refund was made: {line.strip()[:120]}")


def test_the_e_mails_for_a_refund_required_order_say_it_is_needed_not_done(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "is_configured", lambda: True)
    monkeypatch.setattr(mailer, "_deliver", sent.append)
    for status in ("cancelled", "expired"):
        order = _order(status=status, payment_status=REFUND, payment_reference=TOKEN)
        assert mailer.send_payment_update(order) is True
        text = sent[-1].get_body(preferencelist=("plain",)).get_content()
        assert "needs to be refunded" in text and not re.search(r"(has|have|been)\s+refunded", text)
    cancelled = _order(status="cancelled", payment_status=REFUND, payment_reference=TOKEN)
    assert mailer.send_status_update(cancelled) is True
    assert "needs to be refunded" in sent[-1].get_body(preferencelist=("plain",)).get_content()


def test_no_e_mail_contains_the_safepay_tracker(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "is_configured", lambda: True)
    monkeypatch.setattr(mailer, "_deliver", sent.append)
    for pay, status in (("paid", "pending"), (REFUND, "cancelled"), (REFUND, "expired")):
        mailer.send_payment_update(_order(payment_status=pay, status=status, payment_reference=TOKEN))
    mailer.send_status_update(_order(status="cancelled", payment_status=REFUND, payment_reference=TOKEN))
    assert sent and all(TOKEN not in m.as_string() and "SECRETTOKEN" not in m.as_string() for m in sent)


# ── Logs from the real flows ───────────────────────────────────────────────

def test_the_whole_payment_lifecycle_logs_no_tracker_signature_or_secret(api, caplog):
    caplog.set_level(logging.DEBUG)
    _start(api)
    api.client.post("/api/payment/safepay/7/status", json={"phone": PHONE})
    _return(api)                                                                       # pending
    api.gw.pay(TOKEN)
    _return(api, "track_UNKNOWN_TOKEN_9999")                                           # unknown tracker
    sig = hmac.new(SECRET.encode(), TOKEN.encode(), hashlib.sha256).hexdigest()
    api.client.post("/api/payment/safepay/return?order=7", data={"tracker": TOKEN, "sig": "0" * 64})   # forged
    _return(api)                                                                       # paid
    api.client.patch("/api/admin/orders/7", json={"status": "cancelled"})              # refund_required
    api.client.post("/api/payment/safepay/webhook", json={"data": {"tracker": TOKEN}},
                    headers={"X-SFPY-SIGNATURE": SIG128})
    text = _all_logs(caplog)
    for secret in (TOKEN, "SECRETTOKEN", "track_UNKNOWN_TOKEN_9999", sig, "0" * 64, SIG128, SECRET, KEY,
                   "wh-secret", "REF-SECRET-1"):
        assert secret not in text, secret
    assert "track_..." in text                                                           # but it is still diagnosable
    assert api.order.payment_status == REFUND


def test_expiry_and_cancellation_checks_log_no_raw_tracker(api, caplog):
    from datetime import datetime, timedelta, timezone
    caplog.set_level(logging.DEBUG)
    _start(api)
    api.order.created_at = datetime.now(timezone.utc) - timedelta(minutes=45)
    api.gw.pay(TOKEN)
    payments_api.expire_order(api.db, 7)
    api.client.patch("/api/admin/orders/7", json={"status": "cancelled"})
    assert TOKEN not in _all_logs(caplog)


def test_a_return_signature_with_non_ascii_characters_is_refused_not_a_server_error(api):
    for sig in ("é" * 64, "日本", "\u2028"):
        r = api.client.get("/api/payment/safepay/return", params={"tracker": TOKEN, "sig": sig, "order": 7},
                           follow_redirects=False)
        assert r.status_code == 303 and "status=failed" in r.headers["location"]
    assert api.order.payment_status == "awaiting"
    assert safepay.verify_signature(TOKEN, "é" * 64, SECRET) is False
    assert safepay.verify_signature(TOKEN, hmac.new(SECRET.encode(), TOKEN.encode(), hashlib.sha256).hexdigest().upper(),
                                    SECRET) is True                        # a valid signature is still accepted, in any case
