"""Diagram 2 - the complete UML class diagram of RoomFit (landscape page).

Evidence: app/services/*.py, app/cv/scene_parse.py, app/cv/depth.py, app/db/models.py (every class, attribute and
operation is checked against the source by verify_class_diagrams.py).
Relationships follow the constructors and signatures:
 - ImageProcessor creates ObjectDetector, RoomAnalyser, SceneParser, DepthEstimator and SceneCache (composition) and
   receives ImageValidator, ArucoDetector and RecommendationService from outside (aggregation);
 - RoomAnalyser creates RoomRegions (dependency); RoomRegions holds RegionBox objects (composition);
 - RecommendationService receives a ClipService (aggregation) and queries the Product and Feedback models (dependency);
 - LayoutService uses Zone, FitCheck and LayoutResult (dependency); LayoutResult holds Placement objects (composition);
   a Placement refers to one layout Product (association);
 - Room3DService uses CornerSuggestion, Room3DResult and RoomCamera (dependency);
 - the seven persistence classes extend the declarative Base (generalization).
Python attributes with a leading underscore are drawn as private members; optional keyword parameters are left out."""
from dl import Canvas
import uml
from uml import klass

W_IN, H_IN = 9.6, 5.62
c = Canvas("02_class_diagram", H_IN, W_IN)
FS, LH = 5.2, 6.8
def K(x, y, w, name, attrs=(), methods=()):
    return klass(c, x, y, w, name, attrs, methods, fs=FS, head_h=12, name_fs=6.2, lh=LH)

# column geometry
C1x, C1w = 0, 100
C2x, C2w = 116, 134
C3x, C3w = 266, 100
C4x, C4w = 382, 100
C5x, C5w = 498, 84
C6x, C6w = 598, 93
G = 9   # vertical gap between stacked classes

# ---------------- column 1 ----------------
iv = K(C1x, 2, C1w, "ImageValidator", ["-settings: Settings"],
       ["+validate(filename: str,", "   content_type: str,", "   raw_bytes: bytes): None"])
ad = K(C1x, iv.b + G, C1w, "ArucoDetector", ["-dictionary", "-parameters", "-detector"],
       ["+detect(image: ndarray):", "   tuple[ndarray, MarkerResult]"])
od = K(C1x, ad.b + G, C1w, "ObjectDetector", ["-model_name: str", "-model"],
       ["+detect(image: ndarray):", "   tuple[ndarray,", "   ObjectDetectionResult]",
        "+detect_objects(image: ndarray):", "   list[DetectedObject]", "+is_available(): bool"])
# ---------------- column 2 ----------------
ip = K(C2x, 2, C2w, "ImageProcessor",
       ["-validator: ImageValidator", "-aruco_detector: ArucoDetector", "-object_detector: ObjectDetector",
        "-scene_parser: SceneParser", "-room_analyser: RoomAnalyser", "-depth_estimator: DepthEstimator",
        "-scenes: SceneCache", "-recommendation_service"],
       ["+process(filename: str, content_type: str,", "   raw_bytes: bytes, ...): ProcessingResult",
        "+preload_models(): dict", "+refresh_occlusion(upload_id: str,", "   point_px: tuple): str | None"])
dp = K(C2x, ip.b + 14, 62, "DepthEstimator", ["-model", "-transform"], ["+disparity(image_bgr):", "   ndarray | None"])
sc = K(C2x + 72, ip.b + 14, 62, "SceneCache", ["-entries: OrderedDict"],
       ["+put(upload_id: str, ...)", "+get(upload_id: str):", "   SceneEntry | None"])
rs_y = max(dp.b, sc.b) + 14
rs = K(C2x, rs_y, C2w, "RecommendationService",
       ["-clip: ClipService", "-embeddings: ndarray | None"],
       ["+remember_room(upload_id: str,", "   vec: ndarray): None", "+similarity_for_room(upload_id: str):",
        "   dict[int, float]", "+ensure_catalog_embeddings(): None", "+recommend(room_image, top_k: int,",
        "   category: str | None): list[dict]"])
cl = K(C1x, rs.cy - 26, C1w, "ClipService", ["-model", "-preprocess", "-device: str"],
       ["+embed_image(image: Image):", "   ndarray", "+embed_images(images: list[Image],", "   batch_size: int): ndarray",
        "+is_available(): bool"])
# ---------------- column 3 ----------------
sp = K(C3x, 2, C3w, "SceneParser", ["-model", "-processor", "-id2label: dict[int, str]"],
       ["+parse(image_bgr: ndarray):", "   ndarray | None", "+parse_scored(image_bgr: ndarray)",
        "+summary(segmentation): list"])
ra = K(C3x, sp.b + G, C3w, "RoomAnalyser", ["-max_zones: int"],
       ["+analyse(image: ndarray,", "   object_boxes: list[RegionBox]):", "   tuple[ndarray, RoomRegions]"])
rr = K(C3x, ra.b + 13, C3w, "RoomRegions",
       ["+floor: RegionBox | None", "+walls: list[RegionBox]", "+windows: list[RegionBox]", "+doors: list[RegionBox]",
        "+placeable_spaces: list[RegionBox]"], ["+floor_estimated(): bool", "+summary(): dict"])
rb = K(C3x, rr.b + 13, C3w, "RegionBox", ["+x: int", "+y: int", "+w: int", "+h: int"],
       ["+to_dict(): dict", "+area(): int"])
# ---------------- column 4 and 5 ----------------
ls = K(C4x, 2, C4w, "LayoutService", [],
       ["+arrange(room: tuple,", "   zones: list[Zone],", "   products: list[Product]):", "   LayoutResult",
        "+check_fit(product: Product,", "   zone: Zone, ...): FitCheck", "+recommend_for_zones(...):", "   list[dict]"])
zo = K(C4x, ls.b + G, C4w, "Zone", ["+id: str", "+x: float", "+z: float", "+width_m: float", "+depth_m: float"], ["+area(): float"])
fc = K(C4x, zo.b + G, C4w, "FitCheck", ["+status: str", "+rotation_deg: int | None", "+reason: str"], ["+fits(): bool"])
lr = K(C4x, fc.b + G, C4w, "LayoutResult", ["+placements: list[Placement]", "+unfilled_zones: list[str]"], ["+to_dict(): dict"])
pr = K(C5x, 2, C5w, "Product", ["+id: int", "+name: str", "+category: str", "+price: float", "+width_m: float"],
       ["+size_trusted(): bool"])
pl = K(C5x, lr.cy - 24, C5w, "Placement", ["+placement_id: str", "+product: Product", "+zone_id: str", "+rotation_deg: int"],
       ["+to_dict(): dict"])
# ---------------- column 6 ----------------
r3 = K(C6x, 2, C6w, "Room3DService", ["-upload_dir: Path", "-processed_dir: Path"],
       ["+suggest_corners(upload_id: str,", "   ...): CornerSuggestion", "+build(upload_id: str,", "   width_m: float, length_m: float,",
        "   height_m: float, ...):", "   Room3DResult"])
cs = K(C6x, r3.b + G, C6w, "CornerSuggestion", ["+corners: list[list[float]]", "+vanishing_point: list[float]", "+image_url: str"],
       ["+to_dict(): dict"])
r3r = K(C6x, cs.b + G, C6w, "Room3DResult", ["+dimensions_m: dict[str, float]", "+textures: dict[str, Any]", "+warnings: list[str]"],
        ["+to_dict(): dict"])
rc = K(C6x, r3r.b + G, C6w, "RoomCamera", ["+f: float", "+width: float", "+height: float"],
       ["+project(x, y, z: ndarray):", "   tuple[ndarray, ...]", "+floor_from_pixel(u, v: float):", "   tuple | None"])

# ---------------- persistence strip ----------------
top_bottoms = max(s.b for s in (od, cl, rs, rb, lr, pr, rc))
sy = top_bottoms + 15
ow = 94
def ox(i): return i * (ow + 4.5)
orm = {}
orm["Order"] = K(ox(0), sy, ow, "Order", ["+id: Integer", "+customer_name: String(200)", "+payment_method: String(50)",
                 "+payment_status: String(20)", "+items: JSONB", "+total_amount: Float", "+status: String(30)"])
orm["Product"] = K(ox(1), sy, ow, "Product", ["+id: Integer", "+name: String(200)", "+category: String(100)", "+price: Float",
                   "+model_url: Text", "+stock: Integer", "+is_hidden: Boolean"])
orm["Feedback"] = K(ox(2), sy, ow, "Feedback", ["+id: Integer", "+upload_id: String(40)", "+product_id: Integer",
                    "+vote: SmallInteger", "+room_embedding: LargeBinary"])
orm["Review"] = K(ox(3), sy, ow, "Review", ["+id: Integer", "+product_id: Integer", "+rating: SmallInteger", "+comment: Text",
                  "+is_hidden: Boolean"])
orm["Event"] = K(ox(4), sy, ow, "Event", ["+id: Integer", "+kind: String(20)", "+product_id: Integer", "+query: String(120)"])
orm["Coupon"] = K(ox(5), sy, ow, "Coupon", ["+id: Integer", "+code: String(32)", "+discount_type: String(10)",
                  "+value: Numeric(12,2)", "+is_active: Boolean"])
orm["RoomLayout"] = K(ox(6), sy, ow, "RoomLayout", ["+id: Integer", "+upload_id: String(40)", "+layout: JSONB"])
strip_b = max(s.b for s in orm.values())
bus = strip_b + 9
base = c.box(392 - 30, bus + 12, 60, 13, "Base", 6.2, bold=True, lw=1.0)
for s in orm.values():
    c.line([(s.cx, s.b), (s.cx, bus)])
c.line([(orm["Order"].cx, bus), (orm["RoomLayout"].cx, bus)])
c.line([(base.cx, bus), (base.cx, base.t)], end="closed")
for s in orm.values():
    c.circle(s.cx, bus, 1.4, filled=True)

# ---------------- relationships ----------------
# ImageProcessor -> parts
for sh in (iv, ad):
    c.line([(ip.l, sh.cy), (sh.r, sh.cy)], start="dia_open")
vx = ip.l - 13
c.line([(ip.l, ip.b - 7), (vx, ip.b - 7), (vx, od.cy), (od.r, od.cy)], start="dia_filled")
c.line([(ip.r, sp.cy), (sp.l, sp.cy)], start="dia_filled")
c.line([(ip.r, ra.cy), (ra.l, ra.cy)], start="dia_filled")
c.line([(dp.cx, ip.b), (dp.cx, dp.t)], start="dia_filled")
c.line([(sc.cx, ip.b), (sc.cx, sc.t)], start="dia_filled")
gx = (dp.r + sc.l) / 2
c.line([(gx, ip.b), (gx, rs.t)], start="dia_open")
# RoomAnalyser ..> RoomRegions ; RoomRegions <>-- RegionBox
c.line([(ra.cx, ra.b), (ra.cx, rr.t)], end="open", dashed=True)
c.line([(rr.cx, rr.b), (rr.cx, rb.t)], start="dia_filled")
c.text(rr.cx + 9, rr.b + 6.5, "0..*", 5, ha="left")
# RecommendationService o-- ClipService ; ..> Product, Feedback
c.line([(rs.l, cl.cy), (cl.r, cl.cy)], start="dia_open") if False else c.line([(rs.l, rs.cy), (cl.r, rs.cy)], start="dia_open")
c.line([(rs.x + 26, rs.b), (rs.x + 26, orm["Product"].t)], end="open", dashed=True)
c.line([(rs.r - 28, rs.b), (rs.r - 28, orm["Feedback"].t)], end="open", dashed=True)
# LayoutService ..> Zone, FitCheck, LayoutResult (trunk in the gutter)
tx = C4x - 8
sy_ = ls.cy
c.line([(ls.l, sy_), (tx, sy_)], dashed=True)
c.line([(tx, sy_), (tx, lr.cy)], dashed=True)
for t in (zo, fc, lr):
    c.line([(tx, t.cy), (t.l, t.cy)], end="open", dashed=True)
# LayoutResult <>-- Placement ; Placement --> Product
c.line([(lr.r, pl.cy), (pl.l, pl.cy)], start="dia_filled")
c.text(lr.r + 8, pl.cy - 8, "0..*", 4.6, ha="center")
c.line([(pl.cx, pl.t), (pr.cx, pr.b)], end="open")
c.text(pl.cx + 3, pl.t - 4, "1", 5, ha="left")
# Room3DService ..> three classes
tx3 = C6x - 8
c.line([(r3.l, r3.cy), (tx3, r3.cy)], dashed=True)
c.line([(tx3, r3.cy), (tx3, rc.cy)], dashed=True)
for t in (cs, r3r, rc):
    c.line([(tx3, t.cy), (t.l, t.cy)], end="open", dashed=True)
c.save()
print("needs height", (base.b + 3) / 72, "upper bottom", top_bottoms, "strip", sy, strip_b)
