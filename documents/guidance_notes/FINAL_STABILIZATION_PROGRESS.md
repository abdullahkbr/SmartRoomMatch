# Final Stabilization — Progress Log

Started: 17 October 2026, 21:15 (PKT). Branch: `feature/3d-room-layout`.
Rule: nothing is committed, reset or discarded; the many pre-existing uncommitted changes are preserved as they are.

## Checklist

| # | Stage | Status |
|---|---|---|
| 0 | Repository inspection, git status, progress file | Done |
| 1 | Production-readiness fixes (small, safe, tested) | Done — 341 backend tests pass |
| 2 | About page slider | Done — 53/53 browser checks pass |
| 3 | Diagrams: architecture, class, ERD (PNG + source) | Done — 5 PNGs, visually inspected |
| 4 | Short name + branding | **RoomFit** approved by the user (17 Oct, ~22:00) and applied to user-facing text; regression re-run, 0 failures |
| 5 | Run commands | Done (below) |
| 6 | Regression verification | Done — all suites 0 failures |

## Baseline (before this phase)

- Backend: `venv\Scripts\python -m pytest -q` → 335 passed (17 Oct 2026, earlier today).
- Frontend: `node --test tests/*.test.mjs` → 61 passed.
- `backend/.env` is not tracked by git (only `.env.example`).

## Stage 1 — production-readiness fixes (done 21:40)

| Fix | File | Why |
|---|---|---|
| Default `DATABASE_URL` no longer contains a user/password | `backend/app/config.py` | A credential was in source control. `.env` still supplies the real value (verified: server reloaded, `/api/products` returns 293). |
| Order log line no longer records customer name and phone | `backend/app/api/orders.py` | Personal data in log files |
| E-mail addresses masked in mailer logs (`a***@example.com`) | `backend/app/services/mailer.py` | Personal data in log files |
| Failed admin logins throttled: 5 per client per 15 min, then HTTP 429 | `backend/app/security/admin_auth.py`, `backend/app/api/admin.py` | No brute-force protection on the only password |
| Cloud-AI temp image removed even when the cloud step fails | `backend/app/services/image_processor.py` | Leftover `*_ai_tmp` files on failure |
| New tests (6) | `backend/tests/test_production_hardening.py` | Cover the above |

Tests: `venv\Scripts\python -m pytest -q` → **341 passed** (335 before + 6 new).
CRLF/LF line endings of each edited file were preserved.

Reviewed and left unchanged (documented as remaining risks): no timeouts passed to the optional Gemini/Groq/HF clients; phone-number order lookup is weak identity; uploads are never cleaned up automatically; `DEBUG` defaults to true (unknown exceptions are still answered with a generic 500); `services/marker_detector.py` and `services/ai_ensemble.py` are unused (kept, not deleted).

## Stage 2 — About page slider (done 21:55)

Before: the About page's only slider was the "Featured Furniture" product row (`productCarousel.js`), which already replaced an autoplaying 3D carousel earlier today. It shows products, not what the system does.

Added a "How SmartRoomMatch works" slider under the hero: 5 slides (shop with real sizes, photo analysis, what fits each empty space, 3D room at the entered size, top view and checkout), each describing implemented features only, plus a note that the room is built from one photo and sizes are approximate. Featured Furniture row, mission, team and all other content kept.

Implementation: native scroll-snap (touch swipe without gesture code), Previous/Next buttons disabled at the ends, one dot per slide (`aria-current`), slide counter, arrow/Home/End keys on the focusable track, visible focus rings, polite live-region announcement, no autoplay, instant jumps for `prefers-reduced-motion`, "Image unavailable" panel if an image fails, `width`/`height` on images (no layout shift), lazy loading. No library added.

Files: `frontend/assets/js/components/featureSlider.js` (new), `frontend/pages/about.html` (section + import, `about.css?v=7`), `frontend/assets/css/about.css` (appended `.fslider*` rules), `frontend/assets/images/about/zone-fit.jpg`, `room-3d.jpg`, `room-top-view.jpg` (new, from app screenshots taken 17 Oct). Existing photos reused: `assets/images/rooms/living-room.jpg` (Unsplash, credited), `assets/hero/room-after.jpg`.

Browser checks (Edge via Playwright, script `check_about_slider.py` in the session scratchpad): desktop 1400, tablet 768 (touch), phone 375 (touch), phone 320 (touch + reduced motion) — navigation, dots, keyboard, swipe, reduced motion, images, accessible names, no overflow, no console errors, Featured row still loads, image fallback: **53 passed, 0 failed**.

## Stage 3 — diagrams (done 21:35)

All in `D:\Desktop0%\diagrams` (new names; originals untouched, checksums verified). Sources are Python scripts that write SVG with a hand-placed layout (orthogonal connectors routed outside boxes), in `diagramsinal_src\`; PNGs rendered with Edge at 2x.

| PNG | Editable source | Built from |
|---|---|---|
| `system_architecture_final.png` | `final_src/system_architecture_final.py` → `.svg` | `main.py` (routers, middleware, mounts, service wiring), `api/*`, `services/*`, `cv/*`, `config.py`, page import maps, `config.js`, `dev_server.py` |
| `class_diagram_final.png` (scan pipeline) | `final_src/class_diagram_final.py` | `ImageProcessor.__init__` and collaborators (injected = aggregation, constructed = composition), result dataclasses |
| `class_diagram_final_room3d_layout.png` | `final_src/class_diagram_final_room3d_layout.py` | `room_3d_service.py`, `cv/back_wall.py`, `layout_service.py`, `scan_progress.py` |
| `class_diagram_final_models_errors.png` | `final_src/class_diagram_final_models_errors.py` | `db/models.py`, `db/session.py`, `core/exceptions.py`, `InvalidZoneError` (room3d/layout), `GatewayError`, `config.Settings`, JS `ApiError` |
| `database_erd_final.png` | `final_src/database_erd_final.py` | `db/models.py` (types, nullability, indexes, defaults) |

Each PNG was opened and inspected; fixed in review: diamonds overlapping class names, clipped cloud-service boxes, touching error boxes, bunched ERD arrowheads, a label over a table row. ERD: no FK constraints or junction tables exist, so `product_id` references are dashed and labelled "logical, not enforced".

## Stage 4 — short name suggestions (no branding changed)

Verified scope: furniture store, one-photo room analysis, empty-space detection, fit-checked recommendations, 3D room built from the photo at the entered size, cart/checkout. Not implemented: live-camera AR. Current working name: SmartRoomMatch. Trademark and domain availability was NOT checked for any name.

| Name | Meaning / fit | FYP | Branding | AR overclaim? |
|---|---|---|---|---|
| **FurniSpace** | furniture + the free space it must fit | good | clear, easy to say | no |
| **RoomFit** | the core promise: will it fit this room | good | very short; generic word | no |
| **FurniFit** | furniture that fits | good | short, may be in use elsewhere | no |
| **PlaceWise** | smart placement in the room | good | soft, product-like | no |
| **RoomScope** | scanning and measuring a room | good | strong for the scanner, weaker for the shop | no |
| FitNest | furniture fitted into a home | fair | warm, less descriptive | no |
| RoomSense | the system "reads" a room | good | describes analysis only | no |
| SpaceSmith | crafting a room's free space | fair | distinctive, less obvious | no |
| FurnishFit | furnish + fit | fair | slightly long | no |
| FurniVision | furniture + computer vision | good | describes CV, not fit | slight (vision ≠ AR, fine) |
| RoomFurn | room + furniture | fair | awkward to say | no |
| SpaceFurn | space + furniture | fair | awkward | no |
| FurniAR | furniture + AR | risky | catchy | **yes** — no live AR in the app |

Top five: 1 FurniSpace, 2 RoomFit, 3 FurniFit, 4 PlaceWise, 5 RoomScope. **Recommended: FurniSpace.**
Official title stays "Augmented Reality Integrated E-Commerce Platform for Furniture" on all academic records whatever is chosen.

## Stage 4b — RoomFit branding (applied after approval)

Changed (37 exact replacements, line endings preserved): all 11 page `<title>`s, credits meta description, product page `document.title`, logo wordmark (`Room` + accent `Fit`) and its aria-labels, footer text and ©, `main.css` header comment, About page heading, hero text (now names the official FYP title), slider heading/label, mission copy and image alt text, order e-mail subjects and sign-offs (`mailer.py`), `MAIL_FROM_NAME` default (`config.py`, `.env.example`), `APP_NAME` → "RoomFit API" (shown in `/docs` and `GET /`), `start.bat` window title, `README.md` and `DEMO_GUIDE.md` headings ("RoomFit (formerly SmartRoomMatch)").

Intentionally kept: browser storage keys `srm_*` (renaming would empty every shopper's cart), API routes, env var names, database name/user, Python modules, file paths; historical docstrings in `aruco_detector.py`/`marker_detector.py` ("reused from the SmartRoomMatch project"); the unused `ai_ensemble.py` prompt; `CLAUDE.md`, `understand the project/ASSET_PIPELINE.md`, `AGENT_PROMPT_3D_ROOM_LAYOUT.md`, `ROOM_3D_LAYOUT.md`, logs; thesis, SRS, SDD, the Roman Urdu guide and existing diagrams (academic records keep the official title). **Your own `backend/.env` was not touched: if it sets `MAIL_FROM_NAME=SmartRoomMatch`, e-mails will still show that sender name until you change it.**

After branding: pytest 341 passed; Node 61 passed; About slider 0 failures; demo flow 0 failures (home title "RoomFit — Furniture That Fits Your Space"); store smoke 0; scanner 3D 0.

## Stage 5 — How to Run SmartRoomMatch Locally

Checked against `backend/requirements.txt`, `backend/app/main.py`, `backend/app/config.py`, `frontend/config.js` (`API_BASE = http://127.0.0.1:8000`), `frontend/dev_server.py` (port 5500, no-cache).

1. First-time setup (one terminal, from the repository folder `fyp-for-me`):
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then open .env and fill in DATABASE_URL (and optional keys)
# PostgreSQL must be running. Tables are created automatically on first start.
# Load products once if the shop is empty:
python -m app.db.seed
```
2. Terminal 1 — backend (from `fyp-for-me\backend`):
```powershell
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
Ready when http://127.0.0.1:8000/api/products/categories returns a list (about 30 s). API docs: http://127.0.0.1:8000/docs. Health: http://127.0.0.1:8000/health.

3. Terminal 2 — frontend (from `fyp-for-me\frontend`; plain HTML/JS, no Node build):
```powershell
python dev_server.py
```
Open http://127.0.0.1:5500 (use this server, not `python -m http.server`).

4. Tests:
```powershell
cd backend;  .\venv\Scripts\python -m pytest -q          # backend
cd frontend; node --test tests/*.test.mjs               # frontend (needs Node.js)
```
5. Troubleshooting: "Cannot reach the backend server" → backend not started or still loading; check `DATABASE_URL` and the PostgreSQL service. Page without styles / module error → use `python dev_server.py`, then Ctrl+F5. Port in use → close the other server (`netstat -ano` to find it). 3D room blank → Edge/Chrome with hardware acceleration. `/api/classify-furniture` returns 503 → expected, classifier weights are not in this build. Admin login says "Too many failed attempts" → wait 15 minutes (new limit).

## Stage 6 — regression (done 21:55)

| Suite | Result |
|---|---|
| Backend pytest (`venv\Scripts\python -m pytest -q`) | 341 passed, 0 failed |
| Frontend Node (`node --test tests/*.test.mjs`) | 61 passed, 0 failed |
| Demo flow, desktop + phone (home, shop, product, invalid file, scan, progress, empty spaces, fitting furniture, 5 3D views, cart, checkout to payment step; no order placed) | 0 failures |
| Scan progress (success, 422, network failure, cancel, repeat scan), desktop + phone | 0 failures |
| Scanner 3D toolbar, desktop + phone | 0 failures |
| Store smoke (293 products, add to cart, checkout) | 0 failures |
| About slider (4 sizes) | 53 passed, 0 failed |
| Live admin login after the change | wrong password → 401 as before |

Browser suites are Playwright scripts in the session scratchpad (not in the repository), run with Edge against the running servers using `frontend/assets/hero/room-before.jpg`.
Not run: real orders or payments, real phones, screen readers, load tests.

## All files changed in this phase

Backend: `app/config.py`, `app/api/orders.py`, `app/api/admin.py`, `app/security/admin_auth.py`, `app/services/mailer.py`, `app/services/image_processor.py`, `tests/test_production_hardening.py` (new).
Frontend: `assets/js/components/featureSlider.js` (new), `pages/about.html`, `assets/css/about.css`, `assets/images/about/*.jpg` (3 new).
Docs: `docs/FINAL_STABILIZATION_PROGRESS.md` (this file).
Outside the repository: `D:\Desktop\60%\diagrams\*_final*.png` and `diagrams\final_src\` (new).
Nothing was committed; pre-existing uncommitted changes untouched.

## Next steps (to continue)

1. Branding done (RoomFit). Optional: update `MAIL_FROM_NAME` in your own `backend/.env`.
2. Optional: update thesis/presentation to mention the product name RoomFit alongside the official title (not done — academic documents untouched).
3. Optionally commit this work on `feature/3d-room-layout` (not done — needs your approval).
4. Remaining risks to consider later: timeouts for the optional Gemini/Groq/HF clients, upload storage cleanup, phone-only order lookup, `DEBUG` default, unused `marker_detector.py` / `ai_ensemble.py`.
