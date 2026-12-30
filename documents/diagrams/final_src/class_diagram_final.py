"""Class diagram 1 of 3 — the room-scan pipeline (backend/app/services, backend/app/cv).

Every class, attribute and method below exists in the code (17 Oct 2026):
ImageProcessor.__init__ stores/creates the collaborators shown; injected ones
(passed in by main.py) are aggregation, ones it constructs itself are
composition. Result classes are dataclasses returned by the methods named.
Run: python class_diagram_final.py -> class_diagram_final.svg
"""
from pathlib import Path
from dg import Diagram

OUT = Path(__file__).resolve().parent / "class_diagram_final.svg"
W = 1800
d = Diagram(W, 1900, "RoomFit — Class Diagram 1: Room-scan pipeline")
DC = "#F4F7FB"   # dataclass fill


def cls_h(attrs, methods, stereo=None):
    return 28 + (16 if stereo else 0) + max(1, len(attrs)) * 17 + 10 + max(1, len(methods)) * 17 + 10


def place(x_center, y_bottom, w, name, attrs, methods, stereo=None, fill="#fff"):
    h = cls_h(attrs, methods, stereo)
    return d.uml_class(x_center - w / 2, y_bottom - h, w, name, attrs, methods, stereo, fill)


def place_top(x_center, y_top, w, name, attrs, methods, stereo=None, fill="#fff"):
    return d.uml_class(x_center - w / 2, y_top, w, name, attrs, methods, stereo, fill)


def up(x, y_from, y_to, **kw):
    d.line([(x, y_from), (x, y_to)], **kw)


# ── Row -1: cloud services (aggregated by ScenePipeline) ──
r_1_bottom = 300
cloud = [(1000, "HuggingFaceService", ["-_client", "-_model", "-_vision_model"], ["+detect_scene(path, w, h) dict", "+describe(path, context) str"]),
         (1290, "GroqService", ["-_client", "-_model"], ["+plan_zones(entities, w, h) dict", "+describe(path, context) str"]),
         (1580, "GeminiService", ["-_client", "-_model"], ["+refine_scene(path, s1, s2, w, h)", "+describe(path, context) str"])]
cloud_boxes = [place(cx, r_1_bottom, 270, n, a, m) for cx, n, a, m in cloud]

# ── Row 0: results / helpers above their owners ──
r0_bottom = 560
mr = place(195, r0_bottom, 290, "MarkerResult", ["found: bool", "count: int", "ids: list[int]", "corners: list"], ["(dataclass)"], "dataclass", DC)
rsa = place(885, r0_bottom, 330, "RoomSpaceAnalysis", ["calibration_mode: CalibrationMode", "is_metric_reliable: bool",
                                                       "dimensions: MetricDimensions|None", "warnings: list[str]"], ["+to_dict() dict"], "dataclass", DC)
clip = place(1230, r0_bottom, 250, "ClipService", ["-_model", "-_preprocess", "-_device"],
             ["+embed_image(image) ndarray", "+embed_images(images) ndarray"])

# ── Row 1: collaborators injected by main.py ──
r1_top = 640
ROW1 = [(195, 300, "ArucoDetector", ["-_dictionary", "-_parameters", "-_detector"], ["+detect(image) (ndarray, MarkerResult)"]),
        (540, 300, "ImageValidator", ["-_settings: Settings"], ["+validate(filename, content_type, raw_bytes)", "-_check_size(raw_bytes)", "-_check_integrity(raw_bytes)"]),
        (885, 330, "FloorMetrology", ["-_marker_size_cm: float", "-_px_per_cm: float"], ["+analyze_room_space(...) dict", "+annotate_fit(...) list[dict]", "+fits_in_zone(...) bool"]),
        (1230, 320, "RecommendationService", ["-_clip: ClipService", "-_embeddings: ndarray", "-_colours, -_lumas", "-_rooms: OrderedDict"],
         ["+ensure_catalog_embeddings()", "+recommend(room_image, top_k, ...)", "+similarity_for_room(upload_id) dict"]),
        (1575, 300, "ScenePipeline", ["-_hf: HuggingFaceService|None", "-_groq: GroqService|None", "-_gemini: GeminiService|None"], ["+analyze(image_path, resized) dict"])]
row1 = [place_top(cx, r1_top, w, n, a, m) for cx, w, n, a, m in ROW1]
r1_bottom = max(b[1] + b[3] for b in row1)

# connectors row1 -> row0 (dependencies / association), straight up
up(195, r1_top, r0_bottom, dash="6 4", end="open"); d.label(195, (r1_top + r0_bottom) / 2 + 4, "«returns»", size=11)
up(885, r1_top, r0_bottom, dash="6 4", end="open"); d.label(885, (r1_top + r0_bottom) / 2 + 4, "«returns»", size=11)
up(1230, r1_top, r0_bottom, end="open"); d.label(1230, (r1_top + r0_bottom) / 2 + 4, "1", size=11, italic=False)
# ScenePipeline -> cloud services: trunk at x=1575 goes up through the free gap right of ClipService
bus_y = r_1_bottom + 40
d.line([(1575, r1_top), (1575, bus_y)], start="odiamond")
d.line([(1000, bus_y), (1580, bus_y)])
for cx in (1000, 1290, 1580):
    up(cx, bus_y, r_1_bottom, end="open")
d.label(1660, bus_y + 34, "0..1 each (optional)", size=11)

# ── Row 2: ImageProcessor ──
ip_attrs = ["-_validator: ImageValidator", "-_aruco_detector: ArucoDetector", "-_scene_pipeline: ScenePipeline|None",
            "-_recommendation_service: RecommendationService|None", "-_floor_metrology: FloorMetrology",
            "-_camera_pose_estimator: CameraPoseEstimator", "-_object_detector: ObjectDetector",
            "-_room_analyser: RoomAnalyser", "-_depth_estimator: DepthEstimator",
            "-_scene_parser: SceneParser", "-_scenes: SceneCache"]
ip_methods = ["+process(filename, content_type, raw_bytes, ..., on_stage) ProcessingResult",
              "+refresh_occlusion(upload_id, point_px) str|None",
              "-_save_scan_meta(upload_id, image, regions, ...)", "-_write_occlusion(upload_id, ...) str|None"]
r2_top = r1_bottom + 120
ip = d.uml_class(900 - 300, r2_top, 600, "ImageProcessor", ip_attrs, ip_methods)
ip_bottom = ip[1] + ip[3]
# aggregation bus up to row1
agg_y = r1_bottom + 55
d.line([(900, r2_top), (900, agg_y)], start="odiamond")
d.line([(195, agg_y), (1575, agg_y)])
for cx, *_ in ROW1:
    b = [r for r in row1 if abs(r[0] + r[2] / 2 - cx) < 1][0]
    up(cx, agg_y, b[1] + b[3], end="open")
d.label(1060, agg_y - 8, "injected by main.py (aggregation)", size=11.5)

# ProcessingResult to the left
pr = d.uml_class(60, r2_top + 40, 360, "ProcessingResult", ["upload_id: str", "filename: str", "original_path: str",
                                                           "processed_path: str", "markers: MarkerResult",
                                                           "scene_analysis: dict", "file_size_bytes: int"],
                 ["(dataclass)"], "dataclass", DC)
d.line([(600, r2_top + 120), (420, r2_top + 120)], dash="6 4", end="open")
d.label(510, r2_top + 112, "«creates»", size=11)

# ── Row 3: parts ImageProcessor constructs itself (composition) ──
r3_top = ip_bottom + 120
cols = [180, 468, 756, 1044, 1332, 1620]
ROW3 = [("ObjectDetector", ["-_model_name: str", "-_model (YOLO, lazy)"], ["+detect(image)", "   -> (ndarray, ObjectDetectionResult)", "+detect_objects(image, ...)"]),
        ("RoomAnalyser", ["-_max_zones: int"], ["+analyse(image, object_boxes,", "   object_polygons) (ndarray, RoomRegions)"]),
        ("SceneParser", ["-_model (SegFormer, lazy)", "-_processor", "-_id2label"], ["+parse(image_bgr) ndarray|None", "+standable_mask(seg)", "+contact_mask(seg)"]),
        ("DepthEstimator", ["-_model (MiDaS, lazy)", "-_transform"], ["+disparity(image_bgr) ndarray|None"]),
        ("SceneCache", ["-_entries: OrderedDict", "-_max: int (8)", "-_lock"], ["+put(upload_id, image, disparity, mask)", "+get(upload_id) SceneEntry|None"]),
        ("CameraPoseEstimator", ["-_marker_size_m: float", "-_hfov_deg: float"], ["+with_hfov(hfov_deg)", "+estimate(corners, shape, target)", "+estimate_assumed(shape, target)"])]
row3 = [place_top(cx, r3_top, 280, n, a, m) for cx, (n, a, m) in zip(cols, ROW3)]
r3_bottom = max(b[1] + b[3] for b in row3)
comp_y = ip_bottom + 55
d.line([(900, ip_bottom), (900, comp_y)], start="diamond")
d.line([(cols[0], comp_y), (cols[-1], comp_y)])
for cx in cols:
    up(cx, comp_y, r3_top, end="open")
d.label(1150, comp_y - 8, "constructed in __init__ (composition)", size=11.5)

# ── Row 4: results of row-3 methods ──
r4_top = r3_bottom + 90
ROW4 = [(0, "DetectedObject", ["label: str", "confidence: float", "x, y, w, h: int", "polygon: list|None"], ["+to_dict() dict"]),
        (1, "RoomRegions", ["floor: RegionBox|None", "walls, windows, doors", "placeable_spaces: list", "floor_mask, placeable_mask"], ["+summary() dict"]),
        (4, "SceneEntry", ["image_bgr: ndarray", "disparity: ndarray", "floor_mask: ndarray|None"], ["(dataclass)"]),
        (5, "CameraPose", ["position, target", "fov_deg, camera_height_m", "source: 'marker'|'assumed'", "floor_homography"], ["+floor_to_pixels(points)", "+to_dict() dict"])]
for col, n, a, m in ROW4:
    place_top(cols[col], r4_top, 280, n, a, m, "dataclass", DC)
    up(cols[col], r3_bottom if col != 1 else row3[1][1] + row3[1][3], r4_top, dash="6 4", end="open")
rb = place_top(cols[3], r4_top, 280, "RegionBox", ["x, y, w, h: int", "id: str|None", "method: str|None"], ["+to_dict() dict", "+area: int"], "dataclass", DC)
rr_right = cols[1] + 140
d.line([(rr_right, r4_top + 70), (cols[3] - 140, r4_top + 70)], end="open")
d.label(cols[3] - 160, r4_top + 62, "*", size=12, italic=False)
d.label(cols[2], r4_top + 62, "walls, doors, ... : list[RegionBox]", size=11)
for col, lab in [(0, "«returns»"), (1, "«returns»"), (4, "stores"), (5, "«returns»")]:
    top = row3[col][1] + row3[col][3]
    d.label(cols[col], (top + r4_top) / 2 + 4, lab, size=11)

# Legend
ly = 1860
d.line([(40, ly), (110, ly)], start="odiamond", end="open"); d.text(120, ly + 5, "aggregation (injected)", size=12.5)
d.line([(330, ly), (400, ly)], start="diamond", end="open"); d.text(410, ly + 5, "composition (created inside)", size=12.5)
d.line([(640, ly), (710, ly)], end="open"); d.text(720, ly + 5, "association", size=12.5)
d.line([(830, ly), (900, ly)], dash="6 4", end="open"); d.text(910, ly + 5, "dependency (returns / creates)", size=12.5)
d.text(W - 30, ly + 5, "Source: diagrams/final_src/class_diagram_final.py", size=12, anchor="end", fill="#666")
d.h = ly + 30
d.save(OUT)
