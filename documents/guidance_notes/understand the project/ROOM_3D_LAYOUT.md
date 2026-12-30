# 3D Room View, Multi-Zone Detection and Interactive Furniture Layout

This document covers the three capabilities added for the 60% milestone. It explains what each one does, how it works, and where its limits are.

1. **3D room view.** The shopper's own room is shown as a 3D box at real size, textured with their photo.
2. **Multiple empty zones.** Every empty floor area is detected, not just the largest one.
3. **Furniture that fits, plus editing.** Automatic arrangement uses real product sizes. The shopper can then move, rotate, delete, replace and add furniture, and add, move, resize or delete zones.

---

## 1. User flow

### 1a. On the scanner (the main flow)

The scanner shows the room in 3D in its own results; no separate page is opened.

1. **Room size (optional)** in step 2: width, length and ceiling height, in **Feet** or **Metres**.
   Switching the unit converts what is typed. Limits: floor 1.5–20 m each way, ceiling 2–6 m;
   zero, negative, non-numeric and out-of-range values are refused with a message, and width
   and length must be given together. Parsing lives in `assets/js/utils/roomSize.js` (tested by
   `node --test frontend/tests/roomSize.test.mjs`). The last size is remembered in the browser.
2. **Recommendations.** With a size, the upload sends it in metres (`room_width_m`,
   `room_length_m`, `room_height_m`, plus `room_unit`). The recommender drops any piece longer
   or wider than the room (either orientation) or taller than the ceiling, reports how many in
   `recommendation_filter.removed_room_size`, and echoes the size back as `room_size`.
3. **Your room in 3D** (`components/scanRoom3d.js`), below the 2D preview:
   - It needs a full size (ceiling too) because the room is built at real scale. Without one it
     asks for it and offers **Build my 3D room**; nothing is guessed.
   - The far wall is placed by the camera model; **Adjust far wall** shows the four corner
     handles on the photo in the same section, and **Rebuild 3D room** applies them.
     **Update room size** rebuilds at a newly entered size without rescanning.
   - Furniture: `POST /api/layout/auto` with `product_ids` = the recommendations, best first.
     Each empty zone gets one *different* recommended piece that fits it (largest zone gets the
     top pick); pieces whose 3D file is on disk are preferred over ones that would show as a
     box. Whole-room limits ("one sofa per room") are lifted here because the shopper chose the
     type; fit, walls, door swings and walkways still apply. Zones nothing fits stay empty and
     the status line says how many.
   - A list of the placed pieces with prices and **Add all to cart**.
   - **Empty spaces and what fits them**: every zone as *Empty Space 1, 2, …*. Choosing one
     lists the pieces that physically fit it (`POST /api/layout/recommend`), each with its
     size, price, fit reason and **Place in room** / **Add to cart**. The chosen furniture
     type is a hard filter unless the shopper ticks *Show any … furniture*. A zone nothing
     fits shows an empty list and the reason. Before a room size is given, the zones from
     the scan are listed in photo terms only, with a prompt for the size.
   - **Edit spaces in full editor** opens `room-view.html` with the scan, room type and
     size carried over.

### 1b. The full editor (`room-view.html?upload_id=…`)

Still available for redrawing zones and adding furniture by hand.

1. **Scanner:** a scan's id opens it as `room-view.html?upload_id=…&category=…` (optionally with
   `w_cm`, `l_cm`, `h_cm` to pre-fill the size).
2. **Room size:** width, length and ceiling height in **ft or m**, validated by the same
   `roomSize.js` rules as the scanner (floor 1.5–20 m, ceiling 2–6 m). Pre-filled from the URL
   or from the size last typed on the scanner (`localStorage` key `srm.roomSize`); never from
   a default. Switching units converts the typed values.
3. **Far wall:** drag the 4 gold dots onto the far wall's corners. They come pre-filled from the scan.
   - The green **VP** dot is the vanishing point, where the room's depth lines meet (usually at eye height).
   - Dashed guide lines show how the photo will be cut into the floor, ceiling and side walls.
4. **3D room:** the textured box appears at true proportions. Each zone is a green rectangle labelled `Z2 · 2.1 × 1.6 m` (or `6.9 × 5.2 ft`, in the shopper's unit). Auto-arrange runs once by itself.
   - **View toolbar** (above the 3D room, same on the scanner): *My room* (outside, the
     starting view), *Walk inside* (eye height 1.6 m, look around), *Top view* (plan),
     *Front view* (facing the far wall), *Side view*, and *Reset view*. Toggles: *Floor grid*
     (off by default; 50 cm or 1 ft squares), *Empty spaces*, *Furniture*, *Measurements* and
     *Clean view* (hides every overlay). Toggles change visibility only; hidden furniture keeps
     its place and cannot be dragged. *Help* opens a short guide; a one-line tip shows on the
     first visit only. Keyboard, with the 3D room focused: arrows turn, + / − zoom, 0 resets,
     Esc deselects.
   - **Selection card** (in the 3D view): a clicked piece shows its name, price, W × D × H in
     the shopper's unit (marked ≈ when the catalogue size is estimated), its space, whether it
     fits, and where its size comes from. A clicked highlighted space shows its size, area,
     free floor, what stands in it, and *See what fits this space*. × or Esc deselects.
   - **Furniture mode:** click to select, then drag to move. A green outline means the spot is valid; red means invalid, and the piece snaps back on release. Rotate turns it 90° (or press **R**). Delete (or press **Del**). Alternatives lists same-type products that fit the spot. The side panel adds products from the catalog.
   - **Zones mode:** switches to the top view. Drag on empty floor to draw a zone. Drag a zone to move it, drag a white corner handle to resize it, and use Delete zone to remove it.
   - **Auto-arrange room** (replaces everything), **Arrange selected space** (refills one zone,
     working around pieces elsewhere), **Reset spaces** (back to the detected zones), **Undo**,
     and **Save layout** (restored automatically when the shopper reopens the same scan with the
     same room size).
   - **Empty spaces and what fits**: the same per-zone list as the scanner; it re-queries
     whenever a zone is added, moved, resized or deleted.
   - **Needs attention**: pieces a zone edit left invalid (zone deleted or shrunk, overlap,
     door swing) are outlined red and listed with **Move to a free spot**, **Replace…** and
     **Remove**. Nothing invalid is kept silently.
   - Edited or drawn zones are relabelled `source: "manual"`, `dims_status: "user_adjusted"`
     (dashed tab), distinct from detected (`auto`) and assumed zones.
   - **Summary bar:** item count and total price, plus **Add all to cart**.

---

## 2. Coordinate convention (backend and frontend)

All 3D and layout data is in **metres**, and 1 Three.js unit = 1 m.

```
origin  back-left floor corner
+x      toward the right wall     (0 .. width)
+y      up                        (0 .. height)
+z      toward the camera         (0 .. length)
```

| Thing | Position means | Size fields |
|---|---|---|
| Zone | minimum corner `(x, z)` | `width_m` (along x), `depth_m` (along z) |
| Placement | centre of the footprint `(x, z)` | product `width_m / depth_m / height_m`, unrotated |
| Opening | `x` along its wall, `y` up from the floor | `w`, `h` |

**Opening `x`:** on the back wall it runs along +x. On the left and right walls it runs along +z, starting from the back corner.

**Rotation:** `rotation_deg` is a quarter turn about +y. At 0° the front faces +z (the camera), 90° faces +x, 180° faces −z and 270° faces −x. Because rotations are quarter turns only, every footprint is an axis-aligned rectangle.

---

## 3. How it works

### 3.1 Multiple empty zones (`room_analyser.py`, `cv/zones.py`)
- **Merge kernel:** the `MORPH_CLOSE` kernel dropped from 2 cells wide to ½ a cell. It now only seals the seams left by the sliding window's stride, so open areas on either side of an obstacle stay separate.
- **Rectangle splitting:** open floor is covered greedily by rectangles: take the largest all-free rectangle (exact histogram method), remove it, and repeat. An L-shaped area becomes two clean rectangles instead of one bounding box that overhangs furniture.
- **Limits:** the old 4-zone cap was raised to 12. Minimum area is 0.4 % of the frame, and a zone must be at least half a window cell wide.
- **Labels and IDs:** every zone is drawn on the processed image as "Zone 1", "Zone 2", … and carries a stable id `Z1`, `Z2`, … (Z1 is the largest).
- **Pipeline changes (`image_processor.py`):**
  - Free-space measurement now uses the whole open-floor mask instead of only zone 0.
  - All zones are returned in `scene_analysis.zones`.
  - Two files are saved for the 3D view: `{id}_free.png` (the free-floor mask) and `{id}_scan.json` (doors, windows, walls, floor box, marker corners, horizon, lens).

### 3.2 3D reconstruction ("Tour Into the Picture", `room_3d_service.py`)
1. **Assumption:** the far wall faces the camera (one-point perspective). The room's depth lines then meet at one vanishing point (VP), which is where the camera's optical axis hits the image.
2. **Solving the camera:** the far wall's width and height in pixels, compared with the user's W and H, give its scale in px/m. With the lens focal length (from EXIF, or a 65° default across the long side), that fixes:
   - `cz`, the camera's distance from the back wall: `cz = f / scale`
   - `cy`, its height: from the VP's position above the floor line
   - `cx`, its distance from the left wall
3. **Textures:** every texel of each surface (back, left, right, floor, ceiling) is projected into the photo and sampled with `cv2.remap`.
   - Texels the photo doesn't show (behind the camera, below the frame) are filled. Walls use the **median visible wall colour** (`fallback_wall_color`); the floor and ceiling use their own median colour.
   - Textures are 128 px/m, capped at 1024 px, and written to `storage/processed/{id}_wall_back.jpg`, `_wall_left`, `_wall_right`, `_floor` and `_ceiling`.
4. **Floor mapping:** the same camera maps image pixels to floor metres. The free mask is resampled into a 5 cm top-down grid over the room and split into rectangles again, this time in metres. A cell counts as free only if the photo shows it and the mask marks it free. Door-swing squares are removed before splitting.
5. **Openings:** each door or window box is assigned to the back, left or right wall by back-projecting it, then converted into metres along that wall. Doors always start at floor level.
6. **ArUco cross-check:** if a marker was detected, its corners are mapped to the floor and its measured side is compared with `MARKER_SIZE_CM`. The mismatch percentage is reported. The user's dimensions are **never** overridden.

### 3.3 Auto-arrange (`layout_service.py`)
The service packs furniture greedily onto the 2D floor plan:

```
for each zone (largest first):
    repeat while space remains (max 6 per zone, 24 per room):
        candidates = products whose footprint fits the zone (0/90°, wall pieces 0/90/180/270°)
        score      = 0.50·CLIP similarity + 0.35·(footprint / zone area) + 0.15 rule bonus − 0.20 if repeated
        best-scoring candidate with a valid spot is placed
```

**Rules:**
- **Against a wall:** beds, wardrobes, chests of drawers, TV stands, sideboards, credenzas, desks, bookshelves, kitchen sets, bars and consoles must have their back within 20 cm of a wall.
- **Nightstands:** go beside a placed bed (within 10 cm), or not at all when the room has a bed.
- **Walking space:** 60 cm is kept clear in front of storage and at the foot of beds.
- **Doors and windows:** nothing stands in a door's swing (a square as wide as the door). Pieces 1 m or taller stay 40 cm clear of windows.

**Determinism:** every ordering has a full tie-break (score, then product id, rotation, position), so the same input always gives the same layout.

**Similarity:** CLIP scores come from `RecommendationService.similarity_for_room(upload_id)`, which uses the room embedding remembered at upload. If the backend has restarted since the upload, similarity is neutral and ranking falls back to size and the rules.

### 3.3a Per-zone fit (`LayoutService.check_fit`, `recommend_for_zones`)
Each product is judged against one zone on its own, cheapest check first:

| Verdict | Meaning |
|---|---|
| `too_tall` | taller than the ceiling |
| `too_large_for_room` | footprint fits the room neither way round |
| `too_large_for_zone` | footprint fits the zone neither way round |
| `blocked` | fits the area, but no spot satisfies the wall / door-swing / window / walkway rules |
| `fits` / `fits_rotated` | a valid spot exists (at 0°/180°, or turned 90°) |

Only `fits*` are returned. Ranking: 0.50 · CLIP similarity + 0.35 · footprint/zone area +
0.15 if the size is trusted; at most 2 of one type and 6 per zone. Sizes marked `estimated`
are checked 5 % larger on every axis (`ESTIMATED_SIZE_MARGIN`). Products without three
plausible sizes (5–600 cm) are never offered as fitting; they are counted in `unknown_size`.
The store catalogue is not changed: this only filters suggestions.

### 3.3b Product dimension provenance (`app/data/dimensions.py`)
`products.dims_source` records where a size came from:

| Value | Source |
|---|---|
| `verified` | a reliable product specification |
| `model_measured` | measured from a true-scale model of the real product (Amazon Berkeley Objects) |
| `estimated` | the mesh was rescaled to its type's typical size (`scripts/build_catalog.py`) |
| `manual` | entered or corrected by an admin (`PATCH /api/admin/products/{id}` sets it) |

Migration: `ensure_dimension_columns()` (run at startup and by the seed) adds the nullable
column and backfills only rows with no provenance (ABO → `model_measured`, the rest →
`estimated`), so an admin correction is never overwritten. No rows are deleted. Admin sizes
are validated to 5–600 cm. Convention: cm on the product row, metres in every calculation.

### 3.3c Zone metadata and confidence
- `/api/upload` → `scene_analysis.zones`: `{id, x, y, w, h, area_px, area_frac, confidence,
  source, units: "px", dims_status: "estimated"}`. Confidence is a prior by detection path
  (0.6 for clear floor that passed every test, 0.3 for the bare-floor fallback).
- `/api/room3d` zones: `{…, units: "m", dims_status, confidence}`. Confidence is 0.3–0.9 from
  how many photo pixels support each m² of the zone (log scale, 1 000 → 30 000 px/m²), so far
  floor scores lower than near floor. Assumed zones are 0.2, the shopper's own zones 1.0.
- The zone cap is `Settings.MAX_EMPTY_ZONES` (default 12; env-configurable). Every zone that
  passes the size thresholds is returned up to it.

### 3.3d No furniture type: grouped suggestions for every space (`LayoutService.arrange_groups`)

The scanner no longer asks for a furniture type. The shopper picks the room and a budget (colour optional); the 3D section then asks `POST /api/layout/auto` with `mode: "groups"` and the room as `category`, and every suitable type is considered:

- **Catalogue:** the room's own types plus `ROOM_EXTRAS` (a desk and chair, an accent chair or a bookshelf suit a bedroom). Budget and colour are hard filters. Products without three plausible sizes are never placed.
- **Per zone** (seen floor first, largest first): the room's anchor types are tried in order (`ANCHORS_BY_ROOM`, e.g. bed → wardrobe → desk → chest for a bedroom; any other available type follows). The best-ranked anchor with a valid spot is placed, then its companions (`COMPANIONS`): two matching nightstands beside a bed, coffee and side table by a sofa, a chair in front of a desk facing it, four chairs round a dining table. A zone may take a second group while under 45 % of it is covered (`GROUPS_PER_ZONE`, `FILL_CAP`), so a big space gets a bed set *and* a wardrobe, a small one a single chair, a tiny one nothing.
- **Every piece** is checked against what is already reserved: earlier pieces, the walking space in front of beds and storage, door swings, windows, the room and the zone. Wall pieces back onto a wall; all four quarter turns are tried. One bed / one sofa-class piece per room; the same product repeats only as a matching pair (nightstands, chairs).
- **Estimated sizes** are checked 5 % larger but placed at their own size (never stretched); unseen floor takes only pieces under 1 m.
- **Ranking:** CLIP similarity to the scanned room, how well the piece suits the space, and whether its size is trusted. Fully deterministic (ties broken by id).
- **Empty zones** come back in `unfilled_zones` with a sentence in `zone_reasons` ("Nothing fits this 35 cm × 35 cm space: …").

This is a greedy candidate search, not an optimal packing: it does not try every combination, and an earlier choice can rule out a later one. It favours a sensible set over covering the floor.

**Interface.** Under the 3D room, "Suggested furniture, space by space": a summary (spaces, suggested items, total, spaces with nothing suitable), then each space with its size, item count and subtotal, and each piece with image, name, type, size, price and status (*Suggested · fits*, *Added by you*, or *Does not fit: …* after an edit) plus **Replace** (next piece of the same type that fits that spot) and **Remove**. "In cart" appears only after **Add all to cart**, which adds only pieces that currently fit. Everything reads the layout editor's state, so 3D, floor plan, info panel and list always agree. The full editor's **Auto-arrange room** and **Arrange selected space** use the same grouped mode.

`mode` defaults to `"fill"` (the original arranger), so existing callers are unchanged; `zone_reasons` is a new, additive response field.

### 3.4 Browser-side fit checks (`utils/layoutGeometry.js`)
While dragging, the browser runs the same rules on axis-aligned rectangles: inside the room, no overlap with other furniture, out of door swings, and (for a piece that belongs to a zone) wholly inside some zone. A piece may be dragged into another zone and is reassigned to it. `placementConflicts(state)` lists pieces that are invalid where they stand, with a reason. These checks give instant feedback; the backend re-checks fit for every recommendation and arrangement.

Zones are clamped inside the room and can't overlap each other or a door swing.

### 3.5 State and editing (`layoutEditor.js`)
- **Single source of truth:** one state object `{ room, openings, zones, placements }`. Every edit goes through `commit()`, which snapshots the state for undo (50 steps), applies the change and re-renders the scene from the state.
- **Auto-arrange input:** it always receives the zones exactly as shown, including the user's edits.
- **Furniture visuals:** each piece is first drawn as a real-size coloured box with a small wedge marking its front. If the product's `.glb` model loads, it replaces the box, scaled to the product's dimensions. The box stays behind as an invisible hit target, so pieces are easy to grab.

---

### 3.6 The 3D viewer and floor plan (`room3dViewer.js`, `floorPlan.js`, `roomInfoPanel.js`)

**Why the old view looked wrong** (diagnosed on scan `41dad50d…`, a 270 × 148 px empty bedroom):

| Symptom | Root cause | Fix |
|---|---|---|
| Thick grey "outer walls", photo looks recessed | The far-wall corners came from a camera formula (phone at the doorway, 1.4 m up, 65° lens) that ignored the photo. It put the wall base 43 px too low and the sides too wide, so the "back wall" texture held the whole photo and every other surface was 0 % covered and painted one flat grey. | `cv/back_wall.py` finds the far wall from the photo's own lines (base line, corner diagonals converging on the vanishing point, ceiling line) and is tried first; the formula is only the fallback. Coverage on that scan: floor 0 → 77 %, side walls 0 → 54–59 %. |
| Zone "not in photo" covering the floor | With the floor 0 % covered, all of it was "below the frame" and became one assumed zone. | Correct corners put the floor in the photo; only the real strip below the frame stays assumed (dashed, amber, "estimated, outside photo"). |
| No bed could fit a visibly empty floor | The free mask's edge sits 1–2 px short of the wall base; at the far wall 1 px ≈ 20–40 cm, so zones stopped 40 cm from every wall and wall-backed pieces never fitted. | `floor_free_grid` accepts cells within 2 px of free floor, **only within 0.6 m of a wall**; mid-room obstacles stay strict. |
| Flat grey blocks with hard edges on unseen parts | One global fill colour. | `fill_unseen`: each wall's unseen part takes that wall's own per-row median (baseboards, shading continue); floor/ceiling per-column. Pixels far from the surface's typical colour (windows, pictures, rugs) are excluded, so no object is ever copied. Seams are feathered. |
| Stripes on walls | Each wall's shell box had its inner face on the photo plane (z-fighting). | Shell inner faces sit 3 mm behind the photo faces. |
| Small room in a big canvas, odd angle | Fixed camera offsets. | Framing from the room's bounding sphere and the viewport's aspect (`roomViewMath.outsidePose`), re-framed on resize until the shopper moves the camera. |
| Window wall cut away | The camera stood on the window's side, and that wall was hidden. | The camera stands opposite the side wall with more photo content (coverage + openings). |
| Wardrobe in front of everything | Auto-arrange treated floor below the photo like seen floor. | Seen zones are filled first; assumed zones get only pieces under 1 m. |
| Furniture could be distorted | Models were scaled per axis to the catalogue box. | One uniform scale (the smallest axis ratio): true proportions, never larger than the size fit checks used. Base at y = 0. |
| Box placeholders looked like furniture | Solid boxes. | See-through dashed box, tagged "size box: no 3D model" (or "loading"). |
| Labels covered the furniture | Every piece always labelled at its centre. | Labels only on hover/selection, above the piece, with W × D × H; zone chips sit at the zone's corner. |
| 0.7 fps on the scanner page | Re-rendered a still scene every frame with a 2048 px soft shadow map, competing with other 3D previews. | On-demand rendering (`invalidate()`), 1024 px shadows: 60 fps in the same test. |

**Geometry.** Interior faces are exactly W × H × L metres (width → x, height → y, length → z); no parent group carries a scale. Walls are a 0.08 m shell outside the interior, closed at the corners, plus a floor slab. Photo faces are unlit (the photo has its own lighting); shells and furniture are lit by a hemisphere light and one shadow-casting sun; shadows land on a transparent catcher so the floor photo is not darkened.

**Views.** *My room* (outside): perspective, framed from bounds; any wall the camera is outside of is hidden (from the default front-quarter view: the front wall and the near side wall); ceiling hidden; width/length/height annotations on the camera's side. *Front* and *Side*: perspective from straight in front or from the outside view's side, 16° above the horizon, framed so every corner of the room and its dimension labels is on screen (`roomViewMath.presetPose`). *Inside*: perspective at eye height from the solved photo position; the shopper can look around (and up, to 40° above the horizon) but not move, so the camera never leaves the room. *Top*: a true orthographic camera, back wall at the top. Every preset moves the camera only; the scene is the same. Zoom +/−/reset buttons sit on the canvas. A preset or reset first spends any glide left from a drag, so it always lands exactly on its pose.

**Display layers** (`viewer.setLayer`): meshes are hidden through their group, HTML labels by a class on the label layer (CSS2DRenderer ignores parents' visibility). The floor grid lies at 4 mm, between the shadow catcher (2 mm) and the zones (6 mm), without depth writes, so nothing z-fights; its colour follows the floor photo's brightness. With the grid off, the room renders pixel-for-pixel as before. The controls, caption, help and card are `components/room3dControls.js`; they only read the viewer and editor, and write through `setView`, `setLayer` and `select`.

**One state, three views.** The 3D scene, the floor plan (an SVG in metres drawn from `editor.state` on every change, with the rectified floor texture under it) and the room-info panel all read the layout editor's `{room, zones, placements, openings}`. Dragging a piece in the plan calls `editor.moveTo`, which applies the same checks as a 3D drag (preview turns red when it would be refused) and commits once, so both views move together.

**Room info panel** shows only real data: the entered size, floor area and volume computed from it, each zone's area/size (marked *est.* unless set by the user), its status (seen / outside the photo / set by you) and how much of it is furnished, detected doors and windows ("None detected" when the analysis found none), and which surfaces the photo did not show.

**Manual check** (both servers up): open `room-view.html?upload_id=<scan>&w_cm=366&l_cm=366&h_cm=305&unit=ft`, *Next*, check the four dots sit on the far wall, *Build*. Expect: room fills the view, photo on back/side walls and floor, zones on the visible floor, pieces standing on the floor with real models; *Top* shows the same layout as the floor plan; dragging a piece in the plan moves it in 3D; a refused move turns red and explains why.

---

### 3.7 The layout on the photo, and its floor grid (`photoLayout.js`, `utils/photoProjection.js`)

> **Removed from the scanner page (kept for later).** The section titled **"Furniture placed in your photo"** is no longer shown: the 3D room shows the same furniture, and that is what shoppers use. Nothing was deleted except its markup; the code below is all still in place, just switched off.
>
> **To bring it back:**
> 1. In `frontend/assets/js/pages/scannerPage.js`, set `const SHOW_PHOTO_SECTION = true;` (top of the file).
> 2. In `frontend/pages/scanner.html`, replace the comment that mentions `#staged-section` (between `#room-readout` and `#scan-room3d`) with the markup under "Saved markup" below.
> 3. Bump `scannerPage.js?v=` in `scanner.html`.
>
> The files that drive it, all unchanged and unused while it is off: `components/photoLayout.js`, `utils/photoProjection.js` (also covered by `tests/photoProjection.test.mjs`), `model3dStage.js` (`bindLayoutModels` and the single-piece stage), `placementControls.js`, `utils/floorFrame.js`, and the `.staged-*` styles in `scanner.css`. The 2D-results fallback (one recommendation at a time over the photo) and the backend's floor-grid diagnostic image (`<id>_floorgrid.jpg`) belong to the same section.

<details>
<summary>Saved markup for <code>#staged-section</code> ("Furniture placed in your photo")</summary>

```html
      <div id="staged-section" class="staged-section hidden">
        <div class="results-header__text" style="margin-bottom:1rem;">
          <h2>Furniture placed in your photo</h2>
          <p id="staged-caption">Furniture placed in 3D on your floor.</p>
        </div>
        <figure id="staged-hero" class="staged-hero hidden">
          <div class="staged-stage-wrap">
            <div class="staged-stage" id="staged-stage">
              <img id="staged-room-img" class="staged-stage__room" alt="Your room" draggable="false" />
              <!-- The <model-viewer> 3D layer is inserted here at runtime. -->
              <!-- Whatever in the photo stands nearer than the furniture,
                   cut out and drawn back on top so the model does not appear
                   in front of a sofa it is actually standing behind. -->
              <img id="staged-occlusion" class="staged-stage__occlusion" alt="" aria-hidden="true"
                   draggable="false" hidden />
            </div>
            <!-- Fit against the free floor, shown over the render so a piece
                 that is too big is never mistaken for one that fits. -->
            <span id="staged-fit-chip" class="staged-fit-chip" hidden></span>
            <!-- Shown when an estimated-scale preview was resized to a
                 comfortable size, so the picture is not taken as exact. -->
            <span id="staged-size-note" class="staged-size-note" hidden>Preview size adjusted for viewing</span>
          </div>
          <div class="staged-toolbar">
            <!-- Drag modes: off until chosen, one at a time. Shown only when the
                 scan returned floor geometry to move the piece on. -->
            <button type="button" id="staged-mode-rotate" class="btn btn--outline btn--sm staged-mode"
                    aria-pressed="false" hidden>⟳ Rotate 360°</button>
            <button type="button" id="staged-mode-move" class="btn btn--outline btn--sm staged-mode"
                    aria-pressed="false" hidden>✥ Move</button>
            <button type="button" id="staged-rot-left" class="btn btn--outline btn--sm">Rotate left</button>
            <button type="button" id="staged-rot-right" class="btn btn--outline btn--sm">Rotate right</button>
            <button type="button" id="staged-reset" class="btn btn--outline btn--sm">Reset</button>
            <!-- Layout mode only: a fresh suggested set for every empty space. -->
            <button type="button" id="staged-auto" class="btn btn--outline btn--sm" hidden>Auto-arrange</button>
            <button type="button" id="staged-floor-debug" class="btn btn--outline btn--sm" hidden>Show floor grid</button>
          </div>
          <p id="staged-mode-hint" class="staged-mode-hint" role="status" hidden></p>
          <figcaption class="staged-hero__meta">
            <span class="staged-card__badge">In your room — 3D preview</span>
            <div class="staged-hero__row">
              <div>
                <h3 id="staged-hero-title"></h3>
                <p id="staged-hero-dims"></p>
                <p id="staged-hero-fit" class="staged-hero__fit" hidden></p>
                <p id="staged-hero-price" class="staged-hero__price"></p>
              </div>
              <div id="staged-feedback" class="fb-slot"></div>
              <button type="button" id="staged-add-cart" class="btn btn--primary btn--sm add-to-cart">
                Add to Cart
              </button>
            </div>
          </figcaption>
        </figure>
        <div id="staged-thumbs" class="staged-thumbs"></div>
      </div>
```

</details>


"Furniture placed in your photo" used to show the 2D recommendations one at a time through the scan's own camera pose. Once the 3D room has its suggested layout, it shows **that layout** instead: `scanRoom3d` publishes `layoutView()` (the layout editor's own state, the room camera, conflicts, zone reasons and select / rotate / reset actions) through `onLayout`, after every change, at most once a frame.

- **Projection.** The room response's `camera` now also carries the lens (`f`, `fy`, `image_w`, `image_h`), so the frontend projects room points with the exact formula the textures were warped with (`roomProjector`). The pieces, their footprints, the zones and the grid all land where the 3D room has them.
- **Pieces.** One `<model-viewer>` per piece on the photo (they share one renderer), each with the orbit of the photo camera relative to that piece (`orbitFor`), fitted inside its catalogue box and stood on its own base like the 3D room fits it, nearer pieces drawn over farther ones. When the far wall's shape disagrees with the typed width:height, the room camera has `f ≠ fy`; each layer is stretched by `f / fy` about the piece's standing point so it matches the photo's floor. A piece without a model is drawn as its dashed size box. A piece whose spot is outside the frame (an assumed zone below the photo) is **not drawn**: it is listed with "Outside photo".
- **List.** Thumbnails grouped by empty space, numbered as on the photo; the selected piece's size, type, zone, fit status, price, feedback and Add to Cart. Rotate left / right turn it a quarter turn through the editor's checks; Reset returns to the suggested layout. Move and drag-rotate (for the scan's single-piece pose) are hidden here; pieces are moved in the 3D room or on the plan.
- **Fallback.** With no layout (no room size, no zones, a failed build or an older backend), the section keeps its original single-piece behaviour.

**Arranging on the photo.**
- **Move** drags any piece across the floor. The grab offset is kept in photo pixels from where the piece stands, so it follows the pointer even when you grab it high up.
- **Rotate 360°** drags left or right to turn the selected piece to any angle, snapping to 5°. **Rotate left / right** turn it by 15°.
- The piece is previewed while dragging (its outline turns red where it cannot go) and committed on release through `editor.moveTo`, so the 3D room, the plan and both lists follow.
- **Reset** returns the selected piece to its suggested spot. **Auto-arrange** asks the arranger again for every current space (`scanRoom3d.suggestLayout`).
- Placing by hand is free (`checkPlacement(..., { free: true })`): walls, other pieces and door swings still apply, but a piece may leave the detected empty spaces, since they are estimates. It then has no zone and is listed under *Elsewhere in your room* with a note to check that the floor is clear. This applies to drags in 3D and on the plan as well.
- Any angle is allowed. A turned piece reserves the axis-aligned box around it (`footprintSize`), and the plan and the photo draw its true turned outline (`footprintCorners`). The backend's `fixed` placements do the same.

**Floor grid.** *Root cause of the blurry view:* the button swapped the photo for the backend's debug image `<id>_floor.jpg`, the same file name as the 3D room's rectified floor texture, so once the room was built the photo was replaced by a stretched, square, low-resolution floor texture, with the furniture hidden. Now:

- the debug image is written as `<id>_floorgrid.jpg` (fallback mode only);
- with a layout, the grid is thin SVG lines (`vector-effect: non-scaling-stroke`) every 1 ft or 0.5 m, projected through the room camera and clipped to the room's floor and to points in front of the camera. It draws on a layer **under** the furniture, with the room outline, the zones (dashed when assumed) and their ids. The photo, the renderer, the canvas size and the 3D room are untouched; toggling only redraws that SVG.

## 4. Files

| Layer | File | Role |
|---|---|---|
| Backend | `app/cv/zones.py` | Greedy rectangle cover of a free grid (pixels or metres) |
| | `app/services/room_analyser.py` | Separate zones, ids, every zone labelled |
| | `app/services/image_processor.py` | All zones in the response; saves `_free.png` / `_scan.json` |
| | `app/services/room_3d_service.py` | Camera solve, textures, zones/openings in metres, ArUco check |
| | `app/services/layout_service.py` | Greedy rule-aware auto-arrange |
| | `app/api/room3d.py`, `app/api/layout.py` | Endpoints (below) |
| | `app/db/models.py` | `RoomLayout` table (JSONB) for saved layouts |
| Frontend | `pages/room-view.html`, `assets/css/room-view.css` | The page |
| | `assets/js/pages/roomViewPage.js` | Step flow and panels |
| | `assets/js/components/cornerPicker.js` | Far-wall corner + VP handles |
| | `assets/js/components/room3dViewer.js` | Three.js scene: photo faces + wall shells, cutaway, outside/inside/orthographic top, annotations, on-demand rendering |
| | `assets/js/components/floorPlan.js` | SVG top view drawn from the live layout state; drag to move |
| | `assets/js/components/roomInfoPanel.js` | Room dimensions, info, zones, features |
| | `assets/js/utils/roomViewMath.js` | Framing, cutaway, uniform model scale, units (pure, Node-tested) |
| Backend | `app/cv/back_wall.py` | Far-wall corners and vanishing point from the photo's lines |
| | `assets/js/components/zoneEditor.js` | Zone draw / move / resize / delete |
| | `assets/js/components/layoutEditor.js` | State, furniture, drag/rotate/replace/add, undo |
| | `assets/js/components/furniturePanel.js` | Catalog side panel |
| | `assets/js/utils/layoutGeometry.js` | Pure fit, collision, zone-containment and conflict maths |
| | `assets/js/components/zoneRecommendations.js`, `assets/css/zone-recs.css` | Empty Space 1, 2, … and what fits each (scanner and editor) |
| | `assets/js/components/scanRoom3d.js` | The scanner's in-page 3D room |
| Backend | `app/data/dimensions.py` | Dimension provenance values, plausibility, margin |
| | `app/db/seed.py` | `dims_source` migration + backfill; seed sets it |
| | `assets/js/api/room3dApi.js` | API wrapper |
| Tests | `tests/test_zones.py`, `tests/test_room_3d.py`, `tests/test_layout_service.py`, `tests/test_zone_fit.py`, `tests/test_room_size_filter.py` | backend |
| | `tests/test_grouped_layout.py` | grouped suggestions: sets per zone, all zones, fit, clearances, pairs, reasons, API |
| | `tests/test_room_view_geometry.py` | far-wall detection, texture orientation and fill, floor mapping, unseen-zone rules |
| | `frontend/tests/roomSize.test.mjs`, `layoutGeometry.test.mjs`, `roomViewMath.test.mjs` | `node --test frontend/tests/*.test.mjs` |

## 5. Endpoints

| Method | URL | Description |
|---|---|---|
| `GET` | `/api/room3d/suggest/{upload_id}` | Pre-filled corners `[[x,y]×4]`, vanishing point, image URL and size, `corner_source` + `corner_confidence`, the scan's pixel `zones`, `detections` counts |
| `POST` | `/api/room3d` | Build the room: `{upload_id, unit, width, length, height, back_wall_corners, vanishing_point?, zones?}` → adds `input` (as typed), `coordinate_system`, `warnings` |
| `POST` | `/api/layout/auto` | `{upload_id, room, zones, openings, category?, subcategories?, exclude_product_ids?, product_ids?, zone_ids?, fixed?, mode?: "fill"|"groups", max_price?, color?}` → `{placements, unfilled_zones, zone_reasons}` |
| `POST` | `/api/layout/recommend` | `{upload_id, room, zones, openings, category?, subcategories?, per_zone?}` → `{zones: [{zone_id, recommendations, rejected, fitting_count, considered, unknown_size, reason}], note}` |
| `POST` | `/api/layout/{upload_id}` | Save `{layout: {room, zones, placements}}` |
| `GET` | `/api/layout/{upload_id}` | Load the saved layout (404 if none) |

**Errors** use the project's error envelope:

| Code | Status | When |
|---|---|---|
| `upload_not_found` | 404 | unknown or expired scan |
| `invalid_corners` | 422 | not four points, outside the photo, not convex, or too small |
| `invalid_room_dimensions` | 422 | outside 1.5–20 m, or an unknown unit |
| `invalid_zone` | 422 | a zone outside the room (5 cm tolerance) or a duplicate zone id |
| `image_processing_failed` | 502 | texture generation failed; the scan is intact, adjust corners or rescan |

**Example** — `POST /api/layout/recommend` (shape from a real scan; `<…>` values are placeholders):

```json
{"upload_id": "43e9…", "room": {"width": 3.66, "length": 3.66, "height": 3.05},
 "zones": [{"id": "Z1", "x": 0.4, "z": 1.0, "width_m": 1.45, "depth_m": 1.40}],
 "openings": [], "category": "Living Room"}
```
```json
{"zones": [{"zone_id": "Z1", "considered": 122, "fitting_count": 77,
            "rejected": {"too_large_for_zone": 45}, "unknown_size": 0, "reason": null,
            "recommendations": [{"product_id": "<id>", "name": "Tufted Loveseat With Tapered Legs",
              "width_cm": 143.0, "depth_cm": 86.8, "height_cm": "<cm>", "price": "<price>",
              "dims_source": "model_measured", "size_verified": true,
              "fit_status": "fits", "rotation_deg": 0,
              "fit_reason": "Fits, leaving 2 cm to spare.", "zone_id": "Z1", "…": "…"}]}],
 "note": "Space sizes are estimated from one photo and your room size; …"}
```

`POST /api/upload` now also returns `scene_analysis.zones: [{id, x, y, w, h, area_px, area_frac, confidence, source, units, dims_status}]` in image pixels. This is an additive field; nothing existing changed.

## 5a. Running and testing

```powershell
cd backend; .\venv\Scripts\Activate.ps1; uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
cd frontend; python dev_server.py                      # http://127.0.0.1:5500/pages/scanner.html
cd backend; venv\Scripts\python -m pytest -q          # 1 known stale failure: test_rejects_too_small_image
node --test frontend/tests/roomSize.test.mjs frontend/tests/layoutGeometry.test.mjs frontend/tests/roomViewMath.test.mjs
```
The `dims_source` column is added on the next backend start (or `python -m app.db.seed`).

---

## 6. Known limitations
- **The wall behind the camera** is never in the photo, so it uses a fallback colour sampled from the visible walls. Floor below the frame gets the floor's median colour.
- **Furniture already in the photo** is flat: it's part of the wall or floor texture.
- **The far wall must face the camera** roughly square-on (one-point perspective). A photo taken diagonally into a corner gives skewed side walls; the VP handle partly corrects this.
- **Dimensions come from the user.** ArUco is only a cross-check. Zone sizes depend on the floor mask and the marked corners, so they are estimates (about ±10–15 %), which is why manual zone editing exists.
- **Hidden floor is not empty:** floor behind furniture or outside the photo is treated as *not empty*. That's the safe default.
- **Furniture visuals** are real-size boxes, or the product's `.glb` model when it is on disk, not catalog photos (see `ROOM_STAGING_FEASIBILITY.md`). Original catalogue models live in `frontend/assets/models/` (`scripts/build_catalog.py`); the Amazon Berkeley Objects library (CC BY 4.0) lives in `frontend/assets/models-abo/` with per-model licences in `backend/storage/abo/registry.json` (see `ASSET_PIPELINE.md`).
- **One photo, approximate geometry.** Entering the room's width, length and ceiling height fixes the room's *scale*, not every pixel-to-metre mapping. The room is reconstructed from one image through the four far-wall corners: walls behind or beside the camera, floor hidden by furniture and anything outside the frame are estimated, and zone positions and sizes are approximate. The scanner says so under the 3D view.
- **Stated size vs measured floor.** The room-size filter uses the shopper's measurements as a hard limit (it is their room). Floor area estimated from the photo alone only ranks pieces; it never removes them (see `CLAUDE.md`).
- **Similarity after a restart:** CLIP similarity for auto-arrange only exists while the backend still remembers the scan (in memory, last 300 scans). After a restart, ranking uses size and rules only.
- **Far-wall detection needs a square-on view with visible edges.** It works on photos where the far wall's base line and the room's edge lines are visible (an empty or lightly furnished room photographed from the doorway). In furnished, open-plan or corner-on photos it declines (returns nothing) rather than guess, and the camera-model fallback is used: the shopper should check the four dots with **Adjust far wall**. A two-point (corner) view does not fit the one-box model at all.
- **Unseen surfaces are plain, not reconstructed.** The parts of walls, floor and ceiling the photo does not show take the colour profile of what it does show. Nothing is invented there, so they look plain; a learned single-image depth/layout model (e.g. HorizonNet-style layout estimation or a monocular depth network) would be the next step for photos taken off-axis.
- **Low-resolution photos stay soft.** A 270 px web image stretched over a 3.6 m wall is blurred; the textures cannot add detail the photo lacks.
- **No accuracy figure is claimed.** Nothing here has been validated against a set of measured rooms, so no percentage accuracy is stated for zones or placement.
- **Estimated product sizes** (`dims_source: estimated`, the original 151-piece catalogue) are a typical size for the type, not the manufacturer's; they are labelled *size estimated* and checked with a 5 % margin. `model_measured` sizes come from true-scale 3D models of real products, which is good evidence but not a spec sheet.
- **Placement accuracy depends on** image quality, perspective, detection quality, the far-wall corners and the room size entered.
- **Scans made before this change** have no `zones` in their saved scan metadata, so `GET /api/room3d/suggest` lists none for them; the 3D build still finds zones from the saved floor mask.
- **Cart quantities:** the cart holds one row per product, so "Add all to cart" adds each distinct product once, even if the layout has two of the same chair.
