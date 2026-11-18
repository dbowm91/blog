"""Drive the live server through the contact form and check it.

This is a manual-testing helper, not a test-suite entry point. It reads the
contact page, sends a submission, and reports what came back: that the form
is drawn, that a submission is kept, that a refusal says which field is
wrong, and that a refused submission keeps what the reader typed.

The accepted submission is a real message, so it is removed again afterwards:
a check script must not leave its test letters in the inbox it is checking.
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import ContactMessage  # noqa: E402
from sqlalchemy import select  # noqa: E402

BASE = os.environ.get("DEVLOG_BASE_URL", "http://127.0.0.1:5000")

# The address and the body the accepted submission uses. Together they are
# what identifies the test message, so that a message a real reader sent is
# never mistaken for one.
TEST_EMAIL = "reader@example.com"
TEST_MESSAGE = "Could you look at a protocol implementation?"

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
CSRF_RE_ALT = re.compile(r'value="([^"]+)"\s+name="csrf_token"')
FLASH_RE = re.compile(r'flash-message">([^<]*)</span>')

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

failures: list[str] = []


def get(path: str) -> tuple[int, str]:
    try:
        with opener.open(BASE + path) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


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


def flashes(html: str) -> list[str]:
    return [message.strip() for message in FLASH_RE.findall(html)]


def remove_test_messages() -> int:
    """Delete the messages this script sent, so the inbox is as it was."""
    app = create_app()
    removed = 0
    with app.app_context():
        messages = (
            db.session.execute(
                select(ContactMessage).filter_by(email=TEST_EMAIL, message=TEST_MESSAGE)
            )
            .scalars()
            .all()
        )
        for message in messages:
            db.session.delete(message)
            removed += 1
        if removed:
            db.session.commit()
    return removed


def main() -> int:
    status, page = get("/page/contact")
    check("the contact page answers", status == 200, f"status {status}")
    check("the form is drawn", 'name="message"' in page)
    check("the topics are offered", page.count("<option") >= 5)
    check("the author's details are there", "dbowm91@users.noreply.github.com" in page)
    check("the github accounts are there", "github.com/eggstack" in page)

    token = csrf_token(page)

    # A refusal: nothing filled in.
    status, body = post("/contact", {"csrf_token": token})
    errors = flashes(body)
    check("an empty submission is refused", status == 400, f"status {status}")
    check(
        "each missing field is named",
        len(errors) >= 4,
        f"{len(errors)} errors: {'; '.join(errors)}",
    )

    # A refusal that keeps what the reader typed.
    _, page = get("/page/contact")
    token = csrf_token(page)
    status, body = post(
        "/contact",
        {
            "csrf_token": token,
            "name": "A Reader",
            "email": TEST_EMAIL,
            "topic": "Consulting / review",
            "message": "A message worth keeping",
        },
    )
    check("the human box is required", status == 400, f"status {status}")
    check(
        "the refusal says why",
        any("human" in error for error in flashes(body)),
        "; ".join(flashes(body)),
    )
    check("the typed message came back", "A message worth keeping" in body)
    check("the typed name came back", 'value="A Reader"' in body)

    # A submission that is accepted.
    _, page = get("/page/contact")
    token = csrf_token(page)
    status, body = post(
        "/contact",
        {
            "csrf_token": token,
            "name": "A Reader",
            "email": TEST_EMAIL,
            "topic": "Consulting / review",
            "message": TEST_MESSAGE,
            "human": "1",
        },
    )
    check("a valid submission is accepted", status in (200, 302), f"status {status}")
    check(
        "the reader is thanked",
        any("Thanks" in message for message in flashes(body)),
        "; ".join(flashes(body)),
    )

    # The accepted message was a real one, so it goes back out of the inbox.
    removed = remove_test_messages()
    check("the test message was removed again", removed >= 1, f"{removed} removed")

    if failures:
        print()
        print(f"FAILED — {len(failures)} problems")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print()
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
