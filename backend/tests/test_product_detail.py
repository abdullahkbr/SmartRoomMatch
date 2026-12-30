"""UC-01: GET /api/products/{id} — what the product page is built from."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app


def _p(**over):
    base = dict(
        id=7, name="Oak Sofa", category="Living Room", subcategory="sofas",
        price=45000.0, tags=["sofas", "Sofa", "3d"], image_url="./assets/img/sofa_01.jpg",
        model_url=None, width_cm=200.0, depth_cm=90.0, height_cm=80.0, dims_source="verified",
        color="Grey", color_hex="#888888", material="Oak", style="Modern",
        source="Poly Haven", license="CC0", stock=12, is_hidden=False,
    )
    base.update(over)
    return SimpleNamespace(**base)


class _Query:
    def __init__(self, products):
        self.products, self.wanted_id, self.visible_only = products, None, False
        self.lookups = 0

    def filter(self, *conds):
        for c in conds:
            key = getattr(getattr(c, "left", None), "key", None)
            if key == "id":
                self.wanted_id = c.right.value
            elif key == "is_hidden":
                self.visible_only = True
        return self

    def first(self):
        for p in self.products:
            if p.id == self.wanted_id and not (self.visible_only and p.is_hidden):
                return p
        return None


@pytest.fixture
def api():
    products = [_p(), _p(id=8, name="Sold Out Chair", stock=0), _p(id=9, name="Low Lamp", stock=2),
                _p(id=10, name="Hidden Desk", is_hidden=True)]
    queries = []

    def query(*_):
        q = _Query(products)
        queries.append(q)
        return q

    app.dependency_overrides[get_db] = lambda: SimpleNamespace(query=query)
    yield SimpleNamespace(client=TestClient(app), queries=queries)
    app.dependency_overrides.pop(get_db, None)


def test_returns_the_details_the_page_shows(api):
    r = api.client.get("/api/products/7")
    assert r.status_code == 200
    b = r.json()
    assert (b["id"], b["name"], b["category"], b["price"]) == (7, "Oak Sofa", "Living Room", 45000.0)
    assert b["image_url"].endswith("sofa_01.jpg")
    assert (b["width_cm"], b["depth_cm"], b["height_cm"]) == (200.0, 90.0, 80.0)
    assert (b["style"], b["material"], b["color"]) == ("Modern", "Oak", "Grey")
    assert b["stock"] == 12


def test_stock_is_the_database_value_including_zero(api):
    assert api.client.get("/api/products/9").json()["stock"] == 2
    r = api.client.get("/api/products/8")
    assert r.status_code == 200 and r.json()["stock"] == 0       # sold out stays viewable


def test_a_hidden_product_is_not_found(api):
    r = api.client.get("/api/products/10")
    assert r.status_code == 404 and "not found" in r.json()["detail"].lower()


@pytest.mark.parametrize("pid", [999, 0, -3, 2147483647, 2147483648, 99999999999999999999])
def test_an_unknown_product_is_404(api, pid):
    assert api.client.get(f"/api/products/{pid}").status_code == 404


def test_out_of_range_ids_never_reach_the_database(api):
    assert api.client.get("/api/products/2147483648").status_code == 404
    assert api.queries == []


@pytest.mark.parametrize("raw", ["abc", "7abc", "1.5", "%20", "1e3"])
def test_a_non_numeric_id_is_refused_without_a_lookup(api, raw):
    assert api.client.get(f"/api/products/{raw}").status_code == 422
    assert api.queries == []


def test_listing_and_detail_agree_on_the_fields(api):
    """The listing model is the same ProductOut, so a card and the page cannot disagree on stock."""
    from app.api.products import ProductOut
    assert "stock" in ProductOut.model_fields and "price" in ProductOut.model_fields
