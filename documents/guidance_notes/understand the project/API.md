# API: 3D Room View and Layout Endpoints

> The original `API.md` was removed upstream (commit `9dfb93c`, "remove docs folder"). This file documents the endpoints added for the 60% milestone. The existing endpoints are listed in the root `README.md`.

All lengths are in **metres**. The origin is the back-left floor corner, with +x toward the right wall, +y up and +z toward the camera. See `ROOM_3D_LAYOUT.md` §2.

Errors use the project's error envelope: `{"error": {"code", "message", "details"}}`.

---

## `GET /api/room3d/suggest/{upload_id}`
Returns pre-filled far-wall corners for the corner picker, in the analysed image's pixels.

```json
{ "corners": [[281.6, 108.0], [998.4, 108.0], [998.4, 432.0], [281.6, 432.0]],
  "vanishing_point": [640.0, 260.3],
  "image_url": "/uploads/a1b2…_original.jpg",
  "image_size": [1280, 720] }
```

| Error | Status | When |
|---|---|---|
| `upload_not_found` | 404 | unknown or expired scan |

## `POST /api/room3d`
Builds the textured 3D room.

```json
{ "upload_id": "a1b2…", "unit": "ft", "width": 12, "length": 14, "height": 10,
  "back_wall_corners": [[310,180],[890,175],[905,560],[300,570]],
  "vanishing_point": [600, 380] }
```

- `unit` is `"ft"` or `"m"`.
- `vanishing_point` is optional. Without it, the backend uses the detected horizon, or eye height on the far wall.

Response:

```json
{
  "dimensions_m": { "width": 3.658, "length": 4.267, "height": 3.048 },
  "textures": { "back": "/processed/a1b2…_wall_back.jpg?v=…", "left": "…", "right": "…",
                "floor": "…", "ceiling": "…", "fallback_wall_color": "#d8d2c8" },
  "openings": [ { "type": "door", "wall": "left", "x": 0.8, "y": 0, "w": 0.9, "h": 2.1 } ],
  "zones": [ { "id": "Z1", "x": 0.4, "z": 1.2, "width_m": 2.1, "depth_m": 1.6, "area_m2": 3.36,
               "against_wall": "left", "near": ["window"], "source": "auto" } ],
  "aruco_check": { "used": true, "scale_mismatch_pct": 6.5 },
  "camera": { "x": 1.8, "y": 1.5, "z": 6.1 },
  "vanishing_point": [600.0, 380.0],
  "coverage": { "back": 1.0, "left": 0.71, "right": 0.68, "floor": 0.55, "ceiling": 0.42 }
}
```

| Field | Meaning |
|---|---|
| `camera` | Where the photo was taken from (the inside view starts there) |
| `coverage` | Share of each texture the photo actually showed |
| `against_wall` | The wall a zone stands against, if any |
| `near` | Door or window types within 0.6 m of a zone |

| Error | Status | When |
|---|---|---|
| `upload_not_found` | 404 | unknown or expired scan |
| `invalid_corners` | 422 | not four points, outside the photo, not convex, or too small |
| `invalid_room_dimensions` | 422 | a size outside 1.5–20 m |

## `POST /api/layout/auto`
Fills the zones with furniture that fits. The result is deterministic for the same input.

```json
{ "upload_id": "a1b2…",
  "room": { "width": 3.66, "length": 4.27, "height": 3.05 },
  "zones": [ { "id": "Z1", "x": 0.4, "z": 1.2, "width_m": 2.1, "depth_m": 1.6 } ],
  "openings": [ { "type": "door", "wall": "left", "x": 0.8, "y": 0, "w": 0.9, "h": 2.1 } ],
  "category": "Bedroom", "subcategories": null, "exclude_product_ids": [] }
```

Response:

```json
{ "placements": [ { "placement_id": "f1", "product_id": 42, "name": "Arched Cane Bed",
                     "category": "Bedroom", "subcategory": "beds", "price": 159500,
                     "zone_id": "Z1", "x": 1.25, "z": 0.95, "rotation_deg": 0,
                     "width_m": 1.695, "depth_m": 1.767, "height_m": 1.175,
                     "model_url": "./assets/models/beds/arched-cane-bed.glb",
                     "image_url": "./assets/thumbnails/beds/arched-cane-bed.png" } ],
  "unfilled_zones": ["Z3"] }
```

- `x` and `z` are the **centre** of the footprint.
- `rotation_deg` is a quarter turn: 0 means the front faces +z (the camera), 90 means it faces +x.

## `POST /api/layout/{upload_id}` and `GET /api/layout/{upload_id}`
Saves and loads the editor's state, `{"layout": {"room": {...}, "zones": [...], "placements": [...]}}`. Each scan has one saved layout, and saving again replaces it. `GET` returns 404 `not_found` when nothing has been saved.

## Change to `POST /api/upload` (additive)
`scene_analysis.zones` lists every empty floor zone in the analysed image's pixels, largest first:

```json
"zones": [ { "id": "Z1", "x": 120, "y": 410, "w": 380, "h": 150, "area_px": 57000, "source": "auto" } ]
```
