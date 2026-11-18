"""Measure the widths of the bands on a project page.

Usage:
    venv/bin/python scripts/dev_measure_widths.py [url]

Prints one line per band: the selector, its border-box width and the width of
the column it sits in. It is a measurement helper, not a test.
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")

SELECTORS = (
    ".shell-main",
    ".project-doc",
    ".project-sheet",
    ".project-lede",
    ".project-repo-band",
    ".project-doc-body",
    ".project-features",
    ".project-feature-grid",
    ".project-pager",
)


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else f"{BASE}/projects/eggup"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(400)
        for selector in SELECTORS:
            box = page.locator(selector).first.bounding_box()
            if box is None:
                print(f"{selector:28s} (absent)")
                continue
            print(f"{selector:28s} x={box['x']:7.1f} w={box['width']:7.1f}")
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
