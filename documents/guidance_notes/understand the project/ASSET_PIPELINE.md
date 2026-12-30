# 3D Furniture Library — Asset Pipeline

How SmartRoomMatch gets licensed, web-ready 3D furniture models into the catalogue,
and what is in the library today.

## Why a new source was needed

The original catalogue (151 products) lists 3D models that live only in the project's
**private** GitHub repository. Downloading them needs an interactive GitHub sign-in, so an
unattended download cannot fetch them: on this machine only 7 of the 151 GLB files are
present. The products still show (their thumbnails exist), but most have no 3D model locally.

## Source: Amazon Berkeley Objects (ABO)

| | |
|---|---|
| What | 7,953 glTF models of real products sold on Amazon, with listing metadata |
| Where | Public S3 bucket `amazon-berkeley-objects` (no account needed) |
| Licence | **CC BY 4.0**, read from the bucket's own `LICENSE-CC-BY-4.0.txt` and `README.md` |
| Credit | "Amazon.com" for the models; dataset authors listed on the credits page |
| Commercial use | Permitted, with attribution, a licence link and a note of changes |
| Scale | Real size in metres, Y up, front facing +Z, standing on Y = 0 |
| Dates | None in the data. Every model is labelled *contemporary design (release date not verified)* — nothing is claimed to be new |
| Prices | None in the data. Prices are a project estimate from type and footprint (`price_for`), the same rule as the original catalogue |

Other sources were considered: 3D-FUTURE needs a research application, and Sketchfab/CGTrader
need per-model licence checks and accounts. None were needed for the pilot.

## Pipeline — `backend/scripts/abo_pipeline.py`

Each stage is re-runnable and records its result in `backend/storage/abo/registry.json`.

```powershell
cd backend
venv\Scripts\python -m scripts.abo_pipeline index            # metadata (88 MB) -> candidates
venv\Scripts\python -m scripts.abo_pipeline select --ids B07..,B08..   # or --pilot / --per-type N
venv\Scripts\python -m scripts.abo_pipeline fetch            # resumable downloads, 3 at a time
venv\Scripts\python -m scripts.abo_pipeline optimize         # web GLB + Khronos validation
venv\Scripts\python -m scripts.render_thumbnails_browser --missing abo-
venv\Scripts\python -m scripts.abo_pipeline review abo-<id> approve --name "..."   # or reject --reason
venv\Scripts\python -m scripts.abo_pipeline manifest         # -> storage/abo_manifest.json + credits
venv\Scripts\python -m app.db.seed                           # adds new products only
venv\Scripts\python -m scripts.abo_pipeline report
```

One-time tool install for validation: `cd backend/tools/gltf && npm install` (pinned `@gltf-transform/cli` 4.2.1).

| Stage | What it does |
|---|---|
| index | Joins model metadata to listings, finds an English name, classifies by name (ABO's own `product_type` is unreliable), filters out children's/pet/accessory items, meshes outside 2k–400k faces, textures under 1024px and sizes implausible for the type, then scores contemporary vocabulary and neutral finishes |
| select | Hand-picked ids or per-type quotas. Skips colour variants (same vertex/face count) and the same product line in another size |
| fetch | HTTP Range resume, 4 retries with back-off, no retry on 401/403/404, GLB header and length check, SHA-256 duplicate check |
| optimize | Textures downscaled to 2048px (1536px if the file is still over 6 MB) and re-encoded as JPEG, or PNG where there is transparency; geometry copied unchanged; Khronos glTF validator must report 0 errors |
| review | A person looks at the rendered thumbnail; approve/reject, fix the name, type, material or style |
| manifest | Approved models -> `storage/abo_manifest.json` (read by `seed.py`) and `frontend/assets/data/model-credits.json` (read by `pages/credits.html`) |

gltf-transform's own texture step crashes on Windows ("colourspace: parameter space not set"),
so textures are re-encoded with Pillow; gltf-transform is used for validation only.

### Naming and attributes

Product names drop the retailer and product-line names (trademarks; CC BY also forbids implying
endorsement). Material and style come **only from the product title** — the listing's `material`
field says "stone" for one whole brand. Where the title does not state a material, the field is
left empty rather than guessed (e.g. "Grey Linen" is a colour name, not proof of linen fabric).

## Where things live

| Path | Kept in git? |
|---|---|
| `frontend/assets/models-abo/<type>/abo-*.glb` | yes — the web models (`build_catalog.py` wipes `assets/models/`, so they live apart) |
| `frontend/assets/thumbnails/<type>/abo-*.png` | yes |
| `backend/storage/abo/registry.json` | yes — per-asset source, licence, status, sizes, hashes |
| `backend/storage/abo_manifest.json` | yes |
| `backend/storage/abo/originals/`, `metadata/`, `candidates.json` | no — reproducible from the registry |

Database: four nullable columns were added to `products` — `material`, `style`, `source`,
`license` — by `seed.ensure_dimension_columns()`. Existing rows are unchanged.

## Pilot library (October 2026)

29 approved, 1 rejected (dated finish), 0 failed downloads, 0 validation errors.
Average web model 2.9 MB, largest 7.3 MB (rattan outdoor set; dense weave kept rather than
simplified). 990 MB of originals became 83 MB of web models.

| Room | Pieces |
|---|---|
| Living | 2 sofas, U-shaped and L-shaped sectionals, loveseat, 2 accent chairs, ottoman, 2 coffee tables, side table, media cabinet, bookcase |
| Bedroom | walnut king platform bed, velvet king bed, queen bed with storage drawers, nightstand, dresser, sliding-door and mirrored 4-door wardrobes |
| Dining | 2 dining tables, 2 dining chairs, sideboard |
| Office | writing desk, swivel office chair |
| Entryway / Outdoor | upholstered bench, rattan outdoor sectional set |

## Pakistani market notes (trend research, not provenance)

Inferred from the public category pages of Habitt and Interwood (October 2026); nothing was
copied. Commonly offered: L-shaped sofas and sofa sets with seat counts, sliding and built-in
wardrobes, dressing tables, bed sets, crockery units/sideboards, credenzas, nested tables,
ottomans and benches, bar stools, CEO/executive and ergonomic office chairs, oak and velvet
finishes. No model here is claimed to be Pakistani-made or locally available.

**Gaps for the next batch:** dressing tables (the classifier has no vanity rule yet, so ABO has not been searched for them),
crockery/display units (the one candidate was rejected), executive office chairs, nested
tables, bar stools (182 candidates available), more outdoor seating (ABO has very little).

## Full library (after expansion)

`select --expand` topped every type up to `EXPANSION_QUOTA`, rotating across styles so the
batch is not all mid-century, with farmhouse, traditional and industrial pieces only as a last
resort. Dressing tables and crockery units were added as types; headboard-only items, sectional
components and gaming chairs are excluded.

| | |
|---|---|
| Downloaded | 172 models (0 failed) — 4.1 GB of originals, git-ignored |
| Approved | 142 (all 0 validator errors) — 347 MB of web models, average 2.6 MB |
| Rejected on review | 30, each with its reason in the registry (dated styling, plain boxes, misfiled types, a broken-looking render) |
| Largest | 11 MB — an armchair whose detail is in the geometry, not the textures |

Materials are taken from the product title only and corrected on review; "walnut effect",
"oak effect", "marble-look" and "faux leather" are never sold as the real material.
