"""Checks every class, attribute and operation drawn in RoomFit_Class_Diagram_source.py against the application source
(read-only: it only parses smartroomfit/backend/app with the ast module).   python verify_class_diagram.py"""
import ast, os, re, sys
sys.dont_write_bytecode = True
import uml
import RoomFit_Class_Diagram_source as D
from dl import Canvas

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "backend", "app")
WHERE = {
    "ImageValidator": "services/image_validator.py", "ArucoDetector": "services/aruco_detector.py", "MarkerResult": "services/aruco_detector.py",
    "ObjectDetector": "services/object_detector.py", "ObjectDetectionResult": "services/object_detector.py", "DetectedObject": "services/object_detector.py",
    "ImageProcessor": "services/image_processor.py", "ProcessingResult": "services/image_processor.py",
    "SceneParser": "cv/scene_parse.py", "RoomAnalyser": "services/room_analyser.py", "RoomRegions": "services/room_analyser.py",
    "RegionBox": "services/room_analyser.py", "DepthEstimator": "cv/depth.py", "SceneCache": "services/scene_cache.py",
    "SceneEntry": "services/scene_cache.py", "FloorMetrology": "cv/metrology.py", "CameraPoseEstimator": "cv/camera_pose.py",
    "ScenePipeline": "services/scene_pipeline.py", "RecommendationService": "services/recommendation_service.py",
    "ClipService": "services/clip_service.py", "LayoutService": "services/layout_service.py", "Zone": "services/layout_service.py",
    "Opening": "services/layout_service.py", "FitCheck": "services/layout_service.py", "LayoutResult": "services/layout_service.py",
    "LayoutProduct": ("services/layout_service.py", "Product"), "Placement": "services/layout_service.py", "Obstacle": "services/layout_service.py",
    "Room3DService": "services/room_3d_service.py", "CornerSuggestion": "services/room_3d_service.py",
    "Room3DResult": "services/room_3d_service.py", "RoomCamera": "services/room_3d_service.py",
    "Feedback": "db/models.py", "Product": "db/models.py", "Review": "db/models.py", "Event": "db/models.py",
    "Order": "db/models.py", "Coupon": "db/models.py", "RoomLayout": "db/models.py",
}
_trees = {}
def cls_node(path, name):
    full = os.path.join(APP, path)
    t = _trees.setdefault(full, ast.parse(open(full, encoding="utf8").read()))
    return next(n for n in t.body if isinstance(n, ast.ClassDef) and n.name == name)

def members(node):
    attrs, meths = set(), set()
    for m in node.body:
        if isinstance(m, ast.AnnAssign) and isinstance(m.target, ast.Name):
            attrs.add(m.target.id)
        elif isinstance(m, ast.Assign):
            attrs.update(t.id for t in m.targets if isinstance(t, ast.Name))
        elif isinstance(m, ast.FunctionDef):
            meths.add(m.name)
            for n in ast.walk(m):
                if isinstance(n, (ast.Assign, ast.AnnAssign)):
                    for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                        if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                            attrs.add(t.attr)
    return attrs, meths

captured = []
orig = D.klass
def rec(c, x, y, w, name, attrs=(), methods=(), **kw):
    captured.append((name, list(attrs), list(methods)))
    return orig(c, x, y, w, name, attrs, methods, **kw)
D.klass = rec
probe = Canvas("verify_probe", 40, 40)
texts = []
_orig_text = probe.text
def _rec_text(x, y, st, *a, **k):
    texts.append(str(st)); return _orig_text(x, y, st, *a, **k)
probe.text = _rec_text
D.draw(probe)

bad, n_attr, n_meth = [], 0, 0
for name, attrs, methods in captured:
    where = WHERE[name]; path, real = (where if isinstance(where, tuple) else (where, name))
    a_set, m_set = members(cls_node(path, real))
    for a in attrs:
        if a[:1].isspace(): continue
        key = re.sub(r"^[+\-/]", "", a).split(":")[0].strip()
        n_attr += 1
        if key not in a_set and key not in m_set and "_" + key not in a_set:
            bad.append((name, "attribute", a))
    for m in methods:
        if m[:1].isspace(): continue
        key = re.sub(r"^[+\-]", "", m).split("(")[0].strip()
        n_meth += 1
        if key not in m_set:
            bad.append((name, "operation", m))
print(f"{len(captured)} classes, {n_attr} attributes and {n_meth} operations checked against {os.path.normpath(APP)}")
for b in bad: print("NOT FOUND:", b)

# the seven database classes: the source defines no method of any kind, and none is drawn
ORM = ["Feedback", "Product", "Review", "Event", "Order", "Coupon", "RoomLayout"]
for name, attrs, methods in captured:
    if name in ORM:
        node = cls_node("db/models.py", name)
        defs = [m.name for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
        print(f"{name:11s} methods defined in the class body: {defs or 'none'};  drawn: {[m for m in methods] or 'none'}")
        if defs or methods:
            bad.append((name, "methods", defs or methods))
# nothing drawn may be a multiplicity, a legend line or the database heading
mult = re.compile(r"^(\*|\d+(\.\.(\d+|\*))?)$")
for t in texts:
    if mult.match(t.strip()): bad.append(("diagram", "multiplicity label", t))
    if re.search(r"legend|composition \(|aggregation \(|read-only property|private attribute|plain data object|SQLAlchemy table class|no foreign keys|Database models", t, re.I):
        bad.append(("diagram", "legend or heading text", t))
print("multiplicity labels drawn:", sum(1 for t in texts if mult.match(t.strip())),
      "| legend/heading texts drawn:", sum(1 for t in texts if re.search(r"legend|Database models|read-only property", t, re.I)))
print("ALL VERIFIED" if not bad else f"{len(bad)} problems")
