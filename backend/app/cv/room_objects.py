"""Existing objects in a room photo: which are physical, which are pictures, which are unsure."""

from __future__ import annotations

import logging
from typing import Any, Final, Sequence

import cv2
import numpy as np

from app.cv.scene_elements import (
    SAME_OBJECT_COVER, SAME_OBJECT_IOU, ElementBox, _iou_and_cover, first_name, ids_for,
)

logger = logging.getLogger(__name__)

KIND_PHYSICAL: Final[str] = "physical"
KIND_PICTURE: Final[str] = "wall_picture"
KIND_ELEVATED: Final[str] = "elevated"
KIND_UNCERTAIN: Final[str] = "uncertain"

#: Values in the saved per-pixel kind map (`{id}_objects.png`).
KIND_CODE: Final[dict[str, int]] = {
    KIND_PHYSICAL: 1, KIND_ELEVATED: 2, KIND_UNCERTAIN: 3, KIND_PICTURE: 4,
}
TEXTURE_EXCLUDED_CODES: Final[tuple[int, ...]] = (KIND_CODE[KIND_PHYSICAL], KIND_CODE[KIND_ELEVATED])

# ── Vocabulary ─────────────────────────────────────────────────────────────

#: Labels that are a picture on a wall (ADE20K first names).
PICTURE_LABELS: Final[frozenset[str]] = frozenset({"painting", "poster", "mirror", "screen"})

#: Names the two detectors use for the same thing, folded to one label.
LABEL_ALIASES: Final[dict[str, str]] = {
    "sofa / couch": "sofa", "couch": "sofa", "potted plant": "plant",
    "dining table": "table", "tv / monitor": "television",
    "television receiver": "television", "chest of drawers": "chest of drawers",
}

SEATING = "seating"
BED = "bed"
TABLE = "table"
STORAGE = "storage"
PLANT = "plant"
LAMP = "lamp"
SCREEN = "television"

#: Label -> category. Only these become room objects; people, cups, laptops
#: and the like are not part of the room's furniture.
CATEGORY_OF: Final[dict[str, str]] = {
    "sofa": SEATING, "armchair": SEATING, "chair": SEATING, "swivel chair": SEATING,
    "bench": SEATING, "stool": SEATING, "ottoman": SEATING,
    "bed": BED, "cradle": BED, "crib": BED,
    "table": TABLE, "desk": TABLE, "coffee table": TABLE, "pool table": TABLE,
    "kitchen island": TABLE, "counter": TABLE,
    "cabinet": STORAGE, "wardrobe": STORAGE, "bookcase": STORAGE, "shelf": STORAGE,
    "chest of drawers": STORAGE, "buffet": STORAGE, "refrigerator": STORAGE,
    "piano": STORAGE, "fireplace": STORAGE, "pedestal": STORAGE,
    "plant": PLANT, "lamp": LAMP, "television": SCREEN,
}

#: Categories that always stand on the floor. One with no floor contact is
#: doubtful, not "elevated".
FLOOR_STANDING: Final[frozenset[str]] = frozenset({SEATING, BED, TABLE, STORAGE})

#: Typical depth (front to back, metres) per label, used only to give the
#: footprint a size; always reported as assumed. Category defaults follow.
DEPTH_PRIOR_M: Final[dict[str, float]] = {
    "sofa": 0.90, "armchair": 0.85, "chair": 0.50, "swivel chair": 0.55, "bench": 0.45,
    "stool": 0.40, "ottoman": 0.50, "bed": 2.00, "table": 0.80, "desk": 0.65,
    "coffee table": 0.55, "wardrobe": 0.60, "bookcase": 0.35, "shelf": 0.35,
    "refrigerator": 0.70, "piano": 0.65,
}
DEFAULT_DEPTH_M: Final[dict[str, float]] = {
    SEATING: 0.60, BED: 2.00, TABLE: 0.75, STORAGE: 0.50, PLANT: 0.45, LAMP: 0.35, SCREEN: 0.35,
}
DEFAULT_HEIGHT_M: Final[dict[str, float]] = {
    SEATING: 0.85, BED: 0.55, TABLE: 0.75, STORAGE: 1.20, PLANT: 1.00, LAMP: 1.40, SCREEN: 0.60,
}

CLEARANCE_M: Final[dict[str, float]] = {
    SEATING: 0.45, BED: 0.55, TABLE: 0.45, STORAGE: 0.45, PLANT: 0.15, LAMP: 0.15, SCREEN: 0.30,
}
DEFAULT_CLEARANCE_M: Final[float] = 0.30

# ── Thresholds ─────────────────────────────────────────────────────────────

#: Smallest object kept, as a share of the frame.
MIN_OBJECT_FRACTION: Final[float] = 0.003
#: Confidence needed to make an obstacle; below it the object is only reported.
MIN_PHYSICAL_CONFIDENCE: Final[float] = 0.35
#: The same, for a low-resolution photo, where masks are coarse.
MIN_PHYSICAL_CONFIDENCE_LOW_RES: Final[float] = 0.50
MIN_PHYSICAL_CONFIDENCE_TINY: Final[float] = 0.60
#: With no floor mask at all, a floor-standing object needs this much to count.
MIN_CONFIDENCE_NO_FLOOR: Final[float] = 0.60
#: Boxes of two detections that merge must be at least this alike in area.
MIN_SIZE_RATIO: Final[float] = 0.5
#: Seen from both detectors, the confidence rises a little (never past 0.95).
AGREEMENT_BONUS: Final[float] = 0.10
MAX_CONFIDENCE: Final[float] = 0.95

#: A detection is a picture when this share of its box is labelled picture...
PICTURE_BOX_SHARE: Final[float] = 0.50
#: ... or when this share of the ring around it is (it is drawn inside one).
PICTURE_RING_SHARE: Final[float] = 0.60
RING_FRAC: Final[float] = 0.06
MIN_RING_PX: Final[int] = 3

#: Floor must lie this many rows below an object's bottom edge (as a share of
#: frame height, at least MIN_REACH_PX) for it to stand on that floor.
CONTACT_REACH_FRAC: Final[float] = 0.04
MIN_REACH_PX: Final[int] = 4
#: A plant's pot or basket is often labelled something else (or nothing), so
#: the floor may start further below the foliage than under other furniture.
PLANT_REACH_FRAC: Final[float] = 0.08
#: Share of an object's bottom-edge columns that must touch floor / frame edge /
#: another object for that kind of contact to be recorded.
MIN_CONTACT_SHARE: Final[float] = 0.20
#: A plant's foliage is far wider than its pot, so only a narrow part of its
#: bottom edge sits above the floor.
MIN_CONTACT_SHARE_PLANT: Final[float] = 0.10
MIN_OCCLUDED_SHARE: Final[float] = 0.40

#: Photo size, on its longer side, below which detection is not trusted.
MIN_SIDE_OK_PX: Final[int] = 640
MIN_SIDE_USABLE_PX: Final[int] = 320
MAX_POLYGON_POINTS: Final[int] = 32
MAX_OBJECTS: Final[int] = 16


def assess_image_quality(width: int, height: int) -> dict[str, Any]:
    """How much a photo of this size can be trusted for object detection."""
    side = max(int(width), int(height))
    if side < MIN_SIDE_USABLE_PX:
        status, message = "too_small", (
            f"This photo is only {width}×{height} px. Objects and floor edges cannot be "
            "found reliably at this size, so only high-confidence objects are treated as "
            "obstacles and the rest are marked uncertain. Use a photo at least 640 px wide.")
    elif side < MIN_SIDE_OK_PX:
        status, message = "low", (
            f"This photo is small ({width}×{height} px), so object detection is less reliable. "
            "A photo at least 640 px wide gives better results.")
    else:
        status, message = "ok", ""
    return {"status": status, "width": int(width), "height": int(height),
            "min_recommended_px": MIN_SIDE_OK_PX, "message": message}


def canonical_label(label: str) -> str:
    low = label.strip().lower()
    return LABEL_ALIASES.get(low, low)


def label_mask(segmentation: np.ndarray | None, id2label: dict[int, str] | None,
               names: frozenset[str]) -> np.ndarray | None:
    """uint8 mask (255) of every pixel whose label is one of `names`, or None."""
    if segmentation is None or not id2label:
        return None
    ids = ids_for(id2label, names)
    if not ids:
        return None
    mask = np.isin(segmentation, ids).astype(np.uint8) * 255
    return mask if mask.any() else None


# ── Candidates ─────────────────────────────────────────────────────────────

def _polygon_mask(polygon: Sequence[Sequence[int]] | None, box: tuple[int, int, int, int],
                  shape: tuple[int, int]) -> np.ndarray:
    """Frame-sized bool mask from an outline, or from the box when there is none."""
    h, w = shape
    out = np.zeros((h, w), dtype=np.uint8)
    if polygon and len(polygon) >= 3:
        pts = np.asarray(polygon, dtype=np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(out, [pts], 1)
    if not out.any():
        x, y, bw, bh = box
        out[max(0, y):max(0, y + bh), max(0, x):max(0, x + bw)] = 1
    return out > 0


def _candidates(items: Sequence[ElementBox], yolo: Sequence[Any], shape: tuple[int, int]) -> list[dict]:
    cands: list[dict] = []
    for obj in yolo or []:
        label = canonical_label(obj.label)
        if label not in CATEGORY_OF:
            continue
        box = (int(obj.x), int(obj.y), int(obj.w), int(obj.h))
        cands.append({"label": label, "box": box, "confidence": float(obj.confidence),
                      "sources": ["yolo"],
                      "mask": _polygon_mask(getattr(obj, "polygon", None), box, shape),
                      "has_outline": bool(getattr(obj, "polygon", None))})
    for item in items or []:
        label = canonical_label(item.label)
        if label not in CATEGORY_OF or item.mask is None or item.mask.shape != shape:
            continue
        cands.append({"label": label, "box": (int(item.x), int(item.y), int(item.w), int(item.h)),
                      "confidence": float(item.confidence), "sources": ["segmentation"],
                      "mask": item.mask > 0, "has_outline": True})
    return cands


def _same_object(a: dict, b: dict) -> bool:
    """Two detections of one thing: same kind of object and boxes that agree."""
    if CATEGORY_OF[a["label"]] != CATEGORY_OF[b["label"]]:
        return False
    iou, cover = _iou_and_cover(a["box"], b["box"])
    _, cover_rev = _iou_and_cover(b["box"], a["box"])
    overlapping = iou >= SAME_OBJECT_IOU or cover >= SAME_OBJECT_COVER or cover_rev >= SAME_OBJECT_COVER
    if a["label"] == b["label"]:
        return overlapping                      # the same name twice is the same thing
    areas = sorted((a["box"][2] * a["box"][3], b["box"][2] * b["box"][3]))
    return overlapping and areas[1] > 0 and areas[0] / areas[1] >= MIN_SIZE_RATIO


def _merge(cands: list[dict]) -> list[dict]:
    """One entry per physical thing seen by one or both detectors."""
    merged: list[dict] = []
    for cand in cands:
        for m in merged:
            if any(src in m["sources"] and src in cand["sources"] for src in ("segmentation", "yolo")):
                continue  # two regions from one detector are two things
            if _same_object(m, cand):
                yolo_first = "yolo" in cand["sources"]
                if yolo_first:
                    m["label"] = cand["label"]
                if "segmentation" in cand["sources"]:
                    m["mask"], m["box"], m["has_outline"] = cand["mask"], cand["box"], True
                else:
                    m["mask"] = m["mask"] | cand["mask"] if not m["has_outline"] else m["mask"]
                m["confidence"] = min(MAX_CONFIDENCE, max(m["confidence"], cand["confidence"]) + AGREEMENT_BONUS)
                m["sources"] = sorted(set(m["sources"]) | set(cand["sources"]),
                                      key=lambda s: ("yolo", "segmentation").index(s))
                break
        else:
            merged.append(dict(cand))
    return merged


def _suppress_duplicates(cands: list[dict]) -> list[dict]:
    """Drop a weaker detection that sits (mostly) inside a stronger one of the same kind."""
    order = sorted(range(len(cands)), key=lambda i: -cands[i]["confidence"])
    dropped: set[int] = set()
    for pos, i in enumerate(order):
        if i in dropped:
            continue
        for j in order[pos + 1:]:
            if j in dropped or CATEGORY_OF[cands[i]["label"]] != CATEGORY_OF[cands[j]["label"]]:
                continue
            if cands[i]["confidence"] - cands[j]["confidence"] < 0.05:
                continue
            _, cover = _iou_and_cover(cands[i]["box"], cands[j]["box"])
            if cover >= SAME_OBJECT_COVER:
                dropped.add(j)
    return [c for k, c in enumerate(cands) if k not in dropped]


# ── Evidence ───────────────────────────────────────────────────────────────

def _picture_evidence(mask: np.ndarray, box: tuple[int, int, int, int],
                      picture: np.ndarray | None) -> tuple[bool, float, float]:
    """(is a picture, share of the box labelled picture, share of the surrounding ring)."""
    if picture is None:
        return False, 0.0, 0.0
    x, y, bw, bh = box
    region = picture[max(0, y):y + bh, max(0, x):x + bw] > 0
    box_share = float(region.mean()) if region.size else 0.0
    r = max(MIN_RING_PX, int(round(RING_FRAC * max(bw, bh))))
    k = np.ones((2 * r + 1, 2 * r + 1), np.uint8)
    ring = (cv2.dilate(mask.astype(np.uint8), k) > 0) & ~mask
    ring_share = float((picture[ring] > 0).mean()) if ring.any() else 0.0
    return (box_share >= PICTURE_BOX_SHARE or ring_share >= PICTURE_RING_SHARE), box_share, ring_share


def _bottom_edge(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Columns the mask occupies and the lowest row in each."""
    h = mask.shape[0]
    cols = np.nonzero(mask.any(axis=0))[0]
    if cols.size == 0:
        return cols, cols
    bottoms = h - 1 - np.argmax(mask[::-1, cols], axis=0)
    return cols, bottoms


def _share_below(cols: np.ndarray, bottoms: np.ndarray, other: np.ndarray, reach: int) -> float:
    """Share of the bottom-edge columns with `other` within `reach` rows beneath."""
    if cols.size == 0:
        return 0.0
    h = other.shape[0]
    cum = np.vstack([np.zeros((1, other.shape[1]), np.int32), np.cumsum(other.astype(np.int32), axis=0)])
    lo = np.minimum(bottoms + 1, h)
    hi = np.minimum(bottoms + reach, h - 1) + 1
    count = cum[hi, cols] - cum[lo, cols]
    return float((count > 0).mean())


def _floor_contact(mask: np.ndarray, floor: np.ndarray | None, shape: tuple[int, int],
                   reach_frac: float = CONTACT_REACH_FRAC,
                   min_share: float = MIN_CONTACT_SHARE) -> dict[str, Any]:
    h, w = shape
    cols, bottoms = _bottom_edge(mask)
    if cols.size == 0:
        return {"status": "none", "row": None}
    reach = max(MIN_REACH_PX, int(round(reach_frac * h)))
    edge_share = float((bottoms >= h - 2).mean())
    row = int(np.percentile(bottoms, 85))
    if floor is None:
        return {"status": "unknown", "row": row, "edge_share": round(edge_share, 2)}
    share = _share_below(cols, bottoms, floor, reach)
    if share >= min_share:
        return {"status": "seen", "row": row, "share": round(share, 2)}
    if edge_share >= MIN_CONTACT_SHARE:
        return {"status": "frame_edge", "row": h - 1, "share": round(edge_share, 2)}
    return {"status": "none", "row": row, "share": round(share, 2)}


def _contour(mask: np.ndarray) -> list[list[int]]:
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    c = max(contours, key=cv2.contourArea)
    eps = 0.015 * cv2.arcLength(c, True)
    approx = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
    if len(approx) > MAX_POLYGON_POINTS:
        step = int(np.ceil(len(approx) / MAX_POLYGON_POINTS))
        approx = approx[::step]
    return [[int(x), int(y)] for x, y in approx]


# ── Entry point ────────────────────────────────────────────────────────────

def detect_room_objects(
    size: tuple[int, int],
    items: Sequence[ElementBox],
    yolo: Sequence[Any],
    *,
    picture_mask: np.ndarray | None = None,
    floor_mask: np.ndarray | None = None,
    quality: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], np.ndarray]:
    """Existing objects with a verdict each, plus a per-pixel kind map."""
    iw, ih = int(size[0]), int(size[1])
    shape = (ih, iw)
    kind_map = np.zeros(shape, dtype=np.uint8)
    status = (quality or {}).get("status", "ok")
    min_conf = {"ok": MIN_PHYSICAL_CONFIDENCE, "low": MIN_PHYSICAL_CONFIDENCE_LOW_RES,
                "too_small": MIN_PHYSICAL_CONFIDENCE_TINY}.get(status, MIN_PHYSICAL_CONFIDENCE)
    floor = (floor_mask > 0) if floor_mask is not None and floor_mask.shape == shape else None
    picture = picture_mask if picture_mask is not None and picture_mask.shape == shape else None

    cands = [c for c in _suppress_duplicates(_merge(_candidates(items, yolo, shape)))
             if c["mask"].sum() >= MIN_OBJECT_FRACTION * iw * ih]
    cands.sort(key=lambda c: int(c["mask"].sum()), reverse=True)
    cands = cands[:MAX_OBJECTS]

    # First pass: pictures and floor contact. A second pass resolves "base hidden
    # behind another object" once every object's own contact is known.
    for c in cands:
        c["category"] = CATEGORY_OF[c["label"]]
        c["picture"], c["box_share"], c["ring_share"] = _picture_evidence(c["mask"], c["box"], picture)
        plant = c["category"] == PLANT
        c["contact"] = _floor_contact(c["mask"], floor, shape,
                                      PLANT_REACH_FRAC if plant else CONTACT_REACH_FRAC,
                                      MIN_CONTACT_SHARE_PLANT if plant else MIN_CONTACT_SHARE)
    for i, c in enumerate(cands):
        if c["picture"] or c["contact"]["status"] in ("seen", "frame_edge"):
            continue
        cols, bottoms = _bottom_edge(c["mask"])
        reach = max(MIN_REACH_PX, int(round(CONTACT_REACH_FRAC * ih)))
        best, best_share = None, 0.0
        for j, o in enumerate(cands):
            if j == i or o["picture"]:
                continue
            share = _share_below(cols, bottoms, o["mask"] & ~c["mask"], reach)
            if share > best_share:
                best, best_share = j, share
        if best is not None and best_share >= MIN_OCCLUDED_SHARE:
            c["contact"] = {"status": "occluded", "row": c["contact"].get("row"),
                            "share": round(best_share, 2), "_by": best}

    objects: list[dict[str, Any]] = []
    for c in cands:
        reasons: list[str] = []
        contact = c["contact"]
        grounded = contact["status"] in ("seen", "frame_edge", "occluded")
        if c["picture"]:
            kind = KIND_PICTURE
            reasons.append("It lies inside a painting, poster or mirror, so it is wall decoration, not a floor object.")
        elif grounded:
            if c["confidence"] >= min_conf:
                kind = KIND_PHYSICAL
            else:
                kind = KIND_UNCERTAIN
                reasons.append(f"Detection confidence {c['confidence']:.2f} is below {min_conf:.2f}.")
            if contact["status"] == "occluded":
                reasons.append("Its base is hidden behind another object, so its floor position is estimated.")
            elif contact["status"] == "frame_edge":
                reasons.append("It runs past the bottom of the photo, so its front edge is estimated.")
        elif contact["status"] == "unknown":
            if c["category"] in FLOOR_STANDING and c["confidence"] >= MIN_CONFIDENCE_NO_FLOOR:
                kind = KIND_PHYSICAL
                reasons.append("The floor was not found in this photo, so this object's position is a rough estimate.")
            else:
                kind = KIND_UNCERTAIN
                reasons.append("The floor was not found, so it cannot be told whether this object stands on it.")
        elif c["category"] in FLOOR_STANDING:
            kind = KIND_UNCERTAIN
            reasons.append("No floor contact was seen: it may be a picture, mounted on the wall, or hidden.")
        else:
            kind = KIND_ELEVATED
            reasons.append("It does not stand on the floor (hanging, mounted or on a surface).")
        if status != "ok" and kind in (KIND_PHYSICAL, KIND_UNCERTAIN):
            reasons.append("Low-resolution photo: the outline is coarse.")

        mask = c["mask"]
        ys, xs = np.nonzero(mask)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        entry = {
            "label": c["label"], "category": c["category"], "kind": kind,
            "blocks_floor": kind == KIND_PHYSICAL,
            "confidence": round(c["confidence"], 2),
            "sources": c["sources"],
            "box": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0},
            "polygon": _contour(mask),
            "floor_contact": {k: v for k, v in contact.items() if not k.startswith("_")},
            "reasons": reasons,
            "reliability": "ok" if status == "ok" else "low_resolution",
            "_by": contact.get("_by"), "_mask": mask,
        }
        objects.append(entry)

    for i, o in enumerate(objects, start=1):
        o["id"] = f"O{i}"
    for o in objects:
        by = o.pop("_by")
        if by is not None and by < len(objects):
            o["floor_contact"]["occluded_by"] = objects[by]["id"]
    # Paint lowest priority first so physical wins where masks overlap.
    for kind in (KIND_PICTURE, KIND_UNCERTAIN, KIND_ELEVATED, KIND_PHYSICAL):
        for o in objects:
            if o["kind"] == kind:
                kind_map[o["_mask"]] = KIND_CODE[kind]
    for o in objects:
        o.pop("_mask")
    return objects, kind_map
