"""UC-06: ordering more than one unit of a product."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import orders as orders_api
from app.db.session import get_db
from app.main import app

CUSTOMER = {"customer_name": "Test Buyer", "customer_email": "b@example.com",
            "customer_phone": "03001234567", "shipping_address": "House 1, Street 2, Lahore",
            "payment_method": "cod"}


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(orders_api, "send_order_confirmation", lambda o: True)
    products = {
        7: SimpleNamespace(id=7, name="Sofa", price=45_000.0, stock=3, is_hidden=False),
        8: SimpleNamespace(id=8, name="Lamp", price=2_500.0, stock=10, is_hidden=False),
    }
    placed = []

    class Q:
        def __init__(self): self.pid = None
        def filter(self, cond):
            self.pid = cond.right.value
            return self
        def with_for_update(self): return self
        def first(self): return products.get(self.pid)
        def all(self): return []          # no product discounts

    def add(o): placed.append(o)
    def refresh(o): o.id = 101
    db = SimpleNamespace(query=lambda *_: Q(), add=add, commit=lambda: None,
                         refresh=refresh, rollback=lambda: None)
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(products=products, placed=placed, client=TestClient(app))
    app.dependency_overrides.pop(get_db, None)


def _order(shop, items):
    return shop.client.post("/api/orders", json={**CUSTOMER, "items": items})


def test_quantity_is_priced_and_taken_from_stock(shop):
    r = _order(shop, [{"product_id": 7, "quantity": 2}, {"product_id": 8, "quantity": 4}])
    assert r.status_code == 200
    assert r.json()["total_amount"] == 2 * 45_000.0 + 4 * 2_500.0
    assert shop.products[7].stock == 1 and shop.products[8].stock == 6


def test_default_quantity_is_one(shop):
    r = _order(shop, [{"product_id": 7}])
    assert r.status_code == 200 and r.json()["total_amount"] == 45_000.0


def test_exactly_the_stock_on_hand_is_allowed(shop):
    assert _order(shop, [{"product_id": 7, "quantity": 3}]).status_code == 200
    assert shop.products[7].stock == 0


def test_more_than_stock_is_refused_and_stock_unchanged(shop):
    r = _order(shop, [{"product_id": 7, "quantity": 4}])
    assert r.status_code == 409 and "Only 3 left" in r.json()["detail"]
    assert shop.products[7].stock == 3 and shop.placed == []


def test_same_product_twice_is_added_together(shop):
    r = _order(shop, [{"product_id": 7, "quantity": 2}, {"product_id": 7, "quantity": 2}])
    assert r.status_code == 409          # 4 > 3 in stock


@pytest.mark.parametrize("qty", [0, -1, 101, 10**9])
def test_nonsense_quantity_is_refused(shop, qty):
    assert _order(shop, [{"product_id": 7, "quantity": qty}]).status_code == 422
    assert shop.products[7].stock == 3


def test_price_comes_from_the_database_not_the_client(shop):
    r = _order(shop, [{"product_id": 8, "quantity": 2, "price": 1}])
    assert r.json()["total_amount"] == 5_000.0
