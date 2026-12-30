"""Per-zone fit and recommendations, zone-scoped arrangement, zone metadata and dimension provenance."""

import json
import math
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import layout as layout_api
from app.api.admin import ProductPatch
from app.api.room3d import get_room3d_service, router as room3d_router
from app.core.error_handlers import register_error_handlers
from app.data.dimensions import (
    DIMS_ESTIMATED, DIMS_MODEL_MEASURED, ESTIMATED_SIZE_MARGIN, is_plausible_cm,
    source_for_manifest_entry,
)
from app.db.session import get_db
from app.services import room_3d_service as r3d
from app.services.image_processor import pixel_zones
from app.services.layout_service import (
    FIT_BLOCKED, FIT_OK, FIT_ROTATED, FIT_TOO_BIG_FOR_ROOM, FIT_TOO_BIG_FOR_ZONE,
    FIT_TOO_TALL, RECS_PER_TYPE, LayoutService, Opening, Placement, Product, Zone, inside, overlaps,
)
from app.services.room_analyser import RegionBox, RoomAnalyser

ROOM = (4.0, 5.0, 2.7)
UPLOAD_ID = "cd" * 16
svc = LayoutService()


def _p(pid, sub, w, d, h=0.8, dims=DIMS_MODEL_MEASURED, price=10_000.0):
    return Product(pid, f"{sub}-{pid}", "Living Room", sub, price, w, d, h, dims_source=dims)


# ── Fit verdicts ──────────────────────────────────────────────────────────

def test_a_piece_that_fits_the_zone_is_accepted():
    check = svc.check_fit(_p(1, "armchairs", 0.8, 0.8), Zone("Z1", 0.5, 1.0, 2.0, 2.0), ROOM)
    assert check.status == FIT_OK and check.fits and "to spare" in check.reason


def test_rotation_makes_a_long_piece_fit_a_deep_zone():
    # 2.0 wide x 0.9 deep cannot stand in a 1.0 wide x 2.5 deep zone unturned.
    check = svc.check_fit(_p(2, "sofas", 2.0, 0.9), Zone("Z1", 1.0, 1.0, 1.0, 2.5), ROOM)
    assert check.status == FIT_ROTATED and check.rotation_deg % 180 == 90


def test_too_wide_for_the_zone_either_way_round():
    check = svc.check_fit(_p(3, "sofas", 2.4, 1.0), Zone("Z1", 0.5, 0.5, 1.5, 1.5), ROOM)
    assert check.status == FIT_TOO_BIG_FOR_ZONE and not check.fits


def test_too_large_for_the_room_is_reported_as_such():
    check = svc.check_fit(_p(4, "sectionals", 5.5, 4.5), Zone("Z1", 0, 0, 4.0, 5.0), ROOM)
    assert check.status == FIT_TOO_BIG_FOR_ROOM


def test_taller_than_the_ceiling_is_rejected_before_anything_else():
    check = svc.check_fit(_p(5, "wardrobes", 1.0, 0.6, h=2.9), Zone("Z1", 0, 0, 4.0, 5.0), ROOM)
    assert check.status == FIT_TOO_TALL and "ceiling" in check.reason


def test_a_door_swing_blocks_an_otherwise_large_enough_zone():
    # The zone is exactly the door's swing square on the back wall.
    door = Opening("door", "back", 1.0, 0.0, 1.0, 2.0)
    check = svc.check_fit(_p(6, "end_tables", 0.5, 0.5), Zone("Z1", 1.0, 0.0, 1.0, 1.0), ROOM, [door])
    assert check.status == FIT_BLOCKED and "door" in check.reason


def test_estimated_sizes_get_a_margin_and_trusted_ones_do_not():
    zone = Zone("Z1", 0.5, 0.5, 1.0, 1.0)
    exact = 1.0 / (1.0 + ESTIMATED_SIZE_MARGIN / 2)   # inside the zone, inside the margin
    assert svc.check_fit(_p(7, "armchairs", exact, exact), zone, ROOM).fits
    estimated = _p(8, "armchairs", exact, exact, dims=DIMS_ESTIMATED)
    assert svc.check_fit(estimated, zone, ROOM).status == FIT_TOO_BIG_FOR_ZONE


# ── Per-zone recommendations ──────────────────────────────────────────────

CATALOG = [
    _p(10, "sofas", 2.2, 0.95),
    _p(11, "sofas", 1.8, 0.9),
    _p(12, "sofas", 1.6, 0.85),
    _p(13, "armchairs", 0.8, 0.8),
    _p(14, "end_tables", 0.5, 0.5, h=0.55),
    _p(15, "wardrobes", 1.2, 0.6, h=2.9),          # taller than the 2.7 m ceiling
]


def test_every_zone_gets_its_own_list_and_only_fitting_products():
    zones = [Zone("Z1", 0.0, 0.5, 2.5, 1.5), Zone("Z2", 3.0, 3.0, 0.9, 0.9)]
    out = {z["zone_id"]: z for z in svc.recommend_for_zones(ROOM, zones, CATALOG)}
    big, small = out["Z1"], out["Z2"]
    assert {r["product_id"] for r in big["recommendations"]} >= {10, 13}
    assert {r["product_id"] for r in small["recommendations"]} == {13, 14}
    for entry in out.values():
        assert entry["rejected"].get(FIT_TOO_TALL) == 1    # the wardrobe, everywhere
        for rec in entry["recommendations"]:
            assert rec["zone_id"] == entry["zone_id"]
            assert rec["fit_status"] in (FIT_OK, FIT_ROTATED) and rec["fit_reason"]
            assert {"width_cm", "depth_cm", "height_cm", "price", "image_url"} <= rec.keys()


def test_a_zone_too_small_for_everything_returns_nothing_and_says_why():
    out = svc.recommend_for_zones(ROOM, [Zone("Z1", 1.0, 1.0, 0.45, 0.45)], CATALOG)[0]
    assert out["recommendations"] == []
    assert out["fitting_count"] == 0
    assert out["reason"].startswith("Nothing fits this 45 cm × 45 cm space")
    assert "too wide or deep" in out["reason"] and "taller than the ceiling" in out["reason"]


def test_recommendations_follow_zone_edits():
    narrow = svc.recommend_for_zones(ROOM, [Zone("Z1", 0.0, 0.0, 1.0, 1.0)], CATALOG)[0]
    wider = svc.recommend_for_zones(ROOM, [Zone("Z1", 0.0, 0.0, 2.5, 1.2)], CATALOG)[0]
    assert 10 not in {r["product_id"] for r in narrow["recommendations"]}
    assert 10 in {r["product_id"] for r in wider["recommendations"]}


def test_one_type_cannot_fill_a_zone_list():
    sofas = [_p(100 + i, "sofas", 1.5, 0.8) for i in range(6)] + [_p(200, "armchairs", 0.8, 0.8)]
    out = svc.recommend_for_zones(ROOM, [Zone("Z1", 0, 0, 3.0, 2.0)], sofas)[0]
    subs = [r["subcategory"] for r in out["recommendations"]]
    assert subs.count("sofas") == RECS_PER_TYPE and "armchairs" in subs


def test_unverified_sizes_are_labelled():
    products = [_p(1, "armchairs", 0.8, 0.8, dims=DIMS_ESTIMATED)]
    rec = svc.recommend_for_zones(ROOM, [Zone("Z1", 0, 0, 2, 2)], products)[0]["recommendations"][0]
    assert rec["size_verified"] is False and "estimate" in rec["fit_reason"]


def test_recommendations_are_deterministic():
    zones = [Zone("Z1", 0.0, 0.5, 2.5, 1.5), Zone("Z2", 3.0, 3.0, 0.9, 0.9)]
    a = svc.recommend_for_zones(ROOM, zones, CATALOG)
    b = svc.recommend_for_zones(ROOM, zones, list(reversed(CATALOG)))
    assert a == b


# ── Zone-scoped auto-arrange ──────────────────────────────────────────────

def test_arranging_one_zone_keeps_the_rest_and_avoids_them():
    zones = [Zone("Z1", 0.0, 0.0, 4.0, 2.0), Zone("Z2", 0.0, 2.5, 4.0, 2.0)]
    fixed_product = _p(50, "sofas", 2.2, 0.95)
    fixed = [Placement("f1", fixed_product, "Z2", (0.5, 2.5, 2.7, 3.45), 0)]
    result = svc.arrange(ROOM, zones, CATALOG, zone_ids=["Z1"], fixed=fixed)
    assert result.placements, "the empty zone should be filled"
    ids = {p.placement_id for p in result.placements}
    assert "f1" not in ids and len(ids) == len(result.placements)
    for p in result.placements:
        assert p.zone_id == "Z1"
        assert inside(p.rect, zones[0].rect)
        assert not overlaps(p.rect, fixed[0].rect)
    # The fixed sofa counts toward "one sofa per room".
    assert all(p.product.subcategory != "sofas" for p in result.placements)


# ── API ───────────────────────────────────────────────────────────────────

class _FakeQuery:
    def __init__(self, rows):
        self._rows = rows

    def filter(self, *_args, **_kwargs):
        return self

    def all(self):
        return self._rows


def _row(pid, sub, w, d, h, dims=DIMS_MODEL_MEASURED):
    return SimpleNamespace(id=pid, name=f"{sub} {pid}", category="Living Room", subcategory=sub,
                           price=12_000.0, width_cm=w, depth_cm=d, height_cm=h,
                           model_url=None, image_url=f"./assets/thumbnails/{sub}/{pid}.png",
                           dims_source=dims)


@pytest.fixture
def layout_client():
    rows = [_row(1, "sofas", 200, 90, 80), _row(2, "armchairs", 80, 80, 85),
            _row(3, "end_tables", 50, 50, 55, dims=DIMS_ESTIMATED),
            _row(4, "sofas", None, None, None)]          # no size: never "fits"
    db = SimpleNamespace(query=lambda *_: _FakeQuery(rows))
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(layout_api.router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


ROOM_IN = {"width": 4.0, "length": 5.0, "height": 2.7}


def test_recommend_endpoint_returns_per_zone_fits(layout_client):
    res = layout_client.post("/api/layout/recommend", json={
        "upload_id": UPLOAD_ID, "room": ROOM_IN,
        "zones": [{"id": "Z1", "x": 0, "z": 0, "width_m": 2.5, "depth_m": 1.2},
                  {"id": "Z2", "x": 3.0, "z": 3.0, "width_m": 0.4, "depth_m": 0.4, "source": "manual"}],
    })
    assert res.status_code == 200, res.text
    body = res.json()
    by_zone = {z["zone_id"]: z for z in body["zones"]}
    assert {r["product_id"] for r in by_zone["Z1"]["recommendations"]} == {1, 2, 3}
    assert by_zone["Z2"]["recommendations"] == [] and by_zone["Z2"]["reason"]
    assert by_zone["Z1"]["unknown_size"] == 1
    assert "estimated" in body["note"]


def test_zone_outside_the_room_is_refused(layout_client):
    res = layout_client.post("/api/layout/recommend", json={
        "upload_id": UPLOAD_ID, "room": ROOM_IN,
        "zones": [{"id": "Z1", "x": 3.5, "z": 0, "width_m": 1.5, "depth_m": 1.0}],
    })
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "invalid_zone"


def test_auto_endpoint_can_arrange_a_single_zone(layout_client):
    res = layout_client.post("/api/layout/auto", json={
        "upload_id": UPLOAD_ID, "room": ROOM_IN,
        "zones": [{"id": "Z1", "x": 0, "z": 0, "width_m": 4.0, "depth_m": 2.0},
                  {"id": "Z2", "x": 0, "z": 2.5, "width_m": 4.0, "depth_m": 2.0}],
        "zone_ids": ["Z2"],
        "fixed": [{"placement_id": "f1", "product_id": 2, "subcategory": "armchairs", "zone_id": "Z1",
                   "x": 1.0, "z": 1.0, "width_m": 0.8, "depth_m": 0.8, "height_m": 0.85}],
    })
    assert res.status_code == 200, res.text
    placements = res.json()["placements"]
    assert placements and all(p["zone_id"] == "Z2" for p in placements)
    assert all(p["placement_id"] != "f1" for p in placements)
    assert "dims_source" in placements[0]


# ── Zone metadata in the 3D room ──────────────────────────────────────────

def _camera():
    f = 640 / math.tan(math.radians(65.0) / 2)
    return r3d.RoomCamera(vpx=640.0, vpy=480.0, f=f, fy=f, cx=1.8, cy=1.2, cz=6.0,
                          width=4.0, length=5.0, height=3.0)


def test_zone_confidence_rises_toward_the_camera():
    cam = _camera()
    far = r3d.zone_confidence(cam, 1.0, 0.0, 1.0, 1.0)     # by the back wall
    near = r3d.zone_confidence(cam, 1.0, 3.5, 1.0, 1.0)    # close to the camera
    assert r3d.ZONE_CONFIDENCE_MIN <= far < near <= r3d.ZONE_CONFIDENCE_MAX


def test_described_zones_carry_units_status_and_confidence():
    zone = r3d.describe_zone("Z1", 0.0, 0.0, 1.0, 1.0, (4.0, 5.0, 3.0), [])
    assert zone["units"] == "m" and zone["dims_status"] == "estimated"
    manual = r3d.describe_zone("Z9", 0.0, 0.0, 1.0, 1.0, (4.0, 5.0, 3.0), [], source="manual")
    assert manual["dims_status"] == "user_adjusted" and manual["confidence"] == 1.0


def test_warnings_name_what_the_photo_did_not_show():
    warnings = r3d.room_warnings(
        {"back": 0.9, "left": 0.4, "right": 0.05, "floor": 0.7, "ceiling": 0.0},
        [{"source": "assumed"}], {"used": True, "scale_mismatch_pct": 22.0})
    text = " ".join(warnings)
    assert warnings[0].startswith("Approximate reconstruction")
    assert "right wall" in text and "ceiling" in text and "left wall" not in text
    assert "assumed" in text and "+22%" in text


@pytest.fixture
def r3d_scan(tmp_path):
    uploads, processed = tmp_path / "uploads", tmp_path / "processed"
    uploads.mkdir()
    processed.mkdir()
    cam = _camera()
    image = np.full((960, 1280, 3), 180, np.uint8)
    cv2.imwrite(str(uploads / f"{UPLOAD_ID}_original.png"), image)
    mask = np.zeros((960, 1280), np.uint8)
    mask[700:900, 300:900] = 255
    cv2.imwrite(str(processed / f"{UPLOAD_ID}_free.png"), mask)
    (processed / f"{UPLOAD_ID}_scan.json").write_text(json.dumps({
        "image_size": [1280, 960], "hfov_deg": 65.0, "horizon_row": 480.0,
        "floor": {"x": 0, "y": 650, "w": 1280, "h": 300}, "walls": [], "doors": [], "windows": [],
        "zones": [{"id": "Z1", "x": 300, "y": 700, "w": 600, "h": 200, "area_px": 120000,
                   "confidence": 0.6, "source": "auto", "units": "px"}],
    }))
    service = r3d.Room3DService(uploads, processed)
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(room3d_router)
    app.dependency_overrides[get_room3d_service] = lambda: service
    W, L, H = 4.0, 5.0, 3.0
    proj = lambda x, y, z: [float(v[0]) for v in cam.project(np.array([x]), np.array([y]), np.array([z]))[:2]]
    quad = [proj(0, H, 0), proj(W, H, 0), proj(W, 0, 0), proj(0, 0, 0)]
    return TestClient(app), service, quad


def test_build_response_echoes_input_and_documents_the_frame(r3d_scan):
    client, _, quad = r3d_scan
    res = client.post("/api/room3d", json={
        "upload_id": UPLOAD_ID, "unit": "m", "width": 4, "length": 5, "height": 3,
        "back_wall_corners": quad, "vanishing_point": [640, 480],
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["input"] == {"unit": "m", "width": 4.0, "length": 5.0, "height": 3.0}
    assert body["coordinate_system"]["origin"] == "back-left floor corner"
    assert body["warnings"] and body["warnings"][0].startswith("Approximate")
    for zone in body["zones"]:
        assert zone["units"] == "m" and 0 < zone["confidence"] <= 1


def test_corrected_zones_replace_the_detected_ones(r3d_scan):
    client, _, quad = r3d_scan
    base = {"upload_id": UPLOAD_ID, "unit": "m", "width": 4, "length": 5, "height": 3,
            "back_wall_corners": quad}
    edited = client.post("/api/room3d", json={**base, "zones": [
        {"id": "Z7", "x": 0.2, "z": 0.2, "width_m": 1.0, "depth_m": 1.5, "source": "manual"}]})
    assert edited.status_code == 200, edited.text
    zones = edited.json()["zones"]
    assert [z["id"] for z in zones] == ["Z7"] and zones[0]["dims_status"] == "user_adjusted"
    outside = client.post("/api/room3d", json={**base, "zones": [
        {"id": "Z8", "x": 3.5, "z": 0, "width_m": 2.0, "depth_m": 1.0}]})
    assert outside.status_code == 422 and outside.json()["error"]["code"] == "invalid_zone"


def test_suggest_reports_its_basis_and_the_scan_zones(r3d_scan):
    client, _, _ = r3d_scan
    body = client.get(f"/api/room3d/suggest/{UPLOAD_ID}").json()
    assert body["corner_source"] in r3d.CORNER_CONFIDENCE
    assert body["corner_confidence"] == r3d.CORNER_CONFIDENCE[body["corner_source"]]
    assert body["zones"][0]["id"] == "Z1" and body["zones"][0]["units"] == "px"


def test_texture_failure_is_a_clear_error_not_a_crash(r3d_scan, monkeypatch):
    client, service, quad = r3d_scan

    def boom(*_a, **_k):
        raise MemoryError("simulated")
    monkeypatch.setattr(service, "_write_textures", boom)
    res = client.post("/api/room3d", json={
        "upload_id": UPLOAD_ID, "unit": "m", "width": 4, "length": 5, "height": 3,
        "back_wall_corners": quad})
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "image_processing_failed"


# ── Pixel zones from the scan ─────────────────────────────────────────────

def test_pixel_zones_state_their_units_and_evidence():
    boxes = [RegionBox(0, 0, 100, 50, id="Z1", method="strict"),
             RegionBox(200, 0, 40, 40, id="Z2", method="fallback")]
    zones = pixel_zones(boxes, (100, 400))
    assert [z["id"] for z in zones] == ["Z1", "Z2"]
    assert all(z["units"] == "px" and z["dims_status"] == "estimated" for z in zones)
    assert zones[0]["confidence"] > zones[1]["confidence"]
    assert zones[0]["area_frac"] == pytest.approx(5000 / 40000)


def _many_patches(n):
    """n separate open squares in a row, each well clear of the next."""
    mask = np.zeros((400, 200 * n), np.uint8)
    for i in range(n):
        mask[100:300, i * 200 + 20:i * 200 + 180] = 255
    return mask


def test_zone_cap_is_configurable_and_separate_patches_stay_separate():
    mask = _many_patches(6)
    _, boxes = RoomAnalyser()._split_zones(mask, 2000, 40, 40)
    assert len(boxes) == 6, "six separate patches must not merge"
    assert [b.id for b in boxes] == [f"Z{i}" for i in range(1, 7)]
    assert all(b.method == "strict" for b in boxes)
    _, capped = RoomAnalyser(max_zones=3)._split_zones(mask, 2000, 40, 40)
    assert len(capped) == 3


# ── Dimension provenance ─────────────────────────────────────────────────

def test_manifest_provenance():
    assert source_for_manifest_entry({"source": "Amazon Berkeley Objects"}) == DIMS_MODEL_MEASURED
    assert source_for_manifest_entry({"slug": "x"}) == DIMS_ESTIMATED
    assert source_for_manifest_entry({"dims_source": "verified"}) == "verified"


@pytest.mark.parametrize("bad", [0, -10, 2.0, 1200])
def test_admin_size_corrections_are_bounded(bad):
    assert not is_plausible_cm(bad)
    with pytest.raises(Exception):
        ProductPatch(width_cm=bad)


def test_layout_skips_products_without_plausible_sizes():
    assert layout_api._as_product(_row(1, "sofas", 200, 90, 80)) is not None
    assert layout_api._as_product(_row(2, "sofas", None, 90, 80)) is None
    assert layout_api._as_product(_row(3, "sofas", 2.0, 0.9, 0.8)) is None   # metres typed as cm
