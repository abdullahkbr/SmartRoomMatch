"""Finding the far wall's corners from the photo's own lines."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np

logger = logging.getLogger(__name__)

#: Lines are found on a copy whose long side is this many pixels: small web
#: images (270 px) are upsampled so LSD sees their edges, large ones shrunk.
WORK_PX: Final[int] = 800
#: Shortest segment considered, as a share of the image diagonal.
MIN_SEG_FRAC: Final[float] = 0.04
#: Angle bands, degrees from horizontal.
HORIZONTAL_DEG: Final[float] = 6.0
VERTICAL_DEG: Final[float] = 6.0
DIAGONAL_MIN_DEG: Final[float] = 12.0
#: A diagonal "points at" the vanishing point within this angle.
VP_ANGLE_DEG: Final[float] = 2.0
#: Horizontal pieces within this share of the height are one line.
MERGE_Y_FRAC: Final[float] = 0.012
#: A corner is confirmed by evidence within this share of the width.
CORNER_TOL_FRAC: Final[float] = 0.03
#: Where the vanishing point (eye height) may sit on the wall, as a share of
#: the wall's height from its base: phones are held at 1–1.7 m on 2.4–3.5 m walls.
EYE_SHARE_RANGE: Final[tuple[float, float]] = (0.22, 0.78)
#: The far wall must span at least this share of the photo's width.
MIN_WALL_WIDTH_FRAC: Final[float] = 0.25
_RANSAC_ITERS: Final[int] = 500


@dataclass(frozen=True)
class BackWall:
    """Far-wall corners TL, TR, BR, BL and vanishing point, in input pixels."""
    corners: list[tuple[float, float]]
    vanishing_point: tuple[float, float]
    #: 0..1, from how much of the outline the photo's lines confirmed.
    confidence: float
    #: Which edges came from lines ("base", "top", "left", "right").
    evidence: tuple[str, ...]


def detect_back_wall(
    image_bgr: np.ndarray,
    room_m: tuple[float, float, float] | None = None,
) -> BackWall | None:
    """Far wall from line evidence, or None when the photo does not show one."""
    try:
        return _detect(image_bgr, room_m)
    except Exception as exc:          # pragma: no cover - defensive
        logger.warning("Back-wall detection failed (non-fatal): %s", exc)
        return None


# ── Internals ───────────────────────────────────────────────────────────────

def _detect(image_bgr, room_m):
    if image_bgr is None or image_bgr.ndim != 3 or min(image_bgr.shape[:2]) < 32:
        return None
    h0, w0 = image_bgr.shape[:2]
    s = WORK_PX / float(max(h0, w0))
    interp = cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA
    im = cv2.resize(image_bgr, (max(1, round(w0 * s)), max(1, round(h0 * s))), interpolation=interp)
    h, w = im.shape[:2]
    gray = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (3, 3), 0)

    horiz, vert, diag = _classify(_segments(gray), math.hypot(w, h))
    vp = _vanishing_point(diag, w, h)
    if vp is None:
        return None
    vx, vy = vp
    rays = [d for d in diag if _points_at(d, vp)]

    tol = CORNER_TOL_FRAC * w
    best = None
    for y, x0, x1, length in _merge_rows(horiz, h):
        if not (vy + 0.04 * h < y < 0.97 * h):
            continue
        if x1 - x0 < MIN_WALL_WIDTH_FRAC * w or not (x0 < vx < x1):
            continue
        left = _corner_support(x0, y, rays, vert, vp, tol, side=-1, below=True)
        right = _corner_support(x1, y, rays, vert, vp, tol, side=+1, below=True)
        # Both corners confirmed, and at least one by a floor edge running to
        # the vanishing point: door frames alone confirm too much.
        if not (left and right) or max(left, right) < 2:
            continue
        score = length + 0.5 * w * (left + right)
        if best is None or score > best[0]:
            best = (score, y, x0, x1)
    if best is None:
        return None
    _, y_base, x0, x1 = best
    evidence = ["base", "left", "right"]

    def plausible(y):
        return EYE_SHARE_RANGE[0] <= (y_base - vy) / max(y_base - y, 1e-6) <= EYE_SHARE_RANGE[1]

    lines_above = []
    for y, a0, a1, _ in _merge_rows(horiz, h):
        overlap = min(a1, x1) - max(a0, x0)
        if (y < vy - 0.04 * h and overlap >= 0.15 * (x1 - x0)
                and a0 > x0 - tol * 2 and a1 < x1 + tol * 2):
            lines_above.append((overlap, y))
    crossings = [y for y in (_ceiling_crossing(x0, rays, vp, -1),
                             _ceiling_crossing(x1, rays, vp, +1)) if y is not None]
    y_top = None
    good_lines = [(o, y) for o, y in lines_above if plausible(y)]
    good_cross = [y for y in crossings if plausible(y)]
    if good_lines:
        y_top = max(good_lines)[1]
    elif good_cross:
        y_top = float(np.median(good_cross))
    elif lines_above or crossings:
        # Lines were found above the wall but put the eye at an impossible
        # height: the base line is not the wall's base.
        return None
    if y_top is not None:
        evidence.append("top")
    elif room_m is not None and room_m[0] > 0:
        y_top = y_base - (x1 - x0) * room_m[2] / room_m[0]
    else:
        # Typical 3 m x 3.6 m wall proportion when nothing better is known.
        y_top = y_base - (x1 - x0) * 0.8

    corners = [(x0, y_top), (x1, y_top), (x1, y_base), (x0, y_base)]
    inv = 1.0 / s
    confidence = 0.55 + (0.15 if "top" in evidence else 0.0)
    return BackWall(
        corners=[(round(x * inv, 1), round(y * inv, 1)) for x, y in corners],
        vanishing_point=(round(vx * inv, 1), round(vy * inv, 1)),
        confidence=round(confidence, 2),
        evidence=tuple(evidence),
    )


def _segments(gray):
    lsd = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    lines = lsd.detect(gray)[0]
    return np.zeros((0, 4)) if lines is None else lines.reshape(-1, 4)


def _classify(segs, diag_len):
    horiz, vert, diag = [], [], []
    for x1, y1, x2, y2 in segs:
        length = math.hypot(x2 - x1, y2 - y1)
        if length < MIN_SEG_FRAC * diag_len:
            continue
        a = abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 180.0
        a = min(a, 180.0 - a)                 # 0 = horizontal, 90 = vertical
        seg = (float(x1), float(y1), float(x2), float(y2), length)
        if a <= HORIZONTAL_DEG:
            horiz.append(seg)
        elif a >= 90.0 - VERTICAL_DEG:
            vert.append(seg)
        elif DIAGONAL_MIN_DEG <= a <= 90.0 - DIAGONAL_MIN_DEG:
            diag.append(seg)
    return horiz, vert, diag


def _points_at(seg, p) -> bool:
    x1, y1, x2, y2, _ = seg
    d1 = np.array([x2 - x1, y2 - y1])
    d2 = np.array([p[0] - (x1 + x2) / 2, p[1] - (y1 + y2) / 2])
    n = np.linalg.norm(d1) * np.linalg.norm(d2)
    return n > 0 and abs(float(d1 @ d2)) / n >= math.cos(math.radians(VP_ANGLE_DEG))


def _vanishing_point(diag, w, h):
    """Point the most diagonal length converges on; None without agreement."""
    if len(diag) < 2:
        return None
    lines = [np.cross([x1, y1, 1.0], [x2, y2, 1.0]) for x1, y1, x2, y2, _ in diag]
    total = sum(d[4] for d in diag)
    rng = np.random.default_rng(0)
    best, best_score = None, 0.0
    for _ in range(_RANSAC_ITERS):
        i, j = rng.choice(len(diag), 2, replace=False)
        p = np.cross(lines[i], lines[j])
        if abs(p[2]) < 1e-9:
            continue
        p = (p[0] / p[2], p[1] / p[2])
        # A square-on room's vanishing point is inside the frame.
        if not (0.1 * w < p[0] < 0.9 * w and 0.1 * h < p[1] < 0.9 * h):
            continue
        support = [d for d in diag if _points_at(d, p)]
        # Agreement must come from both sides of the point, as room edges do.
        sides = {d[0] + d[2] < 2 * p[0] for d in support}
        score = sum(d[4] for d in support) if len(sides) == 2 else 0.0
        if score > best_score:
            best, best_score = p, score
    if best is None or best_score < 0.25 * total:
        return None
    return best


def _merge_rows(horiz, h):
    """Horizontal segments grouped by row: (y, x0, x1, total length)."""
    rows = []
    for x1, y1, x2, y2, length in sorted(horiz, key=lambda s: (s[1] + s[3]) / 2):
        y = (y1 + y2) / 2
        a0, a1 = min(x1, x2), max(x1, x2)
        if rows and abs(rows[-1][0] - y) <= MERGE_Y_FRAC * h:
            ry, r0, r1, rl = rows[-1]
            # Pieces of one line are collinear and roughly contiguous.
            if a0 <= r1 + 0.06 * h * 4 and a1 >= r0 - 0.06 * h * 4:
                rows[-1] = ((ry * rl + y * length) / (rl + length), min(r0, a0), max(r1, a1), rl + length)
                continue
        rows.append((y, a0, a1, length))
    return rows


def _ceiling_crossing(x, rays, vp, side):
    """Row where a ceiling-edge ray (above the vanishing point, outside the
    wall on `side`) crosses column x; None without one."""
    vx, vy = vp
    best = None
    for x1, y1, x2, y2, length in rays:
        if max(y1, y2) >= vy:
            continue
        if side < 0 and min(x1, x2) >= x:
            continue
        if side > 0 and max(x1, x2) <= x:
            continue
        ex, ey = (x1, y1) if abs(x1 - vx) > abs(x2 - vx) else (x2, y2)
        if abs(ex - vx) < 1e-6:
            continue
        t = (x - vx) / (ex - vx)
        if not 0 < t <= 1.05:
            continue
        y = vy + t * (ey - vy)
        if best is None or length > best[1]:
            best = (y, length)
    return None if best is None else best[0]


def _corner_support(x, y, rays, vert, vp, tol, side, below):
    """2 if a room-edge diagonal meets (x, y), 1 for a wall-corner vertical, else 0."""
    vx, vy = vp
    for x1, y1, x2, y2, _ in rays:
        ex, ey = (x1, y1) if abs(y1 - vy) > abs(y2 - vy) else (x2, y2)     # far end
        nx, ny = (x2, y2) if (ex, ey) == (x1, y1) else (x1, y1)
        if side < 0 and max(x1, x2) > x + tol:
            continue
        if side > 0 and min(x1, x2) < x - tol:
            continue
        if below and min(y1, y2) < y - tol:
            continue
        # Where the ray through this segment crosses the base row.
        if abs(ey - vy) < 1e-6:
            continue
        t = (y - vy) / (ey - vy)
        cx = vx + t * (ex - vx)
        if abs(cx - x) <= tol and math.hypot(nx - x, ny - y) <= 6 * tol:
            return 2
    for x1, y1, x2, y2, _ in vert:
        if abs((x1 + x2) / 2 - x) <= tol and min(y1, y2) < y and max(y1, y2) >= y - tol * 2:
            return 1
    return 0
