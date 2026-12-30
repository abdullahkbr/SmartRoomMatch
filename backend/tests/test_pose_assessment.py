"""`assess_pose` — the pure camera-pose diagnostic in room_3d_service."""

import builtins
import copy
import json
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.services import room_3d_service as r3d
from app.services.room_3d_service import (
    POSE_INSUFFICIENT,
    POSE_PASS,
    POSE_REVIEW,
    POSE_UNAVAILABLE,
    POSE_WARN,
    PoseAssessment,
    PoseRule,
    assess_pose,
)

IMG = (1280, 720)
DIMS = (3.6576, 3.048, 3.6576)
HORIZON = 283.50439963971456
#: The quad `suggest_quad` produced for that scan: TL, TR, BR, BL.
T3_QUAD = [(116.8, -342.0), (1163.2, -342.0), (1163.2, 684.0), (116.8, 684.0)]


def _floor_mask(top_row: int = 480, size=IMG) -> np.ndarray:
    iw, ih = size
    mask = np.zeros((ih, iw), dtype=np.uint8)
    mask[top_row:, :] = 255
    return mask


def _t3(**overrides):
    """The T3 situation, with any argument replaced."""
    args = dict(
        quad=T3_QUAD, dims_m=DIMS, image_size=IMG,
        quad_source="camera_model", vanishing_point=(640.0, HORIZON), vp_source="objects",
        hfov_deg=65.0, lens_source="default",
        floor_mask=_floor_mask(), floor_top_row=492.0, floor_top_estimator="percentile",
    )
    args.update(overrides)
    return assess_pose(**args)


#: Camera distance of the default `_user` quad (the room is 5 m long, so this
#: also exercises R4's warning; tests that care set their own).
USER_CZ = 6.5


def _user_quad(cz: float, dims=(4.0, 5.0, 3.0), size=IMG, hfov: float = 65.0, y0: float = 150.0):
    """A centred wall quad whose solved camera stands `cz` metres from it."""
    iw, _ = size
    f = (iw / 2.0) / math.tan(math.radians(hfov) / 2.0)
    wpx = f * dims[0] / cz
    hpx = wpx * dims[2] / dims[0]
    x0 = iw / 2.0 - wpx / 2.0
    return [(x0, y0), (x0 + wpx, y0), (x0 + wpx, y0 + hpx), (x0, y0 + hpx)], f


def _row_for_height(quad, camera_height_m: float, height_m: float = 3.0) -> float:
    """The horizon row that makes the solved camera `camera_height_m` above the floor."""
    bottom, top = quad[2][1], quad[0][1]
    return bottom - camera_height_m * (bottom - top) / height_m


def _user(cz: float = USER_CZ, **overrides):
    quad, _ = _user_quad(cz)
    args = dict(quad=quad, dims_m=(4.0, 5.0, 3.0), image_size=IMG, quad_source="user",
                vanishing_point=(640.0, _row_for_height(quad, 1.4)), vp_source="lines",
                hfov_deg=65.0, lens_source="exif")
    args.update(overrides)
    return assess_pose(**args)


# ── 1. The measured T3 geometry ───────────────────────────────────────────

def test_t3_geometry_is_flagged_by_the_rules_the_evidence_supports():
    a = _t3()
    assert isinstance(a, PoseAssessment) and all(isinstance(r, PoseRule) for r in a.rules.values())
    assert list(a.rules) == list(r3d.POSE_RULES)
    r = a.rules
    assert r["R1"].status == POSE_REVIEW and r["R1"].value["primary_share_of_floor"] > 0.6
    assert r["R2"].status == POSE_REVIEW
    assert r["R2"].value["difference_px"] == pytest.approx(684.0 - 492.0)
    assert r["R2"].value["difference_pct_of_height"] == pytest.approx(100 * 192 / 720)
    assert r["R3"].status == POSE_REVIEW and r["R3"].value["limits_reached"] == ["bottom", "top"]
    assert r["R4"].status == POSE_WARN
    assert r["R4"].value["cz_m"] == pytest.approx(3.512, abs=0.01)
    assert r["R4"].value["ratio"] == pytest.approx(1.152, abs=0.01)
    assert r["R4"].value["difference_m"] == pytest.approx(0.464, abs=0.01)
    assert r["R5"].status == POSE_UNAVAILABLE      # circular for a camera-model quad
    assert r["R6"].status == POSE_UNAVAILABLE
    assert r["R7"].value["cy_m"] == pytest.approx(1.428, abs=0.01)
    assert r["R7"].reliability == "low"
    assert r["R8"].status == POSE_UNAVAILABLE      # the lens is a default
    assert r["R9"].status == POSE_UNAVAILABLE      # the quad is a rectangle by construction
    assert r["R10"].status == POSE_UNAVAILABLE
    assert a.status == POSE_REVIEW


def test_the_camera_numbers_are_solve_cameras_own():
    a = _t3()
    cam = r3d.solve_camera(r3d.order_corners(np.array(T3_QUAD)), DIMS, IMG,
                           vanishing_point=(640.0, HORIZON), hfov_deg=65.0)
    assert a.rules["R4"].value["cz_m"] == pytest.approx(cam.cz)
    assert a.rules["R7"].value["cy_m"] == pytest.approx(cam.cy)


def test_clamp_limits_stay_in_step_with_suggest_quad():
    meta = {"horizon_row": HORIZON, "hfov_deg": 65.0,
            "floor": {"x": 0, "y": 456, "w": 1280, "h": 264}, "walls": []}
    quad, _ = r3d.suggest_quad(meta, IMG, room_m=DIMS)
    r3 = assess_pose(quad, DIMS, IMG, quad_source="camera_model").rules["R3"]
    assert r3.status == POSE_REVIEW and r3.value["limits_reached"] == ["bottom", "top"]


def test_a_healthy_doorway_suggestion_is_not_flagged():
    """The existing 'doorway camera' scenario (no clamp, base above the floor) stays clean."""
    size = (1280, 960)
    meta = {"horizon_row": 400.0, "hfov_deg": 65.0, "floor": {"x": 0, "y": 700, "w": 1280, "h": 260}}
    quad, vp = r3d.suggest_quad(meta, size, room_m=(4.0, 5.0, 3.0))
    a = assess_pose(quad, (4.0, 5.0, 3.0), size, quad_source="camera_model", vanishing_point=vp,
                    vp_source="model", hfov_deg=65.0, lens_source="default",
                    floor_mask=_floor_mask(700, size), floor_top_row=700.0,
                    floor_top_estimator="percentile")
    for rule in ("R1", "R2", "R3", "R4"):
        assert a.rules[rule].status == POSE_PASS, (rule, a.rules[rule])
    assert a.status == POSE_PASS


# ── 2. R1: floor overlap, two denominators ────────────────────────────────

def test_r1_reports_both_denominators_separately():
    size = (200, 100)
    mask = np.zeros((100, 200), np.uint8)
    mask[60:, :] = 255
    quad = [(50, 10), (150, 10), (150, 70), (50, 70)]
    r1 = assess_pose(quad, (4.0, 5.0, 3.0), size, quad_source="user", floor_mask=mask).rules["R1"]
    inside = 11 * 101                       # floor rows 60..70 x quad columns 50..150
    total = int((mask > 127).sum())
    clipped = 61 * 101
    v = r1.value
    assert v["floor_px_total"] == total == 40 * 200
    assert v["floor_px_inside_quad"] == pytest.approx(inside, rel=0.02)
    assert v["primary_share_of_floor"] == pytest.approx(inside / total, rel=0.02)
    assert v["quad_area_clipped_px"] == pytest.approx(clipped, rel=0.02)
    assert v["supplementary_share_of_clipped_quad"] == pytest.approx(inside / clipped, rel=0.02)
    assert v["primary_share_of_floor"] != pytest.approx(v["supplementary_share_of_clipped_quad"], rel=0.2)
    assert r1.threshold["applies_to"] == "primary" and r1.threshold["provisional"] is True


@pytest.mark.parametrize("top_row,expected", [(700, POSE_PASS), (600, POSE_REVIEW)])
def test_r1_status_follows_the_primary_share(top_row, expected):
    quad = [(100, 100), (1100, 100), (1100, 650), (100, 650)]
    r1 = assess_pose(quad, DIMS, IMG, quad_source="user", floor_mask=_floor_mask(top_row)).rules["R1"]
    assert r1.status == expected


def test_r1_warn_band():
    # 12 % of the floor inside the quad: warn, not review.
    mask = np.zeros((720, 1280), np.uint8)
    mask[600:720, :] = 255                         # 120 rows
    quad = [(0, 0), (1279, 0), (1279, 614), (0, 614)]      # rows 600..614 = 15 of 120 = 12.5 %
    r1 = assess_pose(quad, DIMS, IMG, quad_source="user", floor_mask=mask).rules["R1"]
    assert r1.status == POSE_WARN
    assert r1.value["primary_share_of_floor"] == pytest.approx(0.125, abs=0.01)


def test_r1_unavailable_without_a_usable_mask_and_never_raises():
    base = dict(quad=T3_QUAD, dims_m=DIMS, image_size=IMG)
    cases = {
        "none": None,
        "empty": np.zeros((720, 1280), np.uint8),
        "wrong_shape": np.full((100, 100), 255, np.uint8),
        "float_non_binary": np.full((720, 1280), 0.5, np.float32),
        "label_map": np.random.default_rng(0).integers(0, 6, (720, 1280)).astype(np.uint8),
        "complex": np.ones((720, 1280), np.complex64),
        "three_d": np.ones((720, 1280, 3), np.uint8),
        "string": "not a mask",
        "empty_list": [],
        "object": object(),
    }
    expected = {"none": "missing", "empty": "empty"}
    for name, mask in cases.items():
        r1 = assess_pose(**base, floor_mask=mask).rules["R1"]
        assert r1.status == POSE_UNAVAILABLE, name
        assert r1.note and "primary_share_of_floor" not in r1.value, name
        assert r1.value["mask_status"] == expected.get(name, "invalid"), name


def test_r1_accepts_a_boolean_mask_and_a_quad_outside_the_image():
    mask = _floor_mask() > 0
    r1 = assess_pose([(-500, -500), (-400, -500), (-400, -400), (-500, -400)], DIMS, IMG,
                     floor_mask=mask).rules["R1"]
    assert r1.value["floor_px_inside_quad"] == 0 and r1.status == POSE_PASS
    assert r1.value["quad_area_clipped_px"] == 0
    assert r1.value["supplementary_share_of_clipped_quad"] is None     # not a silent zero


def test_r1_tiny_mask_lowers_reliability():
    mask = np.zeros((720, 1280), np.uint8)
    mask[700:705, 0:50] = 255
    r1 = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=mask).rules["R1"]
    assert r1.reliability == "low"


# ── 3. R2: base row against the floor top ─────────────────────────────────

@pytest.mark.parametrize("floor_top,status", [
    (700.0, POSE_PASS),      # floor starts below the base: fine (furniture hides the start)
    (640.0, POSE_PASS),      # 44 px = 6.1 %
    (600.0, POSE_WARN),      # 84 px = 11.7 %
    (550.0, POSE_REVIEW),    # 134 px = 18.6 %
])
def test_r2_thresholds(floor_top, status):
    r2 = assess_pose(T3_QUAD, DIMS, IMG, floor_top_row=floor_top,
                     floor_top_estimator="percentile").rules["R2"]
    assert r2.status == status
    assert r2.value["difference_px"] == pytest.approx(684.0 - floor_top)


def test_r2_estimator_sets_reliability_and_a_different_percentile_moves_the_reading():
    percentile = assess_pose(T3_QUAD, DIMS, IMG, floor_top_row=492.0,
                             floor_top_estimator="percentile").rules["R2"]
    bbox = assess_pose(T3_QUAD, DIMS, IMG, floor_top_row=456.0, floor_top_estimator="bbox").rules["R2"]
    unknown = assess_pose(T3_QUAD, DIMS, IMG, floor_top_row=492.0).rules["R2"]
    assert percentile.reliability == "medium" and bbox.reliability == "low" == unknown.reliability
    assert bbox.value["difference_pct_of_height"] > percentile.value["difference_pct_of_height"]
    assert percentile.value["estimator"] == "percentile" and unknown.value["estimator"] is None


@pytest.mark.parametrize("bad", [None, "abc", -5, 721, float("nan"), float("inf"), True, [1]])
def test_r2_unavailable_for_missing_or_malformed_rows(bad):
    r2 = assess_pose(T3_QUAD, DIMS, IMG, floor_top_row=bad).rules["R2"]
    assert r2.status == POSE_UNAVAILABLE and r2.value is None


# ── 4. R3: clamp detection ────────────────────────────────────────────────

def _quad_rows(top, bottom):
    return [(300, top), (900, top), (900, bottom), (300, bottom)]


@pytest.mark.parametrize("top,bottom,reached", [
    (-342.0, 500.0, ["top"]),
    (-100.0, 684.0, ["bottom"]),
    (-342.0, 684.0, ["bottom", "top"]),
    (-100.0, 500.0, []),
    (-341.6, 683.6, ["bottom", "top"]),    # coordinates are rounded to 0.1 on the way out
    (-340.0, 680.0, []),                    # a few px inside is not a clamp
])
def test_r3_reports_which_limit_was_reached(top, bottom, reached):
    r3 = assess_pose(_quad_rows(top, bottom), DIMS, IMG, quad_source="camera_model").rules["R3"]
    assert r3.value["limits_reached"] == reached
    assert r3.status == (POSE_REVIEW if reached else POSE_PASS)
    assert r3.threshold["branch"] == "model"
    assert r3.threshold["limits_px"]["bottom"] == pytest.approx(684.0)
    assert r3.threshold["limits_px"]["top"] == pytest.approx(-342.0)


@pytest.mark.parametrize("source", ["user", "image_lines"])
def test_r3_does_not_apply_to_quads_suggest_quad_did_not_make(source):
    r3 = assess_pose(_quad_rows(-342.0, 684.0), DIMS, IMG, quad_source=source).rules["R3"]
    assert r3.status == POSE_UNAVAILABLE and r3.value is None


def test_r3_unknown_origin_is_tested_against_both_branches_and_only_warns():
    on_model = assess_pose(_quad_rows(-342.0, 684.0), DIMS, IMG).rules["R3"]
    assert on_model.status == POSE_WARN and on_model.value["branch"] == "unknown"
    assert {"bottom", "top"} <= set(on_model.value["limits_reached"])
    on_fallback = assess_pose(_quad_rows(100.0, 0.9 * 720), DIMS, IMG).rules["R3"]
    assert on_fallback.status == POSE_WARN and "bottom" in on_fallback.value["limits_reached"]


def test_r3_model_limits_are_not_applied_to_fallback_geometry_and_vice_versa():
    # 0.92 * 720: past the fallback's 0.9 cap, short of the model's 0.95 cap.
    quad = _quad_rows(100.0, 0.92 * 720)
    assert assess_pose(quad, DIMS, IMG, quad_source="camera_model").rules["R3"].status == POSE_PASS
    fb = assess_pose(quad, DIMS, IMG, quad_source="floor_detection").rules["R3"]
    assert fb.status == POSE_WARN and fb.value["branch"] == "fallback"
    # 0.94 * 720 is past 0.9 too; a fallback quad never has the 0.95 limit.
    assert "bottom" in assess_pose(_quad_rows(100.0, 0.95 * 720), DIMS, IMG,
                                   quad_source="wall_detection").rules["R3"].value["limits_reached"]


def test_r3_fallback_lower_bound_and_x_limits():
    low = assess_pose(_quad_rows(0.0, 0.35 * 720), DIMS, IMG, quad_source="default").rules["R3"]
    assert "bottom_min" in low.value["limits_reached"] and low.status == POSE_WARN
    left = assess_pose([(0.04 * 1280, 50), (900, 50), (900, 500), (0.04 * 1280, 500)],
                       DIMS, IMG, quad_source="wall_detection").rules["R3"]
    assert "left_min" in left.value["limits_reached"]
    right = assess_pose([(300, 50), (0.96 * 1280, 50), (0.96 * 1280, 500), (300, 500)],
                        DIMS, IMG, quad_source="wall_detection").rules["R3"]
    assert "right_max" in right.value["limits_reached"]


def test_r3_model_x_limits_are_reported_and_need_review():
    wide = [(-0.475 * 1280, 100), (1.475 * 1280, 100), (1.475 * 1280, 500), (-0.475 * 1280, 500)]
    r3 = assess_pose(wide, DIMS, IMG, quad_source="camera_model").rules["R3"]
    assert set(r3.value["limits_reached"]) == {"left", "right"} and r3.status == POSE_REVIEW


def test_r3_tracks_the_real_fallback_branch_of_suggest_quad():
    """Every fallback clamp, produced by the real suggest_quad, is recognised."""
    size = (1280, 960)
    low_floor = {"floor": {"x": 0, "y": 900, "w": 1280, "h": 60}, "walls": []}
    quad, vp = r3d.suggest_quad(low_floor, size, room_m=(4.0, 5.0, 3.0))
    assert vp is None and quad[2][1] == pytest.approx(0.9 * 960)
    r3 = assess_pose(quad, (4.0, 5.0, 3.0), size, quad_source="floor_detection").rules["R3"]
    assert r3.value["limits_reached"] == ["bottom"]
    # A narrow room makes the proportional top row overshoot: the top clamp.
    tall, _ = r3d.suggest_quad({"floor": {"x": 0, "y": 500, "w": 1280, "h": 460}, "walls": []},
                               size, room_m=(2.0, 5.0, 3.0))
    assert tall[0][1] == pytest.approx(-0.475 * 960)
    assert "top" in assess_pose(tall, (2.0, 5.0, 3.0), size,
                                quad_source="floor_detection").rules["R3"].value["limits_reached"]
    # A wall box touching the frame is cut to the fallback's 4 % margin.
    walls = {"floor": {"x": 0, "y": 600, "w": 1280, "h": 360},
             "walls": [{"x": 0, "y": 100, "w": 1150, "h": 500}]}
    boxed, _ = r3d.suggest_quad(walls, size, room_m=(4.0, 5.0, 3.0))
    assert boxed[0][0] == pytest.approx(0.04 * 1280)
    assert "left_min" in assess_pose(boxed, (4.0, 5.0, 3.0), size,
                                     quad_source="wall_detection").rules["R3"].value["limits_reached"]


def test_r3_does_not_change_the_quad():
    quad = np.array(T3_QUAD, dtype=float)
    before = quad.copy()
    assess_pose(quad, DIMS, IMG, quad_source="camera_model")
    assert np.array_equal(quad, before)


# ── 5. R4: camera distance is a warning only ──────────────────────────────

def test_r4_warns_but_never_rejects_when_the_camera_is_far_beyond_the_length():
    a = _user(cz=12.0)                       # 2.4x the 5 m length
    r4 = a.rules["R4"]
    assert r4.value["cz_m"] == pytest.approx(12.0, abs=0.01)
    assert r4.value["ratio"] == pytest.approx(2.4, abs=0.01)
    assert r4.status == POSE_WARN and r4.threshold["never_review"] is True
    assert a.status == POSE_WARN             # nothing else flagged, so nothing reaches review
    assert all(r.status != POSE_REVIEW for r in a.rules.values())


def test_r4_slightly_beyond_the_length_is_within_tolerance():
    # cz = L + 0.2 m: inside max(0.3, 10 % of 5 m) = 0.5 m.
    assert _user(cz=5.2).rules["R4"].status == POSE_PASS
    assert _user(cz=5.6).rules["R4"].status == POSE_WARN
    assert _user(cz=3.0).rules["R4"].status == POSE_PASS


def test_r4_reliability_depends_on_the_lens_source():
    assert _user(cz=4.0, lens_source="exif").rules["R4"].reliability == "medium"
    assert _user(cz=4.0, lens_source="default").rules["R4"].reliability == "low"
    assert _user(cz=4.0, lens_source=None).rules["R4"].reliability == "low"


def test_r4_is_unavailable_without_a_valid_lens():
    for bad in (None, 0, 180, -10, float("nan"), "wide", True):
        r4 = _user(cz=4.0, hfov_deg=bad).rules["R4"]
        assert r4.status == POSE_UNAVAILABLE and r4.value is None, bad


# ── 6. R5 and R6: unavailable when circular ───────────────────────────────

@pytest.mark.parametrize("source", ["camera_model", "default", "wall_detection",
                                    "floor_detection", None, "something-else"])
def test_r5_and_r6_are_unavailable_for_circular_or_unknown_quads(source):
    a = _user(quad_source=source)
    assert a.rules["R5"].status == POSE_UNAVAILABLE and a.rules["R5"].value is None
    assert a.rules["R6"].status == POSE_UNAVAILABLE and a.rules["R6"].value is None


def test_r5_image_lines_needs_a_measured_top_edge():
    assert _user(quad_source="image_lines").rules["R5"].status == POSE_UNAVAILABLE
    measured = _user(quad_source="image_lines", top_edge_measured=True).rules["R5"]
    assert measured.status != POSE_UNAVAILABLE and measured.reliability == "low"
    assert _user(quad_source="image_lines", top_edge_measured=False).rules["R5"].status == POSE_UNAVAILABLE


def test_r5_compares_the_implied_height_with_the_typed_one():
    ok = _user(cz=4.0).rules["R5"]                   # the quad is exactly 4 : 3
    assert ok.status == POSE_PASS and ok.value["implied_height_m"] == pytest.approx(3.0, abs=1e-6)
    quad, _ = _user_quad(4.0)
    top = quad[0][1]
    low = [(x, y if i < 2 else top + (y - top) * 0.7) for i, (x, y) in enumerate(quad)]
    short = assess_pose(low, (4.0, 5.0, 3.0), IMG, quad_source="user").rules["R5"]
    assert short.status == POSE_WARN and short.value["difference_pct"] == pytest.approx(-30.0, abs=0.1)


def test_r6_needs_a_measured_vanishing_point_and_grades_the_position():
    centred = _user().rules["R6"]
    assert centred.status == POSE_PASS and centred.value["cx_over_width"] == pytest.approx(0.5, abs=0.01)
    assert _user(vp_source="objects").rules["R6"].status == POSE_UNAVAILABLE
    assert _user(vanishing_point=None).rules["R6"].status == POSE_UNAVAILABLE
    quad, _ = _user_quad(USER_CZ)
    x0, per_m = quad[0][0], (quad[1][0] - quad[0][0]) / 4.0
    assert _user(vanishing_point=(x0 + 4.4 * per_m, 400.0)).rules["R6"].status == POSE_WARN     # 1.1 W
    assert _user(vanishing_point=(x0 + 8.0 * per_m, 400.0)).rules["R6"].status == POSE_REVIEW   # 2 W


# ── 7. R7: camera height and the horizon source ───────────────────────────

def test_r7_reliability_follows_the_horizon_source():
    strong = _user(vp_source="lines").rules["R7"]
    user = _user(vp_source="user").rules["R7"]
    objects = _user(vp_source="objects").rules["R7"]
    assumed = _user(vp_source="default").rules["R7"]
    unknown = _user(vp_source=None).rules["R7"]
    assert strong.reliability == user.reliability == "medium"
    assert objects.reliability == assumed.reliability == unknown.reliability == "low"
    assert strong.value["cy_m"] == objects.value["cy_m"] == pytest.approx(1.4, abs=0.01)
    assert objects.value["vp_source"] == "objects" and "objects" in objects.note


def test_r7_never_reviews_and_flags_implausible_heights():
    quad, _ = _user_quad(USER_CZ)
    high = _user(vanishing_point=(640.0, _row_for_height(quad, 2.9))).rules["R7"]
    assert high.status == POSE_WARN and high.threshold["never_review"] is True
    assert _user(vanishing_point=(640.0, _row_for_height(quad, 2.0))).rules["R7"].status == POSE_PASS
    assert _user(vanishing_point=(640.0, _row_for_height(quad, 0.2))).rules["R7"].status == POSE_WARN


def test_r7_unavailable_without_a_vanishing_point_and_reports_a_moved_row():
    assert _user(vanishing_point=None).rules["R7"].status == POSE_UNAVAILABLE
    moved = _user(vanishing_point=(640.0, 100.0)).rules["R7"]      # above the wall's top (150)
    assert moved.value["vanishing_row_supplied"] == 100.0
    assert moved.value["vanishing_row_used"] > 150.0 and "moved" in moved.note


def test_r7_for_a_camera_model_quad_is_low_reliability_even_with_a_line_horizon():
    r7 = _t3(vp_source="lines").rules["R7"]
    assert r7.reliability == "low" and "restates" in r7.note


# ── 8. R8: measured versus assumed lens ───────────────────────────────────

def test_r8_distinguishes_exif_from_default():
    exif = _user(lens_source="exif", hfov_deg=75.0).rules["R8"]
    default = _user(lens_source="default", hfov_deg=65.0).rules["R8"]
    unknown = _user(lens_source=None, hfov_deg=65.0).rules["R8"]
    assert exif.status == POSE_PASS and exif.reliability == "medium"
    assert default.status == POSE_UNAVAILABLE and default.reliability == "low"
    assert unknown.status == POSE_UNAVAILABLE and unknown.reliability == "low"
    assert default.value == {"hfov_deg": 65.0, "lens_source": "default"}     # reported, not endorsed
    assert "assumption" in default.note and "unknown" in unknown.note


def test_r8_flags_an_implausible_measured_lens_and_rejects_invalid_values():
    assert _user(lens_source="exif", hfov_deg=150.0).rules["R8"].status == POSE_WARN
    assert _user(lens_source="exif", hfov_deg=20.0).rules["R8"].status == POSE_WARN
    for bad in (None, 0, 180, 400, float("nan"), "wide", True):
        assert _user(hfov_deg=bad).rules["R8"].status == POSE_UNAVAILABLE


def test_r8_never_claims_a_solved_lens():
    for a in (_user(), _t3()):
        r8 = a.rules["R8"]
        assert set(r8.value) == {"hfov_deg", "lens_source"}


# ── 9. R9: keystone from independently supplied corners ───────────────────

TRAPEZOID = [(300, 100), (800, 100), (780, 400), (340, 400)]       # top 500, bottom 440


def test_r9_reads_a_user_trapezoid_without_rectifying_it():
    quad = np.array(TRAPEZOID, dtype=float)
    before = quad.copy()
    r9 = assess_pose(quad, (4.0, 5.0, 3.0), IMG, quad_source="user").rules["R9"]
    assert r9.status == POSE_WARN
    assert r9.value["top_width_px"] == 500 and r9.value["bottom_width_px"] == 440
    assert r9.value["difference_pct_of_mean"] == pytest.approx(100 * 60 / 470)
    assert np.array_equal(quad, before)


def test_r9_small_keystone_passes_and_the_sign_is_reported():
    slight = [(300, 100), (800, 100), (790, 400), (310, 400)]          # 500 vs 480 = 4.1 %
    r9 = assess_pose(slight, (4.0, 5.0, 3.0), IMG, quad_source="user").rules["R9"]
    assert r9.status == POSE_PASS and r9.value["difference_pct_of_mean"] > 0
    wider_bottom = [(340, 100), (780, 100), (800, 400), (300, 400)]
    assert assess_pose(wider_bottom, (4.0, 5.0, 3.0), IMG,
                       quad_source="user").rules["R9"].value["difference_pct_of_mean"] < 0


@pytest.mark.parametrize("source", ["camera_model", "default", "wall_detection", None])
def test_r9_unavailable_for_circular_sources_even_if_the_shape_is_a_trapezoid(source):
    assert assess_pose(TRAPEZOID, (4.0, 5.0, 3.0), IMG, quad_source=source).rules["R9"].status == POSE_UNAVAILABLE


def test_r9_unavailable_for_an_exact_rectangle_whatever_its_source():
    rect = [(300, 100), (800, 100), (800, 400), (300, 400)]
    for source in ("user", "image_lines"):
        r9 = assess_pose(rect, (4.0, 5.0, 3.0), IMG, quad_source=source).rules["R9"]
        assert r9.status == POSE_UNAVAILABLE and "rectangle" in r9.note


# ── 10. R10 ───────────────────────────────────────────────────────────────

def test_r10_is_unavailable_and_carries_no_invented_score():
    for a in (_t3(), _user()):
        r10 = a.rules["R10"]
        assert r10.status == POSE_UNAVAILABLE and r10.value is None and r10.threshold is None
        assert r10.reliability == "none"


# ── 11. Missing and malformed input ───────────────────────────────────────

def test_malformed_optional_inputs_make_their_rules_unavailable_not_an_error():
    a = assess_pose(
        T3_QUAD, DIMS, IMG,
        quad_source=3, vanishing_point="abc", vp_source=[1], hfov_deg="wide", lens_source=3,
        floor_mask=object(), floor_top_row="x", floor_top_estimator=9, top_edge_measured="yes")
    for rule in ("R1", "R2", "R4", "R5", "R6", "R7", "R8", "R9", "R10"):
        assert a.rules[rule].status == POSE_UNAVAILABLE, rule
    assert a.rules["R3"].status in (POSE_PASS, POSE_WARN)       # needs only the quad


@pytest.mark.parametrize("vp", [(1,), (1, 2, 3), (float("nan"), 5), "ab", [[1, 2], [3, 4]], b"xy"])
def test_a_malformed_vanishing_point_is_ignored(vp):
    assert _user(vanishing_point=vp).rules["R7"].status == POSE_UNAVAILABLE


def test_no_optional_input_at_all():
    a = assess_pose(T3_QUAD, DIMS, IMG)
    unavailable = {k for k, r in a.rules.items() if r.status == POSE_UNAVAILABLE}
    assert unavailable == {"R1", "R2", "R4", "R5", "R6", "R7", "R8", "R9", "R10"}


@pytest.mark.parametrize("quad", [
    [(0, 0), (1, 0), (1, 1)],                                  # three points
    [(0, 0), (1, 0), (1, 1), (float("nan"), 1)],
    "abcd",
    [(10, 10), (10, 10), (10, 50), (10, 50)],                  # zero width
    [(10, 10), (50, 10), (50, 10), (10, 10)],                  # zero height
])
def test_a_malformed_required_quad_is_a_value_error(quad):
    with pytest.raises(ValueError):
        assess_pose(quad, DIMS, IMG)


@pytest.mark.parametrize("dims", [(0, 1, 1), (1, 2), (1, -1, 2), (float("nan"), 1, 1), "abc"])
def test_malformed_dimensions_are_a_value_error(dims):
    with pytest.raises(ValueError):
        assess_pose(T3_QUAD, dims, IMG)


@pytest.mark.parametrize("size", [(0, 10), (10,), (-5, 5), "ab", (float("inf"), 10)])
def test_malformed_image_size_is_a_value_error(size):
    with pytest.raises(ValueError):
        assess_pose(T3_QUAD, DIMS, size)


def test_overall_status_takes_the_worst_measured_rule():
    def rule(status):
        return PoseRule(status, "low", "x")
    overall = r3d._pose_overall
    # No measured rule is not a pass; neither is one trivially passing rule.
    assert overall({"R1": rule(POSE_UNAVAILABLE)}) == POSE_INSUFFICIENT
    assert overall({}) == POSE_INSUFFICIENT
    assert overall({"R3": rule(POSE_PASS), "R1": rule(POSE_UNAVAILABLE)}) == POSE_INSUFFICIENT
    # warn and review are never downgraded, however little else was measured.
    assert overall({"R3": rule(POSE_WARN)}) == POSE_WARN
    assert overall({"R3": rule(POSE_REVIEW)}) == POSE_REVIEW
    assert overall({"R1": rule(POSE_PASS), "R3": rule(POSE_WARN)}) == POSE_WARN
    assert overall({"R2": rule(POSE_WARN), "R3": rule(POSE_REVIEW), "R4": rule(POSE_PASS)}) == POSE_REVIEW
    # pass needs enough measured rules including floor evidence.
    assert overall({"R1": rule(POSE_PASS), "R2": rule(POSE_PASS), "R3": rule(POSE_PASS)}) == POSE_PASS
    assert overall({"R1": rule(POSE_PASS), "R2": rule(POSE_PASS)}) == POSE_INSUFFICIENT      # only 2
    assert overall({"R3": rule(POSE_PASS), "R4": rule(POSE_PASS), "R7": rule(POSE_PASS)}) == POSE_INSUFFICIENT
    assert overall({"R2": rule(POSE_PASS), "R3": rule(POSE_PASS), "R4": rule(POSE_PASS),
                    "R8": rule(POSE_UNAVAILABLE)}) == POSE_PASS


# ── 12. Purity ────────────────────────────────────────────────────────────

def test_inputs_are_not_mutated():
    quad = np.array(T3_QUAD, dtype=float)
    mask = _floor_mask()
    dims = [*DIMS]
    size = [*IMG]
    vp = [640.0, HORIZON]
    snapshot = [copy.deepcopy(x) for x in (quad, mask, dims, size, vp)]
    assess_pose(quad, dims, size, quad_source="camera_model", vanishing_point=vp, vp_source="objects",
                hfov_deg=65.0, lens_source="default", floor_mask=mask, floor_top_row=492.0,
                floor_top_estimator="percentile")
    for now, before in zip((quad, mask, dims, size, vp), snapshot):
        assert np.array_equal(np.asarray(now), np.asarray(before))
    list_quad = [list(p) for p in T3_QUAD]
    before = copy.deepcopy(list_quad)
    assess_pose(list_quad, DIMS, IMG, quad_source="user")
    assert list_quad == before


def test_it_is_deterministic_and_json_serialisable():
    a, b = _t3(), _t3()
    assert a.to_dict() == b.to_dict()
    text = json.dumps(a.to_dict())
    assert json.loads(text)["status"] == POSE_REVIEW


def test_it_touches_neither_the_filesystem_nor_image_files(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("assess_pose must not do I/O")
    monkeypatch.setattr(builtins, "open", boom)
    monkeypatch.setattr(cv2, "imwrite", boom)
    monkeypatch.setattr(cv2, "imread", boom)
    monkeypatch.setattr(Path, "write_bytes", boom)
    monkeypatch.setattr(Path, "write_text", boom)
    try:
        assert _t3().status == POSE_REVIEW
    finally:
        monkeypatch.undo()


# ── Who may call it ───────────────────────────────────────────────────────

def test_assess_pose_is_called_only_by_the_service_check_and_nothing_else():
    """The diagnostic feeds one place: `Room3DService._assess`, which guards geometry."""
    import re
    root = Path(__file__).resolve().parents[2]
    own = root / "backend" / "app" / "services" / "room_3d_service.py"
    source = own.read_text(encoding="utf-8")
    calls = [m.start() for m in re.finditer(r"assess_pose\(", source)]
    assert len(calls) == 2                                   # its definition and its one call
    method = source.index("    def _assess(")
    assert method < calls[1] < source.index("\n    def ", method + 10)
    offenders = []
    for folder, suffixes in ((root / "backend" / "app", {".py"}),
                             (root / "frontend" / "assets" / "js", {".js", ".mjs"})):
        for path in folder.rglob("*"):
            if path.suffix in suffixes and path != own and re.search(
                    r"assess_pose\s*\(", path.read_text(encoding="utf-8", errors="ignore")):
                offenders.append(str(path.relative_to(root)))
    assert offenders == []


# ═══ Stage A corrections ═══════════════════════════════════════════════════
# Overall status, R1 masks and clipping, R2 base edge, independence, boundaries.

def _polygon_clip_area_perimeter(poly, x0, y0, x1, y1):
    """Area and perimeter of `poly` clipped to a rectangle (Sutherland-Hodgman)."""
    def clip(points, inside, cross):
        out = []
        for i, cur in enumerate(points):
            prev = points[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        return out

    pts = [tuple(map(float, p)) for p in poly]
    for edge in ("l", "r", "t", "b"):
        if not pts:
            break
        if edge == "l":
            inside = lambda p: p[0] >= x0
            cross = lambda a, b: (x0, a[1] + (b[1] - a[1]) * (x0 - a[0]) / (b[0] - a[0]))
        elif edge == "r":
            inside = lambda p: p[0] <= x1
            cross = lambda a, b: (x1, a[1] + (b[1] - a[1]) * (x1 - a[0]) / (b[0] - a[0]))
        elif edge == "t":
            inside = lambda p: p[1] >= y0
            cross = lambda a, b: (a[0] + (b[0] - a[0]) * (y0 - a[1]) / (b[1] - a[1]), y0)
        else:
            inside = lambda p: p[1] <= y1
            cross = lambda a, b: (a[0] + (b[0] - a[0]) * (y1 - a[1]) / (b[1] - a[1]), y1)
        pts = clip(pts, inside, cross)
    if len(pts) < 3:
        return 0.0, 0.0
    area = abs(sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))) / 2
    perim = sum(math.dist(pts[i - 1], pts[i]) for i in range(len(pts)))
    return area, perim


@pytest.mark.parametrize("quad", [
    [(-100, -50), (500, -50), (450, 300), (-50, 300)],            # clipped by the top and left edges
    [(300, 100), (900, 100), (800, 500), (400, 500)],            # trapezoid, wholly inside
    [(800, 200), (1500, 200), (1500, 650), (700, 650)],          # clipped by the right edge
    [(100, -400), (1200, -400), (1100, 560), (200, 560)],        # tall trapezoid, top far outside
])
def test_r1_pixel_counts_match_the_clipped_polygon_geometry(quad):
    size = (1280, 720)
    floor_top = 300
    mask = np.zeros((720, 1280), np.uint8)
    mask[floor_top:, :] = 255
    v = assess_pose(quad, DIMS, size, quad_source="user", floor_mask=mask).rules["R1"].value
    area, perim = _polygon_clip_area_perimeter(quad, -0.5, -0.5, 1279.5, 719.5)
    inside_area, inside_perim = _polygon_clip_area_perimeter(quad, -0.5, floor_top - 0.5, 1279.5, 719.5)
    # OpenCV fills the boundary too: the count exceeds the area by about half the perimeter.
    assert v["quad_area_clipped_px"] == pytest.approx(area, abs=0.6 * perim + 4)
    assert v["floor_px_inside_quad"] == pytest.approx(inside_area, abs=0.6 * inside_perim + 4)
    assert v["floor_px_total"] == (720 - floor_top) * 1280
    assert v["primary_share_of_floor"] == pytest.approx(v["floor_px_inside_quad"] / v["floor_px_total"])
    if v["quad_area_clipped_px"]:
        assert v["supplementary_share_of_clipped_quad"] == pytest.approx(
            v["floor_px_inside_quad"] / v["quad_area_clipped_px"])


def test_r1_partially_clipped_quad_has_exact_rectangle_counts():
    # Corners at (-50,-30) .. (150,70) on a 200x100 image: the part inside is x 0..150, y 0..70.
    quad = [(-50, -30), (150, -30), (150, 70), (-50, 70)]
    mask = np.zeros((100, 200), np.uint8)
    mask[40:, :] = 255
    v = assess_pose(quad, DIMS, (200, 100), quad_source="user", floor_mask=mask).rules["R1"].value
    assert v["quad_area_clipped_px"] == 151 * 71
    assert v["floor_px_inside_quad"] == 151 * (70 - 40 + 1)
    assert v["floor_px_total"] == 60 * 200


@pytest.mark.parametrize("make", [
    lambda m: m,                                    # bool
    lambda m: m.astype(np.uint8),                   # 0/1
    lambda m: m.astype(np.uint8) * 255,             # 0/255
    lambda m: m.astype(np.int16),                   # 0/1, signed
    lambda m: m.astype(np.int32) * 255,
    lambda m: m.astype(np.float32),                 # 0.0/1.0
])
def test_r1_reads_every_binary_mask_representation_identically(make):
    base = np.zeros((720, 1280), bool)
    base[600:, :] = True
    reference = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=base).rules["R1"].value
    got = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=make(base)).rules["R1"].value
    assert got == reference and got["mask_status"] == "ok" and got["floor_px_total"] == 120 * 1280


def test_r1_distinguishes_an_empty_mask_from_an_invalid_one():
    empty = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=np.zeros((720, 1280), np.uint8)).rules["R1"]
    zeros01 = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=np.zeros((720, 1280), bool)).rules["R1"]
    invalid = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=np.full((720, 1280), 7, np.uint8)).rules["R1"]
    shaped = assess_pose(T3_QUAD, DIMS, IMG, floor_mask=np.ones((10, 10), np.uint8)).rules["R1"]
    assert empty.value["mask_status"] == zeros01.value["mask_status"] == "empty"
    assert empty.value["floor_px_total"] == 0 and "empty" in empty.note
    assert invalid.value["mask_status"] == shaped.value["mask_status"] == "invalid"
    assert "binary" in invalid.value["detail"] and "not resampled" in shaped.value["detail"]
    assert all(r.status == POSE_UNAVAILABLE for r in (empty, zeros01, invalid, shaped))


def test_r1_a_label_map_is_not_mistaken_for_a_mask():
    labels = np.zeros((720, 1280), np.uint8)
    labels[600:, :] = 3                                # class id 3, not "floor = 255"
    assert assess_pose(T3_QUAD, DIMS, IMG, floor_mask=labels).rules["R1"].value["mask_status"] == "invalid"


@pytest.mark.parametrize("rows,status", [
    (4, POSE_PASS),         # 4 of 40 floor rows = exactly 10 % of the floor: strict ">" so still a pass
    (5, POSE_WARN),
    (10, POSE_WARN),        # exactly 25 %
    (11, POSE_REVIEW),
])
def test_r1_exact_threshold_boundaries(rows, status):
    size = (100, 100)
    mask = np.zeros((100, 100), np.uint8)
    mask[60:, :] = 255                                  # 40 floor rows: one row = 2.5 % of the floor
    quad = [(0, 0), (99, 0), (99, 59 + rows), (0, 59 + rows)]
    r1 = assess_pose(quad, DIMS, size, quad_source="user", floor_mask=mask).rules["R1"]
    assert r1.value["primary_share_of_floor"] == pytest.approx(rows / 40)
    assert r1.status == status


# ── R2: which "base" ──────────────────────────────────────────────────────

def test_r2_rates_the_mean_of_the_bottom_corners_and_reports_the_lowest():
    tilted = [(300, 100), (900, 100), (900, 520), (300, 480)]      # bottom rows 480 and 520
    r2 = assess_pose(tilted, DIMS, IMG, floor_top_row=400.0, floor_top_estimator="percentile").rules["R2"]
    assert r2.value["base_row_px"] == 500.0 and r2.value["lowest_corner_row_px"] == 520.0
    assert r2.value["base_tilt_px"] == 40.0 and "tilted" in r2.note
    assert r2.value["difference_px"] == 100.0                      # the mean, not 120
    # R3 looks at the lowest corner instead; both readings are documented in the output.
    assert assess_pose(tilted, DIMS, IMG, quad_source="camera_model").rules["R3"].value[
        "lowest_bottom_row_px"] == 520.0


def test_r2_is_independent_of_corner_order_and_of_a_trapezoid_shape():
    import itertools
    base = [(300, 100), (900, 100), (800, 500), (400, 500)]         # trapezoid, level base
    rect = [(300, 100), (900, 100), (900, 500), (300, 500)]
    want = assess_pose(rect, DIMS, IMG, floor_top_row=450.0).rules["R2"].to_dict()
    assert assess_pose(base, DIMS, IMG, floor_top_row=450.0).rules["R2"].to_dict() == want
    for perm in itertools.permutations(base):
        got = assess_pose(list(perm), DIMS, IMG, floor_top_row=450.0).rules["R2"].to_dict()
        assert got == want, perm


@pytest.mark.parametrize("floor_top,status", [
    (820.0, POSE_PASS),     # 80 px of 1000 = exactly 8 %: not above the warn threshold
    (819.0, POSE_WARN),
    (750.0, POSE_WARN),     # exactly 15 %
    (749.0, POSE_REVIEW),
])
def test_r2_exact_threshold_boundaries(floor_top, status):
    quad = [(300, 100), (900, 100), (900, 900), (300, 900)]
    r2 = assess_pose(quad, DIMS, (1280, 1000), floor_top_row=floor_top).rules["R2"]
    assert r2.status == status


# ── Overall status: counts, never a pass from too little ─────────────────

def test_only_r3_measured_is_insufficient_evidence_not_pass():
    quad = [(300, 100), (900, 100), (900, 500), (300, 500)]
    a = assess_pose(quad, DIMS, IMG, quad_source="camera_model")
    assert a.rules["R3"].status == POSE_PASS
    assert a.measured_rules == ("R3",) and a.measured_count == 1 and a.unavailable_count == 9
    assert a.status == POSE_INSUFFICIENT


def test_no_rule_measured_is_insufficient_evidence():
    quad = [(300, 100), (900, 100), (900, 500), (300, 500)]
    a = assess_pose(quad, DIMS, IMG, quad_source="image_lines")
    assert a.measured_count == 0 and a.unavailable_count == 10 and a.measured_rules == ()
    assert a.status == POSE_INSUFFICIENT
    assert a.to_dict()["measured_count"] == 0 and a.to_dict()["status"] == POSE_INSUFFICIENT


def test_overall_never_downgrades_warn_or_review_when_little_is_measured():
    on_limit = [(300, -342.0), (900, -342.0), (900, 500), (300, 500)]
    unknown = assess_pose(on_limit, DIMS, IMG)                         # origin unknown: R3 warns
    assert unknown.measured_count == 1 and unknown.status == POSE_WARN
    model = assess_pose(on_limit, DIMS, IMG, quad_source="camera_model")
    assert model.measured_count == 1 and model.status == POSE_REVIEW


def test_overall_combinations_of_measured_rules():
    clean = dict(quad=[(300, 100), (900, 100), (900, 500), (300, 500)], dims_m=DIMS, image_size=IMG,
                 quad_source="camera_model")
    floor = _floor_mask(600)
    one_floor = assess_pose(**clean, floor_top_row=520.0, floor_top_estimator="percentile")
    assert one_floor.measured_rules == ("R2", "R3") and one_floor.status == POSE_INSUFFICIENT
    two_floor = assess_pose(**clean, floor_mask=floor, floor_top_row=520.0)
    assert set(two_floor.measured_rules) == {"R1", "R2", "R3"} and two_floor.status == POSE_PASS
    # The 600 px wall with this lens puts the camera ~6 m away in a 3 m room: R4 warns,
    # and a warning is not downgraded however little else was measured.
    far = assess_pose(**clean, hfov_deg=65.0, lens_source="default")
    assert set(far.measured_rules) == {"R3", "R4"} and far.rules["R4"].status == POSE_WARN
    assert far.status == POSE_WARN
    # With a believable distance, several rules measured but no floor evidence: still not a pass.
    quad, _ = _user_quad(5.0, y0=20.0)
    near = assess_pose(quad, (4.0, 5.0, 3.0), IMG, quad_source="camera_model", hfov_deg=65.0,
                       lens_source="exif", vanishing_point=(640.0, 400.0), vp_source="lines")
    assert {"R3", "R4", "R7", "R8"} <= set(near.measured_rules) and near.measured_count >= 3
    assert all(near.rules[r].status in (POSE_PASS, POSE_UNAVAILABLE) for r in near.rules)
    assert near.status == POSE_INSUFFICIENT                # three or more rules, but no floor evidence
    assert two_floor.unavailable_count == 10 - two_floor.measured_count


# ── Independence of the evidence ──────────────────────────────────────────

RECT = [(400, 100), (800, 100), (800, 400), (400, 400)]            # exact rectangle, 4 x 3 m wall


def _lines(**overrides):
    args = dict(quad=RECT, dims_m=(4.0, 5.0, 3.0), image_size=IMG, quad_source="image_lines",
                vanishing_point=(600.0, 330.0), vp_source="lines", hfov_deg=65.0, lens_source="exif")
    args.update(overrides)
    return assess_pose(**args)


def test_image_lines_without_a_measured_top_edge_is_not_independent_of_the_typed_height():
    a = _lines()
    assert a.rules["R5"].status == POSE_UNAVAILABLE            # height follows the typed value
    assert a.rules["R9"].status == POSE_UNAVAILABLE            # rectangle by construction
    assert a.rules["R7"].reliability == "low" and "restates" in a.rules["R7"].note
    # The wall's sideways extent and the line-based vanishing point are measured, so R6 stands.
    r6 = a.rules["R6"]
    assert r6.status != POSE_UNAVAILABLE and r6.reliability == "low"
    assert r6.value["cx_over_width"] == pytest.approx((600 - 400) / 100 / 4.0)


def test_image_lines_with_a_measured_top_edge_unlocks_r5_and_a_medium_r7():
    a = _lines(top_edge_measured=True)
    assert a.rules["R5"].status == POSE_PASS and a.rules["R5"].reliability == "low"
    assert a.rules["R5"].value["implied_height_m"] == pytest.approx(3.0)
    assert a.rules["R7"].reliability == "medium"
    assert a.rules["R9"].status == POSE_UNAVAILABLE            # still an exact rectangle
    assert _lines(top_edge_measured=False).rules["R5"].status == POSE_UNAVAILABLE
    assert _lines(top_edge_measured=None).rules["R5"].status == POSE_UNAVAILABLE


def test_image_lines_that_form_a_real_trapezoid_do_get_a_keystone_reading():
    a = _lines(quad=[(380, 100), (820, 100), (800, 400), (400, 400)], top_edge_measured=True)
    assert a.rules["R9"].status == POSE_WARN
    assert a.rules["R9"].value["top_width_px"] == 440 and a.rules["R9"].value["bottom_width_px"] == 400


def test_camera_model_corners_are_never_independent_evidence():
    a = assess_pose(RECT, (4.0, 5.0, 3.0), IMG, quad_source="camera_model", top_edge_measured=True,
                    vanishing_point=(600.0, 330.0), vp_source="lines", hfov_deg=65.0, lens_source="exif")
    for rule in ("R5", "R6", "R9"):
        assert a.rules[rule].status == POSE_UNAVAILABLE, rule
    assert a.rules["R7"].reliability == "low"                  # even with a line-based horizon


def test_a_missing_lens_source_never_reads_as_measured():
    a = _lines(lens_source=None)
    assert a.rules["R8"].status == POSE_UNAVAILABLE and a.rules["R8"].reliability == "low"
    assert a.rules["R4"].reliability == "low"
    assert a.rules["R8"].value == {"hfov_deg": 65.0, "lens_source": None}


def test_default_and_exif_lenses_give_the_same_cz_but_different_trust():
    exif, default = _lines(lens_source="exif"), _lines(lens_source="default")
    assert exif.rules["R4"].value["cz_m"] == default.rules["R4"].value["cz_m"]
    assert exif.rules["R4"].reliability == "medium" and default.rules["R4"].reliability == "low"
    assert exif.rules["R8"].status == POSE_PASS and default.rules["R8"].status == POSE_UNAVAILABLE


# ── Exact boundaries for the remaining thresholds ────────────────────────

@pytest.mark.parametrize("vpx,status", [
    (800.0, POSE_PASS),       # cx = 4.0 m = exactly the width
    (900.0, POSE_WARN),       # cx / W = 1.25
    (901.0, POSE_REVIEW),
    (400.0, POSE_PASS),       # cx = 0
    (300.0, POSE_WARN),       # cx / W = -0.25
    (299.0, POSE_REVIEW),
])
def test_r6_exact_boundaries(vpx, status):
    a = assess_pose(RECT, (4.0, 5.0, 3.0), IMG, quad_source="user", vanishing_point=(vpx, 330.0),
                    vp_source="lines")
    assert a.rules["R6"].status == status


@pytest.mark.parametrize("vpy,status", [(360.0, POSE_PASS), (361.0, POSE_WARN),      # 0.4 m, 0.39 m
                                        (150.0, POSE_PASS), (149.0, POSE_WARN)])     # 2.5 m, 2.51 m
def test_r7_exact_boundaries(vpy, status):
    a = assess_pose(RECT, (4.0, 5.0, 3.0), IMG, quad_source="user", vanishing_point=(600.0, vpy),
                    vp_source="lines")
    assert a.rules["R7"].status == status


@pytest.mark.parametrize("top,bottom,status", [(205.0, 195.0, POSE_PASS),            # exactly 5 %
                                               (205.2, 194.8, POSE_WARN)])
def test_r9_exact_boundary(top, bottom, status):
    quad = [(500 - top / 2, 100), (500 + top / 2, 100), (500 + bottom / 2, 400), (500 - bottom / 2, 400)]
    assert assess_pose(quad, (4.0, 5.0, 3.0), IMG, quad_source="user").rules["R9"].status == status


@pytest.mark.parametrize("hfov,status", [(35.0, POSE_PASS), (125.0, POSE_PASS),
                                         (34.99, POSE_WARN), (125.01, POSE_WARN)])
def test_r8_exact_boundaries_for_a_measured_lens(hfov, status):
    assert _user(lens_source="exif", hfov_deg=hfov).rules["R8"].status == status


def test_r4_boundary_sits_at_the_tolerance():
    # 5 m room: allowed excess = max(0.3, 0.5) = 0.5 m, so cz = 5.5 m is the boundary.
    def at(cz):
        quad, _ = _user_quad(cz)
        return assess_pose(quad, (4.0, 5.0, 3.0), IMG, quad_source="user", hfov_deg=65.0,
                           lens_source="exif").rules["R4"]
    assert at(5.5 - 1e-6).status == POSE_PASS and at(5.5 + 1e-6).status == POSE_WARN
    # A short room uses the 0.3 m floor: 2 m room, boundary at 2.3 m.
    quad, _ = _user_quad(2.3 - 1e-6, dims=(4.0, 2.0, 3.0))
    assert assess_pose(quad, (4.0, 2.0, 3.0), IMG, quad_source="user", hfov_deg=65.0,
                       lens_source="exif").rules["R4"].status == POSE_PASS
    quad, _ = _user_quad(2.3 + 1e-6, dims=(4.0, 2.0, 3.0))
    assert assess_pose(quad, (4.0, 2.0, 3.0), IMG, quad_source="user", hfov_deg=65.0,
                       lens_source="exif").rules["R4"].status == POSE_WARN


def test_r5_boundary_is_just_inside_and_outside_twenty_percent():
    def implied(pct):
        # A 400 px wide wall for a 4 m wall is 100 px/m; 3 m of typed height is 300 px.
        hpx = 300.0 * (1 + pct / 100.0)
        return [(400, 100), (800, 100), (800, 100 + hpx), (400, 100 + hpx)]
    for pct, status in ((19.9, POSE_PASS), (20.1, POSE_WARN), (-19.9, POSE_PASS), (-20.1, POSE_WARN)):
        r5 = assess_pose(implied(pct), (4.0, 5.0, 3.0), IMG, quad_source="user").rules["R5"]
        assert r5.status == status and r5.value["difference_pct"] == pytest.approx(pct, abs=1e-6)


# ── NumPy scalar and array inputs ─────────────────────────────────────────

def test_numpy_scalars_and_arrays_give_the_same_result_as_python_numbers():
    plain = _t3()
    numpy_args = dict(
        quad=np.array(T3_QUAD, dtype=np.float32), dims_m=np.array(DIMS, dtype=np.float64),
        image_size=(np.int64(1280), np.int32(720)), quad_source="camera_model",
        vanishing_point=np.array([640.0, HORIZON]), vp_source="objects",
        hfov_deg=np.float32(65.0), lens_source="default", floor_mask=_floor_mask(),
        floor_top_row=np.int64(492), floor_top_estimator="percentile")
    got = assess_pose(**numpy_args)
    assert got.status == plain.status
    for rule in plain.rules:
        assert got.rules[rule].status == plain.rules[rule].status, rule
    # Every reported value is a plain Python type, so the result serialises as it is.
    assert json.loads(json.dumps(got.to_dict()))["rules"]["R4"]["value"]["cz_m"] == pytest.approx(
        plain.rules["R4"].value["cz_m"], rel=1e-4)


@pytest.mark.parametrize("value", [np.float32(65.0), np.float64(65.0), np.int64(65), 65, 65.0])
def test_hfov_accepts_any_real_number_type(value):
    assert _user(hfov_deg=value, lens_source="exif").rules["R8"].value["hfov_deg"] == 65.0


@pytest.mark.parametrize("row", [np.float32(492.0), np.int32(492), np.float64(492.0)])
def test_floor_top_row_accepts_numpy_scalars(row):
    assert assess_pose(T3_QUAD, DIMS, IMG, floor_top_row=row).rules["R2"].value["floor_top_row_px"] == 492.0
