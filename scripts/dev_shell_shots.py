"""Capture the shell chrome at desktop width in both colour schemes.

Usage:
    venv/bin/python scripts/dev_shell_shots.py [output_dir]

Writes PNGs:

    shell-dark.png       the portfolio landing, dark
    shell-light.png      the portfolio landing, light
    tools-dark.png       the sort toolbar above the inventory table, dark
    tools-light.png      the sort toolbar above the inventory table, light
    cards-dark.png       the project inventory table, dark
    cards-light.png      the project inventory table, light
    status-dark.png      the status bar close-up (subscribe), dark
    status-light.png     the status bar close-up (subscribe), light
    posts-dark.png       /posts with the blog sections in the right panel, dark
    posts-light.png      /posts with the blog sections in the right panel, light
    post-dark.png        a single post page, dark
    post-light.png       a single post page, light
    project-dark.png     a project page (document layout), dark
    project-light.png    a project page (document layout), light
    project-admin-dark.png  a project page as an administrator, dark
    drawer-dark.png      the navigator drawer on a narrow viewport, dark
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")
LANDING = f"{BASE}/"
PROJECT = f"{BASE}/projects/eggsearch"
POSTS = f"{BASE}/posts"
POST = f"{BASE}/post/sample-post-8"

VIEWPORT = {"width": 1440, "height": 900}


def shoot(pw, out_dir: Path) -> None:
    browser = pw.chromium.launch()
    try:
        for scheme in ("dark", "light"):
            ctx = browser.new_context(
                viewport=VIEWPORT,
                color_scheme=scheme,
                device_scale_factor=2,
            )
            ctx.add_init_script(f"localStorage.setItem('blog-color-scheme', {scheme!r});")
            page = ctx.new_page()

            page.goto(LANDING, wait_until="networkidle")
            page.wait_for_timeout(600)
            page.screenshot(path=str(out_dir / f"shell-{scheme}.png"))
            print(f"shell-{scheme}.png")

            page.locator(".portfolio-projects-tools").scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            page.screenshot(path=str(out_dir / f"tools-{scheme}.png"))
            print(f"tools-{scheme}.png")

            page.locator(".portfolio-bom").scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            page.screenshot(path=str(out_dir / f"cards-{scheme}.png"))
            print(f"cards-{scheme}.png")

            page.locator(".shell-statusbar").screenshot(path=str(out_dir / f"status-{scheme}.png"))
            print(f"status-{scheme}.png")

            page.goto(PROJECT, wait_until="networkidle")
            page.wait_for_timeout(600)
            page.screenshot(path=str(out_dir / f"project-{scheme}.png"))
            print(f"project-{scheme}.png")

            page.goto(POSTS, wait_until="networkidle")
            page.wait_for_timeout(600)
            page.screenshot(path=str(out_dir / f"posts-{scheme}.png"))
            print(f"posts-{scheme}.png")

            page.goto(POST, wait_until="networkidle")
            page.wait_for_timeout(600)
            page.screenshot(path=str(out_dir / f"post-{scheme}.png"))
            print(f"post-{scheme}.png")

            ctx.close()

        # The navigator is a drawer on a narrow viewport rather than a column.
        ctx = browser.new_context(
            viewport={"width": 820, "height": 900},
            color_scheme="dark",
            device_scale_factor=2,
        )
        ctx.add_init_script("localStorage.setItem('blog-color-scheme', 'dark');")
        page = ctx.new_page()
        page.goto(PROJECT, wait_until="networkidle")
        page.wait_for_timeout(600)
        page.click("#shell-nav-toggle")
        page.wait_for_timeout(500)
        page.screenshot(path=str(out_dir / "drawer-dark.png"))
        print("drawer-dark.png")
        ctx.close()

        # The project page as an administrator: the Feature button is only
        # there for an administrator, so it needs its own signed-in context.
        ctx = browser.new_context(
            viewport=VIEWPORT,
            color_scheme="dark",
            device_scale_factor=2,
        )
        ctx.add_init_script("localStorage.setItem('blog-color-scheme', 'dark');")
        page = ctx.new_page()
        _sign_in(page)
        page.goto(PROJECT, wait_until="networkidle")
        page.wait_for_timeout(600)
        page.screenshot(path=str(out_dir / "project-admin-dark.png"))
        print("project-admin-dark.png")
        ctx.close()
    finally:
        browser.close()


def _sign_in(page) -> None:
    """Sign the page in as the local administrator."""
    username, password = _credentials()
    page.goto(f"{BASE}/admin/login", wait_until="networkidle")
    page.fill('input[name="username"]', username)
    page.fill('input[name="password"]', password)
    page.click('button[type="submit"]')
    page.wait_for_load_state("networkidle")


def _credentials() -> tuple[str, str]:
    """Read the administrator's credentials from the local .env file."""
    values: dict[str, str] = {}
    env = Path(__file__).resolve().parent.parent / ".env"
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values.get("ADMIN_USERNAME", "admin"), values.get("ADMIN_PASSWORD", "")


def main() -> int:
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots")
    out_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        shoot(pw, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
