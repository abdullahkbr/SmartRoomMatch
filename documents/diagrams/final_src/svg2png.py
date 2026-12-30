import sys, pathlib
from playwright.sync_api import sync_playwright
src, out = sys.argv[1], sys.argv[2]
svg = pathlib.Path(src).read_text(encoding="utf-8")
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    page = b.new_page(viewport={"width": 2200, "height": 1600}, device_scale_factor=2)
    page.set_content(f"<html><body style='margin:0;background:#fff'>{svg}</body></html>")
    page.locator("svg").first.screenshot(path=out)
    b.close()
print("rendered", out)
