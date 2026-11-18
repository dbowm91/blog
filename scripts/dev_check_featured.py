"""Drive the live server through the featured shortlist and check it.

This is a manual-testing helper, not a test-suite entry point. It logs in over
HTTP, opens a project page as an administrator, and checks that:

  * the administrator sees the Feature button and a reader does not;
  * pressing it puts the project in the shortlist and pressing it again takes
    it out;
  * the shortlist in the properties panel follows the flag.

The administrator's credentials come from the local ``.env`` file, so this
helper never carries a password of its own.
"""

from __future__ import annotations

import http.cookiejar
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
CSRF_RE_ALT = re.compile(r'value="([^"]+)"\s+name="csrf_token"')

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

failures: list[str] = []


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


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{' — ' + detail if detail else ''}")
    if not ok:
        failures.append(label)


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


def featured_names(html: str) -> list[str]:
    return re.findall(r'shell-featured-name">([^<]*)', html)


def main() -> int:
    username, password = credentials()
    if not password:
        print("no ADMIN_PASSWORD in .env")
        return 1

    # A reader first: the button belongs to administrators alone.
    reader = get("/projects/eggsearch")
    check(
        "a reader is offered no Feature button",
        "project-feature-btn" not in reader,
    )

    login_page = get("/admin/login")
    status, body = post(
        "/admin/login",
        {"username": username, "password": password, "csrf_token": csrf_token(login_page)},
    )
    check("the administrator can sign in", "/admin/login" not in body, f"status {status}")

    page = get("/projects/eggsearch")
    check(
        "an administrator is offered the Feature button",
        "project-feature-btn" in page,
    )
    check(
        "the button carries the star glyph",
        "project-feature-btn" in page and "<svg" in page,
    )

    before = featured_names(get("/"))
    was_featured = "eggsearch" in before

    action = re.search(r'action="([^"]*?/feature)"', page)
    if not action:
        check("the button posts to the feature route", False)
        return 1

    status, body = post(action.group(1), {"csrf_token": csrf_token(page)})
    after = featured_names(get("/"))

    check(
        "pressing the button changes the shortlist",
        ("eggsearch" in after) is not was_featured,
        f"{before} -> {after}",
    )
    check(
        "the shortlist never grows past four",
        len(after) <= 4,
        f"{len(after)} featured",
    )

    # Put it back the way it was.
    post(action.group(1), {"csrf_token": csrf_token(get("/projects/eggsearch"))})
    restored = featured_names(get("/"))
    check("the shortlist is restored", restored == before, f"{before} -> {restored}")

    if failures:
        print(f"\nFAILED — {len(failures)} problems: {', '.join(failures)}")
        return 1

    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
