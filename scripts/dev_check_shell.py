"""Drive the live server through the admin flow and check the shell chrome.

This is a manual-testing helper, not a test-suite entry point. It logs in
over HTTP, switches the site to the shell layout and the portfolio homepage,
then fetches the public pages and reports which shell markers came back.

The administrator's credentials come from the local ``.env`` file, so this
helper never carries a password of its own.
"""

from __future__ import annotations

import http.cookiejar
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
CSRF_RE_ALT = re.compile(r'value="([^"]+)"\s+name="csrf_token"')

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def credentials() -> tuple[str, str]:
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


def get(path: str) -> str:
    with opener.open(BASE + path) as response:
        return response.read().decode("utf-8", "replace")


def csrf_token(html: str) -> str:
    match = CSRF_RE.search(html) or CSRF_RE_ALT.search(html)
    if not match:
        raise SystemExit("no csrf_token found in the response")
    return match.group(1)


def post(path: str, fields: dict[str, str]) -> tuple[int, str]:
    data = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with opener.open(request) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def main() -> int:
    username, password = credentials()
    if not password:
        print("no ADMIN_PASSWORD in .env")
        return 1

    login_page = get("/admin/login")
    status, body = post(
        "/admin/login",
        {"username": username, "password": password, "csrf_token": csrf_token(login_page)},
    )
    if "/admin/login" in body and "Invalid" in body:
        print("LOGIN FAILED")
        return 1
    print(f"LOGIN OK (status {status})")

    settings_page = get("/admin/settings")
    token = csrf_token(settings_page)

    fields = {
        "csrf_token": token,
        "footer_text": "",
        "comments_enabled": "on",
        "footer_show_posts": "on",
        "footer_show_tags": "on",
        "show_pages_in_menu": "on",
        "show_projects_in_menu": "on",
        "projects_menu_label": "Projects",
        "homepage_kind": "portfolio",
        "homepage_target_id": "",
        "site_layout": "shell",
        "site_skin": "glass",
    }
    status, body = post("/admin/settings/site", fields)
    print(f"SAVE SETTINGS -> status {status}")
    if status != 200:
        print(body[:1500])
        return 1
    if "alert alert-error" in body or "error" in body.lower()[:2000]:
        print("possible validation error in response")

    checks = {
        "/": [
            ("body class public-shell", "public-shell"),
            ("shell-frame wrapper", "shell-frame"),
            ("tree navigator", "shell-tree"),
            ("toolbar", "shell-toolbar"),
            ("properties panel", "shell-properties"),
            ("status bar", "shell-statusbar"),
            ("command palette", "shell-palette"),
        ],
        "/projects": [
            ("portfolio eyebrow", "Portfolio"),
            ("projects heading", "<h2>Projects</h2>"),
            ("project table", "portfolio-bom"),
            ("focus areas in the toolbar", "shell-chip is-filter"),
            ("the focus areas filter", "data-portfolio-filter"),
            ("featured shortlist in the panel", "shell-featured-name"),
            ("project filter", 'id="shell-tree-filter"'),
            ("sort buttons", 'data-portfolio-sort="stars"'),
            ("maturity in the table", "portfolio-bom-state"),
        ],
        "/projects/eggup": [
            ("document title block", "project-sheet"),
            ("maturity in the title block", "project-sheet-dot"),
            ("version in the title block", "Version"),
        ],
        "absent": [
            ("no stats strip", "portfolio-stats"),
            ("no inventory heading", ">Inventory<"),
            ("no published state", ">published<"),
            ("no RSS label", ">RSS<"),
        ],
    }

    failures = 0
    for path, markers in checks.items():
        html = get(path) if path != "absent" else get("/projects")
        print(f"\n--- {path} (status {len(html)} bytes) ---")
        for label, needle in markers:
            found = needle in html
            expected = path != "absent"
            ok = found is expected
            print(f"  {'PASS' if ok else 'FAIL'}  {label}  ({needle!r})")
            if not ok:
                failures += 1

    print("\n" + ("ALL CHECKS PASSED" if failures == 0 else f"{failures} CHECK(S) FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
