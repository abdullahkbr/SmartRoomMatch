"""Room elements read straight from the SegFormer label map."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Final

import cv2
import numpy as np

from app.cv import scene_parse

logger = logging.getLogger(__name__)

#: Below this mean per-pixel confidence the whole parse is treated as unusable
#: (a blurry, dark or unfamiliar photo): the labels are close to guesses.
MIN_MEAN_CONFIDENCE: Final[float] = 0.40

#: A region (one window, one wardrobe) is kept only when the model was this
#: sure of its pixels on average.
MIN_REGION_CONFIDENCE: Final[float] = 0.45

#: Fraction of the frame the floor must cover to be believed. Less than this
#: is a sliver at the picture's edge, not a floor the shopper photographed.
MIN_FLOOR_FRACTION: Final[float] = 0.06

DOOR_FLOOR_BAND: Final[float] = 0.06
DOOR_MIN_FLOOR_CONTACT: Final[float] = 0.30

GLASS_DOOR_FLOOR_BAND: Final[float] = 0.15
GLASS_DOOR_MIN_FLOOR_CONTACT: Final[float] = 0.50
GLASS_DOOR_MIN_ASPECT: Final[float] = 2.0
GLASS_DOOR_MIN_HEIGHT_FRACTION: Final[float] = 0.30

#: Holes inside the floor that are not furniture (a reflection or a patch the
#: model called wall) are filled when smaller than this share of the frame.
MAX_FLOOR_HOLE_FRACTION: Final[float] = 0.03

#: Labels that are never a door; a classical door candidate mostly made of
#: these is a false positive.
NOT_A_DOOR_LABELS: Final[frozenset[str]] = frozenset({"mirror", "painting", "stairs", "stairway"})

#: Smallest region reported, as a share of the frame.
MIN_WINDOW_FRACTION: Final[float] = 0.002
MIN_DOOR_FRACTION: Final[float] = 0.004
MIN_WALL_FRACTION: Final[float] = 0.02
MIN_ITEM_FRACTION: Final[float] = 0.004

#: A window larger than this is the model mislabelling a wall or the sky.
MAX_WINDOW_FRACTION: Final[float] = 0.45

MAX_WINDOWS: Final[int] = 4
MAX_DOORS: Final[int] = 4
MAX_WALLS: Final[int] = 4
MAX_ITEMS: Final[int] = 12

#: Panes of one window are split by mullions a few pixels wide; closing by
#: this share of the image width joins them into one window.
WINDOW_BRIDGE_FRACTION: Final[float] = 0.012

#: A door's box is at least this much taller than wide, unless it is a large
#: opening (double or sliding door), which only needs to be tall in the frame.
DOOR_MIN_ASPECT: Final[float] = 1.5
DOOR_MIN_HEIGHT_FRACTION: Final[float] = 0.20
DOOR_WIDE_MIN_HEIGHT_FRACTION: Final[float] = 0.30

WINDOW_LABELS: Final[frozenset[str]] = frozenset({"windowpane"})
DOOR_LABELS: Final[frozenset[str]] = frozenset({"door", "screen door"})
WALL_LABELS: Final[frozenset[str]] = frozenset({"wall"})

#: Existing furniture and fittings: the measured-contact set plus the things
#: that matter to a layout but that COCO (YOLO) has no class for.
EXISTING_ITEM_LABELS: Final[frozenset[str]] = scene_parse.FURNITURE_LABELS | frozenset({
    "plant", "lamp", "piano", "refrigerator",
})


@dataclass
class ElementBox:
    label: str
    x: int
    y: int
    w: int
    h: int
    area_fraction: float
    confidence: float
    mask: np.ndarray = field(repr=False, default=None)  # uint8, frame-sized


@dataclass
class SemanticElements:
    usable: bool
    reason: str | None = None
    mean_confidence: float | None = None
    floor_mask: np.ndarray | None = None
    floor_fraction: float = 0.0
    floor_confidence: float | None = None
    floor_ok: bool = False
    walls: list[ElementBox] = field(default_factory=list)
    windows: list[ElementBox] = field(default_factory=list)
    doors: list[ElementBox] = field(default_factory=list)
    #: Door-labelled regions that failed a geometry or floor-contact check: kept
    #: for reporting, never turned into an opening.
    uncertain_doors: list[ElementBox] = field(default_factory=list)
    items: list[ElementBox] = field(default_factory=list)
    #: Pixels labelled furniture, mirror, picture or stairs: not a door.
    not_door_mask: np.ndarray | None = None

    def item_mask(self, shape: tuple[int, int]) -> np.ndarray:
        """All existing furniture as one uint8 mask."""
        out = np.zeros(shape, dtype=np.uint8)
        for item in self.items:
            if item.mask is not None and item.mask.shape == shape:
                out[item.mask > 0] = 255
        return out


def first_name(label: str) -> str:
    """ADE20K labels are synonym lists ("sofa, couch, lounge"); use the first."""
    return label.split(",")[0].strip().lower()


def ids_for(id2label: dict[int, str], names: frozenset[str]) -> list[int]:
    return [i for i, label in id2label.items() if first_name(label) in names]


def _regions(
    mask: np.ndarray,
    confidence: np.ndarray | None,
    *,
    label: str,
    min_fraction: float,
    limit: int,
    bridge_px: int = 0,
    max_fraction: float = 1.0,
) -> list[ElementBox]:
    """Connected regions of `mask`, largest first, as boxes with their own mask."""
    if mask is None or not mask.any():
        return []
    height, width = mask.shape[:2]
    frame = float(height * width)
    work = mask
    if bridge_px > 1:
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (bridge_px, bridge_px))
        work = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(work, connectivity=8)
    found: list[ElementBox] = []
    for i in range(1, count):
        area = float(stats[i, cv2.CC_STAT_AREA])
        if area / frame < min_fraction or area / frame > max_fraction:
            continue
        own = (labels == i) & (mask > 0)
        if not own.any():
            continue
        conf = float(confidence[own].mean()) if confidence is not None else 1.0
        if conf < MIN_REGION_CONFIDENCE:
            continue
        found.append(ElementBox(
            label=label,
            x=int(stats[i, cv2.CC_STAT_LEFT]), y=int(stats[i, cv2.CC_STAT_TOP]),
            w=int(stats[i, cv2.CC_STAT_WIDTH]), h=int(stats[i, cv2.CC_STAT_HEIGHT]),
            area_fraction=area / frame, confidence=conf,
            mask=own.astype(np.uint8) * 255,
        ))
    found.sort(key=lambda b: b.area_fraction, reverse=True)
    return found[:limit]


def fill_floor_holes(floor: np.ndarray, furniture: np.ndarray) -> np.ndarray:
    """Close small enclosed holes in the floor that are not furniture."""
    inverse = (floor == 0).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(inverse, connectivity=4)
    height, width = floor.shape[:2]
    limit = MAX_FLOOR_HOLE_FRACTION * height * width
    out = floor.copy()
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area > limit or x == 0 or y == 0 or x + w >= width or y + h >= height:
            continue
        hole = labels == i
        if float(furniture[hole].mean()) >= 0.2:
            continue
        out[hole] = 255
    return out


def floor_contact(box: ElementBox, floor: np.ndarray, band_fraction: float) -> float:
    """Share of the box's columns that have floor just below its bottom edge."""
    height, width = floor.shape[:2]
    bottom = box.y + box.h
    if bottom >= height - 2:
        return 1.0          # runs off the bottom of the frame: it stands on something
    band = max(2, int(height * band_fraction))
    strip = floor[bottom:min(height, bottom + band), max(0, box.x):min(width, box.x + box.w)]
    if strip.size == 0:
        return 0.0
    return float((strip > 0).any(axis=0).mean())


def _apply_opening_rules(elements: SemanticElements, frame_h: int) -> None:
    """Move floor-length "windows" to doors; drop doors that do not touch the floor."""
    floor = elements.floor_mask
    doors = [d for d in elements.doors
             if floor_contact(d, floor, DOOR_FLOOR_BAND) >= DOOR_MIN_FLOOR_CONTACT]
    # Identity, not equality: an ElementBox carries a numpy mask.
    elements.uncertain_doors += [d for d in elements.doors if all(d is not kept for kept in doors)]
    windows = []
    for win in elements.windows:
        glass_door = (
            win.w > 0
            and win.h / win.w >= GLASS_DOOR_MIN_ASPECT
            and win.h >= GLASS_DOOR_MIN_HEIGHT_FRACTION * frame_h
            and floor_contact(win, floor, GLASS_DOOR_FLOOR_BAND) >= GLASS_DOOR_MIN_FLOOR_CONTACT
        )
        if glass_door:
            win.label = "glass door"
            doors.append(win)
        else:
            windows.append(win)
    elements.windows = windows
    elements.doors = doors[:MAX_DOORS]


def _door_shaped(box: ElementBox, frame_h: int) -> bool:
    """A believable door: tall enough to be a wide opening, or tall and narrow enough."""
    if box.w <= 0:
        return False
    if box.h >= DOOR_WIDE_MIN_HEIGHT_FRACTION * frame_h:
        return True
    return box.h / box.w >= DOOR_MIN_ASPECT and box.h >= DOOR_MIN_HEIGHT_FRACTION * frame_h


def extract_elements(
    segmentation: np.ndarray | None,
    id2label: dict[int, str] | None,
    confidence: np.ndarray | None = None,
) -> SemanticElements:
    """Floor, walls, windows, doors and furniture from one label map."""
    try:
        if segmentation is None or segmentation.ndim != 2:
            return SemanticElements(usable=False, reason="no_segmentation")
        if not id2label:
            return SemanticElements(usable=False, reason="no_labels")
        if confidence is not None and confidence.shape != segmentation.shape:
            confidence = None

        mean_conf = float(confidence.mean()) if confidence is not None else None
        if mean_conf is not None and mean_conf < MIN_MEAN_CONFIDENCE:
            return SemanticElements(
                usable=False, reason="low_confidence", mean_confidence=mean_conf)

        height, width = segmentation.shape
        elements = SemanticElements(usable=True, mean_confidence=mean_conf)

        # Floor: the same standable mask the measurements used before, so the
        # numbers do not move; what is new is deciding whether to believe it.
        floor_ids = ids_for(id2label, scene_parse.STANDABLE_LABELS)
        if floor_ids:
            raw = np.isin(segmentation, floor_ids)
            cleaned = scene_parse._clean(raw.astype(np.uint8) * 255, scene_parse.MIN_REGION_FRACTION)
            elements.floor_fraction = float((cleaned > 0).mean())
            if cleaned.any():
                elements.floor_mask = cleaned
                if confidence is not None:
                    elements.floor_confidence = float(confidence[cleaned > 0].mean())
            floor_conf_ok = (
                elements.floor_confidence is None
                or elements.floor_confidence >= MIN_REGION_CONFIDENCE
            )
            elements.floor_ok = (
                elements.floor_mask is not None
                and elements.floor_fraction >= MIN_FLOOR_FRACTION
                and floor_conf_ok
            )

        def mask_of(names: frozenset[str]) -> np.ndarray:
            ids = ids_for(id2label, names)
            if not ids:
                return np.zeros((height, width), dtype=np.uint8)
            return np.isin(segmentation, ids).astype(np.uint8) * 255

        elements.walls = _regions(
            mask_of(WALL_LABELS), confidence, label="wall",
            min_fraction=MIN_WALL_FRACTION, limit=MAX_WALLS,
        )
        elements.windows = _regions(
            mask_of(WINDOW_LABELS), confidence, label="window",
            min_fraction=MIN_WINDOW_FRACTION, limit=MAX_WINDOWS,
            bridge_px=max(3, int(width * WINDOW_BRIDGE_FRACTION)),
            max_fraction=MAX_WINDOW_FRACTION,
        )
        labelled_doors = _regions(
            mask_of(DOOR_LABELS), confidence, label="door",
            min_fraction=MIN_DOOR_FRACTION, limit=MAX_DOORS * 2,
        )
        elements.doors = [d for d in labelled_doors if _door_shaped(d, height)][:MAX_DOORS]
        elements.uncertain_doors = [d for d in labelled_doors if not _door_shaped(d, height)][:MAX_DOORS]

        items: list[ElementBox] = []
        for name in sorted(EXISTING_ITEM_LABELS):
            ids = ids_for(id2label, frozenset({name}))
            if not ids:
                continue
            items.extend(_regions(
                np.isin(segmentation, ids).astype(np.uint8) * 255, confidence,
                label=name, min_fraction=MIN_ITEM_FRACTION, limit=MAX_ITEMS,
            ))
        items.sort(key=lambda b: b.area_fraction, reverse=True)
        elements.items = items[:MAX_ITEMS]

        furniture_ids = ids_for(id2label, scene_parse.FURNITURE_LABELS)
        furniture_px = (np.isin(segmentation, furniture_ids) if furniture_ids
                        else np.zeros((height, width), dtype=bool))
        elements.not_door_mask = (
            furniture_px | np.isin(segmentation, ids_for(id2label, NOT_A_DOOR_LABELS))
            | np.isin(segmentation, ids_for(id2label, EXISTING_ITEM_LABELS))
        ).astype(np.uint8) * 255

        if elements.floor_mask is not None:
            elements.floor_mask = fill_floor_holes(elements.floor_mask, furniture_px)
            elements.floor_fraction = float((elements.floor_mask > 0).mean())
            elements.floor_ok = elements.floor_ok and elements.floor_fraction >= MIN_FLOOR_FRACTION
            _apply_opening_rules(elements, height)
        return elements
    except Exception as exc:  # never raise out of app/cv
        logger.warning("Semantic element extraction failed (non-fatal): %s", exc)
        return SemanticElements(usable=False, reason="error")


# ── Existing furniture: YOLO + segmentation ────────────────────────────────

def _iou_and_cover(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[float, float]:
    """(IoU, share of `b` covered by `a`) for (x, y, w, h) boxes."""
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix = max(0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    iy = max(0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = float(ix * iy)
    union = aw * ah + bw * bh - inter
    return (inter / union if union > 0 else 0.0,
            inter / float(bw * bh) if bw * bh > 0 else 0.0)


#: A YOLO box and a segmentation region are the same object when they overlap
#: this much (IoU) or one lies mostly inside the other.
SAME_OBJECT_IOU: Final[float] = 0.30
SAME_OBJECT_COVER: Final[float] = 0.60


def merge_furniture(
    items: list[ElementBox],
    yolo: list[tuple[str, tuple[int, int, int, int]]],
) -> list[dict]:
    """One list of existing furniture from both detectors."""
    merged: list[dict] = []
    used: set[int] = set()
    for label, box in yolo:
        source = "yolo"
        for idx, item in enumerate(items):
            if idx in used:
                continue
            iou, cover = _iou_and_cover(box, (item.x, item.y, item.w, item.h))
            iou_rev, cover_rev = _iou_and_cover((item.x, item.y, item.w, item.h), box)
            if iou >= SAME_OBJECT_IOU or cover >= SAME_OBJECT_COVER or cover_rev >= SAME_OBJECT_COVER:
                used.add(idx)
                source = "yolo+segmentation"
                break
        merged.append({"label": label, "x": box[0], "y": box[1], "w": box[2], "h": box[3],
                       "source": source})
    for idx, item in enumerate(items):
        if idx not in used:
            merged.append({"label": item.label, "x": item.x, "y": item.y, "w": item.w,
                           "h": item.h, "source": "segmentation"})
    return merged


def mask_agreement(a: np.ndarray | None, b: np.ndarray | None) -> float | None:
    """IoU of two masks; 1.0 means the overlay and the measurement coincide."""
    if a is None or b is None or a.shape != b.shape:
        return None
    pa, pb = a > 0, b > 0
    union = int((pa | pb).sum())
    if union == 0:
        return 1.0
    return float((pa & pb).sum()) / union
