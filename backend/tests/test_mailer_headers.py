"""Email headers built from a customer's name.

A header is one line. A name typed with a line break used to make Python's
email library refuse the header, so the customer silently got no email. These
tests use stand-in orders and never touch the database or a mail server.
"""

import email
from email import policy
from types import SimpleNamespace as NS

import pytest

from app.services import mailer

#: Names a person might really have, which must reach the header unchanged.
REAL_NAMES = ["Ayesha Khan", "Sana O'Brien", "علی خان", "José Ñandú", "李小龙", "می\u200cخواهم Ali", "Anne-Marie Smith, Jr."]

#: Names that carry a line break or another control character.
HOSTILE_NAMES = {
    "lf": "Ali\nBcc: evil@example.com",
    "crlf": "Ali\r\nBcc: evil@example.com",
    "cr": "Ali\rBcc: evil@example.com",
    "double-crlf": "Ali\r\n\r\nBcc: evil@example.com\r\n\r\nbody",
    "lf-then-header": "Ali Khan\nSubject: pwned\nTo: victim@example.com",
    "unicode-line-sep": "Ali\u2028Bcc: evil@example.com",
    "unicode-para-sep": "Ali\u2029Khan",
    "next-line": "Ali\u0085Khan",
    "nul": "Ali\x00Khan",
    "escape": "Ali\x1bKhan",
}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(mailer, "get_settings", lambda: NS(MAIL_FROM_NAME="RoomFit", MAIL_FROM="shop@example.com"))


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(mailer, "is_configured", lambda: True)
    monkeypatch.setattr(mailer, "_deliver", out.append)
    return out


def make_order(**over):
    base = dict(
        id=7, customer_name="Ayesha Khan", customer_email="ayesha@example.com",
        customer_phone="03001234567", shipping_address="House 12, Street 5\nGulberg, Lahore",
        payment_method="cod", payment_status="cod", payment_reference=None, status="confirmed",
        items=[{"name": "Oak Sofa", "price": 1000.0, "quantity": 2}],
        total_amount=2000.0, discount_code=None, discount_amount=None,
    )
    base.update(over)
    return NS(**base)


def round_trip(msg):
    """The message as a mail server would receive it, parsed back."""
    return email.message_from_bytes(msg.as_bytes(), policy=policy.default)


def assert_one_safe_recipient(msg, expected_email="ayesha@example.com"):
    parsed = round_trip(msg)
    assert parsed["Bcc"] is None and parsed["Cc"] is None
    allowed = {"subject", "from", "to", "content-type", "content-transfer-encoding", "mime-version"}
    assert {k.lower() for k in parsed.keys()} <= allowed, parsed.keys()
    assert [k.lower() for k in parsed.keys()].count("to") == 1
    addresses = parsed["To"].addresses
    assert len(addresses) == 1 and addresses[0].addr_spec == expected_email
    return addresses[0].display_name


# ── The helper ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", REAL_NAMES)
def test_real_names_pass_through_unchanged(name):
    assert mailer._display_name(name) == name


@pytest.mark.parametrize("key", HOSTILE_NAMES)
def test_control_and_line_characters_never_reach_a_header(key):
    cleaned = mailer._display_name(HOSTILE_NAMES[key])
    assert not any(ch in cleaned for ch in "\r\n\x00\x1b\u2028\u2029\u0085"), repr(cleaned)
    assert cleaned == cleaned.strip() and "  " not in cleaned


def test_a_line_break_becomes_a_space_so_the_name_stays_readable():
    assert mailer._display_name("Ali\nKhan") == "Ali Khan"
    assert mailer._display_name("Ali\r\nKhan") == "Ali Khan"
    assert mailer._display_name("  Ali \t Khan  ") == "Ali Khan"


def test_missing_names_become_empty_rather_than_the_word_none():
    assert mailer._display_name(None) == ""
    assert mailer._display_name("\n\r") == ""


# ── Confirmation email ────────────────────────────────────────────────────

@pytest.mark.parametrize("key", HOSTILE_NAMES)
def test_confirmation_email_is_built_and_has_one_safe_recipient(key):
    msg = mailer._build_message(make_order(customer_name=HOSTILE_NAMES[key]))
    display = assert_one_safe_recipient(msg)
    assert "\n" not in display and "\r" not in display


@pytest.mark.parametrize("name", REAL_NAMES)
def test_real_names_arrive_in_the_to_header_exactly(name):
    display = assert_one_safe_recipient(mailer._build_message(make_order(customer_name=name)))
    assert display == name


def test_the_injected_text_cannot_become_a_header():
    msg = mailer._build_message(make_order(customer_name=HOSTILE_NAMES["lf-then-header"]))
    parsed = round_trip(msg)
    assert parsed["Subject"] == "Order #7 received — RoomFit"       # not "pwned"
    assert [a.addr_spec for a in parsed["To"].addresses] == ["ayesha@example.com"]
    raw = msg.as_bytes().split(b"\r\n\r\n", 1)[0].decode()
    assert "pwned" not in raw.split("Subject:", 1)[1].splitlines()[0]


def test_the_subject_and_sender_do_not_depend_on_the_customers_name():
    plain = round_trip(mailer._build_message(make_order()))
    hostile = round_trip(mailer._build_message(make_order(customer_name=HOSTILE_NAMES["crlf"])))
    assert hostile["Subject"] == plain["Subject"] and hostile["From"] == plain["From"]


# ── Status and payment emails go out for such customers ───────────────────

@pytest.mark.parametrize("key", ["lf", "crlf", "double-crlf", "unicode-line-sep", "nul"])
def test_status_emails_are_sent_not_silently_dropped(sent, key):
    assert mailer.send_status_update(make_order(customer_name=HOSTILE_NAMES[key], status="shipped")) is True
    assert_one_safe_recipient(sent[-1])


@pytest.mark.parametrize("key", ["lf", "crlf", "double-crlf"])
def test_payment_emails_are_sent_not_silently_dropped(sent, key):
    order = make_order(customer_name=HOSTILE_NAMES[key], payment_method="safepay", payment_status="paid")
    assert mailer.send_payment_update(order) is True
    assert_one_safe_recipient(sent[-1])


def test_the_confirmation_is_sent_for_a_name_with_a_line_break(sent):
    assert mailer.send_order_confirmation(make_order(customer_name=HOSTILE_NAMES["crlf"])) is True
    assert len(sent) == 1


# ── What must not change ──────────────────────────────────────────────────

def test_the_stored_name_is_not_modified():
    order = make_order(customer_name=HOSTILE_NAMES["crlf"])
    mailer._build_message(order)
    assert order.customer_name == HOSTILE_NAMES["crlf"]


def test_the_bodies_still_carry_the_name_the_customer_typed_and_the_html_stays_escaped():
    name = 'Ali\nKhan <b>"Q"</b>'
    msg = mailer._build_message(make_order(customer_name=name))
    text = msg.get_body(preferencelist=("plain",)).get_content()
    body = msg.get_body(preferencelist=("html",)).get_content()
    assert f"Hi {name}," in text.replace("\r\n", "\n")
    assert "&lt;b&gt;&quot;Q&quot;&lt;/b&gt;" in body and "<b>" not in body
