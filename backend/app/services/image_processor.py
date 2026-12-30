"""Image Processing Pipeline — v6 (Hybrid: CV zones + YOLO objects + AI)"""

import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Callable
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.config import Settings
from app.core.exceptions import ImageProcessingError, StorageError
from app.services.image_validator import ImageValidator
from app.services.aruco_detector import ArucoDetector, MarkerResult
from app.services.scene_pipeline import ScenePipeline
from app.services.object_detector import ObjectDetector
from app.services.room_analyser import RoomAnalyser, RegionBox, append_legend
from app.services.room_style import analyze_room_style
from app.services.scene_cache import SceneCache
from app.cv import depth as depth_cv
from app.cv import room_objects, scene_elements, scene_parse
from app.cv import free_space
from app.cv.camera_pose import (
    CameraPoseEstimator,
    estimate_camera_height,
    estimate_horizon_from_lines,
    estimate_horizon_row,
    lens_hfov_deg,
)
from app.cv.floor_debug import draw_floor_grid
from app.cv.metrology import FloorMetrology

logger = logging.getLogger(__name__)

_FRONTEND_ROOT = Path(__file__).resolve().parents[3] / "frontend"

FONT = cv2.FONT_HERSHEY_SIMPLEX

# BGR colours for YOLO object labels
_OBJ_CLR = {
    "Person":       (  0, 100, 255),
    "Chair":        ( 50, 170, 255),
    "Sofa / Couch": ( 50, 170, 255),
    "Bed":          (255, 100,   0),
    "Dining Table": (255, 100,   0),
    "Laptop":       (  0,  80, 200),
    "Book":         (150, 150,   0),
    "TV / Monitor": (  0,  80, 200),
    "Potted Plant": ( 60, 200,  60),
    "Bottle":       (  0, 200, 200),
    "Cup":          (  0, 200, 200),
    "Cell Phone":   (  0,  80, 200),
    "Backpack":     (180,   0, 180),
}
_DEFAULT_CLR = (200, 120, 50)


@dataclass
class ProcessingResult:
    upload_id:       str
    filename:        str
    original_path:   str
    processed_path:  str
    markers:         MarkerResult
    scene_analysis:  dict
    file_size_bytes: int


def measurement_masks(regions, classical_placeable):
    """(placeable_mask, floor_mask) that measurement reads for these regions."""
    if regions is None:
        return classical_placeable, None
    if regions.floor_source == "segmentation" and regions.floor_mask is not None:
        return regions.floor_mask, regions.floor_mask
    placeable = getattr(regions, "placeable_mask", None)
    if placeable is None:
        masks = getattr(regions, "placeable_masks", None) or []
        placeable = masks[0] if masks else classical_placeable
    return placeable, regions.floor_mask


class ImageProcessor:
    def __init__(
        self,
        settings:       Settings,
        validator:      ImageValidator,
        aruco_detector: ArucoDetector,
        scene_pipeline: ScenePipeline = None,
        recommendation_service = None,
        floor_metrology: FloorMetrology | None = None,
        camera_pose_estimator: CameraPoseEstimator | None = None,
    ) -> None:
        self._settings       = settings
        self._validator      = validator
        self._aruco_detector = aruco_detector
        self._scene_pipeline = scene_pipeline
        self._recommendation_service = recommendation_service
        marker_size_cm = getattr(settings, "MARKER_SIZE_CM", 20.0)
        self._floor_metrology = floor_metrology or FloorMetrology(
            marker_size_cm=marker_size_cm,
        )
        self._camera_pose_estimator = camera_pose_estimator or CameraPoseEstimator(
            marker_size_cm=marker_size_cm,
        )
        self._object_detector = ObjectDetector(model_name="yolov8n-seg.pt")
        self._room_analyser   = RoomAnalyser(max_zones=getattr(settings, "MAX_EMPTY_ZONES", 12))
        # Loads on first use, not here: the weights are a large download and
        # most of the pipeline runs fine without them.
        self._depth_estimator = depth_cv.DepthEstimator()
        self._scene_parser = scene_parse.SceneParser()
        # Recent scans' depth, so occlusion can be recut when furniture moves.
        self._scenes = SceneCache()

        self._upload_dir    = Path(settings.UPLOAD_DIR)
        self._processed_dir = Path(settings.PROCESSED_DIR)
        self._upload_dir.mkdir(parents=True, exist_ok=True)
        self._processed_dir.mkdir(parents=True, exist_ok=True)

    def preload_models(self) -> dict[str, float | None]:
        """Load YOLO and SegFormer now and run each once on a blank frame."""
        import time

        warm = np.full((360, 640, 3), 127, dtype=np.uint8)
        timings: dict[str, float | None] = {}
        for name, run in (
            ("YOLO", lambda: self._object_detector.detect(warm)),
            ("SegFormer", lambda: self._scene_parser.parse_scored(warm)),
        ):
            started = time.perf_counter()
            try:
                run()
                loaded = (
                    getattr(self._object_detector, "_model", None) is not None
                    if name == "YOLO" else bool(self._scene_parser.id2label)
                )
                timings[name] = round(time.perf_counter() - started, 2) if loaded else None
            except Exception as exc:
                logger.warning("%s preload failed (non-fatal): %s", name, exc)
                timings[name] = None
        return timings

    # ── Main entry ────────────────────────────────────────────────────

    def process(
        self, *, filename: str, content_type: str, raw_bytes: bytes,
        category: str | None = None,
        subcategory: str | None = None,
        max_price: float | None = None,
        color: str | None = None,
        room_size_m: tuple[float, float, float | None] | None = None,
        room_unit: str = "m",
        on_stage: Callable[[str], None] | None = None,
    ) -> ProcessingResult:
        def stage(name: str) -> None:
            if on_stage is None:
                return
            try:
                on_stage(name)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Progress callback failed (continuing): %s", exc)

        # 1. Validate
        stage("validating")
        self._validator.validate(
            filename=filename, content_type=content_type, raw_bytes=raw_bytes,
        )

        # 2. Save original
        upload_id      = uuid.uuid4().hex
        ext            = Path(filename).suffix.lower() or ".jpg"
        original_name  = f"{upload_id}_original{ext}"
        processed_name = f"{upload_id}_processed{ext}"
        stage_name     = f"{upload_id}_stage{ext}"
        original_path  = self._upload_dir    / original_name
        processed_path = self._processed_dir / processed_name
        stage_path     = self._processed_dir / stage_name

        try:
            original_path.write_bytes(raw_bytes)
        except OSError as exc:
            raise StorageError("Failed to save uploaded file.", details={"reason": str(exc)})

        # 3. Decode + resize
        try:
            arr   = np.frombuffer(raw_bytes, np.uint8)
            image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if image is None:
                raise ImageProcessingError("OpenCV could not decode the image.")
            h, w = image.shape[:2]
            if w > 1280:
                scale = 1280 / w
                image = cv2.resize(image, (1280, int(h * scale)), interpolation=cv2.INTER_AREA)
        except ImageProcessingError:
            raise
        except Exception as exc:
            raise ImageProcessingError("Preprocessing failed.", details={"reason": str(exc)})

        clean_image = image.copy()

        # 4. ArUco markers
        stage("detecting")
        marker_result = MarkerResult(found=False, count=0)
        try:
            image, marker_result = self._aruco_detector.detect(image)
        except Exception as exc:
            logger.warning("ArUco detection failed (continuing): %s", exc)

        # 5. YOLO object detection on CLEAN image
        yolo_objects = []
        object_boxes = []
        object_polygons: list = []
        try:
            _, yolo_result = self._object_detector.detect(clean_image)
            yolo_objects = yolo_result.detected
            object_boxes = [
                RegionBox(x=o.x, y=o.y, w=o.w, h=o.h) for o in yolo_objects
            ]
            # Segmentation outlines, where YOLO produced them. The analyser
            # uses these instead of boxes to decide what floor is occupied.
            object_polygons = [o.polygon for o in yolo_objects]
            logger.info("YOLO: %d objects %s", len(yolo_objects), [o.label for o in yolo_objects])
        except Exception as exc:
            logger.warning("YOLO failed (continuing): %s", exc)

        segmentation, seg_confidence = self._scene_parser.parse_scored(clean_image)
        semantic = scene_elements.extract_elements(
            segmentation, self._scene_parser.id2label, seg_confidence,
        )
        if not semantic.usable:
            logger.info("Semantic elements unusable (%s); classical detection used.", semantic.reason)

        # 6. RoomAnalyser — floor/walls/placeable(GREEN)/blocked overlays
        stage("mapping")
        regions = None
        try:
            annotated, regions = self._room_analyser.analyse(
                clean_image, object_boxes, object_polygons=object_polygons,
                semantic=semantic, object_labels=[o.label for o in yolo_objects],
            )
        except Exception as exc:
            logger.warning("RoomAnalyser failed (continuing): %s", exc)
            annotated = clean_image.copy()

        image_quality = room_objects.assess_image_quality(clean_image.shape[1], clean_image.shape[0])
        room_objs: list[dict] = []
        object_kind_map = None
        try:
            floor_for_objects = getattr(regions, "floor_mask", None) if regions is not None else None
            if floor_for_objects is None:
                floor_for_objects = semantic.floor_mask
            room_objs, object_kind_map = room_objects.detect_room_objects(
                (clean_image.shape[1], clean_image.shape[0]),
                semantic.items if semantic.usable else [],
                yolo_objects,
                picture_mask=room_objects.label_mask(
                    segmentation, self._scene_parser.id2label, room_objects.PICTURE_LABELS),
                floor_mask=floor_for_objects,
                quality=image_quality,
            )
            logger.info("Room objects: %s", [(o["label"], o["kind"], o["confidence"]) for o in room_objs])
        except Exception as exc:
            logger.warning("Room objects failed (continuing): %s", exc)
        if image_quality["status"] != "ok":
            logger.warning("Image quality: %s", image_quality["message"])

        # 7. Draw YOLO boxes on top
        annotated = _draw_yolo_boxes(annotated, yolo_objects)
        # The colour key sits below the photo, never over it.
        annotated = append_legend(
            annotated,
            floor_estimated=regions is not None and regions.floor_estimated,
        )

        # 8. Save processed (CV-annotated) image
        try:
            cv2.imwrite(str(processed_path), annotated)
        except Exception as exc:
            raise StorageError("Failed to save processed image.", details={"reason": str(exc)})

        # 9. Save stage (clean) for AI pipeline
        try:
            cv2.imwrite(str(stage_path), clean_image)
        except Exception as exc:
            raise StorageError("Failed to save stage image.", details={"reason": str(exc)})

        # 10. AI Scene Pipeline (data for frontend — does NOT overwrite CV image)
        scene_analysis = {"step1": {}, "step2": {}, "step3": {}, "items": [], "timings": {}}
        if self._scene_pipeline is not None:
            ai_tmp = self._processed_dir / f"{upload_id}_ai_tmp{ext}"
            try:
                scene_analysis = self._scene_pipeline.analyze(
                    image_path=str(ai_tmp),
                    resized_image_path=str(stage_path),
                )
            except Exception as exc:
                logger.warning("ScenePipeline failed (non-fatal): %s", exc)
            finally:
                # Removed on failure too, so a failed cloud step leaves no file.
                ai_tmp.unlink(missing_ok=True)

        # 10b. Floor metrology first — fit checks need zone centimetres
        placeable_mask = None
        floor_mask = None
        marker_corners = None
        if regions is not None:
            # The whole open floor, not one zone of it: zones are rectangles
            # cut from this mask, and free-space measurement needs all of it.
            placeable_mask = getattr(regions, "placeable_mask", None)
            if placeable_mask is None:
                masks = getattr(regions, "placeable_masks", None) or []
                placeable_mask = masks[0] if masks else None
            floor_mask = getattr(regions, "floor_mask", None)
        if marker_result.corners:
            marker_corners = marker_result.corners[0]

        contact_mask = None
        if segmentation is not None:
            contact_mask = self._scene_parser.contact_mask(segmentation)
            if contact_mask is None:
                contact_mask = np.zeros(segmentation.shape[:2], dtype=np.uint8)
        if regions is not None and regions.floor_source == "segmentation":
            logger.info(
                "Scene parse: %s",
                ", ".join(
                    f"{name} {pct * 100:.0f}%"
                    for name, pct in self._scene_parser.summary(segmentation)
                ),
            )
            logger.info(
                "Scene parse: standable floor %.1f%% of frame (open zones %.1f%%).",
                float((regions.floor_mask > 0).mean()) * 100.0,
                float((placeable_mask > 0).mean()) * 100.0
                if placeable_mask is not None else 0.0,
            )
            placeable_mask, floor_mask = measurement_masks(regions, placeable_mask)
        elif regions is not None and regions.floor_source == "estimated":
            logger.warning("Floor not detected: measurements use an ESTIMATED floor region.")

        room_space = None
        if self._floor_metrology is not None:
            try:
                reference_objects = [o.to_dict() for o in yolo_objects]
                if regions is not None:
                    for door in regions.doors:
                        reference_objects.append({
                            "label": "Door",
                            "confidence": 0.5,
                            **door.to_dict(),
                        })
                room_space = self._floor_metrology.analyze_room_space(
                    room_image=clean_image,
                    placeable_mask=placeable_mask if placeable_mask is not None
                    else np.zeros(clean_image.shape[:2], dtype=np.uint8),
                    detected_objects=reference_objects,
                    marker_corners=marker_corners,
                    floor_mask=floor_mask,
                )
            except Exception as exc:
                logger.warning("FloorMetrology failed (non-fatal): %s", exc)
                room_space = None

        # 10d. Placement zone — where furniture stands on the floor. Used to
        # aim the camera pose; the 3D viewer renders the model there.
        ih, iw = clean_image.shape[:2]
        zone_box = None
        if regions is not None and regions.placeable_spaces:
            zone_box = regions.placeable_spaces[0].to_dict()
            if regions.floor is not None:
                floor = regions.floor.to_dict()
                zone_box = {
                    "x": int(zone_box["x"]),
                    "y": int(floor["y"]),
                    "w": int(zone_box["w"]),
                    "h": int(floor["h"]),
                }
        if zone_box is None:
            zone_box = {
                "x": int(iw * 0.14),
                "y": int(ih * 0.42),
                "w": int(iw * 0.72),
                "h": int(ih * 0.50),
            }
        # Placement box is for compositing only — analysis zones are unchanged.
        min_w = int(iw * 0.42)
        if zone_box["w"] < min_w:
            cx = zone_box["x"] + zone_box["w"] // 2
            zone_box["w"] = min_w
            zone_box["x"] = max(0, min(cx - min_w // 2, iw - min_w))
        min_h = int(ih * 0.36)
        if zone_box["h"] < min_h:
            zone_box["h"] = min_h
            zone_box["y"] = max(0, min(zone_box["y"], ih - min_h))
        zone_box["x"] = max(0, min(int(zone_box["x"]), iw - 1))
        zone_box["y"] = max(0, min(int(zone_box["y"]), ih - 1))
        zone_box["w"] = max(1, min(int(zone_box["w"]), iw - zone_box["x"]))
        zone_box["h"] = max(1, min(int(zone_box["h"]), ih - zone_box["y"]))

        target_point = (
            zone_box["x"] + zone_box["w"] / 2.0,
            zone_box["y"] + zone_box["h"] * 0.75,
        )
        object_dicts = [o.to_dict() for o in yolo_objects]
        horizon_row = estimate_horizon_from_lines(clean_image)
        # Kept with the scan so the 3D view knows how far to trust the horizon.
        horizon_source = "lines" if horizon_row is not None else "objects"
        camera_height = None
        if horizon_row is not None:
            camera_height = estimate_camera_height(object_dicts, horizon_row)
        else:
            horizon_row = estimate_horizon_row(object_dicts, (ih, iw))
        assumed_pose_kwargs = {"horizon_y": horizon_row}
        if camera_height is not None:
            assumed_pose_kwargs["camera_height_m"] = camera_height

        hfov_deg, lens_source = lens_hfov_deg(raw_bytes, (ih, iw))
        pose_estimator = self._camera_pose_estimator.with_hfov(hfov_deg)

        pose = None
        if marker_corners is not None:
            pose = pose_estimator.estimate(
                marker_corners, (ih, iw), target_image_point=target_point,
            )
        if pose is None:
            # 3D is the only in-room preview now, so a photo without a usable
            # marker still needs a pose — an assumed one, flagged as such.
            pose = pose_estimator.estimate_assumed(
                (ih, iw), target_point, **assumed_pose_kwargs,
            )
        free_area = None
        if pose is not None and placeable_mask is not None:
            free_area = free_space.analyse(
                placeable_mask, pose, (ih, iw),
                floor_mask=floor_mask, contact_mask=contact_mask,
            )
        if free_area is not None:
            refined_point = free_area.point_px
            if marker_corners is not None:
                refined = pose_estimator.estimate(
                    marker_corners, (ih, iw), target_image_point=refined_point,
                )
            else:
                refined = pose_estimator.estimate_assumed(
                    (ih, iw), refined_point, **assumed_pose_kwargs,
                )
            if refined is not None:
                pose = refined

        # 10c. CLIP ranking, then keep items that physically fit the empty floor
        stage("recommending")
        # Colour and lighting of the surfaces the furniture will sit against.
        room_style = analyze_room_style(
            clean_image,
            floor_mask=floor_mask,
            wall_boxes=regions.walls if regions is not None else (),
        )
        zone_area_cm2 = ((room_space or {}).get("dimensions") or {}).get("area_cm2")
        # Shape of the free area, used to judge fit when scale is unknown.
        zone_aspect = ((room_space or {}).get("relative") or {}).get("aspect_ratio")
        if free_area is not None:
            zone_area_cm2 = free_area.area_m2 * 10_000.0
            zone_aspect = free_area.width_m / max(free_area.depth_m, 1e-6)

        recommendations: list[dict] = []
        rec_report: dict = {}
        if self._recommendation_service is not None:
            try:
                recommendations = self._recommendation_service.recommend(
                    Image.fromarray(cv2.cvtColor(clean_image, cv2.COLOR_BGR2RGB)),
                    top_k=32, category=category, diverse=False,
                    subcategory=subcategory, max_price=max_price,
                    color=color,
                    room_size_m=room_size_m,
                    room_style=room_style,
                    zone_area_cm2=zone_area_cm2,
                    zone_aspect=zone_aspect,
                    report=rec_report,
                    upload_id=upload_id,
                )
            except Exception as exc:
                logger.warning("Recommendation lookup failed (non-fatal): %s", exc)

        if self._floor_metrology is not None and recommendations:
            try:
                h, w = clean_image.shape[:2]
                recommendations = self._floor_metrology.annotate_fit(
                    room_space or {},
                    recommendations,
                    placeable_mask=placeable_mask,
                    marker_corners=marker_corners,
                    image_shape=(h, w),
                )
            except Exception as exc:
                logger.warning("Fit annotation failed (non-fatal): %s", exc)

        if free_area is not None:
            free_cm = [
                round(free_area.max_width_m * 100.0),
                round(free_area.max_depth_m * 100.0),
            ]
            for rec in recommendations:
                width_cm, depth_cm = rec.get("width_cm"), rec.get("depth_cm")
                if width_cm and depth_cm:
                    status = free_space.fit_status(free_area, width_cm, depth_cm)
                    rec["fits"] = status == "fits"
                    rec["fit_status"] = status
                    rec["free_space_cm"] = free_cm

        fitting = [r for r in recommendations if r.get("fits") is True]
        rest = [r for r in recommendations if r.get("fits") is not True]
        measured = free_area is not None and free_area.scale_source == "marker"
        for rec in rest:
            rec["oversized"] = measured or rec.get("fit_status") == "too_large"
        # Clear overruns last, so the first piece staged is one that fits.
        rest.sort(key=lambda r: bool(r.get("oversized")))
        if measured:
            rec_report["removed_size"] = len(rest)
            recommendations = _diversify_recommendations(fitting, limit=6)
            if not recommendations:
                rec_report["size_fallback"] = 1
                recommendations = _diversify_recommendations(rest, limit=6)
        else:
            if free_area is not None:
                # Reported so the UI can explain the ordering, but nothing was
                # removed — this must not read as a reason the page is empty.
                rec_report["oversized_estimated"] = len(rest)
            recommendations = _diversify_recommendations(fitting + rest, limit=6)

        occlusion_path = None
        if free_area is not None:
            stage("finishing")
            disparity = self._depth_estimator.disparity(clean_image)
            if disparity is not None:
                # Kept so the layer can be recut if the shopper moves the piece.
                self._scenes.put(upload_id, clean_image, disparity, floor_mask)
            occlusion_path = self._write_occlusion(
                upload_id, clean_image, disparity, floor_mask, free_area.point_px,
            )

        camera_pose = pose.to_dict() if pose is not None else None
        placement = (
            free_space.placement_frame(placeable_mask, pose, (ih, iw))
            if free_area is not None else None
        )

        debug_name = f"{upload_id}_floorgrid{ext}"
        try:
            cv2.imwrite(
                str(self._processed_dir / debug_name),
                draw_floor_grid(clean_image, pose, free_area=free_area),
            )
            debug_path = f"/processed/{debug_name}"
        except Exception as exc:
            logger.warning("Floor debug image failed (non-fatal): %s", exc)
            debug_path = None
        if pose is not None:
            logger.info(
                "Camera pose (%s) — height=%.2fm radius=%.2fm reproj=%.2fpx",
                pose.source, pose.camera_height_m, pose.orbit_radius_m,
                pose.reprojection_error_px,
            )
        else:
            logger.info("No camera pose available — 3D placement disabled for this photo.")

        # 11. Enrich response with YOLO + zone data
        scene_analysis["yolo_objects"] = [o.to_dict() for o in yolo_objects]
        scene_analysis["recommendations"] = recommendations
        scene_analysis["room_space"] = room_space
        scene_analysis["camera_pose"] = camera_pose
        scene_analysis["room_style"] = room_style.to_dict()
        scene_analysis["image_quality"] = image_quality
        scene_analysis["objects"] = [
            {k: o[k] for k in ("id", "label", "kind", "confidence", "box")} for o in room_objs]
        scene_analysis["free_space"] = free_area.to_dict() if free_area else None
        scene_analysis["placement"] = placement
        if room_size_m:
            # Echoed back so the result can name the room the shopper measured,
            # in the unit they used; geometry stays in metres throughout.
            rec_report["room_size"] = {
                "width_m": room_size_m[0], "length_m": room_size_m[1],
                "height_m": room_size_m[2], "unit": room_unit,
            }
        scene_analysis["recommendation_filter"] = rec_report
        scene_analysis["occlusion_url"] = occlusion_path
        scene_analysis["floor_debug_url"] = debug_path
        if regions:
            scene_analysis["regions"] = regions.summary()
            scene_analysis["regions"]["segmentation"] = {
                "usable": semantic.usable,
                "reason": semantic.reason,
                "mean_confidence": semantic.mean_confidence,
            }
            scene_analysis["zones"] = pixel_zones(regions.placeable_spaces, clean_image.shape[:2])

        # Kept for the 3D room view (room_3d_service), which re-reads the
        # scan after the shopper enters the room's dimensions.
        self._save_scan_meta(
            upload_id, clean_image, regions, placeable_mask, marker_corners,
            horizon_row, hfov_deg, lens_source=lens_source, horizon_source=horizon_source,
            objects=room_objs, object_kind_map=object_kind_map, image_quality=image_quality,
        )

        # 12. Cleanup
        try:
            stage_path.unlink(missing_ok=True)
        except Exception:
            pass

        logger.info(
            "Pipeline done — id=%s markers=%s yolo=%d ai_items=%d recs=%d pose=%s",
            upload_id, marker_result.ids,
            len(yolo_objects), len(scene_analysis.get("items", [])),
            len(recommendations), pose.source if pose is not None else "none",
        )

        return ProcessingResult(
            upload_id=upload_id,
            filename=filename,
            original_path=f"/uploads/{original_name}",
            processed_path=f"/processed/{processed_name}",
            markers=marker_result,
            scene_analysis=scene_analysis,
            file_size_bytes=len(raw_bytes),
        )

    # ── Scan metadata for the 3D room view ────────────────────────────

    def _save_scan_meta(
        self,
        upload_id: str,
        image_bgr: np.ndarray,
        regions,
        free_mask: np.ndarray | None,
        marker_corners,
        horizon_row: float | None,
        hfov_deg: float,
        lens_source: str | None = None,
        horizon_source: str | None = None,
        objects: list[dict] | None = None,
        object_kind_map: np.ndarray | None = None,
        image_quality: dict | None = None,
    ) -> None:
        """Write what the 3D room view needs, so it never re-runs the pipeline."""
        ih, iw = image_bgr.shape[:2]
        try:
            if free_mask is not None:
                cv2.imwrite(str(self._processed_dir / f"{upload_id}_free.png"), free_mask)
            meta = {
                "image_size": [int(iw), int(ih)],
                "hfov_deg": float(hfov_deg),
                # "exif" = read from the photo, "default" = assumed. Never guessed
                # from the number: 65.0 is also a real lens.
                "lens_source": lens_source,
                "horizon_source": horizon_source,
                "horizon_row": float(horizon_row) if horizon_row is not None else None,
                "marker_corners": (
                    [[float(x), float(y)] for x, y in marker_corners]
                    if marker_corners is not None else None
                ),
                "marker_size_cm": float(getattr(self._settings, "MARKER_SIZE_CM", 20.0)),
                "floor": regions.floor.to_dict() if regions is not None and regions.floor else None,
                "floor_source": regions.floor_source if regions is not None else None,
                "walls": [b.to_dict() for b in regions.walls] if regions is not None else [],
                "doors": [b.to_dict() for b in regions.doors] if regions is not None else [],
                "windows": [b.to_dict() for b in regions.windows] if regions is not None else [],
                # Doubted candidates: reported with their source, never drawn as openings.
                "uncertain_doors": [b.to_dict() for b in regions.uncertain_doors] if regions is not None else [],
                "uncertain_windows": [b.to_dict() for b in regions.uncertain_windows] if regions is not None else [],
                "zones": pixel_zones(regions.placeable_spaces, (ih, iw)) if regions is not None else [],
                "objects": list(objects or []),
                "image_quality": image_quality,
            }
            if object_kind_map is not None and object_kind_map.any():
                cv2.imwrite(str(self._processed_dir / f"{upload_id}_objects.png"), object_kind_map)
            (self._processed_dir / f"{upload_id}_scan.json").write_text(
                json.dumps(meta), encoding="utf-8")
        except Exception as exc:
            logger.warning("Scan metadata not saved (non-fatal): %s", exc)

    # ── Occlusion ─────────────────────────────────────────────────────

    def refresh_occlusion(self, upload_id: str, point_px: tuple[float, float]) -> str | None:
        """Recut a scan's occlusion layer for furniture now standing at `point_px`."""
        entry = self._scenes.get(upload_id)
        if entry is None:
            return None
        return self._write_occlusion(
            upload_id,
            entry.image_bgr,
            entry.disparity.astype(np.float32),
            entry.floor_mask,
            point_px,
        )

    def _write_occlusion(
        self,
        upload_id: str,
        image_bgr: np.ndarray,
        disparity: np.ndarray | None,
        floor_mask: np.ndarray | None,
        point_px: tuple[float, float],
    ) -> str | None:
        """Save the occlusion layer for furniture at `point_px`; its URL, or None."""
        mask = depth_cv.occlusion_mask(disparity, point_px, floor_mask=floor_mask)
        layer = depth_cv.occlusion_layer(image_bgr, mask) if mask is not None else None
        if layer is None:
            return None
        # PNG regardless of the upload's format: the layer is mostly
        # transparent and JPEG has no alpha to carry that.
        name = f"{upload_id}_occlusion.png"
        try:
            cv2.imwrite(str(self._processed_dir / name), layer)
        except Exception as exc:
            logger.warning("Occlusion layer not saved (non-fatal): %s", exc)
            return None
        logger.info(
            "Occlusion layer: %.1f%% of frame draws over the furniture.",
            float((mask > 0).mean()) * 100.0,
        )
        # The file is rewritten in place when the piece moves, so the URL
        # carries a version or the browser keeps showing the old cut.
        return f"/processed/{name}?v={time.time_ns()}"


def _diversify_recommendations(items: list[dict], limit: int = 6) -> list[dict]:
    """Prefer one product per subcategory, then fill remaining slots."""
    picked: list[dict] = []
    seen_sub: set[str] = set()
    seen_ids: set[int] = set()
    for rec in items:
        sub = str(rec.get("subcategory") or "")
        pid = rec.get("id")
        if pid in seen_ids or sub in seen_sub:
            continue
        picked.append(rec)
        seen_ids.add(pid)
        if sub:
            seen_sub.add(sub)
        if len(picked) >= limit:
            return picked
    for rec in items:
        pid = rec.get("id")
        if pid in seen_ids:
            continue
        picked.append(rec)
        seen_ids.add(pid)
        if len(picked) >= limit:
            break
    return picked


# ── YOLO box drawing (on top of zone overlays) ────────────────────────

def _draw_yolo_boxes(image: np.ndarray, objects) -> np.ndarray:
    """Draw YOLO object outlines (real segmentation shape when available,
    falling back to a bounding box) with labels."""
    h, w = image.shape[:2]
    for obj in objects:
        colour = _OBJ_CLR.get(obj.label, _DEFAULT_CLR)
        polygon = getattr(obj, "polygon", None)

        if polygon and len(polygon) >= 3:
            pts = np.array(polygon, dtype=np.int32).reshape((-1, 1, 2))
            overlay = image.copy()
            cv2.fillPoly(overlay, [pts], colour)
            cv2.addWeighted(overlay, 0.25, image, 0.75, 0, image)
            cv2.polylines(image, [pts], True, colour, 2, cv2.LINE_AA)
            lx0, ly0 = int(pts[:, 0, 0].min()), int(pts[:, 0, 1].min())
        else:
            x1, y1 = obj.x, obj.y
            x2, y2 = obj.x + obj.w, obj.y + obj.h
            overlay = image.copy()
            cv2.rectangle(overlay, (x1, y1), (x2, y2), colour, -1)
            cv2.addWeighted(overlay, 0.15, image, 0.85, 0, image)
            cv2.rectangle(image, (x1, y1), (x2, y2), colour, 2, cv2.LINE_AA)
            lx0, ly0 = x1, y1

        # Label
        label = f"{obj.label} {int(obj.confidence * 100)}%"
        scale = max(w / 1800, 0.44)
        (tw, th), bl = cv2.getTextSize(label, FONT, scale, 2)
        lx = max(2, min(lx0, w - tw - 12))
        ly = ly0 - 6 if ly0 - th - 6 >= 0 else ly0 + th + 8
        ly = max(th + 6, min(ly, h - bl - 2))
        cv2.rectangle(image, (lx - 4, ly - th - 5), (lx + tw + 4, ly + bl + 2), (20, 20, 20), -1)
        cv2.rectangle(image, (lx - 4, ly - th - 5), (lx, ly + bl + 2), colour, -1)
        cv2.putText(image, label, (lx + 2, ly), FONT, scale, (255, 255, 255), 2, cv2.LINE_AA)

    return image


# ── Empty zones in image pixels ───────────────────────────────────────────

ZONE_METHOD_CONFIDENCE = {"strict": 0.6, "fallback": 0.3}


def pixel_zones(boxes, image_hw: tuple[int, int]) -> list[dict]:
    """Every empty zone as the scan found it, largest first."""
    h, w = image_hw
    frame = float(max(h * w, 1))
    return [
        {
            **box.to_dict(),
            "area_px": int(box.area),
            "area_frac": round(box.area / frame, 4),
            "confidence": ZONE_METHOD_CONFIDENCE.get(getattr(box, "method", None), 0.4),
            "source": "auto",
            "units": "px",
            "dims_status": "estimated",
        }
        for box in boxes
    ]
