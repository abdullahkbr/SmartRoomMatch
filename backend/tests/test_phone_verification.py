"""Phone verification (OTP) at checkout, and the admin review signals.

Written for Task 1 (customer verification). Tests that need a real PostgreSQL
run ONLY against a database named in ROOMFIT_TEST_PG_URL, whose name must
contain "test"; they never use DATABASE_URL and are skipped without it. The
rest need no database. No SMS is ever sent: a stub sender stands in.
"""

from __future__ import annotations

import os
import re
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.api import orders as orders_api
from app.api import verification as verification_api
from app.config import get_settings
from app.db.models import Order, PhoneVerification
from app.db.session import get_db
from app.main import app
from app.services import order_review, phone_verification as pv, sms

URL = os.environ.get("ROOMFIT_TEST_PG_URL", "")
PHONE = "03001234567"
OTHER = "03337654321"
T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)


class Sender:
    """Stands in for an SMS provider; remembers what it was asked to send."""
    available = True

    def __init__(self, fail=False):
        self.fail = fail
        self.sent = []

    def send(self, to, body):
        if self.fail:
            raise sms.SmsUnavailable("down")
        self.sent.append((to, body))

    @property
    def code(self):
        return re.search(r"\b(\d{6})\b", self.sent[-1][1]).group(1)


@pytest.fixture(autouse=True)
def tame_settings(monkeypatch):
    s = get_settings()
    for name, value in dict(OTP_TTL_S=300, OTP_RESEND_COOLDOWN_S=60, OTP_MAX_SENDS_PER_HOUR=5,
                            OTP_MAX_ATTEMPTS=5, OTP_TOKEN_TTL_S=1800, PHONE_OTP_REQUIRED=False,
                            SMS_PROVIDER="none").items():
        monkeypatch.setattr(s, name, value)
    verification_api._send_limiter.reset()
    verification_api._verify_limiter.reset()
    yield


# ═══ No database needed ═══════════════════════════════════════════════════

def test_phone_normalisation_matches_what_orders_store():
    assert pv.normalize_phone("0300-123 4567") == "03001234567"
    assert pv.normalize_phone("+92 300 1234567") == "923001234567"
    for bad in ("", "12345", "abc", "1" * 16):
        with pytest.raises(ValueError):
            pv.normalize_phone(bad)


def test_codes_are_six_digits_and_vary():
    codes = {pv.new_code() for _ in range(50)}
    assert all(re.fullmatch(r"\d{6}", c) for c in codes) and len(codes) > 10


def test_a_code_hash_is_bound_to_its_phone_and_salt():
    h = pv.hash_code("salt", PHONE, "123456")
    assert h != pv.hash_code("salt", OTHER, "123456")
    assert h != pv.hash_code("other", PHONE, "123456")
    assert h != pv.hash_code("salt", PHONE, "123457")
    assert "123456" not in h


def test_e164_conversion():
    assert sms.to_e164("03001234567") == "+923001234567"
    assert sms.to_e164("923001234567") == "+923001234567"
    assert sms.to_e164("00923001234567") == "+923001234567"


def test_by_default_no_provider_exists_so_nothing_can_be_sent():
    assert isinstance(sms.get_sender(), sms.UnavailableSender)
    assert sms.sms_available() is False
    with pytest.raises(sms.SmsUnavailable):
        sms.get_sender().send("+923001234567", "x")


def test_the_console_sender_is_development_only(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "SMS_PROVIDER", "console")
    monkeypatch.setattr(s, "DEBUG", True)
    assert isinstance(sms.get_sender(), sms.ConsoleSender)
    monkeypatch.setattr(s, "DEBUG", False)
    assert isinstance(sms.get_sender(), sms.UnavailableSender)


def test_asking_for_a_code_without_a_provider_is_refused_and_touches_no_database():
    with pytest.raises(pv.VerificationError) as err:
        pv.request_code(None, PHONE)                       # None: any database use would crash
    assert err.value.status == 503


def test_the_secure_defaults():
    s = get_settings()
    assert (s.OTP_TTL_S, s.OTP_MAX_ATTEMPTS, s.OTP_RESEND_COOLDOWN_S) == (300, 5, 60)
    # verification is off until a provider exists; it must be turned on on purpose
    from app.config import Settings
    assert Settings.model_fields["PHONE_OTP_REQUIRED"].default is False
    assert Settings.model_fields["SMS_PROVIDER"].default == "none"


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = lambda: SimpleNamespace()
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def test_status_reports_required_and_available(client, monkeypatch):
    assert client.get("/api/verification/status").json() == {"required": False, "available": False, "code_length": 6}
    monkeypatch.setattr(get_settings(), "PHONE_OTP_REQUIRED", True)
    assert client.get("/api/verification/status").json()["required"] is True


def test_send_endpoint_says_texting_is_unavailable_instead_of_pretending(client):
    r = client.post("/api/verification/phone/send", json={"phone": PHONE})
    assert r.status_code == 503 and "cannot send" in r.json()["detail"]


def test_send_endpoint_rejects_an_invalid_phone(client):
    assert client.post("/api/verification/phone/send", json={"phone": "123"}).status_code == 422


def test_the_send_endpoint_is_rate_limited_per_client(client, monkeypatch):
    monkeypatch.setattr(pv, "request_code", lambda db, phone, **k: {"expires_in": 300, "resend_in": 60})
    codes = [client.post("/api/verification/phone/send", json={"phone": PHONE}).status_code for _ in range(12)]
    assert codes[:10] == [200] * 10 and codes[10:] == [429, 429]


def test_wrong_codes_are_rate_limited_per_client_and_success_clears_it(client, monkeypatch):
    def bad(db, phone, code, **k):
        raise pv.VerificationError(400, pv.BAD_CODE)
    monkeypatch.setattr(pv, "check_code", bad)
    body = {"phone": PHONE, "code": "000000"}
    statuses = [client.post("/api/verification/phone/verify", json=body).status_code for _ in range(12)]
    assert statuses[:10] == [400] * 10 and statuses[10:] == [429, 429]

    verification_api._verify_limiter.reset()
    for _ in range(5):
        client.post("/api/verification/phone/verify", json=body)
    monkeypatch.setattr(pv, "check_code", lambda *a, **k: {"token": "t", "expires_in": 1800})
    assert client.post("/api/verification/phone/verify", json=body).status_code == 200
    monkeypatch.setattr(pv, "check_code", bad)
    assert [client.post("/api/verification/phone/verify", json=body).status_code for _ in range(10)] == [400] * 10


def test_a_malformed_code_is_refused_without_a_database_lookup():
    for code in ("", "12345", "1234567", "abcdef", "12 456"):
        with pytest.raises(pv.VerificationError) as err:
            pv.check_code(None, PHONE, code)
        assert err.value.status == 400 and err.value.detail == pv.BAD_CODE


# ── Order creation is protected ───────────────────────────────────────────

ORDER = {"customer_name": "Ayesha Khan", "customer_email": "a@example.com", "customer_phone": PHONE,
         "shipping_address": "House 12, Street 5, F-7, Islamabad", "payment_method": "cod",
         "items": [{"product_id": 1, "quantity": 1}]}


class _ExplodingDb:
    """Any database use fails the test: the refusal must come first."""

    def __getattr__(self, name):
        raise AssertionError(f"database used ({name}) before the verification check")


@pytest.fixture
def orders_client():
    app.dependency_overrides[get_db] = lambda: _ExplodingDb()
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def test_when_required_an_order_without_a_token_is_refused_before_anything_is_reserved(orders_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "PHONE_OTP_REQUIRED", True)
    r = orders_client.post("/api/orders", json=ORDER)
    assert r.status_code == 403 and r.json()["detail"] == orders_api.PHONE_NOT_VERIFIED


def test_when_required_a_blank_token_is_the_same_as_none(orders_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "PHONE_OTP_REQUIRED", True)
    assert orders_client.post("/api/orders", json={**ORDER, "verification_token": "   "}).status_code == 403


def test_a_token_that_does_not_check_out_is_refused_even_when_not_required(orders_client, monkeypatch):
    def refuse(db, token, phone, **k):
        raise pv.VerificationError(400, pv.BAD_TOKEN)
    monkeypatch.setattr(orders_api.phone_verification, "consume_token", refuse)
    r = orders_client.post("/api/orders", json={**ORDER, "verification_token": "x" * 20})
    assert r.status_code == 400 and r.json()["detail"] == pv.BAD_TOKEN


def test_the_order_phone_is_what_the_token_is_checked_against(orders_client, monkeypatch):
    seen = []

    def spy(db, token, phone, **k):
        seen.append((token, phone))
        raise pv.VerificationError(400, pv.BAD_TOKEN)
    monkeypatch.setattr(orders_api.phone_verification, "consume_token", spy)
    orders_client.post("/api/orders", json={**ORDER, "customer_phone": "0300 1234567", "verification_token": "tok"})
    assert seen == [("tok", "03001234567")]               # normalised exactly as orders store it


def test_the_token_field_is_optional_so_older_clients_still_validate():
    assert orders_api.OrderCreate.model_fields["verification_token"].default is None


# ── Admin review signals ──────────────────────────────────────────────────

def _o(i, phone=PHONE, email=None, addr="House 1, Lahore", verified=False, pay="cod", total=1000.0, at=T0):
    return SimpleNamespace(id=i, customer_phone=phone, customer_email=email or f"c{i}@example.com",
                           shipping_address=addr, phone_verified=verified, payment_method=pay,
                           total_amount=total, created_at=at)


def codes(signals, i):
    return [s["code"] for s in signals[i]]


def test_a_plain_verified_order_has_no_signals():
    sig = order_review.review_signals([_o(1, verified=True)])
    assert sig[1] == [] and not order_review.needs_review(sig[1])
    assert order_review.verification_status(_o(1, verified=True)) == "phone_verified"


def test_an_unverified_order_is_shown_as_unverified_but_does_not_need_review_by_that_alone():
    sig = order_review.review_signals([_o(1)])
    assert codes(sig, 1) == ["phone_not_verified"] and not order_review.needs_review(sig[1])
    assert order_review.verification_status(_o(1)) == "phone_not_verified"
    assert order_review.verification_status(SimpleNamespace()) == "phone_not_verified"   # an older row


def test_many_orders_from_one_phone_in_a_day():
    orders = [_o(i, at=T0 + timedelta(hours=i)) for i in (1, 2, 3)]
    sig = order_review.review_signals(orders)
    assert "many_orders_same_phone" not in codes(sig, 1) and "many_orders_same_phone" not in codes(sig, 2)
    assert "many_orders_same_phone" in codes(sig, 3) and order_review.needs_review(sig[3])
    far = order_review.review_signals([_o(1), _o(2, at=T0 + timedelta(hours=30)), _o(3, at=T0 + timedelta(hours=60))])
    assert "many_orders_same_phone" not in codes(far, 3)


def test_one_phone_with_several_emails():
    orders = [_o(i, email=f"x{i}@example.com", at=T0 + timedelta(days=i)) for i in (1, 2, 3)]
    assert "phone_with_many_emails" in codes(order_review.review_signals(orders), 3)
    same_email = [_o(i, email="same@example.com", at=T0 + timedelta(days=i)) for i in (1, 2, 3)]
    assert "phone_with_many_emails" not in codes(order_review.review_signals(same_email), 3)


def test_one_address_with_several_phones_ignores_spelling_noise():
    orders = [_o(1, phone="03001111111", addr="House 5, Street 2, Lahore"),
              _o(2, phone="03002222222", addr="house 5 street 2 LAHORE", at=T0 + timedelta(hours=1)),
              _o(3, phone="03003333333", addr="House 5,  Street 2 - Lahore.", at=T0 + timedelta(hours=2))]
    assert "address_with_many_phones" in codes(order_review.review_signals(orders), 3)


def test_a_large_unverified_cod_order_is_flagged_but_a_verified_or_paid_one_is_not():
    big = order_review.review_signals([_o(1, total=60_000), _o(2, total=60_000, verified=True),
                                       _o(3, total=60_000, pay="safepay"), _o(4, total=49_999)])
    assert "large_unverified_cod" in codes(big, 1)
    assert all("large_unverified_cod" not in codes(big, i) for i in (2, 3, 4))


def test_signals_are_worded_as_prompts_not_verdicts():
    for label in order_review.LABELS.values():
        assert not re.search(r"\b(fake|fraud|scam|criminal|liar)", label, re.I)
    assert "not proof" in order_review.NOTE


def test_signals_never_change_an_order():
    order = _o(1, total=90_000)
    before = dict(vars(order))
    order_review.review_signals([order])
    assert vars(order) == before


def test_the_admin_row_carries_the_verification_fields():
    from app.api import admin
    row = admin._row(SimpleNamespace(
        id=1, customer_name="A", customer_email="a@example.com", customer_phone=PHONE, shipping_address=None,
        payment_method="cod", payment_status="cod", payment_reference=None, items=[], total_amount=1.0,
        discount_code=None, discount_amount=None, status="pending", created_at=T0,
        phone_verified=True, phone_verified_at=T0))
    assert row.phone_verified is True and row.verification_status == "phone_verified" and row.phone_verified_at == T0
    older = admin._row(SimpleNamespace(
        id=2, customer_name="A", customer_email="a@example.com", customer_phone=PHONE, shipping_address=None,
        payment_method="cod", payment_status="cod", payment_reference=None, items=[], total_amount=1.0,
        discount_code=None, discount_amount=None, status="pending", created_at=T0))
    assert older.phone_verified is False and older.verification_status == "phone_not_verified"


def test_the_review_endpoint_needs_the_admin_token(client):
    assert client.get("/api/admin/review-signals").status_code in (401, 403, 503)


def test_the_new_order_columns_are_added_to_existing_databases():
    import inspect
    from app.db import seed
    src = inspect.getsource(seed.ensure_order_columns)
    assert "phone_verified BOOLEAN NOT NULL DEFAULT false" in src and "phone_verified_at TIMESTAMPTZ" in src
    assert not Order.__table__.c.phone_verified.nullable
    assert PhoneVerification.__table__.c.token_hash.unique


# ═══ Needs an isolated PostgreSQL ═════════════════════════════════════════

def _safe_url():
    if not URL.startswith("postgresql"):
        return None, "ROOMFIT_TEST_PG_URL is not set to a PostgreSQL URL"
    url = make_url(URL)
    if "test" not in (url.database or "").lower():
        return None, "ROOMFIT_TEST_PG_URL must name a throwaway database (its name must contain 'test')"
    return url, ""


@pytest.fixture(scope="module")
def eng():
    url, why = _safe_url()
    if url is None:
        pytest.skip(why)
    engine = create_engine(url, pool_size=20, max_overflow=20, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"test PostgreSQL not reachable ({type(exc).__name__})")
    tables = [PhoneVerification.__table__, Order.__table__]
    for t in tables:
        t.drop(engine, checkfirst=True)
    for t in tables:
        t.create(engine)
    yield engine
    for t in reversed(tables):
        t.drop(engine, checkfirst=True)
    engine.dispose()


@pytest.fixture
def db(eng):
    with eng.begin() as c:
        c.execute(text("DELETE FROM phone_verifications"))
    session = sessionmaker(bind=eng)()
    yield session
    session.close()


def send(db, phone=PHONE, now=T0, sender=None):
    sender = sender or Sender()
    pv.request_code(db, phone, now=now, sender=sender)
    return sender


def verify(db, sender, phone=PHONE, now=T0 + timedelta(seconds=10)):
    return pv.check_code(db, phone, sender.code, now=now)["token"]


def test_sending_stores_only_a_hash_and_texts_the_code(db):
    s = send(db)
    to, body = s.sent[0]
    assert to == "+923001234567" and "expire" in body
    row = db.query(PhoneVerification).one()
    assert s.code not in (row.code_hash, row.salt) and len(row.code_hash) == 64
    assert row.expires_at == T0 + timedelta(seconds=300) and row.attempts == 0 and row.verified_at is None


def test_the_right_code_verifies_once_and_gives_a_token(db):
    s = send(db)
    token = verify(db, s)
    row = db.query(PhoneVerification).one()
    assert row.verified_at is not None and row.token_hash == pv.hash_token(token) and token not in row.token_hash
    with pytest.raises(pv.VerificationError):                 # the same code cannot be used again
        pv.check_code(db, PHONE, s.code, now=T0 + timedelta(seconds=20))


def test_a_wrong_code_is_refused_and_counted(db):
    s = send(db)
    wrong = "000000" if s.code != "000000" else "111111"
    with pytest.raises(pv.VerificationError) as err:
        pv.check_code(db, PHONE, wrong, now=T0 + timedelta(seconds=5))
    assert err.value.status == 400 and err.value.detail == pv.BAD_CODE
    assert db.query(PhoneVerification).one().attempts == 1


def test_after_the_attempt_limit_even_the_right_code_is_refused(db):
    s = send(db)
    wrong = "000000" if s.code != "000000" else "111111"
    for _ in range(5):
        with pytest.raises(pv.VerificationError):
            pv.check_code(db, PHONE, wrong, now=T0 + timedelta(seconds=5))
    with pytest.raises(pv.VerificationError) as err:
        pv.check_code(db, PHONE, s.code, now=T0 + timedelta(seconds=6))
    assert err.value.detail == pv.TOO_MANY_TRIES


def test_an_expired_code_is_refused(db):
    s = send(db)
    with pytest.raises(pv.VerificationError):
        pv.check_code(db, PHONE, s.code, now=T0 + timedelta(seconds=301))
    assert pv.check_code(db, PHONE, s.code, now=T0 + timedelta(seconds=299))["token"]


def test_a_code_does_not_work_for_another_phone(db):
    mine = send(db)
    theirs = send(db, OTHER, now=T0 + timedelta(seconds=1))
    if mine.code == theirs.code:
        pytest.skip("both random codes happened to match (1 in a million)")
    with pytest.raises(pv.VerificationError):
        pv.check_code(db, OTHER, mine.code, now=T0 + timedelta(seconds=5))


def test_asking_again_too_soon_is_refused_then_allowed(db):
    send(db)
    with pytest.raises(pv.VerificationError) as err:
        send(db, now=T0 + timedelta(seconds=30))
    assert err.value.status == 429 and err.value.retry_after == 30
    send(db, now=T0 + timedelta(seconds=61))


def test_a_new_code_replaces_the_old_one(db):
    first = send(db)
    second = send(db, now=T0 + timedelta(seconds=61))
    if first.code != second.code:
        with pytest.raises(pv.VerificationError):
            pv.check_code(db, PHONE, first.code, now=T0 + timedelta(seconds=70))
    assert pv.check_code(db, PHONE, second.code, now=T0 + timedelta(seconds=70))["token"]


def test_the_hourly_limit_per_phone(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "OTP_RESEND_COOLDOWN_S", 0)
    for i in range(5):
        send(db, now=T0 + timedelta(minutes=i))
    with pytest.raises(pv.VerificationError) as err:
        send(db, now=T0 + timedelta(minutes=6))
    assert err.value.status == 429
    send(db, now=T0 + timedelta(minutes=70))                   # the hour has passed


def test_a_failed_send_leaves_no_code_and_uses_no_allowance(db):
    with pytest.raises(pv.VerificationError) as err:
        send(db, sender=Sender(fail=True))
    assert err.value.status == 503 and db.query(PhoneVerification).count() == 0
    send(db, now=T0 + timedelta(seconds=1))                    # not held back by a cooldown


def test_the_token_works_for_its_own_phone_only(db):
    token = verify(db, send(db))
    with pytest.raises(pv.VerificationError):
        pv.consume_token(db, token, OTHER, now=T0 + timedelta(seconds=30))
    db.rollback()
    assert pv.consume_token(db, token, PHONE, now=T0 + timedelta(seconds=30)).phone == PHONE


def test_a_token_is_single_use(db):
    token = verify(db, send(db))
    row = pv.consume_token(db, token, PHONE, now=T0 + timedelta(seconds=30))
    row.order_id = 123
    db.commit()
    with pytest.raises(pv.VerificationError) as err:
        pv.consume_token(db, token, PHONE, now=T0 + timedelta(seconds=40))
    assert err.value.detail == pv.BAD_TOKEN


def test_a_token_not_committed_with_an_order_stays_usable(db):
    token = verify(db, send(db))
    pv.consume_token(db, token, PHONE, now=T0 + timedelta(seconds=30))
    db.rollback()                                              # the order was refused (for example, out of stock)
    assert pv.consume_token(db, token, PHONE, now=T0 + timedelta(seconds=31))


def test_a_token_expires(db):
    token = verify(db, send(db))
    with pytest.raises(pv.VerificationError):
        pv.consume_token(db, token, PHONE, now=T0 + timedelta(seconds=10 + 1801))


def test_unknown_and_empty_tokens_are_refused_with_one_message(db):
    for token in ("", "nope", "x" * 300):
        with pytest.raises(pv.VerificationError) as err:
            pv.consume_token(db, token, PHONE, now=T0)
        assert err.value.detail == pv.BAD_TOKEN


def test_two_orders_racing_for_one_token_only_one_wins(eng, db):
    token = verify(db, send(db))
    Session = sessionmaker(bind=eng)
    wins, losses = [], []

    def place(n):
        s = Session()
        try:
            row = pv.consume_token(s, token, PHONE, now=T0 + timedelta(seconds=30))
            row.order_id = n
            s.commit()
            wins.append(n)
        except pv.VerificationError:
            s.rollback()
            losses.append(n)
        finally:
            s.close()

    threads = [threading.Thread(target=place, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1 and len(losses) == 7


def test_the_order_row_records_verification(eng):
    with eng.begin() as c:
        c.execute(text("DELETE FROM orders"))
    S = sessionmaker(bind=eng)()
    try:
        o = Order(customer_name="A", customer_email="a@example.com", customer_phone=PHONE, payment_method="cod",
                  items=[], total_amount=1.0)
        S.add(o)
        S.commit()
        S.refresh(o)
        assert o.phone_verified is False and o.phone_verified_at is None     # the safe default
        o.phone_verified, o.phone_verified_at = True, T0
        S.commit()
        S.refresh(o)
        assert o.phone_verified is True
    finally:
        S.close()
