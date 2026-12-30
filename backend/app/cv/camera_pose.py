"""Camera pose recovery for 3D furniture placement."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Final, Literal, Sequence

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_HFOV_DEG: Final[float] = 65.0

#: Diagonal of a 35 mm film frame, which "35 mm equivalent" focal lengths refer to.
_FULL_FRAME_DIAGONAL_MM: Final[float] = 43.27

#: EXIF FocalLengthIn35mmFilm values outside this range are not a real lens
#: (0 means "unknown"; editing apps sometimes write nonsense).
_MIN_EXIF_FOCAL_35MM: Final[float] = 10.0
_MAX_EXIF_FOCAL_35MM: Final[float] = 300.0


def lens_hfov_deg(
    image_bytes: bytes | None,
    image_shape: tuple[int, int],
) -> tuple[float, str]:
    """Horizontal field of view across the image WIDTH, and where it came from."""
    height, width = int(image_shape[0]), int(image_shape[1])
    focal_px = None
    source = "default"

    if image_bytes:
        try:
            import io

            from PIL import Image

            exif = Image.open(io.BytesIO(image_bytes)).getexif()
            focal_35 = float(exif.get_ifd(0x8769).get(41989) or 0)
            if _MIN_EXIF_FOCAL_35MM <= focal_35 <= _MAX_EXIF_FOCAL_35MM:
                focal_px = math.hypot(width, height) * focal_35 / _FULL_FRAME_DIAGONAL_MM
                source = "exif"
        except Exception as exc:
            logger.debug("Lens: EXIF unreadable (%s) — using the default.", exc)

    if focal_px is None:
        focal_px = (max(width, height) / 2.0) / math.tan(math.radians(DEFAULT_HFOV_DEG) / 2.0)

    hfov = math.degrees(2.0 * math.atan((width / 2.0) / focal_px))
    logger.info("Lens: %.1f deg across the width (%s, %dx%d).", hfov, source, width, height)
    return hfov, source

#: A marker occupying less than this fraction of the image diagonal gives
#: corner-localisation noise too much leverage over the solved pose.
MIN_MARKER_DIAGONAL_RATIO: Final[float] = 0.04

#: Reject poses that put the camera below or barely above the floor plane —
#: physically implausible for a room photo and a reliable sign of a bad solve.
MIN_CAMERA_HEIGHT_M: Final[float] = 0.20
MAX_CAMERA_HEIGHT_M: Final[float] = 6.0

#: Reject absurd camera distances.
MAX_CAMERA_DISTANCE_M: Final[float] = 30.0

#: A pose whose marker corners reproject further than this is not trustworthy
#: enough to anchor a 3D render; the caller falls back to 2D compositing.
MAX_ACCEPTABLE_REPROJECTION_PX: Final[float] = 4.0

_MARKER_TO_WORLD: Final[np.ndarray] = np.array(
    [
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
        [0.0, -1.0, 0.0],
    ]
)


#: Camera height assumed when no marker is present — roughly chest height for
#: someone photographing a room with a phone.
ASSUMED_CAMERA_HEIGHT_M: Final[float] = 1.50

#: Clamp for the assumed-pose floor distance. Pixels close to the horizon
#: solve to enormous distances, which would shrink the model to nothing.
ASSUMED_MIN_DISTANCE_M: Final[float] = 0.8
ASSUMED_MAX_DISTANCE_M: Final[float] = 8.0

ASSUMED_DOWNTILT_DEG: Final[float] = 0.0


#: A detection must be at least this tall in frame to give a usable horizon —
#: a few pixels of box error on a small object swings the estimate wildly.
MIN_HORIZON_OBJECT_PX: Final[float] = 40.0


_MAX_UPRIGHT_ASPECT: Final[dict[str, float]] = {
    "person": 0.6,
    "door": 1.0,          # a door is always taller than wide
    "refrigerator": 1.2,
    "chair": 1.6,
    "toilet": 1.6,
    "sofa / couch": 3.5,  # legitimately wide, but not unboundedly
    "dining table": 4.0,
}

#: Used for any height prior not named above.
_DEFAULT_MAX_UPRIGHT_ASPECT: Final[float] = 3.0


def _is_upright(label: str, box_w: float, box_h: float) -> bool:
    """Whether a detection's proportions are consistent with it standing."""
    if box_h <= 0:
        return False
    limit = _MAX_UPRIGHT_ASPECT.get(label, _DEFAULT_MAX_UPRIGHT_ASPECT)
    return (box_w / box_h) <= limit


def _standing_references(
    detected_objects: Sequence[dict],
) -> list[tuple[float, float, float, float]]:
    """Detections usable as height references, as ``(y_top, box_h, height_m, trust)``."""
    try:
        from app.cv.metrology import LABEL_ALIASES, REFERENCE_PRIORS
    except Exception:
        return []

    references: list[tuple[float, float, float, float]] = []
    for obj in detected_objects or ():
        try:
            label = str(obj.get("label", "")).strip().lower()
            label = LABEL_ALIASES.get(label, label)
            prior = REFERENCE_PRIORS.get(label)
            if prior is None or prior.dimension != "height":
                continue

            box_h = float(obj.get("h", 0.0))
            box_w = float(obj.get("w", 0.0))
            y_top = float(obj.get("y", 0.0))
            if box_h < MIN_HORIZON_OBJECT_PX:
                continue
            if not _is_upright(label, box_w, box_h):
                logger.debug(
                    "Height reference: ignoring %s, %.2fx wider than tall — not standing.",
                    label, box_w / max(box_h, 1.0),
                )
                continue

            height_m = prior.size_cm / 100.0
            if height_m <= 0.05:
                continue

            confidence = float(obj.get("confidence", 0.5) or 0.5)
            references.append((y_top, box_h, height_m, prior.reliability * confidence))
        except Exception:
            continue
    return references


#: Plausible range for a camera height read off objects. Outside it the
#: detection or the horizon is wrong, not the photographer.
MIN_ESTIMATED_CAMERA_HEIGHT_M: Final[float] = 0.5
MAX_ESTIMATED_CAMERA_HEIGHT_M: Final[float] = 2.2

CAMERA_HEIGHT_PRIOR_WEIGHT: Final[float] = 0.75

WALL_HEIGHT_WEIGHT: Final[float] = 0.9

#: Fewest wall columns that make a measurement. A handful can all come from
#: one mislabelled patch; this many means a stretch of real wall.
MIN_WALL_COLUMNS: Final[int] = 12

MAX_WALL_SPREAD: Final[float] = 0.25


def estimate_camera_height_from_walls(
    spans: np.ndarray | None,
    horizon_row: float,
    ceiling_height_m: float,
) -> float | None:
    """Camera height above the floor, from where walls meet ceiling and floor."""
    if spans is None or horizon_row is None or ceiling_height_m <= 0:
        return None
    try:
        spans = np.asarray(spans, dtype=float).reshape(-1, 2)
        ceiling_rows, floor_rows = spans[:, 0], spans[:, 1]
        horizon = float(horizon_row)
        valid = (ceiling_rows < horizon) & (floor_rows > horizon)
        heights = ceiling_height_m * (floor_rows - horizon) / (floor_rows - ceiling_rows)
        heights = heights[valid & np.isfinite(heights)]
        heights = heights[
            (heights >= MIN_ESTIMATED_CAMERA_HEIGHT_M) & (heights <= MAX_ESTIMATED_CAMERA_HEIGHT_M)
        ]
        if heights.size < MIN_WALL_COLUMNS:
            logger.info("Camera height from walls: only %d usable column(s).", heights.size)
            return None

        median = float(np.median(heights))
        q1, q3 = np.percentile(heights, [25, 75])
        if (q3 - q1) / median > MAX_WALL_SPREAD:
            logger.info(
                "Camera height from walls: %d columns disagree (%.2f-%.2f m) — not used.",
                heights.size, q1, q3,
            )
            return None
        logger.info(
            "Camera height %.2f m from %d wall columns (ceiling %.2f m assumed).",
            median, heights.size, ceiling_height_m,
        )
        return median
    except Exception as exc:
        logger.warning("Camera height from walls failed (non-fatal): %s", exc)
        return None


def estimate_camera_height(
    detected_objects: Sequence[dict],
    horizon_row: float,
    *,
    wall_height_m: float | None = None,
) -> float | None:
    """Camera height above the floor, from a known horizon and standing objects."""
    if horizon_row is None or not math.isfinite(float(horizon_row)):
        return None

    heights: list[float] = []
    weights: list[float] = []
    if wall_height_m is not None and math.isfinite(wall_height_m):
        heights.append(float(wall_height_m))
        weights.append(WALL_HEIGHT_WEIGHT)
    for y_top, box_h, object_height_m, trust in _standing_references(detected_objects):
        y_base = y_top + box_h
        if y_base <= horizon_row:
            continue  # base at or above eye level: not standing on this floor
        height = object_height_m * (y_base - float(horizon_row)) / box_h
        if not MIN_ESTIMATED_CAMERA_HEIGHT_M <= height <= MAX_ESTIMATED_CAMERA_HEIGHT_M:
            continue
        heights.append(height)
        weights.append(max(trust, 1e-3))

    if not heights:
        return None

    heights.append(ASSUMED_CAMERA_HEIGHT_M)
    weights.append(CAMERA_HEIGHT_PRIOR_WEIGHT)

    # Weighted median: one mis-sized box must not drag the whole scene.
    order = np.argsort(heights)
    sorted_h = np.array(heights)[order]
    cumulative = np.cumsum(np.array(weights)[order])
    height = float(sorted_h[np.searchsorted(cumulative, cumulative[-1] / 2.0)])
    logger.info(
        "Camera height %.2f m from %d object(s) plus the %.1f m standing prior "
        "(object estimates %s m).",
        height, len(heights) - 1, ASSUMED_CAMERA_HEIGHT_M,
        ", ".join(f"{h:.2f}" for h in heights[:-1]),
    )
    return height


def estimate_horizon_row(
    detected_objects: Sequence[dict],
    image_shape: tuple[int, int],
    camera_height_m: float = ASSUMED_CAMERA_HEIGHT_M,
) -> float | None:
    """Image row of the horizon, inferred from objects standing on the floor."""
    image_h = float(image_shape[0])
    if image_h <= 0 or camera_height_m <= 0:
        return None

    estimates: list[tuple[float, float]] = []
    for y_top, box_h, object_height_m, trust in _standing_references(detected_objects):
        y_base = y_top + box_h
        horizon = y_base - box_h * (camera_height_m / object_height_m)
        if not math.isfinite(horizon):
            continue
        # A horizon below the object's own base, or far off-frame, means
        # the detection or the prior is wrong for this scene.
        if horizon >= y_base or horizon < -image_h:
            continue
        sensitivity = min(1.0, object_height_m / camera_height_m)
        estimates.append((horizon, trust * sensitivity))

    if not estimates:
        return None

    rows = np.array([e[0] for e in estimates], dtype=float)
    weights = np.array([max(e[1], 1e-3) for e in estimates], dtype=float)
    horizon = float(np.average(rows, weights=weights))
    logger.info(
        "Horizon estimated at row %.1f from %d object(s) (spread %.1f px).",
        horizon, len(estimates), float(rows.max() - rows.min()) if len(rows) > 1 else 0.0,
    )
    return horizon


#: Line detection runs on a copy no wider than this. Room edges are long
#: structures; full-resolution phone photos only add texture noise and time.
_LINES_MAX_WIDTH_PX: Final[int] = 1280

#: A segment shorter than this fraction of the image diagonal is mostly
#: texture (floorboards, fabric) rather than room structure.
_LINES_MIN_LENGTH_RATIO: Final[float] = 0.04

_LINES_MIN_ANGLE_DEG: Final[float] = 10.0
_LINES_MAX_ANGLE_DEG: Final[float] = 80.0

#: A segment supports a vanishing point when its direction points at it to
#: within this angle.
_LINES_INLIER_DEG: Final[float] = 2.0

#: Fewer supporting segments than this is not a vanishing point, it is chance.
_LINES_MIN_INLIERS: Final[int] = 6

_LINES_RANSAC_ITERATIONS: Final[int] = 500


def _detect_segments(gray: np.ndarray) -> np.ndarray:
    """Line segments as an Nx4 array of ``x1, y1, x2, y2``."""
    try:
        found = cv2.createLineSegmentDetector().detect(gray)[0]
        if found is not None:
            return found.reshape(-1, 4).astype(float)
    except cv2.error:
        # Some OpenCV builds ship without LSD; Hough is a coarser stand-in.
        pass
    edges = cv2.Canny(gray, 50, 150)
    min_len = int(_LINES_MIN_LENGTH_RATIO * math.hypot(*gray.shape[:2]))
    found = cv2.HoughLinesP(
        edges, 1, np.pi / 180, threshold=60, minLineLength=min_len, maxLineGap=5,
    )
    return np.empty((0, 4)) if found is None else found.reshape(-1, 4).astype(float)


def estimate_horizon_from_lines(image: np.ndarray) -> float | None:
    """Image row of the horizon, read from the room's own straight edges."""
    try:
        if image is None or image.ndim < 2:
            return None
        full_h, full_w = image.shape[:2]
        scale = min(1.0, _LINES_MAX_WIDTH_PX / float(full_w))
        small = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1.0 else image
        gray = small if small.ndim == 2 else cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape[:2]

        segments = _detect_segments(gray)
        if len(segments) == 0:
            return None
        delta = segments[:, 2:4] - segments[:, 0:2]
        lengths = np.hypot(delta[:, 0], delta[:, 1])
        angles = np.degrees(np.arctan2(np.abs(delta[:, 1]), np.abs(delta[:, 0])))
        keep = (
            (lengths >= _LINES_MIN_LENGTH_RATIO * math.hypot(w, h))
            & (angles >= _LINES_MIN_ANGLE_DEG)
            & (angles <= _LINES_MAX_ANGLE_DEG)
        )
        segments, delta, lengths = segments[keep], delta[keep], lengths[keep]
        if len(segments) < _LINES_MIN_INLIERS:
            logger.info("Horizon from lines: only %d receding edge(s) — skipping.", len(segments))
            return None

        directions = delta / lengths[:, None]
        midpoints = (segments[:, 0:2] + segments[:, 2:4]) / 2.0
        # Each segment's infinite line as a unit normal and offset: n . p = c.
        normals = np.column_stack([-directions[:, 1], directions[:, 0]])
        offsets = np.einsum("ij,ij->i", normals, midpoints)
        sin_tol = math.sin(math.radians(_LINES_INLIER_DEG))

        def supporters(point: np.ndarray) -> np.ndarray:
            to_point = point - midpoints
            dist = np.hypot(to_point[:, 0], to_point[:, 1])
            cross = np.abs(directions[:, 0] * to_point[:, 1] - directions[:, 1] * to_point[:, 0])
            with np.errstate(divide="ignore", invalid="ignore"):
                return (dist > 1.0) & (cross / dist < sin_tol)

        rng = np.random.default_rng(0)
        best_score, best_mask = 0.0, None
        for _ in range(_LINES_RANSAC_ITERATIONS):
            i, j = rng.choice(len(segments), size=2, replace=False)
            a = np.array([normals[i], normals[j]])
            if abs(np.linalg.det(a)) < 1e-3:
                continue  # parallel in the image: no finite intersection
            point = np.linalg.solve(a, np.array([offsets[i], offsets[j]]))
            # The horizon of a room photo is in or near the frame; points far
            # outside it come from near-parallel pairs, not real convergence.
            if not (-h <= point[1] <= 2 * h and -3 * w <= point[0] <= 4 * w):
                continue
            mask = supporters(point)
            score = float(lengths[mask].sum())
            if score > best_score:
                best_score, best_mask = score, mask

        if best_mask is None or int(best_mask.sum()) < _LINES_MIN_INLIERS:
            logger.info("Horizon from lines: no vanishing point with enough support.")
            return None

        # Length-weighted least squares over the supporters.
        weights = lengths[best_mask]
        point = np.linalg.lstsq(
            normals[best_mask] * weights[:, None], offsets[best_mask] * weights, rcond=None,
        )[0]
        if not np.isfinite(point).all() or not -h <= point[1] <= 2 * h:
            return None

        row = float(point[1]) / scale
        logger.info(
            "Horizon from lines: row %.1f of %d (vanishing point x=%.0f, %d supporting edges).",
            row, full_h, float(point[0]) / scale, int(best_mask.sum()),
        )
        return row
    except Exception as exc:
        logger.warning("Horizon from lines failed (non-fatal): %s", exc)
        return None


@dataclass
class CameraPose:
    """Solved camera pose, in the glTF-compatible world frame."""

    #: Camera position in world metres (+Y up, floor y=0).
    position: tuple[float, float, float]
    #: Point on the floor the furniture should stand on, world metres.
    target: tuple[float, float, float]
    #: Spherical form of `position` about `target`, for <model-viewer>.
    orbit_theta_deg: float
    orbit_phi_deg: float
    orbit_radius_m: float
    #: Vertical FOV the renderer must use to match the photo.
    fov_deg: float
    #: Camera height above the floor — useful for sanity display.
    camera_height_m: float
    #: Reprojection error of the marker corners, in pixels.
    reprojection_error_px: float
    target_pixel_pct: tuple[float, float] = (0.5, 0.5)
    source: Literal["marker", "assumed"] = "marker"
    floor_homography: Any = None
    camera_floor_xyz: tuple[float, float, float] | None = None
    view_to_floor: Any = None

    def floor_to_pixels(self, points_xz: np.ndarray) -> np.ndarray | None:
        """Project floor points (metres, Nx2 as X,Z) to image pixels."""
        if self.floor_homography is None:
            return None
        pts = np.asarray(points_xz, dtype=float).reshape(-1, 2)
        homogeneous = np.hstack([pts, np.ones((len(pts), 1))])
        projected = homogeneous @ np.asarray(self.floor_homography).T
        w = projected[:, 2:3]
        with np.errstate(divide="ignore", invalid="ignore"):
            pixels = projected[:, :2] / w
        # w is the point's depth in front of the camera, so anything at or
        # behind the camera plane has no place in the picture.
        pixels[w[:, 0] < 1e-9] = np.nan
        return pixels

    def view_to_floor_points(self, points_xz: np.ndarray) -> np.ndarray:
        """View-frame floor points (X across, Z ahead) in the floor frame."""
        pts = np.asarray(points_xz, dtype=float).reshape(-1, 2)
        if self.view_to_floor is None:
            return pts
        affine = np.asarray(self.view_to_floor, dtype=float)
        return pts @ affine[:, :2].T + affine[:, 2]

    def view_to_pixels(self, points_xz: np.ndarray) -> np.ndarray | None:
        """Project view-frame floor points (X across, Z ahead) to image pixels."""
        return self.floor_to_pixels(self.view_to_floor_points(points_xz))

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "position": list(self.position),
            "target": list(self.target),
            "target_pixel_pct": [round(v, 5) for v in self.target_pixel_pct],
            "orbit_theta_deg": round(self.orbit_theta_deg, 3),
            "orbit_phi_deg": round(self.orbit_phi_deg, 3),
            "orbit_radius_m": round(self.orbit_radius_m, 4),
            "fov_deg": round(self.fov_deg, 3),
            "camera_height_m": round(self.camera_height_m, 3),
            "reprojection_error_px": round(self.reprojection_error_px, 3),
        }


class CameraPoseEstimator:
    """Recovers camera pose from one floor-lying ArUco marker."""

    def __init__(
        self,
        marker_size_cm: float = 20.0,
        hfov_deg: float = DEFAULT_HFOV_DEG,
    ) -> None:
        if marker_size_cm <= 0:
            raise ValueError("marker_size_cm must be positive.")
        if not 10.0 < hfov_deg < 170.0:
            raise ValueError("hfov_deg must be a plausible field of view.")
        self._marker_size_m = float(marker_size_cm) / 100.0
        self._hfov_deg = float(hfov_deg)

    def with_hfov(self, hfov_deg: float) -> "CameraPoseEstimator":
        """The same estimator for a photo taken with a different lens."""
        return CameraPoseEstimator(
            marker_size_cm=self._marker_size_m * 100.0, hfov_deg=hfov_deg,
        )

    # ── Public API ────────────────────────────────────────────────────────

    def estimate(
        self,
        marker_corners: Sequence[Sequence[float]],
        image_shape: tuple[int, int],
        *,
        target_image_point: Sequence[float] | None = None,
    ) -> CameraPose | None:
        """Solve camera pose from a marker lying flat on the floor."""
        try:
            return self._estimate(marker_corners, image_shape, target_image_point)
        except Exception as exc:
            logger.warning("Camera pose estimation failed (non-fatal): %s", exc)
            return None

    def estimate_assumed(
        self,
        image_shape: tuple[int, int],
        target_image_point: Sequence[float],
        *,
        camera_height_m: float = ASSUMED_CAMERA_HEIGHT_M,
        horizon_y: float | None = None,
    ) -> CameraPose | None:
        """Pose for a photo with no marker, from one assumption plus the image."""
        try:
            image_h, image_w = int(image_shape[0]), int(image_shape[1])
            if image_h <= 0 or image_w <= 0:
                return None
            if camera_height_m <= 0:
                return None

            camera_matrix = self._camera_matrix(image_w, image_h)
            focal = float(camera_matrix[0, 0])
            cx, cy = float(camera_matrix[0, 2]), float(camera_matrix[1, 2])

            px = float(target_image_point[0])
            py = float(target_image_point[1])
            if not (math.isfinite(px) and math.isfinite(py)):
                return None

            if horizon_y is None or not math.isfinite(float(horizon_y)):
                horizon = cy - focal * math.tan(math.radians(ASSUMED_DOWNTILT_DEG))
            else:
                # Never let a bad mask put the horizon below the target.
                horizon = min(float(horizon_y), py - 1.0)

            # Camera coordinates: +X right, +Y down, +Z forward.
            below_horizon = (py - horizon) / focal
            if below_horizon <= 1e-6:
                logger.info("Assumed pose: target pixel is at or above the horizon.")
                return None

            depth = camera_height_m / below_horizon  # along +Z
            depth = max(ASSUMED_MIN_DISTANCE_M, min(depth, ASSUMED_MAX_DISTANCE_M))
            lateral = (px - cx) / focal * depth      # along +X

            # Camera sits opposite the target: negate to get target -> camera.
            offset = np.array([-lateral, camera_height_m, -depth])
            radius = float(np.linalg.norm(offset))
            if radius <= 1e-6:
                return None

            theta = math.degrees(math.atan2(float(offset[0]), float(offset[2])))
            phi = math.degrees(
                math.acos(max(-1.0, min(1.0, float(offset[1]) / radius)))
            )

            floor_h = np.array([
                [focal, cx, 0.0],
                [0.0, horizon, focal * camera_height_m],
                [0.0, 1.0, 0.0],
            ])

            return CameraPose(
                position=(float(offset[0]), float(offset[1]), float(offset[2])),
                target=(0.0, 0.0, 0.0),
                target_pixel_pct=(px / image_w, py / image_h),
                floor_homography=floor_h,
                # `floor_h` is written for a camera standing at the origin
                # of its own floor frame, looking along +Z.
                camera_floor_xyz=(0.0, float(camera_height_m), 0.0),
                orbit_theta_deg=theta,
                orbit_phi_deg=phi,
                orbit_radius_m=radius,
                fov_deg=self._vertical_fov_deg(image_w, image_h),
                camera_height_m=float(camera_height_m),
                reprojection_error_px=0.0,
                source="assumed",
            )
        except Exception as exc:
            logger.warning("Assumed pose estimation failed (non-fatal): %s", exc)
            return None

    def floor_point_from_pixel(
        self,
        pixel: Sequence[float],
        rvec: np.ndarray,
        tvec: np.ndarray,
        camera_matrix: np.ndarray,
    ) -> tuple[float, float, float] | None:
        """Back-project an image pixel onto the floor plane (y = 0)."""
        try:
            rotation, _ = cv2.Rodrigues(rvec)
            cam_pos = _MARKER_TO_WORLD @ (-rotation.T @ tvec).reshape(3)

            px = np.array([float(pixel[0]), float(pixel[1]), 1.0])
            ray_cam = np.linalg.inv(camera_matrix) @ px
            ray_world = _MARKER_TO_WORLD @ (rotation.T @ ray_cam.reshape(3, 1)).reshape(3)

            if abs(ray_world[1]) < 1e-9:
                return None
            t = -cam_pos[1] / ray_world[1]
            if t <= 0:
                return None

            hit = cam_pos + t * ray_world
            return (float(hit[0]), 0.0, float(hit[2]))
        except Exception:
            return None

    # ── Internals ─────────────────────────────────────────────────────────

    def _estimate(
        self,
        marker_corners: Sequence[Sequence[float]],
        image_shape: tuple[int, int],
        target_image_point: Sequence[float] | None,
    ) -> CameraPose | None:
        image_points = self._validate_corners(marker_corners, image_shape)
        if image_points is None:
            return None

        image_h, image_w = int(image_shape[0]), int(image_shape[1])
        camera_matrix = self._camera_matrix(image_w, image_h)
        dist_coeffs = np.zeros((4, 1))

        solved = self._solve_disambiguated(image_points, camera_matrix, dist_coeffs)
        if solved is None:
            return None
        rvec, tvec, cam_pos, error = solved

        target = (0.0, 0.0, 0.0)
        target_pixel_pct = (0.5, 0.5)
        if target_image_point is not None:
            hit = self.floor_point_from_pixel(
                target_image_point, rvec, tvec, camera_matrix
            )
            if hit is not None and self._target_is_plausible(hit, cam_pos):
                target = hit
                target_pixel_pct = (
                    float(target_image_point[0]) / image_w,
                    float(target_image_point[1]) / image_h,
                )

        theta, phi, radius = self._to_orbit(cam_pos, np.array(target))
        if radius <= 0:
            return None

        return CameraPose(
            position=(float(cam_pos[0]), float(cam_pos[1]), float(cam_pos[2])),
            target=target,
            target_pixel_pct=target_pixel_pct,
            floor_homography=self._floor_homography(rvec, tvec, camera_matrix),
            camera_floor_xyz=(float(cam_pos[0]), float(cam_pos[1]), float(cam_pos[2])),
            view_to_floor=self._view_to_floor(rvec, cam_pos),
            orbit_theta_deg=theta,
            orbit_phi_deg=phi,
            orbit_radius_m=radius,
            fov_deg=self._vertical_fov_deg(image_w, image_h),
            camera_height_m=float(cam_pos[1]),
            reprojection_error_px=error,
        )

    def _solve_disambiguated(
        self,
        image_points: np.ndarray,
        camera_matrix: np.ndarray,
        dist_coeffs: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, float] | None:
        """Solve the marker pose, resolving the planar two-fold ambiguity."""
        best = self._best_plausible(
            image_points, camera_matrix, dist_coeffs, cv2.SOLVEPNP_IPPE_SQUARE
        )

        if best is None or best[3] > MAX_ACCEPTABLE_REPROJECTION_PX:
            fallback = self._best_plausible(
                image_points, camera_matrix, dist_coeffs, cv2.SOLVEPNP_ITERATIVE
            )
            if fallback is not None and (best is None or fallback[3] < best[3]):
                best = fallback

        if best is None:
            logger.info("Camera pose: no physically plausible PnP solution.")
            return None
        if best[3] > MAX_ACCEPTABLE_REPROJECTION_PX:
            logger.info(
                "Camera pose: best solution reprojects at %.1f px — too poor to trust.",
                best[3],
            )
            return None
        return best

    def _best_plausible(
        self,
        image_points: np.ndarray,
        camera_matrix: np.ndarray,
        dist_coeffs: np.ndarray,
        flag: int,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, float] | None:
        """Lowest-reprojection solution that puts the camera above the floor."""
        try:
            count, rvecs, tvecs, errors = cv2.solvePnPGeneric(
                self._object_points(),
                image_points,
                camera_matrix,
                dist_coeffs,
                flags=flag,
            )
        except cv2.error as exc:
            logger.info("Camera pose: solvePnPGeneric failed: %s", exc)
            return None

        best: tuple[np.ndarray, np.ndarray, np.ndarray, float] | None = None
        for i in range(count or 0):
            rvec, tvec = rvecs[i], tvecs[i]
            rotation, _ = cv2.Rodrigues(rvec)
            cam_pos = _MARKER_TO_WORLD @ (-rotation.T @ tvec).reshape(3)
            if not self._pose_is_plausible(cam_pos):
                continue
            error = float(np.asarray(errors[i]).ravel()[0])
            if best is None or error < best[3]:
                best = (rvec, tvec, cam_pos, error)
        return best

    def _floor_homography(
        self,
        rvec: np.ndarray,
        tvec: np.ndarray,
        camera_matrix: np.ndarray,
    ) -> np.ndarray | None:
        """Floor plane (world X, Z in metres) to image pixels."""
        try:
            rotation, _ = cv2.Rodrigues(rvec)
            basis = np.column_stack([rotation[:, 0], -rotation[:, 1], tvec.reshape(3)])
            homography = camera_matrix @ basis
            if not np.isfinite(homography).all():
                return None
            return homography
        except Exception:
            return None

    def _view_to_floor(self, rvec: np.ndarray, cam_pos: np.ndarray) -> np.ndarray | None:
        """Affine from the camera's view frame to the marker's world floor."""
        try:
            rotation, _ = cv2.Rodrigues(rvec)
            right = _MARKER_TO_WORLD @ rotation[0, :]     # camera +X, in world
            right_xz = np.array([right[0], right[2]])
            norm = float(np.linalg.norm(right_xz))
            if norm < 1e-6:
                return None
            rx, rz = right_xz / norm
            # Ahead = up x right in a right-handed, Y-up world.
            ax, az = rz, -rx
            return np.array([
                [rx, ax, float(cam_pos[0])],
                [rz, az, float(cam_pos[2])],
            ])
        except Exception:
            return None

    def _object_points(self) -> np.ndarray:
        """Marker corners in the MARKER's own frame, in metres."""
        s = self._marker_size_m / 2.0
        return np.array(
            [
                [-s, +s, 0.0],
                [+s, +s, 0.0],
                [+s, -s, 0.0],
                [-s, -s, 0.0],
            ],
            dtype=np.float32,
        )

    def _camera_matrix(self, width: int, height: int) -> np.ndarray:
        focal = (width / 2.0) / math.tan(math.radians(self._hfov_deg) / 2.0)
        return np.array(
            [
                [focal, 0.0, width / 2.0],
                [0.0, focal, height / 2.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    def _vertical_fov_deg(self, width: int, height: int) -> float:
        focal = (width / 2.0) / math.tan(math.radians(self._hfov_deg) / 2.0)
        return math.degrees(2.0 * math.atan((height / 2.0) / focal))

    def _validate_corners(
        self,
        marker_corners: Sequence[Sequence[float]],
        image_shape: tuple[int, int],
    ) -> np.ndarray | None:
        try:
            pts = np.asarray(marker_corners, dtype=np.float32).reshape(-1, 2)
        except Exception:
            logger.info("Camera pose: marker_corners were malformed.")
            return None
        if pts.shape[0] != 4 or not np.isfinite(pts).all():
            logger.info("Camera pose: expected 4 finite corners, got %s.", pts.shape)
            return None

        # A marker that is too small in frame makes the solve noise-dominated.
        image_h, image_w = float(image_shape[0]), float(image_shape[1])
        diagonal = math.hypot(image_w, image_h)
        spread = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0)))
        if diagonal <= 0 or spread / diagonal < MIN_MARKER_DIAGONAL_RATIO:
            logger.info(
                "Camera pose: marker covers only %.1f%% of the image diagonal — "
                "too small for a stable pose.",
                100.0 * spread / diagonal if diagonal else 0.0,
            )
            return None

        # Degenerate (collinear) corners produce a meaningless solve.
        area = cv2.contourArea(pts.astype(np.float32))
        if area < 1.0:
            logger.info("Camera pose: marker corners are degenerate.")
            return None

        return pts

    def _reprojection_error(
        self,
        image_points: np.ndarray,
        rvec: np.ndarray,
        tvec: np.ndarray,
        camera_matrix: np.ndarray,
        dist_coeffs: np.ndarray,
    ) -> float:
        projected, _ = cv2.projectPoints(
            self._object_points(), rvec, tvec, camera_matrix, dist_coeffs
        )
        projected = projected.reshape(-1, 2)
        return float(np.mean(np.linalg.norm(projected - image_points, axis=1)))

    def _pose_is_plausible(self, cam_pos: np.ndarray) -> bool:
        if not np.isfinite(cam_pos).all():
            return False
        height = float(cam_pos[1])
        if not MIN_CAMERA_HEIGHT_M <= height <= MAX_CAMERA_HEIGHT_M:
            logger.info(
                "Camera pose: implausible camera height %.2f m — rejecting.", height
            )
            return False
        if float(np.linalg.norm(cam_pos)) > MAX_CAMERA_DISTANCE_M:
            logger.info("Camera pose: camera too far from marker — rejecting.")
            return False
        return True

    def _target_is_plausible(
        self, target: tuple[float, float, float], cam_pos: np.ndarray
    ) -> bool:
        """Guard against near-horizon pixels projecting to a distant floor point."""
        dx = target[0] - float(cam_pos[0])
        dz = target[2] - float(cam_pos[2])
        return math.hypot(dx, dz) <= MAX_CAMERA_DISTANCE_M

    def _to_orbit(
        self, cam_pos: np.ndarray, target: np.ndarray
    ) -> tuple[float, float, float]:
        """Convert a world camera position to <model-viewer> orbit angles."""
        offset = cam_pos - target
        radius = float(np.linalg.norm(offset))
        if radius <= 1e-6:
            return (0.0, 0.0, 0.0)

        theta = math.degrees(math.atan2(float(offset[0]), float(offset[2])))
        phi = math.degrees(math.acos(max(-1.0, min(1.0, float(offset[1]) / radius))))
        return (theta, phi, radius)
