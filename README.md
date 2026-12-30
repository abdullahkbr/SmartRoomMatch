# RoomFit (formerly SmartRoomMatch)

Official FYP title: *Augmented Reality Integrated E-Commerce Platform for Furniture*.
The sections below are the original 30% milestone notes, kept for the record.

## 30% Milestone notes

**FYP | COMSATS University Islamabad, Abbottabad Campus**
**Supervisor: Ms. Hifza Ali | Submission: July 13, 2026**

---

## 30% Scope (per committee feedback)

| # | Task | Status |
|---|------|--------|
| 1 | Store — product catalog with category filter | ✅ Done |
| 2 | Picture upload — drag & drop, validation | ✅ Done |
| 3 | Image processing — OpenCV preprocess + ArUco marker detection | ✅ Done |
| 4 | Gemini AI — minimal secondary room description | ✅ Done |

**Explicitly out of scope for 30%:** signup/auth, MongoDB, room view, lighting effects, dimension estimation, recommendation engine.

---

## Project Structure

```
SmartRoomMatch/
├── README.md
├── backend/                     # FastAPI server (Python)
│   ├── app/
│   │   ├── main.py              # App factory / entry point
│   │   ├── config.py            # Settings (.env)
│   │   ├── api/                 # HTTP routes: products, upload, classify, orders, reviews, feedback, admin, events
│   │   ├── services/            # Business logic: AI ensemble, CLIP, detection, recommendations, mailer,
│   │   │                        #   3D room reconstruction (room_3d_service), auto-arrange (layout_service)
│   │   ├── cv/                  # Computer vision: camera pose, depth, free space, metrology, scene parse, GLB, zones
│   │   ├── db/                  # PostgreSQL models, session, seed
│   │   ├── data/                # Static catalog, colours, furniture types
│   │   ├── security/            # Admin auth
│   │   └── core/                # Exceptions + error handlers
│   ├── tests/                   # Real pytest unit tests (run: pytest)
│   ├── scripts/                 # Maintenance tools (build catalog, thumbnails, stock, metrology check)
│   │   └── debug/               # One-off debugging scripts (not tests) - run from backend/
│   ├── storage/                 # Runtime data: uploads, processed, cutouts, products, trained_model
│   ├── logs/
│   ├── requirements.txt, pytest.ini, .env.example, start.bat
│   └── yolov8n*.pt              # YOLO weights
├── frontend/                    # Static site (HTML/CSS/JS)
│   ├── index.html               # Store home page
│   ├── config.js                # API_BASE_URL
│   ├── dev_server.py
│   ├── pages/                   # about, admin, checkout, product-detail, products, scanner, room-view (3D), track-order
│   ├── assets/
│   │   ├── css/                 # One stylesheet per page + main.css
│   │   ├── js/                  # api/, components/, pages/, utils/
│   │   ├── images/              # beds, sofas, tables, icons, team
│   │   ├── models/              # 3D .glb models by category
│   │   ├── thumbnails/          # Rendered thumbnails by category
│   │   └── hero/
│   └── tools/                   # Thumbnail render harness
├── backend/tools/gltf/          # glTF validator used by scripts/abo_pipeline.py (npm install)
└── documents/                   # Academic and supporting files (not used at runtime)
    ├── thesis/                  # Thesis, SRS/SDD, LaTeX project, COMSATS template
    ├── presentations/           # FYP presentations and deck builder
    ├── diagrams/                # UML / architecture / ER diagrams and their sources
    └── guidance_notes/          # Committee guides, audits, developer notes
```

---

## Running the Project

### Step 1 — Backend

```powershell
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Copy the env file:
```powershell
copy .env.example .env
```

Add your Gemini API key to `.env` (optional — marker detection works without it):
```
GEMINI_API_KEY=your_key_here
```

Start the server:
```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Or just double-click `start.bat`.

Verify it's running:
- http://127.0.0.1:8000 → `{"status": "ok"}`
- http://127.0.0.1:8000/docs → interactive API documentation

### Step 2 — Frontend

Open a second terminal:
```powershell
cd frontend
python -m http.server 5500
```

Open http://localhost:5500 in your browser.

---

## API Endpoints

| Method | URL | Description |
|--------|-----|-------------|
| `GET` | `/` | Health check |
| `GET` | `/api/products` | All products (optional `?category=` filter) |
| `GET` | `/api/products/categories` | List of category names |
| `GET` | `/api/products/{id}` | Single product |
| `POST` | `/api/upload` | Upload room image → validate → process → detect markers |
| `GET` | `/uploads/{filename}` | Serve original uploaded image |
| `GET` | `/processed/{filename}` | Serve processed/annotated image |
| `GET` | `/api/room3d/suggest/{upload_id}` | Pre-filled far-wall corners + vanishing point for the 3D room picker |
| `POST` | `/api/room3d` | Build the textured 3D room at real size (W×L×H in ft or m + far-wall corners) |
| `POST` | `/api/layout/auto` | Auto-arrange catalog furniture that fits each empty zone |
| `POST` | `/api/layout/{upload_id}` | Save the shopper's edited 3D layout |
| `GET` | `/api/layout/{upload_id}` | Load a saved 3D layout |

The 3D room view, multi-zone detection and layout editor are documented in
`documents/guidance_notes/understand the project/ROOM_3D_LAYOUT.md` (coordinate convention, algorithms, limitations).

### POST /api/upload — Response Example

```json
{
  "upload_id": "a1b2c3d4...",
  "filename": "room.jpg",
  "original_image_url": "/uploads/a1b2c3d4_original.jpg",
  "processed_image_url": "/processed/a1b2c3d4_processed.jpg",
  "markers": {
    "found": true,
    "count": 1,
    "ids": [23]
  },
  "gemini_description": "This appears to be a modern living room with neutral tones...",
  "file_size_bytes": 234567,
  "message": "1 ArUco marker(s) detected — IDs: [23]"
}
```

---

## Running Unit Tests

```powershell
cd backend
venv\Scripts\activate
pytest tests/ -v
```

Expected output: **18 passed**.

Tests cover: ImageValidator (8 cases), static catalog integrity (8 cases), MarkerDetector init and blank-image detection (2 cases).

---

## Processing Pipeline (POST /api/upload)

```
Browser
  │  multipart/form-data { file: <image> }
  ▼
POST /api/upload
  │
  ├─ 1. ImageValidator.validate()
  │      • Content-type check (JPEG / PNG / WEBP only)
  │      • Extension check
  │      • Size check (≤ 10 MB)
  │      • PIL integrity + minimum resolution (200×200 px)
  │      Raises: UnsupportedFileTypeError | FileTooLargeError | ImageQualityError
  │
  ├─ 2. Save original → storage/uploads/{uuid}_original.jpg
  │
  ├─ 3. OpenCV preprocessing
  │      • Resize (cap at 1280px wide, preserve aspect ratio)
  │      • GaussianBlur (3×3) — noise reduction
  │      • convertScaleAbs (alpha=1.15, beta=10) — brightness/contrast
  │
  ├─ 4. ArUco marker detection (DICT_4X4_50)
  │      • cv2.aruco.ArucoDetector.detectMarkers()
  │      • If found: draw bounding box, corner dots, ID label overlay
  │      • If not found: draw "No ArUco markers detected" watermark
  │
  ├─ 5. Save processed → storage/processed/{uuid}_processed.jpg
  │
  └─ 6. GeminiService.describe() [optional, skips if no API key]
         • Sends original image + bounded prompt
         • Returns 2-3 sentence plain-text description
         • Non-fatal: pipeline continues even if Gemini fails
```

---

## ArUco Marker Setup (for demo)

The system uses `DICT_4X4_50` (same as `marker23.png` already in the project).
To generate a new marker:

```python
python generate_marker.py
```

Print the generated `marker23.png`, place it visibly in the room photo, then upload.

---

## 3D models (.glb) are not in this repository

The furniture 3D models (`.glb` files, about 7 GB in total, 445 files) are excluded by `.gitignore`
because a repository this large cannot be pushed to GitHub in one go. Everything else (backend,
website, mobile app, thesis documents) is included.

- **Where they live:** `frontend/assets/models/`, `frontend/assets/models-abo/` and the product
  folders under `frontend/assets/images/` (for example `images/v2/tables/`).
- **Where to get them:** the original project repository (`AIZAZULLAH10/fyp-for-me`, branch
  `feature/3d-room-layout`) still contains them. Clone it, or copy the same folders from the project
  backup, and keep the same folder names. Note that `models/` and `images/v2/` may be left out of a
  clone by a sparse checkout, so check them with `git sparse-checkout list`.
- **Without them:** the website and the mobile app still run. Product photos that are plain images
  are included. Where a model is missing, the 3D room view shows a size box for that piece instead
  of the real furniture model. The mobile app also shows size boxes for any model over 12 MB.
- **Adding models back:** put the `.glb` files into the folders above. Git ignores them, so they
  will not appear as changes.
