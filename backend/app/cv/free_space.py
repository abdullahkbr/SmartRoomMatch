"""Where on the floor a piece of furniture can actually stand."""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Any, Final

import cv2
import numpy as np

logger = logging.getLogger(__name__)

GRID_HALF_WIDTH_M: Final[float] = 4.0
GRID_NEAR_M: Final[float] = 0.5
GRID_FAR_M: Final[float] = 8.0

CELL_M: Final[float] = 0.05

#: A placement needs at least this much clear floor around it. Below it the
#: piece is wedged against something and will read as a mistake.
MIN_CLEARANCE_M: Final[float] = 0.25

#: Ignore free patches smaller than this — usually mask noise between objects.
MIN_ZONE_AREA_M2: Final[float] = 0.35

SAFETY_MARGIN_CELLS: Final[int] = 2

@dataclass
class FreeSpace:
    """A chosen spot on the floor, measured in metres."""

    #: Placement point in view-frame floor coordinates (X across, Z from camera).
    point_xz: tuple[float, float]
    #: The same point in image pixels.
    point_px: tuple[float, float]
    #: Metres to the nearest obstacle — the distance transform at the peak.
    clearance_m: float
    #: Largest free rectangle through the placement point, in metres.
    width_m: float
    depth_m: float
    #: Total free floor visible, in square metres.
    total_area_m2: float
    #: All visible floor, free or not, in square metres. 0 when no floor mask
    #: was supplied.
    floor_area_m2: float = 0.0
    #: Largest free rectangle anywhere on the floor, not only through the
    #: placement point. This is the biggest piece that could stand somewhere.
    max_width_m: float = 0.0
    max_depth_m: float = 0.0
    scale_source: str = "assumed"

    @property
    def area_m2(self) -> float:
        """Footprint available at the placement point."""
        return self.width_m * self.depth_m

    @property
    def occupied_area_m2(self) -> float:
        """Visible floor that is not free: furniture, doors, walkways."""
        return max(self.floor_area_m2 - self.total_area_m2, 0.0)

    @property
    def free_pct(self) -> float:
        if self.floor_area_m2 <= 0:
            return 0.0
        return min(self.total_area_m2 / self.floor_area_m2, 1.0) * 100.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "point_xz": [round(v, 3) for v in self.point_xz],
            "point_px": [round(v, 1) for v in self.point_px],
            "clearance_m": round(self.clearance_m, 3),
            "width_m": round(self.width_m, 3),
            "depth_m": round(self.depth_m, 3),
            "area_m2": round(self.area_m2, 3),
            "total_area_m2": round(self.total_area_m2, 2),
            "floor_area_m2": round(self.floor_area_m2, 2),
            "occupied_area_m2": round(self.occupied_area_m2, 2),
            "free_pct": round(self.free_pct, 1),
            "max_width_m": round(self.max_width_m, 2),
            "max_depth_m": round(self.max_depth_m, 2),
            "scale_source": self.scale_source,
        }


def _grid_axes() -> tuple[np.ndarray, np.ndarray]:
    xs = np.arange(-GRID_HALF_WIDTH_M, GRID_HALF_WIDTH_M + CELL_M / 2, CELL_M)
    zs = np.arange(GRID_NEAR_M, GRID_FAR_M + CELL_M / 2, CELL_M)
    return xs, zs


def build_occupancy_grid(
    free_mask: np.ndarray,
    pose: Any,
    image_shape: tuple[int, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Resample an image-space free mask into a top-down metric grid."""
    if free_mask is None or pose is None or getattr(pose, "floor_homography", None) is None:
        return None

    height, width = image_shape[:2]
    xs, zs = _grid_axes()
    grid_x, grid_z = np.meshgrid(xs, zs)
    points = np.column_stack([grid_x.ravel(), grid_z.ravel()])

    pixels = pose.view_to_pixels(points)
    if pixels is None:
        return None

    px = pixels[:, 0]
    py = pixels[:, 1]
    inside = (
        np.isfinite(px) & np.isfinite(py)
        & (px >= 0) & (px < width)
        & (py >= 0) & (py < height)
    )

    free = np.zeros(len(points), dtype=bool)
    if inside.any():
        cols = px[inside].astype(np.int32)
        rows = py[inside].astype(np.int32)
        free[inside] = free_mask[rows, cols] > 127

    return (free.reshape(grid_x.shape).astype(np.uint8) * 255, xs, zs)


def _largest_rect_through(grid: np.ndarray, row: int, col: int) -> tuple[int, int, int, int]:
    """Free axis-aligned rectangle in `grid` containing (row, col), as (top, bottom, left, right)."""
    height, width = grid.shape
    top = bottom = row
    left = right = col

    def free_row(r: int, c0: int, c1: int) -> bool:
        return 0 <= r < height and bool(grid[r, c0:c1 + 1].all())

    def free_col(c: int, r0: int, r1: int) -> bool:
        return 0 <= c < width and bool(grid[r0:r1 + 1, c].all())

    while True:
        options = []
        if free_row(top - 1, left, right):
            options.append(((right - left + 1), "top"))
        if free_row(bottom + 1, left, right):
            options.append(((right - left + 1), "bottom"))
        if free_col(left - 1, top, bottom):
            options.append(((bottom - top + 1), "left"))
        if free_col(right + 1, top, bottom):
            options.append(((bottom - top + 1), "right"))
        if not options:
            break
        # Grow the edge that adds the most cells, so the rectangle spreads
        # into open floor rather than running away down a narrow corridor.
        _, side = max(options)
        if side == "top":
            top -= 1
        elif side == "bottom":
            bottom += 1
        elif side == "left":
            left -= 1
        else:
            right += 1

    return top, bottom, left, right


def _largest_rect_anywhere(grid: np.ndarray) -> tuple[int, int, int, int]:
    """Exact maximum-area all-free rectangle in a boolean grid."""
    best_area, best = 0, (-1, -1, -1, -1)
    heights = np.zeros(grid.shape[1], dtype=np.int32)
    for row_idx, row in enumerate(grid):
        heights = np.where(row, heights + 1, 0)
        stack: list[tuple[int, int]] = []          # (start column, height)
        for col, h in enumerate(list(heights) + [0]):
            start = col
            while stack and stack[-1][1] >= h:
                s, sh = stack.pop()
                area = sh * (col - s)
                if area > best_area:
                    best_area = area
                    best = (row_idx - sh + 1, row_idx, s, col - 1)
                start = s
            stack.append((start, int(h)))
    return best


def _rect_size(rect: tuple[int, int, int, int]) -> tuple[int, int]:
    """(width, depth) in cells of an inclusive (top, bottom, left, right) rect."""
    top, bottom, left, right = rect
    if top < 0:
        return (0, 0)
    return (right - left + 1, bottom - top + 1)


def _grid_area_m2(mask: np.ndarray | None, pose: Any, image_shape: tuple[int, int]) -> float:
    """Square metres of floor that `mask` covers, measured on the metric grid."""
    if mask is None:
        return 0.0
    built = build_occupancy_grid(mask, pose, image_shape)
    if built is None:
        return 0.0
    return float((built[0] > 0).sum()) * CELL_M * CELL_M


def _envelope_area_m2(
    free_grid: np.ndarray,
    contact_mask: np.ndarray | None,
    pose: Any,
    image_shape: tuple[int, int],
) -> float:
    """Floor including what furniture hides, from free cells and contact lines."""
    known = free_grid > 0
    if contact_mask is not None:
        built = build_occupancy_grid(contact_mask, pose, image_shape)
        if built is not None:
            known = known | (built[0] > 0)
    forward = np.maximum.accumulate(known, axis=0)
    backward = np.maximum.accumulate(known[::-1], axis=0)[::-1]
    return float((forward & backward).sum()) * CELL_M * CELL_M


def _snap_to_free_pixel(
    free_mask: np.ndarray, point_px: tuple[float, float],
) -> tuple[float, float] | None:
    """Guarantee the returned pixel is one the mask calls free."""
    if free_mask is None:
        return point_px
    height, width = free_mask.shape[:2]
    x = int(round(min(max(point_px[0], 0), width - 1)))
    y = int(round(min(max(point_px[1], 0), height - 1)))
    if free_mask[y, x] > 127:
        return (float(x), float(y))

    free_ys, free_xs = np.nonzero(free_mask > 127)
    if free_ys.size == 0:
        return None
    distances = (free_xs - x) ** 2 + (free_ys - y) ** 2
    nearest = int(np.argmin(distances))
    snapped = (float(free_xs[nearest]), float(free_ys[nearest]))
    logger.info(
        "Free space: placement snapped %.0f px onto free floor (%.0f,%.0f -> %.0f,%.0f).",
        float(np.sqrt(distances[nearest])), point_px[0], point_px[1], *snapped,
    )
    return snapped


def analyse(
    free_mask: np.ndarray,
    pose: Any,
    image_shape: tuple[int, int],
    floor_mask: np.ndarray | None = None,
    contact_mask: np.ndarray | None = None,
) -> FreeSpace | None:
    """Pick the most open, genuinely-fitting spot on the floor."""
    try:
        return _analyse(free_mask, pose, image_shape, floor_mask, contact_mask)
    except Exception as exc:
        logger.warning("Free-space analysis failed (non-fatal): %s", exc)
        return None


def _analyse(
    free_mask: np.ndarray,
    pose: Any,
    image_shape: tuple[int, int],
    floor_mask: np.ndarray | None = None,
    contact_mask: np.ndarray | None = None,
) -> FreeSpace | None:
    built = build_occupancy_grid(free_mask, pose, image_shape)
    if built is None:
        return None
    grid, xs, zs = built

    cell_area = CELL_M * CELL_M
    total_area = float((grid > 0).sum()) * cell_area
    if total_area < MIN_ZONE_AREA_M2:
        logger.info("Free space: only %.2f m2 of visible free floor — skipping.", total_area)
        return None

    padded = cv2.copyMakeBorder(grid, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    k = 2 * SAFETY_MARGIN_CELLS + 1
    shrunk = cv2.erode(padded, np.ones((k, k), np.uint8))[1:-1, 1:-1]
    if not shrunk.any():
        logger.info("Free space: nothing left once a %d cm margin is kept — skipping.",
                    SAFETY_MARGIN_CELLS * 5)
        return None
    distance = cv2.distanceTransform(
        cv2.copyMakeBorder(shrunk, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0),
        cv2.DIST_L2, 5)[1:-1, 1:-1]

    row, col = np.unravel_index(int(np.argmax(distance)), distance.shape)
    clearance = (float(distance[row, col]) + SAFETY_MARGIN_CELLS) * CELL_M
    if clearance < MIN_CLEARANCE_M:
        logger.info(
            "Free space: best clearance is only %.2f m (need %.2f) — skipping.",
            clearance, MIN_CLEARANCE_M,
        )
        return None

    through = _largest_rect_through(shrunk > 0, int(row), int(col))
    anywhere = _largest_rect_anywhere(shrunk > 0)
    w_through, d_through = _rect_size(through)
    w_any, d_any = _rect_size(anywhere)
    top, bottom, left, right = through
    if w_any * d_any > w_through * d_through:
        clearance_any = (
            float(distance[(anywhere[0] + anywhere[1]) // 2, (anywhere[2] + anywhere[3]) // 2])
            + SAFETY_MARGIN_CELLS
        ) * CELL_M
        if clearance_any >= MIN_CLEARANCE_M:
            top, bottom, left, right = anywhere
            clearance = clearance_any
    cells_w, cells_d = right - left + 1, bottom - top + 1
    col_c, row_c = (left + right) / 2.0, (top + bottom) / 2.0
    point_xz = (
        float(xs[0] + col_c * CELL_M),
        float(zs[0] + row_c * CELL_M),
    )

    pixels = pose.view_to_pixels(np.array([point_xz]))
    if pixels is None or not np.isfinite(pixels[0]).all():
        return None
    point_px = _snap_to_free_pixel(free_mask, (float(pixels[0][0]), float(pixels[0][1])))
    if point_px is None:
        return None

    max_w, max_d = _rect_size(_largest_rect_anywhere(grid > 0))
    if floor_mask is not None and floor_mask is not free_mask:
        floor_area = _grid_area_m2(floor_mask, pose, image_shape)
    elif contact_mask is not None:
        floor_area = _envelope_area_m2(grid, contact_mask, pose, image_shape)
    else:
        floor_area = 0.0
    # The free mask is a subset of the floor, so the floor can never measure
    # smaller than the free part of it; a smaller figure is mask noise.
    if floor_area > 0:
        floor_area = max(floor_area, total_area)

    space = FreeSpace(
        point_xz=point_xz,
        point_px=point_px,
        clearance_m=clearance,
        width_m=cells_w * CELL_M,
        depth_m=cells_d * CELL_M,
        total_area_m2=total_area,
        floor_area_m2=floor_area,
        max_width_m=max_w * CELL_M,
        max_depth_m=max_d * CELL_M,
        scale_source=str(getattr(pose, "source", "assumed")),
    )
    logger.info(
        "Free space: %.1f of %.1f m2 floor free (%.0f%%), placing at X=%.2f Z=%.2f "
        "(clearance %.2f m, fits %.2f x %.2f m, largest anywhere %.2f x %.2f m, scale=%s).",
        space.total_area_m2, space.floor_area_m2, space.free_pct,
        point_xz[0], point_xz[1], space.clearance_m, space.width_m, space.depth_m,
        space.max_width_m, space.max_depth_m, space.scale_source,
    )
    return space


def placement_frame(
    free_mask: np.ndarray,
    pose: Any,
    image_shape: tuple[int, int],
) -> dict[str, Any] | None:
    """Everything a client needs to move furniture across the floor itself."""
    try:
        camera = getattr(pose, "camera_floor_xyz", None)
        homography = getattr(pose, "floor_homography", None)
        if camera is None or homography is None:
            return None
        homography = np.asarray(homography, dtype=float)
        if homography.shape != (3, 3) or not np.isfinite(homography).all():
            return None

        built = build_occupancy_grid(free_mask, pose, image_shape)
        if built is None:
            return None
        grid, xs, zs = built
        packed = np.packbits(grid > 0, axis=None)

        view = getattr(pose, "view_to_floor", None)
        view = np.eye(2, 3) if view is None else np.asarray(view, dtype=float)

        height, width = image_shape[:2]
        return {
            "homography": homography.tolist(),
            "view_to_floor": view.tolist(),
            "camera_xyz": [float(v) for v in camera],
            "image_size": [int(width), int(height)],
            "grid": {
                "origin_x": float(xs[0]),
                "origin_z": float(zs[0]),
                "cell_m": CELL_M,
                "cols": int(grid.shape[1]),
                "rows": int(grid.shape[0]),
                "free_bits": base64.b64encode(packed.tobytes()).decode("ascii"),
            },
            "margin_m": SAFETY_MARGIN_CELLS * CELL_M,
        }
    except Exception as exc:
        logger.warning("Placement frame failed (non-fatal): %s", exc)
        return None


ASSUMED_FIT_TOLERANCE: Final[float] = 0.25


def fit_status(space: FreeSpace, width_cm: float, depth_cm: float) -> str:
    """Classify a product against the free floor: "fits", "tight" or "too_large"."""
    if fits(space, width_cm, depth_cm):
        return "fits"
    if space.scale_source == "marker":
        return "too_large"
    allowance = 1.0 + ASSUMED_FIT_TOLERANCE
    within = (
        width_cm / 100.0 <= space.max_width_m * allowance
        and depth_cm / 100.0 <= space.max_depth_m * allowance
    )
    return "tight" if within else "too_large"


def fits(space: FreeSpace, width_cm: float, depth_cm: float) -> bool:
    """Whether a product's footprint fits the available rectangle."""
    return (width_cm / 100.0 <= space.width_m) and (depth_cm / 100.0 <= space.depth_m)
