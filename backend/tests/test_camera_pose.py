"""Camera pose recovery tests."""

import math

import cv2
import numpy as np
import pytest

from app.cv.camera_pose import (
    MAX_CAMERA_HEIGHT_M,
    CameraPoseEstimator,
    estimate_camera_height,
    estimate_horizon_from_lines,
    estimate_horizon_row,
    lens_hfov_deg,
    _MARKER_TO_WORLD,
)

IMAGE_W, IMAGE_H = 1280, 853
HFOV_DEG = 65.0
MARKER_CM = 20.0

_S = MARKER_CM / 200.0
MARKER_WORLD = np.array(
    [[-_S, 0, -_S], [_S, 0, -_S], [_S, 0, _S], [-_S, 0, _S]], dtype=np.float32
)


def _camera_matrix() -> np.ndarray:
    focal = (IMAGE_W / 2) / math.tan(math.radians(HFOV_DEG) / 2)
    return np.array(
        [[focal, 0, IMAGE_W / 2], [0, focal, IMAGE_H / 2], [0, 0, 1]], dtype=float
    )


def _project_marker(cam_pos: np.ndarray, look_at=(0.0, 0.0, 0.0)) -> np.ndarray:
    """Image points of the marker as seen by a camera at `cam_pos`."""
    look_at = np.asarray(look_at, dtype=float)
    zc = look_at - cam_pos
    zc = zc / np.linalg.norm(zc)
    # Build a true rotation (det=+1). The intuitive "right = up x forward"
    # yields a reflection, which Rodrigues turns into a meaningless pose.
    xc = np.cross(zc, [0.0, 1.0, 0.0])
    xc = xc / np.linalg.norm(xc)
    yc = np.cross(zc, xc)
    rotation = np.vstack([xc, yc, zc])
    assert abs(np.linalg.det(rotation) - 1.0) < 1e-6

    rvec, _ = cv2.Rodrigues(rotation)
    tvec = (-rotation @ cam_pos).reshape(3, 1)
    points, _ = cv2.projectPoints(
        MARKER_WORLD, rvec, tvec, _camera_matrix(), np.zeros((4, 1))
    )
    return points.reshape(-1, 2).astype(np.float32)


@pytest.fixture
def estimator() -> CameraPoseEstimator:
    return CameraPoseEstimator(marker_size_cm=MARKER_CM, hfov_deg=HFOV_DEG)


@pytest.mark.parametrize(
    "cam_pos",
    [
        (0.0, 1.5, -2.5),    # dead centre: the IPPE symmetry degeneracy
        (1.2, 1.6, -2.0),
        (-1.5, 1.2, -1.8),
        (0.5, 2.2, -3.5),
        (2.0, 1.4, -1.0),
    ],
)
def test_recovers_known_camera_position(estimator, cam_pos):
    truth = np.array(cam_pos, dtype=float)
    pose = estimator.estimate(_project_marker(truth), (IMAGE_H, IMAGE_W))

    assert pose is not None, "no pose returned for a valid marker view"
    error = float(np.linalg.norm(np.array(pose.position) - truth))
    assert error < 0.01, f"position off by {error:.4f} m"
    assert pose.reprojection_error_px < 1.0
    assert pose.camera_height_m == pytest.approx(truth[1], abs=0.01)


def test_marker_to_world_is_a_rotation():
    """A reflection here would silently mirror every placement."""
    assert np.linalg.det(_MARKER_TO_WORLD) == pytest.approx(1.0)
    assert _MARKER_TO_WORLD @ _MARKER_TO_WORLD.T == pytest.approx(np.eye(3))


def test_marker_normal_maps_to_world_up():
    """The marker lies on the floor, so its normal must become +Y."""
    normal_world = _MARKER_TO_WORLD @ np.array([0.0, 0.0, 1.0])
    assert normal_world == pytest.approx(np.array([0.0, 1.0, 0.0]))


def test_orbit_matches_cartesian_position(estimator):
    """The orbit triple must describe the same point as `position`."""
    truth = np.array([1.2, 1.6, -2.0])
    pose = estimator.estimate(_project_marker(truth), (IMAGE_H, IMAGE_W))
    assert pose is not None

    theta = math.radians(pose.orbit_theta_deg)
    phi = math.radians(pose.orbit_phi_deg)
    r = pose.orbit_radius_m
    rebuilt = np.array(pose.target) + np.array(
        [r * math.sin(phi) * math.sin(theta),
         r * math.cos(phi),
         r * math.sin(phi) * math.cos(theta)]
    )
    assert rebuilt == pytest.approx(np.array(pose.position), abs=1e-6)


def test_floor_target_lies_on_the_floor(estimator):
    """A pixel low in frame must back-project onto y=0, in front of the camera."""
    truth = np.array([0.0, 1.5, -2.5])
    pose = estimator.estimate(
        _project_marker(truth),
        (IMAGE_H, IMAGE_W),
        target_image_point=(IMAGE_W / 2, IMAGE_H * 0.8),
    )
    assert pose is not None
    assert pose.target[1] == pytest.approx(0.0, abs=1e-9)
    # Nearer the camera than the marker at the origin.
    assert truth[2] < pose.target[2] < 0.0


def test_rejects_camera_below_the_floor(estimator):
    """The mirrored planar twin puts the camera underground — never accept it."""
    pose = estimator.estimate(
        _project_marker(np.array([0.0, -1.5, -2.5]), look_at=(0.0, 0.0, 0.0)),
        (IMAGE_H, IMAGE_W),
    )
    assert pose is None or pose.camera_height_m > 0


@pytest.mark.parametrize(
    "corners",
    [
        None,
        [[0, 0], [1, 1]],                                  # too few points
        [[0, 0], [0, 0], [0, 0], [0, 0]],                  # degenerate
        [[float("nan"), 0], [1, 0], [1, 1], [0, 1]],       # non-finite
        [[0, 0], [4, 0], [4, 4], [0, 4]],                  # far too small in frame
    ],
)
def test_malformed_markers_return_none_instead_of_raising(estimator, corners):
    assert estimator.estimate(corners, (IMAGE_H, IMAGE_W)) is None


def test_far_camera_is_rejected(estimator):
    """Guards against a near-horizon solve placing the camera absurdly far."""
    truth = np.array([0.0, MAX_CAMERA_HEIGHT_M + 5.0, -2.0])
    assert estimator.estimate(_project_marker(truth), (IMAGE_H, IMAGE_W)) is None


class TestAssumedPose:
    """Marker-free fallback: plausible geometry, never claimed as measured."""

    def test_is_tagged_as_assumed(self, estimator):
        pose = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.85))
        assert pose is not None
        assert pose.source == "assumed"
        assert pose.camera_height_m == pytest.approx(1.5)

    def test_lower_target_means_nearer_camera(self, estimator):
        """Floor closer to the bottom of frame is closer to the photographer."""
        high = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.65))
        low = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.98))
        assert high is not None and low is not None
        assert low.orbit_radius_m < high.orbit_radius_m

    def test_lateral_offset_swings_the_bearing(self, estimator):
        """A target left of centre must place the camera to its right."""
        left = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W * 0.2, IMAGE_H * 0.85))
        right = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W * 0.8, IMAGE_H * 0.85))
        assert left is not None and right is not None
        assert left.position[0] > 0 > right.position[0]

    def test_target_above_horizon_has_no_floor_point(self, estimator):
        assert estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, 5)) is None

    def test_explicit_horizon_is_honoured(self, estimator):
        """A lower horizon means a shallower view, so the floor reads further."""
        shallow = estimator.estimate_assumed(
            (IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.9), horizon_y=IMAGE_H * 0.48
        )
        steep = estimator.estimate_assumed(
            (IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.9), horizon_y=IMAGE_H * 0.2
        )
        assert shallow is not None and steep is not None
        assert steep.orbit_radius_m < shallow.orbit_radius_m

    def test_distance_is_clamped_near_the_horizon(self, estimator):
        """Just below the horizon the maths diverges; it must stay bounded."""
        pose = estimator.estimate_assumed(
            (IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.5 + 1), horizon_y=IMAGE_H * 0.5
        )
        assert pose is not None
        assert pose.orbit_radius_m < 10.0

    @pytest.mark.parametrize("bad", [(0, 0), (-10, 100)])
    def test_degenerate_image_shape_returns_none(self, estimator, bad):
        assert estimator.estimate_assumed(bad, (10, 20)) is None


class TestCameraInFloorFrame:
    """`camera_floor_xyz` lets a client re-aim the pose at any floor point."""

    @staticmethod
    def _floor_point(homography, pixel) -> np.ndarray:
        x, z, w = np.linalg.inv(np.asarray(homography)) @ np.array([pixel[0], pixel[1], 1.0])
        return np.array([x / w, 0.0, z / w])

    @staticmethod
    def _orbit(camera, target) -> tuple[float, float, float]:
        offset = np.asarray(camera, dtype=float) - target
        radius = float(np.linalg.norm(offset))
        return (
            math.degrees(math.atan2(offset[0], offset[2])),
            math.degrees(math.acos(offset[1] / radius)),
            radius,
        )

    def _assert_rebuilds(self, pose, pixel):
        assert pose is not None and pose.camera_floor_xyz is not None
        target = self._floor_point(pose.floor_homography, pixel)
        theta, phi, radius = self._orbit(pose.camera_floor_xyz, target)
        assert theta == pytest.approx(pose.orbit_theta_deg, abs=1e-6)
        assert phi == pytest.approx(pose.orbit_phi_deg, abs=1e-6)
        assert radius == pytest.approx(pose.orbit_radius_m, abs=1e-6)

    def test_assumed_pose(self, estimator):
        pixel = (IMAGE_W * 0.3, IMAGE_H * 0.8)
        pose = estimator.estimate_assumed((IMAGE_H, IMAGE_W), pixel, horizon_y=IMAGE_H * 0.45)
        self._assert_rebuilds(pose, pixel)

    def test_marker_pose(self, estimator):
        pixel = (IMAGE_W * 0.5, IMAGE_H * 0.8)
        pose = estimator.estimate(
            _project_marker(np.array([1.2, 1.6, -2.0])), (IMAGE_H, IMAGE_W),
            target_image_point=pixel,
        )
        self._assert_rebuilds(pose, pixel)


class TestViewFrame:
    """The view frame is measured from the camera: X across, Z straight ahead."""

    def test_assumed_pose_view_is_its_floor_frame(self, estimator):
        pose = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.85))
        assert pose.view_to_floor is None
        point = np.array([[0.4, 2.0]])
        assert pose.view_to_pixels(point) == pytest.approx(pose.floor_to_pixels(point))

    @pytest.mark.parametrize("cam_pos", [(0.3, 1.5, -2.5), (2.0, 1.4, -1.0), (-1.5, 1.2, -1.8)])
    def test_marker_view_starts_at_the_camera(self, estimator, cam_pos):
        """Floor right in front of the camera is ahead in the view, whatever the
        marker's orientation — the bug was that it fell outside the grid."""
        pose = estimator.estimate(_project_marker(np.array(cam_pos)), (IMAGE_H, IMAGE_W))
        assert pose is not None and pose.view_to_floor is not None

        origin = pose.view_to_floor_points([[0.0, 0.0]])[0]
        assert origin == pytest.approx([cam_pos[0], cam_pos[2]], abs=0.01)

        # 2 m ahead lands on the picture's centre column, below the horizon.
        ahead = pose.view_to_pixels([[0.0, 2.0]])[0]
        assert np.isfinite(ahead).all()
        assert ahead[0] == pytest.approx(IMAGE_W / 2, abs=40)
        # And positive X really is to the right in the picture.
        right = pose.view_to_pixels([[0.5, 2.0]])[0]
        assert right[0] > ahead[0]

    def test_points_behind_the_camera_have_no_pixel(self, estimator):
        pose = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, IMAGE_H * 0.85))
        assert np.isnan(pose.floor_to_pixels([[0.0, -2.0]])).all()


def test_constructor_validates_arguments():
    with pytest.raises(ValueError):
        CameraPoseEstimator(marker_size_cm=0)
    with pytest.raises(ValueError):
        CameraPoseEstimator(hfov_deg=200)


class TestUprightFilter:
    """A height prior only holds while the object is standing up."""

    IMAGE = (720, 1280)

    def _person(self, w: float, h: float) -> dict:
        return {"label": "Person", "confidence": 0.9, "x": 100, "y": 300, "w": w, "h": h}

    def test_a_standing_person_is_used(self):
        row = estimate_horizon_row([self._person(90, 260)], self.IMAGE)
        assert row is not None

    def test_a_lying_person_is_ignored(self):
        """The real case: someone on a bed, detected 1.9x wider than tall."""
        assert estimate_horizon_row([self._person(481, 251)], self.IMAGE) is None

    def test_a_lying_person_does_not_drag_a_good_estimate(self):
        chair = {"label": "Chair", "confidence": 0.9, "x": 600, "y": 380, "w": 129, "h": 154}
        alone = estimate_horizon_row([chair], self.IMAGE)
        with_lier = estimate_horizon_row([chair, self._person(481, 251)], self.IMAGE)
        assert alone is not None
        assert with_lier == pytest.approx(alone, abs=1.0)

    def test_a_wide_sofa_is_still_accepted(self):
        """The filter must not reject furniture that is legitimately wide."""
        sofa = {"label": "Sofa / Couch", "confidence": 0.9, "x": 200, "y": 400, "w": 520, "h": 180}
        assert estimate_horizon_row([sofa], self.IMAGE) is not None


def _room_image(vanishing_points, *, clutter=0, seed=0) -> np.ndarray:
    """A grey frame with room edges drawn converging on the given points."""
    img = np.full((IMAGE_H, IMAGE_W, 3), 200, np.uint8)
    for vx, vy in vanishing_points:
        for x0, y0 in [(0, 0), (0, IMAGE_H), (IMAGE_W, 0), (IMAGE_W, IMAGE_H),
                       (IMAGE_W * 0.25, IMAGE_H), (IMAGE_W * 0.75, IMAGE_H),
                       (0, IMAGE_H * 0.85), (IMAGE_W, IMAGE_H * 0.85)]:
            x1, y1 = x0 + (vx - x0) * 0.45, y0 + (vy - y0) * 0.45
            cv2.line(img, (int(x0), int(y0)), (int(x1), int(y1)), (60, 60, 60), 3)
    rng = np.random.default_rng(seed)
    for _ in range(clutter):
        x0, y0 = rng.uniform(0, IMAGE_W), rng.uniform(0, IMAGE_H)
        angle = math.radians(rng.uniform(20, 70)) * rng.choice([-1, 1])
        x1, y1 = x0 + 120 * math.cos(angle), y0 + 120 * math.sin(angle)
        cv2.line(img, (int(x0), int(y0)), (int(x1), int(y1)), (90, 90, 90), 3)
    return img


class TestHorizonFromLines:
    """The room's own edges fix the horizon, with no objects needed."""

    def test_one_point_view_down_a_room(self):
        row = estimate_horizon_from_lines(_room_image([(IMAGE_W * 0.5, 430)]))
        assert row == pytest.approx(430, abs=6)

    def test_corner_view_with_both_vanishing_points_off_frame(self):
        """Two-point perspective: either vanishing point lies on the horizon."""
        row = estimate_horizon_from_lines(_room_image([(-900, 390), (IMAGE_W + 900, 390)]))
        assert row == pytest.approx(390, abs=8)

    def test_scattered_clutter_does_not_move_it(self):
        row = estimate_horizon_from_lines(_room_image([(IMAGE_W * 0.45, 410)], clutter=12))
        assert row == pytest.approx(410, abs=8)

    def test_full_resolution_photo_reports_rows_in_its_own_pixels(self):
        """Detection runs downscaled; the answer must be scaled back up."""
        small = _room_image([(IMAGE_W * 0.5, 430)])
        big = cv2.resize(small, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
        assert estimate_horizon_from_lines(big) == pytest.approx(430 * 3, abs=20)

    def test_blank_frame_gives_no_horizon(self):
        assert estimate_horizon_from_lines(np.full((IMAGE_H, IMAGE_W, 3), 200, np.uint8)) is None

    def test_only_level_and_upright_edges_give_no_horizon(self):
        """A flat-on wall of panels has no receding edges to read."""
        img = np.full((IMAGE_H, IMAGE_W, 3), 200, np.uint8)
        for x in range(100, IMAGE_W, 150):
            cv2.line(img, (x, 50), (x, IMAGE_H - 50), (60, 60, 60), 3)
        for y in range(100, IMAGE_H, 150):
            cv2.line(img, (50, y), (IMAGE_W - 50, y), (60, 60, 60), 3)
        assert estimate_horizon_from_lines(img) is None

    @pytest.mark.parametrize("bad", [None, np.zeros((0, 0, 3), np.uint8)])
    def test_bad_input_returns_none_instead_of_raising(self, bad):
        assert estimate_horizon_from_lines(bad) is None


class TestCameraHeight:
    """With the horizon known, standing objects measure the camera height."""

    @staticmethod
    def _standing(label: str, height_m: float, camera_m: float, horizon: float,
                  base: float, x: float = 300) -> dict:
        # The horizon cuts the object at camera height, so its box is
        # (base - horizon) * object / camera pixels tall.
        box_h = (base - horizon) * height_m / camera_m
        return {"label": label, "confidence": 0.9, "x": x, "y": base - box_h,
                "w": box_h * 0.8, "h": box_h}

    def test_recovers_a_low_camera(self):
        """Staged photos are often shot from seat height, not 1.5 m."""
        objs = [self._standing("Chair", 0.90, 0.75, 500, 760),
                self._standing("Door", 2.05, 0.75, 500, 700, x=900)]
        assert estimate_camera_height(objs, 500) == pytest.approx(0.75, abs=0.02)

    def test_one_missized_box_does_not_drag_the_estimate(self):
        good = [self._standing("Chair", 0.90, 1.2, 400, 720, x=x) for x in (100, 500, 900)]
        bogus = {"label": "Chair", "confidence": 0.9, "x": 50, "y": 690, "w": 20, "h": 41}
        assert estimate_camera_height(good + [bogus], 400) == pytest.approx(1.2, abs=0.02)

    def test_round_trip_with_object_horizon(self):
        """Fed its own assumption back, it returns that assumption."""
        objs = [{"label": "Chair", "confidence": 0.9, "x": 600, "y": 380, "w": 129, "h": 154}]
        horizon = estimate_horizon_row(objs, (IMAGE_H, IMAGE_W), camera_height_m=1.5)
        assert estimate_camera_height(objs, horizon) == pytest.approx(1.5, abs=0.01)

    def test_objects_above_eye_level_are_ignored(self):
        objs = [{"label": "Chair", "confidence": 0.9, "x": 0, "y": 100, "w": 80, "h": 100}]
        assert estimate_camera_height(objs, 400) is None

    def test_implausible_heights_are_rejected(self):
        """A 10 m camera means the box or the horizon is wrong."""
        objs = [{"label": "Chair", "confidence": 0.9, "x": 0, "y": 690, "w": 40, "h": 50}]
        assert estimate_camera_height(objs, 100) is None

    def test_no_horizon_no_height(self):
        assert estimate_camera_height([self._standing("Chair", 0.9, 1.0, 400, 700)], None) is None


def test_default_assumption_is_a_level_camera(estimator):
    """With nothing to read the horizon from, it sits at the image centre."""
    focal = _camera_matrix()[0, 0]
    target_y = IMAGE_H * 0.85
    pose = estimator.estimate_assumed((IMAGE_H, IMAGE_W), (IMAGE_W / 2, target_y))
    expected = 1.5 * focal / (target_y - IMAGE_H / 2)
    floor_distance = math.sqrt(pose.orbit_radius_m ** 2 - 1.5 ** 2)
    assert floor_distance == pytest.approx(expected, rel=0.01)


def test_a_seated_person_is_not_a_height_reference():
    """Seated is about half the standing prior; using it skews the horizon."""
    seated = {"label": "Person", "confidence": 0.9, "x": 400, "y": 232, "w": 175, "h": 234}
    assert estimate_horizon_row([seated], (720, 1280)) is None


class TestLens:
    """Field of view across the width, from EXIF or the long-side default."""

    @staticmethod
    def _jpeg(width: int, height: int, focal_35mm: int | None) -> bytes:
        import io

        from PIL import Image

        img = Image.new("RGB", (width, height))
        exif = Image.Exif()
        if focal_35mm is not None:
            exif.get_ifd(0x8769)[41989] = focal_35mm
        buf = io.BytesIO()
        img.save(buf, format="JPEG", exif=exif)
        return buf.getvalue()

    def test_landscape_default_is_65_degrees(self):
        hfov, source = lens_hfov_deg(None, (720, 1280))
        assert source == "default"
        assert hfov == pytest.approx(65.0, abs=0.1)

    def test_portrait_default_spans_the_long_side(self):
        """The reported bug: 65 degrees on a portrait width drew furniture 1.6x."""
        hfov, _ = lens_hfov_deg(None, (442, 256))
        assert hfov == pytest.approx(40.5, abs=0.3)
        vertical = CameraPoseEstimator(hfov_deg=hfov)._vertical_fov_deg(256, 442)
        assert vertical == pytest.approx(65.0, abs=0.1)

    def test_exif_focal_length_is_used(self):
        """An iPhone ultra-wide records 14 mm equivalent: far wider than 65."""
        data = self._jpeg(640, 360, 14)
        hfov, source = lens_hfov_deg(data, (360, 640))
        assert source == "exif"
        expected_focal = math.hypot(640, 360) * 14 / 43.27
        assert hfov == pytest.approx(math.degrees(2 * math.atan(320 / expected_focal)), abs=0.1)
        assert hfov > 90

    def test_missing_or_bogus_exif_falls_back(self):
        assert lens_hfov_deg(self._jpeg(640, 360, None), (360, 640))[1] == "default"
        assert lens_hfov_deg(self._jpeg(640, 360, 2), (360, 640))[1] == "default"
        assert lens_hfov_deg(b"not an image", (360, 640))[1] == "default"

    def test_with_hfov_keeps_the_marker_size(self):
        base = CameraPoseEstimator(marker_size_cm=15.0)
        assert base.with_hfov(50.0)._marker_size_m == pytest.approx(0.15)


class TestCameraHeightNeedsEvidence:
    """One doubtful detection must not move the camera off standing height."""

    def test_a_single_misread_object_does_not_override(self):
        """The reported case: a tower fan read as a 175 cm fridge gave 0.62 m."""
        fan_as_fridge = TestCameraHeight._standing("Refrigerator", 1.75, 0.62, 287, 320, x=300)
        fan_as_fridge["confidence"] = 0.6
        assert estimate_camera_height([fan_as_fridge], 287) == pytest.approx(1.5)

    def test_a_confident_door_alone_is_enough(self):
        door = TestCameraHeight._standing("Door", 2.05, 0.9, 400, 700)
        assert estimate_camera_height([door], 400) == pytest.approx(0.9, abs=0.02)
