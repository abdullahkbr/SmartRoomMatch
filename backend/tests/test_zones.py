"""Multiple empty-zone detection tests."""

import numpy as np

from app.cv.zones import GridRect, downsample_mask, split_rectangles
from app.services.room_analyser import RegionBox, RoomAnalyser


# ── split_rectangles ──────────────────────────────────────────────────────

def test_two_separate_patches_give_two_rectangles():
    grid = np.zeros((20, 40), dtype=bool)
    grid[2:18, 2:14] = True     # left patch, 16 x 12
    grid[4:16, 26:38] = True    # right patch, 12 x 12
    rects = split_rectangles(grid, min_area_cells=20)
    assert len(rects) == 2
    assert rects[0].area >= rects[1].area           # largest first
    assert rects[0] == GridRect(2, 17, 2, 13)


def test_l_shape_splits_into_two_rectangles_without_overlap():
    grid = np.zeros((20, 20), dtype=bool)
    grid[0:20, 0:6] = True      # vertical bar
    grid[14:20, 0:20] = True    # horizontal bar
    rects = split_rectangles(grid, min_area_cells=10)
    assert len(rects) >= 2
    covered = np.zeros_like(grid, dtype=int)
    for r in rects:
        covered[r.top:r.bottom + 1, r.left:r.right + 1] += 1
        # Every rectangle lies entirely on free cells.
        assert grid[r.top:r.bottom + 1, r.left:r.right + 1].all()
    assert covered.max() == 1


def test_small_and_thin_areas_are_not_zones():
    grid = np.zeros((20, 20), dtype=bool)
    grid[0:2, 0:20] = True      # corridor, 2 cells wide
    grid[10:12, 10:12] = True   # speck
    assert split_rectangles(grid, min_area_cells=8, min_side_cells=3) == []


def test_empty_grid_gives_no_zones():
    assert split_rectangles(np.zeros((5, 5), dtype=bool), min_area_cells=1) == []
    assert split_rectangles(np.zeros((0, 0), dtype=bool), min_area_cells=1) == []


def test_max_count_is_respected():
    grid = np.zeros((10, 100), dtype=bool)
    for i in range(20):
        grid[:, i * 5:i * 5 + 3] = True
    assert len(split_rectangles(grid, min_area_cells=1, max_count=7)) == 7


def test_downsample_marks_only_wholly_free_cells():
    mask = np.zeros((40, 40), dtype=np.uint8)
    mask[0:20, 0:20] = 255
    mask[25, 25] = 255
    grid = downsample_mask(mask, 10)
    assert grid.shape == (4, 4)
    assert grid[0:2, 0:2].all()
    assert not grid[2, 2]         # one free pixel does not free a cell


# ── RoomAnalyser placeable detection ──────────────────────────────────────

def _flat_room(h=480, w=640):
    """Uniform image with the bottom half as floor — no edges anywhere."""
    image = np.full((h, w, 3), 128, dtype=np.uint8)
    floor = np.zeros((h, w), dtype=np.uint8)
    floor[h // 2:, :] = 255
    return image, floor


def test_two_separated_floor_regions_return_at_least_two_zones():
    image, floor = _flat_room()
    h, w = floor.shape
    # An object standing in the middle of the floor splits it in two.
    blocker = RegionBox(x=w // 2 - 80, y=h // 2, w=160, h=h // 2)
    masks, boxes, open_mask = RoomAnalyser()._detect_placeable(
        image, h, w, floor, [blocker],
    )
    assert len(boxes) >= 2
    assert [b.id for b in boxes] == [f"Z{i + 1}" for i in range(len(boxes))]
    # Zones lie on either side of the blocker and never overlap it.
    left = [b for b in boxes if b.x + b.w <= blocker.x]
    right = [b for b in boxes if b.x >= blocker.x + blocker.w]
    assert left and right
    # The union mask covers both sides too.
    assert open_mask[h - 20, 20] == 255 and open_mask[h - 20, w - 20] == 255


def test_zones_are_largest_first_and_rectangular():
    image, floor = _flat_room()
    h, w = floor.shape
    blocker = RegionBox(x=200, y=h // 2, w=80, h=h // 2)
    masks, boxes, _ = RoomAnalyser()._detect_placeable(image, h, w, floor, [blocker])
    areas = [b.area for b in boxes]
    assert areas == sorted(areas, reverse=True)
    for mask, box in zip(masks, boxes):
        region = mask[box.y:box.y + box.h, box.x:box.x + box.w]
        assert (region == 255).all()
        assert int((mask > 0).sum()) == box.w * box.h


def test_full_analyse_labels_every_zone_and_reports_ids():
    image, _ = _flat_room()
    _, regions = RoomAnalyser().analyse(image, [RegionBox(280, 300, 80, 180)])
    summary = regions.summary()
    for i, space in enumerate(summary["placeable_spaces"]):
        assert space["id"] == f"Z{i + 1}"
