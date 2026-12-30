"""3D room reconstruction from one photo — "Tour Into the Picture"."""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal, Sequence

import cv2
import numpy as np

from app.core.exceptions import (
    ImageProcessingError,
    InvalidCornersError,
    InvalidRoomDimensionsError,
    UploadNotFoundError,
)
from app.cv.camera_pose import DEFAULT_HFOV_DEG, lens_hfov_deg
from app.cv import room_objects as ro
from app.cv.back_wall import detect_back_wall
from app.cv.zones import split_rectangles

logger = logging.getLogger(__name__)

#: Plausible room sizes, metres. Outside this the numbers are a typo
#: (centimetres typed as metres) rather than a room.
MIN_ROOM_M: Final[float] = 1.5
MAX_ROOM_M: Final[float] = 20.0

FEET_TO_M: Final[float] = 0.3048

TEXTURE_PX_PER_M: Final[int] = 128
MAX_TEXTURE_PX: Final[int] = 1024

#: The analysed frame is the photo capped at this width — the same rule the
#: upload pipeline applies, so every stored pixel coordinate lines up.
ANALYSED_MAX_WIDTH: Final[int] = 1280

#: Floor grid for zones, matching cv.free_space.
CELL_M: Final[float] = 0.05
MIN_ZONE_AREA_M2: Final[float] = 0.35
MIN_ZONE_SIDE_M: Final[float] = 0.40
ZONE_GAP_M: Final[float] = 0.10
#: Floor within this distance of a side or back wall is the wall/floor
#: junction, where the free-floor mask's edge falls a pixel or two short.
WALL_BAND_M: Final[float] = 0.6
#: How far (analysed-image pixels) that edge may fall short.
MASK_EDGE_PX: Final[int] = 2

#: A zone this close to a wall counts as standing against it.
AGAINST_WALL_M: Final[float] = 0.20
#: A door or window this close to a zone is reported as "near" it.
NEAR_OPENING_M: Final[float] = 0.60

#: The back wall must cover at least this share of the photo to be usable.
MIN_QUAD_AREA_FRAC: Final[float] = 0.01

CORNER_MARGIN_FRAC: Final[float] = 0.5

ZONE_EVIDENCE_LOW_PX_PER_M2: Final[float] = 1_000.0
ZONE_EVIDENCE_HIGH_PX_PER_M2: Final[float] = 30_000.0
#: Confidence range for zones the photo shows. Never 1.0: the free-floor mask
#: and the shopper's corners are both estimates.
ZONE_CONFIDENCE_MIN: Final[float] = 0.3
ZONE_CONFIDENCE_MAX: Final[float] = 0.9
#: Floor below the photo's bottom edge is assumed free, not seen.
ASSUMED_ZONE_CONFIDENCE: Final[float] = 0.2

#: A surface the photo shows less of than this is reported as a fill colour.
LOW_COVERAGE: Final[float] = 0.15
#: ArUco disagreement worth a warning, in percent.
ARUCO_WARN_PCT: Final[float] = 15.0

CORNER_CONFIDENCE: Final[dict[str, float]] = {
    # image_lines reports its own confidence (cv.back_wall); this is its floor.
    "image_lines": 0.55,
    "camera_model": 0.45, "wall_detection": 0.5, "floor_detection": 0.35, "default": 0.15,
}

#: Documented once and returned with every room, so a client never has to
#: guess the frame.
COORDINATE_SYSTEM: Final[dict[str, str]] = {
    "units": "metres (1 Three.js unit = 1 m)",
    "origin": "back-left floor corner",
    "x": "toward the right wall (0..width)",
    "y": "up (0..height)",
    "z": "from the back wall toward the camera (0..length)",
    "image_pixels": "analysed photo (capped at 1280 px wide); zones in /api/upload use this frame",
    "floor_mapping": "one-point-perspective camera solved from the back-wall corners and the room size",
}

#: Eye height used to place the vanishing point when the room size is known.
EYE_HEIGHT_M: Final[float] = 1.6
#: Height a phone is usually held at for a room photo (chest to eye level).
PHONE_HEIGHT_M: Final[float] = 1.4

#: Where the vanishing point sits on the back wall when nothing better is
#: known: at eye height (~1.6 m) of a ~3 m wall, measured up from the floor.
DEFAULT_EYE_FRACTION: Final[float] = 0.53

_UPLOAD_ID = re.compile(r"^[0-9a-f]{32}$")

Surface = Literal["back", "left", "right", "floor", "ceiling"]
SURFACES: Final[tuple[Surface, ...]] = ("back", "left", "right", "floor", "ceiling")
_TEXTURE_SUFFIX: Final[dict[str, str]] = {
    "back": "wall_back", "left": "wall_left", "right": "wall_right",
    "floor": "floor", "ceiling": "ceiling",
}


# ── Units and validation ────────────────────────────────────────────────────

def to_metres(value: float, unit: str) -> float:
    """A length in the shopper's unit ("ft" or "m") as metres."""
    unit = (unit or "m").strip().lower()
    if unit in ("ft", "feet", "foot"):
        return float(value) * FEET_TO_M
    if unit in ("m", "metre", "meter", "metres", "meters"):
        return float(value)
    raise InvalidRoomDimensionsError(f"Unknown unit '{unit}'. Use 'ft' or 'm'.")


def validate_dimensions(width_m: float, length_m: float, height_m: float) -> None:
    for name, value in (("width", width_m), ("length", length_m), ("height", height_m)):
        if not math.isfinite(value) or not MIN_ROOM_M <= value <= MAX_ROOM_M:
            raise InvalidRoomDimensionsError(
                f"Room {name} must be between {MIN_ROOM_M:g} m and {MAX_ROOM_M:g} m "
                f"(got {value:.2f} m).",
                details={"field": name, "value_m": value},
            )


def order_corners(corners: Sequence[Sequence[float]]) -> np.ndarray:
    """Four points as TL, TR, BR, BL, whatever order they arrived in."""
    pts = np.asarray(corners, dtype=float).reshape(-1, 2)
    by_y = pts[np.argsort(pts[:, 1], kind="stable")]
    top = by_y[:2][np.argsort(by_y[:2, 0], kind="stable")]
    bottom = by_y[2:][np.argsort(by_y[2:, 0], kind="stable")]
    return np.array([top[0], top[1], bottom[1], bottom[0]])


def validate_corners(
    corners: Sequence[Sequence[float]], image_size: tuple[int, int],
) -> np.ndarray:
    """Check the back-wall quad and return it ordered TL, TR, BR, BL."""
    try:
        pts = np.asarray(corners, dtype=float).reshape(-1, 2)
    except (TypeError, ValueError):
        raise InvalidCornersError("Corners must be four [x, y] points.")
    if pts.shape != (4, 2) or not np.isfinite(pts).all():
        raise InvalidCornersError("Corners must be four [x, y] points.")

    iw, ih = image_size
    mx, my = CORNER_MARGIN_FRAC * iw, CORNER_MARGIN_FRAC * ih
    if ((pts[:, 0] < -mx).any() or (pts[:, 0] > iw + mx).any()
            or (pts[:, 1] < -my).any() or (pts[:, 1] > ih + my).any()):
        raise InvalidCornersError("A corner is too far outside the photo.",
                                  details={"image_size": [iw, ih]})

    tl, tr, br, bl = quad = order_corners(pts)
    if not cv2.isContourConvex(quad.astype(np.float32).reshape(-1, 1, 2)):
        raise InvalidCornersError("The four corners must form a convex shape.")
    if not (tl[0] < tr[0] and bl[0] < br[0] and tl[1] < bl[1] and tr[1] < br[1]):
        raise InvalidCornersError("Corners must be top-left, top-right, bottom-right, bottom-left.")
    if cv2.contourArea(quad.astype(np.float32)) < MIN_QUAD_AREA_FRAC * iw * ih:
        raise InvalidCornersError("The far wall is too small — drag the corners further apart.")
    floor_y = (bl[1] + br[1]) / 2.0
    if not (0 <= floor_y <= ih) or br[0] < 0 or bl[0] > iw:
        raise InvalidCornersError(
            "The far wall's bottom edge (where it meets the floor) must be inside the photo.")
    return quad


# ── Camera ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RoomCamera:
    """One-point-perspective camera solved from the back wall."""

    vpx: float
    vpy: float
    f: float
    fy: float
    cx: float
    cy: float
    cz: float
    width: float
    length: float
    height: float

    def project(self, x: np.ndarray, y: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Room points -> (u, v, valid). Points at or behind the camera are invalid."""
        d = self.cz - np.asarray(z, dtype=float)
        valid = d > 0.05
        safe = np.where(valid, d, 1.0)
        u = self.vpx + self.f * (np.asarray(x, dtype=float) - self.cx) / safe
        v = self.vpy - self.fy * (np.asarray(y, dtype=float) - self.cy) / safe
        return u, v, valid

    def floor_from_pixel(self, u: float, v: float) -> tuple[float, float] | None:
        """Image pixel -> floor point (x, z) in metres; None at or above the horizon."""
        dv = float(v) - self.vpy
        if dv <= 1e-6 or self.cy <= 0:
            return None
        d = self.fy * self.cy / dv
        return (self.cx + (float(u) - self.vpx) * d / self.f, self.cz - d)

    def wall_from_pixel(self, u: float, v: float) -> tuple[str, float, float] | None:
        """Image pixel -> (wall, along, up) on the back, left or right wall."""
        u, v = float(u), float(v)
        # Back wall: depth is cz everywhere on it.
        x = self.cx + (u - self.vpx) * self.cz / self.f
        y = self.cy - (v - self.vpy) * self.cz / self.fy
        if 0.0 <= x <= self.width and 0.0 <= y <= self.height:
            return ("back", x, y)
        for wall, wall_x in (("left", 0.0), ("right", self.width)):
            du = u - self.vpx
            if abs(du) < 1e-6:
                continue
            d = self.f * (wall_x - self.cx) / du
            if d <= 0.05:
                continue
            z = self.cz - d
            y = self.cy - (v - self.vpy) * d / self.fy
            if 0.0 <= z <= self.length + 1e-6 and -0.05 <= y <= self.height + 0.05:
                return (wall, z, y)
        return None


def default_vanishing_point(quad: np.ndarray, horizon_row: float | None = None) -> tuple[float, float]:
    """Centre of the back wall, at eye height — or on the detected horizon."""
    tl, tr, br, bl = quad
    x = float(quad[:, 0].mean())
    top, bottom = (tl[1] + tr[1]) / 2.0, (bl[1] + br[1]) / 2.0
    if horizon_row is not None and top < horizon_row < bottom:
        return (x, float(horizon_row))
    return (x, float(bottom - DEFAULT_EYE_FRACTION * (bottom - top)))


def solve_camera(
    quad: np.ndarray,
    dims_m: tuple[float, float, float],
    image_size: tuple[int, int],
    *,
    vanishing_point: Sequence[float] | None = None,
    hfov_deg: float = DEFAULT_HFOV_DEG,
) -> RoomCamera:
    """The camera that sees the back wall `quad` as a W x H rectangle."""
    width, length, height = dims_m
    iw, ih = image_size
    tl, tr, br, bl = quad
    x_left, x_right = (tl[0] + bl[0]) / 2.0, (tr[0] + br[0]) / 2.0
    y_top, y_bottom = (tl[1] + tr[1]) / 2.0, (bl[1] + br[1]) / 2.0

    vpx, vpy = vanishing_point if vanishing_point is not None else default_vanishing_point(quad)
    margin = 0.02 * (y_bottom - y_top)
    vpy = float(min(max(float(vpy), y_top + margin), y_bottom - margin))
    vpx = float(vpx)

    # Lens: `hfov_deg` spans the image width, as camera_pose.lens_hfov_deg
    # reports it (EXIF when the phone recorded it, else the long-side default).
    f = (iw / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
    s_x = (x_right - x_left) / width       # px per metre on the back wall
    s_y = (y_bottom - y_top) / height
    cz = f / s_x
    fy = s_y * cz
    return RoomCamera(
        vpx=vpx, vpy=vpy, f=f, fy=fy,
        cx=(vpx - x_left) / s_x,
        cy=(y_bottom - vpy) / s_y,
        cz=cz,
        width=width, length=length, height=height,
    )


POSE_PASS: Final[str] = "pass"
POSE_WARN: Final[str] = "warn"
POSE_REVIEW: Final[str] = "review"
POSE_UNAVAILABLE: Final[str] = "unavailable"
POSE_INSUFFICIENT: Final[str] = "insufficient_evidence"
OVERALL_MIN_MEASURED: Final[int] = 3

R1_WARN_FRACTION: Final[float] = 0.10
R1_REVIEW_FRACTION: Final[float] = 0.25
#: A floor mask smaller than this share of the frame is too little evidence for
#: a confident R1 reading.
R1_MIN_MASK_FRAC: Final[float] = 0.005

R2_WARN_PCT: Final[float] = 8.0
R2_REVIEW_PCT: Final[float] = 15.0

QUAD_CLAMP_FRAC: Final[float] = 0.95
FALLBACK_BOTTOM_FRAC: Final[tuple[float, float]] = (0.35, 0.9)
FALLBACK_LEFT_FRAC: Final[tuple[float, float]] = (0.04, 0.45)
FALLBACK_RIGHT_FRAC: Final[tuple[float, float]] = (0.55, 0.96)
#: Corner coordinates are rounded to 0.1 px on their way to the client.
R3_TOLERANCE_PX: Final[float] = 0.5

R4_MIN_EXCESS_M: Final[float] = 0.3
R4_EXCESS_FRAC: Final[float] = 0.10

#: R5 (PROVISIONAL): the wall's pixel aspect implies a ceiling height; more than
#: this far from the typed one is a warning.
R5_WARN_PCT: Final[float] = 20.0

#: R6 (PROVISIONAL): camera x as a share of the room width. Inside 0..1 passes,
#: inside this margin beyond it warns, further out needs review.
R6_WARN_MARGIN: Final[float] = 0.25

#: R7 (PROVISIONAL): plausible camera heights, metres.
R7_MIN_HEIGHT_M: Final[float] = 0.4
R7_MAX_HEIGHT_M: Final[float] = 2.5

#: R8 (PROVISIONAL): lenses a phone camera can have, as the horizontal field of
#: view in degrees.
R8_PLAUSIBLE_HFOV_DEG: Final[tuple[float, float]] = (35.0, 125.0)

#: R9 (PROVISIONAL): top and bottom widths of the wall differing by more than
#: this share of their mean is a warning (a pitched camera shows a trapezoid).
R9_WARN_PCT: Final[float] = 5.0
#: Corners whose left (and right) x agree this closely form an exact rectangle.
RECTANGLE_TOL_PX: Final[float] = 1e-3

CIRCULAR_QUAD_SOURCES: Final[frozenset[str]] = frozenset(
    {"camera_model", "default", "wall_detection", "floor_detection"})
KNOWN_QUAD_SOURCES: Final[frozenset[str]] = CIRCULAR_QUAD_SOURCES | {"image_lines", "user"}
#: Vanishing-point sources that were measured from the photo or placed by the
#: shopper, as against assumed.
STRONG_VP_SOURCES: Final[frozenset[str]] = frozenset({"lines", "user"})
KNOWN_VP_SOURCES: Final[frozenset[str]] = STRONG_VP_SOURCES | {"objects", "model", "default"}
KNOWN_LENS_SOURCES: Final[frozenset[str]] = frozenset({"exif", "default"})
#: How the supplied floor-top row was estimated.
KNOWN_FLOOR_TOP_ESTIMATORS: Final[frozenset[str]] = frozenset({"percentile", "bbox"})

POSE_RULES: Final[tuple[str, ...]] = (
    "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10")


@dataclass(frozen=True)
class PoseRule:
    """One rule's reading: what was measured, against what, and how far to trust it."""

    status: str
    #: "medium" | "low" | "none". Never "high": every rule rests on one scan's
    #: evidence and on numbers the shopper typed.
    reliability: str
    note: str
    value: dict[str, Any] | None = None
    threshold: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "reliability": self.reliability, "note": self.note,
                "value": self.value, "threshold": self.threshold}


@dataclass(frozen=True)
class PoseAssessment:
    """All ten rules, how many could be measured, and one overall verdict."""

    status: str
    rules: dict[str, PoseRule]
    measured_count: int = 0
    unavailable_count: int = 0
    measured_rules: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "measured_count": self.measured_count,
                "unavailable_count": self.unavailable_count,
                "measured_rules": list(self.measured_rules),
                "rules": {k: v.to_dict() for k, v in self.rules.items()}}


def _pose_unavailable(note: str, *, value: dict | None = None,
                      threshold: dict | None = None, reliability: str = "none") -> PoseRule:
    return PoseRule(POSE_UNAVAILABLE, reliability, note, value, threshold)


def _pose_enum(value: Any, allowed: frozenset[str]) -> str | None:
    """`value` if it is one of the known strings, else None (unknown, not an error)."""
    return value if isinstance(value, str) and value in allowed else None


def _pose_number(value: Any) -> float | None:
    """A finite number as a float; None for anything else (bools and NaN included)."""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.integer, np.floating)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _pose_point(value: Any) -> tuple[float, float] | None:
    """An [x, y] pair of finite numbers, else None."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        pair = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if pair.shape != (2,) or not np.isfinite(pair).all():
        return None
    return float(pair[0]), float(pair[1])


def _pose_positive_triple(values: Any, what: str) -> tuple[float, float, float]:
    try:
        arr = np.asarray(values, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be three positive numbers")
    if arr.shape != (3,) or not np.isfinite(arr).all() or (arr <= 0).any():
        raise ValueError(f"{what} must be three positive numbers")
    return float(arr[0]), float(arr[1]), float(arr[2])


def _pose_floor_mask(floor_mask: Any, shape: tuple[int, int]) -> tuple[np.ndarray | None, str, str]:
    """(mask as booleans of `shape`, kind, detail)."""
    try:
        arr = np.asarray(floor_mask)
    except (TypeError, ValueError):
        return None, "invalid", "The floor mask could not be read as an array."
    if arr.ndim != 2:
        return None, "invalid", "The floor mask is not two-dimensional."
    if arr.shape != shape:
        return None, "invalid", (f"The floor mask is {arr.shape[1]}x{arr.shape[0]} but the image is "
                                 f"{shape[1]}x{shape[0]}; it is not resampled.")
    if arr.dtype == bool:
        mask = arr
    elif arr.dtype.kind in "uif":
        if arr.dtype.kind == "f" and not np.isfinite(arr).all():
            return None, "invalid", "The floor mask has non-finite values."
        values = set(np.unique(arr).tolist())
        if values <= {0, 1}:
            mask = arr > 0
        elif values <= {0, 255}:
            mask = arr > 127
        else:
            return None, "invalid", ("The floor mask is not binary (expected values 0/1 or 0/255): "
                                     f"found {len(values)} distinct values.")
    else:
        return None, "invalid", f"Unsupported floor-mask type {arr.dtype}."
    if not mask.any():
        return mask, "empty", "The floor mask has no floor pixel in it."
    return mask, "ok", ""


def assess_pose(
    quad: Sequence[Sequence[float]],
    dims_m: Sequence[float],
    image_size: Sequence[float],
    *,
    quad_source: str | None = None,
    top_edge_measured: bool | None = None,
    vanishing_point: Sequence[float] | None = None,
    vp_source: str | None = None,
    hfov_deg: float | None = None,
    lens_source: str | None = None,
    floor_mask: np.ndarray | None = None,
    floor_top_row: float | None = None,
    floor_top_estimator: str | None = None,
) -> PoseAssessment:
    """Diagnose a candidate back-wall quad; never alters it, never raises on optional input."""
    if not _pose_size_ok(image_size):
        raise ValueError("image_size must be two positive numbers")
    iw, ih = (float(v) for v in np.asarray(image_size, dtype=float).reshape(-1))
    width_m, length_m, height_m = _pose_positive_triple(dims_m, "dims_m")
    try:
        pts = np.asarray(quad, dtype=float).reshape(-1, 2)
    except (TypeError, ValueError):
        raise ValueError("quad must be four [x, y] points")
    if pts.shape != (4, 2) or not np.isfinite(pts).all():
        raise ValueError("quad must be four [x, y] points")

    tl, tr, br, bl = ordered = order_corners(pts)
    x_left, x_right = (tl[0] + bl[0]) / 2.0, (tr[0] + br[0]) / 2.0
    y_top, y_bottom = (tl[1] + tr[1]) / 2.0, (bl[1] + br[1]) / 2.0
    wpx, hpx = float(x_right - x_left), float(y_bottom - y_top)
    if wpx <= 0 or hpx <= 0:
        raise ValueError("quad must have a positive width and height")

    source = _pose_enum(quad_source, KNOWN_QUAD_SOURCES)
    vp_kind = _pose_enum(vp_source, KNOWN_VP_SOURCES)
    lens_kind = _pose_enum(lens_source, KNOWN_LENS_SOURCES)
    vp = _pose_point(vanishing_point)
    hfov = _pose_number(hfov_deg)
    if hfov is not None and not 0.0 < hfov < 180.0:
        hfov = None
    # cx, cy and the wall scale do not depend on the lens (only cz does), so
    # an unknown lens still lets the camera be solved for them.
    camera = solve_camera(ordered, (width_m, length_m, height_m), (int(iw), int(ih)),
                          vanishing_point=vp,
                          hfov_deg=hfov if hfov is not None else DEFAULT_HFOV_DEG)

    circular = source is None or source in CIRCULAR_QUAD_SOURCES
    # A quad can say something independent about the photo only if the shopper
    # placed it, or a detector measured its top edge rather than deriving it.
    independent = source == "user" or (source == "image_lines" and top_edge_measured is True)
    # The wall's sideways extent does not depend on the top edge, so detected
    # lines are independent for R6 even when the top came from the typed height.
    independent_x = source in ("user", "image_lines")
    # The wall's height in pixels fixes the camera height (R7); it is circular
    # for any quad whose top edge was not measured or placed.
    height_independent = independent

    rules = {
        "R1": _pose_r1(ordered, int(iw), int(ih), floor_mask),
        "R2": _pose_r2(float(y_bottom), float(ih), floor_top_row, floor_top_estimator,
                       float(max(bl[1], br[1])), float(abs(bl[1] - br[1]))),
        "R3": _pose_r3(ordered, float(iw), float(ih), source),
        "R4": _pose_r4(camera, length_m, hfov, lens_kind),
        "R5": _pose_r5(source, independent, width_m, height_m, wpx, hpx),
        "R6": _pose_r6(source, independent_x, camera, width_m, vp, vp_kind),
        "R7": _pose_r7(camera, height_m, vp, vp_kind, not height_independent),
        "R8": _pose_r8(hfov, lens_kind),
        "R9": _pose_r9(ordered, source),
        "R10": _pose_unavailable(
            "Edge support needs a defensible line-support measure and evidence; none is "
            "supplied, so no score or threshold is invented."),
    }
    measured = tuple(k for k, r in rules.items() if r.status != POSE_UNAVAILABLE)
    return PoseAssessment(_pose_overall(rules), rules, measured_count=len(measured),
                          unavailable_count=len(rules) - len(measured), measured_rules=measured)


def _pose_size_ok(image_size: Any) -> bool:
    try:
        arr = np.asarray(image_size, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return False
    return arr.shape == (2,) and bool(np.isfinite(arr).all()) and bool((arr > 0).all())


def _pose_overall(rules: dict[str, PoseRule]) -> str:
    """Worst measured status; `pass` only with enough evidence; never from nothing."""
    measured = {k: r for k, r in rules.items() if r.status != POSE_UNAVAILABLE}
    statuses = {r.status for r in measured.values()}
    if POSE_REVIEW in statuses:
        return POSE_REVIEW
    if POSE_WARN in statuses:
        return POSE_WARN
    if len(measured) >= OVERALL_MIN_MEASURED and ("R1" in measured or "R2" in measured):
        return POSE_PASS
    return POSE_INSUFFICIENT


def _pose_r1(ordered: np.ndarray, iw: int, ih: int, floor_mask: Any) -> PoseRule:
    """Floor pixels inside the quad."""
    threshold = {"warn_above": R1_WARN_FRACTION, "review_above": R1_REVIEW_FRACTION,
                 "applies_to": "primary", "provisional": True}
    if floor_mask is None:
        return _pose_unavailable("No floor mask was supplied.", threshold=threshold,
                                 value={"mask_status": "missing"})
    mask, kind, detail = _pose_floor_mask(floor_mask, (ih, iw))
    if kind == "invalid":
        return _pose_unavailable(detail, threshold=threshold,
                                 value={"mask_status": "invalid", "detail": detail})
    if kind == "empty":
        return _pose_unavailable(
            "The floor mask is valid but empty (no floor pixel), so no share can be formed.",
            threshold=threshold, value={"mask_status": "empty", "floor_px_total": 0})
    total = int(mask.sum())
    canvas = np.zeros((ih, iw), dtype=np.uint8)
    poly = np.round(np.clip(ordered, -1e6, 1e6)).astype(np.int32).reshape(-1, 1, 2)
    cv2.fillPoly(canvas, [poly], 1)
    inside_quad = canvas.astype(bool)
    inside = int((mask & inside_quad).sum())
    clipped_area = int(inside_quad.sum())
    primary = inside / total
    supplementary = inside / clipped_area if clipped_area > 0 else None
    status = (POSE_REVIEW if primary > R1_REVIEW_FRACTION
              else POSE_WARN if primary > R1_WARN_FRACTION else POSE_PASS)
    enough = total >= R1_MIN_MASK_FRAC * iw * ih
    return PoseRule(
        status, "medium" if enough else "low",
        ("Floor lies in front of the wall's base, so it should be outside the quad. "
         "The mask can leak onto a lit wall and people are cut out of it."
         + ("" if enough else " The mask is very small.")),
        value={"mask_status": "ok", "floor_px_inside_quad": inside, "floor_px_total": total,
               "primary_share_of_floor": primary,
               "quad_area_clipped_px": clipped_area,
               "supplementary_share_of_clipped_quad": supplementary},
        threshold=threshold)


def _pose_r2(y_bottom: float, ih: float, floor_top_row: Any, estimator: Any,
             lowest_corner_row: float, base_tilt_px: float) -> PoseRule:
    """Quad base row against a robust floor-top row, as a share of the image height."""
    threshold = {"warn_above_pct": R2_WARN_PCT, "review_above_pct": R2_REVIEW_PCT,
                 "provisional": True, "base_row_is": "mean of the two bottom corners"}
    if floor_top_row is None:
        return _pose_unavailable("No floor-top row was supplied.", threshold=threshold)
    row = _pose_number(floor_top_row)
    if row is None or not 0.0 <= row <= ih:
        return _pose_unavailable("The floor-top row is not a number inside the image.",
                                 threshold=threshold)
    kind = _pose_enum(estimator, KNOWN_FLOOR_TOP_ESTIMATORS)
    diff = y_bottom - row
    pct = 100.0 * diff / ih
    status = (POSE_REVIEW if pct > R2_REVIEW_PCT else POSE_WARN if pct > R2_WARN_PCT else POSE_PASS)
    note = ("A wall's base cannot lie below where the floor starts; furniture can hide the "
            "true start, which only pushes the floor row down.")
    if kind != "percentile":
        note += (" The floor-top row is not a percentile estimate, so a single stray pixel "
                 "can move it.")
    if base_tilt_px > 1.0:
        note += " The base edge is tilted; the mean of its two ends is rated."
    return PoseRule(
        status, "medium" if kind == "percentile" else "low", note,
        value={"base_row_px": float(y_bottom), "floor_top_row_px": row,
               "difference_px": float(diff), "difference_pct_of_height": float(pct),
               "estimator": kind, "lowest_corner_row_px": float(lowest_corner_row),
               "base_tilt_px": float(base_tilt_px)},
        threshold=threshold)


def _pose_r3_checks(ordered: np.ndarray, iw: float, ih: float, branch: str) -> list[tuple[str, float, float, str]]:
    """(name, the quad's extreme, the clamp limit, direction) for one `suggest_quad` branch."""
    tl, tr, br, bl = ordered
    edge = CORNER_MARGIN_FRAC * QUAD_CLAMP_FRAC
    top = ("top", float(min(tl[1], tr[1])), -edge * ih, "<=")
    if branch == "model":
        return [("bottom", float(max(bl[1], br[1])), QUAD_CLAMP_FRAC * ih, ">="), top,
                ("left", float(min(tl[0], bl[0])), -edge * iw, "<="),
                ("right", float(max(tr[0], br[0])), iw * (1 + edge), ">=")]
    return [("bottom", float(max(bl[1], br[1])), FALLBACK_BOTTOM_FRAC[1] * ih, ">="),
            ("bottom_min", float(min(bl[1], br[1])), FALLBACK_BOTTOM_FRAC[0] * ih, "<="), top,
            ("left_min", float(min(tl[0], bl[0])), FALLBACK_LEFT_FRAC[0] * iw, "<="),
            ("left_max", float(max(tl[0], bl[0])), FALLBACK_LEFT_FRAC[1] * iw, ">="),
            ("right_min", float(min(tr[0], br[0])), FALLBACK_RIGHT_FRAC[0] * iw, "<="),
            ("right_max", float(max(tr[0], br[0])), FALLBACK_RIGHT_FRAC[1] * iw, ">=")]


def _pose_r3(ordered: np.ndarray, iw: float, ih: float, source: str | None) -> PoseRule:
    """Did the quad end up exactly on a limit `suggest_quad` clamps to?"""
    if source in ("image_lines", "user"):
        return _pose_unavailable(
            "The clamps belong to suggest_quad; this quad did not come from it.",
            threshold={"branch": None})
    branch = "model" if source == "camera_model" else "fallback" if source in CIRCULAR_QUAD_SOURCES else "unknown"
    checks = (_pose_r3_checks(ordered, iw, ih, "model") + _pose_r3_checks(ordered, iw, ih, "fallback")
              if branch == "unknown" else _pose_r3_checks(ordered, iw, ih, branch))
    reached, limits = [], {}
    for name, extreme, limit, direction in checks:
        limits.setdefault(name, float(limit))
        hit = extreme >= limit - R3_TOLERANCE_PX if direction == ">=" else extreme <= limit + R3_TOLERANCE_PX
        if hit and name not in reached:
            reached.append(name)
    tl, tr, br, bl = ordered
    value = {"branch": branch, "limits_reached": reached,
             "lowest_bottom_row_px": float(max(bl[1], br[1])),
             "highest_top_row_px": float(min(tl[1], tr[1]))}
    threshold = {"branch": branch, "limits_px": limits, "tolerance_px": R3_TOLERANCE_PX}
    if not reached:
        return PoseRule(POSE_PASS, "medium", "The quad is not on a clamp limit.", value, threshold)
    model = branch == "model"
    return PoseRule(
        POSE_REVIEW if model else POSE_WARN, "medium" if model else "low",
        ("The camera-model guess was cut by its clamp (" + ", ".join(reached) + "), so its "
         "premise did not hold for this photo." if model else
         "The quad sits on a limit " + ("the fallback" if branch == "fallback" else "a suggest_quad")
         + " branch clamps to (" + ", ".join(reached) + "): its extent was cut, not measured."),
        value, threshold)


def _pose_r4(camera: RoomCamera, length_m: float, hfov: float | None, lens: str | None) -> PoseRule:
    """Camera distance from the back wall against the typed room length. Warn only."""
    allowed = max(R4_MIN_EXCESS_M, R4_EXCESS_FRAC * length_m)
    threshold = {"warn_above_excess_m": float(allowed), "never_review": True, "provisional": True}
    if hfov is None:
        return _pose_unavailable(
            "cz scales with the lens and no valid field of view was supplied.",
            threshold=threshold)
    cz = float(camera.cz)
    excess = cz - length_m
    return PoseRule(
        POSE_WARN if excess > allowed else POSE_PASS,
        "medium" if lens == "exif" else "low",
        ("Not a hard rule: the length is typed by the shopper, the lens may be assumed, and a "
         "photo taken from beyond the room is legitimate. cz and the lens trade off one-for-one."),
        value={"cz_m": cz, "length_m": float(length_m), "ratio": cz / length_m,
               "difference_m": float(excess)},
        threshold=threshold)


def _pose_independence_note(source: str | None) -> str:
    if source is None:
        return "The quad's origin is unknown, so it cannot be treated as independent evidence."
    if source in CIRCULAR_QUAD_SOURCES:
        return f"A '{source}' quad is built from the camera model or boxes: this reading would be circular."
    return ("The quad's top edge was not reported as measured (it may follow the typed height), "
            "so this reading would be circular.")


def _pose_r5(source: str | None, independent: bool, width_m: float, height_m: float,
             wpx: float, hpx: float) -> PoseRule:
    """Ceiling height the wall's pixel aspect implies, against the typed one."""
    threshold = {"warn_above_pct": R5_WARN_PCT, "provisional": True}
    if not independent:
        return _pose_unavailable(_pose_independence_note(source), threshold=threshold)
    implied = width_m * hpx / wpx
    pct = 100.0 * (implied / height_m - 1.0)
    return PoseRule(
        POSE_WARN if abs(pct) > R5_WARN_PCT else POSE_PASS,
        "medium" if source == "user" else "low",
        "Uses the mean top/bottom width; independent of the lens. A pitched camera changes the "
        "wall's apparent proportions.",
        value={"implied_height_m": float(implied), "typed_height_m": float(height_m),
               "difference_pct": float(pct)},
        threshold=threshold)


def _pose_r6(source: str | None, independent: bool, camera: RoomCamera, width_m: float,
             vp: tuple[float, float] | None, vp_kind: str | None) -> PoseRule:
    """Camera's sideways position as a share of the room width."""
    threshold = {"pass_inside": [0.0, 1.0], "warn_margin": R6_WARN_MARGIN, "provisional": True}
    if not independent:
        return _pose_unavailable(_pose_independence_note(source), threshold=threshold)
    if vp is None or vp_kind not in STRONG_VP_SOURCES:
        return _pose_unavailable(
            "The vanishing point was assumed or not supplied, so cx would follow from it, not "
            "from the photo.", threshold=threshold)
    share = float(camera.cx) / width_m
    inside = 0.0 <= share <= 1.0
    near = -R6_WARN_MARGIN <= share <= 1.0 + R6_WARN_MARGIN
    return PoseRule(
        POSE_PASS if inside else POSE_WARN if near else POSE_REVIEW,
        "medium" if source == "user" else "low",
        "A camera outside the side walls means an oblique or corner photo that this "
        "one-point model cannot represent. Uses the wall's sideways extent and the "
        "vanishing point only, not its top edge.",
        value={"cx_m": float(camera.cx), "width_m": float(width_m), "cx_over_width": float(share)},
        threshold=threshold)


def _pose_r7(camera: RoomCamera, height_m: float, vp: tuple[float, float] | None,
             vp_kind: str | None, circular: bool) -> PoseRule:
    """Camera height implied by the horizon row. Warn at most: the horizon is the weak part."""
    upper = min(R7_MAX_HEIGHT_M, height_m)
    threshold = {"plausible_range_m": [R7_MIN_HEIGHT_M, float(upper)], "never_review": True,
                 "provisional": True}
    if vp is None:
        return _pose_unavailable("No vanishing point / horizon row was supplied.",
                                 threshold=threshold)
    cy = float(camera.cy)
    strong = vp_kind in STRONG_VP_SOURCES and not circular
    notes = ["cy follows directly from the horizon row (about 0.3 m per 40 px in one scan)."]
    if vp_kind not in STRONG_VP_SOURCES:
        notes.append("The horizon is assumed or estimated from objects, not measured from lines.")
    if circular:
        notes.append("The quad's height was built from the camera model or the typed ceiling "
                     "height, not measured, so cy restates an assumption.")
    if abs(camera.vpy - vp[1]) > 1e-6:
        notes.append("The row was moved into the wall's height band.")
    return PoseRule(
        POSE_PASS if R7_MIN_HEIGHT_M <= cy <= upper else POSE_WARN,
        "medium" if strong else "low", " ".join(notes),
        value={"cy_m": cy, "vanishing_row_supplied": float(vp[1]),
               "vanishing_row_used": float(camera.vpy), "vp_source": vp_kind},
        threshold=threshold)


def _pose_r8(hfov: float | None, lens: str | None) -> PoseRule:
    """Where the field of view came from. A default is never reported as a measurement."""
    low, high = R8_PLAUSIBLE_HFOV_DEG
    threshold = {"plausible_hfov_deg": [low, high], "provisional": True}
    if hfov is None:
        return _pose_unavailable("No valid horizontal field of view was supplied.",
                                 threshold=threshold)
    value = {"hfov_deg": hfov, "lens_source": lens}
    if lens == "exif":
        return PoseRule(
            POSE_PASS if low <= hfov <= high else POSE_WARN, "medium",
            "Recorded by the camera; not verified against the photo and no calibration.",
            value, threshold)
    return PoseRule(
        POSE_UNAVAILABLE, "low",
        ("The lens is an assumption (the default), not a measurement: it cannot be checked "
         "without EXIF or independent evidence, and a wide-angle phone lens would change cz "
         "and every floor depth." if lens == "default" else
         "The lens source is unknown, so the field of view cannot be called measured."),
        value, threshold)


def _pose_r9(ordered: np.ndarray, source: str | None) -> PoseRule:
    """Top and bottom widths of the wall as marked. Reads the corners; never rectifies them."""
    threshold = {"warn_above_pct": R9_WARN_PCT, "provisional": True}
    tl, tr, br, bl = ordered
    if source is None or source in CIRCULAR_QUAD_SOURCES:
        return _pose_unavailable(_pose_independence_note(source), threshold=threshold)
    if abs(tl[0] - bl[0]) <= RECTANGLE_TOL_PX and abs(tr[0] - br[0]) <= RECTANGLE_TOL_PX:
        return _pose_unavailable(
            "The corners form an exact rectangle (equal left and right x), so no keystone can be "
            "read from them; a detector that builds a rectangle measures nothing here.",
            threshold=threshold)
    top, bottom = float(tr[0] - tl[0]), float(br[0] - bl[0])
    mean = (top + bottom) / 2.0
    if mean <= 0:
        return _pose_unavailable("The wall's top and bottom widths are not positive.",
                                 threshold=threshold)
    pct = 100.0 * (top - bottom) / mean
    return PoseRule(
        POSE_WARN if abs(pct) > R9_WARN_PCT else POSE_PASS,
        "medium" if source == "user" else "low",
        "Positive means the top is wider than the bottom, as when the camera is pitched down. "
        "solve_camera averages the sides, so it ignores this shape.",
        value={"top_width_px": top, "bottom_width_px": bottom, "difference_pct_of_mean": float(pct)},
        threshold=threshold)


# ── Textures ────────────────────────────────────────────────────────────────

def texture_size(along_m: float, up_m: float) -> tuple[int, int]:
    """(columns, rows) for a surface of the given size, capped at MAX_TEXTURE_PX."""
    scale = min(TEXTURE_PX_PER_M, MAX_TEXTURE_PX / max(along_m, up_m))
    return (max(8, int(round(along_m * scale))), max(8, int(round(up_m * scale))))


def surface_points(surface: str, camera: RoomCamera, cols: int, rows: int):
    """Room coordinates of every texel centre, as (X, Y, Z) arrays (rows, cols)."""
    W, L, H = camera.width, camera.length, camera.height
    a = (np.arange(cols) + 0.5) / cols
    b = (np.arange(rows) + 0.5) / rows
    A, B = np.meshgrid(a, b)
    if surface == "back":
        return A * W, H - B * H, np.zeros_like(A)
    if surface == "left":
        return np.zeros_like(A), H - B * H, A * L
    if surface == "right":
        return np.full_like(A, W), H - B * H, A * L
    if surface == "floor":
        return A * W, np.zeros_like(A), B * L
    if surface == "ceiling":
        return A * W, np.full_like(A, H), B * L
    raise ValueError(f"Unknown surface {surface}")


def surface_size_m(surface: str, camera: RoomCamera) -> tuple[float, float]:
    W, L, H = camera.width, camera.length, camera.height
    return {"back": (W, H), "left": (L, H), "right": (L, H),
            "floor": (W, L), "ceiling": (W, L)}[surface]


def warp_surface(
    image_bgr: np.ndarray, camera: RoomCamera, surface: str,
    visible: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Rectified texture for one surface, plus a mask of texels the photo shows."""
    ih, iw = image_bgr.shape[:2]
    cols, rows = texture_size(*surface_size_m(surface, camera))
    X, Y, Z = surface_points(surface, camera, cols, rows)
    u, v, valid = camera.project(X, Y, Z)
    valid &= (u >= 0) & (u <= iw - 1) & (v >= 0) & (v <= ih - 1)
    if visible is not None and visible.shape == (ih, iw):
        ui = np.clip(np.rint(np.where(valid, u, 0)).astype(np.int32), 0, iw - 1)
        vi = np.clip(np.rint(np.where(valid, v, 0)).astype(np.int32), 0, ih - 1)
        valid &= visible[vi, ui]
    texture = cv2.remap(
        image_bgr,
        np.where(valid, u, -1).astype(np.float32),
        np.where(valid, v, -1).astype(np.float32),
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0),
    )
    return texture, valid


def bgr_to_hex(bgr: Sequence[float]) -> str:
    b, g, r = (int(round(min(max(float(c), 0), 255))) for c in bgr)
    return f"#{r:02x}{g:02x}{b:02x}"


# ── Floor grid, zones, openings ─────────────────────────────────────────────

def floor_free_grid(free_mask: np.ndarray, camera: RoomCamera) -> np.ndarray:
    """Top-down boolean grid over the room's floor (rows = z, cols = x)."""
    cols = max(1, int(round(camera.width / CELL_M)))
    rows = max(1, int(round(camera.length / CELL_M)))
    xs = (np.arange(cols) + 0.5) * CELL_M
    zs = (np.arange(rows) + 0.5) * CELL_M
    X, Z = np.meshgrid(xs, zs)
    u, v, valid = camera.project(X, np.zeros_like(X), Z)
    h, w = free_mask.shape[:2]
    valid &= (u >= 0) & (u < w) & (v >= 0) & (v < h)
    free = np.zeros(X.shape, dtype=bool)
    ui, vi = u[valid].astype(np.int32), v[valid].astype(np.int32)
    strict = free_mask > 127
    free[valid] = strict[vi, ui]
    k = 2 * MASK_EDGE_PX + 1
    near_free = cv2.dilate(strict.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    wall_band = ((X < WALL_BAND_M) | (X > camera.width - WALL_BAND_M) | (Z < WALL_BAND_M))
    loose = np.zeros(X.shape, dtype=bool)
    loose[valid] = near_free[vi, ui]
    free |= loose & wall_band
    return free


def below_frame_grid(camera: RoomCamera, image_size: tuple[int, int]) -> np.ndarray:
    """Floor cells the photo does not show because they lie below its bottom edge."""
    iw, ih = image_size
    cols = max(1, int(round(camera.width / CELL_M)))
    rows = max(1, int(round(camera.length / CELL_M)))
    xs = (np.arange(cols) + 0.5) * CELL_M
    zs = (np.arange(rows) + 0.5) * CELL_M
    X, Z = np.meshgrid(xs, zs)
    _, v, valid = camera.project(X, np.zeros_like(X), Z)
    return (~valid) | (v >= ih)


def door_swing_rects(openings: list[dict], room: tuple[float, float, float]) -> list[tuple[float, float, float, float]]:
    """Floor a door sweeps as it opens, as (x0, z0, x1, z1) rectangles."""
    width, length, _ = room
    rects = []
    for op in openings:
        if op.get("type") != "door":
            continue
        a0, a1 = op["x"], op["x"] + op["w"]
        swing = op["w"]
        if op["wall"] == "back":
            rects.append((a0, 0.0, a1, min(swing, length)))
        elif op["wall"] == "left":
            rects.append((0.0, a0, min(swing, width), a1))
        elif op["wall"] == "right":
            rects.append((max(width - swing, 0.0), a0, width, a1))
    return rects


def zones_from_grid(
    free: np.ndarray,
    camera: RoomCamera,
    openings: list[dict] | None = None,
    assumed: np.ndarray | None = None,
) -> list[dict]:
    """Free floor grid -> zone dicts in metres, largest first (Z1, Z2, ...)."""
    openings = openings or []
    room = (camera.width, camera.length, camera.height)
    gap = int(round(ZONE_GAP_M / CELL_M))
    split = dict(
        min_area_cells=int(round(MIN_ZONE_AREA_M2 / (CELL_M * CELL_M))),
        min_side_cells=int(round(MIN_ZONE_SIDE_M / CELL_M)),
        gap_cells=gap,
    )

    def without_doors(grid: np.ndarray) -> np.ndarray:
        grid = grid.copy()
        for x0, z0, x1, z1 in door_swing_rects(openings, room):
            grid[int(z0 / CELL_M):int(math.ceil(z1 / CELL_M)),
                 int(x0 / CELL_M):int(math.ceil(x1 / CELL_M))] = False
        return grid

    seen = split_rectangles(without_doors(free), **split)
    groups = [(r, "auto") for r in seen]
    if assumed is not None:
        rest = without_doors(assumed & ~free)
        for r in seen:
            rest[max(r.top - gap, 0):r.bottom + gap + 1, max(r.left - gap, 0):r.right + gap + 1] = False
        groups += [(r, "assumed") for r in split_rectangles(rest, **split)]

    zones = []
    for i, (r, source) in enumerate(groups):
        x, z = r.left * CELL_M, r.top * CELL_M
        w, d = r.width * CELL_M, r.height * CELL_M
        zone = describe_zone(f"Z{i + 1}", x, z, w, d, room, openings, source=source)
        zone["confidence"] = (ASSUMED_ZONE_CONFIDENCE if source == "assumed"
                              else zone_confidence(camera, x, z, w, d))
        zones.append(zone)
    return zones


def zone_confidence(camera: RoomCamera, x: float, z: float, w: float, d: float) -> float:
    """0..1 from how many photo pixels support each square metre of the zone."""
    xs = np.array([x, x + w, x + w, x])
    zs = np.array([z, z, z + d, z + d])
    u, v, valid = camera.project(xs, np.zeros(4), zs)
    if not valid.all() or w * d <= 0:
        return ZONE_CONFIDENCE_MIN
    px_area = 0.5 * abs(float(np.dot(u, np.roll(v, 1)) - np.dot(v, np.roll(u, 1))))
    density = px_area / (w * d)
    lo, hi = math.log10(ZONE_EVIDENCE_LOW_PX_PER_M2), math.log10(ZONE_EVIDENCE_HIGH_PX_PER_M2)
    t = (math.log10(max(density, 1.0)) - lo) / (hi - lo)
    t = min(max(t, 0.0), 1.0)
    return round(ZONE_CONFIDENCE_MIN + t * (ZONE_CONFIDENCE_MAX - ZONE_CONFIDENCE_MIN), 2)


def describe_zone(
    zone_id: str, x: float, z: float, w: float, d: float,
    room: tuple[float, float, float], openings: list[dict],
    source: str = "auto",
) -> dict:
    """A zone dict, with the wall it stands against and openings nearby."""
    width, length, _ = room
    gaps = {"back": z, "left": x, "right": width - (x + w), "front": length - (z + d)}
    wall, gap = min(gaps.items(), key=lambda kv: (kv[1], kv[0]))
    near = sorted({
        op["type"] for op in openings
        if _opening_distance(op, x, z, w, d, room) <= NEAR_OPENING_M
    })
    return {
        "id": zone_id,
        "x": round(x, 3), "z": round(z, 3),
        "width_m": round(w, 3), "depth_m": round(d, 3),
        "area_m2": round(w * d, 3),
        "against_wall": wall if gap <= AGAINST_WALL_M else None,
        "near": near,
        "source": source,
        "units": "m",
        # Sizes from the photo are estimates; a shopper's edit makes them theirs.
        "dims_status": "user_adjusted" if source == "manual" else "estimated",
        "confidence": 1.0 if source == "manual" else ZONE_CONFIDENCE_MIN,
    }


def _opening_distance(op: dict, x: float, z: float, w: float, d: float, room) -> float:
    """Floor distance from a zone rectangle to an opening's footprint on its wall."""
    width, _, _ = room
    a0, a1 = op["x"], op["x"] + op["w"]
    if op["wall"] == "back":
        seg = (a0, 0.0, a1, 0.0)
    elif op["wall"] == "left":
        seg = (0.0, a0, 0.0, a1)
    else:
        seg = (width, a0, width, a1)
    dx = max(seg[0] - (x + w), x - seg[2], 0.0)
    dz = max(seg[1] - (z + d), z - seg[3], 0.0)
    return math.hypot(dx, dz)


def openings_from_boxes(meta: dict, camera: RoomCamera) -> list[dict]:
    """Detected door/window boxes (pixels) -> openings on the room's walls."""
    out = []
    image_w = (meta.get("image_size") or [None])[0]
    for kind, boxes in (("door", meta.get("doors") or []), ("window", meta.get("windows") or [])):
        for box in boxes:
            op = _box_to_opening(kind, box, camera, image_w=image_w)
            if op is not None:
                out.append(op)
    return out


#: A window box this close to the photo's left/right edge is cut off by it.
FRAME_EDGE_PX = 3


def _box_to_opening(kind: str, box: dict, camera: RoomCamera, image_w: float | None = None) -> dict | None:
    x, y, w, h = (float(box[k]) for k in ("x", "y", "w", "h"))
    centre = camera.wall_from_pixel(x + w / 2.0, y + h / 2.0)
    if centre is None:
        return None
    wall = centre[0]
    hits = [camera.wall_from_pixel(px, py) for px, py in
            ((x, y), (x + w, y), (x, y + h), (x + w, y + h))]
    pts = [(a, b) for hit in hits if hit is not None and hit[0] == wall for _, a, b in [hit]]
    if len(pts) < 2:
        return None
    along_max = camera.width if wall == "back" else camera.length
    a0 = max(0.0, min(p[0] for p in pts))
    a1 = min(along_max, max(p[0] for p in pts))
    y0 = max(0.0, min(p[1] for p in pts))
    y1 = min(camera.height, max(p[1] for p in pts))
    if kind == "door":
        y0 = 0.0          # doors stand on the floor whatever the box says
    if kind == "window" and wall in ("left", "right") and image_w:
        cut = (wall == "left" and x <= FRAME_EDGE_PX) or (wall == "right" and x + w >= float(image_w) - FRAME_EDGE_PX)
        if cut:
            a1 = along_max
    if a1 - a0 < 0.2 or y1 - y0 < 0.2:
        return None
    return {"type": kind, "wall": wall, "x": round(a0, 3), "y": round(y0, 3),
            "w": round(a1 - a0, 3), "h": round(y1 - y0, 3)}


def aruco_cross_check(meta: dict, camera: RoomCamera) -> dict:
    """Compare the marker's measured size on the floor with its printed size."""
    corners = meta.get("marker_corners")
    size_cm = float(meta.get("marker_size_cm") or 0)
    if not corners or size_cm <= 0:
        return {"used": False, "scale_mismatch_pct": None}
    pts = [camera.floor_from_pixel(u, v) for u, v in corners]
    if any(p is None for p in pts):
        return {"used": False, "scale_mismatch_pct": None}
    sides = [math.dist(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    measured = float(np.mean(sides))
    if measured <= 0:
        return {"used": False, "scale_mismatch_pct": None}
    mismatch = (measured / (size_cm / 100.0) - 1.0) * 100.0
    return {"used": True, "scale_mismatch_pct": round(mismatch, 1)}


# ── Existing objects ────────────────────────────────────────────────────────

#: The photo cuts an object off at its bottom edge: its real front edge is
#: somewhere toward the camera, so the footprint is pushed out this far.
FRAME_EDGE_EXTRA_M: Final[float] = 0.30
#: Footprints narrower than this are noise, not furniture.
MIN_OBJECT_WIDTH_M: Final[float] = 0.10
#: Pixel codes of the saved object map that are cut out of wall textures.
OBJECT_TEXTURE_PAD_PX: Final[int] = 5


def _object_footprint(camera: RoomCamera, row: float, x0_px: float, x1_px: float,
                      depth_m: float, extra_front_m: float = 0.0) -> dict[str, float] | None:
    """Floor rectangle of an object whose front-bottom edge is at image row `row`."""
    dv = row - camera.vpy
    if dv <= 1e-6:
        return None
    d = camera.fy * camera.cy / dv
    z_front = camera.cz - d + extra_front_m
    if z_front <= 0.02:
        return None
    z_front = min(z_front, camera.length)
    xa = camera.cx + (x0_px - camera.vpx) * d / camera.f
    xb = camera.cx + (x1_px - camera.vpx) * d / camera.f
    x0, x1 = max(0.0, min(xa, xb)), min(camera.width, max(xa, xb))
    if x1 - x0 < MIN_OBJECT_WIDTH_M:
        return None
    z_back = max(0.0, z_front - depth_m)
    return {"x0": x0, "x1": x1, "z0": z_back, "z1": z_front, "d": d,
            "depth_clipped": z_front - depth_m < 0.0}


def place_objects(objects: list[dict], camera: RoomCamera) -> list[dict]:
    """Saved image-space objects -> room-space objects (metres) for the viewer and the layout."""
    room_h = float(camera.height)
    out: list[dict] = []
    foot: dict[str, dict[str, float]] = {}
    pending: list[tuple[dict, dict]] = []

    def base(o: dict) -> dict:
        label = str(o.get("label", "object"))
        category = str(o.get("category", ""))
        return {
            "id": str(o.get("id", f"O{len(out) + 1}")), "label": label, "category": category,
            "kind": str(o.get("kind", ro.KIND_UNCERTAIN)),
            "confidence": float(o.get("confidence", 0.0)), "sources": list(o.get("sources") or []),
            "box": dict(o.get("box") or {}), "reasons": list(o.get("reasons") or []),
            "reliability": o.get("reliability", "ok"),
            "blocks": False, "estimated": True,
            "x": None, "z": None, "width_m": None, "depth_m": None, "height_m": None,
            "clearance_m": None, "position_source": None, "size_source": None,
        }

    for o in objects or []:
        res = base(o)
        out.append(res)
        if res["kind"] in (ro.KIND_PICTURE, ro.KIND_ELEVATED):
            continue
        contact = o.get("floor_contact") or {}
        status = contact.get("status")
        box = res["box"]
        if status in ("seen", "frame_edge") and box.get("w") and contact.get("row") is not None:
            depth = ro.DEPTH_PRIOR_M.get(res["label"], ro.DEFAULT_DEPTH_M.get(res["category"], 0.5))
            row = float(contact["row"]) + (1.0 if status == "seen" else 0.0)
            fp = _object_footprint(camera, row, box["x"], box["x"] + box["w"], depth,
                                   FRAME_EDGE_EXTRA_M if status == "frame_edge" else 0.0)
            if fp is None:
                res["reasons"].append(
                    "Its floor position could not be worked out in this room (it lands at or behind "
                    "the far wall), so it is not treated as an obstacle.")
                continue
            foot[res["id"]] = fp
            pending.append((res, {"o": o, "fp": fp, "depth": depth, "mode": status}))
        elif status == "occluded":
            pending.append((res, {"o": o, "fp": None, "depth": None, "mode": "occluded"}))

    def finish(res: dict, fp: dict, depth_source: str, position_source: str, d_for_height: float,
               height_prior: float) -> None:
        box = res["box"]
        top = None
        if box.get("h") is not None and res["kind"] in (ro.KIND_PHYSICAL, ro.KIND_UNCERTAIN):
            top = camera.cy - (box["y"] - camera.vpy) * d_for_height / camera.fy
        if top is not None and 0.15 <= top:
            height, height_source = min(top, room_h), "photo"
        else:
            height, height_source = min(height_prior, room_h), "assumed"
        clearance = ro.CLEARANCE_M.get(res["category"], ro.DEFAULT_CLEARANCE_M)
        res.update({
            "x": round(fp["x0"], 3), "z": round(fp["z0"], 3),
            "width_m": round(fp["x1"] - fp["x0"], 3), "depth_m": round(fp["z1"] - fp["z0"], 3),
            "height_m": round(float(height), 3), "clearance_m": clearance,
            "position_source": position_source,
            "size_source": {"width": "photo", "depth": depth_source, "height": height_source},
            "blocks": res["kind"] == ro.KIND_PHYSICAL,
        })

    for res, info in pending:
        if info["mode"] == "occluded":
            continue
        fp = info["fp"]
        depth_source = "assumed_clipped_by_wall" if fp["depth_clipped"] else "assumed"
        position = "photo_front_edge" if info["mode"] == "seen" else "photo_cut_off_estimate"
        prior_h = ro.DEFAULT_HEIGHT_M.get(res["category"], 0.8)
        finish(res, fp, depth_source, position, fp["d"], prior_h)
    # An object whose base is hidden behind another stands somewhere within
    # that one's depth range; it takes the hider's floor band, marked estimated.
    for res, info in pending:
        if info["mode"] != "occluded":
            continue
        hider = (info["o"].get("floor_contact") or {}).get("occluded_by")
        hfp = foot.get(hider) if hider else None
        box = res["box"]
        if hfp is None or not box.get("w"):
            res["reasons"].append(
                "Its base is hidden and the object in front of it has no floor position, so it is "
                "not treated as an obstacle.")
            continue
        d = hfp["d"]
        xa = camera.cx + (box["x"] - camera.vpx) * d / camera.f
        xb = camera.cx + (box["x"] + box["w"] - camera.vpx) * d / camera.f
        x0, x1 = max(0.0, min(xa, xb)), min(camera.width, max(xa, xb))
        if x1 - x0 < MIN_OBJECT_WIDTH_M:
            continue
        depth = ro.DEPTH_PRIOR_M.get(res["label"], ro.DEFAULT_DEPTH_M.get(res["category"], 0.5))
        z1 = min(hfp["z1"], hfp["z0"] + depth)
        fp = {"x0": x0, "x1": x1, "z0": hfp["z0"], "z1": max(z1, hfp["z0"] + 0.1), "d": d, "depth_clipped": False}
        finish(res, fp, "assumed", "estimated_from_object_in_front", d,
               ro.DEFAULT_HEIGHT_M.get(res["category"], 0.8))
    return out


def obstacle_grid(objects: list[dict], camera: RoomCamera) -> np.ndarray:
    """Floor cells an existing object (plus its walking clearance) occupies."""
    cols = max(1, int(round(camera.width / CELL_M)))
    rows = max(1, int(round(camera.length / CELL_M)))
    grid = np.zeros((rows, cols), dtype=bool)
    for o in objects:
        if not o.get("blocks") or o.get("x") is None:
            continue
        c = float(o.get("clearance_m") or 0.0)
        x0, x1 = o["x"] - c, o["x"] + o["width_m"] + c
        z0, z1 = o["z"] - c, o["z"] + o["depth_m"] + c
        grid[max(0, int(math.floor(z0 / CELL_M))):min(rows, int(math.ceil(z1 / CELL_M))),
             max(0, int(math.floor(x0 / CELL_M))):min(cols, int(math.ceil(x1 / CELL_M)))] = True
    return grid


def object_warnings(objects: list[dict], quality: dict | None) -> list[str]:
    """Plain-language caveats about the existing objects in this reconstruction."""
    out: list[str] = []
    if quality and quality.get("status") in ("low", "too_small") and quality.get("message"):
        out.append(quality["message"])
    solid = [o for o in objects if o["blocks"]]
    unsure = [o for o in objects if o["kind"] == ro.KIND_UNCERTAIN]
    unplaced = [o for o in objects if o["kind"] == ro.KIND_PHYSICAL and not o["blocks"]]
    if solid:
        names = ", ".join(sorted({o["label"] for o in solid}))
        out.append(
            f"Existing furniture found ({names}). Its position and width come from the photo; how far "
            "back it goes is assumed, so new furniture is kept clear of it with some margin.")
    if unsure:
        names = ", ".join(sorted({o["label"] for o in unsure}))
        out.append(
            f"{len(unsure)} possible object(s) could not be confirmed ({names}). They are outlined for "
            "you to check and are not treated as obstacles.")
    if unplaced:
        out.append("An object was found but its floor position could not be worked out; it is not "
                   "treated as an obstacle.")
    return out


# ── Results ─────────────────────────────────────────────────────────────────

@dataclass
class CornerSuggestion:
    corners: list[list[float]]
    vanishing_point: list[float]
    image_url: str
    image_size: list[int]
    #: camera_model | wall_detection | floor_detection | default
    corner_source: str = "default"
    corner_confidence: float = 0.0
    #: Empty zones the scan found, in analysed-image pixels.
    zones: list[dict] = field(default_factory=list)
    detections: dict[str, int] = field(default_factory=dict)
    pose_status: str | None = None
    #: True when no candidate agreed with the visible floor: the corners are only
    #: a draft to drag onto the real wall, and the room should not be built as is.
    needs_review: bool = False
    #: Plain-language reasons, shown to the shopper when `needs_review`.
    review_reasons: list[str] = field(default_factory=list)
    #: "exif" (read from the photo), "default" (assumed) or None (not recorded).
    lens_source: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "corners": self.corners,
            "vanishing_point": self.vanishing_point,
            "image_url": self.image_url,
            "image_size": self.image_size,
            "corner_source": self.corner_source,
            "corner_confidence": self.corner_confidence,
            "zones": self.zones,
            "detections": self.detections,
            "pose_status": self.pose_status,
            "needs_review": self.needs_review,
            "review_reasons": self.review_reasons,
            "lens_source": self.lens_source,
        }


@dataclass
class Room3DResult:
    dimensions_m: dict[str, float]
    textures: dict[str, Any]
    openings: list[dict] = field(default_factory=list)
    zones: list[dict] = field(default_factory=list)
    aruco_check: dict[str, Any] = field(default_factory=dict)
    camera: dict[str, float] = field(default_factory=dict)
    vanishing_point: list[float] = field(default_factory=list)
    coverage: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    #: How trustworthy this reconstruction's geometry is, and what it did about it
    #: (see `Room3DService.build`). Empty for results made without a check.
    geometry: dict[str, Any] = field(default_factory=dict)
    #: Existing objects in room coordinates (see `place_objects`); empty for scans
    #: made before objects were kept, or when nothing was found.
    objects: list[dict] = field(default_factory=list)
    #: `assess_image_quality` of the analysed photo, or None for an older scan.
    image_quality: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "geometry": self.geometry,
            "objects": self.objects,
            "image_quality": self.image_quality,
            "dimensions_m": self.dimensions_m,
            "textures": self.textures,
            "openings": self.openings,
            "zones": self.zones,
            "aruco_check": self.aruco_check,
            "camera": self.camera,
            "vanishing_point": self.vanishing_point,
            "coverage": self.coverage,
            "coordinate_system": dict(COORDINATE_SYSTEM),
            "warnings": self.warnings,
        }


# ── Candidate checks ────────────────────────────────────────────────────────

def geometry_blockers(assessment: PoseAssessment | None) -> list[tuple[str, str]]:
    """(rule, plain-language reason) for every finding that makes a candidate wall untrustworthy."""
    if assessment is None:
        return []
    r = assessment.rules
    out: list[tuple[str, str]] = []
    if r["R1"].status == POSE_REVIEW:
        share = r["R1"].value["primary_share_of_floor"]
        out.append(("R1", f"{share:.0%} of the floor the photo shows lies inside the suggested far wall, "
                          "so it covers more than the wall."))
    if r["R2"].status == POSE_REVIEW:
        pct = r["R2"].value["difference_pct_of_height"]
        out.append(("R2", f"the suggested wall's base is {pct:.0f}% of the photo's height below where "
                          "the floor starts."))
    if r["R3"].status in (POSE_REVIEW, POSE_WARN):
        out.append(("R3", "the suggestion had to be cut to fit inside the photo, so it is a guess, "
                          "not a wall the photo shows."))
    if r["R6"].status == POSE_REVIEW:
        out.append(("R6", "these corners put the camera outside the room's side walls (an angled or "
                          "corner photo)."))
    return out


def draft_quad(meta: dict, image_size: tuple[int, int],
               free_mask: np.ndarray | None = None) -> list[tuple[float, float]]:
    """A modest starting rectangle for the shopper to drag, when nothing better is known."""
    iw, ih = image_size
    floor = meta.get("floor") or None
    rows = [v for v in (floor_line_from_mask(free_mask), float(floor["y"]) if floor else None)
            if v is not None]
    seen = min(rows) if rows else None
    y_bottom = min(max(seen if seen is not None else ih * 0.62, ih * 0.35), ih * 0.9)
    y_top = max(y_bottom - ih * 0.40, ih * 0.04)
    return [(iw * 0.25, y_top), (iw * 0.75, y_top), (iw * 0.75, y_bottom), (iw * 0.25, y_bottom)]


# ── Service ─────────────────────────────────────────────────────────────────

class Room3DService:
    """Builds the textured 3D room for one scanned photo."""

    def __init__(self, upload_dir: str | Path, processed_dir: str | Path) -> None:
        self._upload_dir = Path(upload_dir)
        self._processed_dir = Path(processed_dir)
        self._processed_dir.mkdir(parents=True, exist_ok=True)

    # ── Public API ────────────────────────────────────────────────────────

    def suggest_corners(
        self,
        upload_id: str,
        width_m: float | None = None,
        height_m: float | None = None,
        length_m: float | None = None,
    ) -> CornerSuggestion:
        """Pre-filled back-wall corners for the corner picker."""
        original = self._original_path(upload_id)
        image = self._load_analysed(original)
        ih, iw = image.shape[:2]
        size = (iw, ih)
        meta = self._load_meta(upload_id)
        # Length defaults to width: a square room is the least-surprising
        # guess when only two sides were given.
        room_m = ((width_m, length_m or width_m, height_m)
                  if width_m and height_m else None)
        free_mask = self._load_free_mask(upload_id, size)

        def make(corners, vp, source, confidence, assessment=None, reasons=(), needs_review=False):
            return CornerSuggestion(
                corners=[[round(x, 1), round(y, 1)] for x, y in corners],
                vanishing_point=[round(vp[0], 1), round(vp[1], 1)],
                image_url=f"/uploads/{original.name}",
                image_size=[iw, ih],
                corner_source=source,
                corner_confidence=confidence,
                zones=list(meta.get("zones") or []),
                detections={k: len(meta.get(k) or []) for k in ("walls", "doors", "windows")},
                pose_status=assessment.status if assessment is not None else None,
                needs_review=needs_review,
                review_reasons=[msg for _, msg in reasons],
                lens_source=meta.get("lens_source"),
            )

        found = detect_back_wall(image, (width_m, length_m or width_m, height_m)
                                 if width_m and height_m else None)
        if found is not None:
            assessment = self._assess(found.corners, found.vanishing_point, "image_lines", "lines",
                                      meta, free_mask, size, room_m, top_edge_measured="top" in found.evidence)
            reasons = geometry_blockers(assessment)
            if not reasons:
                return make(found.corners, found.vanishing_point, "image_lines",
                            max(found.confidence, CORNER_CONFIDENCE["image_lines"]), assessment)
            logger.info("Back wall from lines rejected for %s: %s", upload_id, [r for r, _ in reasons])

        corners, model_vp = suggest_quad(meta, size, room_m, free_mask)
        quad = np.asarray(corners, dtype=float)
        vp = model_vp or default_vanishing_point(quad, None)
        if room_m is not None and model_vp is None:
            px_per_m = (quad[1][0] - quad[0][0]) / width_m
            bottom = quad[2][1]
            vp = (vp[0], max(bottom - EYE_HEIGHT_M * px_per_m, quad[0][1] + 1.0))
        source = corner_source(meta, size, model_vp, free_mask)
        assessment = self._assess(corners, vp, source,
                                  meta.get("horizon_source") if source == "camera_model" else None,
                                  meta, free_mask, size, room_m)
        reasons = geometry_blockers(assessment)
        if reasons:
            logger.info("Suggested wall rejected for %s (%s): %s", upload_id, source, [r for r, _ in reasons])
            draft = draft_quad(meta, size, free_mask)
            return make(draft, default_vanishing_point(np.asarray(draft, dtype=float), None), "default",
                        CORNER_CONFIDENCE["default"], assessment, reasons, needs_review=True)
        return make(corners, vp, source, CORNER_CONFIDENCE[source], assessment)

    def _assess(self, quad, vp, source, vp_source, meta, free_mask, size, room_m, top_edge_measured=None):
        """`assess_pose` against the scan's own floor evidence, or None if it cannot run."""
        if room_m is None:
            return None
        floor_top = floor_line_from_mask(free_mask)
        try:
            return assess_pose(
                quad, room_m, size, quad_source=source, top_edge_measured=top_edge_measured,
                vanishing_point=vp, vp_source=vp_source,
                hfov_deg=meta.get("hfov_deg"), lens_source=meta.get("lens_source"),
                floor_mask=free_mask, floor_top_row=floor_top,
                floor_top_estimator="percentile" if floor_top is not None else None)
        except ValueError as exc:
            logger.warning("Pose assessment skipped: %s", exc)
            return None

    def build(
        self,
        upload_id: str,
        width_m: float,
        length_m: float,
        height_m: float,
        back_wall_corners: Sequence[Sequence[float]],
        vanishing_point: Sequence[float] | None = None,
        corner_source: str | None = None,
    ) -> Room3DResult:
        """Build the textured room from the corners and sizes given, exactly as given."""
        validate_dimensions(width_m, length_m, height_m)
        original = self._original_path(upload_id)
        image = self._load_analysed(original)
        ih, iw = image.shape[:2]
        quad = validate_corners(back_wall_corners, (iw, ih))
        meta = self._load_meta(upload_id)

        if vanishing_point is not None:
            vp = np.asarray(vanishing_point, dtype=float).reshape(-1)
            if vp.shape != (2,) or not np.isfinite(vp).all():
                raise InvalidCornersError("The vanishing point must be one [x, y] point.")
            vanishing_point = (float(vp[0]), float(vp[1]))
        else:
            vanishing_point = default_vanishing_point(quad, meta.get("horizon_row"))

        camera = solve_camera(
            quad, (width_m, length_m, height_m), (iw, ih),
            vanishing_point=vanishing_point,
            hfov_deg=float(meta.get("hfov_deg") or lens_hfov_deg(None, (ih, iw))[0]),
        )

        free_mask = None
        try:
            free_mask = self._load_free_mask(upload_id, (iw, ih))
        except Exception as exc:
            logger.warning("3D room: free-floor mask unreadable (non-fatal): %s", exc)
        vp_source = ("user" if corner_source == "user" else "lines" if corner_source == "image_lines"
                     else meta.get("horizon_source") if corner_source == "camera_model" else None)
        assessment = self._assess(quad, vanishing_point, corner_source, vp_source, meta, free_mask,
                                  (iw, ih), (width_m, length_m, height_m))
        blockers = geometry_blockers(assessment)
        wall_from_photo = not blockers or corner_source == "user"

        object_codes = None
        try:
            object_codes = self._load_object_codes(upload_id, (iw, ih))
        except Exception as exc:
            logger.warning("3D room: object map unreadable (non-fatal): %s", exc)

        try:
            textures, coverage, surfaces = self._write_textures(
                upload_id, image, camera, free_mask=free_mask, wall_from_photo=wall_from_photo,
                object_codes=object_codes)
        except Exception as exc:
            # Without textures there is no room to show; say so plainly
            # rather than return a half-built room. The scan itself is intact.
            logger.exception("3D room %s: texture generation failed", upload_id)
            raise ImageProcessingError(
                "Could not build the room's textures from this photo. "
                "Try adjusting the corners, or rescan.",
                details={"reason": type(exc).__name__},
            )

        openings: list[dict] = []
        zones: list[dict] = []
        objects: list[dict] = []
        aruco = {"used": False, "scale_mismatch_pct": None}
        try:
            objects = place_objects(meta.get("objects") or [], camera)
        except Exception as exc:
            logger.warning("3D room: existing objects failed (non-fatal): %s", exc)
        try:
            openings = openings_from_boxes(meta, camera)
            if free_mask is not None:
                # What an existing object (and the walking space around it) occupies is
                # not available floor, seen or assumed.
                taken = obstacle_grid(objects, camera)
                zones = zones_from_grid(
                    floor_free_grid(free_mask, camera) & ~taken, camera, openings,
                    assumed=below_frame_grid(camera, (iw, ih)) & ~taken,
                )
            aruco = aruco_cross_check(meta, camera)
        except Exception as exc:
            logger.warning("3D room: zones/openings failed (non-fatal): %s", exc)

        logger.info(
            "3D room %s: %.2f x %.2f x %.2f m, camera at x=%.2f y=%.2f z=%.2f, "
            "%d zones, %d openings, aruco=%s, geometry=%s",
            upload_id, width_m, length_m, height_m, camera.cx, camera.cy, camera.cz,
            len(zones), len(openings), aruco, assessment.status if assessment else None,
        )

        # The camera is reported where the corners put it; it is never moved
        # into the room, and the sizes are never changed to make it fit.
        allowed = max(R4_MIN_EXCESS_M, R4_EXCESS_FRAC * length_m)
        beyond = max(0.0, float(camera.cz) - float(length_m))
        inside = 0.0 <= camera.cx <= width_m and beyond <= allowed
        lens_source = meta.get("lens_source")
        warnings = room_warnings(coverage, zones, aruco, free_mask_found=bool(zones) or self._has_free_mask(upload_id))
        warnings += [f"Check the far wall: {msg}" for _, msg in blockers]
        quality = meta.get("image_quality") if isinstance(meta.get("image_quality"), dict) else None
        warnings += object_warnings(objects, quality)
        if not wall_from_photo:
            warnings.append(
                "The far wall is shown as a plain colour: its corners do not match a wall the photo "
                "shows. Drag the dots onto the real wall and rebuild.")
        if not inside:
            warnings.append(
                f"With these corners the camera would stand {beyond:.1f} m beyond the front wall of "
                "the room you described (or outside its side walls). Your sizes were kept; check the "
                "room length and the far-wall corners.")
        if lens_source != "exif":
            warnings.append(
                "The photo has no lens data, so a typical phone lens was assumed; distances toward "
                "the camera are approximate.")
        if corner_source == "default":
            warnings.append(
                "The far-wall corners are the unadjusted starting guess, not a detected wall; drag them "
                "onto the real wall for a reliable room.")
        geometry = {
            "status": assessment.status if assessment is not None else "not_assessed",
            "measured_rules": list(assessment.measured_rules) if assessment is not None else [],
            "unavailable_count": assessment.unavailable_count if assessment is not None else None,
            "blockers": [rule for rule, _ in blockers],
            "corner_source": corner_source,
            "back_wall_texture": "photo" if wall_from_photo else "fallback",
            "surfaces": surfaces,
            "lens_source": lens_source,
            "lens_is_assumed": lens_source != "exif",
            "camera_inside_room": bool(inside),
            "camera_beyond_front_wall_m": round(beyond, 3),
            "dimensions_source": "user",
            "objects": {
                "recorded": "objects" in meta,
                "physical": sum(1 for o in objects if o["kind"] == ro.KIND_PHYSICAL),
                "blocking": sum(1 for o in objects if o["blocks"]),
                "uncertain": sum(1 for o in objects if o["kind"] == ro.KIND_UNCERTAIN),
                "wall_pictures": sum(1 for o in objects if o["kind"] == ro.KIND_PICTURE),
                "removed_from_walls": bool(object_codes is not None and np.isin(
                    object_codes, ro.TEXTURE_EXCLUDED_CODES).any()),
            },
        }
        return Room3DResult(
            dimensions_m={"width": round(width_m, 3), "length": round(length_m, 3),
                          "height": round(height_m, 3)},
            textures=textures,
            openings=openings,
            zones=zones,
            aruco_check=aruco,
            # Position, plus the lens (px) and photo size, so the frontend can
            # project room points onto the photo exactly as the textures were.
            camera={"x": round(camera.cx, 3), "y": round(camera.cy, 3), "z": round(camera.cz, 3),
                    "f": round(camera.f, 3), "fy": round(camera.fy, 3),
                    "image_w": float(iw), "image_h": float(ih)},
            vanishing_point=[round(camera.vpx, 1), round(camera.vpy, 1)],
            coverage=coverage,
            warnings=warnings,
            geometry=geometry,
            objects=objects,
            image_quality=quality,
        )

    def _has_free_mask(self, upload_id: str) -> bool:
        return (self._processed_dir / f"{upload_id}_free.png").is_file()

    # ── Internals ─────────────────────────────────────────────────────────

    def _original_path(self, upload_id: str) -> Path:
        if not isinstance(upload_id, str) or not _UPLOAD_ID.match(upload_id):
            raise UploadNotFoundError("Unknown upload id.", details={"upload_id": upload_id})
        matches = sorted(self._upload_dir.glob(f"{upload_id}_original.*"))
        if not matches:
            raise UploadNotFoundError("That scan no longer exists — upload the photo again.",
                                      details={"upload_id": upload_id})
        return matches[0]

    @staticmethod
    def _load_analysed(path: Path) -> np.ndarray:
        """The photo exactly as the pipeline analysed it: decoded, capped at 1280 px."""
        image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise UploadNotFoundError("The uploaded photo could not be read.")
        h, w = image.shape[:2]
        if w > ANALYSED_MAX_WIDTH:
            scale = ANALYSED_MAX_WIDTH / w
            image = cv2.resize(image, (ANALYSED_MAX_WIDTH, int(h * scale)), interpolation=cv2.INTER_AREA)
        return image

    def _load_meta(self, upload_id: str) -> dict:
        path = self._processed_dir / f"{upload_id}_scan.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _load_object_codes(self, upload_id: str, size: tuple[int, int]) -> np.ndarray | None:
        """Per-pixel object kind map saved with the scan, or None for scans without one."""
        path = self._processed_dir / f"{upload_id}_objects.png"
        if not path.exists():
            return None
        codes = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if codes is None:
            return None
        if (codes.shape[1], codes.shape[0]) != size:
            codes = cv2.resize(codes, size, interpolation=cv2.INTER_NEAREST)
        return codes

    def _load_free_mask(self, upload_id: str, size: tuple[int, int]) -> np.ndarray | None:
        path = self._processed_dir / f"{upload_id}_free.png"
        if not path.exists():
            return None
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if mask is None:
            return None
        if (mask.shape[1], mask.shape[0]) != size:
            mask = cv2.resize(mask, size, interpolation=cv2.INTER_NEAREST)
        return mask

    def _write_textures(
        self, upload_id: str, image: np.ndarray, camera: RoomCamera, *,
        free_mask: np.ndarray | None = None, wall_from_photo: bool = True,
        object_codes: np.ndarray | None = None,
    ) -> tuple[dict[str, Any], dict[str, float], dict[str, str]]:
        """Write the five textures; returns (urls, coverage, how each was made)."""
        floor_only = free_mask > 127 if free_mask is not None and free_mask.shape == image.shape[:2] else None
        not_floor = None
        if floor_only is not None:
            near_floor = cv2.dilate(floor_only.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            not_floor = ~near_floor
        if object_codes is not None and object_codes.shape == image.shape[:2]:
            cut = np.isin(object_codes, ro.TEXTURE_EXCLUDED_CODES).astype(np.uint8)
            cut = cv2.dilate(cut, np.ones((OBJECT_TEXTURE_PAD_PX, OBJECT_TEXTURE_PAD_PX), np.uint8)) > 0
            keep = ~cut
            not_floor = keep if not_floor is None else (not_floor & keep)
        visible = {"floor": floor_only, "back": not_floor, "left": not_floor,
                   "right": not_floor, "ceiling": not_floor}
        warped = {s: warp_surface(image, camera, s, visible[s]) for s in SURFACES}

        trusted = ("back", "left", "right") if wall_from_photo else ("left", "right")
        wall_pixels = [warped[s][0][warped[s][1]] for s in trusted]
        wall_pixels = [p for p in wall_pixels if len(p)]
        fallback = (np.median(np.concatenate(wall_pixels), axis=0)
                    if wall_pixels else np.array([200, 210, 216]))
        # The floor's plain colour is the floor's own, when the photo shows any.
        floor_colour = np.array(NEUTRAL_FLOOR_BGR, dtype=float)
        if floor_only is not None and int(floor_only.sum()) >= MIN_FLOOR_COLOUR_PX:
            floor_colour = np.median(image[floor_only], axis=0)

        textures: dict[str, Any] = {}
        coverage: dict[str, float] = {}
        surfaces: dict[str, str] = {}
        version = time.time_ns()
        for surface, (texture, valid) in warped.items():
            coverage[surface] = round(float(valid.mean()), 3)
            flat = floor_colour if surface == "floor" else fallback
            from_photo = coverage[surface] >= MIN_OWN_COVERAGE and not (surface == "back" and not wall_from_photo)
            if from_photo:
                fill_unseen(texture, valid, surface, flat)
            else:
                texture[:] = np.clip(np.rint(flat), 0, 255).astype(np.uint8)
            surfaces[surface] = "photo" if from_photo else "fallback"
            name = f"{upload_id}_{_TEXTURE_SUFFIX[surface]}.jpg"
            cv2.imwrite(str(self._processed_dir / name), texture, [cv2.IMWRITE_JPEG_QUALITY, 88])
            textures[surface] = f"/processed/{name}?v={version}"
        textures["fallback_wall_color"] = bgr_to_hex(fallback)
        return textures, coverage, surfaces


MIN_OWN_COVERAGE: Final[float] = LOW_COVERAGE
#: Floor colour when the photo shows no free floor to sample: a neutral grey,
#: not the wall's colour (a white floor would look like a missing one).
NEUTRAL_FLOOR_BGR: Final[tuple[int, int, int]] = (170, 170, 170)
#: Fewer free-floor pixels than this are too few to name the floor's colour.
MIN_FLOOR_COLOUR_PX: Final[int] = 500
#: Width of the blend between seen and filled texels, as a share of the
#: texture's shorter side, so the photo does not end at a hard edge.
FEATHER_FRAC: Final[float] = 0.06
#: A texel this far (any channel, 0-255) from its surface's median colour is
#: an object on the surface, not the surface, and is left out of the fill.
FILL_COLOUR_TOL: Final[float] = 28.0


def fill_unseen(texture: np.ndarray, valid: np.ndarray, surface: str,
                fallback: np.ndarray) -> None:
    """Fill the texels the photo does not show, in place, without inventing content."""
    if valid.all():
        return
    seen = valid
    fill = np.empty_like(texture, dtype=np.float32)
    flat = np.asarray(fallback, dtype=np.float32)
    if valid.mean() < MIN_OWN_COVERAGE:
        fill[:] = flat
    else:
        overall = np.median(texture[valid], axis=0).astype(np.float32)
        # Only texels near the surface's typical colour feed the profile, so
        # a window, picture or rug never tints the fill beside it.
        typical = valid & (np.abs(texture.astype(np.float32) - overall).max(axis=2) <= FILL_COLOUR_TOL)
        if surface in ("floor", "ceiling"):
            fill[:] = np.median(texture[typical], axis=0) if typical.any() else overall
        else:
            # Walls: profile per row (height), so baseboards and shading carry on.
            n = texture.shape[0]
            profile = np.tile(overall, (n, 1))
            known = np.zeros(n, dtype=bool)
            for i in range(n):
                seen_line = valid[i, :]
                plain = typical[i, :]
                # A line mostly covered by an object (a window's rows) is not
                # evidence of the wall's colour there; its neighbours are.
                if plain.sum() >= 3 and plain.sum() >= 0.5 * seen_line.sum():
                    profile[i] = np.median(texture[i, :][plain], axis=0)
                    known[i] = True
            # Lines without evidence: nearest known profile entry.
            if known.any() and not known.all():
                idx = np.where(known)[0]
                nearest = idx[np.abs(np.arange(n)[:, None] - idx[None, :]).argmin(axis=1)]
                profile = profile[nearest]
            if n >= 5:
                profile = cv2.GaussianBlur(profile.reshape(n, 1, 3), (1, 0), sigmaX=0, sigmaY=2).reshape(n, 3)
            fill[:] = profile[:, None, :]
    # Feather: weight of the photo rises from 0 at the unseen edge to 1 a
    # little way inside the seen region.
    feather = max(2.0, FEATHER_FRAC * min(texture.shape[:2]))
    dist = cv2.distanceTransform(seen.astype(np.uint8), cv2.DIST_L2, 3)
    w = np.clip(dist / feather, 0.0, 1.0)[..., None]
    out = texture.astype(np.float32) * w + fill * (1.0 - w)
    texture[:] = np.clip(out, 0, 255).astype(np.uint8)


def room_warnings(coverage: dict[str, float], zones: list[dict], aruco: dict,
                  free_mask_found: bool = True) -> list[str]:
    """Plain-language caveats for what this particular reconstruction guessed."""
    out = ["Approximate reconstruction from one photo: hidden walls and floor are "
           "estimated, and sizes depend on the corners and room size you gave."]
    names = {"back": "far wall", "left": "left wall", "right": "right wall",
             "floor": "floor", "ceiling": "ceiling"}
    missing = [names[s] for s in SURFACES if coverage.get(s, 0.0) < LOW_COVERAGE]
    if missing:
        out.append("Not visible in the photo, shown as a plain colour: " + ", ".join(missing) + ".")
    if not free_mask_found:
        out.append("No floor analysis was saved for this scan, so no empty spaces were "
                   "found. Draw them in the zone editor.")
    elif not zones:
        out.append("No empty floor space large enough for furniture was found. "
                   "You can draw a space yourself.")
    if any(z.get("source") == "assumed" for z in zones):
        out.append("Spaces marked 'assumed' are floor below the photo's edge, not seen in it.")
    mismatch = aruco.get("scale_mismatch_pct") if aruco else None
    if mismatch is not None and abs(mismatch) >= ARUCO_WARN_PCT:
        out.append(f"The printed marker measures {mismatch:+.0f}% off its real size with these "
                   "corners and dimensions. Check the room size and the far-wall corners. "
                   "Your dimensions were kept.")
    return out


def corner_source(meta: dict, image_size: tuple[int, int],
                  model_vp: tuple[float, float] | None,
                  free_mask: np.ndarray | None) -> str:
    """Which evidence `suggest_quad` used, mirroring its order of preference."""
    if model_vp is not None:
        return "camera_model"
    iw, _ = image_size
    central = [b for b in meta.get("walls") or []
               if iw * 0.3 <= b.get("w", 0) <= iw * 0.9
               and abs(b["x"] + b["w"] / 2 - iw / 2) <= iw * 0.12]
    if central:
        return "wall_detection"
    if meta.get("floor") or floor_line_from_mask(free_mask) is not None:
        return "floor_detection"
    return "default"


def floor_line_from_mask(free_mask: np.ndarray | None) -> float | None:
    """Row where the visible floor ends in the middle of the photo, or None."""
    if free_mask is None or free_mask.size == 0:
        return None
    h, w = free_mask.shape[:2]
    band = free_mask[:, int(w * 0.15):int(w * 0.85)] > 127
    has_floor = band.any(axis=0)
    if has_floor.mean() < 0.25:
        return None
    first = band.argmax(axis=0)[has_floor]
    return float(np.percentile(first, 20))


def suggest_quad(
    meta: dict,
    image_size: tuple[int, int],
    room_m: tuple[float, float, float] | None = None,
    free_mask: np.ndarray | None = None,
) -> tuple[list[tuple[float, float]], tuple[float, float] | None]:
    """Back-wall corners (TL, TR, BR, BL) and vanishing point guessed from the scan."""
    iw, ih = image_size
    floor = meta.get("floor") or None
    walls = meta.get("walls") or []

    # The farthest floor the photo shows: whichever detector saw further.
    candidates = [v for v in (floor_line_from_mask(free_mask),
                              float(floor["y"]) if floor else None) if v is not None]
    seen_floor = min(candidates) if candidates else None

    horizon = meta.get("horizon_row")
    if horizon is not None:
        horizon = float(horizon)
        # A horizon below the floor the photo shows is a mis-measurement.
        upper_ok = horizon > ih * 0.12
        lower_ok = horizon < (seen_floor - ih * 0.02 if seen_floor is not None else ih * 0.8)
        if not (upper_ok and lower_ok):
            horizon = None

    hfov = float(meta.get("hfov_deg") or lens_hfov_deg(None, (ih, iw))[0])
    f = (iw / 2.0) / math.tan(math.radians(hfov) / 2.0)

    if room_m is not None and horizon is not None:
        width_m, length_m, height_m = room_m
        y_bottom = min(horizon + f * PHONE_HEIGHT_M / length_m, ih * 0.95)
        # The same scale whatever row the base ended up on after clamping.
        px_per_m = (y_bottom - horizon) / PHONE_HEIGHT_M
        half = width_m * px_per_m / 2.0
        cx = iw / 2.0
        x_left = max(cx - half, -CORNER_MARGIN_FRAC * iw * 0.95)
        x_right = min(cx + half, iw * (1 + CORNER_MARGIN_FRAC * 0.95))
        y_top = max(y_bottom - height_m * px_per_m, -CORNER_MARGIN_FRAC * ih * 0.95)
        return ([(x_left, y_top), (x_right, y_top), (x_right, y_bottom), (x_left, y_bottom)],
                (cx, horizon))

    # Fallback: image features.
    y_bottom = seen_floor if seen_floor is not None else ih * 0.62
    y_bottom = min(max(y_bottom, ih * 0.35), ih * 0.9)
    x_left, x_right = iw * 0.15, iw * 0.85
    y_top = max(ih * 0.06, y_bottom - ih * 0.45)
    central = [
        b for b in walls
        if iw * 0.3 <= b.get("w", 0) <= iw * 0.9
        and abs(b["x"] + b["w"] / 2 - iw / 2) <= iw * 0.12
    ]
    if central:
        best = min(central, key=lambda b: abs(b["x"] + b["w"] / 2 - iw / 2))
        x_left, x_right = float(best["x"]), float(best["x"] + best["w"])
        if best["y"] < y_bottom - ih * 0.15:
            y_top = max(float(best["y"]), ih * 0.04)
    x_left = min(max(x_left, iw * 0.04), iw * 0.45)
    x_right = max(min(x_right, iw * 0.96), iw * 0.55)
    if room_m is not None:
        width_m, _, height_m = room_m
        px_per_m = (x_right - x_left) / width_m
        y_top = max(y_bottom - height_m * px_per_m, -CORNER_MARGIN_FRAC * ih * 0.95)
    return [(x_left, y_top), (x_right, y_top), (x_right, y_bottom), (x_left, y_bottom)], None
