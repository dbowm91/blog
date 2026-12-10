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

from app.services.site_settings import SITE_SKIN_MERIDIAN

#: The skins an operator can preview from the admin skin picker. A preview
#: can only be worn by a sheet that exists, so this list is where a new
#: previewable skin is added.
PREVIEWABLE_SKINS: tuple[str, ...] = (SITE_SKIN_MERIDIAN,)

#: How long a preview link stays open, in seconds. Two hours is long enough
#: to walk the site in both schemes and short enough that a link pasted into
#: a chat is not a key that outlives the conversation.
PREVIEW_TTL_SECONDS = 2 * 60 * 60

#: The session key that carries the visitor's running preview.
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
