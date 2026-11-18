"""Check the shell's navigational surfaces on hover.

Usage:
    venv/bin/python scripts/dev_check_hover.py

Reports the text decoration and the background of the places the reader
points at: the tree entries, the toolbar chips and the places in the bar.
The reference highlights a place rather than underlining it.
"""

from __future__ import annotations

import os

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")

SURFACES = (
    (".shell-tree-item", "a tree entry"),
    (".shell-chip", "a toolbar chip"),
    (".public-shell .nav-links a", "a place in the bar"),
    (".breadcrumb a", "a breadcrumb"),
)


def main() -> int:
    failures = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(300)

        for selector, label in SURFACES:
            element = page.locator(selector).first
            if element.count() == 0:
                print(f"  SKIP  {label} ({selector}) — not on the page")
                continue
            element.hover()
            page.wait_for_timeout(150)
            style = element.evaluate(
                "el => { const s = getComputedStyle(el);"
                " return [s.textDecorationLine, s.backgroundColor, s.color]; }"
            )
            decoration, background, colour = style
            ok = decoration == "none"
            print(
                f"  {'PASS' if ok else 'FAIL'}  {label}: decoration={decoration}"
                f" background={background} colour={colour}"
            )
            if not ok:
                failures += 1

        # The scrollbar is drawn by the sheet, not by the browser.
        scrollbar = page.evaluate(
            "() => { const s = document.createElement('div');"
            " s.className = 'probe';"
            " return Array.from(document.styleSheets).length; }"
        )
        print(f"  sheets: {scrollbar}")

        browser.close()
    print("\n" + ("ALL CHECKS PASSED" if failures == 0 else f"{failures} CHECK(S) FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
