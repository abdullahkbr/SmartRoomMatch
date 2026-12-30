"""Overlay Renderer — draws the final ScenePipeline items list onto an image."""

import logging

import cv2

logger = logging.getLogger(__name__)

FONT = cv2.FONT_HERSHEY_SIMPLEX
BOX_THICKNESS = 2
LABEL_THICKNESS = 1

# BGR colours (OpenCV convention), matching room_analyser.py where types overlap.
_TYPE_COLOURS = {
    "wall":      (255,   0,   0),   # blue
    "door":      (  0, 140, 255),   # orange
    "window":    (  0, 255, 255),   # cyan/yellow
    "blocked":   (  0,   0, 255),   # red
    "placeable": (  0, 255,   0),   # green
    "furniture": (165,  35, 142),   # purple
    "object":    (165,  35, 142),   # purple (fallback for generic objects)
    "human":     (  0, 215, 255),   # gold — humans stand out from furniture
}
_DEFAULT_COLOUR = (200, 200, 200)  # grey fallback for unknown types


def _hex_to_bgr(hex_colour: str):
    """Convert '#RRGGBB' to an OpenCV BGR tuple. Returns None on bad input."""
    try:
        h = hex_colour.lstrip("#")
        if len(h) != 6:
            return None
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
        return (b, g, r)
    except Exception:
        return None


def draw_overlay(image_path: str, items: list[dict], output_path: str) -> None:
    """Draws bounding boxes + labels for each item onto the image at `image_path` and writes the result to `output_path`."""
    try:
        image = cv2.imread(image_path)
        if image is None:
            logger.warning("draw_overlay: could not read image at %s", image_path)
            return

        h, w = image.shape[:2]

        for item in items or []:
            try:
                box = item.get("box")
                if not box or len(box) != 4:
                    continue
                x, y, bw, bh = [int(round(v)) for v in box]
                x1, y1 = max(0, x), max(0, y)
                x2, y2 = min(w, x + bw), min(h, y + bh)
                if x2 <= x1 or y2 <= y1:
                    continue

                item_type = str(item.get("type", "")).lower()
                colour = _hex_to_bgr(item.get("color_hex", "")) or _TYPE_COLOURS.get(
                    item_type, _DEFAULT_COLOUR
                )
                label = str(item.get("label") or item_type or "item")

                cv2.rectangle(image, (x1, y1), (x2, y2), colour, BOX_THICKNESS, cv2.LINE_AA)

                scale = max(w / 1800, 0.42)
                (tw, th), baseline = cv2.getTextSize(label, FONT, scale, LABEL_THICKNESS)
                ly = y1 - 6 if y1 - th - 6 >= 0 else y1 + th + 8
                lx = max(2, min(x1, w - tw - 4))
                cv2.rectangle(image, (lx - 2, ly - th - 4), (lx + tw + 2, ly + baseline), (20, 20, 20), -1)
                cv2.putText(image, label, (lx, ly), FONT, scale, (255, 255, 255), LABEL_THICKNESS, cv2.LINE_AA)
            except Exception as exc:
                logger.warning("draw_overlay: skipping malformed item %s: %s", item, exc)
                continue

        cv2.imwrite(output_path, image)
    except Exception as exc:
        logger.warning("draw_overlay failed (non-fatal): %s", exc)
