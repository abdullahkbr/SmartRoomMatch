"""Floor Metrology — measurement of open floor space, with graceful degradation."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, Final, Literal, Sequence

import cv2
import numpy as np

logger = logging.getLogger(__name__)

CalibrationMode = Literal[
    "calibrated_marker",
    "estimated_contextual",
    "uncalibrated_relative",
]

ShapeClass = Literal[
    "Square",
    "Rectangular",
    "Long & Narrow",
    "L-Shaped",
    "Irregular",
    "Undetermined",
]

# ── Tuning constants ────────────────────────────────────────────────────────

#: Resolution of the rectified top-down raster. 2 px/cm = 0.5 cm precision,
#: far finer than the underlying measurement error.
DEFAULT_PX_PER_CM: Final[float] = 2.0

#: Hard cap on the rectified canvas so a near-horizon blow-up cannot allocate
#: gigabytes. 2000 px at 2 px/cm == 10 m, larger than any domestic room.
MAX_CANVAS_PX: Final[int] = 2000

#: Percentile window used to discard points that project towards infinity
#: (pixels at or above the horizon map to unbounded floor coordinates).
HORIZON_CLIP_PERCENTILE: Final[tuple[float, float]] = (0.5, 99.5)

#: A reference object smaller than this fraction of the image dimension is
#: rejected — box-localisation noise of a few pixels would dominate the ratio.
MIN_REFERENCE_EXTENT_RATIO: Final[float] = 0.06

#: Detections below this confidence are never used as a scale anchor.
MIN_REFERENCE_CONFIDENCE: Final[float] = 0.35

#: Assumed confidence for CV-derived candidates (e.g. RoomAnalyser doors) whose
#: dicts carry no `confidence` key.
DEFAULT_HEURISTIC_CONFIDENCE: Final[float] = 0.50

#: Contextual mode is not perspective-corrected, so its error can never
#: honestly be reported below this floor.
MIN_CONTEXTUAL_ERROR_PCT: Final[float] = 25.0
MAX_CONTEXTUAL_ERROR_PCT: Final[float] = 60.0

#: Contextual mode must never claim marker-grade certainty.
MAX_CONTEXTUAL_CONFIDENCE: Final[float] = 0.85

CALIBRATED_ERROR_PCT: Final[float] = 8.0


# ── Reference priors ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class ReferencePrior:
    """A real-world size prior for one recognisable object class."""

    label: str
    dimension: Literal["height", "width"]
    size_cm: float
    tolerance_pct: float
    reliability: float  # 0..1 — how trustworthy this class is as an anchor


REFERENCE_PRIORS: Final[dict[str, ReferencePrior]] = {
    "door":          ReferencePrior("Door",          "height", 205.0,  4.0, 1.00),
    "dining table":  ReferencePrior("Dining Table",  "height",  75.0,  6.0, 0.85),
    "toilet":        ReferencePrior("Toilet",        "height",  78.0,  8.0, 0.80),
    "chair":         ReferencePrior("Chair",         "height",  90.0, 10.0, 0.70),
    "sofa / couch":  ReferencePrior("Sofa / Couch",  "height",  85.0, 12.0, 0.65),
    "refrigerator":  ReferencePrior("Refrigerator",  "height", 175.0, 12.0, 0.65),
    "person":        ReferencePrior("Person",        "height", 170.0, 10.0, 0.60),
    "oven":          ReferencePrior("Oven",          "width",   60.0,  8.0, 0.60),
    "sink":          ReferencePrior("Sink",          "width",   55.0, 12.0, 0.50),
    "microwave":     ReferencePrior("Microwave",     "width",   50.0, 10.0, 0.50),
    "bed":           ReferencePrior("Bed",           "width",  150.0, 20.0, 0.40),
}

#: Alternate spellings that may reach us from YOLO raw names or the AI pipeline.
LABEL_ALIASES: Final[dict[str, str]] = {
    "couch": "sofa / couch",
    "sofa": "sofa / couch",
    "diningtable": "dining table",
    "dining_table": "dining table",
    "fridge": "refrigerator",
    "doorway": "door",
    "interior door": "door",
}


# ── Result containers ──────────────────────────────────────────────────────


@dataclass
class ScaleEstimate:
    """Outcome of contextual scale estimation."""

    cm_per_px: float
    confidence: float
    margin_of_error_pct: float
    source_label: str
    dimension_used: str
    assumed_cm: float
    pixel_extent: float
    candidates_used: int


@dataclass
class RelativeGeometry:
    """Metric-free description of a free-floor region."""

    aspect_ratio: float
    coverage_pct: float
    shape_class: ShapeClass
    longest_axis_px: float
    shortest_axis_px: float
    area_px: int
    solidity: float
    extent: float
    orientation_deg: float


@dataclass
class MetricDimensions:
    """Real-world dimensions of a free-floor region."""

    length_cm: float
    width_cm: float
    area_cm2: float
    margin_of_error_pct: float


@dataclass
class RoomSpaceAnalysis:
    """Unified result across all three calibration modes."""

    calibration_mode: CalibrationMode
    is_metric_reliable: bool
    user_guidance_message: str
    relative: RelativeGeometry | None = None
    dimensions: MetricDimensions | None = None
    scale_reference: ScaleEstimate | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Plain-dict form for the FastAPI response layer."""
        return {
            "calibration_mode": self.calibration_mode,
            "is_metric_reliable": self.is_metric_reliable,
            "user_guidance_message": self.user_guidance_message,
            "relative": None if self.relative is None else {
                "aspect_ratio": round(self.relative.aspect_ratio, 2),
                "coverage_pct": round(self.relative.coverage_pct, 1),
                "shape_class": self.relative.shape_class,
                "longest_axis_px": round(self.relative.longest_axis_px, 1),
                "shortest_axis_px": round(self.relative.shortest_axis_px, 1),
                "area_px": self.relative.area_px,
                "solidity": round(self.relative.solidity, 3),
                "extent": round(self.relative.extent, 3),
                "orientation_deg": round(self.relative.orientation_deg, 1),
            },
            "dimensions": None if self.dimensions is None else {
                "length_cm": round(self.dimensions.length_cm, 1),
                "width_cm": round(self.dimensions.width_cm, 1),
                "area_cm2": round(self.dimensions.area_cm2, 1),
                "margin_of_error_pct": round(self.dimensions.margin_of_error_pct, 1),
            },
            "scale_reference": None if self.scale_reference is None else {
                "source_label": self.scale_reference.source_label,
                "dimension_used": self.scale_reference.dimension_used,
                "assumed_cm": round(self.scale_reference.assumed_cm, 1),
                "pixel_extent": round(self.scale_reference.pixel_extent, 1),
                "cm_per_px": round(self.scale_reference.cm_per_px, 4),
                "confidence": round(self.scale_reference.confidence, 2),
                "candidates_used": self.scale_reference.candidates_used,
            },
            "warnings": list(self.warnings),
        }


# ── Service ────────────────────────────────────────────────────────────────


class FloorMetrology:
    """Measures open floor space, degrading gracefully when no metric anchor is available."""

    def __init__(
        self,
        marker_size_cm: float = 20.0,
        px_per_cm: float = DEFAULT_PX_PER_CM,
    ) -> None:
        if marker_size_cm <= 0:
            raise ValueError("marker_size_cm must be positive.")
        if px_per_cm <= 0:
            raise ValueError("px_per_cm must be positive.")
        self._marker_size_cm = float(marker_size_cm)
        self._px_per_cm = float(px_per_cm)

    def analyze_room_space(
        self,
        room_image: np.ndarray,
        placeable_mask: np.ndarray,
        detected_objects: list[dict[str, Any]],
        *,
        marker_corners: Sequence[Sequence[float]] | None = None,
        floor_mask: np.ndarray | None = None,
    ) -> dict[str, Any]:
        """Entry point."""
        warnings: list[str] = []

        # ── Validate inputs before any measurement ────────────────────
        shape = self._validate_image_shape(room_image)
        if shape is None:
            return self._degenerate(
                "Room image was unreadable, so no spatial analysis was possible.",
                ["Invalid or empty room_image."],
            )
        image_h, image_w = shape

        normalised_mask = self._normalise_mask(placeable_mask, image_h, image_w)
        if normalised_mask is None:
            return self._degenerate(
                "No open floor area was detected in this photo.",
                ["placeable_mask was empty, malformed, or shape-mismatched."],
            )

        # ── Metric-free geometry is computed in every mode ────────────
        relative = self._compute_relative_geometry(
            normalised_mask, floor_mask, image_h, image_w, warnings
        )
        if relative is None:
            return self._degenerate(
                "The detected free area was too small or fragmented to measure.",
                warnings + ["No usable contour in placeable_mask."],
            )

        # ── Route 1: marker present → true metric measurement ─────────
        if self._has_usable_marker(marker_corners):
            calibrated_result = self._try_calibrated(
                normalised_mask, marker_corners, warnings  # type: ignore[arg-type]
            )
            if calibrated_result is not None:
                calibrated, top_down = calibrated_result
                # Shape descriptors are only meaningful after rectification —
                # in image space a rectangular floor area reads as a trapezoid.
                self._apply_rectified_shape(relative, top_down)
                return RoomSpaceAnalysis(
                    calibration_mode="calibrated_marker",
                    is_metric_reliable=True,
                    user_guidance_message=(
                        f"Exact fit verified via marker — open area "
                        f"{calibrated.length_cm / 100:.1f} m x "
                        f"{calibrated.width_cm / 100:.1f} m "
                        f"(+/-{calibrated.margin_of_error_pct:.0f}%)."
                    ),
                    relative=relative,
                    dimensions=calibrated,
                    warnings=warnings,
                ).to_dict()
            warnings.append(
                "Marker was detected but produced an unusable homography; "
                "fell back to contextual estimation."
            )

        warnings.append(
            "Aspect ratio and shape are measured in image space and are not "
            "perspective-corrected."
        )

        # ── Route 2: no marker → contextual scale estimation ──────────
        estimate = self._estimate_contextual_scale(
            detected_objects, image_h, image_w, warnings
        )
        if estimate is not None:
            approx = self._apply_rough_scale(relative, estimate)
            return RoomSpaceAnalysis(
                calibration_mode="estimated_contextual",
                is_metric_reliable=False,
                user_guidance_message=(
                    f"Estimated from {estimate.source_label.lower()} "
                    f"{estimate.dimension_used} "
                    f"(+/-{estimate.margin_of_error_pct:.0f}% error). "
                    f"Place an ArUco marker flat on the floor for exact fit."
                ),
                relative=relative,
                dimensions=approx,
                scale_reference=estimate,
                warnings=warnings,
            ).to_dict()

        # ── Route 3: purely relative ─────────────────────────────────
        warnings.append("purely_relative: no marker and no usable size reference.")
        return RoomSpaceAnalysis(
            calibration_mode="uncalibrated_relative",
            is_metric_reliable=False,
            user_guidance_message=(
                "No reference marker found. Showing items that match your room's "
                f"proportions ({relative.shape_class.lower()}, "
                f"{relative.aspect_ratio:.1f}:1). "
                "Place an ArUco marker on the floor for exact fit."
            ),
            relative=relative,
            warnings=warnings,
        ).to_dict()

    def _try_calibrated(
        self,
        mask: np.ndarray,
        marker_corners: Sequence[Sequence[float]],
        warnings: list[str],
    ) -> tuple[MetricDimensions, np.ndarray] | None:
        """Rectify the mask to a top-down raster and measure it in cm."""
        try:
            homography = self._build_homography(marker_corners)
            if homography is None:
                warnings.append("Marker corners did not define a usable plane.")
                return None

            rectified = self._rectify_mask(mask, homography, warnings)
            if rectified is None:
                return None
            top_down, effective_px_per_cm = rectified

            contours, _ = cv2.findContours(
                top_down, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            if not contours:
                warnings.append("Rectified mask contained no contour.")
                return None

            largest = max(contours, key=cv2.contourArea)
            if cv2.contourArea(largest) <= 1.0:
                warnings.append("Rectified contour had negligible area.")
                return None

            (_, _), (rect_w, rect_h), _ = cv2.minAreaRect(largest)
            long_px, short_px = max(rect_w, rect_h), min(rect_w, rect_h)
            area_px = int(cv2.countNonZero(top_down))

            return (
                MetricDimensions(
                    length_cm=long_px / effective_px_per_cm,
                    width_cm=short_px / effective_px_per_cm,
                    area_cm2=area_px / (effective_px_per_cm ** 2),
                    margin_of_error_pct=CALIBRATED_ERROR_PCT,
                ),
                top_down,
            )
        except cv2.error as exc:
            warnings.append(f"OpenCV error during rectification: {exc}")
            return None
        except Exception as exc:  # never propagate — degrade instead
            logger.warning("FloorMetrology calibrated path failed: %s", exc)
            warnings.append(f"Calibrated measurement failed: {exc}")
            return None

    def _build_homography(
        self, marker_corners: Sequence[Sequence[float]]
    ) -> np.ndarray | None:
        """Image → floor-plane homography from one marker's four corners."""
        try:
            src = np.asarray(marker_corners, dtype=np.float32).reshape(-1, 2)
        except (ValueError, TypeError):
            return None
        if src.shape != (4, 2) or not np.isfinite(src).all():
            return None

        # Degenerate marker (collinear or sub-pixel) cannot define a plane.
        if float(np.linalg.norm(src[1] - src[0])) < 8.0:
            return None
        if abs(cv2.contourArea(src)) < 32.0:
            return None

        side_px = self._marker_size_cm * self._px_per_cm
        dst = np.array(
            [[0.0, 0.0], [side_px, 0.0], [side_px, side_px], [0.0, side_px]],
            dtype=np.float32,
        )
        homography = cv2.getPerspectiveTransform(src, dst)
        if homography is None or not np.isfinite(homography).all():
            return None
        return homography

    def _rectify_mask(
        self,
        mask: np.ndarray,
        homography: np.ndarray,
        warnings: list[str],
    ) -> tuple[np.ndarray, float] | None:
        """Project mask pixels onto the floor plane and rasterise a top-down view."""
        points = cv2.findNonZero(mask)
        if points is None or len(points) < 16:
            warnings.append("Too few free-floor pixels to rectify.")
            return None

        projected = cv2.perspectiveTransform(
            points.astype(np.float32), homography
        ).reshape(-1, 2)

        projected = projected[np.isfinite(projected).all(axis=1)]
        if projected.shape[0] < 16:
            warnings.append("All free-floor pixels projected to infinity.")
            return None

        lo, hi = HORIZON_CLIP_PERCENTILE
        x_lo, x_hi = np.percentile(projected[:, 0], [lo, hi])
        y_lo, y_hi = np.percentile(projected[:, 1], [lo, hi])
        inside = (
            (projected[:, 0] >= x_lo) & (projected[:, 0] <= x_hi)
            & (projected[:, 1] >= y_lo) & (projected[:, 1] <= y_hi)
        )
        projected = projected[inside]
        if projected.shape[0] < 16:
            warnings.append("Horizon clipping removed the whole free area.")
            return None

        projected = projected - projected.min(axis=0)
        span = projected.max(axis=0)
        width = int(math.ceil(float(span[0]))) + 1
        height = int(math.ceil(float(span[1]))) + 1
        if width < 2 or height < 2:
            warnings.append("Rectified area collapsed to a line.")
            return None

        # Downscale rather than allocate an oversized canvas.
        effective_px_per_cm = self._px_per_cm
        if max(width, height) > MAX_CANVAS_PX:
            scale = MAX_CANVAS_PX / float(max(width, height))
            projected = projected * scale
            width = max(2, int(math.ceil(width * scale)))
            height = max(2, int(math.ceil(height * scale)))
            effective_px_per_cm = self._px_per_cm * scale
            warnings.append(
                "Rectified area exceeded the canvas cap and was downscaled; "
                "precision is slightly reduced."
            )

        canvas = np.zeros((height, width), dtype=np.uint8)
        cols = np.clip(projected[:, 0].astype(np.int32), 0, width - 1)
        rows = np.clip(projected[:, 1].astype(np.int32), 0, height - 1)
        canvas[rows, cols] = 255

        # Rasterised points are sparse where the source was foreshortened;
        # closing knits them into a solid region without inflating the area.
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        canvas = cv2.morphologyEx(canvas, cv2.MORPH_CLOSE, kernel)
        return canvas, effective_px_per_cm

    def _apply_rectified_shape(
        self, relative: RelativeGeometry, top_down: np.ndarray
    ) -> None:
        """Replace perspective-distorted shape descriptors with true ones."""
        rectified = self._compute_relative_geometry(
            top_down, None, top_down.shape[0], top_down.shape[1], []
        )
        if rectified is None:
            return
        relative.aspect_ratio = rectified.aspect_ratio
        relative.shape_class = rectified.shape_class
        relative.solidity = rectified.solidity
        relative.extent = rectified.extent
        relative.orientation_deg = rectified.orientation_deg

    def fits_in_zone(
        self,
        top_down_mask: np.ndarray,
        width_cm: float,
        depth_cm: float,
        px_per_cm: float,
        angles_deg: Sequence[float] = (0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0),
    ) -> tuple[bool, float | None]:
        """Exact rectangle-fit test by morphological erosion."""
        if not isinstance(top_down_mask, np.ndarray) or top_down_mask.size == 0:
            return False, None
        if width_cm <= 0 or depth_cm <= 0 or px_per_cm <= 0:
            return False, None

        kernel_w = max(1, int(round(width_cm * px_per_cm)))
        kernel_d = max(1, int(round(depth_cm * px_per_cm)))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, kernel_d))

        for angle in angles_deg:
            try:
                rotated = self._rotate_mask(top_down_mask, float(angle))
                if rotated is None:
                    continue
                eroded = cv2.erode(
                    rotated,
                    kernel,
                    borderType=cv2.BORDER_CONSTANT,
                    borderValue=0,
                )
                if cv2.countNonZero(eroded) > 0:
                    return True, float(angle)
            except cv2.error as exc:
                logger.warning("fits_in_zone erosion failed at %s deg: %s", angle, exc)
                continue
        return False, None

    @staticmethod
    def _rotate_mask(mask: np.ndarray, angle_deg: float) -> np.ndarray | None:
        """Rotate about the centre, expanding the canvas so nothing is clipped."""
        if abs(angle_deg) < 1e-6:
            return mask
        height, width = mask.shape[:2]
        centre = (width / 2.0, height / 2.0)
        matrix = cv2.getRotationMatrix2D(centre, angle_deg, 1.0)
        radians = math.radians(angle_deg)
        cos_a, sin_a = abs(math.cos(radians)), abs(math.sin(radians))
        new_w = int(height * sin_a + width * cos_a) + 1
        new_h = int(height * cos_a + width * sin_a) + 1
        if new_w <= 0 or new_h <= 0 or new_w > 8000 or new_h > 8000:
            return None
        matrix[0, 2] += new_w / 2.0 - centre[0]
        matrix[1, 2] += new_h / 2.0 - centre[1]
        return cv2.warpAffine(
            mask, matrix, (new_w, new_h), flags=cv2.INTER_NEAREST, borderValue=0
        )

    def _estimate_contextual_scale(
        self,
        detected_objects: list[dict[str, Any]],
        image_h: int,
        image_w: int,
        warnings: list[str],
    ) -> ScaleEstimate | None:
        """Derive a rough cm-per-pixel ratio from objects of known real size."""
        if not isinstance(detected_objects, list) or not detected_objects:
            warnings.append("No detected objects available as a size reference.")
            return None

        candidates: list[tuple[float, float, ReferencePrior, float]] = []
        for raw in detected_objects:
            parsed = self._parse_candidate(raw, image_h, image_w)
            if parsed is not None:
                candidates.append(parsed)

        if not candidates:
            warnings.append(
                "No object with a known real-world size was found "
                "(needs a door, table, chair, person or appliance)."
            )
            return None

        ratios = np.array([c[0] for c in candidates], dtype=np.float64)
        weights = np.array([c[1] for c in candidates], dtype=np.float64)

        kept = self._reject_outliers(ratios)
        if not kept.any():
            kept = np.ones_like(ratios, dtype=bool)
        elif int(kept.sum()) < len(ratios):
            warnings.append(
                f"{len(ratios) - int(kept.sum())} inconsistent size reference(s) "
                "were discarded."
            )

        kept_ratios = ratios[kept]
        kept_weights = weights[kept]
        total_weight = float(kept_weights.sum())
        if total_weight <= 0.0 or kept_ratios.size == 0:
            warnings.append("All size references carried zero weight.")
            return None

        cm_per_px = float((kept_ratios * kept_weights).sum() / total_weight)
        if not math.isfinite(cm_per_px) or cm_per_px <= 0.0:
            warnings.append("Derived scale was not a usable positive number.")
            return None

        # Highest-weighted surviving candidate is the human-readable source.
        best_index = int(np.argmax(np.where(kept, weights, -1.0)))
        _, _, best_prior, best_extent = candidates[best_index]

        spread_pct = (
            float(kept_ratios.std() / kept_ratios.mean() * 100.0)
            if kept_ratios.size > 1 and kept_ratios.mean() > 0
            else 0.0
        )

        return ScaleEstimate(
            cm_per_px=cm_per_px,
            confidence=self._scale_confidence(
                mean_weight=float(kept_weights.mean()),
                spread_pct=spread_pct,
                candidate_count=int(kept_ratios.size),
            ),
            margin_of_error_pct=self._combine_error(
                best_prior.tolerance_pct, spread_pct
            ),
            source_label=best_prior.label,
            dimension_used=best_prior.dimension,
            assumed_cm=best_prior.size_cm,
            pixel_extent=best_extent,
            candidates_used=int(kept_ratios.size),
        )

    def _parse_candidate(
        self,
        raw: dict[str, Any],
        image_h: int,
        image_w: int,
    ) -> tuple[float, float, ReferencePrior, float] | None:
        """Return ``(cm_per_px, weight, prior, pixel_extent)`` or ``None``."""
        if not isinstance(raw, dict):
            return None

        label = str(raw.get("label") or raw.get("type") or "").strip().lower()
        if not label:
            return None
        label = LABEL_ALIASES.get(label, label)
        prior = REFERENCE_PRIORS.get(label)
        if prior is None:
            return None

        try:
            box_w = float(raw.get("w", 0.0))
            box_h = float(raw.get("h", 0.0))
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(box_w) and math.isfinite(box_h)):
            return None
        if box_w <= 1.0 or box_h <= 1.0:
            return None

        try:
            confidence = float(raw.get("confidence", DEFAULT_HEURISTIC_CONFIDENCE))
        except (TypeError, ValueError):
            confidence = DEFAULT_HEURISTIC_CONFIDENCE
        confidence = min(max(confidence, 0.0), 1.0)
        if confidence < MIN_REFERENCE_CONFIDENCE:
            return None

        if prior.dimension == "height":
            extent_px, image_dim = box_h, float(image_h)
        else:
            extent_px, image_dim = box_w, float(image_w)
        if extent_px <= 1.0 or image_dim <= 0.0:
            return None

        extent_ratio = extent_px / image_dim
        if extent_ratio < MIN_REFERENCE_EXTENT_RATIO:
            return None  # too small — a few px of box error would swamp it

        cm_per_px = prior.size_cm / extent_px
        if not math.isfinite(cm_per_px) or cm_per_px <= 0.0:
            return None

        # Larger objects localise proportionally better, so weight by extent.
        extent_weight = min(1.0, extent_ratio / 0.30)
        weight = confidence * prior.reliability * max(extent_weight, 0.20)
        return cm_per_px, weight, prior, extent_px

    @staticmethod
    def _reject_outliers(values: np.ndarray, threshold: float = 2.5) -> np.ndarray:
        """Median-absolute-deviation outlier mask. All-True when n < 3."""
        if values.size < 3:
            return np.ones_like(values, dtype=bool)
        median = float(np.median(values))
        mad = float(np.median(np.abs(values - median)))
        if mad <= 1e-9:
            return np.ones_like(values, dtype=bool)
        # 0.6745 converts MAD to a std-equivalent for normally distributed data.
        scores = 0.6745 * np.abs(values - median) / mad
        return scores <= threshold

    @staticmethod
    def _combine_error(prior_tolerance_pct: float, spread_pct: float) -> float:
        """Total error = prior variance (+) inter-candidate disagreement."""
        combined = math.sqrt(prior_tolerance_pct ** 2 + spread_pct ** 2)
        return min(MAX_CONTEXTUAL_ERROR_PCT, max(MIN_CONTEXTUAL_ERROR_PCT, combined))

    @staticmethod
    def _scale_confidence(
        mean_weight: float, spread_pct: float, candidate_count: int
    ) -> float:
        """Heuristic 0..1 confidence, hard-capped below marker-grade."""
        agreement = 1.0 - min(1.0, spread_pct / 60.0)
        corroboration = min(1.0, max(0, candidate_count - 1) / 3.0)
        score = (
            0.20
            + 0.40 * min(max(mean_weight, 0.0), 1.0)
            + 0.25 * agreement
            + 0.15 * corroboration
        )
        return min(MAX_CONTEXTUAL_CONFIDENCE, max(0.15, score))

    def _apply_rough_scale(
        self, relative: RelativeGeometry, estimate: ScaleEstimate
    ) -> MetricDimensions:
        """Convert image-space pixel extents to approximate centimetres."""
        return MetricDimensions(
            length_cm=relative.longest_axis_px * estimate.cm_per_px,
            width_cm=relative.shortest_axis_px * estimate.cm_per_px,
            area_cm2=float(relative.area_px) * (estimate.cm_per_px ** 2),
            margin_of_error_pct=estimate.margin_of_error_pct,
        )

    def _compute_relative_geometry(
        self,
        mask: np.ndarray,
        floor_mask: np.ndarray | None,
        image_h: int,
        image_w: int,
        warnings: list[str],
    ) -> RelativeGeometry | None:
        """Metric-free geometry of the largest free-floor region."""
        try:
            contours, _ = cv2.findContours(
                mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
        except cv2.error as exc:
            warnings.append(f"Contour extraction failed: {exc}")
            return None

        if not contours:
            warnings.append("placeable_mask produced zero contours.")
            return None

        largest = max(contours, key=cv2.contourArea)
        contour_area = float(cv2.contourArea(largest))
        if contour_area <= 1.0:
            warnings.append("Largest free-floor contour had negligible area.")
            return None

        (_, _), (rect_w, rect_h), angle = cv2.minAreaRect(largest)
        long_px, short_px = max(rect_w, rect_h), min(rect_w, rect_h)
        if short_px < 1.0:
            warnings.append("Free area collapsed to a line; aspect is unreliable.")
            short_px = 1.0

        aspect_ratio = long_px / short_px
        rect_area = long_px * short_px
        extent = contour_area / rect_area if rect_area > 0 else 0.0

        hull_area = float(cv2.contourArea(cv2.convexHull(largest)))
        solidity = contour_area / hull_area if hull_area > 0 else 0.0

        # Coverage denominator: true floor when supplied, else whole image.
        placeable_px = int(cv2.countNonZero(mask))
        denominator = 0
        if floor_mask is not None:
            candidate = self._normalise_mask(floor_mask, image_h, image_w)
            if candidate is not None:
                denominator = int(cv2.countNonZero(candidate))
        if denominator <= 0:
            denominator = image_h * image_w
            warnings.append(
                "No floor mask supplied — coverage is relative to the whole "
                "image, not the floor."
            )
        coverage_pct = min(100.0, 100.0 * placeable_px / float(denominator))

        return RelativeGeometry(
            aspect_ratio=aspect_ratio,
            coverage_pct=coverage_pct,
            shape_class=self._classify_shape(aspect_ratio, extent, solidity),
            longest_axis_px=long_px,
            shortest_axis_px=short_px,
            area_px=placeable_px,
            solidity=solidity,
            extent=extent,
            orientation_deg=float(angle),
        )

    @staticmethod
    def _classify_shape(
        aspect_ratio: float, extent: float, solidity: float
    ) -> ShapeClass:
        """Heuristic shape class."""
        if not (math.isfinite(aspect_ratio) and aspect_ratio > 0):
            return "Undetermined"

        if solidity >= 0.90:
            # Convex: rectangle, or the trapezoid a rectangle becomes in
            # perspective. Anything sparser than this is an odd sliver.
            if extent < 0.45:
                return "Irregular"
            if aspect_ratio < 1.25:
                return "Square"
            if aspect_ratio < 2.50:
                return "Rectangular"
            return "Long & Narrow"

        if 0.45 <= extent < 0.85 and solidity >= 0.62:
            return "L-Shaped"

        return "Irregular"

    def annotate_fit(
        self,
        analysis: dict[str, Any],
        catalog_items: list[dict[str, Any]],
        *,
        placeable_mask: np.ndarray | None = None,
        marker_corners: Sequence[Sequence[float]] | None = None,
        image_shape: tuple[int, int] | None = None,
    ) -> list[dict[str, Any]]:
        """Stamp ``fits`` / ``fit_confidence`` onto each catalog item."""
        if not isinstance(catalog_items, list) or not catalog_items:
            return []

        analysis = analysis or {}
        dims = analysis.get("dimensions") or {}
        try:
            zone_l = float(dims.get("length_cm") or 0.0)
            zone_w = float(dims.get("width_cm") or 0.0)
            margin = float(dims.get("margin_of_error_pct") or 0.0)
        except (TypeError, ValueError):
            zone_l, zone_w, margin = 0.0, 0.0, 0.0

        shrink = max(0.55, 1.0 - (margin / 100.0) * 0.5) if margin > 0 else 1.0
        usable_l, usable_w = zone_l * shrink, zone_w * shrink

        top_down: np.ndarray | None = None
        px_per_cm = self._px_per_cm
        if (
            analysis.get("calibration_mode") == "calibrated_marker"
            and self._has_usable_marker(marker_corners)
            and placeable_mask is not None
            and image_shape is not None
        ):
            rectified = self._rectify_for_fit(placeable_mask, marker_corners, image_shape)
            if rectified is not None:
                top_down, px_per_cm = rectified

        annotated: list[dict[str, Any]] = []
        for item in catalog_items:
            rec = dict(item)
            try:
                width_cm = float(rec.get("width_cm") or 0.0)
                depth_cm = float(rec.get("depth_cm") or 0.0)
            except (TypeError, ValueError):
                width_cm = depth_cm = 0.0

            fits: bool | None = None
            orientation: float | None = None
            confidence = "unknown"

            if width_cm <= 0.0 or depth_cm <= 0.0:
                rec["fits"] = None
                rec["fit_confidence"] = "unknown"
                rec["fit_warning"] = "This product has no recorded dimensions."
                annotated.append(rec)
                continue

            if top_down is not None:
                fits, orientation = self.fits_in_zone(
                    top_down, width_cm, depth_cm, px_per_cm
                )
                confidence = "exact"
            elif usable_l > 0.0 and usable_w > 0.0:
                fits = (
                    (width_cm <= usable_l and depth_cm <= usable_w)
                    or (depth_cm <= usable_l and width_cm <= usable_w)
                )
                confidence = (
                    "estimated"
                    if analysis.get("calibration_mode") == "estimated_contextual"
                    else "measured"
                )
            else:
                rec["fits"] = None
                rec["fit_confidence"] = "relative"
                rec["fit_warning"] = (
                    "No metric scale — this item was not size-checked against "
                    "the empty floor."
                )
                annotated.append(rec)
                continue

            rec["fits"] = bool(fits)
            rec["fit_confidence"] = confidence
            rec["fit_orientation_deg"] = orientation
            rec["fit_warning"] = (
                None if fits else
                "This item is larger than the detected empty floor area."
            )
            annotated.append(rec)
        return annotated

    def _rectify_for_fit(
        self,
        placeable_mask: np.ndarray,
        marker_corners: Sequence[Sequence[float]],
        image_shape: tuple[int, int],
    ) -> tuple[np.ndarray, float] | None:
        image_h, image_w = image_shape
        mask = self._normalise_mask(placeable_mask, image_h, image_w)
        if mask is None:
            return None
        warnings: list[str] = []
        homography = self._build_homography(marker_corners)
        if homography is None:
            return None
        return self._rectify_mask(mask, homography, warnings)

    def rank_furniture_by_proportion(
        self,
        analysis: dict[str, Any],
        catalog_items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Rank furniture by shape compatibility when metric fit is unavailable."""
        if not isinstance(catalog_items, list) or not catalog_items:
            return []

        relative = (analysis or {}).get("relative") or {}
        try:
            zone_aspect = float(relative.get("aspect_ratio", 0.0) or 0.0)
            coverage = float(relative.get("coverage_pct", 0.0) or 0.0)
        except (TypeError, ValueError):
            zone_aspect, coverage = 0.0, 0.0

        mode = str((analysis or {}).get("calibration_mode", "uncalibrated_relative"))

        if zone_aspect <= 0.0:
            unscored: list[dict[str, Any]] = []
            for item in catalog_items:
                enriched = dict(item)
                enriched["proportion_score"] = None
                enriched["fit_confidence"] = "unknown"
                enriched["fit_warning"] = "Free-floor shape could not be measured."
                unscored.append(enriched)
            return unscored

        scored: list[dict[str, Any]] = []
        for item in catalog_items:
            enriched = dict(item)
            try:
                width_cm = float(enriched.get("width_cm") or 0.0)
                depth_cm = float(enriched.get("depth_cm") or 0.0)
            except (TypeError, ValueError):
                width_cm = depth_cm = 0.0

            if width_cm <= 0.0 or depth_cm <= 0.0:
                enriched["proportion_score"] = None
                enriched["fit_confidence"] = "unknown"
                enriched["fit_warning"] = (
                    "This product has no recorded dimensions, so fit was not "
                    "assessed."
                )
                scored.append(enriched)
                continue

            item_aspect = max(width_cm, depth_cm) / max(min(width_cm, depth_cm), 1e-6)
            # Log-ratio affinity: symmetric, and 1.0 only on an exact match.
            affinity = math.exp(-abs(math.log(item_aspect / zone_aspect)))
            # Generous open floor slightly favours larger pieces.
            roominess = min(1.0, coverage / 35.0)
            score = 0.75 * affinity + 0.25 * roominess

            enriched["proportion_score"] = round(min(1.0, max(0.0, score)), 3)
            enriched["fit_confidence"] = (
                "estimated" if mode == "estimated_contextual" else "relative"
            )
            enriched["fit_warning"] = (
                "Fit is estimated from room proportions, not measured. "
                "Place an ArUco marker on the floor to verify exact fit."
            )
            scored.append(enriched)

        scored.sort(
            key=lambda entry: (
                entry.get("proportion_score") is not None,
                entry.get("proportion_score") or 0.0,
            ),
            reverse=True,
        )
        return scored

    @staticmethod
    def _has_usable_marker(
        marker_corners: Sequence[Sequence[float]] | None,
    ) -> bool:
        """True only when four finite corner points are present."""
        if marker_corners is None:
            return False
        try:
            arr = np.asarray(marker_corners, dtype=np.float32).reshape(-1, 2)
        except (ValueError, TypeError):
            return False
        return arr.shape == (4, 2) and bool(np.isfinite(arr).all())

    @staticmethod
    def _validate_image_shape(room_image: np.ndarray) -> tuple[int, int] | None:
        if not isinstance(room_image, np.ndarray) or room_image.size == 0:
            return None
        if room_image.ndim not in (2, 3):
            return None
        height, width = room_image.shape[:2]
        if height < 2 or width < 2:
            return None
        return int(height), int(width)

    @staticmethod
    def _normalise_mask(
        mask: np.ndarray | None, image_h: int, image_w: int
    ) -> np.ndarray | None:
        """Coerce to a single-channel uint8 binary mask matching the image."""
        if not isinstance(mask, np.ndarray) or mask.size == 0:
            return None

        working = mask
        if working.ndim == 3:
            working = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
        elif working.ndim != 2:
            return None

        if working.shape[:2] != (image_h, image_w):
            try:
                working = cv2.resize(
                    working, (image_w, image_h), interpolation=cv2.INTER_NEAREST
                )
            except cv2.error:
                return None

        if working.dtype != np.uint8:
            working = np.clip(working, 0, 255).astype(np.uint8)

        binary = (working > 0).astype(np.uint8) * 255
        if cv2.countNonZero(binary) == 0:
            return None
        return binary

    @staticmethod
    def _degenerate(message: str, warnings: list[str]) -> dict[str, Any]:
        """Lowest-mode result used when nothing at all could be measured."""
        return RoomSpaceAnalysis(
            calibration_mode="uncalibrated_relative",
            is_metric_reliable=False,
            user_guidance_message=message,
            warnings=warnings,
        ).to_dict()
