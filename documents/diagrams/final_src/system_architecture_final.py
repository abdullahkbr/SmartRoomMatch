"""System architecture of SmartRoomMatch as implemented (17 Oct 2026).

Sources checked: backend/app/main.py (routers, middleware, static mounts,
service wiring), backend/app/api/*.py, backend/app/services/*.py,
backend/app/cv/*.py, backend/app/db/*.py, backend/app/config.py,
frontend/pages/*.html (import maps), frontend/config.js, frontend/dev_server.py.
Run: python system_architecture_final.py  -> system_architecture_final.svg
"""
from pathlib import Path
from dg import Diagram

OUT = Path(__file__).resolve().parent / "system_architecture_final.svg"
d = Diagram(1800, 1420, "RoomFit — System Architecture (as implemented)")

FE, BE, SV, DB, EX = "#EEF3EA", "#EAF0F7", "#F6F1E8", "#F2EEF6", "#FFFFFF"

# User
d.box(520, 64, 320, 52, "User — web browser", fill="#fff")
d.line([(680, 116), (680, 160)], end="arrow")

# Presentation
d.group(30, 160, 1300, 230, "Presentation — frontend (static site)", FE,
        "served by frontend/dev_server.py on :5500 · HTML, CSS, JavaScript ES modules")
d.box(50, 205, 300, 165, "HTML pages", ["index, products, product-detail,", "scanner, room-view, checkout,",
                                       "payment-result, track-order,", "about, admin, credits"])
d.box(370, 205, 290, 165, "Page controllers", ["scannerPage.js, roomViewPage.js,", "checkoutPage.js,",
                                              "productDetailPage.js,", "adminPage.js (assets/js/pages)"])
d.box(680, 205, 300, 165, "3D room (Three.js r160)", ["scanRoom3d.js, room3dViewer.js,", "layoutEditor.js, zoneEditor.js,",
                                                      "floorPlan.js, room3dControls.js"])
d.box(1000, 205, 310, 165, "API client and cart", ["api/apiClient.js (fetch, XHR upload)", "config.js ROUTES → :8000",
                                                   "cart.js → localStorage", "(no server-side cart)"])
d.box(1390, 230, 380, 110, "jsDelivr CDN", ["three@0.160.0 via import map", "<model-viewer> script"], fill=EX)
d.line([(1310, 285), (1390, 285)], end="arrow")
d.label(1350, 276, "loads scripts", size=11)

d.line([(680, 390), (680, 440)], end="arrow")
d.label(690, 420, "HTTP: JSON and multipart upload · CORS allows :5500 only", anchor="start", size=12)

# FastAPI application
d.group(30, 440, 1300, 200, "Application — FastAPI (backend/app/main.py, uvicorn :8000)", BE,
        "CORSMiddleware · AppError handlers · StaticFiles /uploads /processed /product-images")
routers = [("products", "/api/products"), ("reviews", "/api/…/reviews"), ("upload", "/api/upload, /progress"),
           ("room3d", "/api/room3d"), ("layout", "/api/layout"), ("orders", "/api/orders"),
           ("payments", "/api/payment/safepay"), ("admin", "/api/admin"), ("feedback", "/api/feedback"),
           ("events", "/api/events"), ("classify", "/api/classify-furniture")]
for i, (name, path) in enumerate(routers):
    r, c = divmod(i, 6)
    d.box(50 + c * 209, 480 + r * 74, 195, 62, f"api/{name}.py", [path], title_size=13.5, line_size=11.5)

d.line([(680, 640), (680, 690)], end="arrow")
d.label(690, 670, "Python calls · services injected with Depends / dependency_overrides", anchor="start", size=12)

# Business logic
d.group(30, 690, 1300, 400, "Business logic — backend/app/services, backend/app/cv", SV)
d.box(50, 735, 620, 150, "Scan pipeline — ImageProcessor.process()", [
    "ImageValidator → ArucoDetector → ObjectDetector (YOLOv8n-seg)",
    "→ RoomAnalyser (OpenCV) → SceneParser (SegFormer-B0)",
    "→ FloorMetrology → CameraPoseEstimator → free_space",
    "→ room_style → RecommendationService (CLIP) → DepthEstimator (MiDaS)"], title_size=14)
d.box(690, 735, 200, 150, "scan_progress", ["stage per scan id,", "read by", "GET /upload/progress"], title_size=14)
d.box(910, 735, 400, 150, "ScenePipeline (optional)", ["HuggingFaceService, then", "GroqService ∥ GeminiService",
                                                     "built only when API keys are set"], title_size=14, dash="6 4")
d.box(50, 905, 300, 80, "Room3DService", ["photo → textured room, zones in m"], title_size=14)
d.box(370, 905, 300, 80, "LayoutService", ["auto-arrange, check_fit (pure)"], title_size=14)
d.box(690, 905, 200, 80, "admin_auth", ["signed token, login limit"], title_size=14)
d.box(910, 905, 400, 80, "Safepay client", ["api/payments.py + services/safepay.py"], title_size=14)
d.box(50, 1000, 620, 70, "SQLAlchemy ORM — db/session.py (get_db), db/models.py", title_size=14)
d.box(910, 1000, 400, 70, "mailer.py", ["order e-mails, best effort"], title_size=14)

# External services
d.box(1390, 755, 380, 110, "Hugging Face · Groq · Gemini", ["cloud vision/LLM APIs", "optional — scans run without them"],
      fill=EX, dash="6 4")
d.line([(1310, 810), (1390, 810)], end="arrow", dash="6 4")
d.box(1390, 900, 380, 90, "Safepay (sandbox)", ["optional (SAFEPAY_* keys); tracker API", "+ hosted checkout (browser redirect)"],
      fill=EX, dash="6 4")
d.line([(1310, 945), (1390, 945)], end="arrow", dash="6 4")
d.label(1350, 937, "HTTPS", size=11)
d.box(1390, 1005, 380, 80, "SMTP server", ["optional (SMTP_HOST)"], fill=EX, dash="6 4")
d.line([(1310, 1035), (1390, 1035)], end="arrow", dash="6 4")

# Data layer
for x, lab in [(250, "SQL via ORM"), (680, "read / write files"), (1110, "load weights")]:
    y0 = 1070 if x == 250 else 1090
    d.line([(x, y0), (x, 1150)], end="arrow")
    d.label(x + 8, 1125, lab, anchor="start", size=11.5)
d.group(30, 1150, 1300, 180, "Data", DB)
d.box(50, 1195, 400, 115, "PostgreSQL", ["products, orders, reviews,", "feedback, events, room_layouts"])
d.box(470, 1195, 420, 115, "File storage (backend/storage)", ["uploads/, processed/ (masks, textures,", "scan JSON), products/, clip_cache.npz"])
d.box(910, 1195, 400, 115, "Model weights (local)", ["yolov8n-seg.pt; CLIP, SegFormer, MiDaS", "downloaded on first use, then cached"])

# Legend
d.line([(40, 1380), (100, 1380)], end="arrow")
d.text(110, 1385, "always used", size=13)
d.line([(240, 1380), (300, 1380)], end="arrow", dash="6 4")
d.text(310, 1385, "optional — only when configured in backend/.env", size=13)
d.text(1770, 1385, "Source: diagrams/final_src/system_architecture_final.py", size=12, anchor="end", fill="#666")
d.save(OUT)
