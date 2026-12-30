"""3D room reconstruction tests."""

import json
import math

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.room3d import get_room3d_service, router as room3d_router
from app.core.error_handlers import register_error_handlers
from app.core.exceptions import (
    InvalidCornersError,
    InvalidRoomDimensionsError,
    UploadNotFoundError,
)
from app.services import room_3d_service as r3d

IMAGE_SIZE = (1280, 960)          # (width, height)
ROOM = (4.0, 5.0, 3.0)            # width, length, height in metres
UPLOAD_ID = "ab" * 16


def _true_camera() -> r3d.RoomCamera:
    """Camera 1 m up, 1.8 m from the left wall, 6 m from the back wall."""
    iw, _ = IMAGE_SIZE
    f = (iw / 2) / math.tan(math.radians(65.0) / 2)
    return r3d.RoomCamera(vpx=640.0, vpy=480.0, f=f, fy=f, cx=1.8, cy=1.0, cz=6.0,
                          width=ROOM[0], length=ROOM[1], height=ROOM[2])


def _project(cam, x, y, z):
    u, v, _ = cam.project(np.array([x]), np.array([y]), np.array([z]))
    return float(u[0]), float(v[0])


def _back_wall_quad(cam):
    W, _, H = ROOM
    return [_project(cam, 0, H, 0), _project(cam, W, H, 0),
            _project(cam, W, 0, 0), _project(cam, 0, 0, 0)]


# ── Units and validation ──────────────────────────────────────────────────

def test_unit_conversion():
    assert r3d.to_metres(12, "ft") == pytest.approx(3.6576)
    assert r3d.to_metres(3.5, "m") == 3.5
    with pytest.raises(InvalidRoomDimensionsError):
        r3d.to_metres(3, "yards")


@pytest.mark.parametrize("dims", [(1.0, 4, 3), (4, 25, 3), (4, 4, 0), (4, float("nan"), 3)])
def test_unrealistic_dimensions_are_rejected(dims):
    with pytest.raises(InvalidRoomDimensionsError):
        r3d.validate_dimensions(*dims)


def test_corners_cut_off_by_the_frame_are_accepted():
    # Ceiling out of shot: the top corners sit above the photo.
    quad = r3d.validate_corners([[200, -150], [1000, -150], [1000, 500], [200, 500]], IMAGE_SIZE)
    assert quad[0].tolist() == [200, -150]


def test_suggestion_without_horizon_follows_room_proportions():
    meta = {"floor": {"x": 0, "y": 600, "w": 1280, "h": 360}, "walls": []}
    quad, vp = r3d.suggest_quad(meta, IMAGE_SIZE, room_m=(4.0, 5.0, 3.0))
    width_px = quad[1][0] - quad[0][0]
    height_px = quad[2][1] - quad[0][1]
    assert height_px / width_px == pytest.approx(3.0 / 4.0, abs=0.01)
    assert vp is None
    r3d.validate_corners(quad, IMAGE_SIZE)


def test_suggestion_with_horizon_reproduces_a_doorway_camera():
    # The true camera: centred, 1.4 m up, 5 m (one room-length) from the
    # back wall, looking level. The camera model must find its back wall.
    iw, ih = IMAGE_SIZE
    f = (iw / 2) / math.tan(math.radians(65.0) / 2)
    truth = r3d.RoomCamera(vpx=iw / 2, vpy=400.0, f=f, fy=f, cx=2.0, cy=r3d.PHONE_HEIGHT_M,
                           cz=5.0, width=4.0, length=5.0, height=3.0)
    meta = {"horizon_row": 400.0, "hfov_deg": 65.0, "floor": {"x": 0, "y": 700, "w": iw, "h": 260}}
    quad, vp = r3d.suggest_quad(meta, IMAGE_SIZE, room_m=(4.0, 5.0, 3.0))
    expected = [_project(truth, 0, 3, 0), _project(truth, 4, 3, 0),
                _project(truth, 4, 0, 0), _project(truth, 0, 0, 0)]
    assert np.allclose(quad, expected, atol=0.5)
    assert vp == (iw / 2, 400.0)


def test_implausible_horizon_falls_back_to_the_seen_floor():
    # Horizon measured below the visible floor line cannot be right.
    meta = {"horizon_row": 800.0, "floor": {"x": 0, "y": 600, "w": 1280, "h": 360}}
    quad, vp = r3d.suggest_quad(meta, IMAGE_SIZE, room_m=(4.0, 5.0, 3.0))
    assert vp is None and quad[2][1] == pytest.approx(600.0)


def test_corners_are_reordered_tl_tr_br_bl():
    shuffled = [[900, 560], [310, 180], [300, 570], [890, 175]]
    quad = r3d.validate_corners(shuffled, IMAGE_SIZE)
    assert quad.tolist() == [[310, 180], [890, 175], [900, 560], [300, 570]]


@pytest.mark.parametrize("corners", [
    [[10, 10], [20, 10], [20, 20]],                         # three points
    [[-900, 10], [600, 10], [600, 400], [0, 400]],          # far outside the photo
    [[100, -300], [700, -300], [700, -20], [100, -20]],     # floor edge above the photo
    [[100, 100], [120, 100], [120, 110], [100, 110]],       # far too small
    [[100, 100], [700, 100], [650, 500], [500, 150]],       # not convex (a dart)
])
def test_bad_corners_are_rejected(corners):
    with pytest.raises(InvalidCornersError):
        r3d.validate_corners(corners, IMAGE_SIZE)


# ── Camera solve ──────────────────────────────────────────────────────────

def test_solve_recovers_the_true_camera():
    truth = _true_camera()
    quad = r3d.order_corners(_back_wall_quad(truth))
    cam = r3d.solve_camera(quad, ROOM, IMAGE_SIZE, vanishing_point=(640, 480), hfov_deg=65.0)
    assert cam.cx == pytest.approx(truth.cx, abs=1e-6)
    assert cam.cy == pytest.approx(truth.cy, abs=1e-6)
    assert cam.cz == pytest.approx(truth.cz, abs=1e-6)


def test_floor_pixel_round_trip():
    cam = _true_camera()
    for x, z in [(0.5, 1.0), (2.0, 3.5), (3.6, 4.4)]:
        u, v = _project(cam, x, 0.0, z)
        back = cam.floor_from_pixel(u, v)
        assert back == pytest.approx((x, z), abs=1e-6)
    assert cam.floor_from_pixel(640, 300) is None      # above the horizon


# ── Textures ──────────────────────────────────────────────────────────────

def test_texture_sizes_follow_real_dimensions():
    assert r3d.texture_size(4.0, 3.0) == (512, 384)
    cols, rows = r3d.texture_size(20.0, 3.0)
    assert cols == r3d.MAX_TEXTURE_PX and rows < cols


def test_warp_output_sizes_and_coverage():
    cam = _true_camera()
    image = np.full((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), 90, np.uint8)
    for surface in r3d.SURFACES:
        texture, valid = r3d.warp_surface(image, cam, surface)
        along, up = r3d.surface_size_m(surface, cam)
        assert texture.shape[:2][::-1] == r3d.texture_size(along, up)
        assert valid.shape == texture.shape[:2]
    _, back_valid = r3d.warp_surface(image, cam, "back")
    assert back_valid.mean() > 0.95          # the back wall is fully in view


def test_back_wall_texture_samples_the_right_pixels():
    cam = _true_camera()
    image = np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), np.uint8)
    # Paint the left half of the back wall red in the photo.
    tl, _, _, bl = _back_wall_quad(cam)
    mid_top, mid_bot = _project(cam, 2.0, 3.0, 0), _project(cam, 2.0, 0.0, 0)
    poly = np.array([tl, mid_top, mid_bot, bl], np.int32)
    cv2.fillPoly(image, [poly], (0, 0, 255))
    texture, _ = r3d.warp_surface(image, cam, "back")
    cols = texture.shape[1]
    assert texture[:, cols // 4, 2].mean() > 200     # left quarter red
    assert texture[:, 3 * cols // 4, 2].mean() < 30  # right quarter not


# ── Zones, openings, ArUco ────────────────────────────────────────────────

def _floor_rect_mask(cam, x0, z0, x1, z1):
    corners = [_project(cam, x, 0.0, z) for x, z in [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]]
    mask = np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0]), np.uint8)
    cv2.fillPoly(mask, [np.array(corners, np.int32)], 255)
    return mask


def test_zone_pixels_convert_to_metres():
    cam = _true_camera()
    mask = _floor_rect_mask(cam, 0.5, 1.0, 2.0, 3.0)
    zones = r3d.zones_from_grid(r3d.floor_free_grid(mask, cam), cam)
    assert len(zones) == 1
    z = zones[0]
    assert z["id"] == "Z1" and z["source"] == "auto"
    assert z["x"] == pytest.approx(0.5, abs=0.1)
    assert z["z"] == pytest.approx(1.0, abs=0.1)
    assert z["width_m"] == pytest.approx(1.5, abs=0.15)
    assert z["depth_m"] == pytest.approx(2.0, abs=0.15)


def test_two_floor_patches_give_two_zones_and_wall_contact():
    cam = _true_camera()
    mask = _floor_rect_mask(cam, 0.0, 0.0, 1.2, 1.5) | _floor_rect_mask(cam, 2.2, 2.0, 3.2, 3.5)
    zones = r3d.zones_from_grid(r3d.floor_free_grid(mask, cam), cam)
    assert len(zones) == 2
    against = {z["against_wall"] for z in zones}
    assert "back" in against or "left" in against


def test_back_wall_door_becomes_an_opening():
    cam = _true_camera()
    tl = _project(cam, 1.0, 2.1, 0)
    br = _project(cam, 1.9, 0.0, 0)
    meta = {"doors": [{"x": tl[0], "y": tl[1], "w": br[0] - tl[0], "h": br[1] - tl[1]}]}
    [door] = r3d.openings_from_boxes(meta, cam)
    assert door["type"] == "door" and door["wall"] == "back"
    assert door["x"] == pytest.approx(1.0, abs=0.02)
    assert door["w"] == pytest.approx(0.9, abs=0.02)
    assert door["y"] == 0.0 and door["h"] == pytest.approx(2.1, abs=0.02)


def test_left_wall_window_is_placed_on_the_left_wall():
    cam = _true_camera()
    pts = [_project(cam, 0.0, y, z) for y, z in [(2.0, 1.0), (2.0, 2.0), (1.0, 1.0), (1.0, 2.0)]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    meta = {"windows": [{"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}]}
    [window] = r3d.openings_from_boxes(meta, cam)
    assert window["wall"] == "left"
    assert window["x"] == pytest.approx(1.0, abs=0.05)


def test_door_swing_is_not_offered_as_a_zone():
    cam = _true_camera()
    mask = _floor_rect_mask(cam, 0.0, 0.0, 4.0, 4.0)
    door = {"type": "door", "wall": "back", "x": 1.5, "y": 0.0, "w": 1.0, "h": 2.1}
    zones = r3d.zones_from_grid(r3d.floor_free_grid(mask, cam), cam, [door])
    for z in zones:
        overlaps = z["x"] < 2.5 and z["x"] + z["width_m"] > 1.5 and z["z"] < 1.0
        assert not overlaps


def test_aruco_cross_check_reports_mismatch():
    cam = _true_camera()
    square = [(2.0, 2.0), (2.2, 2.0), (2.2, 2.2), (2.0, 2.2)]
    corners = [_project(cam, x, 0.0, z) for x, z in square]
    exact = r3d.aruco_cross_check({"marker_corners": corners, "marker_size_cm": 20}, cam)
    assert exact["used"] and abs(exact["scale_mismatch_pct"]) < 1.0
    off = r3d.aruco_cross_check({"marker_corners": corners, "marker_size_cm": 25}, cam)
    assert off["scale_mismatch_pct"] == pytest.approx(-20.0, abs=1.0)
    assert r3d.aruco_cross_check({}, cam) == {"used": False, "scale_mismatch_pct": None}


# ── Service + API ─────────────────────────────────────────────────────────

@pytest.fixture
def scan(tmp_path):
    uploads, processed = tmp_path / "uploads", tmp_path / "processed"
    uploads.mkdir()
    processed.mkdir()
    cam = _true_camera()
    image = np.random.default_rng(0).integers(0, 255, (IMAGE_SIZE[1], IMAGE_SIZE[0], 3), np.uint8)
    cv2.imwrite(str(uploads / f"{UPLOAD_ID}_original.png"), image)
    cv2.imwrite(str(processed / f"{UPLOAD_ID}_free.png"), _floor_rect_mask(cam, 0.5, 1.0, 2.0, 3.0))
    (processed / f"{UPLOAD_ID}_scan.json").write_text(json.dumps({
        "image_size": list(IMAGE_SIZE), "hfov_deg": 65.0, "horizon_row": 480.0,
        "floor": {"x": 0, "y": 650, "w": 1280, "h": 300}, "walls": [], "doors": [], "windows": [],
    }))
    service = r3d.Room3DService(uploads, processed)
    return service, processed, cam


def test_build_writes_five_textures_and_returns_zones(scan):
    service, processed, cam = scan
    quad = [list(p) for p in _back_wall_quad(cam)]
    result = service.build(UPLOAD_ID, *ROOM, quad, vanishing_point=(640, 480))
    data = result.to_dict()
    for surface in r3d.SURFACES:
        name = data["textures"][surface].split("?")[0].rsplit("/", 1)[1]
        assert (processed / name).exists()
    assert data["textures"]["fallback_wall_color"].startswith("#")
    assert data["zones"] and data["zones"][0]["id"] == "Z1"
    assert data["camera"]["z"] == pytest.approx(6.0, abs=1e-3)


def test_suggest_falls_back_to_a_sensible_quad(scan):
    service, _, _ = scan
    s = service.suggest_corners(UPLOAD_ID).to_dict()
    assert len(s["corners"]) == 4 and s["image_size"] == list(IMAGE_SIZE)
    r3d.validate_corners(s["corners"], IMAGE_SIZE)     # usable as-is


def test_unknown_upload_raises(scan):
    service, _, _ = scan
    with pytest.raises(UploadNotFoundError):
        service.suggest_corners("0" * 32)
    with pytest.raises(UploadNotFoundError):
        service.suggest_corners("../../etc/passwd")


def test_api_converts_feet_and_reports_typed_errors(scan):
    service, _, cam = scan
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(room3d_router)
    app.dependency_overrides[get_room3d_service] = lambda: service
    client = TestClient(app)

    quad = [list(p) for p in _back_wall_quad(cam)]
    ok = client.post("/api/room3d", json={
        "upload_id": UPLOAD_ID, "unit": "ft", "width": 12, "length": 14, "height": 10,
        "back_wall_corners": quad,
    })
    assert ok.status_code == 200, ok.text
    assert ok.json()["dimensions_m"] == {"width": 3.658, "length": 4.267, "height": 3.048}

    too_big = client.post("/api/room3d", json={
        "upload_id": UPLOAD_ID, "unit": "m", "width": 40, "length": 4, "height": 3,
        "back_wall_corners": quad,
    })
    assert too_big.status_code == 422
    assert too_big.json()["error"]["code"] == "invalid_room_dimensions"

    missing = client.get("/api/room3d/suggest/" + "1" * 32)
    assert missing.status_code == 404


def test_floor_below_the_frame_becomes_an_assumed_zone():
    cam = _true_camera()
    mask = _floor_rect_mask(cam, 0.5, 1.0, 2.0, 3.0)
    assumed = r3d.below_frame_grid(cam, IMAGE_SIZE)
    zones = r3d.zones_from_grid(r3d.floor_free_grid(mask, cam), cam, assumed=assumed)
    seen = [z for z in zones if z["source"] == "auto"]
    guessed = [z for z in zones if z["source"] == "assumed"]
    assert seen and guessed
    assert zones[0]["source"] == "auto"            # what the photo shows comes first
    # Assumed zones lie nearer the camera than anything visible...
    _, v, _ = cam.project(np.array([2.0]), np.array([0.0]), np.array([guessed[0]["z"] + 0.01]))
    assert v[0] >= IMAGE_SIZE[1] - 1
    # ...and never overlap a seen zone.
    for g in guessed:
        for s in seen:
            assert (g["x"] >= s["x"] + s["width_m"] or s["x"] >= g["x"] + g["width_m"]
                    or g["z"] >= s["z"] + s["depth_m"] or s["z"] >= g["z"] + g["depth_m"])


@pytest.mark.parametrize("dims", [(3.0, 4.0, 2.7), (4.0, 5.0, 3.0), (6.0, 8.0, 3.2)])
def test_room_takes_the_entered_proportions(scan, dims):
    """The shopper's size sets the room; zones are mapped into that room."""
    service, _, cam = scan
    quad = [list(p) for p in _back_wall_quad(cam)]
    data = service.build(UPLOAD_ID, *dims, quad, vanishing_point=(640, 480)).to_dict()
    w, l, h = dims
    assert data["dimensions_m"] == {"width": w, "length": l, "height": h}
    assert data["zones"], "the free-floor patch should map to a zone"
    for zone in data["zones"]:
        assert 0 <= zone["x"] and zone["x"] + zone["width_m"] <= w + 1e-6
        assert 0 <= zone["z"] and zone["z"] + zone["depth_m"] <= l + 1e-6


def test_build_returns_the_lens_so_the_photo_can_be_projected(scan):
    """The scanner draws the layout on the photo through this camera."""
    service, _, cam = scan
    quad = [list(p) for p in _back_wall_quad(cam)]
    data = service.build(UPLOAD_ID, *ROOM, quad, vanishing_point=(640, 480)).to_dict()
    c = data["camera"]
    assert c["f"] == pytest.approx(cam.f, rel=1e-3)
    assert c["fy"] == pytest.approx(cam.fy, rel=1e-3)
    assert (c["image_w"], c["image_h"]) == tuple(float(v) for v in IMAGE_SIZE)
    # A back-wall corner projects onto the corner it was built from.
    u = data["vanishing_point"][0] + c["f"] * (0 - c["x"]) / c["z"]
    assert u == pytest.approx(quad[0][0], abs=0.5)


def test_floor_grid_debug_image_does_not_share_the_floor_texture_name():
    """'<id>_floor.jpg' is the 3D floor texture; the debug grid once used it too."""
    import inspect
    from app.services import image_processor
    src = inspect.getsource(image_processor)
    assert '_floorgrid{ext}' in src and '{upload_id}_floor{ext}' not in src
    assert r3d._TEXTURE_SUFFIX["floor"] == "floor"


def test_side_window_cut_by_the_photo_edge_runs_to_the_end_of_the_wall():
    """The part beyond the frame is unknown, so no furniture is put where it may be."""
    cam = _true_camera()
    pts = [_project(cam, 0.0, y, z) for y, z in [(2.0, 1.0), (2.0, 2.0), (1.0, 1.0), (1.0, 2.0)]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    box = {"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}
    whole = r3d.openings_from_boxes({"windows": [box], "image_size": list(IMAGE_SIZE)}, cam)[0]
    assert whole["x"] + whole["w"] < cam.length - 0.5          # inside the frame: as seen
    cut_box = {**box, "x": 0.0, "w": max(xs)}                    # touches the left edge
    cut = r3d.openings_from_boxes({"windows": [cut_box], "image_size": list(IMAGE_SIZE)}, cam)[0]
    assert cut["wall"] == "left"
    assert cut["x"] + cut["w"] == pytest.approx(cam.length, abs=1e-3)
    # A door at the frame edge is left as seen.
    door = r3d.openings_from_boxes({"doors": [cut_box], "image_size": list(IMAGE_SIZE)}, cam)
    assert all(d["x"] + d["w"] < cam.length - 0.01 for d in door)
