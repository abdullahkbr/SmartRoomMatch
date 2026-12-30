"""ArUco Marker Detector Reused from the SmartRoomMatch project (MarkerDetector class)."""

import logging
from dataclasses import dataclass, field

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Same dictionary as used by generate_marker.py in the project
ARUCO_DICT = cv2.aruco.DICT_4X4_50

# Visual style for drawn markers
MARKER_COLOR   = (0, 255, 0)    # BGR green for detected markers
MARKER_ID_COLOR = (0, 200, 255) # BGR yellow for ID text
AXIS_COLOR     = (255, 0, 0)    # BGR blue for corner axis lines
LINE_THICKNESS = 3


@dataclass
class MarkerResult:
    found: bool
    count: int
    ids: list[int] = field(default_factory=list)
    # Per-marker info (corners as [[x,y], ...] per marker)
    corners: list[list[list[float]]] = field(default_factory=list)


class MarkerDetector:
    """Detects ArUco markers in a room image and draws visual overlays."""

    def __init__(self) -> None:
        self._dictionary = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
        self._parameters = cv2.aruco.DetectorParameters()
        self._detector   = cv2.aruco.ArucoDetector(self._dictionary, self._parameters)

    def detect(self, image: np.ndarray) -> tuple[np.ndarray, MarkerResult]:
        """Parameters image : np.ndarray BGR image (already loaded by the caller via cv2.imread)."""
        annotated = image.copy()
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        corners, ids, rejected = self._detector.detectMarkers(gray)

        if ids is None or len(ids) == 0:
            self._draw_no_marker_watermark(annotated)
            return annotated, MarkerResult(found=False, count=0)

        # Draw detected markers
        cv2.aruco.drawDetectedMarkers(annotated, corners, ids)
        self._draw_marker_details(annotated, corners, ids)

        result = MarkerResult(
            found=True,
            count=len(ids),
            ids=ids.flatten().tolist(),
            corners=[c[0].tolist() for c in corners],
        )

        logger.info("Detected %d ArUco marker(s): IDs %s", result.count, result.ids)
        return annotated, result

    # ── Drawing helpers ──────────────────────────────────────────────────

    def _draw_marker_details(
        self, image: np.ndarray, corners: tuple, ids: np.ndarray
    ) -> None:
        """Draw ID label and corner highlights for each detected marker."""
        for i, corner_set in enumerate(corners):
            pts = corner_set[0].astype(int)
            marker_id = int(ids[i][0])

            # Draw filled corner dots
            for pt in pts:
                cv2.circle(image, tuple(pt), 6, MARKER_COLOR, -1)

            # Draw bounding box
            cv2.polylines(image, [pts], isClosed=True, color=MARKER_COLOR, thickness=LINE_THICKNESS)

            # Compute center for ID label
            cx = int(pts[:, 0].mean())
            cy = int(pts[:, 1].mean())

            # Draw semi-transparent label background
            label = f"ID:{marker_id}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
            cv2.rectangle(
                image,
                (cx - tw // 2 - 4, cy - th - 4),
                (cx + tw // 2 + 4, cy + 4),
                (0, 0, 0),
                -1,
            )
            cv2.putText(
                image, label,
                (cx - tw // 2, cy),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                MARKER_ID_COLOR, 2, cv2.LINE_AA,
            )

    def _draw_no_marker_watermark(self, image: np.ndarray) -> None:
        """Overlay a subtle 'No markers detected' note on the processed image."""
        h, w = image.shape[:2]
        text = "No ArUco markers detected"
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
        x = (w - tw) // 2
        y = h - 30
        cv2.putText(
            image, text, (x, y),
            cv2.FONT_HERSHEY_SIMPLEX, 0.9,
            (80, 80, 255), 2, cv2.LINE_AA,
        )
