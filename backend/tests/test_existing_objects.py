"""Existing objects in the 3D room and the layout."""

import json

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from app.api.layout import ObstacleIn, _obstacles
from app.cv import room_objects as ro
from app.services import room_3d_service as r3d
from app.services.image_processor import ImageProcessor
from app.services.layout_service import (
    DOOR_CLEAR_M, WINDOW_DEPTH_M, LayoutService, Obstacle, Opening, Product, Zone, obstacle_rects, overlaps,
)

UPLOAD_ID = "ab" * 16
SIZE = (1280, 960)
DIMS = (4.0, 5.0, 2.7)
CORNERS = [[320, 200], [960, 200], [960, 700], [320, 700]]
SOFA_BOX = (360, 520, 340, 250)                       # x, y, w, h  (feet at row 769)
PICTURE_BOX = (480, 260, 120, 90)
RED, BLUE = (0, 0, 230), (230, 0, 0)                  # BGR


def _photo():
    img = np.full((SIZE[1], SIZE[0], 3), 190, np.uint8)       # plain light wall
    img[700:, :] = (90, 120, 160)                              # floor
    return img


def _sofa_meta(kind="physical", confidence=0.8, status="seen", row=769):
    x, y, w, h = SOFA_BOX
    return {"id": "O1", "label": "sofa", "category": "seating", "kind": kind,
            "confidence": confidence, "sources": ["segmentation"], "box": {"x": x, "y": y, "w": w, "h": h},
            "floor_contact": {"status": status, "row": row}, "reasons": [], "reliability": "ok",
            "blocks_floor": kind == "physical"}


def _scene(tmp_path, *, objects=None, codes=None, paint_sofa=True, paint_picture=False, quality=None,
           with_objects_key=True):
    uploads, processed = tmp_path / "uploads", tmp_path / "processed"
    uploads.mkdir(parents=True, exist_ok=True)
    processed.mkdir(parents=True, exist_ok=True)
    img = _photo()
    if paint_sofa:
        x, y, w, h = SOFA_BOX
        img[y:y + h, x:x + w] = RED
    if paint_picture:
        x, y, w, h = PICTURE_BOX
        img[y:y + h, x:x + w] = BLUE
    cv2.imwrite(str(uploads / f"{UPLOAD_ID}_original.png"), img)
    mask = np.zeros(SIZE[::-1], np.uint8)
    mask[700:, :] = 255
    x, y, w, h = SOFA_BOX
    mask[y:y + h, x:x + w] = 0                                  # the sofa is not free floor
    cv2.imwrite(str(processed / f"{UPLOAD_ID}_free.png"), mask)
    meta = {"image_size": list(SIZE), "hfov_deg": 65.0, "lens_source": "exif", "horizon_source": "lines",
            "horizon_row": 400.0, "walls": [], "doors": [], "windows": [], "zones": [],
            "floor": {"x": 0, "y": 700, "w": 1280, "h": 260}}
    if with_objects_key:
        meta["objects"] = objects or []
    if quality:
        meta["image_quality"] = quality
    (processed / f"{UPLOAD_ID}_scan.json").write_text(json.dumps(meta))
    if codes is not None:
        cv2.imwrite(str(processed / f"{UPLOAD_ID}_objects.png"), codes)
    return r3d.Room3DService(uploads, processed), processed


def _codes(box, code):
    m = np.zeros(SIZE[::-1], np.uint8)
    x, y, w, h = box
    m[y:y + h, x:x + w] = code
    return m


def _build(service):
    return service.build(UPLOAD_ID, *DIMS, CORNERS, corner_source="user")


def _count(texture_path, bgr, tol=40):
    tex = cv2.imread(str(texture_path))
    return int((np.abs(tex.astype(int) - np.array(bgr)).max(axis=2) <= tol).sum())


def _wall_back(processed):
    return next(processed.glob(f"{UPLOAD_ID}_wall_back.jpg"))


@pytest.fixture(autouse=True)
def _no_lines(monkeypatch):
    monkeypatch.setattr(r3d, "detect_back_wall", lambda *a, **k: None)


# ── Saved with the scan ──────────────────────────────────────────────────

def test_detected_objects_are_saved_in_the_scan_metadata(tmp_path):
    processor = object.__new__(ImageProcessor)                 # _save_scan_meta needs only these two
    processor._processed_dir = tmp_path
    processor._settings = type("S", (), {"MARKER_SIZE_CM": 20.0})()
    objects, kinds = ro.detect_room_objects(
        (200, 150),
        [type("E", (), dict(label="sofa", x=20, y=70, w=80, h=40, confidence=0.8, area_fraction=0.1,
                            mask=np.pad(np.full((40, 80), 255, np.uint8), ((70, 40), (20, 100))))) ()],
        [], floor_mask=np.pad(np.full((40, 200), 255, np.uint8), ((110, 0), (0, 0))))
    img = np.zeros((150, 200, 3), np.uint8)
    quality = ro.assess_image_quality(200, 150)
    processor._save_scan_meta(UPLOAD_ID, img, None, None, None, None, 65.0,
                              objects=objects, object_kind_map=kinds, image_quality=quality)
    meta = json.loads((tmp_path / f"{UPLOAD_ID}_scan.json").read_text())
    assert [o["label"] for o in meta["objects"]] == ["sofa"]
    saved = meta["objects"][0]
    assert saved["kind"] == "physical" and saved["confidence"] == 0.8 and saved["sources"] == ["segmentation"]
    assert saved["box"] == {"x": 20, "y": 70, "w": 80, "h": 40} and saved["floor_contact"]["status"] == "seen"
    assert meta["image_quality"]["status"] == "too_small"
    codes = cv2.imread(str(tmp_path / f"{UPLOAD_ID}_objects.png"), cv2.IMREAD_GRAYSCALE)
    assert codes[90, 50] == ro.KIND_CODE["physical"]


def test_a_scan_with_no_objects_writes_no_object_map(tmp_path):
    processor = object.__new__(ImageProcessor)
    processor._processed_dir = tmp_path
    processor._settings = type("S", (), {"MARKER_SIZE_CM": 20.0})()
    processor._save_scan_meta(UPLOAD_ID, np.zeros((50, 60, 3), np.uint8), None, None, None, None, 65.0)
    assert json.loads((tmp_path / f"{UPLOAD_ID}_scan.json").read_text())["objects"] == []
    assert not (tmp_path / f"{UPLOAD_ID}_objects.png").exists()


def test_scans_made_before_objects_were_kept_still_build(tmp_path):
    service, processed = _scene(tmp_path, with_objects_key=False, paint_sofa=False)
    result = _build(service).to_dict()
    assert result["objects"] == [] and result["image_quality"] is None
    assert result["geometry"]["objects"]["recorded"] is False
    assert result["zones"], "zones are produced exactly as before"
    assert not any("object" in w.lower() for w in result["warnings"])


# ── Wall textures ────────────────────────────────────────────────────────

def test_a_physical_object_is_not_painted_onto_the_wall(tmp_path):
    service, processed = _scene(tmp_path / "a")
    _build(service)
    before = _count(_wall_back(processed), RED)                          # no object map: the sofa is "wall"
    assert before > 2000, "the test photo must put the sofa into the wall texture"

    service, processed = _scene(tmp_path / "b", objects=[_sofa_meta()], codes=_codes(SOFA_BOX, ro.KIND_CODE["physical"]))
    result = _build(service)
    after = _count(_wall_back(processed), RED)
    assert after < 0.02 * before, (before, after)
    assert result.geometry["objects"]["removed_from_walls"] is True
    # The wall around it is still the photo's wall colour, not a hole.
    tex = cv2.imread(str(_wall_back(processed)))
    assert abs(float(tex[tex.shape[0] // 2, tex.shape[1] // 2].mean()) - 190) < 25


def test_other_walls_do_not_receive_a_smeared_copy_either(tmp_path):
    service, processed = _scene(tmp_path / "a")
    _build(service)
    smeared = max(_count(processed / f"{UPLOAD_ID}_wall_{s}.jpg", RED) for s in ("left", "right"))
    service, processed = _scene(tmp_path / "b", objects=[_sofa_meta()], codes=_codes(SOFA_BOX, ro.KIND_CODE["physical"]))
    _build(service)
    now = max(_count(processed / f"{UPLOAD_ID}_wall_{s}.jpg", RED) for s in ("left", "right"))
    assert now <= smeared and now < 50


def test_a_wall_picture_stays_in_the_wall_and_is_not_an_obstacle(tmp_path):
    x, y, w, h = PICTURE_BOX
    picture = {"id": "O1", "label": "sofa", "category": "seating", "kind": "wall_picture", "confidence": 0.8,
               "sources": ["yolo"], "box": {"x": x, "y": y, "w": w, "h": h},
               "floor_contact": {"status": "none", "row": y + h}, "reasons": [], "reliability": "ok"}
    service, processed = _scene(tmp_path, objects=[picture], paint_sofa=False, paint_picture=True,
                                codes=_codes(PICTURE_BOX, ro.KIND_CODE["wall_picture"]))
    result = _build(service).to_dict()
    assert _count(_wall_back(processed), BLUE) > 1500, "the picture is wall decoration and stays on the wall"
    (o,) = result["objects"]
    assert o["kind"] == "wall_picture" and o["blocks"] is False and o["x"] is None


def test_uncertain_pixels_are_not_cut_out_of_the_wall(tmp_path):
    service, processed = _scene(tmp_path, objects=[_sofa_meta(kind="uncertain", confidence=0.2)],
                                codes=_codes(SOFA_BOX, ro.KIND_CODE["uncertain"]))
    _build(service)
    assert _count(_wall_back(processed), RED) > 2000


# ── Objects in the 3D room ───────────────────────────────────────────────

def _with_sofa(tmp_path, **kw):
    service, processed = _scene(tmp_path, objects=[_sofa_meta(**kw)],
                                codes=_codes(SOFA_BOX, ro.KIND_CODE["physical"]))
    return _build(service).to_dict()


def test_a_physical_object_is_represented_in_room_coordinates_and_marked_estimated(tmp_path):
    result = _with_sofa(tmp_path)
    (o,) = result["objects"]
    W, L, H = DIMS
    assert o["kind"] == "physical" and o["blocks"] is True and o["estimated"] is True
    assert o["label"] == "sofa" and o["sources"] == ["segmentation"] and o["confidence"] == 0.8
    assert 0 <= o["x"] and o["x"] + o["width_m"] <= W + 1e-6
    assert 0 <= o["z"] and o["z"] + o["depth_m"] <= L + 1e-6
    assert 0.3 < o["width_m"] and 0.05 < o["depth_m"] <= ro.DEPTH_PRIOR_M["sofa"] + 1e-6
    assert 0.2 <= o["height_m"] <= H
    assert o["clearance_m"] == ro.CLEARANCE_M[ro.SEATING]
    assert o["position_source"] == "photo_front_edge"
    # Honest about what was and was not measured.
    assert o["size_source"]["depth"].startswith("assumed") and o["size_source"]["width"] == "photo"
    assert result["geometry"]["objects"]["blocking"] == 1
    assert any("Existing furniture found (sofa)" in w for w in result["warnings"])


def test_the_object_footprint_follows_the_photo_and_the_camera(tmp_path):
    result = _with_sofa(tmp_path)
    o = result["objects"][0]
    cam = r3d.solve_camera(r3d.validate_corners(CORNERS, SIZE), DIMS, SIZE,
                           vanishing_point=r3d.default_vanishing_point(
                               r3d.validate_corners(CORNERS, SIZE), 400.0), hfov_deg=65.0)
    d = cam.fy * cam.cy / (770 - cam.vpy)                       # feet row 769, +1 for the lower edge
    assert o["z"] + o["depth_m"] == pytest.approx(cam.cz - d, abs=0.01)
    assert o["x"] == pytest.approx(cam.cx + (SOFA_BOX[0] - cam.vpx) * d / cam.f, abs=0.01)


def test_zones_never_overlap_an_object_or_its_walking_space(tmp_path):
    service, _ = _scene(tmp_path / "none", paint_sofa=False)
    without = _build(service).to_dict()
    service, _ = _scene(tmp_path / "with", objects=[_sofa_meta()], codes=_codes(SOFA_BOX, ro.KIND_CODE["physical"]))
    result = _build(service).to_dict()
    o = result["objects"][0]
    c = o["clearance_m"]
    taken = (o["x"] - c, o["z"] - c, o["x"] + o["width_m"] + c, o["z"] + o["depth_m"] + c)

    def rect(z):
        return (z["x"], z["z"], z["x"] + z["width_m"], z["z"] + z["depth_m"])
    assert any(overlaps(rect(z), taken) for z in without["zones"]), "the scene must offer floor where the sofa is"
    assert not any(overlaps(rect(z), taken) for z in result["zones"])


def test_an_uncertain_detection_does_not_change_the_zones(tmp_path):
    service, _ = _scene(tmp_path / "a", paint_sofa=False)
    plain = _build(service).to_dict()
    service, _ = _scene(tmp_path / "b", objects=[_sofa_meta(kind="uncertain", confidence=0.2)], paint_sofa=False,
                        codes=_codes(SOFA_BOX, ro.KIND_CODE["uncertain"]))
    doubtful = _build(service).to_dict()
    assert [(z["x"], z["z"], z["width_m"], z["depth_m"]) for z in doubtful["zones"]] == \
           [(z["x"], z["z"], z["width_m"], z["depth_m"]) for z in plain["zones"]]
    (o,) = doubtful["objects"]
    assert o["kind"] == "uncertain" and o["blocks"] is False
    assert any("could not be confirmed" in w for w in doubtful["warnings"])


def test_a_low_resolution_photo_is_warned_about(tmp_path):
    service, _ = _scene(tmp_path, quality=ro.assess_image_quality(227, 148), with_objects_key=True)
    result = _build(service).to_dict()
    assert result["image_quality"]["status"] == "too_small"
    assert any("227×148" in w for w in result["warnings"])


# ── place_objects on its own ─────────────────────────────────────────────

def _camera():
    quad = r3d.validate_corners(CORNERS, SIZE)
    return r3d.solve_camera(quad, DIMS, SIZE, vanishing_point=r3d.default_vanishing_point(quad, 400.0), hfov_deg=65.0)


def _obj(**kw):
    base = {"id": "O1", "label": "sofa", "category": "seating", "kind": "physical", "confidence": 0.8,
            "sources": ["segmentation"], "box": {"x": 360, "y": 520, "w": 340, "h": 250},
            "floor_contact": {"status": "seen", "row": 769}, "reasons": [], "reliability": "ok"}
    base.update(kw)
    return base


def test_an_object_whose_feet_land_at_or_behind_the_far_wall_is_kept_but_never_blocks():
    cam = _camera()
    placed = r3d.place_objects([_obj(floor_contact={"status": "seen", "row": 690})], cam)
    (o,) = placed
    assert o["blocks"] is False and o["x"] is None
    assert any("could not be worked out" in r for r in o["reasons"])


def test_an_object_cut_by_the_frame_edge_gets_a_wider_estimate_than_one_seen_whole():
    cam = _camera()
    seen = r3d.place_objects([_obj(floor_contact={"status": "seen", "row": 900})], cam)[0]
    cut = r3d.place_objects([_obj(floor_contact={"status": "frame_edge", "row": 959})], cam)[0]
    assert cut["position_source"] == "photo_cut_off_estimate" and cut["blocks"]
    assert cut["z"] + cut["depth_m"] >= seen["z"] + seen["depth_m"] - 1e-6


def test_a_hidden_base_takes_the_band_of_the_object_in_front():
    cam = _camera()
    sofa = _obj()
    plant = _obj(id="O2", label="plant", category="plant",
                 box={"x": 420, "y": 300, "w": 90, "h": 220},
                 floor_contact={"status": "occluded", "row": 519, "occluded_by": "O1"})
    out = {o["id"]: o for o in r3d.place_objects([sofa, plant], cam)}
    assert out["O2"]["blocks"] is True and out["O2"]["position_source"] == "estimated_from_object_in_front"
    assert out["O2"]["z"] == pytest.approx(out["O1"]["z"], abs=1e-6)
    assert out["O2"]["x"] >= out["O1"]["x"] - 1e-6


def test_a_hidden_base_with_nothing_in_front_to_place_it_does_not_block():
    cam = _camera()
    plant = _obj(id="O2", label="plant", category="plant", box={"x": 420, "y": 300, "w": 90, "h": 220},
                 floor_contact={"status": "occluded", "row": 519, "occluded_by": "O9"})
    (o,) = r3d.place_objects([plant], cam)
    assert o["blocks"] is False and o["x"] is None


def test_elevated_objects_and_pictures_never_get_a_footprint():
    cam = _camera()
    for kind in ("elevated", "wall_picture"):
        (o,) = r3d.place_objects([_obj(kind=kind)], cam)
        assert o["x"] is None and o["blocks"] is False


def test_clearance_is_a_separate_band_from_the_footprint():
    cam = _camera()
    placed = r3d.place_objects([_obj(), _obj(id="O2", label="plant", category="plant",
                                             box={"x": 800, "y": 400, "w": 60, "h": 350},
                                             floor_contact={"status": "seen", "row": 749})], cam)
    sofa, plant = placed
    assert sofa["clearance_m"] == ro.CLEARANCE_M["seating"] > plant["clearance_m"] == ro.CLEARANCE_M["plant"]
    grid_one = r3d.obstacle_grid([sofa], cam)
    footprint_only = r3d.obstacle_grid([dict(sofa, clearance_m=0.0)], cam)
    assert grid_one.sum() > footprint_only.sum() > 0


# ── Layout: obstacles, windows, doors, clearance ─────────────────────────

ROOM = (4.0, 5.0, 3.0)


def _p(pid, sub, w, d, h=0.8):
    return Product(pid, f"{sub}-{pid}", "Bedroom", sub, 10_000, w, d, h)


CATALOG = [_p(1, "beds", 1.6, 2.0, 1.1), _p(2, "nightstands", 0.5, 0.4, 0.58), _p(4, "wardrobes", 1.5, 0.6, 2.1),
           _p(5, "end_tables", 0.5, 0.5, 0.55), _p(7, "sofas", 2.0, 0.9, 0.8)]
ZONES = [Zone("Z1", 0.0, 0.0, 4.0, 5.0)]
SOFA = Obstacle("O1", "sofa", (0.0, 0.0, 1.8, 0.9), clearance_m=0.45)


def _footprints(result):
    return [p.rect for p in result.placements]


def test_arrange_without_obstacles_is_unchanged():
    base = LayoutService().arrange(ROOM, ZONES, CATALOG)
    same = LayoutService().arrange(ROOM, ZONES, CATALOG, obstacles=[])
    assert base.placements and _footprints(base) == _footprints(same)
    assert [p.product.id for p in base.placements] == [p.product.id for p in same.placements]


def test_new_furniture_never_overlaps_an_existing_object():
    result = LayoutService().arrange(ROOM, ZONES, CATALOG, obstacles=[SOFA])
    assert result.placements
    for rect in _footprints(result):
        assert not overlaps(rect, SOFA.rect)


def test_new_furniture_keeps_the_walking_space_around_an_object():
    result = LayoutService().arrange(ROOM, ZONES, CATALOG, obstacles=[SOFA])
    (clear,) = obstacle_rects([SOFA], (ROOM[0], ROOM[1]))
    for rect in _footprints(result):
        assert not overlaps(rect, clear), (rect, clear)
    # And it really did push things away: without the object something stood there.
    free = LayoutService().arrange(ROOM, ZONES, CATALOG)
    assert any(overlaps(r, clear) for r in _footprints(free))


def test_a_zone_wholly_inside_an_object_gets_nothing_and_says_why():
    zone = Zone("Z1", 0.2, 0.2, 1.0, 0.5)
    result = LayoutService().arrange_groups(ROOM, [zone], CATALOG, room_type="Bedroom", obstacles=[SOFA])
    assert result.placements == [] and result.unfilled_zones == ["Z1"]
    check = LayoutService().check_fit(CATALOG[1], zone, ROOM, [], [SOFA])
    assert not check.fits and "existing object" in check.reason


def test_recommendations_skip_products_that_would_stand_on_an_object():
    zone = Zone("Z1", 0.0, 0.0, 2.5, 1.4)
    plain = LayoutService().recommend_for_zones(ROOM, [zone], CATALOG)
    blocked = LayoutService().recommend_for_zones(
        ROOM, [zone], CATALOG, obstacles=[Obstacle("O1", "sofa", (0.0, 0.0, 2.5, 1.4), 0.3)])
    assert plain[0]["recommendations"] and not blocked[0]["recommendations"]


def test_door_swings_and_window_strips_still_apply_alongside_objects():
    door = Opening("door", "back", 2.5, 0.0, 0.8, 2.0)
    window = Opening("window", "back", 0.2, 1.0, 1.0, 1.0)
    obstacle = Obstacle("O1", "plant", (3.4, 3.4, 3.8, 3.8), 0.2)
    result = LayoutService().arrange(ROOM, ZONES, CATALOG, openings=[door, window], obstacles=[obstacle])
    assert result.placements
    swing = (2.5, 0.0, 3.3, max(0.8, DOOR_CLEAR_M))
    strip = (0.2, 0.0, 1.2, WINDOW_DEPTH_M)
    for rect in _footprints(result):
        assert not overlaps(rect, swing) and not overlaps(rect, strip)
        assert not overlaps(rect, (3.2, 3.2, 4.0, 4.0))


def test_an_obstacle_must_have_a_size_and_a_sane_clearance():
    ok = ObstacleIn(id="O1", label="sofa", x=0.1, z=0.2, width_m=1.2, depth_m=0.5, clearance_m=0.45)
    (ob,) = _obstacles([ok])
    assert ob.rect == pytest.approx((0.1, 0.2, 1.3, 0.7)) and ob.clearance_m == 0.45
    with pytest.raises(ValidationError):
        ObstacleIn(id="O1", x=0, z=0, width_m=1, depth_m=1, clearance_m=9)
    with pytest.raises(ValidationError):
        ObstacleIn(id="O1", x=0, z=0, width_m=0, depth_m=1)


def test_the_layout_request_without_obstacles_is_still_valid():
    from app.api.layout import AutoLayoutIn
    body = AutoLayoutIn(upload_id=UPLOAD_ID, room={"width": 4, "length": 5, "height": 3},
                        zones=[{"id": "Z1", "x": 0, "z": 0, "width_m": 2, "depth_m": 2}])
    assert body.obstacles == []
