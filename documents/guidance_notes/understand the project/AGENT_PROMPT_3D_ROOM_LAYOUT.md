# Task: 3D Room View + Multi-Zone Detection + Interactive Furniture Layout

You are working on **SmartRoomMatch**, a Final Year Project (COMSATS University Islamabad, Abbottabad Campus). The repo root is `fyp-for-me/`. Read `README.md` and the docs in `understand the project/` (especially `project.md`, `backend.md`, `frontend.md`, `ROOM_STAGING_FEASIBILITY.md`) before writing any code.

The FYP committee has asked for three new capabilities for the 60% milestone. Implement them in the phases below, in order. Each phase must leave the app working.

---

## 1. Committee requirements (the "what")

1. **3D room view.** The user uploads a photo of their room and enters the room's real **width, length (depth) and height**. The app shows the user's own room as a 3D space they can rotate, zoom, and look around in. The walls, floor and ceiling use textures taken from their photo.
2. **Multiple empty spaces.** The system must detect **all** empty floor spaces in the room, not just the single largest one.
3. **Furniture that fits + user editing.** For each empty space, the system automatically places catalog furniture that **physically fits** (using real dimensions). The user can then **remove** furniture, **add** other furniture, **drag** furniture to another place, and **rotate** it. The user can also **add, resize, move, or delete empty zones manually** if detection missed a space or got it wrong.

---

## 2. The existing system (don't break it)

### Stack
- **Backend:** Python, FastAPI, OpenCV, NumPy, Pillow, SQLAlchemy (Postgres), Ultralytics YOLOv8, open-clip (CLIP), rembg, plus Gemini/Groq/HuggingFace AI services. Entry point is `backend/app/main.py`. It's pure wiring: services are built once and injected into routes via dependency overrides (see how `get_image_processor` is wired).
- **Frontend:** **Plain HTML + vanilla JS ES modules, no bundler, no React.** Served with `python -m http.server 5500`. Pages live in `frontend/pages/`, page logic in `frontend/assets/js/pages/`, reusable UI in `frontend/assets/js/components/`, API wrappers in `frontend/assets/js/api/` (all use `apiClient.js`), and the API base URL in `frontend/config.js`. Styles go in `frontend/assets/css/`, built on tokens in `main.css`.

### Relevant existing code
| File | What it does today |
|---|---|
| `backend/app/api/upload.py` | `POST /api/upload`: validates the image, saves the original to `storage/uploads/{upload_id}_original.*`, runs the full pipeline, returns `upload_id`, image URLs, markers, scene analysis and recommendations |
| `backend/app/services/image_processor.py` | Pipeline orchestrator. Step 6 runs `RoomAnalyser`. **Line ~201 uses only `regions.placeable_spaces[0]`** (the largest zone) for staging |
| `backend/app/services/room_analyser.py` | CV detection of floor, walls, windows, doors, **placeable (empty) spaces**, and blocked zones. `_detect_placeable()` uses a sliding window, then a large `MORPH_CLOSE` (~line 579) that **merges nearby open patches into one big zone**. It keeps at most **4** zones (`[:4]`, ~line 619) and labels **only the largest** zone (~line 150). All coordinates are **pixels** |
| `backend/app/services/aruco_detector.py` | Detects ArUco markers (DICT_4X4_50) and returns corners. A printed marker of known size can give real-world scale |
| `backend/app/services/huggingface_service.py` / `scene_pipeline.py` | Step 1 returns wall/door/window/furniture boxes. Step 2 (Groq) returns blocked/placeable zones. Step 3 (Gemini) refines them |
| `backend/app/services/recommendation_service.py` + `clip_service.py` | CLIP-based product recommendations |
| `backend/app/services/room_staging_service.py` + `background_remover.py` | 2D photo compositing of product cutouts. **It doesn't work well** because catalog images are full room stock photos, not isolated products (see `ROOM_STAGING_FEASIBILITY.md`). **Don't build the new feature on photo cutouts** |
| `backend/app/db/models.py` | `Product` table: `id, name, category, subcategory, price, tags, image_url, created_at`. **No dimensions yet** |
| `backend/app/db/seed.py` | Seeds products from `frontend/assets/images/<category>/<subcategory>/` |
| `backend/app/data/catalog.py` | Legacy static catalog (17 products). Keep it consistent if it's still used anywhere |
| `frontend/pages/scanner.html` + `assets/js/pages/scannerPage.js` | Upload page that shows analysis results and recommendations |

### Rules
- Match the existing code style: module docstrings, typed dataclasses and Pydantic models, single-responsibility services, typed exceptions in `core/exceptions.py`, and the same comment density.
- New AI or CV steps must be **non-fatal**, like the existing pipeline. Log a warning and degrade gracefully.
- **Don't change the existing `/api/upload` response in a breaking way.** Only add fields.
- Never modify or overwrite the user's original upload. Write derived files to `storage/processed/`.
- Add pytest tests in `backend/tests/` for every new service, and keep the existing tests passing.
- No secrets in code.

---

## 3. Design decisions already made

- **3D library:** Three.js loaded from a CDN via an `<script type="importmap">` (jsDelivr or unpkg), with `OrbitControls` from `three/addons`. No build step.
- **Units:** all 3D and layout data is in **meters** (1 Three.js unit = 1 m). The UI lets the user enter **ft or m**, and the backend converts.
- **3D reconstruction method:** "Tour Into the Picture" (box room from a single photo):
  1. The user drags **4 handles onto the back wall corners** of their photo. Handles are **pre-filled automatically** from `RoomAnalyser` and HF wall/floor results when possible, and the user only adjusts them.
  2. The backend computes the vanishing point, splits the photo into 5 surfaces (back wall, left wall, right wall, floor, ceiling), and rectifies each one with `cv2.getPerspectiveTransform` + `cv2.warpPerspective` into a flat texture.
  3. The frontend builds a W×L×H box and applies the textures.
  4. Walls the camera can't see, such as the wall behind the camera, get a plain color sampled from the visible walls.
- **Pixel → meter conversion:** use the floor homography from the back-wall corners plus the user's dimensions. If an ArUco marker is detected, use its known physical size to **cross-check** the user's dimensions and report the mismatch percentage. Don't override the user's values.
- **Furniture in 3D:** **Phase 1 uses real-size colored boxes** labeled with the product name and price. **Phase 2 (polish)** uses one free `.glb` model per subcategory, scaled to each product's dimensions. Store models in `frontend/assets/models/` and fall back to a box if a model fails to load.
- **Product dimensions:** add `width_cm`, `depth_cm`, `height_cm` to the `Product` model. Use **standard sizes per subcategory** (table below), with small per-product variation (for example ±10%, deterministic from the product id) so items in one subcategory aren't all identical. Seed and back-fill existing rows. Expose dimensions in the products API and in recommendations.
- **Fit / collision checks** run **in the browser** for instant feedback while dragging. The backend handles the initial automatic arrangement.
- **Manual zone editing is required:** the user can add, move, resize and delete empty zones on the 3D floor (top-down handles). Edited zones are used for auto-arrange and fit filtering.

### Standard dimensions per subcategory (W × D × H, cm)
| Category | Subcategory | W | D | H |
|---|---|---|---|---|
| Bedroom | beds | 160 | 210 | 100 |
| Bedroom | wardrobes | 150 | 60 | 210 |
| Bedroom | nightstands | 45 | 40 | 55 |
| Bedroom | vanities | 100 | 45 | 140 |
| Bedroom | chest_of_drawers | 90 | 45 | 95 |
| Living Room | sofas | 210 | 90 | 85 |
| Living Room | sectionals | 280 | 180 | 85 |
| Living Room | armchairs | 80 | 85 | 90 |
| Living Room | coffee_tables | 110 | 60 | 45 |
| Living Room | end_tables | 50 | 50 | 55 |
| Living Room | tv_stands | 160 | 45 | 55 |
| Dining Room | dining_tables | 180 | 90 | 75 |
| Dining Room | dining_chairs | 45 | 55 | 95 |
| Dining Room | bar_stools | 40 | 40 | 75 |
| Dining Room | kitchen_islands | 150 | 90 | 92 |
| Dining Room | sideboards | 160 | 45 | 85 |
| Office | desks | 120 | 60 | 75 |
| Office | office_chairs | 65 | 65 | 110 |
| Office | credenzas | 150 | 45 | 75 |
| Office | filing_cabinets | 45 | 60 | 100 |
| Outdoor | patio_dining_sets | 200 | 200 | 75 |
| Outdoor | chaise_lounges | 70 | 195 | 40 |
| Outdoor | adirondack_chairs | 75 | 90 | 95 |
| Outdoor | hammocks | 120 | 300 | 100 |

For beds, you may vary the size by name where it's obvious: single 90×200, double 140×200, queen 160×210, king 180×210.

---

## 4. Implementation phases

### Phase 1: Product dimensions
- Add `width_cm`, `depth_cm`, `height_cm` (Float, nullable=False with a default) to `db/models.py`, `seed.py` (from the table above) and `catalog.py` if it's still used.
- Back-fill existing DB rows with a small idempotent migration or startup step.
- Add the fields to `ProductOut` in `api/products.py` and to `RecommendationOut` in `api/upload.py`.
- Tests: every seeded product has positive dimensions, and the API returns them.

### Phase 2: Multiple empty-zone detection (`room_analyser.py`)
- Reduce or retune the `MORPH_CLOSE` merge kernel so separate open areas stay separate.
- Split large non-rectangular open regions into clean rectangles, using a greedy largest-inscribed-rectangle approach.
- Raise or remove the `[:4]` cap. Keep a minimum-size filter.
- Label **every** zone on the processed image ("Zone 1", "Zone 2", …).
- Give each zone a stable `id` (`Z1`, `Z2`, …).
- In `image_processor.py`, stop assuming only `placeable_spaces[0]`. Existing staging can keep using the largest zone, but all zones must be returned in `scene_analysis["zones"]`.
- Tests: a synthetic image with two clearly separated empty floor regions must return ≥ 2 zones.

### Phase 3: 3D room reconstruction (backend)
- New service `backend/app/services/room_3d_service.py`:
  - `suggest_corners(upload_id) -> list[[x, y]] * 4` from RoomAnalyser/HF results, with a sensible centered-rectangle fallback.
  - `build(upload_id, width_m, length_m, height_m, back_wall_corners) -> Room3DResult`:
    - validate the corners (convex quad, inside the image, sensible ordering)
    - compute the vanishing point and the 5 surface quads
    - warp each surface to a texture and save `{upload_id}_wall_back.jpg`, `_wall_left`, `_wall_right`, `_floor`, `_ceiling` in `storage/processed/`
    - compute the floor homography (image px → floor meters)
    - convert detected zones, doors and windows into meter coordinates on the floor or the correct wall
    - optional ArUco scale cross-check
- New router `backend/app/api/room3d.py`, wired in `main.py`:
  - `GET  /api/room3d/suggest/{upload_id}` → `{ "corners": [[x,y],...4], "image_url": "...", "image_size": [w,h] }`
  - `POST /api/room3d` with request:
    ```json
    { "upload_id": "a1b2c3", "unit": "ft", "width": 12, "length": 14, "height": 10,
      "back_wall_corners": [[310,180],[890,175],[905,560],[300,570]] }
    ```
    and response:
    ```json
    {
      "dimensions_m": { "width": 3.66, "length": 4.27, "height": 3.05 },
      "textures": { "back": "/processed/a1b2c3_wall_back.jpg", "left": "...", "right": "...",
                    "floor": "...", "ceiling": "...", "fallback_wall_color": "#d8d2c8" },
      "openings": [ { "type": "door", "wall": "left", "x": 0.8, "y": 0, "w": 0.9, "h": 2.1 } ],
      "zones": [ { "id": "Z1", "x": 0.4, "z": 1.2, "width_m": 2.1, "depth_m": 1.6,
                   "area_m2": 3.36, "against_wall": "left", "near": ["window"], "source": "auto" } ],
      "aruco_check": { "used": true, "scale_mismatch_pct": 6.5 }
    }
    ```
  - Coordinate convention (document it in the service docstring): origin at the back-left floor corner, +x toward the right wall, +z toward the camera, +y up.
- Raise typed errors for an unknown `upload_id`, invalid corners, or non-positive/unrealistic dimensions (for example, allow 1.5 m–20 m).
- Tests: warp output sizes, corner validation, unit conversion, zone px→m conversion on a synthetic homography.

### Phase 4: 3D viewer (frontend)
- New page `frontend/pages/room-view.html` (navbar and footer like the other pages) plus `assets/js/pages/roomViewPage.js` and `assets/css/room-view.css`.
- Add an entry point: a **"View my room in 3D"** button on the scanner results that opens `room-view.html?upload_id=...`.
- Step-by-step UI:
  1. **Dimensions form:** width, length, height, ft/m toggle.
  2. **Corner picker** (`components/cornerPicker.js`): the photo on a canvas with 4 draggable handles, pre-filled from `/api/room3d/suggest`, plus a short guideline ("drag the dots onto the 4 corners of the far wall").
  3. **3D view** (`components/room3dViewer.js`): the textured box at real size, OrbitControls, soft lighting, a reset-camera button, a toggle to switch between outside/orbit and inside (eye height ~1.6 m), and doors/windows outlined on the walls.
- API wrapper: `assets/js/api/room3dApi.js` (uses `apiClient.js`).
- Must work on desktop and be usable on mobile (touch orbit, responsive layout).

### Phase 5: Zones in 3D + manual zone editing
- Draw every zone as a semi-transparent green rectangle on the floor with its label and size (for example "Z2 · 2.1 × 1.6 m").
- **Zone edit mode** (`components/zoneEditor.js`):
  - add a zone (click-drag on the floor)
  - move a zone, and resize it with corner handles
  - delete a zone
  - zones are clamped inside the room and can't overlap doors or each other
  - user-created zones get `"source": "manual"`
- Keep zone state in one client-side layout state object (see Phase 7) so auto-arrange uses the edited zones.

### Phase 6: Auto-arrange furniture (backend)
- New service `backend/app/services/layout_service.py` and endpoint `POST /api/layout/auto`:
  - Input: `upload_id`, room dimensions in meters, zones (possibly user-edited), openings, an optional preferred category or subcategories, and optional `exclude_product_ids`.
  - Algorithm (greedy 2D packing with room rules):
    ```
    for each zone (largest first):
        candidates = products whose footprint + clearance fits the zone (try 0° and 90° rotation)
        rules:
          beds, wardrobes, chest_of_drawers, tv_stands, sideboards, credenzas, desks → must back against a wall
          nightstands → beside a placed bed if there is one
          keep ≥ 60 cm walking clearance in front of storage and around beds
          never place inside door swing or window-blocked areas
        score = CLIP similarity (existing recommendation_service) + fill ratio + rule bonus
        place the best one, subtract the used area, repeat while space remains
    ```
  - Output:
    ```json
    { "placements": [ { "placement_id": "f1", "product_id": 42, "name": "...", "subcategory": "beds",
                         "price": 75000, "zone_id": "Z1", "x": 1.1, "z": 0.0, "rotation_deg": 0,
                         "width_m": 1.6, "depth_m": 2.1, "height_m": 1.0 } ],
      "unfilled_zones": ["Z3"] }
    ```
  - Deterministic for the same input. Tests: an item never exceeds its zone or the room, no overlaps, wall rule respected, a too-small zone gets nothing.

### Phase 7: Interactive layout editor (frontend)
- `components/layoutEditor.js`: one state object `{ room, zones, placements }` that is the single source of truth, and re-renders the 3D scene from state.
- Render each placement as a real-size box (Phase 1 look) with a floating label (name + price).
- Interactions:
  - **Select** by click or tap, with a highlight.
  - **Drag:** raycast to the floor plane. The item follows the cursor, stays inside the room, and OrbitControls is disabled while dragging.
  - **Live fit feedback:** check bounding-box (`Box3`) overlap against other furniture, walls and openings. Green outline means valid, red means invalid, and dropping in an invalid spot snaps back to the last valid position.
  - **Rotate** 90° button.
  - **Delete** button.
  - **Replace / alternatives:** show same-subcategory products that fit the current footprint.
  - **Add:** `components/furniturePanel.js` side panel lists catalog products, filterable by category and by "fits selected zone" (uses dimensions). Click to add at a valid free spot, or drag into the room.
  - **Auto-arrange again** button calls `/api/layout/auto` with the current zones.
  - **Summary bar:** item count and total price, plus an "Add all to cart" button that uses the existing `components/cart.js`.
- Undo for the last action is a nice-to-have.

### Phase 8: Polish (only after Phases 1–7 work)
- `.glb` models per subcategory, scaled to dimensions, with box fallback. Use only free and properly licensed models (Poly Haven, Sketchfab CC0/CC-BY), and record the licenses in `frontend/assets/models/LICENSES.md`.
- Optional layout saving: a `RoomLayout` table (JSONB) plus `POST/GET /api/layout/{upload_id}`.
- Optional support for multiple photos (one per wall).

---

## 5. Acceptance criteria (demo checklist)

1. Upload a room photo on the scanner page, then click **View my room in 3D**.
2. Enter 12 × 14 × 10 ft. The corner handles appear pre-filled. Adjust them and continue.
3. A 3D room appears at the correct proportions with the photo's walls, floor and ceiling. It can be rotated and zoomed, and you can switch to the inside view.
4. **Two or more** green empty zones are shown with sizes in meters, when the photo has more than one empty area.
5. The user can add a new zone, resize one, and delete one.
6. **Auto-arrange** fills the zones with products that fit, and nothing overlaps or pokes through walls.
7. The user can drag an item (it turns red when invalid and snaps back), rotate it, delete it, replace it with an alternative, and add a new item from the panel.
8. The total price updates, and "Add all to cart" works.
9. The existing upload, scanner analysis, recommendations, store, cart and checkout still work. All old and new tests pass.

---

## 6. Known limitations (document these in a new `understand the project/ROOM_3D_LAYOUT.md`)
- A single photo can't see the wall behind the camera, so that wall uses a fallback color.
- Furniture already in the photo is flat, because it's part of the wall/floor texture.
- Dimensions come from the user, with ArUco as a cross-check. Zone sizes are estimates (about ±10–15%), which is why manual zone editing exists.
- Hidden floor behind furniture is treated as **not empty**. That's the safe default.
- Product visuals in 3D are boxes or generic models, not catalog photos (see `ROOM_STAGING_FEASIBILITY.md`).

## 7. How to work
- Work phase by phase. After each phase, run the backend tests (`cd backend && pytest tests/ -v`) and manually check the page, then summarize what changed.
- Update `README.md` (API endpoints table, project structure) and `understand the project/API.md` with the new endpoints.
- If something in this spec conflicts with the actual code, trust the code. Adapt, and note the deviation in your summary.
- Ask before adding heavy new dependencies (for example a new deep-learning model). Prefer OpenCV/NumPy solutions.
