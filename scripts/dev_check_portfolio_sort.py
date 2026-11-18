"""Check the portfolio sort buttons and the project status column.

Usage:
    venv/bin/python scripts/dev_check_portfolio_sort.py

Prints the order of the first few rows after each sort, plus the status
column and the version shown on the first row. It is a check helper, not a
test.
"""

from __future__ import annotations

import os

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")


def rows(page):
    return page.eval_on_selector_all(
        ".portfolio-bom tbody tr",
        "els => els.map(el => el.dataset.portfolioName)",
    )


def main() -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(300)

        for key in ("recent", "stars", "name"):
            page.click(f'[data-portfolio-sort="{key}"]')
            page.wait_for_timeout(200)
            order = rows(page)
            active = page.eval_on_selector_all(
                ".portfolio-chip.is-active",
                "els => els.map(el => el.textContent.trim())",
            )
            print(f"{key:7s} active={active} first5={order[:5]}")

        page.click('[data-portfolio-sort="stars"]')
        page.wait_for_timeout(200)
        status = page.eval_on_selector_all(
            ".portfolio-bom-state",
            "els => els.map(el => el.textContent.trim())",
        )
        print("statuses:", status[:8])
        repo = page.eval_on_selector_all(
            ".portfolio-bom-repo",
            "els => els.map(el => el.textContent.trim())",
        )
        print("repos:", repo[:5])

        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
