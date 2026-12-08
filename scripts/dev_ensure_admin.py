"""Make sure the local administrator account matches the local ``.env``.

This is a manual-testing helper, not a test-suite entry point. It reads
``ADMIN_USERNAME`` and ``ADMIN_PASSWORD`` from the local ``.env`` file, finds
that account — creating it if it is not there — and sets its password and its
administrator flag to match.

The password is set through the model rather than through
``app.services.operations.admin.create_admin()``, which enforces a
complexity policy meant for a real deployment: a local testing credential
should not have to satisfy it. The complexity check still guards every path
that creates an administrator for real.

The credentials live in the gitignored ``.env``, never in this file.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from app.config import AUTHOR_NAME  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import User  # noqa: E402
from sqlalchemy import select  # noqa: E402


def credentials() -> tuple[str, str]:
    """Read the administrator's credentials from the local .env file."""
    values: dict[str, str] = {}
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.exists():
        return "", ""
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values.get("ADMIN_USERNAME", ""), values.get("ADMIN_PASSWORD", "")


def main() -> int:
    username, password = credentials()
    if not username or not password:
        print("no ADMIN_USERNAME / ADMIN_PASSWORD in .env")
        return 1

    app = create_app()
    with app.app_context():
        user = db.session.execute(select(User).filter_by(username=username)).scalar_one_or_none()

        if user is None:
            user = User(username=username, is_admin=True)
            db.session.add(user)
            action = "created"
        else:
            action = "updated"

        user.is_admin = True
        user.set_password(password)

        # A post byline falls back to the username when the profile carries no
        # display name, and "admin" is not a name that belongs on a public post.
        if not (user.display_name or "").strip() and AUTHOR_NAME:
            user.display_name = AUTHOR_NAME

        # A locked or a failed account cannot be signed into, and a testing
        # credential should not carry the state of an earlier attempt.
        user.failed_login_count = 0
        user.locked_until = None

        db.session.commit()

        print(f"administrator '{username}' {action} — the password now matches .env")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
