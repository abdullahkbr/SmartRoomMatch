"""Diagram 7 - system architecture of RoomFit (technology boundaries).

Evidence: app/main.py (routers, services, start-up wiring), app/api/*.py,
app/services/*.py, app/cv/*.py, app/db/models.py, requirements, frontend/assets/js.
Cloud AI services (Hugging Face, Groq, Gemini) exist in code but are optional and
are skipped when no key is configured; they are drawn dashed.
"""
from dl import Canvas

c = Canvas("07_system_architecture_diagram", 7.75)

def frame(x, y, w, h, title, fs=7.6, ty=9):
    c.box(x, y, w, h, "", lw=1.1, fc="none", z=0)
    c.text(x + 6, y + ty, title, fs, ha="left", bold=True)

def sub(x, y, w, h, title):
    c.box(x, y, w, h, "", lw=0.8, fc="none", z=0)
    c.text(x + 5, y + 8, title, 7, ha="left", bold=True)

# ---- client tier ----
frame(8, 6, 435, 66, "Client tier: web browser")
c.box(16, 22, 130, 42, "Static pages: HTML5, CSS3 and JavaScript modules (no framework)", 6.5)
c.box(152, 22, 136, 42, "Three.js room viewer (textured 3D room, layout editor)", 6.5)
c.box(294, 22, 141, 42, "model-viewer element (3D product models in GLB format)", 6.5)

# ---- application tier ----
frame(8, 100, 318, 356, "Application tier: FastAPI server (Python 3.12, Uvicorn)", ty=9)
rt = c.box(14, 114, 306, 34, "REST routers (JSON over HTTP): products, upload, room3d, layout, orders, coupons, payments, reviews, "
           "feedback, events, classify, admin", 6.3)
sub(14, 164, 146, 190, "Computer vision pipeline")
cvs = ["ImageValidator: type, size, decode",
       "ArucoDetector: OpenCV 4x4 marker (scale)",
       "ObjectDetector: YOLOv8-seg (Ultralytics)",
       "SceneParser: SegFormer-B0 on ADE20K",
       "RoomAnalyser: floor, walls, windows, doors",
       "FloorMetrology, CameraPoseEstimator",
       "DepthEstimator: MiDaS small (optional)"]
y = 176
cvbox = []
for t in cvs:
    cvbox.append(c.box(19, y, 136, 22, t, 6.1, ha="left", pad=3))
    y += 24
sub(176, 164, 144, 104, "Recommendation and 3D")
rec1 = c.box(181, 176, 134, 26, "ClipService: OpenCLIP ViT-B/32 image embeddings", 6.1, ha="left", pad=3)
rec2 = c.box(181, 205, 134, 26, "RecommendationService: ranking, filters, feedback", 6.1, ha="left", pad=3)
rec3 = c.box(181, 234, 134, 26, "LayoutService, Room3DService: fit checks, 3D room", 6.1, ha="left", pad=3)
sub(176, 276, 144, 82, "Commerce services")
b1 = c.box(181, 286, 134, 24, "Orders, coupons, receipts, order-expiry sweep", 6.1, ha="left", pad=3)
b2 = c.box(181, 314, 134, 42, "Safepay client (HMAC signature) and SMTP mailer", 6.1, ha="left", pad=3)
sp = c.box(176, 370, 144, 32, "ScenePipeline: optional cloud scene analysis (off unless a key is set)", 6.1, dashed=True, pad=3)
pers = c.box(14, 414, 306, 32, "SQLAlchemy ORM (psycopg2) and file-storage access: uploads, processed images, CLIP cache", 6.3)

# ---- external services ----
frame(338, 260, 105, 196, "External services", ty=9)
saf = c.box(346, 310, 89, 24, "Safepay checkout (HTTPS)", 6.3)
smt = c.box(346, 338, 89, 24, "SMTP e-mail server", 6.3)
ai = c.box(346, 370, 89, 32, "Hugging Face, Groq, Gemini (optional)", 6.1, dashed=True)

# ---- data tier ----
frame(8, 474, 435, 70, "Data tier", ty=9)
pg = c.box(16, 490, 205, 46, "PostgreSQL: products, orders, coupons, reviews, feedback, events, room_layouts", 6.3)
fs_ = c.box(230, 490, 205, 46, "File system: storage/uploads, storage/processed, clip_cache.npz", 6.3)

# ---- connectors (every line runs in free space) ----
c.line([(300, 72), (300, 114)], end="open", start="open")
c.text(296, 88, "HTTP requests and JSON responses", 6.3, ha="right", bg=True, tag="http")
c.line([(87, 148), (87, 164)], end="open")
c.line([(248, 148), (248, 164)], end="open")
c.line([(87, 354), (87, 414)], end="open")
# shared lane in the gutter between the two columns
c.line([(rec2.l, rec2.cy), (168, rec2.cy), (168, 414)], end="open")
c.line([(b1.l, b1.cy), (168, b1.cy)])
c.circle(168, b1.cy, 1.5, filled=True)
c.circle(168, rec2.cy, 1.5, filled=True) if False else None
# commerce -> external
c.line([(b2.r, 336 - 0), (smt.l, 336 - 0)], end="open") if False else None
c.line([(b2.r, saf.cy), (saf.l, saf.cy)], end="open")
c.line([(b2.r, smt.cy), (smt.l, smt.cy)], end="open")
c.line([(sp.r, ai.cy), (ai.l, ai.cy)], end="open", dashed=True)
# persistence -> data tier
c.line([(110, 446), (110, 490)], end="open", start="open")
c.line([(232, 446), (232, 490)], end="open", start="open")
c.save()
