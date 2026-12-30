"""UC-12: coupons."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import orders as orders_api
from app.db.models import Coupon, Product
from app.db.session import get_db
from app.main import app
from app.security import coupon_access
from app.services import coupons as rules
from app.services import mailer, receipt as receipt_svc

D = Decimal
INVALID = "Invalid coupon code"
CUSTOMER = {"customer_name": "Test Buyer", "customer_email": "b@example.com",
            "customer_phone": "03001234567", "shipping_address": "House 1, Street 2, Lahore",
            "payment_method": "cod"}


# ── The calculation ────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("SAVE10", "SAVE10"), ("save10", "SAVE10"), ("  Save-10  ", "SAVE-10"), ("abc", "ABC"),
    ("A" * 32, "A" * 32), ("a-b", "A-B"), ("---", "---"), ("123", "123"),
])
def test_valid_codes_are_normalised_case_insensitively(raw, expected):
    assert rules.normalize_code(raw) == expected


@pytest.mark.parametrize("raw", [
    "", "  ", "ab", "A" * 33, "SAVE 10", "SAVE_10", "SAVE10!", "SAVE\n10", "sàve10", "SAVE10;DROP TABLE",
    "' OR 1=1 --", "<script>", "SAVE10,SPRING", "٣٣٣", None, 5, ["SAVE10"], {"a": 1},
])
def test_malformed_codes_are_rejected(raw):
    assert rules.normalize_code(raw) is None


def test_percentage_discount():
    assert rules.compute_discount(D("45000"), "percent", D("10")) == D("4500.00")
    assert rules.compute_discount(D("45000"), "percent", D("12.5")) == D("5625.00")


def test_fixed_discount():
    assert rules.compute_discount(D("45000"), "fixed", D("2500")) == D("2500.00")
    assert rules.compute_discount(D("45000"), "fixed", D("2500.555")) == D("2500.56")


def test_rounding_is_half_up_to_two_places_with_decimals_not_floats():
    # 15% of 0.70 = 0.105 -> 0.11 (a float would give 0.1 or 0.11 by accident of representation)
    assert rules.compute_discount(D("100.70"), "percent", D("15")) == D("15.11")      # 15.105 -> 15.11
    assert rules.compute_discount(D("33.33"), "percent", D("33.33")) == D("11.11")    # 11.108889 -> 11.11
    assert rules.compute_discount(D("100.04"), "percent", D("12.5")) == D("12.51")    # exactly 12.505: half-up, not banker's 12.50
    assert rules.money(0.1 + 0.2) == D("0.30")
    assert rules.money("2.675") == D("2.68")


def test_discount_never_exceeds_the_subtotal_and_leaves_rupee_one():
    assert rules.compute_discount(D("500"), "fixed", D("9999")) == D("499.00")        # not 500
    assert rules.compute_discount(D("500"), "percent", D("100")) == D("499.00")
    assert rules.compute_discount(D("500"), "fixed", D("499")) == D("499.00")
    assert rules.compute_discount(D("500"), "fixed", D("499.50")) == D("499.00")      # capped, not 499.50
    q = rules.quote(D("500"), SimpleNamespace(code="X", discount_type="percent", value=D("100"), is_active=True))
    assert (q.discount, q.total) == (D("499.00"), D("1.00"))


@pytest.mark.parametrize("subtotal", ["1", "0.50", "0", "-5"])
def test_a_subtotal_of_one_rupee_or_less_gets_no_discount(subtotal):
    assert rules.compute_discount(D(subtotal), "fixed", D("100")) == D("0.00")


def test_unknown_type_gives_nothing_and_total_is_subtotal_minus_discount():
    assert rules.compute_discount(D("1000"), "bogus", D("10")) == D("0.00")
    q = rules.quote(D("1000"), SimpleNamespace(code="X", discount_type="fixed", value=D("250"), is_active=True))
    assert q.subtotal - q.discount == q.total == D("750.00")


def test_a_missing_or_switched_off_coupon_is_invalid():
    assert rules.quote(D("1000"), None) is None
    assert rules.quote(D("1000"), SimpleNamespace(code="X", discount_type="fixed", value=D("5"), is_active=False)) is None


# ── Fake database ──────────────────────────────────────────────────────────

class _Q:
    def __init__(self, db, model):
        self.db, self.model, self.key, self.val = db, model, None, None

    def filter(self, *conds):
        for c in conds:
            k = getattr(getattr(c, "left", None), "key", None)
            if k in ("id", "code"):
                self.key, self.val = k, c.right.value
        return self

    def with_for_update(self):
        return self

    def first(self):
        if self.model is Product:
            return self.db.products.get(self.val)
        if self.model is Coupon:
            return self.db.coupons.get(self.val)
        return None

    def all(self):
        return []                                    # no product discounts


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(orders_api, "send_order_confirmation", lambda o: True)
    coupon_access.reset()
    products = {
        7: SimpleNamespace(id=7, name="Sofa", price=45_000.0, stock=5, is_hidden=False),
        8: SimpleNamespace(id=8, name="Lamp", price=2_500.0, stock=10, is_hidden=False),
        9: SimpleNamespace(id=9, name="Pen", price=100.0, stock=10, is_hidden=False),
        10: SimpleNamespace(id=10, name="Hidden", price=10.0, stock=10, is_hidden=True),
    }
    coupons = {
        "SAVE10": SimpleNamespace(code="SAVE10", discount_type="percent", value=D("10.00"), is_active=True),
        "FLAT500": SimpleNamespace(code="FLAT500", discount_type="fixed", value=D("500.00"), is_active=True),
        "FREEISH": SimpleNamespace(code="FREEISH", discount_type="percent", value=D("100.00"), is_active=True),
        "OLDONE": SimpleNamespace(code="OLDONE", discount_type="percent", value=D("50.00"), is_active=False),
    }
    placed = []
    db = SimpleNamespace(products=products, coupons=coupons, query=lambda m, *_: _Q(db, m),
                         add=placed.append, commit=lambda: None, rollback=lambda: None,
                         refresh=lambda o: setattr(o, "id", 101))
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(db=db, products=products, coupons=coupons, placed=placed, client=TestClient(app))
    app.dependency_overrides.pop(get_db, None)
    coupon_access.reset()


def _preview(shop, code, items=None):
    return shop.client.post("/api/coupons/preview", json={"code": code, "items": items if items is not None else [{"product_id": 7, "quantity": 2}]})


def _order(shop, items=None, **extra):
    return shop.client.post("/api/orders", json={**CUSTOMER, "items": items or [{"product_id": 7, "quantity": 2}], **extra})


def test_the_preview_endpoint_is_gone(shop):
    assert _preview(shop, "SAVE10").status_code in (404, 405)


def test_an_order_without_a_coupon_is_exactly_as_before(shop):
    r = _order(shop)
    assert r.status_code == 200
    assert (r.json()["total_amount"], r.json()["discount_code"], r.json()["discount_amount"]) == (90000.0, None, None)
    assert shop.placed[0].discount_code is None and shop.placed[0].discount_amount is None
    assert shop.placed[0].items == [{"product_id": 7, "name": "Sofa", "price": 45000.0, "quantity": 2}]
    assert shop.products[7].stock == 3


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_an_empty_code_means_no_coupon(shop, empty):
    r = _order(shop, discount_code=empty)
    assert r.status_code == 200 and r.json()["total_amount"] == 90000.0 and shop.placed[0].discount_code is None


@pytest.mark.parametrize("code", ["SAVE10", "save10", "FLAT500", "OLDONE", "NOPE", "ab"])
def test_no_code_is_accepted_and_nothing_is_ordered(shop, code):
    r = _order(shop, discount_code=code)
    assert r.status_code == 400 and r.json() == {"detail": orders_api.COUPONS_CLOSED}
    assert shop.placed == [] and shop.products[7].stock == 5


def test_amounts_sent_by_the_client_are_ignored(shop):
    r = _order(shop, discount_amount=500, total_amount=1, items=[{"product_id": 7, "quantity": 2, "price": 1}])
    assert r.status_code == 200 and r.json()["total_amount"] == 90000.0


def test_a_total_that_does_not_match_what_was_shown_refuses_the_order(shop):
    r = _order(shop, expected_total=81000)
    assert r.status_code == 409 and r.json() == {"detail": orders_api.PRICES_CHANGED}
    assert shop.placed == [] and shop.products[7].stock == 5
    assert _order(shop, expected_total=90000).status_code == 200


# ── Receipts and e-mails read what was stored ──────────────────────────────

def _stored(**over):
    base = dict(id=7, status="pending", payment_method="cod", payment_status="cod", total_amount=81000.0,
                items=[{"product_id": 7, "name": "Sofa", "price": 45000.0, "quantity": 2}],
                customer_name="A", customer_email="a@example.com", customer_phone="03001234567",
                shipping_address="House 1, Lahore", created_at=None, discount_code="SAVE10", discount_amount=D("9000.00"))
    base.update(over)
    return SimpleNamespace(**base)


def test_receipt_shows_original_subtotal_coupon_discount_and_final_total():
    r = receipt_svc.build_receipt(_stored())
    assert (r["subtotal"], r["total"], r["adjustments"]) == (90000.0, 81000.0, 0.0)
    assert r["discount"] == {"code": "SAVE10", "amount": 9000.0}


def test_receipt_of_an_order_without_a_coupon_is_unchanged():
    r = receipt_svc.build_receipt(_stored(discount_code=None, discount_amount=None, total_amount=90000.0))
    assert r["discount"] is None and r["adjustments"] == 0.0 and (r["subtotal"], r["total"]) == (90000.0, 90000.0)
    old = _stored(total_amount=90000.0)                                # an order object from before the columns existed
    del old.discount_code, old.discount_amount
    assert receipt_svc.build_receipt(old)["discount"] is None


def test_receipt_still_shows_a_difference_it_cannot_explain():
    assert receipt_svc.build_receipt(_stored(total_amount=81500.0))["adjustments"] == 500.0


def test_refund_amount_is_the_amount_actually_paid_and_never_claims_a_refund():
    o = _stored(payment_method="safepay", payment_status="refund_required", status="cancelled")
    r = receipt_svc.build_receipt(o)
    assert r["refund_due"] == 81000.0                                  # the discounted amount, not the undiscounted 90,000
    assert "refunded" not in r["payment"]["label"].lower()
    assert receipt_svc.build_receipt(_stored())["refund_due"] is None
    assert receipt_svc.build_receipt(_stored(payment_method="safepay", payment_status="paid"))["refund_due"] is None


def test_confirmation_email_shows_subtotal_discount_and_payable_total():
    msg = mailer._build_message(_stored())
    text = msg.get_body(preferencelist=("plain",)).get_content()
    assert "Subtotal: Rs. 90,000" in text and "Discount (SAVE10): -Rs. 9,000" in text and "Total: Rs. 81,000" in text
    html = msg.get_body(preferencelist=("html",)).get_content()
    assert "Discount (SAVE10)" in html and "Rs. 81,000" in html


def test_confirmation_email_without_a_coupon_has_no_discount_lines():
    text = mailer._build_message(_stored(discount_code=None, discount_amount=None, total_amount=90000.0)) \
        .get_body(preferencelist=("plain",)).get_content()
    assert "Discount" not in text and "Subtotal" not in text


def test_email_amounts_keep_their_paisa():
    assert mailer._money(81000.0) == "Rs. 81,000"
    assert mailer._money(40500.55) == "Rs. 40,500.55"
    text = mailer._build_message(_stored(total_amount=40500.55, discount_amount=D("9499.45"))).get_body(
        preferencelist=("plain",)).get_content()
    assert "Total: Rs. 40,500.55" in text


def test_nothing_in_the_discount_wording_claims_a_refund_was_made():
    import inspect
    for fn in (mailer._discount_text, mailer._discount_html):
        assert "refunded" not in inspect.getsource(fn).lower()
