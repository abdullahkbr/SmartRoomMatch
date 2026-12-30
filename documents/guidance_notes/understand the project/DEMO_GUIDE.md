# RoomFit (formerly SmartRoomMatch) — Demonstration Guide

How to start RoomFit on a Windows laptop and walk an examiner through it. Every step below was run end to end on 17 October 2026 (desktop 1400 × 1000 and phone 390 × 844 in Microsoft Edge). Where something is limited, it says so.

---

## 1. Prerequisites

| Need | Notes |
|---|---|
| Windows 10/11 | The project is developed and tested on Windows. |
| Python 3.12 | The backend virtual environment lives in `backend\venv`. |
| PostgreSQL (tested with 18) | Service `postgresql-x64-18`, database `smartroommatch`. |
| Microsoft Edge or Chrome | WebGL is required for the 3D room. |
| Disk space | The model weights (YOLO, CLIP, scene parser) load from disk; first start takes about 30 s. |

## 2. Environment setup

```powershell
cd backend
python -m venv venv            # once
venv\Scripts\activate
pip install -r requirements.txt  # once
copy .env.example .env           # once, then fill in values as needed
```

Variables in `backend\.env` (names only; never commit or share the values):

| Group | Variables | Needed for the demo? |
|---|---|---|
| Core | `DATABASE_URL`, `CORS_ORIGINS`, `UPLOAD_DIR`, `PROCESSED_DIR`, `MAX_UPLOAD_SIZE_MB`, `DEBUG`, `LOG_LEVEL`, `FRONTEND_URL` | Yes (`DATABASE_URL`; `CORS_ORIGINS` must allow `http://127.0.0.1:5500`) |
| Measurement | `MARKER_SIZE_CM`, `CEILING_HEIGHT_M` | Defaults are fine |
| Cloud AI (optional) | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_ENABLED`, `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_ENABLED`, `HF_API_KEY`, `HF_MODEL`, `HF_ENABLED`, `HF_VISION_MODEL`, `AI_ENSEMBLE_ENABLED` | No. Without keys the scan still runs on the local models; the startup log prints `[SKIP]` for each. |
| Admin panel | `ADMIN_PASSWORD`, `ADMIN_TOKEN_SECRET` | Only to show the admin panel |
| E-mail | `MAIL_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `MAIL_FROM`, `MAIL_FROM_NAME` | No |
| Payments | `SAFEPAY_API_KEY`, `SAFEPAY_SECRET_KEY`, `SAFEPAY_WEBHOOK_SECRET`, `SAFEPAY_ENVIRONMENT`, `SAFEPAY_API_BASE`, `SAFEPAY_CHECKOUT_BASE`, `SAFEPAY_RETURN_URL`, `SAFEPAY_CANCEL_URL`, `NAYAPAY_NUMBER`, `NAYAPAY_ACCOUNT_NAME` | No. Use Cash on Delivery in the demo; use Safepay only with sandbox keys. |

## 3. Database

1. Make sure the PostgreSQL service is running (Services → `postgresql-x64-18`).
2. First time only: create the database user and database. `reset-postgres-password.ps1` (one folder above the repository) does this; run it once in an **Administrator** PowerShell. It prints what it creates.
3. Tables are created automatically when the backend starts (`[OK] Database tables ready` in the log).
4. Products: if the shop is empty, load the catalogue once:
   ```powershell
   cd backend; venv\Scripts\python -m app.db.seed
   ```
   (`--reset` replaces every product row and stock count; do not use it before a demo unless you mean to.)

## 4. Starting the application

Two terminals:

```powershell
# Terminal 1 — backend (port 8000)
cd backend; .\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — frontend (port 5500, no caching)
cd frontend; python dev_server.py
```

Wait until `http://127.0.0.1:8000/api/products/categories` returns a list (about 30 s), then open **http://127.0.0.1:5500**.

Health checks: `http://127.0.0.1:8000/` returns `{"status": "ok", ...}`; `http://127.0.0.1:8000/docs` lists every endpoint.

> Use `dev_server.py`, not `python -m http.server`: it disables caching and accepts the burst of module requests a page makes (the plain server refused some of them on Windows).

## 5. Demo data

| Item | Where | Status on this machine |
|---|---|---|
| Products | PostgreSQL `products` table | 293 products, served by `/api/products` |
| Product thumbnails | `frontend/assets/thumbnails/` | Present |
| 3D product models | `frontend/assets/models/` and `frontend/assets/models-abo/` | **Partly present.** The repository uses Git sparse checkout and leaves most of `assets/models/` off disk (7 of 151 files present); `models-abo/` is present. A piece without its model is shown as a dashed "size box" at its real size, labelled "size box: no 3D model". To restore all models (several GB): `git sparse-checkout disable`. |
| Room photos | `backend/storage/uploads/*_original.jpg` | Earlier scans; any clear photo of an empty or partly furnished room works. |
| ArUco marker (optional) | `marker23.png` (DICT_4X4_50, `MARKER_SIZE_CM`) | Printed and placed on the floor, it gives measured instead of estimated scale. |

Suggested photo for a reliable demo: a room photographed from one end, facing the opposite wall, floor clearly visible, good light. Enter the room size you know (for example 12 × 14 ft, ceiling 9.5 ft).

## 6. Demonstration flow

| # | Do this | Expect |
|---|---|---|
| 1 | Open **http://127.0.0.1:5500**. Use the top navigation. | Store home with Home, Shop, Rooms and Scanner. |
| 2 | **Shop** → open any product. | Catalogue of products with price and size; the product page shows details, dimensions and, where available, a 3D model viewer. |
| 3 | **Scanner** → choose a room type and budget, enter the room size, add a photo. | The photo preview appears and "Ready to scan." shows. A non-image file is refused before anything is uploaded. |
| 4 | **Analyse my room.** | The progress panel appears at once: "Step 1 of 6 · Uploading your photo", then the server's real steps (checking the photo, spotting existing furniture, mapping the floor and empty spaces, finding furniture that fits, preparing results). It reaches 100% only when the results are on the page. Cancel stops waiting; Try again re-runs after an error. |
| 5 | Scroll to **Your room in 3D** and **Empty spaces and what fits them**. | Each detected empty space (Empty Space 1, 2, …) with its size; spaces outside the photo are marked as estimated. |
| 6 | Choose a space tab. | The pieces that physically fit that space, each with size, price, the fit reason, **Place in room** and **Add to cart**. |
| 7 | In the 3D room use **My room, Walk inside, Top view, Front view, Side view**, the **Show** toggles (grid, spaces, furniture, measurements, clean view) and **Help**. | The same room and layout from every view; the grid squares are 1 ft (or 50 cm). |
| 8 | Click a piece, then a highlighted space. Drag a piece. Use **Replace** / **Remove** in "Suggested furniture, space by space". For drawing spaces and adding pieces by hand, open **Edit spaces in full editor**. | A card shows price, W × D × H, the space and whether it fits. A drag to a spot that does not fit turns red and snaps back. |
| 9 | Point out a piece marked **⚠ Doesn't fit here** (if any). | Red outline in 3D; selecting it shows the reason ("It would go through a wall") on its card and in the list. |
| 10 | **Add to Cart** (or **Add all to cart**), then the cart icon → **Checkout**. | The button changes to "Added" and cannot add the same piece twice. Checkout walks through cart → delivery (all four fields required) → payment (Cash on Delivery; Safepay when configured). |

Placing a **Cash on Delivery** order writes a real order to the local database and reduces stock. Do it only if that is acceptable; the order can be found again under **Track your order** by phone number.

## 7. Known limitations (say these if asked)

- **One photo.** The room is reconstructed from a single photo: your measurements set the scale, but walls and floor the camera did not see are estimated, and positions are approximate.
- **Estimated scale without a marker.** The "Room readout" tiles (floor visible, free, largest piece) come from the photo with an assumed camera height. Without a marker they can disagree with the room size you typed; the 3D room and fit checks use your typed size.
- **Cloud AI optional.** With no Gemini / Groq / Hugging Face keys, the AI room description step is skipped; detection, floor mapping, recommendations and the 3D room still work.
- **3D models.** Most models are not checked out on this machine (see Demo data); those pieces show as size boxes.
- **Progress steps.** Steps that finish faster than the bar's half-second check may be passed over; the bar jumps to the next step rather than inventing intermediate values. Scans run one at a time; a second scan waits ("Waiting for the previous scan to finish").
- **Payments.** Safepay is only for sandbox use in a demo; no real card payment should be made.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| Shop is empty, or "Cannot reach the backend server" | Backend not started or still loading models: wait for `/api/products/categories`. Check `DATABASE_URL` and that PostgreSQL is running. |
| A page loads without styling or a script error mentions a missing module | Start the frontend with `python dev_server.py` (not `http.server`) and hard-refresh (Ctrl+F5). |
| Code changes do not show after editing backend files | The `--reload` watcher occasionally misses a change; stop and restart uvicorn. |
| Port 8000 or 5500 already in use | Close the other server window, or find it with `netstat -ano | findstr :8000`. |
| 3D room is blank | Use Edge or Chrome with hardware acceleration on; WebGL must be available. |
| Progress bar stays on "Uploading your photo" | Large photo on a slow connection; it moves on as soon as the upload finishes. If the backend is down, it fails with "Could not reach the server" and offers Try again. |

Automated checks used to prepare this guide: backend `venv\Scripts\python -m pytest -q`; frontend `node --test frontend/tests/*.test.mjs`; browser checks with Playwright on Edge (`channel="msedge"`).
