"""Grouped arrangement: every zone, every suitable type, several pieces per zone."""

from collections import Counter
from types import SimpleNamespace

import math

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import layout as layout_api
from app.core.error_handlers import register_error_handlers
from app.db.session import get_db
from app.services.layout_service import (
    COMPANIONS, FRONT_CLEARANCE_M, NEEDS_FRONT_CLEARANCE, TALL_M, LayoutService, Opening,
    Product, Zone, anchor_order, door_swings, front_clearance, inside, overlaps,
)

ROOM = (4.2, 4.8, 3.0)
svc = LayoutService()


def _p(pid, sub, w, d, h=0.8, category="Bedroom", dims="model_measured", price=10_000.0):
    return Product(pid, f"{sub}-{pid}", category, sub, price, w, d, h, dims_source=dims)


BEDROOM = [
    _p(1, "beds", 1.6, 2.1, 1.1),
    _p(2, "beds", 1.9, 2.2, 1.2),
    _p(3, "nightstands", 0.45, 0.4, 0.55),
    _p(4, "nightstands", 0.5, 0.45, 0.6),
    _p(5, "wardrobes", 1.2, 0.6, 2.0),
    _p(6, "chest_of_drawers", 0.9, 0.45, 0.8),
    _p(7, "desks", 1.2, 0.6, 0.75, category="Office"),
    _p(8, "office_chairs", 0.6, 0.6, 1.0, category="Office"),
    _p(9, "accent_chairs", 0.75, 0.75, 0.8, category="Living Room"),
    _p(10, "end_tables", 0.45, 0.45, 0.55, category="Living Room"),
]


def _check_layout(result, zones, room=ROOM, openings=()):
    """Every placement inside its zone and the room, no overlaps, no blocked door."""
    by_id = {z.id: z for z in zones}
    rects = [p.rect for p in result.placements]
    swings = door_swings(list(openings), room[:2])
    for p in result.placements:
        assert inside(p.rect, by_id[p.zone_id].rect), p
        assert inside(p.rect, (0, 0, room[0], room[1])), p
        assert p.product.height_m <= room[2]
        for s in swings:
            assert not overlaps(p.rect, s)
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not overlaps(a, b)
    # Walking space in front of beds and storage stays clear of other pieces.
    for p in result.placements:
        if p.product.subcategory in NEEDS_FRONT_CLEARANCE:
            strip = front_clearance(p.rect, p.rotation_deg, FRONT_CLEARANCE_M)
            for q in result.placements:
                if q is not p:
                    assert not overlaps(strip, q.rect), (p.product.name, q.product.name)


def test_large_zone_gets_a_set_not_a_single_item():
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 3.0)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    subs = Counter(p.product.subcategory for p in r.placements)
    assert subs["beds"] == 1 and subs["nightstands"] == 2
    _check_layout(r, zones)


def test_every_zone_is_evaluated_and_types_differ_by_space():
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 2.6), Zone("Z2", 0.0, 3.4, 1.5, 1.4), Zone("Z3", 3.0, 3.6, 1.2, 1.2)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    filled = {p.zone_id for p in r.placements}
    assert filled | set(r.unfilled_zones) == {"Z1", "Z2", "Z3"}
    assert len(filled) >= 2
    # Small spaces get smaller types than the bed in Z1.
    assert all(p.product.subcategory != "beds" for p in r.placements if p.zone_id != "Z1")
    _check_layout(r, zones)


def test_types_from_other_rooms_are_considered_automatically():
    # Only space for a desk set: a desk and its chair, from the Office range.
    zones = [Zone("Z1", 0.0, 0.0, 1.4, 1.5)]
    r = svc.arrange_groups(ROOM, zones, [p for p in BEDROOM if p.subcategory not in {"beds", "wardrobes"}],
                           room_type="Bedroom")
    subs = {p.product.subcategory for p in r.placements}
    assert "desks" in subs and "office_chairs" in subs
    chair = next(p for p in r.placements if p.product.subcategory == "office_chairs")
    desk = next(p for p in r.placements if p.product.subcategory == "desks")
    # The chair is in front of the desk and faces it.
    assert (chair.rotation_deg - desk.rotation_deg) % 360 == 180
    _check_layout(r, zones)


def test_zone_that_fits_one_item_gets_one():
    zones = [Zone("Z1", 0.0, 0.0, 0.8, 0.8)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    assert len(r.placements) == 1
    _check_layout(r, zones)


def test_zone_that_fits_nothing_is_reported_not_forced():
    zones = [Zone("Z1", 1.0, 1.0, 0.35, 0.35)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    assert r.placements == [] and r.unfilled_zones == ["Z1"]
    assert r.reasons["Z1"].startswith("Nothing fits this 35 cm × 35 cm space")


def test_rotation_lets_a_bed_fit_a_deep_zone():
    # 2.1 m long bed in a zone 1.8 wide x 2.4 deep: fits only lengthways in z.
    zones = [Zone("Z1", 0.0, 0.0, 1.8, 2.4)]
    long_bed = [_p(1, "beds", 2.1, 1.6, 1.0)]       # width 2.1 along x unturned: too wide
    r = svc.arrange_groups(ROOM, zones, long_bed, room_type="Bedroom")
    assert len(r.placements) == 1 and r.placements[0].rotation_deg % 180 == 90
    _check_layout(r, zones)


def test_door_swing_is_respected():
    door = Opening("door", "back", 0.0, 0.0, 1.0, 2.0)
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 3.0)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom", openings=[door])
    assert r.placements
    _check_layout(r, zones, openings=[door])


def test_estimated_sizes_are_not_trusted_to_the_centimetre():
    zones = [Zone("Z1", 0.0, 0.0, 0.8, 0.8)]
    exact = [_p(1, "accent_chairs", 0.79, 0.79, dims="estimated")]
    r = svc.arrange_groups(ROOM, zones, exact, room_type="Living Room")
    assert r.placements == []                        # 5 % margin: 0.83 > 0.8
    ok = [_p(1, "accent_chairs", 0.79, 0.79, dims="model_measured")]
    assert len(svc.arrange_groups(ROOM, zones, ok, room_type="Living Room").placements) == 1


def test_estimated_piece_keeps_its_own_size_when_placed():
    zones = [Zone("Z1", 0.0, 0.0, 2.0, 2.0)]
    r = svc.arrange_groups(ROOM, zones, [_p(1, "accent_chairs", 0.7, 0.7, dims="estimated")], room_type="Living Room")
    x0, z0, x1, z1 = r.placements[0].rect
    assert abs((x1 - x0) - 0.7) < 1e-9 and abs((z1 - z0) - 0.7) < 1e-9     # never stretched


def test_unseen_floor_gets_only_low_pieces():
    zones = [Zone("Z1", 0.0, 3.6, 4.2, 1.2, source="assumed")]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    assert all(p.product.height_m < TALL_M for p in r.placements)


def test_no_duplicate_products_except_matching_pairs():
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 2.6), Zone("Z2", 0.0, 3.0, 4.2, 1.8)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    counts = Counter(p.product.id for p in r.placements)
    for pid, n in counts.items():
        if n > 1:
            sub = next(p.product.subcategory for p in r.placements if p.product.id == pid)
            assert any(sub == t and k > 1 for comps in COMPANIONS.values() for t, k in comps), sub
    assert len({p.placement_id for p in r.placements}) == len(r.placements)


def test_one_bed_per_room_across_zones():
    zones = [Zone("Z1", 0.0, 0.0, 2.1, 4.8), Zone("Z2", 2.1, 0.0, 2.1, 4.8)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom")
    assert sum(p.product.subcategory == "beds" for p in r.placements) == 1


def test_zone_edit_changes_the_result():
    small = svc.arrange_groups(ROOM, [Zone("Z1", 0.0, 0.0, 1.0, 1.0)], BEDROOM, room_type="Bedroom")
    big = svc.arrange_groups(ROOM, [Zone("Z1", 0.0, 0.0, 4.2, 3.0)], BEDROOM, room_type="Bedroom")
    assert "beds" not in {p.product.subcategory for p in small.placements}
    assert "beds" in {p.product.subcategory for p in big.placements}


def test_deterministic():
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 2.6), Zone("Z2", 0.0, 3.4, 1.5, 1.4)]
    a = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom").to_dict()
    b = svc.arrange_groups(ROOM, zones, list(reversed(BEDROOM)), room_type="Bedroom").to_dict()
    assert a == b


def test_anchor_order_follows_the_room_and_keeps_every_type():
    by_type = {}
    for p in BEDROOM:
        by_type.setdefault(p.subcategory, []).append(p)
    order = anchor_order("Bedroom", by_type)
    assert order[0] == "beds"
    assert "nightstands" not in order              # companions are not anchors
    assert set(order) >= {"beds", "wardrobes", "desks", "chest_of_drawers", "accent_chairs"}


# ── API ───────────────────────────────────────────────────────────────────

class _Query:
    def __init__(self, rows): self.rows = rows
    def filter(self, *_a, **_k): return self
    def all(self): return self.rows


def _row(p: Product):
    return SimpleNamespace(id=p.id, name=p.name, category=p.category, subcategory=p.subcategory,
                           price=p.price, width_cm=p.width_m * 100, depth_cm=p.depth_m * 100,
                           height_cm=p.height_m * 100, model_url=None, image_url="./x.png",
                           dims_source=p.dims_source)


@pytest.fixture
def client():
    rows = [_row(p) for p in BEDROOM] + [SimpleNamespace(
        id=99, name="No size", category="Bedroom", subcategory="beds", price=1.0, width_cm=None,
        depth_cm=None, height_cm=None, model_url=None, image_url="./x.png", dims_source=None)]
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(layout_api.router)
    app.dependency_overrides[get_db] = lambda: SimpleNamespace(query=lambda *_: _Query(rows))
    return TestClient(app)


BODY = {"upload_id": "ab" * 16, "room": {"width": 4.2, "length": 4.8, "height": 3.0},
        "zones": [{"id": "Z1", "x": 0, "z": 0, "width_m": 4.2, "depth_m": 2.6},
                  {"id": "Z2", "x": 3.8, "z": 4.4, "width_m": 0.4, "depth_m": 0.4}]}


def test_groups_mode_returns_sets_and_reasons(client):
    res = client.post("/api/layout/auto", json={**BODY, "mode": "groups", "category": "Bedroom"})
    assert res.status_code == 200, res.text
    body = res.json()
    z1 = [p for p in body["placements"] if p["zone_id"] == "Z1"]
    assert len(z1) >= 3
    assert body["unfilled_zones"] == ["Z2"] and "Z2" in body["zone_reasons"]
    assert all(p["product_id"] != 99 for p in body["placements"])     # no size, never placed
    total = sum(p["price"] for p in body["placements"])
    assert total == pytest.approx(10_000.0 * len(body["placements"]))


def test_default_mode_is_unchanged_for_existing_callers(client):
    res = client.post("/api/layout/auto", json=BODY)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"placements", "unfilled_zones", "zone_reasons"}
    assert body["zone_reasons"] == {}


def test_fixed_piece_at_any_angle_reserves_its_turned_box():
    """A piece the shopper turned to 45 degrees keeps the box around it free."""
    from app.api.layout import FixedPlacementIn, _fixed
    f = FixedPlacementIn(placement_id="p1", product_id=1, subcategory="sofas", zone_id="Z1",
                         x=2.0, z=2.0, rotation_deg=45, width_m=2.0, depth_m=1.0, height_m=0.8)
    placed = _fixed(f)
    x0, z0, x1, z1 = placed.rect
    side = (2.0 + 1.0) * math.sqrt(0.5)
    assert x1 - x0 == pytest.approx(side) and z1 - z0 == pytest.approx(side)
    assert placed.rotation_deg in (0, 90)          # faces the nearest quarter turn
    q = _fixed(f.model_copy(update={"rotation_deg": 90}))
    assert q.rect == pytest.approx((1.5, 1.0, 2.5, 3.0))


# ── Nothing in front of windows or doors ────────────────────────────────────

def test_no_piece_of_any_height_stands_in_front_of_a_window():
    """Low pieces (a desk, a chest) are kept off the window strip too, not only tall ones."""
    from app.services.layout_service import WINDOW_DEPTH_M, window_strips
    window = Opening("window", "right", 0.5, 0.2, 3.5, 2.4)
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 4.8)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom", openings=[window])
    strips = window_strips([window], ROOM[:2])
    assert strips == [(ROOM[0] - WINDOW_DEPTH_M, 0.5, ROOM[0], 4.0)]
    assert r.placements
    for p in r.placements:
        assert not overlaps(p.rect, strips[0]), p.product.name
    _check_layout(r, zones, openings=[window])


def test_the_floor_in_front_of_a_narrow_door_stays_clear():
    from app.services.layout_service import DOOR_CLEAR_M
    door = Opening("door", "back", 1.0, 0.0, 0.7, 2.0)
    assert door_swings([door], ROOM[:2]) == [(1.0, 0.0, 1.7, DOOR_CLEAR_M)]
    zones = [Zone("Z1", 0.0, 0.0, 4.2, 4.8)]
    r = svc.arrange_groups(ROOM, zones, BEDROOM, room_type="Bedroom", openings=[door])
    _check_layout(r, zones, openings=[door])
