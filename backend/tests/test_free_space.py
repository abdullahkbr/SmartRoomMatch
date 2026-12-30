"""Free-space placement tests."""

import base64

import numpy as np
import pytest

from app.cv import free_space
from app.cv.camera_pose import CameraPose


IMAGE_SHAPE = (720, 1280)


def _pose(camera_height_m: float = 1.5, fov_deg: float = 90.0) -> CameraPose:
    """A downward-looking camera with an exact floor homography."""
    height, width = IMAGE_SHAPE
    focal = (width / 2) / np.tan(np.radians(fov_deg / 2))
    horizon = height * 0.2
    homography = np.array([
        [focal, width / 2, 0.0],
        [0.0, horizon, focal * camera_height_m],
        [0.0, 1.0, 0.0],
    ])
    return CameraPose(
        position=(0.0, camera_height_m, -3.0),
        target=(0.0, 0.0, 0.0),
        orbit_theta_deg=180.0,
        orbit_phi_deg=60.0,
        orbit_radius_m=3.0,
        fov_deg=fov_deg,
        camera_height_m=camera_height_m,
        reprojection_error_px=0.0,
        source="assumed",
        floor_homography=homography,
    )


def _mask_of_whole_floor() -> np.ndarray:
    """Everything below the horizon is free floor."""
    mask = np.zeros(IMAGE_SHAPE, dtype=np.uint8)
    mask[int(IMAGE_SHAPE[0] * 0.2) + 20:, :] = 255
    return mask


def _block(mask: np.ndarray, pose: CameraPose, x_m: float, z_m: float, size_m: float) -> None:
    """Paint an obstacle onto the mask by its floor footprint."""
    half = size_m / 2
    corners = np.array([
        [x_m - half, z_m - half], [x_m + half, z_m - half],
        [x_m + half, z_m + half], [x_m - half, z_m + half],
    ])
    pixels = pose.floor_to_pixels(corners)
    import cv2
    cv2.fillPoly(mask, [pixels.astype(np.int32)], 0)


class TestOccupancyGrid:
    def test_open_floor_fills_the_visible_grid(self):
        pose = _pose()
        built = free_space.build_occupancy_grid(_mask_of_whole_floor(), pose, IMAGE_SHAPE)
        assert built is not None
        grid, xs, zs = built
        assert grid.shape == (len(zs), len(xs))
        assert (grid > 0).any()

    def test_floor_outside_the_photo_is_not_free(self):
        """Unseen floor is not known to be empty and must not be placed on."""
        pose = _pose()
        grid, xs, zs = free_space.build_occupancy_grid(
            _mask_of_whole_floor(), pose, IMAGE_SHAPE
        )
        # The near corners sit 4 m to the side at 0.5 m depth — far outside
        # the frame, and below it.
        assert grid[0, 0] == 0
        assert grid[0, -1] == 0

    def test_returns_none_without_a_homography(self):
        pose = _pose()
        pose.floor_homography = None
        assert free_space.build_occupancy_grid(_mask_of_whole_floor(), pose, IMAGE_SHAPE) is None


class TestPlacement:
    def test_places_away_from_an_obstacle(self):
        """The chosen point must not be the obstacle we carved out."""
        pose = _pose()
        mask = _mask_of_whole_floor()
        _block(mask, pose, x_m=0.0, z_m=2.5, size_m=1.2)

        space = free_space.analyse(mask, pose, IMAGE_SHAPE)
        assert space is not None
        distance = np.hypot(space.point_xz[0] - 0.0, space.point_xz[1] - 2.5)
        assert distance > 0.6, f"placed on top of the obstacle at {space.point_xz}"

    def test_clearance_is_real_metres(self):
        """Clearance must match the distance to the obstacle we placed."""
        pose = _pose()
        mask = _mask_of_whole_floor()
        _block(mask, pose, x_m=1.5, z_m=3.0, size_m=1.0)

        space = free_space.analyse(mask, pose, IMAGE_SHAPE)
        assert space is not None
        assert space.clearance_m >= free_space.MIN_CLEARANCE_M
        # Nothing can be clearer than the grid's own half-width.
        assert space.clearance_m <= free_space.GRID_HALF_WIDTH_M

    def test_point_lies_inside_the_free_mask(self):
        """The bug this module exists to fix: a point outside its own region."""
        pose = _pose()
        mask = _mask_of_whole_floor()
        # An L-shaped free area, whose bounding-box centre is blocked.
        _block(mask, pose, x_m=0.0, z_m=3.0, size_m=1.6)

        space = free_space.analyse(mask, pose, IMAGE_SHAPE)
        assert space is not None
        px, py = int(space.point_px[0]), int(space.point_px[1])
        assert mask[py, px] > 127, "placement landed on a blocked pixel"

    def test_a_fully_blocked_floor_yields_nothing(self):
        pose = _pose()
        mask = np.zeros(IMAGE_SHAPE, dtype=np.uint8)
        assert free_space.analyse(mask, pose, IMAGE_SHAPE) is None

    def test_a_narrow_gap_is_rejected(self):
        """A slot too tight to stand anything in is not a placement."""
        pose = _pose()
        mask = np.zeros(IMAGE_SHAPE, dtype=np.uint8)
        strip = pose.floor_to_pixels(
            np.array([[-0.08, 2.0], [0.08, 2.0], [0.08, 3.0], [-0.08, 3.0]])
        )
        import cv2
        cv2.fillPoly(mask, [strip.astype(np.int32)], 255)
        assert free_space.analyse(mask, pose, IMAGE_SHAPE) is None


class TestMeasurement:
    def test_area_is_metric_not_pixels(self):
        """Perspective must not inflate near floor: this is the ranking bug."""
        pose = _pose()
        near = np.zeros(IMAGE_SHAPE, dtype=np.uint8)
        far = np.zeros(IMAGE_SHAPE, dtype=np.uint8)
        import cv2
        for mask, z in ((near, 2.5), (far, 6.0)):
            quad = pose.floor_to_pixels(np.array([
                [-0.75, z - 0.75], [0.75, z - 0.75], [0.75, z + 0.75], [-0.75, z + 0.75],
            ]))
            cv2.fillPoly(mask, [quad.astype(np.int32)], 255)

        near_px = int((near > 0).sum())
        far_px = int((far > 0).sum())
        assert near_px > far_px * 2, "test scene is not perspective-distorted enough"

        near_space = free_space.analyse(near, pose, IMAGE_SHAPE)
        far_space = free_space.analyse(far, pose, IMAGE_SHAPE)
        assert near_space is not None and far_space is not None
        assert near_space.total_area_m2 == pytest.approx(far_space.total_area_m2, rel=0.2)

    def test_rectangle_matches_the_free_patch(self):
        """A 1.5 m square of free floor should measure about 1.5 m."""
        pose = _pose()
        mask = np.zeros(IMAGE_SHAPE, dtype=np.uint8)
        quad = pose.floor_to_pixels(np.array([
            [-0.75, 2.25], [0.75, 2.25], [0.75, 3.75], [-0.75, 3.75],
        ]))
        import cv2
        cv2.fillPoly(mask, [quad.astype(np.int32)], 255)

        space = free_space.analyse(mask, pose, IMAGE_SHAPE)
        assert space is not None
        assert space.width_m == pytest.approx(1.5, abs=0.25)
        assert space.depth_m == pytest.approx(1.5, abs=0.25)


class TestFits:
    def _space(self, width_m: float, depth_m: float) -> free_space.FreeSpace:
        return free_space.FreeSpace(
            point_xz=(0.0, 3.0), point_px=(640.0, 500.0), clearance_m=0.8,
            width_m=width_m, depth_m=depth_m, total_area_m2=10.0,
        )

    def test_accepts_a_piece_that_fits(self):
        assert free_space.fits(self._space(2.2, 1.2), width_cm=200, depth_cm=90)

    def test_rejects_a_piece_that_does_not(self):
        assert not free_space.fits(self._space(1.0, 1.0), width_cm=200, depth_cm=90)

    def test_a_piece_that_only_fits_turned_does_not_fit(self):
        """The 3D layer draws furniture unturned, so a quarter turn is no fit."""
        assert not free_space.fits(self._space(1.0, 2.2), width_cm=200, depth_cm=90)


class TestFitStatus:
    """What the shopper is told about a piece against the free floor."""

    def _space(self, w: float, d: float, max_w: float, max_d: float,
               source: str = "assumed") -> free_space.FreeSpace:
        return free_space.FreeSpace(
            point_xz=(0.0, 3.0), point_px=(640.0, 500.0), clearance_m=0.5,
            width_m=w, depth_m=d, total_area_m2=2.0,
            max_width_m=max_w, max_depth_m=max_d, scale_source=source,
        )

    def test_fits_inside_the_placement_rectangle(self):
        space = self._space(2.0, 1.0, 2.2, 1.2)
        assert free_space.fit_status(space, 180, 90) == "fits"

    def test_the_reported_case_is_too_large(self):
        """A 169 x 96 cm loveseat against 1.00 x 0.95 m of free floor."""
        space = self._space(0.80, 0.75, 1.00, 0.95)
        assert free_space.fit_status(space, 169.1, 95.7) == "too_large"

    def test_slight_overrun_on_an_estimate_is_only_tight(self):
        """Within the estimate's error the piece may really fit."""
        space = self._space(0.80, 0.75, 1.00, 0.95)
        assert free_space.fit_status(space, 115, 90) == "tight"

    def test_a_measured_floor_allows_no_tolerance(self):
        space = self._space(0.80, 0.75, 1.00, 0.95, source="marker")
        assert free_space.fit_status(space, 115, 90) == "too_large"


class TestLargestRectAnywhere:
    def test_finds_position_and_size(self):
        grid = np.zeros((10, 12), bool)
        grid[1:3, 0:2] = True          # small patch
        grid[4:9, 3:11] = True         # big patch: rows 4-8, cols 3-10
        assert free_space._largest_rect_anywhere(grid) == (4, 8, 3, 10)
        assert free_space._rect_size((4, 8, 3, 10)) == (8, 5)

    def test_empty_grid(self):
        assert free_space._rect_size(free_space._largest_rect_anywhere(np.zeros((4, 4), bool))) == (0, 0)



class TestPlacementAlwaysOnFreeFloor:
    """The grid and the image must not disagree about where the floor is."""

    def test_point_is_free_even_when_the_round_trip_drifts(self):
        """A projected point landing on an obstacle is corrected, not returned."""
        pose = _pose()
        mask = _mask_of_whole_floor()
        _block(mask, pose, x_m=0.0, z_m=3.0, size_m=1.4)

        space = free_space.analyse(mask, pose, IMAGE_SHAPE)
        assert space is not None
        px, py = int(space.point_px[0]), int(space.point_px[1])
        assert mask[py, px] > 127

    def test_no_free_pixels_yields_nothing(self):
        pose = _pose()
        assert free_space.analyse(np.zeros(IMAGE_SHAPE, np.uint8), pose, IMAGE_SHAPE) is None


class TestPlacementFrame:
    """The data the 3D preview moves furniture with must be the server's own."""

    @staticmethod
    def _decode(grid_out: dict) -> np.ndarray:
        raw = np.frombuffer(base64.b64decode(grid_out["free_bits"]), dtype=np.uint8)
        rows, cols = grid_out["rows"], grid_out["cols"]
        return np.unpackbits(raw)[: rows * cols].reshape(rows, cols).astype(bool)

    def test_grid_decodes_to_the_placement_grid(self):
        """A drag can only accept what the server's placement would have."""
        pose = _pose()
        pose.camera_floor_xyz = (0.0, 1.5, 0.0)
        mask = _mask_of_whole_floor()
        _block(mask, pose, x_m=0.5, z_m=3.0, size_m=1.0)

        frame = free_space.placement_frame(mask, pose, IMAGE_SHAPE)
        assert frame is not None
        grid, xs, zs = free_space.build_occupancy_grid(mask, pose, IMAGE_SHAPE)
        assert (self._decode(frame["grid"]) == (grid > 0)).all()
        assert frame["grid"]["origin_x"] == pytest.approx(xs[0])
        assert frame["grid"]["origin_z"] == pytest.approx(zs[0])
        assert frame["grid"]["cell_m"] == free_space.CELL_M
        assert frame["image_size"] == [IMAGE_SHAPE[1], IMAGE_SHAPE[0]]
        assert frame["margin_m"] == pytest.approx(free_space.SAFETY_MARGIN_CELLS * free_space.CELL_M)

    def test_marker_scene_grid_covers_floor_in_front_of_the_camera(self):
        """Regression: with a marker the grid began 0.5 m *past the marker*,
        so open floor between the camera and the marker was never free."""
        import math

        from app.cv.camera_pose import CameraPoseEstimator
        from tests.test_camera_pose import IMAGE_H, IMAGE_W, _project_marker

        pose = CameraPoseEstimator(marker_size_cm=20.0, hfov_deg=65.0).estimate(
            _project_marker(np.array([0.3, 1.5, -2.5])), (IMAGE_H, IMAGE_W),
        )
        mask = np.zeros((IMAGE_H, IMAGE_W), np.uint8)
        mask[int(IMAGE_H * 0.45):, :] = 255          # everything low in frame is floor
        frame = free_space.placement_frame(mask, pose, (IMAGE_H, IMAGE_W))
        free = self._decode(frame["grid"])
        grid = frame["grid"]

        # 1.5 m ahead of the camera on the centre line — between it and the marker.
        row = round((1.5 - grid["origin_z"]) / grid["cell_m"])
        col = round((0.0 - grid["origin_x"]) / grid["cell_m"])
        assert free[row, col]
        assert not math.isnan(frame["view_to_floor"][0][2])

    def test_needs_the_camera_position(self):
        """Without it a client cannot re-aim the camera, so nothing is offered."""
        pose = _pose()
        assert pose.camera_floor_xyz is None
        assert free_space.placement_frame(_mask_of_whole_floor(), pose, IMAGE_SHAPE) is None
