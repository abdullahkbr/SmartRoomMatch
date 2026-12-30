# SmartRoomMatch — working notes for Claude

FYP (COMSATS Abbottabad): a furniture store whose **room scanner** measures the free floor in a
photo and stands 3D furniture on it. FastAPI + PostgreSQL backend, vanilla-JS frontend.

**Read first:** `docs/dev-notes/README.md` (code map, coordinate frames, conventions, known issues,
change log). Human-facing docs are in `docs/guides/` (viva-oriented) — keep them in sync with behaviour.

## Run
```powershell
# backend (port 8000) — the user usually runs this with --reload
cd backend; .\venv\Scripts\Activate.ps1; uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# frontend (port 5500, no-cache)
cd frontend; python dev_server.py
```
Saving any `.py` under `backend/` restarts a `--reload` server; startup takes ~30 s (models), so
wait for `/api/products/categories` before driving the page.

## Test
```powershell
cd backend; venv\Scripts\python -m pytest -q                 # 1 known stale failure: test_rejects_too_small_image
venv\Scripts\python scripts\e2e_scanner_placement.py storage\uploads\<photo>.jpg   # browser check, both servers up
```
Playwright's own browser is NOT installed — use `channel="msedge"` (Edge ships with Windows).
Node is available for checking frontend maths (`node --check`, import ES modules directly).

## Rules that are easy to break
- **Never raise from `app/cv/*`** — return `None` and let the caller degrade. Every ML step is non-fatal.
- **`<model-viewer>` attributes:** numbers must be short (`toFixed(3)`); long decimals are silently
  rejected (elevation fell back to 180° = viewed from under the floor). Set `min/max-field-of-view`
  with `field-of-view`, or it clamps to 30°. See `frontend/assets/js/components/model3dStage.js`.
- **Coordinate frames** differ between marker and markerless poses — read
  `docs/dev-notes/frames-and-geometry.md` before touching pose, free space or placement.
- The shopper's filters (type, price, colour) are hard filters; only *measured* (marker) scale may
  remove a product for size. Estimated scale ranks and labels only.
- Frontend: one `fetch` wrapper (`api/apiClient.js`); escape all user text (`esc()`); bump the `?v=`
  query on an import when its module changes.
- Match the surrounding style: docstrings/comments explain **why**, named constants with `#:` docs.

## Git
Work on a feature branch; small commits, each one working on its own. The repo is ~6 GB of loose
GLB objects, so `git commit` can trigger a very slow auto-repack — don't block on it.
Line endings: files are LF in the working tree; CRLF warnings on commit are expected.
