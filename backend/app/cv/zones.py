"""Splitting free floor into separate, rectangular empty zones."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np

from app.cv.free_space import _largest_rect_anywhere

#: Upper bound on zones per room. Beyond this the extra rectangles are
#: slivers left over between the real ones, not places a shopper would use.
MAX_ZONES: Final[int] = 12

#: Safety stop for the greedy loop: rectangles rejected for being too thin
#: are removed and the loop continues, so it needs a bound of its own.
_MAX_ITERATIONS: Final[int] = 60


@dataclass(frozen=True)
class GridRect:
    """An all-free rectangle in grid cells, inclusive on every side."""

    top: int
    bottom: int
    left: int
    right: int

    @property
    def width(self) -> int:
        return self.right - self.left + 1

    @property
    def height(self) -> int:
        return self.bottom - self.top + 1

    @property
    def area(self) -> int:
        return self.width * self.height


def split_rectangles(
    free: np.ndarray,
    *,
    min_area_cells: int,
    min_side_cells: int = 1,
    gap_cells: int = 0,
    max_count: int = MAX_ZONES,
) -> list[GridRect]:
    """Cover a boolean free grid with non-overlapping rectangles, largest first."""
    if free is None or free.ndim != 2 or free.size == 0:
        return []
    grid = np.asarray(free, dtype=bool).copy()
    rects: list[GridRect] = []

    for _ in range(_MAX_ITERATIONS):
        if len(rects) >= max_count or not grid.any():
            break
        top, bottom, left, right = _largest_rect_anywhere(grid)
        if top < 0:
            break
        rect = GridRect(top, bottom, left, right)
        if rect.area < min_area_cells:
            # The largest remaining rectangle is already too small, so every
            # other one is too: nothing further can qualify.
            break

        # Remove it whether or not it qualifies. A long thin strip fails the
        # side test but would otherwise be found again on every iteration.
        r0, r1 = max(top - gap_cells, 0), bottom + gap_cells + 1
        c0, c1 = max(left - gap_cells, 0), right + gap_cells + 1
        grid[r0:r1, c0:c1] = False

        if min(rect.width, rect.height) >= min_side_cells:
            rects.append(rect)

    return rects


def downsample_mask(mask: np.ndarray, cell_px: int) -> np.ndarray:
    """Image mask -> boolean grid, a cell free only when it is wholly free."""
    if mask is None or mask.size == 0 or cell_px < 1:
        return np.zeros((0, 0), dtype=bool)
    h, w = mask.shape[:2]
    rows, cols = h // cell_px, w // cell_px
    if rows == 0 or cols == 0:
        return np.zeros((0, 0), dtype=bool)
    free = (mask[: rows * cell_px, : cols * cell_px] > 127).astype(np.uint8)
    # A cell is all-free iff its minimum is 1; erode-then-sample gives that
    # without a Python loop.
    eroded = cv2.erode(free, np.ones((cell_px, cell_px), np.uint8), anchor=(0, 0))
    return eroded[::cell_px, ::cell_px][:rows, :cols] > 0
