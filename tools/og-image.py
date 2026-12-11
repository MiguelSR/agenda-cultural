"""Draws the link-preview image from tools/og-image.html: `python tools/og-image.py dark site/og-riso-dark.png`."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

mode, out = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1200, "height": 630})
    pg.goto((Path(__file__).parent / "og-image.html").resolve().as_uri() + ("?dark" if mode == "dark" else ""))
    pg.evaluate("document.fonts.ready.then(() => 1)")
    pg.wait_for_timeout(500)
    pg.screenshot(path=out)
    b.close()
