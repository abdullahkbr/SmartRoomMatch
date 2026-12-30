"""Floor-plane debug overlay."""

from __future__ import annotations

import logging
from typing import Final

import cv2
import numpy as np

logger = logging.getLogger(__name__)

FONT: Final = cv2.FONT_HERSHEY_SIMPLEX

#: Grid extent in metres: lateral half-width, and near/far forward distance.
GRID_HALF_WIDTH_M: Final[float] = 4.0
GRID_NEAR_M: Final[float] = 0.5
GRID_FAR_M: Final[float] = 8.0
GRID_STEP_M: Final[float] = 1.0

#: Points sampled per grid line. Lines stay straight under a homography, but
#: sampling lets each one be clipped where it crosses the horizon.
SAMPLES_PER_LINE: Final[int] = 96

CLR_GRID: Final = (90, 190, 90)        # BGR — green, reads on most interiors
CLR_AXIS: Final = (60, 140, 255)       # orange for the metre labels
CLR_TARGET: Final = (60, 60, 240)      # red for the placement point
CLR_HORIZON: Final = (200, 120, 40)
CLR_FREE: Final = (40, 220, 250)       # yellow for the measured free rectangle


def draw_floor_grid(
    image: np.ndarray, pose, *, label: str = "", free_area=None,
) -> np.ndarray:
    """Return a copy of `image` with the solved floor grid drawn on it."""
    try:
        return _draw(image, pose, label, free_area)
    except Exception as exc:
        logger.warning("Floor grid overlay failed (non-fatal): %s", exc)
        return image.copy()


def _draw(image: np.ndarray, pose, label: str, free_area=None) -> np.ndarray:
    canvas = image.copy()
    if pose is None or getattr(pose, "floor_homography", None) is None:
        _caption(canvas, "No camera pose — floor plane unknown", CLR_TARGET)
        return canvas

    height, width = canvas.shape[:2]
    overlay = canvas.copy()

    xs = np.arange(-GRID_HALF_WIDTH_M, GRID_HALF_WIDTH_M + 1e-6, GRID_STEP_M)
    zs = np.arange(GRID_NEAR_M, GRID_FAR_M + 1e-6, GRID_STEP_M)

    # Lines running away from the camera (constant X).
    for x in xs:
        samples = np.column_stack([
            np.full(SAMPLES_PER_LINE, x),
            np.linspace(GRID_NEAR_M, GRID_FAR_M, SAMPLES_PER_LINE),
        ])
        _polyline(overlay, pose.view_to_pixels(samples), width, height, CLR_GRID, 1)

    # Lines running across the view (constant Z), thicker every 2 m so depth
    # is readable at a glance.
    for z in zs:
        samples = np.column_stack([
            np.linspace(-GRID_HALF_WIDTH_M, GRID_HALF_WIDTH_M, SAMPLES_PER_LINE),
            np.full(SAMPLES_PER_LINE, z),
        ])
        thickness = 2 if abs(round(z) - z) < 1e-6 and int(round(z)) % 2 == 0 else 1
        _polyline(overlay, pose.view_to_pixels(samples), width, height, CLR_GRID, thickness)

    cv2.addWeighted(overlay, 0.55, canvas, 0.45, 0, canvas)

    _draw_distance_labels(canvas, pose, zs, width, height)
    _draw_target(canvas, pose, width, height)
    _draw_horizon(canvas, pose, width, height)

    if free_area is not None:
        _draw_free_area(canvas, pose, free_area, width, height)

    source = getattr(pose, "source", "?")
    caption = f"floor grid 1m | pose={source} | h={getattr(pose, 'camera_height_m', 0):.2f}m"
    if free_area is not None:
        caption = (
            f"{caption} | free {free_area.total_area_m2:.1f}m2 | "
            f"fits {free_area.width_m:.2f}x{free_area.depth_m:.2f}m | "
            f"clear {free_area.clearance_m:.2f}m"
        )
    if label:
        caption = f"{caption} | {label}"
    _caption(canvas, caption, CLR_GRID)
    return canvas


def _polyline(canvas, pixels, width, height, colour, thickness) -> None:
    """Draw a projected line, split wherever it leaves the image."""
    if pixels is None:
        return
    run: list[tuple[int, int]] = []
    margin = max(width, height) * 4  # tolerate a little overshoot before cutting
    for px, py in pixels:
        if (
            not np.isfinite(px) or not np.isfinite(py)
            or abs(px) > margin or abs(py) > margin
        ):
            _flush(canvas, run, colour, thickness)
            run = []
            continue
        run.append((int(round(px)), int(round(py))))
    _flush(canvas, run, colour, thickness)


def _flush(canvas, run, colour, thickness) -> None:
    if len(run) >= 2:
        cv2.polylines(
            canvas, [np.array(run, dtype=np.int32)], False, colour, thickness, cv2.LINE_AA
        )


def _draw_distance_labels(canvas, pose, zs, width, height) -> None:
    """Metre markings down the centre line, so scale is legible."""
    for z in zs:
        if abs(round(z) - z) > 1e-6:
            continue
        point = pose.view_to_pixels([[0.0, float(z)]])
        if point is None:
            continue
        px, py = point[0]
        if not (np.isfinite(px) and np.isfinite(py)):
            continue
        if not (0 <= px < width and 0 <= py < height):
            continue
        text = f"{int(round(z))}m"
        (tw, th), _ = cv2.getTextSize(text, FONT, 0.45, 1)
        x, y = int(px) + 5, int(py) - 4
        cv2.rectangle(canvas, (x - 3, y - th - 3), (x + tw + 3, y + 4), (25, 25, 25), -1)
        cv2.putText(canvas, text, (x, y), FONT, 0.45, CLR_AXIS, 1, cv2.LINE_AA)


def _draw_free_area(canvas, pose, free_area, width, height) -> None:
    """Outline the free-floor rectangle the furniture was fitted into."""
    cx, cz = free_area.point_xz
    half_w, half_d = free_area.width_m / 2.0, free_area.depth_m / 2.0
    corners = np.array([
        [cx - half_w, cz - half_d], [cx + half_w, cz - half_d],
        [cx + half_w, cz + half_d], [cx - half_w, cz + half_d],
        [cx - half_w, cz - half_d],
    ])
    pixels = pose.view_to_pixels(corners)
    if pixels is None or not np.isfinite(pixels).all():
        return
    _polyline(canvas, pixels, width, height, CLR_FREE, 2)

    text = f"{free_area.width_m:.2f} x {free_area.depth_m:.2f} m"
    anchor = pose.view_to_pixels([[cx - half_w, cz + half_d]])
    if anchor is None or not np.isfinite(anchor[0]).all():
        return
    x, y = int(anchor[0][0]), int(anchor[0][1])
    if not (0 <= x < width and 0 <= y < height):
        return
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.45, 1)
    cv2.rectangle(canvas, (x - 3, y - th - 5), (x + tw + 3, y + 3), (25, 25, 25), -1)
    cv2.putText(canvas, text, (x, y - 2), FONT, 0.45, CLR_FREE, 1, cv2.LINE_AA)


def _draw_target(canvas, pose, width, height) -> None:
    """Mark where furniture is placed — the grid's whole purpose."""
    pct = getattr(pose, "target_pixel_pct", None)
    if not pct:
        return
    x, y = int(pct[0] * width), int(pct[1] * height)
    if not (0 <= x < width and 0 <= y < height):
        return
    cv2.drawMarker(canvas, (x, y), CLR_TARGET, cv2.MARKER_CROSS, 26, 2, cv2.LINE_AA)
    cv2.circle(canvas, (x, y), 13, CLR_TARGET, 2, cv2.LINE_AA)
    cv2.putText(canvas, "placement", (x + 18, y + 5), FONT, 0.45, CLR_TARGET, 1, cv2.LINE_AA)


def _draw_horizon(canvas, pose, width, height) -> None:
    """The line the floor converges to. A wrong horizon is the usual cause of
    furniture sitting at the wrong depth, and it is obvious once drawn."""
    far = pose.view_to_pixels([[0.0, 1e6]])
    if far is None:
        return
    y = far[0][1]
    if not np.isfinite(y) or not (0 <= y < height):
        return
    y = int(y)
    cv2.line(canvas, (0, y), (width, y), CLR_HORIZON, 1, cv2.LINE_AA)
    cv2.putText(canvas, "horizon", (8, max(14, y - 6)), FONT, 0.45, CLR_HORIZON, 1, cv2.LINE_AA)


def _caption(canvas, text: str, colour) -> None:
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.5, 1)
    cv2.rectangle(canvas, (6, 6), (14 + tw, 16 + th), (25, 25, 25), -1)
    cv2.putText(canvas, text, (10, 12 + th), FONT, 0.5, colour, 1, cv2.LINE_AA)
