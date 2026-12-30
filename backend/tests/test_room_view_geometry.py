"""Far-wall detection, texture fill and floor mapping for the 3D room view."""

import math

import cv2
import numpy as np
import pytest

from app.cv.back_wall import detect_back_wall
from app.services import room_3d_service as r3d
from app.services.layout_service import LayoutService, Product, Zone

ROOM = (4.0, 5.0, 3.0)
IMG = (960, 640)        # (width, height)


def _camera(cx=2.0, cy=1.4, cz=6.5, vp=(480.0, 300.0)):
    f = (IMG[0] / 2) / math.tan(math.radians(65.0) / 2)
    return r3d.RoomCamera(vpx=vp[0], vpy=vp[1], f=f, fy=f, cx=cx, cy=cy, cz=cz,
                          width=ROOM[0], length=ROOM[1], height=ROOM[2])


def _px(cam, x, y, z):
    u, v, _ = cam.project(np.array([float(x)]), np.array([float(y)]), np.array([float(z)]))
    return [float(u[0]), float(v[0])]


def _render_room(cam, window=False):
    """A plain one-point-perspective room: distinct surface colours, dark edges."""
    W, L, H = ROOM
    img = np.zeros((IMG[1], IMG[0], 3), np.uint8)
    near = L        # nearest z drawn
    polys = {
        "floor": ([0, 0, 0], [W, 0, 0], [W, 0, near], [0, 0, near], (90, 140, 180)),
        "ceiling": ([0, H, 0], [W, H, 0], [W, H, near], [0, H, near], (235, 235, 235)),
        "left": ([0, 0, 0], [0, H, 0], [0, H, near], [0, 0, near], (200, 195, 190)),
        "right": ([W, 0, 0], [W, H, 0], [W, H, near], [W, 0, near], (185, 180, 175)),
        "back": ([0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0], (215, 210, 205)),
    }
    for name in ("floor", "ceiling", "left", "right", "back"):
        *pts, colour = polys[name]
        p = np.array([_px(cam, *q) for q in pts], np.int32)
        cv2.fillPoly(img, [p], colour)
        cv2.polylines(img, [p], True, (60, 60, 60), 2, cv2.LINE_AA)
    if window:
        # A bright window on the right wall, between z = 1 and 2.5 m.
        p = np.array([_px(cam, W, 1.0, 1.0), _px(cam, W, 2.2, 1.0),
                      _px(cam, W, 2.2, 2.5), _px(cam, W, 1.0, 2.5)], np.int32)
        cv2.fillPoly(img, [p], (250, 230, 120))
    return img


def _true_quad(cam):
    W, _, H = ROOM
    return [_px(cam, 0, H, 0), _px(cam, W, H, 0), _px(cam, W, 0, 0), _px(cam, 0, 0, 0)]


# ── Far-wall detection ────────────────────────────────────────────────────

@pytest.mark.parametrize("cx, vp", [(2.0, (480.0, 300.0)), (1.4, (420.0, 330.0))])
def test_far_wall_corners_are_found_from_the_photo(cx, vp):
    cam = _camera(cx=cx, vp=vp)
    found = detect_back_wall(_render_room(cam))
    assert found is not None
    tol = 0.02 * IMG[0]
    for got, want in zip(found.corners, _true_quad(cam)):
        assert abs(got[0] - want[0]) <= tol and abs(got[1] - want[1]) <= tol, (got, want)
    assert abs(found.vanishing_point[0] - vp[0]) <= tol
    assert abs(found.vanishing_point[1] - vp[1]) <= tol
    assert "base" in found.evidence and 0 < found.confidence <= 1


def test_no_wall_is_claimed_without_line_evidence():
    noise = np.random.default_rng(1).integers(0, 255, (IMG[1], IMG[0], 3), np.uint8)
    assert detect_back_wall(noise) is None
    assert detect_back_wall(np.full((IMG[1], IMG[0], 3), 200, np.uint8)) is None
    assert detect_back_wall(None) is None


def test_suggestion_prefers_the_photo_over_the_camera_guess(tmp_path):
    cam = _camera()
    uploads, processed = tmp_path / "u", tmp_path / "p"
    uploads.mkdir(); processed.mkdir()
    uid = "ef" * 16
    cv2.imwrite(str(uploads / f"{uid}_original.png"), _render_room(cam))
    service = r3d.Room3DService(uploads, processed)
    s = service.suggest_corners(uid, *[ROOM[0], ROOM[2], ROOM[1]])
    assert s.corner_source == "image_lines"
    for got, want in zip(s.corners, _true_quad(cam)):
        assert math.dist(got, want) <= 0.03 * IMG[0]


# ── Surfaces and textures ─────────────────────────────────────────────────

def test_correct_corners_give_every_surface_its_own_photo_region(tmp_path):
    """With the true corners the side walls and floor are sampled from the
    photo (the bug was a back wall that swallowed the whole frame)."""
    cam = _camera()
    img = _render_room(cam)
    quad = r3d.validate_corners(_true_quad(cam), IMG)
    solved = r3d.solve_camera(quad, ROOM, IMG, vanishing_point=(cam.vpx, cam.vpy), hfov_deg=65.0)
    for surface, colour in (("floor", (90, 140, 180)), ("left", (200, 195, 190)), ("back", (215, 210, 205))):
        tex, valid = r3d.warp_surface(img, solved, surface)
        assert valid.mean() > 0.3, surface
        median = np.median(tex[valid], axis=0)
        assert np.abs(median - colour).max() < 12, (surface, median)


def test_texture_orientation_back_wall_left_is_left_and_top_is_up():
    cam = _camera()
    img = _render_room(cam)
    # Mark the back wall's top-left area red in the photo.
    tl = _px(cam, 0.3, 2.7, 0.0)
    cv2.circle(img, (int(tl[0]), int(tl[1])), 6, (0, 0, 255), -1)
    quad = r3d.validate_corners(_true_quad(cam), IMG)
    solved = r3d.solve_camera(quad, ROOM, IMG, vanishing_point=(cam.vpx, cam.vpy), hfov_deg=65.0)
    tex, _ = r3d.warp_surface(img, solved, "back")
    red = np.argwhere((tex[..., 2] > 200) & (tex[..., 1] < 60))
    assert len(red), "marker missing from texture"
    row, col = red.mean(axis=0)
    # Image rows run top -> bottom; the marker is near the top-left.
    assert col < tex.shape[1] * 0.25 and row < tex.shape[0] * 0.25


def test_unseen_fill_never_copies_objects():
    """A window on a wall must not reappear in the part the photo missed."""
    tex = np.full((60, 100, 3), 180, np.uint8)
    tex[10:40, 10:35] = (250, 230, 120)          # window, in the seen part
    valid = np.zeros((60, 100), bool)
    valid[:, :50] = True                          # right half unseen
    r3d.fill_unseen(tex, valid, "right", np.array([200, 200, 200]))
    unseen = tex[:, 60:]
    assert np.abs(unseen.astype(int) - 180).max() <= 3, "the window was copied into the fill"


def test_fill_uses_the_surface_own_colour_not_a_global_grey():
    tex = np.zeros((40, 40, 3), np.uint8)
    tex[:, :20] = (60, 120, 160)                  # a wood-brown floor, seen half
    valid = np.zeros((40, 40), bool)
    valid[:, :20] = True
    r3d.fill_unseen(tex, valid, "floor", np.array([200, 200, 200]))
    assert np.abs(tex[:, 30].astype(int) - (60, 120, 160)).max() <= 3


# ── Floor mapping and zones ───────────────────────────────────────────────

def _solved():
    cam = _camera()
    quad = r3d.validate_corners(_true_quad(cam), IMG)
    return r3d.solve_camera(quad, ROOM, IMG, vanishing_point=(cam.vpx, cam.vpy), hfov_deg=65.0)


def test_floor_pixels_map_to_room_metres():
    cam = _solved()
    for x, z in ((0.5, 0.5), (2.0, 2.0), (3.5, 4.0)):
        u, v = _px(cam, x, 0.0, z)
        back = cam.floor_from_pixel(u, v)
        assert back is not None and math.dist(back, (x, z)) < 0.02


def test_zone_reaches_the_wall_when_the_mask_falls_a_pixel_short():
    """The free mask's edge one or two pixels below the wall base must not
    cost a strip of floor along the wall (beds could not back onto it)."""
    cam = _solved()
    W, L, _ = ROOM
    floor_poly = np.array([_px(cam, 0, 0, 0), _px(cam, W, 0, 0), _px(cam, W, 0, L), _px(cam, 0, 0, L)], np.int32)
    mask = np.zeros((IMG[1], IMG[0]), np.uint8)
    cv2.fillPoly(mask, [floor_poly], 255)
    mask = cv2.erode(mask, np.ones((5, 5), np.uint8))     # edge 2 px short everywhere
    grid = r3d.floor_free_grid(mask, cam)
    first_free_row = np.argmax(grid.any(axis=1))
    assert first_free_row * r3d.CELL_M <= 0.1


def test_mid_room_obstacles_stay_strict():
    cam = _solved()
    W, L, _ = ROOM
    floor_poly = np.array([_px(cam, 0, 0, 0), _px(cam, W, 0, 0), _px(cam, W, 0, L), _px(cam, 0, 0, L)], np.int32)
    mask = np.zeros((IMG[1], IMG[0]), np.uint8)
    cv2.fillPoly(mask, [floor_poly], 255)
    hole = np.array([_px(cam, 1.5, 0, 2.0), _px(cam, 2.5, 0, 2.0), _px(cam, 2.5, 0, 3.0), _px(cam, 1.5, 0, 3.0)], np.int32)
    cv2.fillPoly(mask, [hole], 0)                  # a rug-sized obstacle mid-room
    grid = r3d.floor_free_grid(mask, cam)
    c = r3d.CELL_M
    assert not grid[int(2.5 / c), int(2.0 / c)], "the obstacle's centre must stay occupied"
    assert not grid[int(2.03 / c), int(1.55 / c)], "mid-room edges are not loosened"


# ── Conservative layout on unseen floor ───────────────────────────────────

def test_unseen_zone_gets_no_tall_pieces_and_seen_zones_fill_first():
    tall = Product(1, "wardrobe", "Bedroom", "wardrobes", 1.0, 1.0, 0.6, 2.0, dims_source="model_measured")
    low = Product(2, "bench", "Bedroom", "benches", 1.0, 1.0, 0.4, 0.45, dims_source="model_measured")
    room = (4.0, 5.0, 3.0)
    assumed = Zone("Z2", 0.0, 4.2, 4.0, 0.8, source="assumed")
    result = LayoutService().arrange(room, [assumed], [tall, low])
    assert {p.product.id for p in result.placements} == {2}
    check = LayoutService().check_fit(tall, assumed, room)
    assert not check.fits and "outside your photo" in check.reason
