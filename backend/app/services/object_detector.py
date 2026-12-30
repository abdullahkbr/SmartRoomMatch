"""YOLO Object Detector"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)

ROOM_CLASSES = {
    0:  ("Person",        (  0, 100, 255)),   # orange
    13: ("Bench",         (200, 100,   0)),   # dark cyan
    24: ("Backpack",      (180,   0, 180)),   # purple
    26: ("Handbag",       (180,   0, 180)),   # purple
    28: ("Suitcase",      (100,  50, 200)),   # violet
    39: ("Bottle",        (  0, 200, 200)),   # yellow
    40: ("Wine Glass",    (  0, 200, 200)),   # yellow
    41: ("Cup",           (  0, 200, 200)),   # yellow
    45: ("Bowl",          (  0, 200, 200)),   # yellow
    56: ("Chair",         ( 50, 170, 255)),   # amber
    57: ("Sofa / Couch",  ( 50, 170, 255)),   # amber
    58: ("Potted Plant",  ( 60, 200,  60)),   # green
    59: ("Bed",           (255, 100,   0)),   # blue
    60: ("Dining Table",  (255, 100,   0)),   # blue
    61: ("Toilet",        (180, 180, 180)),   # grey
    62: ("TV / Monitor",  (  0,  80, 200)),   # red
    63: ("Laptop",        (  0,  80, 200)),   # red
    64: ("Mouse",         (  0,  80, 200)),   # red
    65: ("Remote",        (  0,  80, 200)),   # red
    66: ("Keyboard",      (  0,  80, 200)),   # red
    67: ("Cell Phone",    (  0,  80, 200)),   # red
    68: ("Microwave",     (100, 200, 200)),   # light yellow
    69: ("Oven",          (100, 200, 200)),   # light yellow
    71: ("Sink",          (100, 200, 200)),   # light yellow
    72: ("Refrigerator",  (100, 200, 200)),   # light yellow
    73: ("Book",          (150, 150,   0)),   # teal
    74: ("Clock",         (150, 150,   0)),   # teal
    75: ("Vase",          (150, 150,   0)),   # teal
    77: ("Teddy Bear",    (200, 100, 200)),   # pink
}

# Display names for classes YOLO returns but we want renamed
LABEL_OVERRIDES = {
    "couch": "Sofa / Couch",
    "tv":    "TV / Monitor",
    "potted plant": "Potted Plant",
    "cell phone":   "Cell Phone",
}

FONT            = cv2.FONT_HERSHEY_SIMPLEX
LABEL_THICKNESS = 2
BOX_THICKNESS   = 2
CONF_THRESHOLD  = 0.20   # lowered to catch more furniture in cluttered rooms


@dataclass
class DetectedObject:
    label:      str
    confidence: float
    x:          int
    y:          int
    w:          int
    h:          int
    polygon:    list[list[int]] | None = None   # [[x,y], ...] outline of the actual object shape (from YOLO segmentation), None if unavailable

    def to_dict(self):
        return {
            "label":      self.label,
            "confidence": round(self.confidence, 2),
            "x": self.x, "y": self.y,
            "w": self.w, "h": self.h,
            "polygon":    self.polygon,
        }


@dataclass
class ObjectDetectionResult:
    detected: list[DetectedObject] = field(default_factory=list)
    model_used: str = "yolov8n"

    def summary(self):
        labels = [d.label for d in self.detected]
        unique = list(dict.fromkeys(labels))  # preserve order, remove dupes
        return {
            "object_count":    len(self.detected),
            "unique_objects":  unique,
            "objects":         [d.to_dict() for d in self.detected],
        }


class ObjectDetector:
    """Wraps YOLOv8 inference for room object detection."""

    def __init__(self, model_name: str = "yolov8n-seg.pt") -> None:
        self._model_name = model_name
        self._model = None   # loaded lazily on first detect() call

    def _load_model(self):
        if self._model is not None:
            return
        try:
            from ultralytics import YOLO
            self._model = YOLO(self._model_name)
            logger.info("YOLOv8 model '%s' loaded.", self._model_name)
        except ImportError:
            raise RuntimeError(
                "ultralytics is not installed. "
                "Run: pip install ultralytics"
            )
        except Exception as exc:
            raise RuntimeError(f"Failed to load YOLO model: {exc}")

    def detect(self, image: np.ndarray) -> tuple[np.ndarray, ObjectDetectionResult]:
        """Run YOLOv8 on the image, draw labelled boxes, return results."""
        self._load_model()

        annotated = image.copy()
        h, w      = image.shape[:2]
        result    = ObjectDetectionResult(model_used=self._model_name)

        try:
            # Run inference — verbose=False suppresses YOLO's own console output
            predictions = self._model(image, verbose=False, conf=CONF_THRESHOLD)
        except Exception as exc:
            logger.warning("YOLO inference failed: %s", exc)
            return annotated, result

        for pred in predictions:
            if pred.boxes is None:
                continue

            has_masks = pred.masks is not None

            for idx, box in enumerate(pred.boxes):
                cls_id = int(box.cls[0])
                conf   = float(box.conf[0])

                # Only draw classes we care about
                if cls_id not in ROOM_CLASSES:
                    continue

                label_str, colour = ROOM_CLASSES[cls_id]

                # Bounding box coordinates (kept for zone-carving / API compatibility)
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                bw, bh = x2 - x1, y2 - y1

                # Drop tiny noise boxes (often false positives)
                img_area = h * w
                if bw * bh < img_area * 0.001:
                    continue

                # Real object outline from the segmentation mask, when available
                polygon = None
                if has_masks:
                    polygon = self._largest_polygon(pred.masks.xy[idx])

                if polygon is not None and len(polygon) >= 3:
                    pts = np.array(polygon, dtype=np.int32).reshape((-1, 1, 2))
                    overlay = annotated.copy()
                    cv2.fillPoly(overlay, [pts], colour)
                    cv2.addWeighted(overlay, 0.30, annotated, 0.70, 0, annotated)
                    cv2.polylines(annotated, [pts], True, colour, BOX_THICKNESS, cv2.LINE_AA)
                    label_x, label_y = int(pts[:, 0, 0].min()), int(pts[:, 0, 1].min())
                else:
                    # No mask available for this detection — fall back to a box
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), colour, BOX_THICKNESS, cv2.LINE_AA)
                    label_x, label_y = x1, y1

                # Draw label with confidence
                display = f"{label_str} {int(conf * 100)}%"
                self._draw_label(annotated, display, label_x, label_y, colour, w, h)

                result.detected.append(DetectedObject(
                    label=label_str, confidence=conf,
                    x=x1, y=y1, w=bw, h=bh,
                    polygon=[[int(px), int(py)] for px, py in polygon] if polygon is not None else None,
                ))

        logger.info(
            "YOLO detected %d object(s): %s",
            len(result.detected),
            [d.label for d in result.detected],
        )
        return annotated, result

    def detect_objects(
        self,
        image: np.ndarray,
        *,
        class_ids: set[int] | None = None,
        min_area_frac: float = 0.008,
    ) -> list[DetectedObject]:
        """Boxes only — used to crop catalog photos. Does not draw or change room analysis."""
        self._load_model()
        h, w = image.shape[:2]
        allowed = class_ids if class_ids is not None else set(ROOM_CLASSES)
        found: list[DetectedObject] = []
        try:
            predictions = self._model(image, verbose=False, conf=CONF_THRESHOLD)
        except Exception as exc:
            logger.warning("YOLO object scan failed: %s", exc)
            return found

        for pred in predictions:
            if pred.boxes is None:
                continue
            for box in pred.boxes:
                cls_id = int(box.cls[0])
                if cls_id not in allowed:
                    continue
                conf = float(box.conf[0])
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                bw, bh = x2 - x1, y2 - y1
                if bw * bh < h * w * min_area_frac:
                    continue
                label_str = ROOM_CLASSES[cls_id][0] if cls_id in ROOM_CLASSES else str(cls_id)
                found.append(DetectedObject(
                    label=label_str, confidence=conf,
                    x=x1, y=y1, w=bw, h=bh,
                ))
        return found

    def _largest_polygon(self, mask_xy: np.ndarray) -> np.ndarray | None:
        """YOLO-seg's mask.xy is already the polygon outline of the segment in pixel coordinates."""
        if mask_xy is None or len(mask_xy) < 3:
            return None
        pts = np.array(mask_xy, dtype=np.float32).reshape((-1, 1, 2))
        epsilon = 0.003 * cv2.arcLength(pts, True)
        simplified = cv2.approxPolyDP(pts, epsilon, True)
        return simplified.reshape((-1, 2))

    def _draw_label(self, image, text, x, y, colour, img_w, img_h):
        scale = max(img_w / 1800, 0.44)
        (tw, th), baseline = cv2.getTextSize(text, FONT, scale, LABEL_THICKNESS)

        # Position label above box; clamp inside image
        lx = max(2, min(x, img_w - tw - 12))
        ly = y - 6
        if ly - th - 6 < 0:
            ly = y + th + 8   # flip below box top if no room above

        ly = max(th + 6, min(ly, img_h - baseline - 2))

        # Background pill
        cv2.rectangle(
            image,
            (lx - 4, ly - th - 5),
            (lx + tw + 4, ly + baseline + 2),
            (20, 20, 20), -1,
        )
        # Colour accent stripe
        cv2.rectangle(
            image,
            (lx - 4, ly - th - 5),
            (lx,     ly + baseline + 2),
            colour, -1,
        )
        cv2.putText(image, text, (lx + 2, ly),
                    FONT, scale, (255, 255, 255), LABEL_THICKNESS, cv2.LINE_AA)

    @property
    def is_available(self) -> bool:
        """Returns True if ultralytics is installed."""
        try:
            import ultralytics  # noqa: F401
            return True
        except ImportError:
            return False
