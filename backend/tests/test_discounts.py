"""Product discounts (phase 1): the rules, and who may call the admin routes."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db.session import get_db
from app.main import app
from app.services import discounts as rules

D = Decimal
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def disc(kind="percent", value="20", active=True, starts=None, ends=None):
    return SimpleNamespace(discount_type=kind, value=D(value), is_active=active, starts_at=starts, ends_at=ends)


def test_percentage_and_fixed_prices():
    o = rules.offer_for(50000.0, disc(), NOW)
    assert (o.original, o.sale, o.saved, o.label) == (D("50000.00"), D("40000.00"), D("10000.00"), "20% OFF")
    o = rules.offer_for(50000.0, disc("fixed", "2500"), NOW)
    assert (o.sale, o.label) == (D("47500.00"), "Rs. 2,500 OFF")


def test_rounding_is_decimal_half_up():
    o = rules.offer_for(100.04, disc("percent", "12.5"), NOW)        # 12.505 -> 12.51
    assert (o.saved, o.sale) == (D("12.51"), D("87.53"))
    assert o.saved + o.sale == o.original
    assert rules.label_for("percent", D("12.50")) == "12.50% OFF"


@pytest.mark.parametrize("discount,status", [
    (disc(active=False), rules.INACTIVE),
    (disc(starts=NOW + HOUR), rules.SCHEDULED),
    (disc(ends=NOW - HOUR), rules.EXPIRED),
    (disc(ends=NOW), rules.EXPIRED),                                  # the end instant is expired
    (disc("fixed", "60000"), rules.NOT_APPLICABLE),                   # price dropped below the discount
    (disc("fixed", "50000"), rules.NOT_APPLICABLE),                   # would be free
    (disc("percent", "100"), rules.NOT_APPLICABLE),
    (disc("bogus", "10"), rules.NOT_APPLICABLE),
])
def test_discounts_that_must_never_apply(discount, status):
    assert rules.status_of(discount, 50000, NOW) == status
    assert rules.offer_for(50000, discount, NOW) is None


@pytest.mark.parametrize("discount", [disc(), disc(starts=NOW), disc(starts=NOW - HOUR, ends=NOW + HOUR)])
def test_active_inside_the_window(discount):
    assert rules.status_of(discount, 50000, NOW) == rules.ACTIVE


def test_naive_stored_dates_are_read_as_utc():
    assert rules.status_of(disc(ends=(NOW + HOUR).replace(tzinfo=None)), 50000, NOW) == rules.ACTIVE


def test_no_discount_record_means_full_price():
    assert rules.offer_for(50000, None, NOW) is None


@pytest.mark.parametrize("price,kind,value", [
    (50000, "percent", "20"), (50000, "percent", "99.99"), (50000, "fixed", "49999"), (2, "fixed", "1"),
])
def test_valid_discounts(price, kind, value):
    rules.validate(price, kind, D(value))


@pytest.mark.parametrize("price,kind,value,why", [
    (50000, "bogus", "5", "percent"),
    (50000, "percent", "0", "more than zero"),
    (50000, "percent", "-1", "more than zero"),
    (50000, "percent", "100.01", "more than 100"),
    (50000, "percent", "100", "at least Rs. 1"),
    (50000, "fixed", "50000.01", "more than the product price"),
    (50000, "fixed", "50000", "at least Rs. 1"),
    (50000, "fixed", "10.005", "two decimal"),
    (50000, "percent", "NaN", "more than zero"),
    (1, "percent", "0.01", "at least Rs. 1"),
])
def test_invalid_discounts(price, kind, value, why):
    with pytest.raises(rules.DiscountError, match=why):
        rules.validate(price, kind, D(value))


@pytest.mark.parametrize("end", [NOW, NOW - HOUR])
def test_expiry_must_be_after_start(end):
    with pytest.raises(rules.DiscountError, match="after the start"):
        rules.validate(100, "percent", D("5"), NOW, end)


# ── Only the admin may manage discounts ────────────────────────────────────

class _NoDatabase:
    def __getattr__(self, name):
        raise AssertionError("an unauthorised request reached the database")


ADMIN_CALLS = [("get", "/api/admin/discounts", None),
               ("post", "/api/admin/discounts", {"product_id": 1, "discount_type": "percent", "value": 5}),
               ("patch", "/api/admin/discounts/1", {"is_active": False}),
               ("delete", "/api/admin/discounts/1", None)]


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = lambda: _NoDatabase()
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize("method,url,body", ADMIN_CALLS)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-token"}])
def test_admin_routes_refuse_everyone_else(client, monkeypatch, method, url, body, headers):
    monkeypatch.setattr(get_settings(), "ADMIN_PASSWORD", "test-only-password")
    r = client.request(method, url, json=body, headers=headers)
    assert r.status_code == 401


@pytest.mark.parametrize("method,url,body", ADMIN_CALLS)
def test_admin_routes_are_off_without_an_admin_password(client, monkeypatch, method, url, body):
    monkeypatch.setattr(get_settings(), "ADMIN_PASSWORD", "")
    assert client.request(method, url, json=body).status_code == 503
