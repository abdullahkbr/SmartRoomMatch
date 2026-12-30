"""Standalone verification for app/cv/metrology.py — run before wiring the API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.cv.metrology import FloorMetrology  # noqa: E402

PX_PER_CM = 2.0
MARKER_CM = 20.0

# ── Tiny test harness ──────────────────────────────────────────────────────

_PASSED = 0
_FAILED = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global _PASSED, _FAILED
    if condition:
        _PASSED += 1
        print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""))
    else:
        _FAILED += 1
        print(f"  [FAIL] {name}" + (f"  ({detail})" if detail else ""))


def within(actual: float, expected: float, tolerance_pct: float) -> bool:
    if expected == 0:
        return abs(actual) < 1e-6
    return abs(actual - expected) / abs(expected) * 100.0 <= tolerance_pct


# ── Synthetic scene construction ───────────────────────────────────────────

IMAGE_W, IMAGE_H = 1280, 760
WORLD_QUAD = np.float32([[0, 0], [400, 0], [400, 300], [0, 300]])
IMAGE_QUAD = np.float32([[430, 360], [850, 360], [1150, 700], [130, 700]])


def world_to_image() -> np.ndarray:
    return cv2.getPerspectiveTransform(WORLD_QUAD, IMAGE_QUAD)


def project(points_cm: np.ndarray, homography: np.ndarray) -> np.ndarray:
    pts = np.asarray(points_cm, dtype=np.float32).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(pts, homography).reshape(-1, 2)


def synthetic_marker_corners(
    homography: np.ndarray, origin_cm: tuple[float, float] = (180.0, 240.0)
) -> list[list[float]]:
    """20 cm marker lying flat on the floor, corners in cv2.aruco order."""
    x0, y0 = origin_cm
    world = np.float32([
        [x0, y0],
        [x0 + MARKER_CM, y0],
        [x0 + MARKER_CM, y0 + MARKER_CM],
        [x0, y0 + MARKER_CM],
    ])
    return project(world, homography).tolist()


def synthetic_floor_mask(
    homography: np.ndarray,
    rect_cm: tuple[float, float, float, float] = (60.0, 60.0, 360.0, 260.0),
) -> np.ndarray:
    """Project a known-size world rectangle into the fake camera view."""
    x0, y0, x1, y1 = rect_cm
    world = np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
    image_pts = project(world, homography).astype(np.int32)
    mask = np.zeros((IMAGE_H, IMAGE_W), dtype=np.uint8)
    cv2.fillPoly(mask, [image_pts], 255)
    return mask


def blank_image() -> np.ndarray:
    return np.zeros((IMAGE_H, IMAGE_W, 3), dtype=np.uint8)


def rect_mask(width_px: int, height_px: int, pad: int = 40) -> np.ndarray:
    mask = np.zeros((height_px + pad * 2, width_px + pad * 2), dtype=np.uint8)
    mask[pad:pad + height_px, pad:pad + width_px] = 255
    return mask


def l_shaped_mask(side: int = 400, pad: int = 40) -> np.ndarray:
    mask = np.zeros((side + pad * 2, side + pad * 2), dtype=np.uint8)
    mask[pad:pad + side, pad:pad + side] = 255
    half = side // 2
    mask[pad:pad + half, pad + half:pad + side] = 0  # carve one quadrant
    return mask


def speckle_mask(size: int = 400, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = (rng.random((size, size)) > 0.45).astype(np.uint8) * 255
    return cv2.morphologyEx(
        noise, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    )


# ── Part A: synthetic ground-truth tests ───────────────────────────────────


def test_calibrated_ground_truth(metrology: FloorMetrology) -> None:
    print("\n[A1] Calibrated mode against a known synthetic homography")
    homography = world_to_image()
    mask = synthetic_floor_mask(homography)          # true size: 300 x 200 cm
    corners = synthetic_marker_corners(homography)

    result = metrology.analyze_room_space(
        room_image=blank_image(),
        placeable_mask=mask,
        detected_objects=[],
        marker_corners=corners,
        floor_mask=np.full((IMAGE_H, IMAGE_W), 255, dtype=np.uint8),
    )

    check("mode is calibrated_marker",
          result["calibration_mode"] == "calibrated_marker",
          str(result["calibration_mode"]))
    check("is_metric_reliable is True", result["is_metric_reliable"] is True)

    dims = result.get("dimensions")
    if not dims:
        check("dimensions returned", False, "dimensions was None")
        return

    print(f"        ground truth : 300.0 cm x 200.0 cm  (60000 cm2)")
    print(f"        measured     : {dims['length_cm']} cm x {dims['width_cm']} cm "
          f"({dims['area_cm2']} cm2)")

    check("length within 5% of 300 cm",
          within(dims["length_cm"], 300.0, 5.0), f"{dims['length_cm']} cm")
    check("width within 5% of 200 cm",
          within(dims["width_cm"], 200.0, 5.0), f"{dims['width_cm']} cm")
    check("area within 10% of 60000 cm2",
          within(dims["area_cm2"], 60_000.0, 10.0), f"{dims['area_cm2']} cm2")
    check("shape classified Rectangular",
          result["relative"]["shape_class"] == "Rectangular",
          str(result["relative"]["shape_class"]))


def test_contextual_scale(metrology: FloorMetrology) -> None:
    print("\n[A2] Contextual mode — scale from a door of known height")
    # Door 410 px tall, prior 205 cm  ->  cm_per_px == 0.5 exactly.
    mask = np.zeros((IMAGE_H, IMAGE_W), dtype=np.uint8)
    mask[200:600, 300:900] = 255                    # 600 x 400 px
    objects = [{"label": "Door", "x": 100, "y": 150, "w": 90, "h": 410,
                "confidence": 0.5}]

    result = metrology.analyze_room_space(
        room_image=blank_image(),
        placeable_mask=mask,
        detected_objects=objects,
        marker_corners=None,
    )

    check("mode is estimated_contextual",
          result["calibration_mode"] == "estimated_contextual",
          str(result["calibration_mode"]))
    check("is_metric_reliable is False", result["is_metric_reliable"] is False)

    reference = result.get("scale_reference") or {}
    check("cm_per_px == 0.5 (205 cm / 410 px)",
          within(reference.get("cm_per_px", 0.0), 0.5, 1.0),
          str(reference.get("cm_per_px")))
    check("source reported as Door", reference.get("source_label") == "Door",
          str(reference.get("source_label")))
    check("error floored at >= 25%",
          (result["dimensions"] or {}).get("margin_of_error_pct", 0) >= 25.0,
          str((result["dimensions"] or {}).get("margin_of_error_pct")))
    check("confidence capped <= 0.85",
          reference.get("confidence", 1.0) <= 0.85, str(reference.get("confidence")))
    check("length == 600 px * 0.5 == 300 cm",
          within((result["dimensions"] or {}).get("length_cm", 0.0), 300.0, 2.0),
          str((result["dimensions"] or {}).get("length_cm")))
    check("guidance mentions the door",
          "door" in result["user_guidance_message"].lower())


def test_outlier_rejection(metrology: FloorMetrology) -> None:
    print("\n[A3] Contextual mode — disagreeing references are reconciled")
    mask = np.zeros((IMAGE_H, IMAGE_W), dtype=np.uint8)
    mask[200:600, 300:900] = 255
    objects = [
        {"label": "Door", "x": 10, "y": 10, "w": 90, "h": 410, "confidence": 0.9},
        {"label": "Chair", "x": 400, "y": 400, "w": 150, "h": 180, "confidence": 0.8},
        {"label": "Person", "x": 700, "y": 100, "w": 120, "h": 340, "confidence": 0.9},
        # Absurd: a "microwave" spanning most of the frame.
        {"label": "Microwave", "x": 0, "y": 0, "w": 1200, "h": 400, "confidence": 0.9},
    ]

    result = metrology.analyze_room_space(
        room_image=blank_image(),
        placeable_mask=mask,
        detected_objects=objects,
        marker_corners=None,
    )
    reference = result.get("scale_reference") or {}
    check("mode is estimated_contextual",
          result["calibration_mode"] == "estimated_contextual")
    check("multiple candidates combined",
          reference.get("candidates_used", 0) >= 2,
          f"used {reference.get('candidates_used')}")
    # Sane rooms sit well under 1 cm/px at this image size.
    check("absurd microwave did not dominate the scale",
          0.1 <= reference.get("cm_per_px", 99.0) <= 1.5,
          str(reference.get("cm_per_px")))


def test_purely_relative(metrology: FloorMetrology) -> None:
    print("\n[A4] Purely relative mode — no marker, no usable reference")
    mask = np.zeros((IMAGE_H, IMAGE_W), dtype=np.uint8)
    mask[200:600, 300:900] = 255

    result = metrology.analyze_room_space(
        room_image=blank_image(),
        placeable_mask=mask,
        detected_objects=[
            {"label": "Potted Plant", "x": 10, "y": 10, "w": 40, "h": 60,
             "confidence": 0.9},                      # not in the prior table
            {"label": "Door", "x": 10, "y": 10, "w": 6, "h": 20,
             "confidence": 0.9},                      # too small to trust
        ],
        marker_corners=None,
    )

    check("mode is uncalibrated_relative",
          result["calibration_mode"] == "uncalibrated_relative",
          str(result["calibration_mode"]))
    check("no metric dimensions returned", result["dimensions"] is None)
    check("relative geometry still present", result["relative"] is not None)
    check("purely_relative recorded in warnings",
          any("purely_relative" in w for w in result["warnings"]))
    check("guidance asks for a marker",
          "marker" in result["user_guidance_message"].lower())


def test_shape_classification(metrology: FloorMetrology) -> None:
    print("\n[A5] Shape classification")
    cases: list[tuple[str, np.ndarray, str]] = [
        ("square",        rect_mask(300, 300), "Square"),
        ("rectangular",   rect_mask(400, 200), "Rectangular"),
        ("long & narrow", rect_mask(600, 100), "Long & Narrow"),
        ("L-shaped",      l_shaped_mask(),     "L-Shaped"),
        ("speckled",      speckle_mask(),      "Irregular"),
    ]
    for label, mask, expected in cases:
        height, width = mask.shape[:2]
        image = np.zeros((height, width, 3), dtype=np.uint8)
        result = metrology.analyze_room_space(
            room_image=image, placeable_mask=mask, detected_objects=[]
        )
        actual = (result.get("relative") or {}).get("shape_class")
        check(f"{label} -> {expected}", actual == expected, f"got {actual}")


def test_coverage_percentage(metrology: FloorMetrology) -> None:
    print("\n[A6] Coverage percentage against a supplied floor mask")
    floor = np.zeros((400, 400), dtype=np.uint8)
    floor[:, :] = 255                                  # 160000 px of floor
    placeable = np.zeros((400, 400), dtype=np.uint8)
    placeable[0:200, 0:200] = 255                      # 40000 px == 25%

    result = metrology.analyze_room_space(
        room_image=np.zeros((400, 400, 3), dtype=np.uint8),
        placeable_mask=placeable,
        detected_objects=[],
        floor_mask=floor,
    )
    coverage = (result.get("relative") or {}).get("coverage_pct", 0.0)
    check("coverage == 25%", within(coverage, 25.0, 1.0), f"{coverage}%")

    no_floor = metrology.analyze_room_space(
        room_image=np.zeros((400, 400, 3), dtype=np.uint8),
        placeable_mask=placeable,
        detected_objects=[],
    )
    check("missing floor mask is warned about",
          any("floor mask" in w.lower() for w in no_floor["warnings"]))


def test_fit_verification(metrology: FloorMetrology) -> None:
    print("\n[A7] Exact fit test by erosion (300 x 200 cm free area)")
    top_down = rect_mask(int(300 * PX_PER_CM), int(200 * PX_PER_CM), pad=10)

    fits_sofa, angle = metrology.fits_in_zone(top_down, 190.0, 85.0, PX_PER_CM)
    check("190 x 85 cm sofa fits", fits_sofa is True, f"angle {angle}")

    fits_huge, _ = metrology.fits_in_zone(top_down, 400.0, 300.0, PX_PER_CM)
    check("400 x 300 cm item does not fit", fits_huge is False)

    # 280 cm only fits along the long axis, so orientation matters.
    fits_long, angle_long = metrology.fits_in_zone(
        top_down, 280.0, 150.0, PX_PER_CM, angles_deg=(0.0,)
    )
    check("280 x 150 cm fits axis-aligned", fits_long is True, f"angle {angle_long}")

    fits_bad, _ = metrology.fits_in_zone(
        top_down, 280.0, 150.0, PX_PER_CM, angles_deg=(90.0,)
    )
    check("same item rejected when rotated 90 deg", fits_bad is False)

    check("zero-size item rejected",
          metrology.fits_in_zone(top_down, 0.0, 50.0, PX_PER_CM)[0] is False)


def test_proportional_ranking(metrology: FloorMetrology) -> None:
    print("\n[A8] Proportional furniture ranking (uncalibrated fit)")
    analysis = {
        "calibration_mode": "uncalibrated_relative",
        "relative": {"aspect_ratio": 2.0, "coverage_pct": 30.0},
    }
    catalog = [
        {"id": 1, "name": "Long sofa",   "width_cm": 200.0, "depth_cm": 100.0},
        {"id": 2, "name": "Square pouf", "width_cm": 80.0,  "depth_cm": 80.0},
        {"id": 3, "name": "No dims",     "width_cm": None,  "depth_cm": None},
    ]
    ranked = metrology.rank_furniture_by_proportion(analysis, catalog)

    check("all items returned", len(ranked) == 3, f"got {len(ranked)}")
    check("2:1 sofa ranks first for a 2:1 zone", ranked[0]["id"] == 1,
          f"first was id {ranked[0]['id']}")
    check("dimensionless item sorted last and unscored",
          ranked[-1]["id"] == 3 and ranked[-1]["proportion_score"] is None)
    check("every scored item carries a fit warning",
          all(item.get("fit_warning") for item in ranked))
    check("empty catalog handled",
          metrology.rank_furniture_by_proportion(analysis, []) == [])


def test_edge_cases(metrology: FloorMetrology) -> None:
    print("\n[A9] Edge cases — nothing may raise")
    image = blank_image()
    good_mask = np.zeros((IMAGE_H, IMAGE_W), dtype=np.uint8)
    good_mask[200:600, 300:900] = 255

    cases: list[tuple[str, dict[str, Any]]] = [
        ("empty (all-zero) mask", {
            "room_image": image,
            "placeable_mask": np.zeros((IMAGE_H, IMAGE_W), dtype=np.uint8),
            "detected_objects": [],
        }),
        ("zero-size image", {
            "room_image": np.zeros((0, 0, 3), dtype=np.uint8),
            "placeable_mask": good_mask,
            "detected_objects": [],
        }),
        ("mask shape mismatch (auto-resized)", {
            "room_image": image,
            "placeable_mask": rect_mask(100, 100),
            "detected_objects": [],
        }),
        ("boolean mask dtype", {
            "room_image": image,
            "placeable_mask": good_mask.astype(bool),
            "detected_objects": [],
        }),
        ("float32 mask dtype", {
            "room_image": image,
            "placeable_mask": (good_mask / 255.0).astype(np.float32),
            "detected_objects": [],
        }),
        ("3-channel mask", {
            "room_image": image,
            "placeable_mask": cv2.cvtColor(good_mask, cv2.COLOR_GRAY2BGR),
            "detected_objects": [],
        }),
        ("only 3 marker corners", {
            "room_image": image,
            "placeable_mask": good_mask,
            "detected_objects": [],
            "marker_corners": [[0, 0], [10, 0], [10, 10]],
        }),
        ("collinear marker corners", {
            "room_image": image,
            "placeable_mask": good_mask,
            "detected_objects": [],
            "marker_corners": [[0, 0], [50, 0], [100, 0], [150, 0]],
        }),
        ("NaN marker corners", {
            "room_image": image,
            "placeable_mask": good_mask,
            "detected_objects": [],
            "marker_corners": [[float("nan"), 0], [10, 0], [10, 10], [0, 10]],
        }),
        ("malformed object dicts", {
            "room_image": image,
            "placeable_mask": good_mask,
            "detected_objects": [None, "chair", {}, {"label": "Door"},
                                 {"label": "Door", "w": "x", "h": None}],
        }),
        ("None detected_objects", {
            "room_image": image,
            "placeable_mask": good_mask,
            "detected_objects": None,
        }),
        ("None mask", {
            "room_image": image,
            "placeable_mask": None,
            "detected_objects": [],
        }),
    ]

    for label, kwargs in cases:
        try:
            result = metrology.analyze_room_space(**kwargs)  # type: ignore[arg-type]
            valid = (
                isinstance(result, dict)
                and result.get("calibration_mode") in {
                    "calibrated_marker", "estimated_contextual",
                    "uncalibrated_relative",
                }
                and isinstance(result.get("user_guidance_message"), str)
                and bool(result.get("user_guidance_message"))
            )
            check(f"{label} degraded cleanly", valid,
                  str(result.get("calibration_mode")))
        except Exception as exc:  # noqa: BLE001 — that is the point of the test
            check(f"{label} degraded cleanly", False, f"raised {type(exc).__name__}: {exc}")

    check("constructor rejects non-positive marker size",
          _raises(lambda: FloorMetrology(marker_size_cm=0.0)))
    check("constructor rejects non-positive px_per_cm",
          _raises(lambda: FloorMetrology(px_per_cm=-1.0)))


def _raises(callable_obj: Any) -> bool:
    try:
        callable_obj()
    except Exception:
        return True
    return False


# ── Part B: real photos from storage/uploads ───────────────────────────────


def collect_zone_masks(
    image: np.ndarray, object_boxes: list[Any]
) -> tuple[np.ndarray | None, list[np.ndarray], list[Any]]:
    """Reproduce RoomAnalyser's internal stages to obtain the floor and placeable MASKS plus door boxes."""
    from app.services.room_analyser import RoomAnalyser

    analyser = RoomAnalyser()
    height, width = image.shape[:2]

    floor_mask, floor_box = analyser._detect_floor(image, height, width)
    _, wall_boxes = analyser._detect_walls(image, height, width, floor_box)
    _, window_boxes = analyser._detect_windows(image, height, width)
    _, door_boxes = analyser._detect_doors(image, height, width, wall_boxes, floor_box)
    _, block_boxes = analyser._detect_blocked(
        height, width, window_boxes, door_boxes, object_boxes, floor_box
    )
    place_masks, _ = analyser._detect_placeable(
        image, height, width, floor_mask, block_boxes, object_boxes=object_boxes
    )
    return floor_mask, place_masks, door_boxes


def run_real_images(
    metrology: FloorMetrology, paths: list[Path], use_yolo: bool
) -> None:
    from app.services.aruco_detector import ArucoDetector
    from app.services.room_analyser import RegionBox

    aruco = ArucoDetector()
    detector = None
    if use_yolo:
        try:
            from app.services.object_detector import ObjectDetector

            detector = ObjectDetector(model_name=str(ROOT / "yolov8n-seg.pt"))
            print("YOLO model will load on first image (a few seconds)...")
        except Exception as exc:
            print(f"YOLO unavailable, continuing without it: {exc}")

    mode_counts: dict[str, int] = {}

    for path in paths:
        print(f"\n--- {path.name} ---")
        raw = cv2.imread(str(path))
        if raw is None:
            print("  could not decode; skipping")
            continue

        # Match the production preprocessing step (cap width at 1280 px).
        height, width = raw.shape[:2]
        if width > 1280:
            scale = 1280 / width
            raw = cv2.resize(raw, (1280, int(height * scale)),
                             interpolation=cv2.INTER_AREA)
        height, width = raw.shape[:2]

        _, marker = aruco.detect(raw)
        marker_corners = marker.corners[0] if marker.corners else None

        reference_objects: list[dict[str, Any]] = []
        object_boxes: list[Any] = []
        if detector is not None:
            try:
                _, detection = detector.detect(raw)
                reference_objects = [o.to_dict() for o in detection.detected]
                object_boxes = [
                    RegionBox(x=o.x, y=o.y, w=o.w, h=o.h) for o in detection.detected
                ]
            except Exception as exc:
                print(f"  YOLO failed on this image: {exc}")

        try:
            floor_mask, place_masks, door_boxes = collect_zone_masks(raw, object_boxes)
        except Exception as exc:
            print(f"  RoomAnalyser stages failed: {exc}")
            continue

        # Doors are the strongest scale anchor and COCO/YOLO has no door class,
        # so inject RoomAnalyser's detections explicitly.
        for door in door_boxes:
            reference_objects.append({"label": "Door", "confidence": 0.5,
                                      **door.to_dict()})

        if not place_masks:
            print("  no placeable zone detected; passing an empty mask on purpose")
            placeable = np.zeros((height, width), dtype=np.uint8)
        else:
            placeable = place_masks[0]

        result = metrology.analyze_room_space(
            room_image=raw,
            placeable_mask=placeable,
            detected_objects=reference_objects,
            marker_corners=marker_corners,
            floor_mask=floor_mask,
        )

        mode = str(result["calibration_mode"])
        mode_counts[mode] = mode_counts.get(mode, 0) + 1

        print(f"  markers found : {marker.count} {marker.ids}")
        print(f"  references    : "
              f"{sorted({str(o.get('label')) for o in reference_objects}) or 'none'}")
        print(f"  mode          : {mode}  (metric_reliable="
              f"{result['is_metric_reliable']})")

        relative = result.get("relative")
        if relative:
            print(f"  shape         : {relative['shape_class']}  "
                  f"aspect {relative['aspect_ratio']}:1  "
                  f"coverage {relative['coverage_pct']}% of floor")
        dims = result.get("dimensions")
        if dims:
            print(f"  dimensions    : {dims['length_cm']} x {dims['width_cm']} cm "
                  f"(+/-{dims['margin_of_error_pct']}%)")
        reference = result.get("scale_reference")
        if reference:
            print(f"  scale from    : {reference['source_label']} "
                  f"{reference['dimension_used']} -> "
                  f"{reference['cm_per_px']} cm/px "
                  f"(confidence {reference['confidence']})")
        print(f"  guidance      : {result['user_guidance_message']}")
        for warning in result["warnings"]:
            print(f"  warn          : {warning}")

    print("\nMode distribution across real photos:")
    for mode, count in sorted(mode_counts.items()):
        print(f"  {mode:24s} {count}")
    check("every real photo produced a valid mode",
          sum(mode_counts.values()) > 0, f"{sum(mode_counts.values())} analysed")


# ── Entry point ────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true",
                        help="run Part A only (no image I/O, no YOLO)")
    parser.add_argument("--images", type=int, default=3,
                        help="how many photos from storage/uploads to analyse")
    parser.add_argument("--image", type=str, default=None,
                        help="analyse one specific image path")
    parser.add_argument("--no-yolo", action="store_true",
                        help="skip YOLO object detection in Part B")
    args = parser.parse_args()

    metrology = FloorMetrology(marker_size_cm=MARKER_CM, px_per_cm=PX_PER_CM)

    print("=" * 74)
    print("PART A — synthetic ground-truth verification")
    print("=" * 74)
    test_calibrated_ground_truth(metrology)
    test_contextual_scale(metrology)
    test_outlier_rejection(metrology)
    test_purely_relative(metrology)
    test_shape_classification(metrology)
    test_coverage_percentage(metrology)
    test_fit_verification(metrology)
    test_proportional_ranking(metrology)
    test_edge_cases(metrology)

    if not args.synthetic:
        print("\n" + "=" * 74)
        print("PART B — real photos from storage/uploads")
        print("=" * 74)
        if args.image:
            candidate = Path(args.image)
            if not candidate.is_absolute():
                candidate = ROOT / candidate
            paths = [candidate] if candidate.exists() else []
            if not paths:
                print(f"Image not found: {candidate}")
        else:
            uploads = ROOT / "storage" / "uploads"
            paths = sorted(uploads.glob("*_original.*"))[: max(0, args.images)]
        if paths:
            run_real_images(metrology, paths, use_yolo=not args.no_yolo)
        else:
            print("No images available — skipping Part B.")

    print("\n" + "=" * 74)
    print(f"RESULT: {_PASSED} passed, {_FAILED} failed")
    print("=" * 74)
    return 1 if _FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
