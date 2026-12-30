"""HTML escaping in order emails.

Customer names, addresses, product names and discount codes are text someone
typed, so they must reach an email's HTML body as text, never as markup. These
tests use stand-in orders and never touch the database or the mail server.
"""

import html
from html.parser import HTMLParser
from types import SimpleNamespace as NS

import pytest

from app.services import mailer

#: Every tag the templates use themselves. Anything else in a body came from a value.
TEMPLATE_TAGS = {"html", "body", "h2", "p", "table", "tr", "td", "strong", "br"}

ATTACKS = {
    "name": 'Ali <script>alert(1)</script> "Q" & Co',
    "address": 'House 5 <img src=x onerror=alert(1)>\nLane "2" & <b>Block</b>',
    "product": '<a href="http://evil.test/">Sofa</a> & "Chair"',
    "code": "<i>SAVE</i>",
    "phone": "<svg onload=alert(1)>",
}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    """Fixed sender settings, so no test reads the real .env."""
    stub = NS(MAIL_FROM_NAME="RoomFit", MAIL_FROM="shop@example.com")
    monkeypatch.setattr(mailer, "get_settings", lambda: stub)


def make_order(**over):
    base = dict(
        id=7, customer_name="Ayesha Khan", customer_email="ayesha@example.com",
        customer_phone="03001234567", shipping_address="House 12, Street 5\nGulberg, Lahore",
        payment_method="cod", payment_status="cod", payment_reference=None, status="confirmed",
        items=[{"name": "Oak Sofa (3-seater)", "price": 1000.0, "quantity": 2}],
        total_amount=1900.0, discount_code="SAVE10", discount_amount=100,
    )
    base.update(over)
    return NS(**base)


def hostile_order(**over):
    return make_order(
        customer_name=ATTACKS["name"], shipping_address=ATTACKS["address"],
        customer_phone=ATTACKS["phone"], discount_code=ATTACKS["code"],
        items=[{"name": ATTACKS["product"], "price": 1000.0, "quantity": 2}], **over)


def bodies(msg):
    return (msg.get_body(preferencelist=("plain",)).get_content(),
            msg.get_body(preferencelist=("html",)).get_content())


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs, self.text = [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.extend(attrs)

    def handle_data(self, data):
        self.text.append(data)


def parse(body):
    p = _Tags()
    p.feed(body)
    return p


# ── The helper ────────────────────────────────────────────────────────────

def test_helper_escapes_markup_and_both_kinds_of_quote():
    assert mailer._h('<b>&"\'') == "&lt;b&gt;&amp;&quot;&#x27;"


def test_helper_treats_none_as_empty_and_other_types_as_text():
    assert mailer._h(None) == ""
    assert mailer._h(7) == "7"


# ── Confirmation email ────────────────────────────────────────────────────

def test_hostile_values_never_become_markup_in_the_confirmation_html():
    _, body = bodies(mailer._build_message(hostile_order()))
    parsed = parse(body)
    assert set(parsed.tags) <= TEMPLATE_TAGS, set(parsed.tags) - TEMPLATE_TAGS
    for needle in ("<script", "<img", "<a ", "<b>", "<i>", "<svg"):
        assert needle not in body, needle
    # "onerror=alert" still appears, but only as the visible text of an escaped tag.
    assert "&lt;img src=x onerror=alert(1)&gt;" in body
    # No injected attribute on any tag the template itself uses.
    assert all(name == "style" for name, _ in parsed.attrs), parsed.attrs


def test_hostile_values_are_shown_as_the_text_that_was_typed():
    _, body = bodies(mailer._build_message(hostile_order()))
    shown = html.unescape(" ".join(parse(body).text))
    for value in (ATTACKS["name"], ATTACKS["product"], ATTACKS["code"], ATTACKS["phone"]):
        assert value in shown, value
    assert 'House 5 <img src=x onerror=alert(1)>' in shown and 'Lane "2" & <b>Block</b>' in shown


def test_the_html_structure_is_the_same_for_hostile_and_ordinary_orders():
    ordinary = parse(bodies(mailer._build_message(make_order()))[1])
    hostile = parse(bodies(mailer._build_message(hostile_order()))[1])
    assert hostile.tags == ordinary.tags


def test_an_attribute_breakout_attempt_stays_inert():
    order = make_order(customer_name='" onmouseover="alert(1)', shipping_address="'><svg onload=alert(1)>",
                       items=[{"name": '"><script>alert(1)</script>', "price": 10.0, "quantity": 1}])
    _, body = bodies(mailer._build_message(order))
    assert "&quot; onmouseover=&quot;alert(1)" in body
    assert "&#x27;&gt;&lt;svg onload=alert(1)&gt;" in body
    assert "<script" not in body and "<svg" not in body
    assert set(parse(body).tags) <= TEMPLATE_TAGS


def test_ordinary_values_display_correctly():
    msg = mailer._build_message(make_order(customer_name="Ayesha Khan"))
    text, body = bodies(msg)
    shown = html.unescape(" ".join(parse(body).text))
    assert "Hi Ayesha Khan" in shown and "Oak Sofa (3-seater)" in shown and "03001234567" in shown
    assert "Gulberg, Lahore" in shown
    # Line breaks in the address still become line breaks in the HTML.
    assert "House 12, Street 5<br>Gulberg, Lahore" in body
    assert "Total: Rs. 1,900" in text and "Rs. 1,900" in body
    assert "Discount (SAVE10)" in body


def test_an_apostrophe_in_a_name_survives_the_round_trip():
    _, body = bodies(mailer._build_message(make_order(customer_name="Sana O'Brien")))
    assert "O&#x27;Brien" in body
    assert "Hi Sana O'Brien" in html.unescape(" ".join(parse(body).text))


def test_the_plain_text_body_keeps_the_raw_text_and_is_not_entity_encoded():
    text, _ = bodies(mailer._build_message(hostile_order()))
    assert ATTACKS["name"] in text and "&lt;" not in text and "&amp;" not in text
    assert "Discount (<i>SAVE</i>)" in text


def test_missing_optional_values_do_not_print_none():
    msg = mailer._build_message(make_order(shipping_address=None, discount_code=None, discount_amount=None))
    _, body = bodies(msg)
    assert "None" not in body


def test_a_legacy_transaction_id_and_an_unknown_payment_method_are_escaped_too():
    legacy = make_order(payment_method="nayapay", payment_reference="<u>TX1</u>")
    _, body = bodies(mailer._build_message(legacy))
    assert "<u>" not in body and "&lt;u&gt;TX1&lt;/u&gt;" in body
    odd = make_order(payment_method="<em>card</em>")
    assert "<em>" not in bodies(mailer._build_message(odd))[1]


def test_the_discount_row_is_escaped_on_its_own():
    row = mailer._discount_html(make_order(discount_code="<i>X</i>"))
    assert "<i>" not in row and "Discount (&lt;i&gt;X&lt;/i&gt;)" in row
    assert "Rs. 1,900" not in row  # row shows subtotal and discount, unchanged in shape
    assert mailer._discount_html(make_order(discount_code=None, discount_amount=None)) == ""


# ── Status-update email ───────────────────────────────────────────────────

@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(mailer, "is_configured", lambda: True)
    monkeypatch.setattr(mailer, "_deliver", out.append)
    return out


@pytest.mark.parametrize("status", ["confirmed", "shipped", "delivered", "cancelled"])
def test_status_emails_escape_the_customer_values(sent, status):
    assert mailer.send_status_update(hostile_order(status=status)) is True
    _, body = bodies(sent[0])
    parsed = parse(body)
    assert set(parsed.tags) <= TEMPLATE_TAGS, set(parsed.tags) - TEMPLATE_TAGS
    assert "<script" not in body and "<svg" not in body
    shown = html.unescape(" ".join(parsed.text))
    assert ATTACKS["name"] in shown and ATTACKS["phone"] in shown


def test_status_emails_for_ordinary_customers_read_as_before(sent):
    assert mailer.send_status_update(make_order(status="shipped")) is True
    text, body = bodies(sent[0])
    shown = html.unescape(" ".join(parse(body).text))
    assert "Hi Ayesha Khan" in shown and "on its way to you" in shown and "Rs. 1,900" in shown
    assert "Hi Ayesha Khan" in text and sent[0]["Subject"] == "Order #7 on its way — RoomFit"


def test_the_refund_notice_text_is_unchanged_and_still_makes_no_claim_of_a_refund(sent):
    order = make_order(status="cancelled", payment_method="safepay", payment_status="refund_required")
    mailer.send_status_update(order)
    _, body = bodies(sent[0])
    assert "needs to be refunded" in body and "has been refunded" not in body


# ── Payment-update email: plain text only ─────────────────────────────────

def test_the_payment_update_email_has_no_html_part(sent):
    order = make_order(payment_method="safepay", payment_status="paid", customer_name=ATTACKS["name"])
    assert mailer.send_payment_update(order) is True
    msg = sent[0]
    assert msg.get_body(preferencelist=("html",)) is None
    assert ATTACKS["name"] in msg.get_body(preferencelist=("plain",)).get_content()
