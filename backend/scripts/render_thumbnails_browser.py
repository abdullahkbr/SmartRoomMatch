"""Render product thumbnails by screenshotting the real 3D viewer."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
MODELS_DIR = _FRONTEND / "assets" / "models"
#: Every folder of catalogue models. ABO models live apart from MODELS_DIR
#: because build_catalog.py rebuilds that folder from scratch.
MODEL_DIRS = (MODELS_DIR, _FRONTEND / "assets" / "models-abo")
OUT_DIR = _FRONTEND / "assets" / "thumbnails"

#: The frontend static server. The harness and the models are both served from
#: here, so one origin covers both and nothing needs CORS.
BASE_URL = "http://127.0.0.1:5500"
HARNESS = f"{BASE_URL}/tools/thumbnail-harness.html"

#: Rendered at 2x and downscaled, which anti-aliases edges for free.
SIZE = 512
SCALE = 2

#: A model that has not rendered within this long is reported and skipped
#: rather than stalling a run of sixty.
LOAD_TIMEOUT_MS = 90_000


def server_is_up() -> bool:
    try:
        with urlopen(HARNESS, timeout=5) as response:
            return response.status == 200
    except Exception:
        return False


def models(pattern: str | None, limit: int | None, missing_only: bool = False) -> list[Path]:
    found = sorted(p for root in MODEL_DIRS if root.exists() for p in root.rglob("*.glb"))
    if missing_only:
        # Adding a batch of models should not re-render, and so risk changing,
        # every thumbnail already in the store.
        found = [p for p in found if not (OUT_DIR / p.parent.name / f"{p.stem}.png").exists()]
    if pattern:
        needle = pattern.lower()
        found = [p for p in found if needle in p.stem.lower()]
    return found[:limit] if limit else found


def render_all(paths: list[Path]) -> tuple[int, list[str]]:
    from playwright.sync_api import sync_playwright

    done = 0
    failed: list[str] = []

    with sync_playwright() as playwright:
        # The installed Chrome is used rather than a downloaded Chromium: it is
        # already here, and it is what the site is viewed in anyway.
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport={"width": SIZE * SCALE, "height": SIZE * SCALE},
            device_scale_factor=1,
        )
        try:
            for index, path in enumerate(paths, 1):
                relative = path.relative_to(_FRONTEND).as_posix()
                url = f"{HARNESS}?model={quote('/' + relative)}"
                out_path = OUT_DIR / path.parent.name / f"{path.stem}.png"
                out_path.parent.mkdir(parents=True, exist_ok=True)

                started = time.time()
                try:
                    page.goto(url, wait_until="load", timeout=LOAD_TIMEOUT_MS)
                    page.wait_for_function(
                        "window.__thumbReady === true || window.__thumbError !== null",
                        timeout=LOAD_TIMEOUT_MS,
                    )
                    error = page.evaluate("window.__thumbError")
                    if error:
                        failed.append(f"{path.name}: {error}")
                        continue
                    page.locator("#viewer").screenshot(
                        path=str(out_path), omit_background=True,
                    )
                except Exception as exc:
                    failed.append(f"{path.name}: {type(exc).__name__}")
                    continue

                _downscale(out_path)
                done += 1
                print(f"  [{index:3}/{len(paths)}] {path.stem[:44]:46} {time.time() - started:5.1f}s")
        finally:
            browser.close()

    return done, failed


def _downscale(path: Path) -> None:
    """Halve the screenshot, which is the anti-aliasing step."""
    from PIL import Image

    with Image.open(path) as image:
        image.convert("RGBA").resize((SIZE, SIZE), Image.LANCZOS).save(path, "PNG")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pattern", nargs="?", help="only models whose name contains this")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--missing", action="store_true",
                        help="only render models that have no thumbnail yet")
    args = parser.parse_args(argv)

    if not server_is_up():
        print(
            f"the frontend server is not answering at {BASE_URL}.\n"
            "model-viewer loads the model over http, so start it first:\n"
            "  cd frontend && python -m http.server 5500 --bind 127.0.0.1"
        )
        return 1

    paths = models(args.pattern, args.limit, args.missing)
    if not paths:
        print(f"no models under {MODELS_DIR}")
        return 1

    print(f"rendering {len(paths)} model(s) through headless Chrome\n")
    started = time.time()
    done, failed = render_all(paths)

    elapsed = time.time() - started
    print(f"\n{done}/{len(paths)} rendered in {elapsed:.0f}s ({elapsed / max(1, len(paths)):.1f}s each)")
    print(f"output: {OUT_DIR}")
    if failed:
        print(f"\n{len(failed)} failed:")
        for line in failed:
            print(f"  {line}")
    return 0 if done else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
