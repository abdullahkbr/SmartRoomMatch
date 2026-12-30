"""Geometry guard: corner suggestion, build-time checks and texture policy."""

import json
import math

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.room3d import get_room3d_service, router as room3d_router
from app.core.error_handlers import register_error_handlers
from app.services import room_3d_service as r3d

UPLOAD_ID = "cd" * 16
PROBLEM_SIZE = (1280, 720)
PROBLEM_DIMS = (3.6576, 3.048, 3.6576)           # 12 x 10 x 12 ft
#: The quad the camera model produced for that scan (both clamps hit).
PROBLEM_QUAD = [[116.8, -342.0], [1163.2, -342.0], [1163.2, 684.0], [116.8, 684.0]]


def _noise_photo(size, seed=1):
    iw, ih = size
    rng = np.random.default_rng(seed)
    base = rng.integers(60, 200, (ih, iw, 3)).astype(np.uint8)
    return base


def _make_scan(tmp_path, *, size, meta, floor_top, mask=None, photo=None):
    uploads, processed = tmp_path / "uploads", tmp_path / "processed"
    uploads.mkdir(exist_ok=True)
    processed.mkdir(exist_ok=True)
    iw, ih = size
    cv2.imwrite(str(uploads / f"{UPLOAD_ID}_original.png"), photo if photo is not None else _noise_photo(size))
    if mask is None:
        mask = np.zeros((ih, iw), np.uint8)
        mask[floor_top:, :] = 255
    cv2.imwrite(str(processed / f"{UPLOAD_ID}_free.png"), mask)
    meta = {"image_size": [iw, ih], "walls": [], "doors": [], "windows": [], "zones": [], **meta}
    (processed / f"{UPLOAD_ID}_scan.json").write_text(json.dumps(meta))
    return r3d.Room3DService(uploads, processed), processed


@pytest.fixture
def no_lines(monkeypatch):
    """Keep the line detector out of it: these tests are about what happens after."""
    monkeypatch.setattr(r3d, "detect_back_wall", lambda *a, **k: None)


@pytest.fixture
def problem(tmp_path, no_lines):
    meta = {"hfov_deg": 65.0, "lens_source": "default", "horizon_source": "objects",
            "horizon_row": 283.50439963971456, "floor": {"x": 0, "y": 456, "w": 1280, "h": 264}}
    return _make_scan(tmp_path, size=PROBLEM_SIZE, meta=meta, floor_top=480)


@pytest.fixture
def doorway(tmp_path, no_lines):
    """A scene the camera model describes correctly: wall base above the floor the photo shows."""
    size = (1280, 960)
    meta = {"hfov_deg": 65.0, "lens_source": "exif", "horizon_source": "lines", "horizon_row": 400.0,
            "floor": {"x": 0, "y": 700, "w": 1280, "h": 260}}
    return _make_scan(tmp_path, size=size, meta=meta, floor_top=700)


# ── Corner suggestion ─────────────────────────────────────────────────────

def test_the_camera_models_giant_quad_is_still_what_suggest_quad_makes(problem):
    """The generator is unchanged; the guard sits in front of it."""
    service, processed = problem
    meta = json.loads((processed / f"{UPLOAD_ID}_scan.json").read_text())
    quad, _ = r3d.suggest_quad(meta, PROBLEM_SIZE, room_m=PROBLEM_DIMS)
    assert quad[0][1] == pytest.approx(-342.0) and quad[2][1] == pytest.approx(684.0)


def test_an_extreme_clamped_quad_is_not_offered_as_the_wall(problem):
    service, _ = problem
    s = service.suggest_corners(UPLOAD_ID, PROBLEM_DIMS[0], PROBLEM_DIMS[2], PROBLEM_DIMS[1]).to_dict()
    assert s["needs_review"] is True and s["pose_status"] == "review"
    assert s["corner_source"] == "default" and s["corner_confidence"] == r3d.CORNER_CONFIDENCE["default"]
    assert s["review_reasons"] and any("floor" in r for r in s["review_reasons"])
    quad = r3d.validate_corners(s["corners"], PROBLEM_SIZE)               # a usable starting draft
    area = cv2.contourArea(quad.astype(np.float32))
    assert area < 0.35 * PROBLEM_SIZE[0] * PROBLEM_SIZE[1]                # nowhere near the whole photo
    assert 0 <= quad[:, 1].min() and quad[:, 1].max() <= PROBLEM_SIZE[1]  # inside the frame
    # It is a draft, not a measurement: its base is at the floor the photo shows.
    assert quad[2][1] == pytest.approx(456.0, abs=1.0)


def test_a_quad_consistent_with_the_visible_floor_is_suggested_as_before(doorway):
    service, processed = doorway
    meta = json.loads((processed / f"{UPLOAD_ID}_scan.json").read_text())
    s = service.suggest_corners(UPLOAD_ID, 4.0, 3.0, 5.0).to_dict()
    quad, _ = r3d.suggest_quad(meta, (1280, 960), room_m=(4.0, 5.0, 3.0))
    assert s["needs_review"] is False and s["review_reasons"] == []
    assert s["corner_source"] == "camera_model" and s["pose_status"] == "pass"
    assert np.allclose(s["corners"], np.array(quad), atol=0.1)
    assert s["lens_source"] == "exif"


def test_without_a_room_size_nothing_can_be_checked_and_nothing_changes(problem):
    service, _ = problem
    s = service.suggest_corners(UPLOAD_ID).to_dict()
    assert s["needs_review"] is False and s["pose_status"] is None and s["review_reasons"] == []
    assert s["corner_source"] in r3d.CORNER_CONFIDENCE


def test_a_wall_from_lines_is_kept_when_the_floor_agrees(doorway, monkeypatch):
    service, _ = doorway
    wall = r3d.BackWall(corners=[(300.0, 100.0), (900.0, 100.0), (900.0, 650.0), (300.0, 650.0)],
                        vanishing_point=(600.0, 400.0), confidence=0.7, evidence=("base", "left", "right", "top")) \
        if hasattr(r3d, "BackWall") else None
    if wall is None:
        from app.cv.back_wall import BackWall
        wall = BackWall(corners=[(300.0, 100.0), (900.0, 100.0), (900.0, 650.0), (300.0, 650.0)],
                        vanishing_point=(600.0, 400.0), confidence=0.7,
                        evidence=("base", "left", "right", "top"))
    monkeypatch.setattr(r3d, "detect_back_wall", lambda *a, **k: wall)
    s = service.suggest_corners(UPLOAD_ID, 4.0, 3.0, 5.0).to_dict()
    assert s["corner_source"] == "image_lines" and s["needs_review"] is False
    assert s["corners"][2] == [900.0, 650.0]


def test_a_wall_from_lines_that_swallows_the_floor_is_passed_over(doorway, monkeypatch):
    from app.cv.back_wall import BackWall
    service, _ = doorway
    swallowing = BackWall(corners=[(300.0, 100.0), (900.0, 100.0), (900.0, 900.0), (300.0, 900.0)],
                          vanishing_point=(600.0, 400.0), confidence=0.9,
                          evidence=("base", "left", "right", "top"))
    monkeypatch.setattr(r3d, "detect_back_wall", lambda *a, **k: swallowing)
    s = service.suggest_corners(UPLOAD_ID, 4.0, 3.0, 5.0).to_dict()
    assert s["corner_source"] != "image_lines" or s["needs_review"]


# ── Build: exactly the shopper's numbers, an honest report ───────────────

def _back_texture(processed):
    return cv2.imread(str(processed / f"{UPLOAD_ID}_wall_back.jpg"))


def test_build_keeps_the_typed_sizes_and_the_solved_camera_and_flags_the_giant_quad(problem):
    service, processed = problem
    data = service.build(UPLOAD_ID, *PROBLEM_DIMS, PROBLEM_QUAD, vanishing_point=(640.0, 283.5),
                         corner_source="camera_model").to_dict()
    assert data["dimensions_m"] == {"width": 3.658, "length": 3.048, "height": 3.658}
    cam = r3d.solve_camera(r3d.order_corners(np.array(PROBLEM_QUAD)), PROBLEM_DIMS, PROBLEM_SIZE,
                           vanishing_point=(640.0, 283.5), hfov_deg=65.0)
    assert data["camera"]["z"] == pytest.approx(cam.cz, abs=1e-3)          # not forced to the length
    g = data["geometry"]
    assert g["status"] == "review" and {"R1", "R2", "R3"} <= set(g["blockers"])
    assert g["camera_inside_room"] is False and g["camera_beyond_front_wall_m"] == pytest.approx(0.464, abs=0.01)
    assert g["dimensions_source"] == "user" and g["lens_is_assumed"] is True
    text = " ".join(data["warnings"])
    assert data["warnings"][0].startswith("Approximate") and "Check the far wall" in text
    assert "beyond the front wall" in text and "lens" in text


def test_a_far_wall_that_does_not_match_the_photo_is_a_plain_colour_not_the_floor_and_people(problem):
    service, processed = problem
    data = service.build(UPLOAD_ID, *PROBLEM_DIMS, PROBLEM_QUAD, vanishing_point=(640.0, 283.5),
                         corner_source="camera_model").to_dict()
    assert data["geometry"]["back_wall_texture"] == "fallback" and "plain colour" in " ".join(data["warnings"])
    back = _back_texture(processed)
    assert back.reshape(-1, 3).std(axis=0).max() < 2.0                    # one colour, not the photograph


def test_the_shoppers_own_corners_are_never_replaced_only_questioned(problem):
    service, processed = problem
    data = service.build(UPLOAD_ID, *PROBLEM_DIMS, PROBLEM_QUAD, vanishing_point=(640.0, 283.5),
                         corner_source="user").to_dict()
    g = data["geometry"]
    assert g["back_wall_texture"] == "photo" and g["blockers"]            # kept, but flagged
    assert any("Check the far wall" in w for w in data["warnings"])
    assert _back_texture(processed).reshape(-1, 3).std(axis=0).max() > 8.0


def test_a_consistent_wall_builds_a_photo_texture_with_no_blockers(doorway):
    service, processed = doorway
    quad, vp = r3d.suggest_quad(json.loads((processed / f"{UPLOAD_ID}_scan.json").read_text()),
                                (1280, 960), room_m=(4.0, 5.0, 3.0))
    data = service.build(UPLOAD_ID, 4.0, 5.0, 3.0, [list(p) for p in quad], vanishing_point=vp,
                         corner_source="camera_model").to_dict()
    g = data["geometry"]
    assert g["blockers"] == [] and g["back_wall_texture"] == "photo" and g["camera_inside_room"] is True
    assert g["status"] in ("pass", "warn") and g["lens_is_assumed"] is False
    assert not any("Check the far wall" in w or "beyond the front wall" in w for w in data["warnings"])


def test_a_build_without_a_corner_source_behaves_as_before_for_good_corners(doorway):
    service, processed = doorway
    quad, vp = r3d.suggest_quad(json.loads((processed / f"{UPLOAD_ID}_scan.json").read_text()),
                                (1280, 960), room_m=(4.0, 5.0, 3.0))
    data = service.build(UPLOAD_ID, 4.0, 5.0, 3.0, [list(p) for p in quad], vanishing_point=vp).to_dict()
    assert data["geometry"]["back_wall_texture"] == "photo" and data["geometry"]["corner_source"] is None


# ── Texture policy ────────────────────────────────────────────────────────

def test_one_coverage_policy_for_warnings_and_fills():
    assert r3d.MIN_OWN_COVERAGE == r3d.LOW_COVERAGE == 0.15


def test_a_floor_strip_is_never_stretched_into_vertical_streaks():
    """The seen strip has a different colour in every column; the unseen floor is one colour."""
    tex = np.zeros((100, 120, 3), np.uint8)
    valid = np.zeros((100, 120), bool)
    valid[:25, :] = True                                          # 25 % of the floor is shown
    rng = np.random.default_rng(3)
    tex[:25] = rng.integers(40, 200, (1, 120, 3)).astype(np.uint8)   # a different colour per column
    r3d.fill_unseen(tex, valid, "floor", np.array([200, 200, 200]))
    far = tex[60:, :, :].astype(int)                              # well past the feathered seam
    assert far.max(axis=(0, 1)).tolist() == far.min(axis=(0, 1)).tolist()      # a single colour
    assert np.ptp(far.reshape(-1, 3), axis=0).max() == 0


def test_walls_keep_their_per_row_profile():
    tex = np.zeros((60, 100, 3), np.uint8)
    tex[:, :50] = np.linspace(140, 180, 60).astype(np.uint8)[:, None, None]      # a vertical gradient
    valid = np.zeros((60, 100), bool)
    valid[:, :50] = True
    r3d.fill_unseen(tex, valid, "left", np.array([200, 200, 200]))
    column = tex[:, 90, 0].astype(int)
    assert column[-1] - column[0] > 25                              # the gradient carries on


def test_a_surface_the_photo_barely_shows_is_one_plain_colour_with_the_floors_own_tone(tmp_path, no_lines):
    """Floor mostly outside the frame: a plain carpet-coloured floor, not a stretched fragment."""
    size = (1280, 720)
    photo = _noise_photo(size)
    photo[500:, :] = (40, 40, 160)                                # a red carpet, BGR
    meta = {"hfov_deg": 65.0, "lens_source": "exif", "horizon_source": "lines", "horizon_row": 283.5,
            "floor": {"x": 0, "y": 500, "w": 1280, "h": 220}}
    service, processed = _make_scan(tmp_path, size=size, meta=meta, floor_top=500, photo=photo)
    data = service.build(UPLOAD_ID, *PROBLEM_DIMS, PROBLEM_QUAD, vanishing_point=(640.0, 283.5),
                         corner_source="user").to_dict()
    floor = cv2.imread(str(processed / f"{UPLOAD_ID}_floor.jpg"))
    assert data["geometry"]["surfaces"]["floor"] == "fallback" and data["coverage"]["floor"] < r3d.LOW_COVERAGE
    assert floor.reshape(-1, 3).std(axis=0).max() < 2.0
    assert np.abs(floor.reshape(-1, 3).mean(axis=0) - (40, 40, 160)).max() < 6      # the carpet's colour
    # The warnings and the fill agree: every surface called a plain colour is one.
    flat = {s for s, how in data["geometry"]["surfaces"].items() if how == "fallback"}
    named = " ".join(w for w in data["warnings"] if w.startswith("Not visible"))
    for surface, word in (("floor", "floor"), ("back", "far wall"), ("left", "left wall"),
                          ("right", "right wall"), ("ceiling", "ceiling")):
        if data["coverage"][surface] < r3d.LOW_COVERAGE:
            assert surface in flat and word in named


def test_people_and_furniture_outside_the_free_floor_mask_never_become_floor(tmp_path, no_lines):
    size = (1280, 960)
    photo = np.full((960, 1280, 3), (60, 90, 120), np.uint8)       # a plain floor and wall
    photo[760:900, 500:800] = (255, 0, 255)                        # a magenta "person" on the floor
    mask = np.zeros((960, 1280), np.uint8)
    mask[700:, :] = 255
    mask[740:920, 480:820] = 0                                     # the person is cut out of the mask
    meta = {"hfov_deg": 65.0, "lens_source": "exif", "horizon_source": "lines", "horizon_row": 400.0,
            "floor": {"x": 0, "y": 700, "w": 1280, "h": 260}}
    service, processed = _make_scan(tmp_path, size=size, meta=meta, floor_top=700, mask=mask, photo=photo)
    quad, vp = r3d.suggest_quad(meta, size, room_m=(4.0, 5.0, 3.0))
    service.build(UPLOAD_ID, 4.0, 5.0, 3.0, [list(p) for p in quad], vanishing_point=vp, corner_source="user")
    floor = cv2.imread(str(processed / f"{UPLOAD_ID}_floor.jpg")).astype(int)
    magenta = (floor[..., 0] > 200) & (floor[..., 1] < 60) & (floor[..., 2] > 200)
    assert not magenta.any()


def test_warp_surface_without_a_visibility_mask_is_unchanged():
    photo = _noise_photo((640, 480))
    cam = r3d.RoomCamera(vpx=320.0, vpy=240.0, f=500.0, fy=500.0, cx=2.0, cy=1.4, cz=5.0,
                         width=4.0, length=5.0, height=3.0)
    a, va = r3d.warp_surface(photo, cam, "floor")
    b, vb = r3d.warp_surface(photo, cam, "floor", None)
    c, vc = r3d.warp_surface(photo, cam, "floor", np.ones(photo.shape[:2], bool))
    assert np.array_equal(a, b) and np.array_equal(va, vb) and np.array_equal(va, vc)
    _, vd = r3d.warp_surface(photo, cam, "floor", np.zeros(photo.shape[:2], bool))
    assert not vd.any()


# ── API ───────────────────────────────────────────────────────────────────

@pytest.fixture
def client(problem):
    service, _ = problem
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(room3d_router)
    app.dependency_overrides[get_room3d_service] = lambda: service
    return TestClient(app)


def test_the_suggest_endpoint_reports_a_draft_and_why(client):
    body = client.get(f"/api/room3d/suggest/{UPLOAD_ID}",
                      params={"unit": "m", "width": PROBLEM_DIMS[0], "height": PROBLEM_DIMS[2],
                              "length": PROBLEM_DIMS[1]}).json()
    assert body["needs_review"] is True and body["pose_status"] == "review"
    assert body["review_reasons"] and body["lens_source"] == "default"
    assert body["corner_source"] == "default"


def test_the_build_endpoint_takes_a_corner_source_and_returns_the_geometry_report(client):
    base = {"upload_id": UPLOAD_ID, "unit": "m", "width": PROBLEM_DIMS[0], "length": PROBLEM_DIMS[1],
            "height": PROBLEM_DIMS[2], "back_wall_corners": PROBLEM_QUAD, "vanishing_point": [640, 283.5]}
    suggested = client.post("/api/room3d", json={**base, "corner_source": "camera_model"})
    assert suggested.status_code == 200, suggested.text
    assert suggested.json()["geometry"]["back_wall_texture"] == "fallback"
    mine = client.post("/api/room3d", json={**base, "corner_source": "user"}).json()
    assert mine["geometry"]["back_wall_texture"] == "photo"
    old_client = client.post("/api/room3d", json=base).json()               # no corner_source at all
    assert old_client["geometry"]["corner_source"] is None
    bad = client.post("/api/room3d", json={**base, "corner_source": "telepathy"})
    assert bad.status_code == 422


def test_building_from_the_unadjusted_draft_says_so(problem):
    service, _ = problem
    s = service.suggest_corners(UPLOAD_ID, PROBLEM_DIMS[0], PROBLEM_DIMS[2], PROBLEM_DIMS[1])
    data = service.build(UPLOAD_ID, *PROBLEM_DIMS, s.corners, vanishing_point=s.vanishing_point,
                         corner_source=s.corner_source).to_dict()
    assert data["geometry"]["corner_source"] == "default"
    assert any("unadjusted starting guess" in w for w in data["warnings"])
    assert not any("unadjusted starting guess" in w for w in service.build(
        UPLOAD_ID, *PROBLEM_DIMS, PROBLEM_QUAD, corner_source="user").to_dict()["warnings"])
