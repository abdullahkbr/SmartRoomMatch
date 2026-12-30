"""Class diagram 2 of 3 — 3D room reconstruction and furniture layout.

Classes from backend/app/services/room_3d_service.py, backend/app/cv/back_wall.py,
backend/app/services/layout_service.py and backend/app/services/scan_progress.py
(17 Oct 2026). Dependencies are labelled with the function that creates or
returns the object; LayoutService is stateless and pure (no DB access).
Run: python class_diagram_final_room3d_layout.py
"""
from pathlib import Path
from dg import Diagram

OUT = Path(__file__).resolve().parent / "class_diagram_final_room3d_layout.svg"
W = 2060
d = Diagram(W, 1200, "RoomFit — Class Diagram 2: 3D room and furniture layout")
DC = "#F4F7FB"


def top(cx, y, w, name, attrs, methods, stereo=None, fill="#fff"):
    return d.uml_class(cx - w / 2, y, w, name, attrs, methods, stereo, fill)


def bottom(b):
    return b[1] + b[3]


# ── Left: Room3DService ──
d.text(40, 92, "3D room (Tour Into the Picture)", size=16, weight="bold", fill="#444")
rs = top(470, 110, 520, "Room3DService", ["-_upload_dir: Path", "-_processed_dir: Path"],
         ["+suggest_corners(upload_id, width_m, height_m, length_m) CornerSuggestion",
          "+build(upload_id, width_m, length_m, height_m, corners, vp) Room3DResult",
          "-_write_textures(upload_id, image, camera) dict",
          "-_load_meta(upload_id) dict", "-_load_free_mask(upload_id, size)"])
lcols = [140, 360, 580, 800]
r2 = bottom(rs) + 110
L = [("RoomCamera", ["vpx, vpy: float", "f, fy: float", "cx, cy, cz: float", "width, length, height"],
      ["+project(x, y, z)", "+floor_from_pixel(u, v)", "+wall_from_pixel(u, v)"], "dataclass", "solve_camera()"),
     ("CornerSuggestion", ["corners: list", "vanishing_point: list", "corner_source: str", "corner_confidence: float", "zones: list[dict]"],
      ["+to_dict() dict"], "dataclass", "suggest_corners()"),
     ("Room3DResult", ["dimensions_m: dict", "textures: dict", "openings, zones: list", "coverage: dict", "warnings: list[str]"],
      ["+to_dict() dict"], "dataclass", "build()"),
     ("BackWall", ["corners: list", "vanishing_point: tuple", "confidence: float", "evidence: tuple"],
      ["(dataclass)"], "dataclass", "detect_back_wall()")]
bus = bottom(rs) + 55
d.line([(470, bottom(rs)), (470, bus)], dash="6 4")
d.line([(lcols[0], bus), (lcols[-1], bus)], dash="6 4")
for cx, (n, a, m, st, via) in zip(lcols, L):
    top(cx, r2, 205, n, a, m, st, DC)
    d.line([(cx, bus), (cx, r2)], dash="6 4", end="open")
    d.label(cx, bus + 30, via, size=11)
d.label(330, bus - 8, "«creates / uses»", size=11.5)

# ── Right: LayoutService ──
d.text(980, 92, "Furniture layout (pure, deterministic)", size=16, weight="bold", fill="#444")
ls = top(1500, 110, 560, "LayoutService", ["(stateless — no attributes)"],
         ["+arrange(room, zones, products, ..., ranked_ids, fixed) LayoutResult",
          "+arrange_groups(room, zones, products, room_type, ...) LayoutResult",
          "+check_fit(product, zone, room, openings) FitCheck",
          "+recommend_for_zones(room, zones, products, ...) list[dict]",
          "-_find_spot(...)", "-_is_valid(rect, rotation, placed, ...) bool"])
rcols = [1060, 1270, 1480, 1690, 1920]
R = [("Zone", ["id: str", "x, z: float", "width_m, depth_m", "source: str"], ["+rect", "+area", "+unseen"]),
     ("Opening", ["type: str (door|window)", "wall: str", "x, y, w, h: float"], ["(dataclass)"]),
     ("FitCheck", ["status: str", "rotation_deg: int|None", "reason: str"], ["+fits: bool"]),
     ("LayoutResult", ["placements: list[Placement]", "unfilled_zones: list[str]", "reasons: dict[str, str]"], ["+to_dict() dict"]),
     ("Product", ["id: int", "name, category", "subcategory: str", "price: float", "width_m, depth_m", "height_m: float", "dims_source: str|None"],
      ["+size_trusted: bool", "+checked() Product"])]
rbus = bottom(ls) + 55
d.line([(1500, bottom(ls)), (1500, rbus)], dash="6 4")
d.line([(rcols[0], rbus), (rcols[-1], rbus)], dash="6 4")
rboxes = []
for cx, (n, a, m) in zip(rcols, R):
    b = top(cx, r2, 200 if n != "LayoutResult" else 215, n, a, m, "dataclass", DC)
    rboxes.append(b)
    d.line([(cx, rbus), (cx, r2)], dash="6 4", end="open")
d.label(1180, rbus - 8, "«uses / returns»", size=11.5)

# Placement under LayoutResult; LayoutResult -> Placement (*), Placement -> Product (1)
pl_top = max(bottom(b) for b in rboxes) + 90
pl = top(1690, pl_top, 240, "Placement", ["placement_id: str", "product: Product", "zone_id: str",
                                          "rect: (x0, z0, x1, z1)", "rotation_deg: int"], ["+to_dict() dict"], "dataclass", DC)
d.line([(1690, bottom(rboxes[3])), (1690, pl_top)], end="open")
d.label(1705, (bottom(rboxes[3]) + pl_top) / 2 + 4, "*", size=12, italic=False, anchor="start")
d.line([(1810, pl_top + 70), (1920, pl_top + 70), (1920, bottom(rboxes[4]))], end="open")
d.label(1935, pl_top + 40, "1", size=12, italic=False, anchor="start")

# ScanProgress (bottom left)
sp_top = pl_top + 40
d.text(40, sp_top - 18, "Scan progress (used by api/upload.py)", size=16, weight="bold", fill="#444")
top(300, sp_top, 520, "ScanProgress", ["-_lock: threading.Lock", "-_items: dict[str, (stage, time)]"],
    ["+set(progress_id, stage)  — forward-only, ignores bad ids", "+get(progress_id) str|None", "-_expire(now)  — 600 s TTL, max 200 entries"])
d.text(40, sp_top + 175, "module singleton: scan_progress = ScanProgress()", size=12.5, italic=True, fill="#444")

ly = 1160
d.line([(40, ly), (110, ly)], end="open"); d.text(120, ly + 5, "association", size=12.5)
d.line([(240, ly), (310, ly)], dash="6 4", end="open"); d.text(320, ly + 5, "dependency (creates / uses / returns)", size=12.5)
d.text(W - 30, ly + 5, "Source: diagrams/final_src/class_diagram_final_room3d_layout.py", size=12, anchor="end", fill="#666")
d.save(OUT)
