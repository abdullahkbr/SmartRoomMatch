"""Product discounts against real PostgreSQL: the CRUD routes, the database constraints, product deletion and a reseed."""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import orders as orders_api
from app.config import get_settings
from app.db.models import Order, Product, ProductDiscount
from app.db.session import Base, get_db
from app.main import app
from app.security.admin_auth import issue_token


@pytest.fixture(scope="module")
def engine():
    url = get_settings().DATABASE_URL
    if os.environ.get("ROOMFIT_SKIP_PG_TESTS") or not url.startswith("postgresql"):
        pytest.skip("PostgreSQL tests not requested")
    base = create_engine(url, connect_args={"connect_timeout": 3})
    schema = "it_disc_" + secrets.token_hex(4)
    try:
        with base.begin() as c:
            c.execute(text(f'CREATE SCHEMA "{schema}"'))
    except Exception as exc:
        base.dispose()
        pytest.skip(f"cannot create a test schema ({type(exc).__name__})")
    eng = create_engine(url, connect_args={"connect_timeout": 3,
                                           "options": f"-csearch_path={schema} -clock_timeout=20000"})
    try:
        with eng.connect() as c:
            assert c.execute(text("select current_schema()")).scalar() == schema
        Base.metadata.create_all(eng, tables=[Product.__table__, ProductDiscount.__table__, Order.__table__])
        with eng.connect() as c:
            for table in ("products", "product_discounts", "orders"):
                assert c.execute(text(
                    "select n.nspname from pg_class k join pg_namespace n on n.oid = k.relnamespace "
                    "where k.oid = to_regclass(:t)"), {"t": table}).scalar() == schema
        yield eng
    finally:
        eng.dispose()
        with base.begin() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base.dispose()


def _product(name, price=50000.0, stock=5, hidden=False):
    return Product(name=name, category="Living Room", subcategory="sofas", price=price, tags=[],
                   image_url="x.png", stock=stock, is_hidden=hidden)


@pytest.fixture
def shop(engine, monkeypatch):
    with engine.begin() as c:
        c.execute(text("TRUNCATE orders, products RESTART IDENTITY CASCADE"))
    with Session(engine) as s:
        rows = [_product("Sofa"), _product("Bed", 80000.0, stock=0), _product("Secret", 1000.0, hidden=True)]
        s.add_all(rows)
        s.commit()
        ids = [r.id for r in rows]

    def override():
        session = Session(engine)
        try:
            yield session
        finally:
            session.close()

    monkeypatch.setattr(get_settings(), "ADMIN_PASSWORD", "test-only-password")
    monkeypatch.setattr(orders_api, "send_order_confirmation", lambda o: True)
    app.dependency_overrides[get_db] = override
    client = TestClient(app)                      # no "with": the app's startup never runs
    auth = {"Authorization": f"Bearer {issue_token()[0]}"}
    yield SimpleNamespace(engine=engine, client=client, auth=auth, sofa=ids[0], bed=ids[1], secret=ids[2])
    app.dependency_overrides.pop(get_db, None)


def _add(shop, product_id=None, **extra):
    body = {"product_id": product_id or shop.sofa, "discount_type": "percent", "value": 20, **extra}
    return shop.client.post("/api/admin/discounts", json=body, headers=shop.auth)


def _patch(shop, discount_id, **body):
    return shop.client.patch(f"/api/admin/discounts/{discount_id}", json=body, headers=shop.auth)


def _active(shop):
    return shop.client.get("/api/discounts/active").json()


def _count(shop):
    with Session(shop.engine) as s:
        return s.query(ProductDiscount).count()


def _iso(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


def test_create_list_and_public_offer(shop):
    r = _add(shop)
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["status"], body["original_price"], body["sale_price"], body["label"]) == (
        "active", 50000.0, 40000.0, "20% OFF")
    listed = shop.client.get("/api/admin/discounts", headers=shop.auth).json()
    assert [d["id"] for d in listed] == [body["id"]]
    offer = _active(shop)[0]
    assert (offer["product_id"], offer["sale_price"], offer["saved"], offer["in_stock"]) == (
        shop.sofa, 40000.0, 10000.0, True)


def test_one_discount_per_product(shop):
    assert _add(shop).status_code == 201
    again = _add(shop, value=5, is_active=False)
    assert again.status_code == 409 and "already has a discount" in again.json()["detail"]
    with Session(shop.engine) as s:                      # the database itself refuses, too
        s.add(ProductDiscount(product_id=shop.sofa, discount_type="percent", value=1))
        with pytest.raises(IntegrityError):
            s.commit()


@pytest.mark.parametrize("values", [
    {"discount_type": "bogus", "value": 1},
    {"discount_type": "fixed", "value": 0},
    {"discount_type": "percent", "value": 101},
    {"discount_type": "fixed", "value": 1, "starts_at": datetime(2027, 1, 2, tzinfo=timezone.utc),
     "ends_at": datetime(2027, 1, 1, tzinfo=timezone.utc)},
])
def test_database_constraints(shop, values):
    with Session(shop.engine) as s:
        s.add(ProductDiscount(product_id=shop.sofa, **values))
        with pytest.raises(IntegrityError):
            s.commit()


@pytest.mark.parametrize("extra,code", [
    ({"value": 101}, 400), ({"value": 100}, 400), ({"value": 0}, 422), ({"value": "1.005"}, 422),
    ({"discount_type": "fixed", "value": 50001}, 400), ({"discount_type": "bogus"}, 400),
    ({"starts_at": "2027-01-01T00:00:00"}, 422),                      # no timezone
    ({"starts_at": "2027-01-02T00:00:00Z", "ends_at": "2027-01-01T00:00:00Z"}, 400),
    ({"code": "SAVE10"}, 422),
])
def test_bad_input_is_refused_and_nothing_is_stored(shop, extra, code):
    assert _add(shop, **extra).status_code == code
    assert _count(shop) == 0


def test_unknown_product_and_discount(shop):
    assert _add(shop, product_id=999999).status_code == 404
    assert _patch(shop, 999999, is_active=False).status_code == 404
    assert shop.client.delete("/api/admin/discounts/999999", headers=shop.auth).status_code == 404


def test_deactivate_activate_edit_and_delete(shop):
    did = _add(shop).json()["id"]
    assert _patch(shop, did, is_active=False).json()["status"] == "inactive"
    assert _active(shop) == []
    assert _patch(shop, did, is_active=True).json()["status"] == "active"
    edited = _patch(shop, did, discount_type="fixed", value=1500).json()
    assert (edited["sale_price"], edited["label"]) == (48500.0, "Rs. 1,500 OFF")
    assert _patch(shop, did, value=60000).status_code == 400
    assert _patch(shop, did, product_id=shop.bed).status_code == 422   # the product cannot be moved
    assert shop.client.delete(f"/api/admin/discounts/{did}", headers=shop.auth).status_code == 204
    assert _count(shop) == 0


def test_dates_schedule_expire_and_can_be_cleared(shop):
    did = _add(shop, starts_at=_iso(days=1), ends_at=_iso(days=2)).json()["id"]
    assert shop.client.get("/api/admin/discounts", headers=shop.auth).json()[0]["status"] == "scheduled"
    assert _active(shop) == []
    assert _patch(shop, did, starts_at=_iso(days=-2), ends_at=_iso(days=-1)).json()["status"] == "expired"
    assert _active(shop) == []
    assert _patch(shop, did, starts_at=None, ends_at=None).json()["status"] == "active"
    assert len(_active(shop)) == 1


def test_a_price_cut_below_the_discount_stops_it_but_it_can_still_be_switched_off(shop):
    did = _add(shop, discount_type="fixed", value=5000).json()["id"]
    with Session(shop.engine) as s:
        s.get(Product, shop.sofa).price = 4000.0
        s.commit()
    listed = shop.client.get("/api/admin/discounts", headers=shop.auth).json()[0]
    assert (listed["status"], listed["sale_price"]) == ("not_applicable", None)
    assert _active(shop) == []
    assert _patch(shop, did, is_active=False).status_code == 200
    assert _patch(shop, did, is_active=True).status_code == 400


def test_public_list_skips_hidden_products_and_flags_out_of_stock(shop):
    assert _add(shop, product_id=shop.secret).status_code == 201
    assert _add(shop, product_id=shop.bed).status_code == 201
    assert [(o["product_id"], o["in_stock"]) for o in _active(shop)] == [(shop.bed, False)]


def test_deleting_the_product_through_the_admin_removes_its_discount(shop):
    _add(shop)
    _add(shop, product_id=shop.bed)
    assert shop.client.delete(f"/api/admin/products/{shop.sofa}", headers=shop.auth).status_code == 204
    with Session(shop.engine) as s:
        assert [d.product_id for d in s.query(ProductDiscount).all()] == [shop.bed]


def test_a_reseed_cannot_hand_a_discount_to_a_new_product(shop):
    _add(shop)
    with shop.engine.begin() as c:                     # the statement seed.py runs for --reset
        c.execute(text("TRUNCATE TABLE products RESTART IDENTITY CASCADE"))
    with Session(shop.engine) as s:
        new = _product("Something else")
        s.add(new)
        s.commit()
        assert new.id == shop.sofa                     # same id again...
    assert _count(shop) == 0 and _active(shop) == []   # ...and no discount came with it


# ── Cart quote and order creation ──────────────────────────────────────────

CUSTOMER = {"customer_name": "Test Buyer", "customer_email": "b@example.com", "customer_phone": "03001234567",
            "shipping_address": "House 1, Street 2, Lahore", "payment_method": "cod"}


def _quote(shop, *items):
    return shop.client.post("/api/discounts/quote",
                            json={"items": [{"product_id": p, "quantity": q} for p, q in items]})


def _order(shop, *items, **extra):
    return shop.client.post("/api/orders", json={
        **CUSTOMER, "items": [{"product_id": p, "quantity": q} for p, q in items], **extra})


def _restock(shop):
    with Session(shop.engine) as s:
        s.get(Product, shop.bed).stock = 5
        s.commit()


def test_the_quote_and_the_order_agree(shop):
    _restock(shop)
    _add(shop)                                                   # 20% off the 50,000 sofa
    q = _quote(shop, (shop.sofa, 2), (shop.bed, 1)).json()
    assert (q["subtotal"], q["discount"], q["total"], q["complete"]) == (180000.0, 20000.0, 160000.0, True)
    assert [(l["original_price"], l["price"], l["label"]) for l in q["lines"]] == [
        (50000.0, 40000.0, "20% OFF"), (80000.0, 80000.0, None)]
    r = _order(shop, (shop.sofa, 2), (shop.bed, 1), expected_total=q["total"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["total_amount"], body["discount_code"], body["discount_amount"]) == (160000.0, None, None)
    assert body["items"][0] == {"product_id": shop.sofa, "name": "Sofa", "price": 40000.0, "quantity": 2,
                                "original_price": 50000.0}
    assert "original_price" not in body["items"][1]


def test_a_discount_that_ends_before_the_order_refuses_it_and_keeps_the_stock(shop):
    did = _add(shop).json()["id"]
    shown = _quote(shop, (shop.sofa, 1)).json()["total"]
    _patch(shop, did, is_active=False)
    r = _order(shop, (shop.sofa, 1), expected_total=shown)
    assert r.status_code == 409 and r.json() == {"detail": orders_api.PRICES_CHANGED}
    with Session(shop.engine) as s:
        assert s.query(Order).count() == 0 and s.get(Product, shop.sofa).stock == 5


def test_an_expired_or_inactive_discount_is_not_charged(shop):
    _add(shop, starts_at=_iso(days=-2), ends_at=_iso(days=2), is_active=False)
    assert _quote(shop, (shop.sofa, 1)).json()["total"] == 50000.0
    assert _order(shop, (shop.sofa, 1)).json()["total_amount"] == 50000.0


def test_an_order_keeps_its_price_after_the_discount_is_removed(shop):
    did = _add(shop).json()["id"]
    order_id = _order(shop, (shop.sofa, 1)).json()["id"]
    shop.client.delete(f"/api/admin/discounts/{did}", headers=shop.auth)
    with Session(shop.engine) as s:
        assert s.get(Order, order_id).total_amount == 40000.0


def test_the_quote_marks_a_cart_it_cannot_fully_price(shop):
    q = _quote(shop, (shop.sofa, 1), (shop.secret, 1), (999999, 1)).json()
    assert (q["complete"], q["total"], len(q["lines"])) == (False, 50000.0, 1)
    assert _quote(shop).status_code == 422
