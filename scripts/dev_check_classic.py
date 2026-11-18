"""Check the classic layout against the shell.

Usage:
    venv/bin/python scripts/dev_check_classic.py [output_dir]

Flips the site between the classic and the shell layout, captures the classic
pages, and puts the site back the way it found it.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")
DB = Path(__file__).resolve().parent.parent / "data" / "devlog.sqlite3"


def read_layout() -> str:
    with sqlite3.connect(DB) as connection:
        row = connection.execute("SELECT site_layout FROM site_settings").fetchone()
    return row[0] if row else "classic"


def write_layout(layout: str) -> None:
    with sqlite3.connect(DB) as connection:
        connection.execute("UPDATE site_settings SET site_layout = ?", (layout,))
        connection.commit()


def main() -> int:
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "../screenshots")
    out_dir.mkdir(parents=True, exist_ok=True)

    original = read_layout()
    print(f"the site starts on the {original!r} layout")

    write_layout("classic")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))

            for name, url in (
                ("classic-home", BASE + "/"),
                ("classic-projects", BASE + "/projects"),
                ("classic-project", BASE + "/projects/eggup"),
            ):
                page.goto(url, wait_until="networkidle")
                page.wait_for_timeout(400)
                page.screenshot(path=str(out_dir / f"{name}.png"), full_page=True)
                print(f"{name}.png")

            page.goto(BASE + "/", wait_until="networkidle")
            body_class = page.eval_on_selector("body", "el => el.className")
            scrolled = page.evaluate("() => window.scrollY")
            height = page.evaluate("() => document.documentElement.scrollHeight")
            print(f"body class: {body_class!r}")
            print(f"scrollHeight {height}, scrollY {scrolled}")
            print(f"page errors: {errors}")
            browser.close()
    finally:
        write_layout(original)
        print(f"the site is back on the {original!r} layout")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
