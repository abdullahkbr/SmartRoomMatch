"""S-6: the Safepay webhook, signed exactly as Safepay signs it."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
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

KEY, SECRET, WEBHOOK_SECRET = "sec_test-key", "test-secret-not-real", "test-webhook-secret"
TRACKER = "track_0001"
URL = "/api/payment/safepay/webhook"


def _sign(js_text: str, secret: str = WEBHOOK_SECRET) -> str:
    """Safepay's signature of a JSON.stringify(data) text, computed independently of the code under test."""
    return hmac.new(secret.encode(), js_text.encode("utf-8"), hashlib.sha512).hexdigest()


# ── The signed string is what JavaScript would write ───────────────────────

JS_CASES = [  # (python value after JSON parsing, JSON.stringify output from Node)
    (19000.0, "19000"), (1e21, "1e+21"), (1e20, "100000000000000000000"), (1.5e-7, "1.5e-7"),
    (0.000001, "0.000001"), (1e-7, "1e-7"), (-0.0, "0"), (5e-324, "5e-324"),
    (1.7976931348623157e308, "1.7976931348623157e+308"), (0.30000000000000004, "0.30000000000000004"),
    (123.456, "123.456"), (-1e-9, "-1e-9"), (0.000025, "0.000025"), (12345678.9, "12345678.9"),
    (300.0, "300"), (True, "true"), (None, "null"), ([], "[]"), ({}, "{}"),
    ([1, [2, [3.0]]], "[1,[2,[3]]]"),
    ({"b": 1.0, "a": {"x": [True, None, "s"]}, "z": -5.5e-10}, '{"b":1,"a":{"x":[true,null,"s"]},"z":-5.5e-10}'),
    ("tab\t nl\n q\" bs\\ é 日本   \u001f 😀", '"tab\\t nl\\n q\\" bs\\\\ é 日本   \\u001f 😀"'),
]


@pytest.mark.parametrize("value, expected", JS_CASES)
def test_js_stringify_matches_javascript(value, expected):
    assert safepay.js_stringify(value) == expected


def test_plain_python_json_would_have_broken_genuine_webhooks():
    """Why js_stringify exists: json.dumps writes 19000.0 and 1e-07, JavaScript writes 19000 and 1e-7."""
    data = {"tracker": TRACKER, "amount": 19000.0, "fee": 1e-7}
    assert json.dumps(data, separators=(",", ":")) != safepay.js_stringify(data)
    signed = _sign('{"tracker":"track_0001","amount":19000,"fee":1e-7}')
    assert safepay.verify_webhook(data, signed, WEBHOOK_SECRET)


def test_signature_matches_the_documented_procedure():
    data = {"tracker": TRACKER, "state": "TRACKER_ENDED"}
    assert safepay.webhook_signature(data, WEBHOOK_SECRET) == _sign('{"tracker":"track_0001","state":"TRACKER_ENDED"}')
    assert len(safepay.webhook_signature(data, WEBHOOK_SECRET)) == 128                       # SHA-512, hex


def test_nan_and_non_json_values_are_not_a_valid_payload():
    assert safepay.verify_webhook({"x": float("nan")}, "ab", WEBHOOK_SECRET) is False
    assert safepay.verify_webhook({"x": object()}, "ab", WEBHOOK_SECRET) is False


def test_a_signature_with_non_ascii_characters_is_just_invalid():
    assert safepay.verify_webhook({"tracker": TRACKER}, "é" * 128, WEBHOOK_SECRET) is False


# ── The endpoint ───────────────────────────────────────────────────────────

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
        self.trackers, self.calls = {}, []

    def add(self, token, amount=19000.0):
        self.trackers[token] = {"token": token, "client": KEY, "currency": "PKR", "amount": amount,
                                "state": "TRACKER_STARTED"}

    def fetch(self, token):
        self.calls.append(token)
        return dict(self.trackers[token])

    def pay(self, token):
        t = self.trackers[token]
        t["state"] = "TRACKER_ENDED"
        t["transaction"] = {"tracker": token, "currency": "PKR", "amount": t["amount"], "reference": "1",
                            "signature": hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()}


def _order(**over):
    base = dict(id=7, payment_method="safepay", payment_status="awaiting", payment_reference=TRACKER,
                status="pending", total_amount=19000.0, items=[], customer_name="Ayesha Khan",
                customer_email="a@example.com", customer_phone="03001234567", shipping_address="x", created_at=None)
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def api(monkeypatch):
    s = get_settings()
    for k, v in {"SAFEPAY_API_KEY": KEY, "SAFEPAY_SECRET_KEY": SECRET, "SAFEPAY_WEBHOOK_SECRET": WEBHOOK_SECRET,
                 "FRONTEND_URL": "http://front"}.items():
        monkeypatch.setattr(s, k, v)
    order = _order()
    db = SimpleNamespace(orders=[order], commit=lambda: None)
    db.query = lambda *_: _Query(db)
    gw = Gateway()
    gw.add(TRACKER)
    mails = []
    monkeypatch.setattr(payments_api, "fetch_tracker", gw.fetch)
    monkeypatch.setattr(payments_api, "send_payment_update", lambda o: mails.append((o.id, o.payment_status)))
    order_access.reset()
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(client=TestClient(app), order=order, gw=gw, mails=mails, settings=s, db=db)
    app.dependency_overrides.pop(get_db, None)
    order_access.reset()


def _post(api, data, js_text, *, sig=None, headers=None, raw=None):
    """POST a webhook whose signature is made over ``js_text`` (what JSON.stringify(data) writes)."""
    body = raw if raw is not None else json.dumps({"event": "payment.succeeded", "data": data})
    h = {"X-SFPY-SIGNATURE": _sign(js_text) if sig is None else sig, "Content-Type": "application/json"}
    h.update(headers or {})
    return api.client.post(URL, content=body, headers=h)


def _state(api):
    o = api.order
    return (o.status, o.payment_status, o.payment_reference)


DATA = {"tracker": TRACKER}
JS = '{"tracker":"track_0001"}'


def test_a_valid_signed_webhook_for_a_paid_tracker_settles_the_order_once(api):
    api.gw.pay(TRACKER)
    r = _post(api, DATA, JS)
    assert r.status_code == 200 and r.json() == {"ok": True, "result": "success"}
    assert api.order.payment_status == "paid" and api.mails == [(7, "paid")]


def test_json_whitespace_in_the_body_does_not_matter_but_the_signed_data_does(api):
    api.gw.pay(TRACKER)
    pretty = '{\n  "event": "payment.succeeded",\n  "data": {\n    "tracker" :  "track_0001"\n  }\n}\n'
    assert _post(api, DATA, JS, raw=pretty).status_code == 200            # the SDK re-serialises body.data too
    assert api.order.payment_status == "paid"


def test_key_order_inside_data_is_part_of_what_is_signed(api):
    api.gw.pay(TRACKER)
    data = {"state": "TRACKER_ENDED", "tracker": TRACKER}
    signed_in_other_order = _sign('{"tracker":"track_0001","state":"TRACKER_ENDED"}')
    assert _post(api, data, "", sig=signed_in_other_order).status_code == 401
    assert _post(api, data, '{"state":"TRACKER_ENDED","tracker":"track_0001"}').status_code == 200


def test_an_amount_written_with_a_trailing_point_zero_is_read_the_javascript_way(api):
    api.gw.pay(TRACKER)
    raw = '{"data": {"tracker": "track_0001", "amount": 19000.0}}'
    assert _post(api, None, '{"tracker":"track_0001","amount":19000}', raw=raw).status_code == 200


# ── Rejected without any effect ────────────────────────────────────────────

@pytest.mark.parametrize("how", ["wrong_signature", "missing", "blank", "wrong_secret", "non_ascii",
                                 "uppercase", "truncated", "modified_payload"])
def test_an_invalid_webhook_is_refused_and_changes_nothing(api, how):
    api.gw.pay(TRACKER)
    before = _state(api)
    good = _sign(JS)
    if how == "missing":
        r = api.client.post(URL, json={"data": DATA})
    else:
        sig = {"wrong_signature": "0" * 128, "blank": "   ", "wrong_secret": _sign(JS, "another-secret"),
               "non_ascii": ("é" * 128).encode("latin-1"), "uppercase": good.upper(), "truncated": good[:64],
               "modified_payload": good}[how]
        data = {"tracker": TRACKER, "amount": 1} if how == "modified_payload" else DATA
        r = _post(api, data, JS, sig=sig)
    assert r.status_code == 401, how
    assert _state(api) == before and api.mails == [] and api.gw.calls == []      # not even a look-up at Safepay


def test_a_webhook_with_a_signature_but_no_json_is_a_400_and_without_a_signature_a_401(api):
    assert _post(api, None, "", raw="not json").status_code == 400
    assert api.client.post(URL, content="not json").status_code == 401
    assert api.gw.calls == []


def test_a_body_that_is_not_an_object_with_data_is_refused(api):
    for raw in ('[1,2]', '{"data": "x"}', '{"data": [1]}', 'null', '{}'):
        assert _post(api, None, "", sig="0" * 128, raw=raw).status_code == 401
    assert api.gw.calls == []


def test_an_oversized_body_is_refused_before_it_is_parsed(api):
    big = json.dumps({"data": {"tracker": TRACKER, "pad": "x" * (payments_api.WEBHOOK_MAX_BYTES + 10)}})
    assert _post(api, None, "", raw=big).status_code == 413
    assert api.gw.calls == []

    def chunks():                                     # no Content-Length: the stream itself is capped
        for _ in range(40):
            yield b"x" * 2048
    r = api.client.post(URL, content=chunks(), headers={"X-SFPY-SIGNATURE": "0" * 128})
    assert r.status_code == 413


def test_a_large_but_legitimate_signed_payload_is_accepted(api):
    api.gw.pay(TRACKER)
    data = {"tracker": TRACKER, "note": "n" * 20_000}
    assert _post(api, data, safepay.js_stringify(data)).status_code == 200


def test_webhooks_stay_off_when_no_secret_is_configured(api, monkeypatch):
    monkeypatch.setattr(api.settings, "SAFEPAY_WEBHOOK_SECRET", "")
    assert _post(api, DATA, JS).status_code == 404 and api.gw.calls == []


# ── A webhook is a pointer; Safepay itself must confirm ────────────────────

def test_a_signed_webhook_cannot_mark_an_unpaid_order_paid(api):
    r = _post(api, {"tracker": TRACKER, "state": "TRACKER_ENDED", "paid": True},
              '{"tracker":"track_0001","state":"TRACKER_ENDED","paid":true}')
    assert r.status_code == 200 and r.json()["result"] == "pending"
    assert api.order.payment_status == "awaiting" and api.mails == []
    assert api.gw.calls == [TRACKER]                                    # Safepay was asked, and said not paid


@pytest.mark.parametrize("tamper", ["signature", "amount", "state"])
def test_a_signed_webhook_cannot_make_an_unverified_payment_count(api, tamper):
    api.gw.pay(TRACKER)
    t = api.gw.trackers[TRACKER]
    if tamper == "signature":
        t["transaction"]["signature"] = "f" * 64
    elif tamper == "amount":
        t["transaction"]["amount"] = 1
    else:
        t["state"] = "TRACKER_CANCELLED"
    _post(api, DATA, JS)
    assert api.order.payment_status in ("awaiting", "rejected") and api.mails == []


def test_a_webhook_for_an_unknown_tracker_is_acknowledged_and_changes_nothing(api):
    before = _state(api)
    data = {"tracker": "track_9999"}
    r = _post(api, data, '{"tracker":"track_9999"}')
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert _state(api) == before and api.gw.calls == []


# ── Replays and duplicates ─────────────────────────────────────────────────

def test_a_duplicate_delivery_is_idempotent_and_makes_no_second_call_to_safepay(api):
    api.gw.pay(TRACKER)
    assert _post(api, DATA, JS).json()["result"] == "success"
    calls_after_first = list(api.gw.calls)
    for _ in range(3):
        r = _post(api, DATA, JS)                                       # the identical signed request again
        assert r.status_code == 200 and r.json()["result"] == "success"
    assert api.gw.calls == calls_after_first                           # answered from our own record
    assert api.mails == [(7, "paid")] and api.order.payment_status == "paid"


def test_replaying_a_captured_webhook_later_cannot_undo_or_redo_anything(api):
    api.gw.pay(TRACKER)
    _post(api, DATA, JS)
    api.order.status = "shipped"                                       # the order moved on
    assert _post(api, DATA, JS).json()["result"] == "success"
    assert (api.order.status, api.order.payment_status) == ("shipped", "paid") and api.mails == [(7, "paid")]


def test_a_replay_after_a_late_payment_flags_it_once(api):
    api.order.status = "expired"
    api.gw.pay(TRACKER)
    assert _post(api, DATA, JS).json()["result"] == "refund"
    calls = list(api.gw.calls)
    assert _post(api, DATA, JS).json()["result"] == "refund"
    assert api.gw.calls == calls and api.mails == [(7, payments_api.REFUND_REQUIRED)]
    assert api.order.status == "expired"


def test_there_is_no_timestamp_to_check_so_none_is_required_or_trusted(api):
    """Safepay documents no signed timestamp: an old date anywhere in the request is neither needed nor believed."""
    api.gw.pay(TRACKER)
    data = {"tracker": TRACKER, "created_at": "2020-01-01T00:00:00Z"}
    r = _post(api, data, safepay.js_stringify(data), headers={"Date": "Wed, 01 Jan 2020 00:00:00 GMT",
                                                              "X-SFPY-TIMESTAMP": "1"})
    assert r.status_code == 200 and api.order.payment_status == "paid"


# ── Logs, responses, and the other flows ───────────────────────────────────

def test_the_webhook_logs_no_tracker_signature_or_secret(api, caplog):
    caplog.set_level(logging.DEBUG)
    sig = "a" * 128
    _post(api, {"tracker": "track_SECRETLOG"}, '{"tracker":"track_SECRETLOG"}')            # unknown tracker
    _post(api, DATA, JS, sig=sig)                                                          # bad signature
    api.client.post(URL, json={"data": DATA})                                              # no signature
    text = "\n".join(r.getMessage() for r in caplog.records)
    for secret in ("track_SECRETLOG", TRACKER, sig, WEBHOOK_SECRET, SECRET):
        assert secret not in text


def test_the_response_never_echoes_the_tracker(api):
    api.gw.pay(TRACKER)
    assert TRACKER not in _post(api, DATA, JS).text


def test_the_signed_return_still_works(api):
    api.gw.pay(TRACKER)
    sig = hmac.new(SECRET.encode(), TRACKER.encode(), hashlib.sha256).hexdigest()
    r = api.client.post("/api/payment/safepay/return?order=7", data={"tracker": TRACKER, "sig": sig},
                        follow_redirects=False)
    assert parse_qs(urlparse(r.headers["location"]).query)["status"] == ["success"]
    assert api.order.payment_status == "paid"
    forged = api.client.post("/api/payment/safepay/return?order=7", data={"tracker": TRACKER, "sig": "0" * 64},
                             follow_redirects=False)
    assert parse_qs(urlparse(forged.headers["location"]).query)["status"] == ["failed"]


def test_reconciliation_still_settles_a_payment_without_any_webhook(api):
    api.gw.pay(TRACKER)
    assert payments_api.reconcile(api.db, [api.order]) == 1
    assert api.order.payment_status == "paid" and api.mails == [(7, "paid")]
