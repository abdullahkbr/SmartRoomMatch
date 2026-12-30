"""Room Analyser — strict structural zones."""

import logging
from dataclasses import dataclass, field
from typing import Final

import cv2
import numpy as np

from app.cv.scene_elements import merge_furniture
from app.cv.zones import MAX_ZONES, downsample_mask, split_rectangles

logger = logging.getLogger(__name__)

# ── Overlay colours (BGR) ──────────────────────────────────────────────────
CLR_FLOOR     = (144, 238, 144)   # light green
CLR_FLOOR_ESTIMATED = (0, 165, 255)  # orange: a guess, not a detection
CLR_WALL      = (255,   0,   0)   # blue
CLR_WINDOW    = (  0, 255, 255)   # yellow
CLR_DOOR      = (  0,   0, 255)   # red (blocked)
CLR_PLACEABLE = (  0, 255,   0)   # green
CLR_BLOCKED   = (  0,   0, 255)   # red

ALPHA_FLOOR     = 0.18
ALPHA_WALL      = 0.15
ALPHA_WINDOW    = 0.35
ALPHA_DOOR      = 0.28
ALPHA_PLACEABLE = 0.25
ALPHA_BLOCKED   = 0.22

FONT            = cv2.FONT_HERSHEY_SIMPLEX
LABEL_THICKNESS = 2
LABEL_PAD       = 6


@dataclass
class RegionBox:
    x: int
    y: int
    w: int
    h: int
    #: Stable zone id ("Z1", "Z2", ...) for placeable spaces; None elsewhere.
    id: str | None = None
    #: For placeable spaces: "strict" (clear floor that passed every test) or
    #: "fallback" (bare floor minus named objects, used when none did).
    method: str | None = None
    #: What the region is called, for furniture ("Couch", "wardrobe").
    label: str | None = None
    #: Which detector found it: "segmentation", "classical", "yolo" ...
    source: str | None = None
    confidence: float | None = None

    def to_dict(self):
        out = {"x": self.x, "y": self.y, "w": self.w, "h": self.h}
        if self.id is not None:
            out["id"] = self.id
        if self.label is not None:
            out["label"] = self.label
        if self.source is not None:
            out["source"] = self.source
        if self.confidence is not None:
            out["confidence"] = round(float(self.confidence), 2)
        return out

    @property
    def area(self):
        return self.w * self.h

    @property
    def center(self):
        return (self.x + self.w // 2, self.y + self.h // 2)


@dataclass
class RoomRegions:
    floor:            RegionBox | None = None
    walls:            list[RegionBox]  = field(default_factory=list)
    windows:          list[RegionBox]  = field(default_factory=list)
    doors:            list[RegionBox]  = field(default_factory=list)
    #: Candidates that failed a cross-check (a "window" that is wall, a "door"
    #: that is not door-shaped): reported, never made into an opening.
    uncertain_windows: list[RegionBox] = field(default_factory=list)
    uncertain_doors:   list[RegionBox] = field(default_factory=list)
    placeable_spaces: list[RegionBox]  = field(default_factory=list)
    blocked_zones:    list[RegionBox]  = field(default_factory=list)
    # Pixel masks (not serialised in summary()) — used by FloorMetrology.
    floor_mask:       object | None    = None
    placeable_masks:  list             = field(default_factory=list)
    # All open floor as one mask, before it was split into zones. Free-space
    # measurement wants the whole area, not one rectangle of it.
    placeable_mask:   object | None    = None
    floor_source:     str              = "classical"
    #: Which detector each element came from, e.g. {"windows": "segmentation"}.
    sources:          dict             = field(default_factory=dict)
    #: Existing furniture from YOLO and the segmentation, one entry per object.
    furniture:        list             = field(default_factory=list)
    #: The masks the overlay was painted from; measurement reads the same ones.
    window_mask:      object | None    = None
    door_mask:        object | None    = None
    wall_mask:        object | None    = None
    furniture_mask:   object | None    = None

    @property
    def floor_estimated(self) -> bool:
        return self.floor_source == "estimated"

    def summary(self):
        return {
            "floor_detected":        self.floor is not None and not self.floor_estimated,
            "floor_estimated":       self.floor_estimated,
            "floor_source":          self.floor_source,
            "sources":               dict(self.sources),
            "furniture":             list(self.furniture),
            "wall_count":            len(self.walls),
            "window_count":          len(self.windows),
            "door_count":            len(self.doors),
            "placeable_space_count": len(self.placeable_spaces),
            "blocked_zone_count":    len(self.blocked_zones),
            "floor":                 self.floor.to_dict() if self.floor else None,
            "walls":                 [r.to_dict() for r in self.walls],
            "windows":               [r.to_dict() for r in self.windows],
            "doors":                 [r.to_dict() for r in self.doors],
            "uncertain_windows":     [r.to_dict() for r in self.uncertain_windows],
            "uncertain_doors":       [r.to_dict() for r in self.uncertain_doors],
            "placeable_spaces":      [r.to_dict() for r in self.placeable_spaces],
            "blocked_zones":         [r.to_dict() for r in self.blocked_zones],
        }


class RoomAnalyser:
    """Analyses a room image and paints region overlays."""

    def __init__(self, max_zones: int = MAX_ZONES) -> None:
        #: Configurable cap (Settings.MAX_EMPTY_ZONES); every zone that passes
        #: the size thresholds is kept up to it.
        self._max_zones = max(1, int(max_zones))

    def analyse(
        self,
        image: np.ndarray,
        object_boxes: list[RegionBox] | None = None,
        object_polygons: list | None = None,
        semantic=None,
        object_labels: list[str] | None = None,
    ) -> tuple[np.ndarray, RoomRegions]:
        """Detect room regions."""
        h, w    = image.shape[:2]
        annotated = image.copy()
        regions   = RoomRegions()
        object_boxes = object_boxes or []

        sem = semantic if (semantic is not None and getattr(semantic, "usable", False)) else None
        sources: dict[str, str] = {}

        if sem is not None and sem.floor_ok:
            floor_mask = sem.floor_mask
            floor_box = _mask_box(floor_mask)
            floor_source = "segmentation"
        else:
            floor_mask, floor_box, floor_source = self._detect_floor_sourced(image, h, w)
        sources["floor"] = floor_source

        # Walls
        wall_masks, wall_boxes = [], []
        if sem is not None and sem.walls:
            wall_masks = [b.mask for b in sem.walls]
            wall_boxes = [RegionBox(b.x, b.y, b.w, b.h, label="wall", source="segmentation")
                          for b in sem.walls]
            sources["walls"] = "segmentation"
        else:
            wall_masks, wall_boxes = self._detect_walls(image, h, w, floor_box)
            sources["walls"] = "classical"

        # Windows
        uncertain_windows: list[RegionBox] = []
        wall_union = None
        if sem is not None and sem.walls:
            wall_union = np.zeros((h, w), dtype=np.uint8)
            for b in sem.walls:
                if b.mask is not None and b.mask.shape == (h, w):
                    wall_union[b.mask > 0] = 1
        if sem is not None and sem.windows:
            window_masks = [b.mask for b in sem.windows]
            window_boxes = [RegionBox(b.x, b.y, b.w, b.h, label="window", source="segmentation",
                                      confidence=b.confidence)
                            for b in sem.windows]
            sources["windows"] = "segmentation"
        else:
            window_masks, window_boxes = self._detect_windows(image, h, w)
            # Tall glazing the strict rules above miss (floor-length or arched
            # windows split into panes by dark bars), added alongside them.
            for box in glazing_windows(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), window_boxes):
                mask = np.zeros((h, w), dtype=np.uint8)
                mask[box.y:box.y + box.h, box.x:box.x + box.w] = 255
                window_masks.append(mask)
                window_boxes.append(box)
            for b in window_boxes:
                b.source = "classical"
            # Brightness alone made a lit wall or a poster a "window". Where the
            # segmentation says the candidate is wall, it is not glass.
            window_masks, window_boxes, uncertain_windows = vet_classical_windows(
                window_masks, window_boxes, wall_union)
            sources["windows"] = "classical"

        # Doors
        uncertain_doors: list[RegionBox] = []
        if sem is not None and sem.doors:
            door_masks = [b.mask for b in sem.doors]
            door_boxes = [RegionBox(b.x, b.y, b.w, b.h, label="door", source="segmentation",
                                    confidence=b.confidence)
                          for b in sem.doors]
            weak = [i for i, b in enumerate(door_boxes) if (b.confidence or 0.0) < DOOR_SOLO_CONFIDENCE]
            if weak:
                _, corroboration = self._detect_doors(image, h, w, wall_boxes, floor_box)
                dropped = [i for i in weak
                           if not any(_box_iou(door_boxes[i], c) >= DOOR_AGREE_IOU for c in corroboration)]
                uncertain_doors += [door_boxes[i] for i in dropped]
                door_masks = [m for i, m in enumerate(door_masks) if i not in dropped]
                door_boxes = [b for i, b in enumerate(door_boxes) if i not in dropped]
            sources["doors"] = "segmentation"
        else:
            door_masks, door_boxes = self._detect_doors(image, h, w, wall_boxes, floor_box)
            # The wall between two windows is framed by their edges and reads
            # as a door panel; a doorway is not squeezed between two windows.
            kept = [i for i, d in enumerate(door_boxes) if not door_between_windows(d, window_boxes, w)]
            if sem is not None and sem.not_door_mask is not None:
                # The model says this is furniture, a mirror or a picture.
                kept = [i for i in kept if not _mostly_covered(door_boxes[i], sem.not_door_mask)]
            door_masks = [door_masks[i] for i in kept]
            door_boxes = [door_boxes[i] for i in kept]
            for b in door_boxes:
                b.source = "classical"
                b.confidence = CLASSICAL_DOOR_CONFIDENCE
            if sem is not None:
                labelled = [RegionBox(u.x, u.y, u.w, u.h) for u in getattr(sem, "uncertain_doors", [])]
                agreed = [i for i, d in enumerate(door_boxes)
                          if any(_box_iou(d, u) >= DOOR_AGREE_IOU for u in labelled)]
                uncertain_doors += [d for i, d in enumerate(door_boxes) if i not in agreed]
                door_masks = [door_masks[i] for i in agreed]
                door_boxes = [door_boxes[i] for i in agreed]
            sources["doors"] = "classical"
        if sem is not None:
            # Door-labelled regions that were not door-shaped or did not reach the floor.
            uncertain_doors += [
                RegionBox(b.x, b.y, b.w, b.h, label="door", source="segmentation", confidence=b.confidence)
                for b in getattr(sem, "uncertain_doors", [])]

        # Structural cleanup: a wall must not be mostly a door or window
        if sources["walls"] == "classical":
            wall_masks, wall_boxes = self._subtract_overlaps(
                wall_masks, wall_boxes, door_boxes + window_boxes, iou_limit=0.35
            )
            for b in wall_boxes:
                b.source = "classical"

        # Existing furniture: YOLO names what COCO knows; the segmentation adds
        # what it does not (wardrobe, bookcase, cabinet, rug-side tables).
        furniture_mask = None
        furniture: list[dict] = []
        if sem is not None:
            labels = list(object_labels or [])
            yolo = [
                (labels[i] if i < len(labels) else "object", (b.x, b.y, b.w, b.h))
                for i, b in enumerate(object_boxes)
            ]
            furniture = merge_furniture(sem.items, yolo)
            furniture_mask = sem.item_mask((h, w))
            sources["furniture"] = "yolo+segmentation"
        else:
            labels = list(object_labels or [])
            furniture = [
                {"label": labels[i] if i < len(labels) else "object",
                 "x": b.x, "y": b.y, "w": b.w, "h": b.h, "source": "yolo"}
                for i, b in enumerate(object_boxes)
            ]
            sources["furniture"] = "yolo"

        block_masks, block_boxes   = self._detect_blocked(h, w, window_boxes, door_boxes, object_boxes, floor_box)
        place_masks, place_boxes, open_mask = self._detect_placeable(
            image, h, w, floor_mask, block_boxes, object_boxes=object_boxes,
            object_polygons=object_polygons, extra_occupied=furniture_mask,
        )

        # Paint overlays bottom-up
        if floor_mask is not None:
            floor_colour = CLR_FLOOR_ESTIMATED if floor_source == "estimated" else CLR_FLOOR
            annotated = _paint_mask(annotated, floor_mask, floor_colour, ALPHA_FLOOR)
        for m in wall_masks:
            annotated = _paint_mask(annotated, m, CLR_WALL, ALPHA_WALL)
        for m in door_masks:
            annotated = _paint_mask(annotated, m, CLR_DOOR, ALPHA_DOOR)
        for m in place_masks:
            annotated = _paint_mask(annotated, m, CLR_PLACEABLE, ALPHA_PLACEABLE)
        for m in block_masks:
            annotated = _paint_mask(annotated, m, CLR_BLOCKED, ALPHA_BLOCKED)
        for m in window_masks:
            annotated = _paint_mask(annotated, m, CLR_WINDOW, ALPHA_WINDOW)

        # Draw boxes + labels
        if floor_box:
            if floor_source == "estimated":
                # Drawn as a guess: orange, and named as one.
                _draw_label_safe(annotated, floor_box, CLR_FLOOR_ESTIMATED,
                                 "Floor (estimated)", h, w, at_corner=True)
            else:
                _draw_label_safe(annotated, floor_box, CLR_FLOOR, "Floor", h, w, at_corner=True)
        for box in wall_boxes:
            _draw_box(annotated, box, CLR_WALL, thickness=2)
            _draw_label_safe(annotated, box, CLR_WALL, "Wall", h, w, at_corner=True)
        for box in window_boxes:
            _draw_box(annotated, box, CLR_WINDOW, thickness=3)
            _draw_label_safe(annotated, box, CLR_WINDOW, "Window (avoid)", h, w, at_corner=True)
        for box in door_boxes:
            _draw_box(annotated, box, CLR_DOOR, thickness=3)
            _draw_label_safe(annotated, box, CLR_DOOR, "Door (Blocked)", h, w, at_corner=True)
        for idx, (box, m) in enumerate(zip(place_boxes, place_masks)):
            # Draw precise polygon contour overlay
            contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            overlay = annotated.copy()
            cv2.drawContours(overlay, contours, -1, CLR_PLACEABLE, -1)
            annotated = cv2.addWeighted(overlay, ALPHA_PLACEABLE, annotated, 1 - ALPHA_PLACEABLE, 0)
            # Draw green contour border
            cv2.drawContours(annotated, contours, -1, CLR_PLACEABLE, 2, cv2.LINE_AA)
            # Every zone is labelled: a shopper comparing spaces needs to
            # know which is which, and the numbers match the 3D room view.
            _draw_label_safe(annotated, box, CLR_PLACEABLE, f"Zone {idx + 1}", h, w, at_center=True)
        for box in block_boxes:
            _draw_box(annotated, box, CLR_BLOCKED, thickness=2)
            _draw_label_safe(annotated, box, CLR_BLOCKED, "Blocked zone", h, w, at_corner=True)


        regions.floor_source     = floor_source
        regions.sources          = sources
        regions.furniture        = furniture
        regions.furniture_mask   = furniture_mask
        regions.window_mask      = _union(window_masks, h, w)
        regions.door_mask        = _union(door_masks, h, w)
        regions.wall_mask        = _union(wall_masks, h, w)
        regions.floor            = floor_box
        regions.walls            = wall_boxes
        regions.windows          = window_boxes
        regions.doors            = door_boxes
        regions.uncertain_windows = uncertain_windows
        regions.uncertain_doors   = uncertain_doors
        regions.placeable_spaces = place_boxes
        regions.blocked_zones    = block_boxes
        regions.floor_mask       = floor_mask
        regions.placeable_masks  = place_masks
        regions.placeable_mask   = open_mask

        logger.info(
            "Room analysis: floor=%s walls=%d windows=%d doors=%d placeable=%d blocked=%d",
            floor_source if floor_box else "no",
            len(wall_boxes), len(window_boxes), len(door_boxes), len(place_boxes), len(block_boxes),
        )
        return annotated, regions

    def _detect_floor(self, image, h, w):
        mask, box, _ = self._detect_floor_sourced(image, h, w)
        return mask, box

    def _detect_floor_sourced(self, image, h, w):
        """Classical floor plus where it came from."""
        floor_min_y = int(h * 0.55)
        search_top = floor_min_y
        roi = image[search_top:, :]

        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        roi_lab = lab[search_top:, :].astype(np.float32)
        seed = lab[int(h * 0.88):h, int(w * 0.15):int(w * 0.85)].astype(np.float32)
        seed_mean = seed.reshape(-1, 3).mean(axis=0)
        seed_std = float(seed.reshape(-1, 3).std())
        colour_dist = np.linalg.norm(roi_lab - seed_mean, axis=2)

        L = roi_lab[:, :, 0]
        blur = cv2.GaussianBlur(L, (25, 25), 0)
        homogeneous = np.abs(L - blur) < 30
        similar_colour = colour_dist < max(34, min(62, 28 + seed_std * 0.35))
        floor_candidate = np.logical_and(homogeneous, similar_colour).astype(np.uint8) * 255

        k = cv2.getStructuringElement(cv2.MORPH_RECT, (31, 21))
        floor_candidate = cv2.morphologyEx(floor_candidate, cv2.MORPH_CLOSE, k)
        floor_candidate = cv2.morphologyEx(floor_candidate, cv2.MORPH_OPEN,  k)

        n, labels, stats, _ = cv2.connectedComponentsWithStats(floor_candidate, connectivity=8)
        best_lbl, best_area = -1, 0
        for lbl in range(1, n):
            a = stats[lbl, cv2.CC_STAT_AREA]
            y = stats[lbl, cv2.CC_STAT_TOP] + search_top
            bh = stats[lbl, cv2.CC_STAT_HEIGHT]
            bw = stats[lbl, cv2.CC_STAT_WIDTH]
            touches_bottom = (y + bh) >= int(h * 0.96)
            wide_enough = bw >= int(w * 0.18)
            if touches_bottom and wide_enough and a > best_area:
                best_area, best_lbl = a, lbl

        # If no confident component is found, keep the floor conservative and low.
        if best_lbl == -1 or best_area < h * w * 0.05:
            fallback_y = int(h * 0.62)
            mask = np.zeros((h, w), dtype=np.uint8)
            mask[fallback_y:, :] = 255
            return mask, RegionBox(0, fallback_y, w, h - fallback_y, source="estimated"), "estimated"

        roi_mask = (labels == best_lbl).astype(np.uint8) * 255
        full     = np.zeros((h, w), dtype=np.uint8)
        full[search_top:, :] = roi_mask

        x  = int(stats[best_lbl, cv2.CC_STAT_LEFT])
        y  = max(int(stats[best_lbl, cv2.CC_STAT_TOP]) + search_top, floor_min_y)
        bw = int(stats[best_lbl, cv2.CC_STAT_WIDTH])
        full[:y, :] = 0
        
        # Ensure the mask is filled down to the bottom for any columns that are part of the floor
        for col in range(x, x + bw):
            col_pixels = full[y:h, col]
            if np.any(col_pixels > 0):
                first_idx = np.argmax(col_pixels > 0) + y
                full[first_idx:h, col] = 255

        ys, xs = np.where(full > 0)
        if len(xs) == 0:
            fallback_y = int(h * 0.62)
            full[fallback_y:, :] = 255
            return full, RegionBox(0, fallback_y, w, h - fallback_y, source="estimated"), "estimated"

        x0, x1 = int(xs.min()), int(xs.max())
        y0 = max(int(ys.min()), floor_min_y)
        return full, RegionBox(x0, y0, x1 - x0 + 1, h - y0, source="classical"), "classical"

    def _detect_walls(self, image, h, w, floor_box=None):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 40, 110)
        wall_bottom = min(
            floor_box.y if floor_box else int(h * 0.62),
            int(h * 0.68),
        )

        # Soften edges so hanging coats / frames don't shatter wall planes
        edge_dil = cv2.dilate(edges, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
        inv = cv2.bitwise_not(edge_dil)
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (31, 21))
        inv = cv2.morphologyEx(inv, cv2.MORPH_CLOSE, k)
        inv = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
        inv[wall_bottom:, :] = 0
        inv[: max(int(h * 0.02), 4), :] = 0

        n, labels, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
        candidates = []

        for lbl in range(1, n):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area < h * w * 0.05:
                continue
            x = int(stats[lbl, cv2.CC_STAT_LEFT])
            y = int(stats[lbl, cv2.CC_STAT_TOP])
            bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
            bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])

            if bw < w * 0.14 or bh < h * 0.10:
                continue
            if y + bh > wall_bottom + int(h * 0.02):
                continue
            # Tall thin strip → door / wardrobe, not a wall plane
            if bh / max(bw, 1) > 3.2 and bw < w * 0.22:
                continue

            mask = (labels == lbl).astype(np.uint8) * 255
            ys, xs = np.where(mask > 0)
            if len(xs) == 0:
                continue

            edge_density = float(edges[mask > 0].mean()) / 255.0
            if edge_density > 0.18:
                continue

            roi = image[mask > 0]
            if roi.size == 0:
                continue
            color_std = float(roi.std())
            if color_std > 58:
                continue

            gray_roi = gray[mask > 0]
            if float(gray_roi.std()) > 48:
                continue

            cy = float(ys.mean())
            if cy > wall_bottom * 0.95:
                continue

            score = (
                (area / (h * w)) * 8
                + (bw / w) * 4
                + max(0, 0.18 - edge_density) * 18
                + max(0, 58 - color_std) / 12
            )
            candidates.append((mask, RegionBox(x, y, bw, bh), score))

        candidates.sort(key=lambda c: c[2], reverse=True)
        filtered = self._nms_regions(candidates, iou_threshold=0.40)[:2]

        # Fallback: left / right wall bands if ≥ 55% of pixels are low-edge
        if not filtered:
            band_top = int(h * 0.06)
            band_bot = wall_bottom
            band_h = band_bot - band_top
            if band_h > h * 0.15:
                for x0, x1, side in (
                    (0, int(w * 0.42), "left"),
                    (int(w * 0.58), w, "right"),
                    (int(w * 0.15), int(w * 0.85), "center"),
                ):
                    region_edges = edges[band_top:band_bot, x0:x1]
                    region_gray = gray[band_top:band_bot, x0:x1]
                    if region_edges.size == 0:
                        continue
                    edge_density = float(region_edges.mean()) / 255.0
                    lum_std = float(region_gray.std())
                    # Center band is stricter (avoid marking whole room as wall)
                    max_edge = 0.11 if side == "center" else 0.16
                    max_std = 34 if side == "center" else 42
                    if edge_density <= max_edge and lum_std <= max_std:
                        mask = np.zeros((h, w), dtype=np.uint8)
                        mask[band_top:band_bot, x0:x1] = 255
                        bw = x1 - x0
                        score = (1.0 - edge_density) * 10 + (bw / w) * 3
                        candidates.append(
                            (mask, RegionBox(x0, band_top, bw, band_h), score)
                        )
                candidates.sort(key=lambda c: c[2], reverse=True)
                filtered = self._nms_regions(candidates, iou_threshold=0.35)[:2]

        if not filtered:
            return [], []
        m, b = zip(*filtered)
        return list(m), list(b)

    def _detect_windows(self, image, h, w):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        floor_cut = int(h * 0.72)

        otsu_thresh, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        # Require high absolute brightness — windows are light sources / sky
        thresholds = sorted({
            max(int(otsu_thresh * 1.10), 175),
            max(int(otsu_thresh * 1.25), 200),
            210,
        })

        all_candidates = []

        for thresh_val in thresholds:
            _, bright = cv2.threshold(gray, thresh_val, 255, cv2.THRESH_BINARY)
            bright[floor_cut:, :] = 0

            k = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
            bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, k)
            bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, k)

            contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < h * w * 0.010 or area > h * w * 0.15:
                    continue

                x, y, bw, bh = cv2.boundingRect(cnt)
                aspect = bw / max(bh, 1)
                if not (0.45 < aspect < 3.2):
                    continue
                if bw > w * 0.40 or bh > h * 0.42:
                    continue
                if bw < w * 0.04 or bh < h * 0.04:
                    continue

                # Contained in wall — not an image-border light leak
                edges_touched = sum([
                    x <= 3,
                    y <= 3,
                    (x + bw) >= w - 3,
                    (y + bh) >= h - 3,
                ])
                if edges_touched >= 2:
                    continue

                center_y = y + bh / 2.0
                if center_y > h * 0.50:
                    continue
                # Must not reach floor band
                if (y + bh) > int(h * 0.68):
                    continue

                rect_area = bw * bh
                rectangularity = area / rect_area if rect_area else 0
                if rectangularity < 0.55:
                    continue

                roi_gray = gray[y:y + bh, x:x + bw]
                if roi_gray.size == 0:
                    continue
                region_mean = float(roi_gray.mean())
                if region_mean < 170:
                    continue

                roi_bgr = image[y:y + bh, x:x + bw]
                color_std = float(roi_bgr.std())
                if color_std > 55:
                    continue  # curtains / patterned fabric / posters

                # Local wall contrast: window must be brighter than surroundings
                pad = max(8, min(bw, bh) // 4)
                x0 = max(0, x - pad)
                y0 = max(0, y - pad)
                x1 = min(w, x + bw + pad)
                y1 = min(h, y + bh + pad)
                surround = gray[y0:y1, x0:x1].copy()
                # Punch out the candidate interior
                sy0, sy1 = y - y0, y - y0 + bh
                sx0, sx1 = x - x0, x - x0 + bw
                surround[sy0:sy1, sx0:sx1] = 0
                ring = surround[surround > 0]
                if ring.size < 20:
                    continue
                contrast = region_mean - float(ring.mean())
                if contrast < 25:
                    continue

                # Optional frame hint: border edges ≥ interior edges
                edges = cv2.Canny(gray, 60, 150)
                border = np.zeros_like(roi_gray, dtype=np.uint8)
                border[:3, :] = 1
                border[-3:, :] = 1
                border[:, :3] = 1
                border[:, -3:] = 1
                interior = 1 - border
                e_roi = edges[y:y + bh, x:x + bw]
                border_e = float(e_roi[border > 0].mean()) if border.any() else 0
                interior_e = float(e_roi[interior > 0].mean()) if interior.any() else 0
                frame_bonus = 1.5 if border_e > interior_e * 1.15 else 0.0

                score = (
                    rectangularity * 6
                    + min(region_mean / 40.0, 5)
                    + min(contrast / 15.0, 4)
                    + max(0, 55 - color_std) / 12
                    + (1.0 - center_y / h) * 2
                    + frame_bonus
                )

                mask = np.zeros((h, w), dtype=np.uint8)
                cv2.drawContours(mask, [cnt], -1, 255, -1)
                all_candidates.append((mask, RegionBox(x, y, bw, bh), score))

        all_candidates.sort(key=lambda c: c[2], reverse=True)
        filtered = self._nms_regions(all_candidates, iou_threshold=0.30)[:2]
        if filtered:
            m, b = zip(*filtered)
            return list(m), list(b)
        return [], []

    def _detect_placeable(self, image, h, w, floor_mask, blocked_boxes,
                          object_boxes=None, object_polygons=None, extra_occupied=None):
        if floor_mask is None:
            return [], [], None

        object_boxes = object_boxes or []
        gray  = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 40, 130)

        # ── Detect occupied regions (person / large objects) ──────────
        occupancy = self._occupancy_from_objects(h, w, object_polygons, object_boxes)
        if occupancy is None:
            # Nothing was detected, so fall back to guessing from the photo.
            occupancy = self._build_occupancy_mask(image, h, w, edges)
        blocked_mask = np.zeros((h, w), dtype=np.uint8)
        for box in blocked_boxes:
            x0 = max(box.x, 0)
            y0 = max(box.y, 0)
            x1 = min(box.x + box.w, w)
            y1 = min(box.y + box.h, h)
            blocked_mask[y0:y1, x0:x1] = 255

        footprints = self._occupancy_from_objects(h, w, object_polygons, object_boxes)
        if footprints is not None:
            blocked_mask[footprints > 0] = 255
        # Furniture the segmentation found and YOLO has no class for (a
        # wardrobe, a bookcase) blocks floor exactly as a named object does.
        if extra_occupied is not None and extra_occupied.shape == blocked_mask.shape:
            blocked_mask[extra_occupied > 0] = 255

        # ── Sliding window over floor area ────────────────────────────
        cell_h = max(h // 16, 12)
        cell_w = max(w // 16, 12)

        open_mask = np.zeros((h, w), dtype=np.uint8)
        EDGE_THRESHOLD    = 0.15
        OCCUPANCY_THRESHOLD = 0.35

        for y0 in range(0, h, cell_h // 2):
            for x0 in range(0, w, cell_w // 2):
                y1 = min(y0 + cell_h, h)
                x1 = min(x0 + cell_w, w)

                # Must be on the floor
                if floor_mask[y0:y1, x0:x1].mean() < 80:
                    continue

                # Must not overlap a blocked area such as a door, window path,
                # or an already detected object.
                if blocked_mask[y0:y1, x0:x1].mean() > 10:
                    continue

                # Must have low edge density
                if edges[y0:y1, x0:x1].mean() / 255.0 > EDGE_THRESHOLD:
                    continue

                # Must NOT be mostly occupied by a person/object
                if occupancy[y0:y1, x0:x1].mean() / 255.0 > OCCUPANCY_THRESHOLD:
                    continue

                open_mask[y0:y1, x0:x1] = 255

        open_mask = cv2.bitwise_and(open_mask, floor_mask)
        open_mask[blocked_mask > 0] = 0

        k_merge = cv2.getStructuringElement(
            cv2.MORPH_RECT, (max(cell_w // 2, 3), max(cell_h // 2, 3)))
        k_clean = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (10, 10))
        open_mask = cv2.morphologyEx(open_mask, cv2.MORPH_CLOSE, k_merge)
        open_mask = cv2.morphologyEx(open_mask, cv2.MORPH_OPEN,  k_clean)

        min_zone_area = int(h * w * 0.004)

        # Specks below the minimum are noise, not floor anyone could use.
        n, labels, stats, _ = cv2.connectedComponentsWithStats(open_mask, connectivity=8)
        for lbl in range(1, n):
            if stats[lbl, cv2.CC_STAT_AREA] < min_zone_area:
                open_mask[labels == lbl] = 0

        masks, boxes = self._split_zones(open_mask, min_zone_area, cell_w, cell_h)

        # If no placeable space is detected but we have a floor, choose the
        # largest remaining open floor component after blocked zones are removed.
        if not masks:
            fallback_open = floor_mask.copy()
            fallback_open[blocked_mask > 0] = 0
            k_safe = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
            fallback_open = cv2.morphologyEx(fallback_open, cv2.MORPH_OPEN, k_safe)
            n2, labels2, stats2, _ = cv2.connectedComponentsWithStats(fallback_open, connectivity=8)
            best_lbl, best_area = -1, 0
            for lbl in range(1, n2):
                area = stats2[lbl, cv2.CC_STAT_AREA]
                if area > best_area:
                    best_lbl, best_area = lbl, area
            if best_lbl != -1 and best_area >= int(h * w * 0.01):
                mask = (labels2 == best_lbl).astype(np.uint8) * 255
                x = int(stats2[best_lbl, cv2.CC_STAT_LEFT])
                y = int(stats2[best_lbl, cv2.CC_STAT_TOP])
                bw = int(stats2[best_lbl, cv2.CC_STAT_WIDTH])
                bh = int(stats2[best_lbl, cv2.CC_STAT_HEIGHT])
                masks.append(mask)
                boxes.append(RegionBox(x, y, bw, bh, id="Z1", method="fallback"))
                open_mask = mask

        return masks, boxes, open_mask

    def _split_zones(self, open_mask, min_zone_area, cell_w, cell_h):
        """Open floor -> separate rectangular zones, largest first, ids Z1..Zn."""
        h, w = open_mask.shape[:2]
        cell_px = max(4, min(cell_w, cell_h) // 4)
        grid = downsample_mask(open_mask, cell_px)
        if grid.size == 0:
            return [], []
        min_cells = max(1, int(np.ceil(min_zone_area / float(cell_px * cell_px))))
        # A zone narrower than half a sliding-window cell is a corridor
        # between obstacles, not somewhere to stand furniture.
        min_side = max(2, int(np.ceil(min(cell_w, cell_h) / 2.0 / cell_px)))
        rects = split_rectangles(
            grid, min_area_cells=min_cells, min_side_cells=min_side,
            gap_cells=1, max_count=getattr(self, "_max_zones", MAX_ZONES),
        )

        masks, boxes = [], []
        for idx, rect in enumerate(rects):
            x, y = rect.left * cell_px, rect.top * cell_px
            bw = min(rect.width * cell_px, w - x)
            bh = min(rect.height * cell_px, h - y)
            mask = np.zeros((h, w), dtype=np.uint8)
            mask[y:y + bh, x:x + bw] = 255
            masks.append(mask)
            boxes.append(RegionBox(int(x), int(y), int(bw), int(bh), id=f"Z{idx + 1}", method="strict"))
        return masks, boxes

    def _occupancy_from_objects(self, h, w, polygons, boxes):
        """Occupied floor, taken from what was actually detected."""
        drawn = 0
        mask = np.zeros((h, w), dtype=np.uint8)
        for polygon in polygons or ():
            if polygon is None or len(polygon) < 3:
                continue
            cv2.fillPoly(mask, [np.array(polygon, dtype=np.int32)], 255)
            drawn += 1
        if drawn == 0:
            # No outlines available — box footprints are coarse but honest.
            for box in boxes or ():
                x0, y0 = max(box.x, 0), max(box.y, 0)
                x1, y1 = min(box.x + box.w, w), min(box.y + box.h, h)
                if x1 > x0 and y1 > y0:
                    mask[y0:y1, x0:x1] = 255
                    drawn += 1
        if drawn == 0:
            return None
        return mask

    def _build_occupancy_mask(self, image, h, w, edges):
        """Builds a mask indicating where large foreground objects (people, furniture) are present."""
        # Method: detect regions that are darker than the background
        # (people wearing dark clothes, furniture) using LAB luminance
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        L   = lab[:, :, 0].astype(np.float32)

        # Background luminance estimate = upper percentile of the image
        bg_luminance = np.percentile(L, 85)

        # Foreground: significantly darker than background
        foreground = (L < bg_luminance * 0.75).astype(np.uint8) * 255

        # Also include high-edge-density regions (furniture legs, objects)
        edge_dense = (edges > 0).astype(np.uint8) * 255

        # Combine
        combined = cv2.bitwise_or(foreground, edge_dense)

        # Dilate to fill gaps
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        combined = cv2.dilate(combined, k, iterations=1)

        return combined

    def _detect_doors(self, image, h, w, wall_boxes, floor_box=None):
        floor_y = floor_box.y if floor_box else int(h * 0.65)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)
        sobel_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        abs_sx = np.uint8(np.clip(np.abs(sobel_x), 0, 255))

        candidates = []

        def _validate_door(x, y, dw, dh, score_base=0):
            aspect_h = dh / max(dw, 1)
            if not (1.7 < aspect_h < 4.2):
                return None
            if dh < h * 0.20 or dh > h * 0.70:
                return None
            if dw < w * 0.06 or dw > w * 0.22:
                return None
            # Door head should not sit at absolute image top (ceiling)
            if y < h * 0.04:
                return None

            bottom = y + dh
            # Must meet the floor band
            if abs(bottom - floor_y) > h * 0.06 and bottom < floor_y - h * 0.02:
                return None
            if bottom < floor_y - h * 0.08:
                return None
            if bottom > min(h - 1, floor_y + int(h * 0.12)):
                return None

            # Reject image-border strips
            margin = max(int(w * 0.015), 4)
            if x <= margin and dw < w * 0.12:
                return None
            if (x + dw) >= (w - margin) and dw < w * 0.12:
                return None
            if x <= margin and (x + dw) >= (w - margin):
                return None

            region = gray[y:y + dh, x:x + dw]
            if region.size == 0:
                return None
            reg_mean = float(region.mean())
            reg_std = float(region.std())

            # Bright + flat → window, not door
            if reg_mean > 185 and reg_std < 22:
                return None
            if reg_mean > 210:
                return None

            # Wall-above contrast
            lintel_h = max(int(dh * 0.08), 8)
            wall_y0 = max(0, y - lintel_h)
            contrast = 0.0
            if y - wall_y0 >= 4:
                wall_above = float(gray[wall_y0:y, x:x + dw].mean())
                contrast = abs(reg_mean - wall_above)
                if contrast < 8:
                    return None

            # Vertical frames stronger than interior
            frame_w = max(dw // 7, 3)
            lx0 = max(0, x)
            lx1 = min(w, x + frame_w)
            rx0 = max(0, x + dw - frame_w)
            rx1 = min(w, x + dw)
            left_strip = float(abs_sx[y:y + dh, lx0:lx1].mean()) if lx1 > lx0 else 0
            right_strip = float(abs_sx[y:y + dh, rx0:rx1].mean()) if rx1 > rx0 else 0
            cx0 = x + dw // 3
            cx1 = x + 2 * dw // 3
            interior = float(abs_sx[y:y + dh, cx0:cx1].mean()) if cx1 > cx0 else 0
            frame_strength = max(left_strip, right_strip)
            if frame_strength < 8:
                return None
            if frame_strength < interior * 1.05 and min(left_strip, right_strip) < interior:
                return None

            # Uniform-ish panel (closed door) OR darker opening
            if reg_std > 55 and reg_mean > 110:
                return None  # busy furniture texture

            score = (
                score_base
                + min(aspect_h, 3.5) / 3.5 * 4
                + (bottom / h) * 3
                + min(contrast, 60) / 12
                + min(frame_strength, 50) / 18
                + (dh / h) * 3
                + (2 if reg_mean < 100 else 0)  # open doorway bonus
            )
            mask = np.zeros((h, w), dtype=np.uint8)
            cv2.rectangle(mask, (x, y), (x + dw, y + dh), 255, -1)
            return (mask, RegionBox(x, y, dw, dh), score)

        # ── Strategy A: Vertical frame-pair detection ──────────────
        wall_zone = abs_sx[:floor_y, :]
        col_strength = wall_zone.sum(axis=0).astype(np.float64)
        if col_strength.max() > 0:
            avg_col = float(col_strength.mean())
            strong_cols = np.where(col_strength > avg_col * 2.8)[0]
            if len(strong_cols) > 0:
                groups = []
                start = prev = int(strong_cols[0])
                for c in strong_cols[1:]:
                    c = int(c)
                    if c - prev > 4:
                        groups.append((start, prev))
                        start = c
                    prev = c
                groups.append((start, prev))

                min_door_w = int(w * 0.06)
                max_door_w = int(w * 0.22)
                for i, (lx0, lx1) in enumerate(groups):
                    left_x = (lx0 + lx1) // 2
                    for j, (rx0, rx1) in enumerate(groups):
                        if j <= i:
                            continue
                        right_x = (rx0 + rx1) // 2
                        door_w = right_x - left_x
                        if door_w < min_door_w or door_w > max_door_w:
                            continue
                        for door_h_pct in (0.55, 0.45, 0.35):
                            door_h = int(h * door_h_pct)
                            if door_h < h * 0.20:
                                continue
                            door_y = floor_y - door_h
                            if door_y < int(h * 0.04):
                                continue
                            region = gray_blur[door_y:floor_y, left_x:right_x]
                            if region.size == 0:
                                continue
                            if float(region.std()) > 42:
                                continue
                            result = _validate_door(left_x, door_y, door_w, door_h, score_base=3)
                            if result:
                                candidates.append(result)

        # ── Strategy B: Dark open doorway ──────────────────────────
        adaptive = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, 51, 5,
        )
        k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 18))
        adaptive = cv2.morphologyEx(adaptive, cv2.MORPH_CLOSE, k_close)
        k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        adaptive = cv2.morphologyEx(adaptive, cv2.MORPH_OPEN, k_open)

        contours, _ = cv2.findContours(adaptive, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < h * w * 0.012 or area > h * w * 0.18:
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            if (y + bh) < floor_y - h * 0.06:
                continue
            aspect_h = bh / max(bw, 1)
            if not (1.7 < aspect_h < 4.2):
                continue
            if bw > w * 0.22 or bw < w * 0.06:
                continue
            region_mean = float(gray[y:y + bh, x:x + bw].mean())
            if region_mean > 95:
                continue  # open doorway must be dark
            rect_area = bw * bh
            rectangularity = area / rect_area if rect_area else 0
            if rectangularity < 0.45:
                continue
            result = _validate_door(x, y, bw, bh, score_base=4)
            if result:
                candidates.append(result)

        # ── Strategy C: closed wood-tone panels (NARROW range only) ─
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        # Tight wood range only — avoids matching grey walls / furniture
        wood = cv2.inRange(hsv, np.array([8, 40, 40]), np.array([28, 200, 190]))
        k_c = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 18))
        wood = cv2.morphologyEx(wood, cv2.MORPH_CLOSE, k_c)
        wood = cv2.morphologyEx(wood, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
        contours, _ = cv2.findContours(wood, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < h * w * 0.015 or area > h * w * 0.14:
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            result = _validate_door(x, y, bw, bh, score_base=1)
            if result:
                candidates.append(result)

        filtered = self._nms_regions(candidates, iou_threshold=0.35)[:2]
        if filtered:
            m, b = zip(*filtered)
            return list(m), list(b)
        return [], []

    def _nms_regions(self, candidates, iou_threshold=0.30):
        """Non-maximum suppression for region candidates. candidates: list of (mask, RegionBox, score), sorted by score descending."""
        if not candidates:
            return []

        # Ensure highest score first
        candidates = sorted(candidates, key=lambda c: c[2], reverse=True)

        kept = []
        for mask, box, score in candidates:
            overlap = False
            for _, kept_box in kept:
                x1 = max(box.x, kept_box.x)
                y1 = max(box.y, kept_box.y)
                x2 = min(box.x + box.w, kept_box.x + kept_box.w)
                y2 = min(box.y + box.h, kept_box.y + kept_box.h)
                if x2 > x1 and y2 > y1:
                    inter = (x2 - x1) * (y2 - y1)
                    a1 = box.w * box.h
                    a2 = kept_box.w * kept_box.h
                    union = a1 + a2 - inter
                    if union > 0 and inter / union > iou_threshold:
                        overlap = True
                        break
            if not overlap:
                kept.append((mask, box))
        return kept

    def _box_iou(self, a: RegionBox, b: RegionBox) -> float:
        x1 = max(a.x, b.x)
        y1 = max(a.y, b.y)
        x2 = min(a.x + a.w, b.x + b.w)
        y2 = min(a.y + a.h, b.y + b.h)
        if x2 <= x1 or y2 <= y1:
            return 0.0
        inter = (x2 - x1) * (y2 - y1)
        union = a.w * a.h + b.w * b.h - inter
        return inter / union if union > 0 else 0.0

    def _subtract_overlaps(self, masks, boxes, others, iou_limit=0.35):
        """Drop wall regions that heavily overlap doors/windows."""
        if not boxes or not others:
            return masks, boxes
        kept_m, kept_b = [], []
        for mask, box in zip(masks, boxes):
            if any(self._box_iou(box, other) >= iou_limit for other in others):
                continue
            kept_m.append(mask)
            kept_b.append(box)
        return kept_m, kept_b

    def _detect_blocked(self, h, w, window_boxes, door_boxes, object_boxes, floor_box):
        candidates = []
        floor_y = floor_box.y if floor_box else int(h * 0.72)

        def add_box(x, y, bw, bh):
            x0 = max(int(x), 0)
            y0 = max(int(y), 0)
            x1 = min(int(x + bw), w)
            y1 = min(int(y + bh), h)
            if x1 <= x0 or y1 <= y0:
                return
            if (x1 - x0) * (y1 - y0) < h * w * 0.015:
                return
            mask = np.zeros((h, w), dtype=np.uint8)
            mask[y0:y1, x0:x1] = 255
            candidates.append((mask, RegionBox(x0, y0, x1 - x0, y1 - y0), 1))

        for wb in window_boxes:
            # Only mark blocked zone directly below the window on the floor
            y_top = max(wb.y + wb.h, floor_y)
            y_bot = min(y_top + int(h * 0.12), h)  # small strip below window
            x_lo  = max(wb.x, 0)
            x_hi  = min(wb.x + wb.w, w)
            add_box(x_lo, y_top, x_hi - x_lo, y_bot - y_top)

        for db in door_boxes:
            pad_x = int(db.w * 0.20)
            x_lo = db.x - pad_x
            x_hi = db.x + db.w + pad_x
            y_top = max(floor_y, db.y + int(db.h * 0.75))
            add_box(x_lo, y_top, x_hi - x_lo, h - y_top)

        for ob in object_boxes:
            # Mark object footprints that touch the floor band.
            # Use a lower area floor than windows/doors so chairs/plants count.
            obj_bottom = ob.y + ob.h
            if obj_bottom < floor_y - int(h * 0.05):
                continue  # object is entirely above the floor, skip
            y_top = max(ob.y, floor_y - int(h * 0.02))
            y_bot = min(obj_bottom + int(h * 0.02), h)
            if y_bot <= y_top:
                continue
            x0 = max(int(ob.x), 0)
            y0 = max(int(y_top), 0)
            x1 = min(int(ob.x + ob.w), w)
            y1 = min(int(y_bot), h)
            if x1 <= x0 or y1 <= y0:
                continue
            if (x1 - x0) * (y1 - y0) < h * w * 0.004:
                continue
            mask = np.zeros((h, w), dtype=np.uint8)
            mask[y0:y1, x0:x1] = 255
            candidates.append((mask, RegionBox(x0, y0, x1 - x0, y1 - y0), 1))

        filtered = self._nms_regions(candidates, iou_threshold=0.45)
        if filtered:
            m, b = zip(*filtered[:4])
            return list(m), list(b)
        return [], []


# ── Tall glazing ──────────────────────────────────────────────────────────

#: Brightness a pane must reach (also at least this much above Otsu's split).
GLAZING_MIN_BRIGHT = 170
#: A pane: at least this share of the image, at most this share of its width.
GLAZING_MIN_PANE_FRAC = 0.0006
GLAZING_MAX_PANE_W_FRAC = 0.15
#: Panes are glass rectangles: filled, and not wider than they are tall
#: (wide, short bright blobs are floor reflections or skylight on a floor).
GLAZING_MIN_FILL = 0.6
GLAZING_MAX_ASPECT = 1.25
#: Panes of one window: side by side within this gap (share of image
#: width), or stacked within this gap (share of image height).
GLAZING_GAP_X_FRAC = 0.04
GLAZING_GAP_Y_FRAC = 0.06
#: A window: this many panes, this tall (share of image height), with bars
#: between the panes at least this much darker than the glass.
GLAZING_MIN_PANES = 3
GLAZING_MIN_H_FRAC = 0.20
GLAZING_BAR_CONTRAST = 40
#: Most windows reported per photo by this check.
GLAZING_MAX = 4
#: The panes stop at the frame: each window is widened by this share of the
#: image width (and height) to cover it.
GLAZING_FRAME_FRAC = 0.03


def glazing_windows(gray: np.ndarray, existing: list | None = None) -> list[RegionBox]:
    """Windows made of several bright panes separated by dark glazing bars."""
    try:
        return _glazing_windows(gray, existing or [])
    except Exception as exc:
        logger.warning("Glazing window check failed (non-fatal): %s", exc)
        return []


def _glazing_windows(gray: np.ndarray, existing: list) -> list[RegionBox]:
    h, w = gray.shape[:2]
    otsu, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thresh = max(GLAZING_MIN_BRIGHT, int(otsu * 1.3))
    _, bright = cv2.threshold(gray, thresh, 255, cv2.THRESH_BINARY)
    n, _, stats, _ = cv2.connectedComponentsWithStats(bright)

    panes = []
    for x, y, bw, bh, area in stats[1:]:
        if area < h * w * GLAZING_MIN_PANE_FRAC or bw > w * GLAZING_MAX_PANE_W_FRAC:
            continue
        if area / float(bw * bh) < GLAZING_MIN_FILL or bw > bh * GLAZING_MAX_ASPECT:
            continue
        panes.append((int(x), int(y), int(bw), int(bh)))
    if len(panes) < GLAZING_MIN_PANES:
        return []

    # Group panes that line up: same column and close vertically, or side
    # by side and close horizontally.
    parent = list(range(len(panes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    gap_x, gap_y = w * GLAZING_GAP_X_FRAC, h * GLAZING_GAP_Y_FRAC
    for i, (ax, ay, aw, ah) in enumerate(panes):
        for j in range(i + 1, len(panes)):
            bx, by, bw, bh = panes[j]
            x_overlap = min(ax + aw, bx + bw) - max(ax, bx)
            y_overlap = min(ay + ah, by + bh) - max(ay, by)
            x_gap = max(ax, bx) - min(ax + aw, bx + bw)
            y_gap = max(ay, by) - min(ay + ah, by + bh)
            if (x_overlap > 0 and y_gap <= gap_y) or (y_overlap > 0 and x_gap <= gap_x):
                parent[find(i)] = find(j)

    groups: dict[int, list] = {}
    for i, pane in enumerate(panes):
        groups.setdefault(find(i), []).append(pane)

    found: list[tuple[float, RegionBox]] = []
    for members in groups.values():
        if len(members) < GLAZING_MIN_PANES:
            continue
        x0 = min(m[0] for m in members); y0 = min(m[1] for m in members)
        x1 = max(m[0] + m[2] for m in members); y1 = max(m[1] + m[3] for m in members)
        if y1 - y0 < h * GLAZING_MIN_H_FRAC:
            continue
        glass = np.zeros((y1 - y0, x1 - x0), dtype=bool)
        for mx, my, mw, mh in members:
            glass[my - y0:my - y0 + mh, mx - x0:mx - x0 + mw] = True
        roi = gray[y0:y1, x0:x1]
        bars = roi[~glass]
        if bars.size == 0:
            continue
        glass_mean, bar_mean = float(roi[glass].mean()), float(bars.mean())
        if glass_mean - bar_mean < GLAZING_BAR_CONTRAST:
            continue
        px, py = int(w * GLAZING_FRAME_FRAC), int(h * GLAZING_FRAME_FRAC)
        x0, y0 = max(0, x0 - px), max(0, y0 - py)
        x1, y1 = min(w, x1 + px), min(h, y1 + py)
        box = RegionBox(int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        if any(_overlap_frac(box, e) > 0.3 for e in existing):
            continue
        found.append((len(members), box))

    found.sort(key=lambda t: (-t[0], t[1].x))
    return [b for _, b in found[:GLAZING_MAX]]


def door_between_windows(door, windows: list, image_w: int) -> bool:
    """A 'door' that is really the wall between two windows, or mostly glass."""
    if not windows:
        return False
    if any(_overlap_frac(door, win) > 0.3 for win in windows):
        return True
    near = image_w * 0.05
    d0, d1 = door.x, door.x + door.w

    def beside(win) -> bool:
        return min(door.y + door.h, win.y + win.h) - max(door.y, win.y) > 0.3 * door.h

    left = any(beside(win) and abs((win.x + win.w) - d0) <= near for win in windows)
    right = any(beside(win) and abs(win.x - d1) <= near for win in windows)
    return left and right


def _overlap_frac(a, b) -> float:
    """Share of `a`'s area that `b` covers."""
    ix = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    iy = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    if ix <= 0 or iy <= 0 or a.w <= 0 or a.h <= 0:
        return 0.0
    return (ix * iy) / float(a.w * a.h)


WINDOW_WALL_MAX_SHARE: Final[float] = 0.60
#: A window is set in a wall: at least this share of the ring around its box
#: should be wall too. (A "window" floating over the floor or furniture is not.)
WINDOW_MIN_RING_WALL: Final[float] = 0.25
CLASSICAL_WINDOW_CONFIDENCE: Final[tuple[float, float, float]] = (0.25, 0.30, 0.40)
CLASSICAL_DOOR_CONFIDENCE: Final[float] = 0.30
#: A door the segmentation labelled with less probability than this stands only
#: if the edge-based door detector finds one that overlaps it this much.
DOOR_SOLO_CONFIDENCE: Final[float] = 0.55
DOOR_AGREE_IOU: Final[float] = 0.30


def _box_iou(a: RegionBox, b: RegionBox) -> float:
    x0, y0 = max(a.x, b.x), max(a.y, b.y)
    x1, y1 = min(a.x + a.w, b.x + b.w), min(a.y + a.h, b.y + b.h)
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    union = a.w * a.h + b.w * b.h - inter
    return inter / union if union > 0 else 0.0


def _box_share(mask: np.ndarray, box: RegionBox) -> float:
    """Share of the box's pixels that are set in `mask` (0 for an empty box)."""
    region = mask[max(0, box.y):box.y + box.h, max(0, box.x):box.x + box.w]
    return float((region > 0).mean()) if region.size else 0.0


def _ring_share(mask: np.ndarray, box: RegionBox) -> float | None:
    """Share of the ring around the box that is set in `mask`; None if it has no pixels."""
    h, w = mask.shape[:2]
    pad = max(6, int(0.15 * max(box.w, box.h)))
    x0, y0 = max(0, box.x - pad), max(0, box.y - pad)
    x1, y1 = min(w, box.x + box.w + pad), min(h, box.y + box.h + pad)
    ring = np.ones((y1 - y0, x1 - x0), dtype=bool)
    ring[max(0, box.y - y0):max(0, box.y + box.h - y0), max(0, box.x - x0):max(0, box.x + box.w - x0)] = False
    if not ring.any():
        return None
    return float((mask[y0:y1, x0:x1][ring] > 0).mean())


def vet_classical_windows(masks, boxes, wall_union):
    """Split classical window candidates into (masks, boxes) to keep and boxes to doubt."""
    low, mid, high = CLASSICAL_WINDOW_CONFIDENCE
    kept_masks, kept_boxes, doubtful = [], [], []
    for mask, box in zip(masks, boxes):
        if wall_union is None:
            box.confidence = low
            kept_masks.append(mask)
            kept_boxes.append(box)
            continue
        inside = _box_share(wall_union, box)
        ring = _ring_share(wall_union, box)
        if inside >= WINDOW_WALL_MAX_SHARE or (ring is not None and ring < WINDOW_MIN_RING_WALL):
            box.confidence = low
            doubtful.append(box)
            continue
        box.confidence = high if inside < 0.2 else mid
        kept_masks.append(mask)
        kept_boxes.append(box)
    return kept_masks, kept_boxes, doubtful


def _mostly_covered(box: RegionBox, mask: np.ndarray, share: float = 0.5) -> bool:
    region = mask[max(0, box.y):box.y + box.h, max(0, box.x):box.x + box.w]
    return region.size > 0 and float((region > 0).mean()) >= share


def _mask_box(mask) -> RegionBox | None:
    """Bounding box of a mask's set pixels, as a RegionBox."""
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    return RegionBox(x0, y0, x1 - x0 + 1, y1 - y0 + 1, source="segmentation")


def _union(masks, h, w):
    """All of a list of masks as one uint8 mask (None when there are none)."""
    if not masks:
        return None
    out = np.zeros((h, w), dtype=np.uint8)
    for m in masks:
        if m is not None and m.shape[:2] == (h, w):
            out[m > 0] = 255
    return out


def _paint_mask(image, mask, colour, alpha):
    overlay  = image.copy()
    coloured = np.full_like(image, colour, dtype=np.uint8)
    overlay[mask > 0] = cv2.addWeighted(image, 1 - alpha, coloured, alpha, 0)[mask > 0]
    return overlay


def _draw_box(image, box: RegionBox, colour: tuple, thickness: int = 2):
    cv2.rectangle(
        image,
        (box.x, box.y),
        (box.x + box.w, box.y + box.h),
        colour, thickness, cv2.LINE_AA,
    )


def _draw_label_safe(
    image,
    box: RegionBox,
    colour: tuple,
    label: str,
    img_h: int,
    img_w: int,
    at_corner: bool = False,
    at_center: bool = False,
):
    """Draw label, guaranteed to stay within image bounds."""
    scale = max(img_w / 1800, 0.44)
    (tw, th), baseline = cv2.getTextSize(label, FONT, scale, LABEL_THICKNESS)

    if at_center:
        cx, cy = box.center
        lx = cx - tw // 2
        ly = cy + th // 2
    else:
        # Top-left corner of box
        lx = box.x
        ly = box.y - LABEL_PAD - 2
        if ly - th - LABEL_PAD < 0:
            # Flip below the box top edge if no room above
            ly = box.y + th + LABEL_PAD + 4

    # Hard-clamp inside image
    lx = max(LABEL_PAD, min(lx, img_w - tw - LABEL_PAD * 2 - 4))
    ly = max(th + LABEL_PAD + 2, min(ly, img_h - baseline - LABEL_PAD))

    # Background pill
    cv2.rectangle(
        image,
        (lx - LABEL_PAD, ly - th - LABEL_PAD),
        (lx + tw + LABEL_PAD, ly + baseline + 2),
        (20, 20, 20), -1,
    )
    # Colour accent bar
    cv2.rectangle(
        image,
        (lx - LABEL_PAD,     ly - th - LABEL_PAD),
        (lx - LABEL_PAD + 4, ly + baseline + 2),
        colour, -1,
    )
    cv2.putText(image, label, (lx, ly), FONT, scale,
                (255, 255, 255), LABEL_THICKNESS, cv2.LINE_AA)


def append_legend(image: np.ndarray, floor_estimated: bool = False) -> np.ndarray:
    """The image with a colour key on a strip BELOW it."""
    h, w = image.shape[:2]
    entries = [
        ("Floor (estimated)", CLR_FLOOR_ESTIMATED) if floor_estimated else ("Floor", CLR_FLOOR),
        ("Wall",            CLR_WALL),
        ("Window (avoid)",  CLR_WINDOW),
        ("Door",            CLR_DOOR),
        ("Furniture here",  CLR_PLACEABLE),
        ("Blocked zone",    CLR_BLOCKED),
    ]
    scale = max(w / 1600, 0.45)
    (_, text_h), baseline = cv2.getTextSize("Ag", FONT, scale, 1)
    row_h = text_h + baseline + 12
    gap = int(24 * scale) + 14
    radius = max(5, text_h // 2)

    # Lay the entries out left to right, wrapping onto a new row at the edge.
    placed, x, row = [], 10, 0
    for label, colour in entries:
        (tw, _), _ = cv2.getTextSize(label, FONT, scale, 1)
        need = radius * 2 + 8 + tw + gap
        if x + need > w and x > 10:
            x, row = 10, row + 1
        placed.append((x, row, label, colour))
        x += need
    strip = np.full((10 + (row + 1) * row_h, w, 3), (24, 24, 24), dtype=np.uint8)
    for px, prow, label, colour in placed:
        cy = 5 + prow * row_h + row_h // 2
        cv2.circle(strip, (px + radius, cy), radius, colour, -1, cv2.LINE_AA)
        cv2.putText(strip, label, (px + radius * 2 + 8, cy + text_h // 2), FONT, scale,
                    (225, 225, 225), 1, cv2.LINE_AA)
    return np.vstack([image, strip])
