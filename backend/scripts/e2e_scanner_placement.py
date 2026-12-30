"""Browser check of the scanner's 3D preview: scan a room, then exercise the Rotate 360 / Move toggles."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = "http://127.0.0.1:5500/pages/scanner.html"

_failures = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global _failures
    _failures += 0 if ok else 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def _find_key(obj, key: str):
    """First value stored under `key` anywhere in a JSON document."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        obj = list(obj.values())
    if isinstance(obj, list):
        for item in obj:
            found = _find_key(item, key)
            if found is not None:
                return found
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("photo", help="room photo to scan")
    parser.add_argument("--room", default="Living Room")
    parser.add_argument("--type", default="sofas", help="furniture subcategory")
    parser.add_argument("--out", default="e2e_shots", help="folder for screenshots")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        errors: list[str] = []
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))
        occlusion_calls: list[int] = []
        page.on("response", lambda r: "/api/occlusion" in r.url and occlusion_calls.append(r.status))
        uploads: list = []
        page.on("response", lambda r: r.url.endswith("/api/upload") and r.ok and uploads.append(r))

        print(f"Scanning {args.photo} as {args.room} / {args.type} ...")
        page.goto(SITE)
        page.wait_for_function("document.querySelectorAll('#furniture-category option').length > 1", timeout=120_000)
        page.select_option("#furniture-category", args.room)
        page.wait_for_function("!document.getElementById('furniture-type').disabled", timeout=60_000)
        page.select_option("#furniture-type", args.type)
        page.select_option("#budget-select", "99999999")
        page.set_input_files("#room-image", args.photo)
        page.click("#analyze-btn")
        page.wait_for_selector("#staged-mode-rotate:not([hidden])", timeout=300_000)
        page.wait_for_function("document.querySelector('.staged-model3d').loaded === true", timeout=120_000)
        page.wait_for_timeout(1500)

        stage = page.locator("#staged-stage")

        def camera() -> dict:
            return page.evaluate("""() => {
                const v = document.querySelector('.staged-model3d');
                const o = v.getCameraOrbit();
                return { attr: v.getAttribute('camera-orbit'), transform: v.style.transform,
                         phi: o.phi * 180 / Math.PI, fovAttr: parseFloat(v.getAttribute('field-of-view')),
                         fov: v.getFieldOfView() };
            }""")

        def piece_on_screen() -> tuple[float, float]:
            box = stage.bounding_box()
            m = re.search(r"translate\(([-\d.]+)%, ([-\d.]+)%\)", camera()["transform"])
            return (box["x"] + box["width"] * (0.5 + float(m[1]) / 100),
                    box["y"] + box["height"] * (0.5 + float(m[2]) / 100))

        def drag(x: float, y: float, dx: float, dy: float) -> None:
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + dx, y + dy, steps=15)
            page.mouse.up()
            page.wait_for_timeout(700)

        start = camera()
        check("viewer uses the solved elevation", abs(start["phi"] - float(start["attr"].split()[1][:-3])) < 0.01,
              f"{start['phi']:.2f} deg")
        photo_fov = _find_key(uploads[-1].json(), "camera_pose")["fov_deg"] if uploads else float("nan")
        check("viewer uses the photo's vertical field of view", abs(start["fov"] - photo_fov) < 0.05,
              f"{start['fov']:.2f} vs {photo_fov:.2f} deg")
        size = page.evaluate("""() => {
            const v = document.querySelector('.staged-model3d');
            const st = document.getElementById('staged-stage');
            const scale = parseFloat((v.getAttribute('scale') || '1').split(' ')[0]);
            const r = v.getCameraOrbit().radius;
            const viewW = 2 * r * Math.tan(v.getFieldOfView() * Math.PI / 360) * st.clientWidth / st.clientHeight;
            // getDimensions() already includes the scale attribute.
            return { scale, frac: v.getDimensions().x / viewW,
                     note: !document.getElementById('staged-size-note').hidden };
        }""")
        check("preview width is a comfortable share of the photo",
              0.149 <= size["frac"] <= 0.451 or size["scale"] == 1,
              f"{size['frac']:.0%} of the width at x{size['scale']:.2f}")
        check("size note shown exactly when resized", size["note"] == (abs(size["scale"] - 1) >= 0.01))
        stage.screenshot(path=str(out / "1_start.png"))

        x, y = piece_on_screen()
        drag(x, y, 150, 0)
        check("drag does nothing while toggles are off", camera()["attr"] == start["attr"])

        page.click("#staged-mode-rotate")
        box = stage.bounding_box()          # the click may have scrolled the page
        drag(box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.75, box["width"] / 4, 0)
        turned = camera()["attr"]
        check("Rotate turns the piece", turned != start["attr"], turned)
        stage.screenshot(path=str(out / "2_rotated.png"))

        page.click("#staged-mode-move")
        check("only one mode on at a time",
              page.get_attribute("#staged-mode-rotate", "aria-pressed") == "false")
        before = camera()["transform"]
        x, y = piece_on_screen()
        drag(x, y, -160, 40)
        check("Move moves the piece", camera()["transform"] != before, camera()["transform"])
        stage.screenshot(path=str(out / "3_moved.png"))
        page.wait_for_timeout(1500)
        check("move asked for a fresh occlusion layer", occlusion_calls == [200] * len(occlusion_calls)
              and len(occlusion_calls) >= 1, str(occlusion_calls))

        page.click("#staged-mode-move")
        page.click("#staged-reset")
        page.wait_for_timeout(1500)
        check("Reset returns to the start", camera()["attr"] == start["attr"])
        stage.screenshot(path=str(out / "4_reset.png"))

        if page.is_visible("#staged-floor-debug"):
            page.click("#staged-mode-rotate")
            page.click("#staged-floor-debug")
            check("floor grid switches the drag modes off",
                  page.get_attribute("#staged-mode-rotate", "aria-pressed") == "false")
            page.click("#staged-floor-debug")

        check("no console errors", not errors, "; ".join(errors[:3]))
        browser.close()

    print(f"\n{'All checks passed' if not _failures else f'{_failures} check(s) failed'} - screenshots in {out}/")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
