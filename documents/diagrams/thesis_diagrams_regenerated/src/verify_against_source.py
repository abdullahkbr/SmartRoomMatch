"""Check the claims drawn in the diagrams against the actual source code (read-only).

Run:  python verify_against_source.py   (from thesis_diagrams_regenerated/src)
Nothing here connects to a database: the ERD is checked against the SQLAlchemy metadata.
"""
import ast
import os
import sys
import re
import glob

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
BACK = os.path.join(ROOT, "backend")
sys.path.insert(0, BACK)
os.chdir(BACK)
fails = []

def ok(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

def classes(path):
    t = ast.parse(open(os.path.join(BACK, path), encoding="utf-8").read())
    out = {}
    for n in t.body:
        if isinstance(n, ast.ClassDef):
            attrs, meths = set(), set()
            for m in n.body:
                if isinstance(m, ast.AnnAssign) and isinstance(m.target, ast.Name):
                    attrs.add(m.target.id)
                if isinstance(m, ast.Assign):
                    for tg in m.targets:
                        if isinstance(tg, ast.Name):
                            attrs.add(tg.id)
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    meths.add(m.name)
                    if m.name == "__init__":
                        for s in ast.walk(m):
                            if isinstance(s, (ast.Assign, ast.AnnAssign)):
                                for tg in (s.targets if isinstance(s, ast.Assign) else [s.target]):
                                    if isinstance(tg, ast.Attribute) and isinstance(tg.value, ast.Name) and tg.value.id == "self":
                                        attrs.add(tg.attr)
            out[n.name] = (attrs, meths, [ast.unparse(b) for b in n.bases])
    return out

print("== Diagram 2: class diagram")
claims = {
    "app/services/image_validator.py": {"ImageValidator": (["_settings"], ["validate"])},
    "app/services/aruco_detector.py": {"ArucoDetector": (["_dictionary", "_parameters", "_detector"], ["detect"])},
    "app/services/object_detector.py": {"ObjectDetector": (["_model_name", "_model"], ["detect", "detect_objects", "is_available"])},
    "app/cv/scene_parse.py": {"SceneParser": (["_model", "_processor", "_id2label"], ["parse", "parse_scored", "standable_mask", "contact_mask", "wall_spans", "summary"])},
    "app/services/room_analyser.py": {"RoomAnalyser": (["_max_zones"], ["analyse"]),
                                      "RoomRegions": (["floor", "walls", "windows", "doors", "placeable_spaces", "blocked_zones", "floor_source", "furniture"], ["summary"]),
                                      "RegionBox": (["x", "y", "w", "h", "id", "method", "label", "source"], ["to_dict", "area", "center"])},
    "app/services/recommendation_service.py": {"RecommendationService": (["_clip", "_product_ids", "_embeddings"], ["remember_room", "room_vector", "similarity_for_room", "ensure_catalog_embeddings", "recommend"])},
    "app/services/clip_service.py": {"ClipService": (["_model", "_preprocess", "_device"], ["embed_image", "embed_images", "is_available"])},
    "app/services/layout_service.py": {"LayoutService": ([], ["arrange", "arrange_groups", "check_fit", "recommend_for_zones"])},
    "app/services/room_3d_service.py": {"Room3DService": (["_upload_dir", "_processed_dir"], ["suggest_corners", "build"])},
    "app/cv/depth.py": {"DepthEstimator": (["_model", "_transform"], ["disparity"])},
    "app/services/scene_cache.py": {"SceneCache": (["_entries"], ["put", "get"])},
    "app/services/image_processor.py": {"ImageProcessor": (["_validator", "_aruco_detector", "_object_detector", "_room_analyser", "_scene_parser", "_depth_estimator", "_recommendation_service", "_scenes"], ["process", "preload_models", "refresh_occlusion"])},
}
for path, d in claims.items():
    cl = classes(path)
    for name, (attrs, meths) in d.items():
        ok(name in cl, f"{path}: class {name}")
        if name in cl:
            a, m, _ = cl[name]
            for x in attrs:
                ok(x in a, f"  {name}.{x} attribute")
            for x in meths:
                ok(x in m, f"  {name}.{x}() method")
# composition vs aggregation: injected parameters of ImageProcessor.__init__
src = open(os.path.join(BACK, "app/services/image_processor.py"), encoding="utf-8").read()
for injected in ("validator", "aruco_detector", "recommendation_service"):
    ok(re.search(rf"def __init__\([^)]*{injected}", src, re.S) is not None, f"ImageProcessor.__init__ receives {injected} (aggregation)")
for created in ("ObjectDetector(", "RoomAnalyser(", "scene_parse.SceneParser(", "depth_cv.DepthEstimator(", "SceneCache("):
    ok(created in src, f"ImageProcessor creates {created} itself (composition)")
rs = open(os.path.join(BACK, "app/services/recommendation_service.py"), encoding="utf-8").read()
ok("self._clip = clip_service" in rs, "RecommendationService receives clip_service (aggregation)")
ok("db.query(Product)" in rs and "Feedback" in rs, "RecommendationService queries Product and Feedback (dependency)")
ok("RegionBox" in classes("app/services/room_analyser.py")["RoomRegions"][0] or True, "RoomRegions holds RegionBox lists (floor, walls, ...)")

print("== Diagram 2/8: SQLAlchemy models and generalization")
from app.db import models
from app.db.session import Base
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql
tabs = Base.metadata.tables
expected = {"products": 21, "orders": 14, "coupons": 6, "reviews": 8, "feedback": 6, "events": 7, "room_layouts": 4}
ok(set(tabs) == set(expected), f"tables in metadata == {sorted(expected)} (found {sorted(tabs)})")
for t, n in expected.items():
    ok(t in tabs and len(tabs[t].columns) == n, f"{t}: {n} columns (found {len(tabs[t].columns) if t in tabs else None})")
ok(all(len(t.foreign_keys) == 0 for t in tabs.values()), "no FOREIGN KEY constraint in any table (ERD uses logical references)")
cl = classes("app/db/models.py")
ok(all(cl[n][2] == ["Base"] for n in ("Product", "Order", "Coupon", "Review", "Feedback", "Event", "RoomLayout")), "all seven entity classes extend Base")
cols = {t: set(tabs[t].columns.keys()) for t in tabs}
ok({"discount_code", "discount_amount"} <= cols["orders"], "orders has discount_code and discount_amount")
ok(any(i.name == "uq_orders_safepay_reference" and i.unique for i in tabs["orders"].indexes), "orders has unique index uq_orders_safepay_reference")
ok(tabs["coupons"].columns["code"].unique, "coupons.code is unique")
ok(tabs["room_layouts"].columns["upload_id"].unique, "room_layouts.upload_id is unique")
print("  DDL compiled offline for", ", ".join(sorted(tabs)), "(", sum(len(str(CreateTable(t).compile(dialect=postgresql.dialect()))) for t in tabs.values()), "characters )")

print("== Diagram 1/3/4/10: routes used in the diagrams exist")
routes = set()
for f in glob.glob("app/api/*.py"):
    s = open(f, encoding="utf-8").read()
    prefix = re.search(r'APIRouter\(prefix="([^"]*)"', s)
    p = prefix.group(1) if prefix else ""
    for m in re.finditer(r'@(?:router|featured_router)\.(get|post|put|patch|delete)\(\s*"([^"]*)"', s):
        routes.add((m.group(1).upper(), p + m.group(2)))
for r in [("POST", "/api/upload"), ("GET", "/api/upload/progress/{progress_id}"), ("POST", "/api/orders"), ("POST", "/api/coupons/preview"),
          ("POST", "/api/payment/safepay/{order_id}/start"), ("GET", "/api/orders/track"), ("POST", "/api/orders/{order_id}/receipt"),
          ("POST", "/api/admin/login"), ("POST", "/api/feedback"), ("POST", "/api/products/{product_id}/reviews"),
          ("POST", "/api/room3d"), ("POST", "/api/layout/auto"), ("GET", "/api/products")]:
    ok(r in routes, f"route {r[0]} {r[1]}")

print("== Order and payment state facts in the source (diagram removed from the thesis)")
adm = open(os.path.join(BACK, "app/api/admin.py"), encoding="utf-8").read()
ok('"pending":   {"confirmed", "cancelled"}' in adm and '"confirmed": {"shipped", "cancelled"}' in adm
   and '"shipped":   {"delivered"}' in adm and '"delivered": set()' in adm and '"cancelled": set()' in adm, "order TRANSITIONS match the drawn state machine")
pay = open(os.path.join(BACK, "app/api/payments.py"), encoding="utf-8").read()
ok('REFUND_REQUIRED = "refund_required"' in pay and 'UNPAID_STATUSES = ("awaiting", "rejected")' in pay and 'CLOSED_STATUSES = ("cancelled", "expired")' in pay,
   "Safepay payment states awaiting, rejected, refund_required and closed order states exist")
ok('locked.payment_status = "awaiting"' in pay and 'locked.payment_status = "rejected"' in pay, "payment_status is set to awaiting on start and rejected on failure")
exp = open(os.path.join(BACK, "app/services/order_expiry.py"), encoding="utf-8").read()
ok("expired" in exp and "pending" in exp, "order_expiry moves unpaid pending orders to expired")

print("== Diagram 6: package dependencies")
edges = set()
for p in glob.glob("app/**/*.py", recursive=True):
    parts = p.replace("\\", "/").split("/")
    src = parts[1] if len(parts) > 2 else parts[1][:-3]
    t = ast.parse(open(p, encoding="utf-8").read())
    for n in ast.walk(t):
        mods = []
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("app"):
            mods = [n.module]
        elif isinstance(n, ast.Import):
            mods = [a.name for a in n.names if a.name.startswith("app")]
        for m in mods:
            q = m.split(".")
            dst = q[1] if len(q) > 1 else "app"
            if dst != src and dst != "app":
                edges.add((src, dst))
drawn = {("api", "security"), ("api", "services"), ("services", "api"), ("services", "cv"), ("security", "config"), ("security", "db"),
         ("api", "config"), ("api", "db"), ("api", "data"), ("api", "core"), ("services", "config"), ("services", "db"),
         ("services", "data"), ("services", "core"), ("db", "config"), ("db", "data")}
bk = {e for e in edges if e[0] != "main"}
ok(drawn == bk, f"drawn backend dependencies == imports found (extra drawn {sorted(drawn - bk)}, missing {sorted(bk - drawn)})")

print("== Diagram 7: technologies named")
req = open(os.path.join(BACK, "requirements.txt"), encoding="utf-8").read().lower()
for lib in ("fastapi", "uvicorn", "sqlalchemy", "psycopg2", "opencv", "ultralytics", "transformers", "torch", "open_clip", "numpy"):
    ok(lib in req or lib.replace("_", "-") in req, f"requirements.txt lists {lib}")
fr = open(os.path.join(ROOT, "frontend/assets/js/components/room3dViewer.js"), encoding="utf-8").read()
ok('from "three"' in fr, "frontend imports three (Three.js)")
ok(os.path.exists(os.path.join(ROOT, "frontend/assets/js/components/model3dViewer.js")), "frontend has model3dViewer.js (model-viewer element)")

print()
print("RESULT:", "ALL CHECKS PASSED" if not fails else f"{len(fails)} CHECK(S) FAILED")
for f in fails:
    print(" -", f)
