"""Check both layouts and the public routes after the patch.

Switches the site between the classic and the shell layout and reports
which chrome came back, then walks the public routes for status codes.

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


def get(path: str) -> tuple[int, str]:
    try:
        with opener.open(BASE + path) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def csrf_token(html: str) -> str:
    match = CSRF_RE.search(html) or CSRF_RE_ALT.search(html)
    if not match:
        raise SystemExit("no csrf_token found")
    return match.group(1)


def post(path: str, fields: dict[str, str]) -> int:
    data = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with opener.open(request) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def set_layout(layout: str, homepage_kind: str) -> None:
    _, page = get("/admin/settings")
    fields = {
        "csrf_token": csrf_token(page),
        "footer_text": "",
        "comments_enabled": "on",
        "footer_show_posts": "on",
        "footer_show_tags": "on",
        "show_pages_in_menu": "on",
        "show_projects_in_menu": "on",
        "projects_menu_label": "Projects",
        "homepage_kind": homepage_kind,
        "homepage_target_id": "",
        "site_layout": layout,
        "site_skin": "glass",
    }
    status = post("/admin/settings/site", fields)
    if status != 200:
        raise SystemExit(f"failed to save settings (status {status})")


def main() -> int:
    username, password = credentials()
    if not password:
        print("no ADMIN_PASSWORD in .env")
        return 1

    _, page = get("/admin/login")
    post(
        "/admin/login",
        {"username": username, "password": password, "csrf_token": csrf_token(page)},
    )

    failures = 0

    print("=== classic layout ===")
    set_layout("classic", "blog")
    _, home = get("/")
    classic_markers = {
        "no shell body class": "public-shell" not in home,
        "no tree navigator": "shell-tree" not in home,
        "no status bar": "shell-statusbar" not in home,
        "classic navbar present": '<nav class="navbar"' in home,
        "blog index content": "post" in home.lower(),
    }
    for label, ok in classic_markers.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failures += 1

    print("\n=== shell layout ===")
    set_layout("shell", "portfolio")
    _, home = get("/")
    shell_markers = {
        "shell body class": "public-shell" in home,
        "tree navigator": "shell-tree" in home,
        "toolbar": "shell-toolbar" in home,
        "properties panel": "shell-properties" in home,
        "status bar": "shell-statusbar" in home,
        "command palette": "shell-palette" in home,
        "portfolio landing": "portfolio-headline" in home,
    }
    for label, ok in shell_markers.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failures += 1

    print("\n=== public routes ===")
    routes = [
        "/",
        "/posts",
        "/projects",
        "/projects/codegg",
        "/projects/eggsearch",
        "/admin/login",
        "/rss",
        "/atom",
        "/sitemap.xml",
        "/robots.txt",
        "/health",
    ]
    for route in routes:
        status, html = get(route)
        ok = status == 200
        print(f"  {'PASS' if ok else 'FAIL'}  {route}  -> {status}  ({len(html)} bytes)")
        if not ok:
            failures += 1

    print("\n" + ("ALL CHECKS PASSED" if failures == 0 else f"{failures} CHECK(S) FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
