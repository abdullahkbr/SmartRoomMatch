"""Auto-arrange tests: physical fit, room rules and determinism."""

import json
from pathlib import Path

import pytest

from app.services.layout_service import (
    FRONT_CLEARANCE_M,
    WALL_BACKED,
    WALL_SNAP_M,
    LayoutService,
    Opening,
    Product,
    Zone,
    back_gap,
    inside,
    overlaps,
)

ROOM = (4.0, 5.0, 3.0)


def _p(pid, sub, w, d, h=0.8, category="Bedroom", price=10_000):
    return Product(pid, f"{sub}-{pid}", category, sub, price, w, d, h)


CATALOG = [
    _p(1, "beds", 1.6, 2.0, 1.1),
    _p(2, "nightstands", 0.5, 0.4, 0.58),
    _p(3, "nightstands", 0.45, 0.4, 0.55),
    _p(4, "wardrobes", 1.5, 0.6, 2.1),
    _p(5, "end_tables", 0.5, 0.5, 0.55),
    _p(6, "sofas", 2.2, 0.95, 0.8, category="Living Room"),
]


def _arrange(zones, products=CATALOG, openings=None, **kw):
    return LayoutService().arrange(ROOM, zones, products, openings=openings, **kw)


def _rects(result):
    out = []
    for p in result.placements:
        out.append((p, p.rect))
    return out


def test_items_stay_inside_their_zone_and_the_room_without_overlap():
    zones = [Zone("Z1", 0.0, 0.0, 4.0, 3.0), Zone("Z2", 0.2, 3.4, 3.0, 1.5)]
    result = _arrange(zones)
    assert result.placements
    by_id = {z.id: z for z in zones}
    rects = _rects(result)
    for placement, rect in rects:
        assert inside(rect, by_id[placement.zone_id].rect)
        assert inside(rect, (0.0, 0.0, ROOM[0], ROOM[1]))
    for i, (_, a) in enumerate(rects):
        for _, b in rects[i + 1:]:
            assert not overlaps(a, b)


def test_wall_pieces_back_onto_a_wall():
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)])
    walls = [p for p in result.placements if p.product.subcategory in WALL_BACKED]
    assert walls, "the bed or wardrobe should have been placed"
    for p in walls:
        assert back_gap(p.rect, p.rotation_deg, ROOM[:2]) <= WALL_SNAP_M + 1e-6


def test_bed_keeps_walking_space_at_its_foot():
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)])
    [bed] = [p for p in result.placements if p.product.subcategory == "beds"]
    from app.services.layout_service import front_clearance
    clear = front_clearance(bed.rect, bed.rotation_deg, FRONT_CLEARANCE_M)
    for other in result.placements:
        if other is not bed:
            assert not overlaps(clear, other.rect)


def test_nightstands_stand_beside_the_bed():
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)])
    [bed] = [p for p in result.placements if p.product.subcategory == "beds"]
    stands = [p for p in result.placements if p.product.subcategory == "nightstands"]
    assert stands
    b = bed.rect
    sides_on_x = bed.rotation_deg % 180 == 0
    for s in stands:
        r = s.rect
        if sides_on_x:
            side_gap = max(b[0] - r[2], r[0] - b[2])
            alongside = r[1] < b[3] and b[1] < r[3]
        else:
            side_gap = max(b[1] - r[3], r[1] - b[3])
            alongside = r[0] < b[2] and b[0] < r[2]
        assert alongside and -1e-6 <= side_gap <= 0.1 + 1e-6


def test_a_room_gets_one_bed_however_many_zones():
    zones = [Zone("Z1", 0.0, 0.0, 4.0, 2.4), Zone("Z2", 0.0, 2.6, 4.0, 2.4)]
    result = _arrange(zones)
    assert sum(p.product.subcategory == "beds" for p in result.placements) == 1


def test_a_too_small_zone_gets_nothing():
    tiny = Zone("Z9", 1.0, 1.0, 0.3, 0.3)
    result = _arrange([tiny])
    assert result.placements == []
    assert result.unfilled_zones == ["Z9"]


def test_nothing_stands_in_a_door_swing():
    door = Opening("door", "back", 1.0, 0.0, 1.0, 2.1)
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)], openings=[door])
    swing = (1.0, 0.0, 2.0, 1.0)
    for p in result.placements:
        assert not overlaps(p.rect, swing)


def test_tall_pieces_do_not_block_windows():
    window = Opening("window", "back", 0.0, 1.0, 4.0, 1.2)
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)], openings=[window])
    for p in result.placements:
        if p.product.height_m >= 1.0:
            assert p.rect[1] >= 0.4 - 1e-6


def test_same_input_gives_the_same_layout():
    zones = [Zone("Z1", 0.0, 0.0, 4.0, 3.0), Zone("Z2", 0.0, 3.2, 4.0, 1.8)]
    sim = {1: 0.3, 2: 0.25, 3: 0.2, 4: 0.28, 5: 0.1, 6: 0.31}
    a = _arrange(zones, similarity=sim).to_dict()
    b = _arrange(list(reversed(zones)), products=list(reversed(CATALOG)), similarity=sim).to_dict()
    assert a == b


def test_excluded_products_are_never_placed():
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)], exclude_product_ids=[1])
    assert all(p.product.id != 1 for p in result.placements)


def test_placement_dict_uses_centre_coordinates():
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)], products=[CATALOG[5]])
    [d] = result.to_dict()["placements"]      # one sofa per zone
    assert d["placement_id"] == "f1" and d["zone_id"] == "Z1"
    p = result.placements[0]
    assert d["x"] == pytest.approx((p.rect[0] + p.rect[2]) / 2, abs=1e-3)
    assert {"product_id", "price", "rotation_deg", "width_m", "depth_m", "height_m"} <= d.keys()


# ── Catalogue dimensions ──────────────────────────────────────────────────

MANIFEST = Path(__file__).resolve().parents[1] / "storage" / "catalog_manifest.json"


@pytest.mark.skipif(not MANIFEST.exists(), reason="catalog manifest not built")
def test_every_catalog_product_has_positive_dimensions():
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert entries
    for e in entries:
        assert e["width_cm"] > 0 and e["depth_cm"] > 0 and e["height_cm"] > 0, e["slug"]


def test_no_nightstands_without_a_bed():
    no_beds = [p for p in CATALOG if p.subcategory != "beds"]
    result = _arrange([Zone("Z1", 0.0, 0.0, 4.0, 5.0)], products=no_beds)
    assert all(p.product.subcategory != "nightstands" for p in result.placements)


# ── Showcase: the scanner's recommendations, one per empty zone ──────────

SOFAS = [
    _p(21, "sofas", 2.0, 0.9, 0.8, category="Living Room"),
    _p(22, "sofas", 1.9, 0.9, 0.8, category="Living Room"),
    _p(23, "sofas", 1.8, 0.85, 0.8, category="Living Room"),
]
THREE_ZONES = [Zone("Z1", 0.0, 0.0, 2.4, 1.6), Zone("Z2", 0.0, 2.0, 2.4, 1.4),
               Zone("Z3", 0.0, 3.6, 2.4, 1.3)]


def test_showcase_puts_a_different_recommendation_in_every_zone():
    result = _arrange(THREE_ZONES, products=SOFAS + CATALOG, ranked_ids=[21, 22, 23])
    ids = [p.product.id for p in result.placements]
    # Three zones, three sofas — the whole-room "one sofa" limit is lifted —
    # each a different product, and nothing outside the recommendations.
    assert sorted(ids) == [21, 22, 23]
    assert {p.zone_id for p in result.placements} == {"Z1", "Z2", "Z3"}
    assert not result.unfilled_zones


def test_showcase_gives_the_largest_zone_the_top_recommendation():
    result = _arrange(THREE_ZONES, products=SOFAS, ranked_ids=[23, 21, 22])
    largest = max(THREE_ZONES, key=lambda z: z.area).id
    [first] = [p for p in result.placements if p.zone_id == largest]
    assert first.product.id == 23


def test_showcase_does_not_repeat_a_piece_when_recommendations_run_out():
    result = _arrange(THREE_ZONES, products=SOFAS, ranked_ids=[21])
    assert [p.product.id for p in result.placements] == [21]
    assert len(result.unfilled_zones) == 2


def test_showcase_places_requested_nightstands_without_a_bed():
    result = _arrange([Zone("Z1", 0.0, 0.0, 1.0, 1.0)], ranked_ids=[2, 3])
    assert [p.product.subcategory for p in result.placements] == ["nightstands"]
