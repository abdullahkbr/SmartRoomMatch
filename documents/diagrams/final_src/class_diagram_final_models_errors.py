"""Class diagram 3 of 3 — ORM models, error classes, settings and the frontend ApiError.

Sources (17 Oct 2026): backend/app/db/models.py, backend/app/db/session.py,
backend/app/core/exceptions.py, backend/app/api/room3d.py and api/layout.py
(InvalidZoneError), backend/app/api/payments.py (GatewayError),
backend/app/config.py, frontend/assets/js/api/apiClient.js.
Run: python class_diagram_final_models_errors.py
"""
from pathlib import Path
from dg import Diagram

OUT = Path(__file__).resolve().parent / "class_diagram_final_models_errors.svg"
W = 2120
d = Diagram(W, 1330, "RoomFit — Class Diagram 3: Data models, errors and settings")
DC = "#F4F7FB"
ER = "#FBF4F2"

# ── ORM models ──
d.text(30, 80, "SQLAlchemy ORM models (backend/app/db/models.py)", size=16, weight="bold", fill="#444")
d.box(1050 - 170, 92, 340, 62, "Base", ["declarative_base() — db/session.py"], fill="#fff")
models = [
    ("Product", "products", ["id: Integer «PK»", "name: String(200)", "category: String(100)", "subcategory: String(100)",
                             "price: Float", "tags: ARRAY(String)", "image_url: Text", "width_cm, depth_cm,", "  height_cm: Float?",
                             "dims_source: String(20)?", "model_url: Text?", "color, color_hex: String?", "material, style: String(40)?",
                             "source, license: String?", "stock: Integer = 0", "is_hidden: Boolean", "created_at: DateTime"]),
    ("Order", "orders", ["id: Integer «PK»", "customer_name: String(200)", "customer_email: String(200)", "customer_phone: String(50)",
                         "payment_method: String(50)", "payment_status: String(20)", "payment_reference: String(60)?",
                         "shipping_address: Text?", "items: JSONB", "total_amount: Float", "status: String(30)", "created_at: DateTime"]),
    ("Review", "reviews", ["id: Integer «PK»", "product_id: Integer", "author: String(60)", "rating: SmallInteger", "comment: Text",
                           "client: String(64)?", "is_hidden: Boolean", "created_at: DateTime"]),
    ("Feedback", "feedback", ["id: Integer «PK»", "upload_id: String(40)", "product_id: Integer", "vote: SmallInteger",
                              "room_embedding: LargeBinary?", "created_at: DateTime"]),
    ("Event", "events", ["id: Integer «PK»", "kind: String(20)", "product_id: Integer?", "query: String(120)?",
                         "referrer: String(120)?", "path: String(200)?", "created_at: DateTime"]),
    ("RoomLayout", "room_layouts", ["id: Integer «PK»", "upload_id: String(40) unique", "layout: JSONB", "updated_at: DateTime"]),
]
cols = [190 + i * 348 for i in range(6)]
row_top = 260
for cx, (name, table, attrs) in zip(cols, models):
    d.uml_class(cx - 165, row_top, 330, name, attrs, ["(mapping only — no methods)"], f"table {table}", DC)
bus = 225
d.line([(1050, 154), (1050, bus)], start="tri")
d.line([(cols[0], bus), (cols[-1], bus)])
for cx in cols:
    d.line([(cx, bus), (cx, row_top)])
d.text(30, 700, "No foreign-key constraints are declared: product_id / upload_id columns are plain integers/strings (see the ERD).",
       size=12.5, italic=True, fill="#444")

# ── Errors ──
d.text(30, 770, "Error classes", size=16, weight="bold", fill="#444")
d.box(1400 - 120, 790, 240, 50, "Exception (Python)")
d.box(200 - 120, 790, 240, 50, "Error (JavaScript)")
d.box(1000 - 140, 890, 280, 76, "AppError", ["status_code = 500, error_code", "message, details — core/exceptions.py"], fill=ER, line_size=11.5)
d.box(1800 - 160, 890, 320, 76, "GatewayError", ["api/payments.py", "Safepay unreachable or bad reply"], fill=ER, line_size=11.5)
d.box(200 - 160, 890, 320, 76, "ApiError", ["code, message, details, status", "frontend api/apiClient.js"], fill=ER, line_size=11.5)
d.box(600 - 190, 890, 380, 76, "Settings «BaseSettings»", ["app/config.py — values from backend/.env", "get_settings() is lru_cache'd"], line_size=11.5)
# Exception -> AppError, GatewayError
d.line([(1400, 840), (1400, 865)], start="tri")
d.line([(1000, 865), (1800, 865)])
d.line([(1000, 865), (1000, 890)]); d.line([(1800, 865), (1800, 890)])
# Error -> ApiError
d.line([(200, 840), (200, 890)], start="tri")

l2 = [(600, "ValidationError", "422 validation_error"), (1420, "NotFoundError", "404 not_found"),
      (1690, "StorageError", "503 storage_error"), (1965, "ImageProcessingError", "502 image_processing_failed")]
for cx, n, code in l2:
    d.box(cx - 120, 1020, 240, 64, n, [code], fill=ER, title_size=13.5, line_size=11.5)
d.line([(1000, 966), (1000, 995)], start="tri")
d.line([(600, 995), (1965, 995)])
for cx, *_ in l2:
    d.line([(cx, 995), (cx, 1020)])

l3 = ["UnsupportedFileTypeError|unsupported_file_type", "FileTooLargeError|file_too_large", "ImageQualityError|image_quality_rejected",
      "InvalidRoomDimensionsError|invalid_room_dimensions", "InvalidCornersError|invalid_corners",
      "InvalidZoneError|invalid_zone (api/room3d.py)", "InvalidZoneError|invalid_zone (api/layout.py)"]
c3 = [119 + i * 184 for i in range(7)]
for cx, s in zip(c3, l3):
    n, code = s.split("|")
    d.box(cx - 89, 1150, 178, 64, n, [code], fill=ER, title_size=12, line_size=10.5)
d.line([(600, 1084), (600, 1125)], start="tri")
d.line([(c3[0], 1125), (c3[-1], 1125)])
for cx in c3:
    d.line([(cx, 1125), (cx, 1150)])
d.box(1420 - 89, 1150, 178, 64, "UploadNotFoundError", ["upload_not_found"], fill=ER, title_size=12, line_size=10.5)
d.line([(1420, 1084), (1420, 1150)], start="tri")

ly = 1290
d.line([(110, ly), (40, ly)], end="tri"); d.text(120, ly + 5, "inheritance (arrow points to the parent class)", size=12.5)
d.text(W - 30, ly + 5, "Source: diagrams/final_src/class_diagram_final_models_errors.py", size=12, anchor="end", fill="#666")
d.save(OUT)
