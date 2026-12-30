"""RoomFit - UML class diagram of the CURRENT implementation (editable source).

Run:  python RoomFit_Class_Diagram_source.py     -> RoomFit_Class_Diagram.png / .svg / .pdf  (next to this file)

Everything drawn here was read from the code in smartroomfit/backend/app (see verify_class_diagram.py, which checks
every class, attribute and operation name against the source with the ast module).

Notation (explained here only: the diagram itself carries no legend)
  - A solid line with a filled diamond is composition: the diamond is at the OWNER, and the owner creates the part
    (ImageProcessor builds its own detectors; LayoutResult holds its Placements).
  - A solid line with an open diamond is aggregation: the owner receives the part from outside (constructor argument).
  - A dashed line with an open arrow is a dependency (the class creates, receives or queries the other class).
  - A solid line with an open arrow is a directed association (Placement holds one LayoutProduct).
  - "/name" is a read-only property (a derived attribute); "-name" is a private attribute (leading underscore).
  - The ORM classes carry no relationship() and no ForeignKey. Their dashed «logical ref» lines follow the *_id and
    *_code columns that the code joins by hand; the database does not enforce them.
  - SQLAlchemy's declarative Base (db/session.py: Base = declarative_base()) is a registry factory, not an
    application class, so it is not drawn.
"""
from dl import Canvas
import uml
from uml import klass

FS, LH, NAME_FS, STEREO_FS = 8.2, 11.4, 10.2, 7.6
X0, Y0 = 130, 120                       # left / top margin inside the canvas (the canvas adds more white around)
GAP = 30                                # vertical gap between stacked classes


def draw(c, pre_frames=None):
    shapes = {}
    if pre_frames:
        for title, (fx_, fy_, fw_, fh_) in pre_frames.items():
            c.box(fx_, fy_, fw_, fh_, "", lw=0.9, dashed=True, rounded=10, fc="none", z=0.4)
            c.text(fx_ + 14, fy_ + 16, title, 12, ha="left", bold=True, italic=True)

    def K(key, x, y, w, name, attrs=(), methods=(), stereotype=None):
        s = klass(c, x, y, w, name, attrs, methods, fs=FS, stereotype=stereotype,
                  head_h=18, name_fs=NAME_FS, lh=LH, empty_ops=stereotype == "ORM model")
        shapes[key] = s
        return s

    def stereo(fs=STEREO_FS):
        return fs

    uml_stereo = STEREO_FS
    # the helper uses `fs` for the stereotype text, so the stereotype size is set through a module constant
    # ------------------------------------------------------------------------------------------------------
    # COLUMN GEOMETRY
    xR, wR = X0, 175                     # result objects
    x1, w1 = xR + wR + 55, 180           # ImageValidator, ArucoDetector, ObjectDetector, ClipService
    xP, wP = x1 + w1 + 55, 300           # ImageProcessor
    x3, w3 = xP + wP + 200, 185          # SceneParser, RoomAnalyser, FloorMetrology, CameraPoseEstimator, ScenePipeline
    x4, w4 = x3 + w3 + 80, 185           # RoomRegions, RegionBox
    xD1, wD = x4 + w4 + 150, 200         # layout column 1
    xD2 = xD1 + wD + 60                  # layout column 2
    xE, wE = xD2 + wD + 150, 215         # 3D reconstruction

    T = Y0 + 34                          # top of the first row (room for the group titles)

    # ---------------- Image processing: detectors and their results ----------------
    iv = K("iv", x1, T, w1, "ImageValidator", ["-settings: Settings"],
           ["+validate(filename: str,", "   content_type: str,", "   raw_bytes: bytes): None"])
    ad = K("ad", x1, iv.b + GAP, w1, "ArucoDetector", ["-dictionary", "-parameters", "-detector"],
           ["+detect(image: ndarray):", "   tuple[ndarray, MarkerResult]"])
    od = K("od", x1, ad.b + GAP, w1, "ObjectDetector", ["-model_name: str", "-model", "/is_available: bool"],
           ["+detect(image: ndarray):", "   tuple[ndarray,", "   ObjectDetectionResult]", "+detect_objects(image: ndarray,",
            "   class_ids: set[int] | None,", "   min_area_frac: float):", "   list[DetectedObject]"])

    pr = K("pr", xR, T, wR, "ProcessingResult",
           ["+upload_id: str", "+filename: str", "+original_path: str", "+processed_path: str", "+markers: MarkerResult",
            "+scene_analysis: dict", "+file_size_bytes: int"], stereotype="dataclass")
    mr = K("mr", xR, max(ad.t, pr.b + GAP), wR, "MarkerResult",
           ["+found: bool", "+count: int", "+ids: list[int]", "+corners: list[list[list[float]]]"], stereotype="dataclass")
    odr = K("odr", xR, max(od.t, mr.b + GAP), wR, "ObjectDetectionResult",
            ["+detected: list[DetectedObject]", "+model_used: str"], ["+summary(): dict"], stereotype="dataclass")
    do = K("do", xR, odr.b + GAP, wR, "DetectedObject",
           ["+label: str", "+confidence: float", "+x: int", "+y: int", "+w: int", "+h: int",
            "+polygon: list[list[int]] | None"], ["+to_dict(): dict"], stereotype="dataclass")

    # ---------------- ImageProcessor ----------------
    ip = K("ip", xP, T, wP, "ImageProcessor",
           ["-settings: Settings", "-validator: ImageValidator", "-aruco_detector: ArucoDetector",
            "-scene_pipeline: ScenePipeline | None", "-recommendation_service: RecommendationService | None",
            "-floor_metrology: FloorMetrology", "-camera_pose_estimator: CameraPoseEstimator",
            "-object_detector: ObjectDetector", "-room_analyser: RoomAnalyser", "-depth_estimator: DepthEstimator",
            "-scene_parser: SceneParser", "-scenes: SceneCache"],
           ["+process(filename: str, content_type: str, raw_bytes: bytes,", "   category, subcategory, max_price, color,",
            "   room_size_m, room_unit, ...): ProcessingResult", "+preload_models(): dict[str, float | None]",
            "+refresh_occlusion(upload_id: str,", "   point_px: tuple[float, float]): str | None"])
    de = K("de", xP, ip.b + 70, 118, "DepthEstimator", ["-model", "-transform"],
           ["+disparity(image_bgr:", "   ndarray): ndarray | None"])
    sc = K("sc", xP + wP - 135, ip.b + 70, 135, "SceneCache", ["-entries: OrderedDict", "-max: int"],
           ["+put(upload_id: str,", "   image_bgr, disparity,", "   floor_mask): None", "+get(upload_id: str):", "   SceneEntry | None"])
    se = K("se", sc.x, sc.b + 45, 135, "SceneEntry",
           ["+image_bgr: ndarray", "+disparity: ndarray", "+floor_mask: ndarray | None"], stereotype="dataclass, frozen")

    # ---------------- Scene analysis (right of ImageProcessor) ----------------
    sp = K("sp", x3, T, w3, "SceneParser", ["-model", "-processor", "/id2label: dict[int, str]"],
           ["+parse(image_bgr: ndarray):", "   ndarray | None", "+parse_scored(image_bgr: ndarray):", "   tuple[ndarray | None,",
            "   ndarray | None]", "+standable_mask(segmentation):", "   ndarray | None", "+contact_mask(segmentation,",
            "   reach_px: int): ndarray | None", "+wall_spans(segmentation,", "   horizon_row: float):", "   ndarray | None",
            "+summary(segmentation, limit: int):", "   list[tuple[str, float]]"])
    ra = K("ra", x3, sp.b + GAP, w3, "RoomAnalyser", ["-max_zones: int"],
           ["+analyse(image: ndarray,", "   object_boxes: list[RegionBox],", "   object_polygons, semantic,", "   object_labels):",
            "   tuple[ndarray, RoomRegions]"])
    fm = K("fm", x3, ra.b + GAP, w3, "FloorMetrology", ["-marker_size_cm: float", "-px_per_cm: float"],
           ["+analyze_room_space(room_image,", "   placeable_mask, detected_objects,", "   marker_corners, floor_mask): dict",
            "+fits_in_zone(top_down_mask,", "   width_cm, depth_cm, px_per_cm,", "   angles_deg): tuple[bool, float | None]",
            "+annotate_fit(analysis, catalog_items,", "   placeable_mask, ...): list[dict]",
            "+rank_furniture_by_proportion(", "   analysis, catalog_items): list[dict]"])
    cpe = K("cpe", x3, fm.b + GAP, w3, "CameraPoseEstimator", ["-marker_size_m: float", "-hfov_deg: float"],
            ["+with_hfov(hfov_deg: float):", "   CameraPoseEstimator", "+estimate(marker_corners, image_shape,",
             "   target_image_point): CameraPose | None", "+estimate_assumed(image_shape,", "   target_image_point,",
             "   camera_height_m, horizon_y):", "   CameraPose | None", "+floor_point_from_pixel(pixel, rvec,",
             "   tvec, camera_matrix): tuple | None"])
    spl = K("spl", x3, cpe.b + GAP, w3, "ScenePipeline", ["-hf", "-groq", "-gemini"],
            ["+analyze(image_path: str,", "   resized_image_path: str): dict"])
    rr = K("rr", x4, ra.t, w4, "RoomRegions",
           ["+floor: RegionBox | None", "+walls: list[RegionBox]", "+windows: list[RegionBox]", "+doors: list[RegionBox]",
            "+placeable_spaces: list[RegionBox]", "+blocked_zones: list[RegionBox]", "+floor_mask: object | None",
            "+placeable_masks: list", "+placeable_mask: object | None", "+floor_source: str", "+sources: dict",
            "+furniture: list", "+window_mask: object | None", "+door_mask: object | None", "+wall_mask: object | None",
            "+furniture_mask: object | None", "/floor_estimated: bool"], ["+summary(): dict"], stereotype="dataclass")
    rb = K("rb", x4, rr.b + 60, w4, "RegionBox",
           ["+x: int", "+y: int", "+w: int", "+h: int", "+id: str | None", "+method: str | None", "+label: str | None",
            "+source: str | None", "/area: int", "/center: tuple"], ["+to_dict(): dict"], stereotype="dataclass")

    # ---------------- Recommendation ----------------
    rs_y = max(se.b, de.b) + 140
    rs = K("rs", xP, rs_y, wP, "RecommendationService",
           ["-clip: ClipService", "-cache_path: Path", "-product_ids: ndarray | None", "-embeddings: ndarray | None",
            "-colours: ndarray | None", "-lumas: ndarray | None", "-rooms: OrderedDict"],
           ["+remember_room(upload_id: str | None, vec: ndarray): None", "+room_vector(upload_id: str): ndarray | None",
            "+similarity_for_room(upload_id: str): dict[int, float]",
            "+ensure_catalog_embeddings(force: bool, allow_replace: bool): None",
            "+recommend(room_image, top_k: int, category, subcategory,", "   max_price, color, room_size_m, diverse,",
            "   room_style, ...): list[dict]"])
    cl = K("cl", x1, rs.t + 60, w1, "ClipService", ["-model", "-preprocess", "-device: str", "/is_available: bool"],
           ["+embed_image(image: Image):", "   ndarray", "+embed_images(images: list[Image],", "   batch_size: int): ndarray"])

    # ---------------- Layout ----------------
    ls = K("ls", xD1, T, wD, "LayoutService", [],
           ["+arrange(room, zones, products,", "   openings, similarity, ...): LayoutResult",
            "+arrange_groups(room, zones,", "   products, room_type, ...): LayoutResult",
            "+check_fit(product: LayoutProduct,", "   zone: Zone, room,", "   openings): FitCheck",
            "+recommend_for_zones(room, zones,", "   products, openings, ...): list[dict]"])
    zo = K("zo", xD1, ls.b + GAP, wD, "Zone",
           ["+id: str", "+x: float", "+z: float", "+width_m: float", "+depth_m: float", "+source: str", "/unseen: bool",
            "/rect: tuple", "/area: float"], stereotype="dataclass, frozen")
    op = K("op", xD1, zo.b + GAP, wD, "Opening",
           ["+type: str", "+wall: str", "+x: float", "+y: float", "+w: float", "+h: float"], stereotype="dataclass, frozen")
    fc = K("fc", xD1, op.b + GAP, wD, "FitCheck", ["+status: str", "+rotation_deg: int | None", "+reason: str", "/fits: bool"],
           stereotype="dataclass, frozen")
    lr = K("lr", xD1, fc.b + GAP, wD, "LayoutResult",
           ["+placements: list[Placement]", "+unfilled_zones: list[str]", "+reasons: dict[str, str]"],
           ["+to_dict(): dict"], stereotype="dataclass")
    ob = K("ob", xD1, lr.b + GAP, wD, "Obstacle",
           ["+id: str", "+label: str", "+rect: tuple", "+clearance_m: float"], ["+blocked_rect(): tuple"],
           stereotype="dataclass, frozen")
    lp = K("lp", xD2, T, wD, "LayoutProduct",
           ["+id: int", "+name: str", "+category: str", "+subcategory: str", "+price: float", "+width_m: float",
            "+depth_m: float", "+height_m: float", "+model_url: str | None", "+image_url: str | None",
            "+dims_source: str | None", "/size_trusted: bool"], ["+checked(): LayoutProduct"],
           stereotype="dataclass, frozen")
    pl = K("pl", xD2, lr.t, wD, "Placement",
           ["+placement_id: str", "+product: LayoutProduct", "+zone_id: str", "+rect: tuple[float, float,",
            "   float, float]", "+rotation_deg: int"], ["+to_dict(): dict"], stereotype="dataclass")
    # the association Placement -> LayoutProduct runs between them, so keep room for it
    # ---------------- 3D reconstruction ----------------
    r3 = K("r3", xE, T, wE, "Room3DService", ["-upload_dir: Path", "-processed_dir: Path"],
           ["+suggest_corners(upload_id: str,", "   width_m, height_m,", "   length_m): CornerSuggestion",
            "+build(upload_id: str, width_m,", "   length_m, height_m,", "   back_wall_corners,", "   vanishing_point): Room3DResult"])
    cs = K("cs", xE, r3.b + GAP, wE, "CornerSuggestion",
           ["+corners: list[list[float]]", "+vanishing_point: list[float]", "+image_url: str", "+image_size: list[int]",
            "+corner_source: str", "+corner_confidence: float", "+zones: list[dict]", "+detections: dict[str, int]"],
           ["+to_dict(): dict"], stereotype="dataclass")
    r3r = K("r3r", xE, cs.b + GAP, wE, "Room3DResult",
            ["+dimensions_m: dict[str, float]", "+textures: dict[str, Any]", "+openings: list[dict]", "+zones: list[dict]",
             "+aruco_check: dict[str, Any]", "+camera: dict[str, float]", "+vanishing_point: list[float]",
             "+coverage: dict[str, float]", "+warnings: list[str]"], ["+to_dict(): dict"], stereotype="dataclass")
    rc = K("rc", xE, r3r.b + GAP, wE, "RoomCamera",
           ["+vpx: float", "+vpy: float", "+f: float", "+fy: float", "+cx: float", "+cy: float", "+cz: float",
            "+width: float", "+length: float", "+height: float"],
           ["+project(x, y, z: ndarray):", "   tuple[ndarray, ndarray, ndarray]", "+floor_from_pixel(u, v: float):",
            "   tuple[float, float] | None", "+wall_from_pixel(u, v: float):", "   tuple[str, float, float] | None"],
           stereotype="dataclass, frozen")

    # ---------------- Database models ----------------
    upper_b = max(s.b for k, s in shapes.items())
    Fy = upper_b + 160                      # room for the dependency channel above the database row
    fw = 185
    gx = 55
    order = ["feedback", "product", "review", "event", "order", "coupon", "roomlayout"]
    fx = {}
    cur = xP - 77
    widths = {"feedback": fw, "product": 245, "review": fw, "event": fw, "order": 215, "coupon": fw, "roomlayout": fw}
    for k in order:
        fx[k] = cur
        cur += widths[k] + gx
    st = "ORM model"
    feedback = K("feedback", fx["feedback"], Fy, widths["feedback"], "Feedback",
                 ["+id: Integer", "+upload_id: String(40)", "+product_id: Integer", "+vote: SmallInteger",
                  "+room_embedding: LargeBinary", "+created_at: DateTime"], stereotype=st)
    product = K("product", fx["product"], Fy, widths["product"], "Product",
                ["+id: Integer", "+name: String(200)", "+category: String(100)", "+subcategory: String(100)", "+price: Float",
                 "+tags: ARRAY(String)", "+image_url: Text", "+width_cm: Float", "+depth_cm: Float", "+height_cm: Float",
                 "+dims_source: String(20)", "+model_url: Text", "+color: String(30)", "+color_hex: String(7)",
                 "+material: String(40)", "+style: String(40)", "+source: String(60)", "+license: String(30)",
                 "+stock: Integer", "+is_hidden: Boolean", "+created_at: DateTime"], stereotype=st)
    review = K("review", fx["review"], Fy, widths["review"], "Review",
               ["+id: Integer", "+product_id: Integer", "+author: String(60)", "+rating: SmallInteger", "+comment: Text",
                "+client: String(64)", "+is_hidden: Boolean", "+created_at: DateTime"], stereotype=st)
    event = K("event", fx["event"], Fy, widths["event"], "Event",
              ["+id: Integer", "+kind: String(20)", "+product_id: Integer", "+query: String(120)", "+referrer: String(120)",
               "+path: String(200)", "+created_at: DateTime"], stereotype=st)
    order_ = K("order", fx["order"], Fy, widths["order"], "Order",
               ["+id: Integer", "+customer_name: String(200)", "+customer_email: String(200)", "+customer_phone: String(50)",
                "+payment_method: String(50)", "+payment_status: String(20)", "+payment_reference: String(60)",
                "+shipping_address: Text", "+items: JSONB", "+total_amount: Float", "+status: String(30)",
                "+created_at: DateTime", "+discount_code: String(32)", "+discount_amount: Numeric(12, 2)"], stereotype=st)
    coupon = K("coupon", fx["coupon"], Fy, widths["coupon"], "Coupon",
               ["+id: Integer", "+code: String(32)", "+discount_type: String(10)", "+value: Numeric(12, 2)",
                "+is_active: Boolean", "+created_at: DateTime"], stereotype=st)
    roomlayout = K("roomlayout", fx["roomlayout"], Fy, widths["roomlayout"], "RoomLayout",
                   ["+id: Integer", "+upload_id: String(40)", "+layout: JSONB", "+updated_at: DateTime"], stereotype=st)
    bottom = max(s.b for s in (feedback, product, review, event, order_, coupon, roomlayout))

    # =====================================================================================================
    # RELATIONSHIPS
    # =====================================================================================================
    def label(x, y, s, fs=7.6, ha="center"):
        c.text(x, y, s, fs, ha=ha, bg=True)

    # ---- ImageProcessor, left side: IV (aggregation), AD (aggregation), OD (composition) ----
    def left_link(target, start, gutter, port_y):
        ty = target.cy
        pts = [(ip.l, port_y), (gutter, port_y), (gutter, ty), (target.r, ty)] if abs(port_y - ty) > 0.5 else \
              [(ip.l, ty), (target.r, ty)]
        c.line(pts, start=start)
    left_link(iv, "dia_open", ip.l - 20, iv.cy)
    left_link(ad, "dia_open", ip.l - 30, ip.t + 90)
    left_link(od, "dia_filled", ip.l - 40, ip.t + 150)
    # ---- ImageProcessor, right side ----
    def right_link(target, start, gutter, port_y):
        ty = target.cy
        pts = [(ip.r, port_y), (gutter, port_y), (gutter, ty), (target.l, ty)] if abs(port_y - ty) > 0.5 else \
              [(ip.r, ty), (target.l, ty)]
        c.line(pts, start=start)
    right_link(sp, "dia_filled", ip.r + 122, sp.cy if ip.t + 20 < sp.cy < ip.b - 20 else ip.t + 40)
    right_link(ra, "dia_filled", ip.r + 104, ip.t + 80)
    right_link(fm, "dia_open", ip.r + 86, ip.t + 120)
    right_link(cpe, "dia_open", ip.r + 68, ip.t + 160)
    right_link(spl, "dia_open", ip.r + 50, ip.t + 200)
    # ---- ImageProcessor, below: DepthEstimator and SceneCache (composition) ----
    c.line([(de.cx, ip.b), (de.cx, de.t)], start="dia_filled")
    c.line([(sc.cx, ip.b), (sc.cx, sc.t)], start="dia_filled")
    # SceneCache <>-- SceneEntry
    c.line([(sc.cx, sc.b), (sc.cx, se.t)], start="dia_filled")
    # ImageProcessor <>-- RecommendationService (aggregation) in the gap between DepthEstimator and SceneCache
    gxm = (de.r + sc.l) / 2
    c.line([(gxm, ip.b), (gxm, rs.t)], start="dia_open")

    # ---- results ----
    c.line([(ad.l, ad.cy), (mr.r, ad.cy)] if mr.t < ad.cy < mr.b else [(ad.l, ad.cy), (ad.l - 25, ad.cy), (ad.l - 25, mr.cy), (mr.r, mr.cy)],
           end="open", dashed=True)
    c.line([(od.l, od.cy - 20), (od.l - 25, od.cy - 20), (od.l - 25, odr.cy), (odr.r, odr.cy)] if not (odr.t < od.cy < odr.b) else [(od.l, od.cy), (odr.r, od.cy)],
           end="open", dashed=True)
    c.line([(odr.cx, odr.b), (odr.cx, do.t)], start="dia_filled")
    # ProcessingResult <>-- MarkerResult
    c.line([(pr.cx, pr.b), (pr.cx, mr.t)], start="dia_filled")
    # ImageProcessor ..> ProcessingResult (creates and returns it): over the top of the first row
    ty = T - 22
    c.line([(ip.cx, ip.t), (ip.cx, ty), (pr.cx - 30, ty), (pr.cx - 30, pr.t)], end="open", dashed=True)

    # ---- RoomAnalyser ..> RoomRegions ; RoomRegions <>-- RegionBox ----
    c.line([(ra.r, ra.cy), (rr.l, ra.cy)], end="open", dashed=True) if rr.t < ra.cy < rr.b else None
    c.line([(rr.cx, rr.b), (rr.cx, rb.t)], start="dia_filled")

    # ---- RecommendationService ----
    c.line([(rs.l, rs.t + 60 + 20), (cl.r, rs.t + 60 + 20)], start="dia_open")
    # RecommendationService ..> Feedback and Product (it queries both)
    c.line([(feedback.cx, rs.b), (feedback.cx, feedback.t)], end="open", dashed=True) if rs.l < feedback.cx < rs.r else None
    c.line([(product.cx, rs.b), (product.cx, product.t)], end="open", dashed=True) if rs.l < product.cx < rs.r else None

    # ---- Layout ----
    tx = xD1 - 32
    c.line([(ls.l, ls.cy), (tx, ls.cy)], dashed=True)
    c.line([(tx, ls.cy), (tx, ob.cy)], dashed=True)
    for t in (zo, op, fc, lr, ob):
        c.line([(tx, t.cy), (t.l, t.cy)], end="open", dashed=True)
    # LayoutService ..> LayoutProduct
    c.line([(ls.r, ls.cy), (lp.l, ls.cy)], end="open", dashed=True)
    # LayoutResult <>-- Placement
    c.line([(lr.r, lr.cy), (pl.l, lr.cy)], start="dia_filled")
    # Placement --> LayoutProduct (association, one product)
    c.line([(pl.cx, pl.t), (lp.cx, lp.b)], end="open")

    # ---- 3D reconstruction ----
    t3 = xE - 40
    c.line([(r3.l, r3.cy), (t3, r3.cy)], dashed=True)
    c.line([(t3, r3.cy), (t3, rc.cy)], dashed=True)
    for t in (cs, r3r, rc):
        c.line([(t3, t.cy), (t.l, t.cy)], end="open", dashed=True)

    # ---- LayoutProduct ..> Product (api/layout.py _as_product builds it from the ORM row) ----
    ch = Fy - 55                                       # channel y, above the database row
    px = product.r - 38
    c.line([(lp.r, lp.cy), (lp.r + 14, lp.cy), (lp.r + 14, ch), (px, ch), (px, product.t)], end="open", dashed=True)
    label((lp.r + 14 + px) / 2 + 200, ch - 11, "«derived from»  api/layout.py _as_product()")

    # ---- logical references between ORM classes ----
    # Review -> Product, adjacent
    c.line([(review.l, review.t + 50), (product.r, review.t + 50)], end="open", dashed=True)
    # Feedback -> Product, adjacent
    c.line([(feedback.r, feedback.t + 55), (product.l, feedback.t + 55)], end="open", dashed=True)
    # Event -> Product: through the lower channel (passes under Review)
    bus1 = bottom + 38
    ex = event.cx
    px1 = product.x + 70
    c.line([(ex, event.b), (ex, bus1), (px1, bus1), (px1, product.b)], end="open", dashed=True)
    # Order -> Product (items hold product_id), Order -> Coupon (discount_code)
    bus2 = bottom + 66
    ox = order_.x + 60
    px2 = product.x + 150
    c.line([(ox, order_.b), (ox, bus2), (px2, bus2), (px2, product.b)], end="open", dashed=True)
    label(px2 + 12, product.b + 40, "items[].product_id", ha="left")
    c.line([(order_.r, order_.t + 60), (coupon.l, order_.t + 60)], end="open", dashed=True)
    label((order_.r + coupon.l) / 2, order_.t + 76, "discount_code")

    # ---- why the ORM classes have no operations ----
    nx, ny = coupon.x, max(coupon.b, roomlayout.b) + 22
    nw, nh = roomlayout.r - coupon.x, 62
    c.box(nx, ny, nw, nh, "", lw=0.9)
    for i, line in enumerate(["Note: «ORM model» classes are persistent data entities (database tables).",
                              "They define no operations of their own. Create, read and update logic for",
                              "them is in the API and service modules (orders, products, admin, reviews,",
                              "coupons, feedback, events, layout)."]):
        c.text(nx + 6, ny + 11 + i * LH, line, FS, ha="left")

    frames = {}
    def frame(title, keys, pad=30, top=40, bottom=None):
        xs = [shapes[k].l for k in keys]; ys = [shapes[k].t for k in keys]
        xe = [shapes[k].r for k in keys]; ye = [shapes[k].b for k in keys]
        bt = pad if bottom is None else bottom
        x, y, w, h = min(xs) - pad, min(ys) - top, max(xe) - min(xs) + 2 * pad, max(ye) - min(ys) + top + bt
        frames[title] = (x, y, w, h)
    frame("Image processing", ["iv", "ad", "od", "pr", "mr", "odr", "do", "ip", "de", "sc", "se"], pad=34, top=60)
    frame("Scene analysis and measurement", ["sp", "ra", "fm", "cpe", "spl", "rr", "rb"])
    frame("Recommendation", ["rs", "cl"])
    frame("Furniture layout", ["ls", "zo", "op", "fc", "lr", "ob", "lp", "pl"])
    frame("3D room reconstruction", ["r3", "cs", "r3r", "rc"])
    right = max(f[0] + f[2] for f in frames.values())
    bot = max(f[1] + f[3] for f in frames.values())
    bot = max(bot, bus2 + 14)
    return right, bot, shapes, frames


if __name__ == "__main__":
    import sys
    # pass 1 measures, pass 2 draws on a canvas with margins of 90 pt on every side
    probe = Canvas("probe", 40, 40)
    r, b, shp, frm = draw(probe)
    MARG = 96        # the same white margin on all four sides (the frames start 96 pt from the top and left)
    W_PT, H_PT = r + MARG, b + MARG
    c = Canvas("RoomFit_Class_Diagram", H_PT / 72.0, W_PT / 72.0)
    r, b, shp, frm = draw(c, frm)
    c.save()
    print("canvas pt:", round(W_PT), "x", round(H_PT))
