"""A signed, expiring preview of a shell skin.

The preview never changes the saved setting. The operator mints a link from
the admin skin picker; whoever opens it wears the skin for their own session
until the link expires or they stop the preview. The skin the site is saved
with is left exactly as it was.

The signature follows the house pattern for post previews: an HMAC over the
skin and the expiry under the application's secret key, compared in constant
time.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

from app.services.site_settings import SITE_SKINS

#: Every site-defined shell skin can be previewed on the public site.
PREVIEWABLE_SKINS: tuple[str, ...] = tuple(SITE_SKINS)

PREVIEW_TTL_SECONDS = 2 * 60 * 60

SESSION_KEY = "skin_preview"


def generate_token(skin: str, expires: int, secret_key: str) -> str:
    """Return the signed token for a preview of "skin" until "expires"."""
    message = f"{skin}:{expires}".encode()
    signature = hmac.new(secret_key.encode(), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(signature).decode().rstrip("=")


def verify_token(
    skin: str,
    token: str,
    expires: int,
    secret_key: str,
    now: int | None = None,
) -> bool:
    """Return True when the token signs this skin and has not expired."""
    if not token or not isinstance(expires, int):
        return False
    if expires <= (now if now is not None else int(time.time())):
        return False
    expected = generate_token(skin, expires, secret_key)
    return hmac.compare_digest(expected, token)


def read_session_preview(store: Any) -> dict[str, Any] | None:
    """Return the preview held in a session, if there is one that still holds.

    "store" is the session mapping. A preview that has expired, or that
    names a skin that cannot be previewed, is not a preview.
    """
    raw = store.get(SESSION_KEY)
    if not isinstance(raw, dict):
        return None
    skin = raw.get("skin")
    expires = raw.get("expires")
    if skin not in PREVIEWABLE_SKINS or not isinstance(expires, int):
        return None
    if expires <= int(time.time()):
        return None
    return {"skin": skin, "expires": expires}


def preview_expiry_text(expires: int) -> str:
    """Return the expiry as a short, readable time of day."""
    return time.strftime("%H:%M", time.localtime(expires))
