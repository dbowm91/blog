"""The public half of a skin preview: wear the skin, or take it off.

The link that starts a preview is signed and expiring, so it can be pasted
into a chat and shown to somebody else. It changes nothing on the server:
the visitor's own session wears the skin, the saved skin stays as it is, and
the preview ends when the visitor stops it or the link expires.
"""

from __future__ import annotations

from typing import Any

from flask import abort, current_app, redirect, request, session, url_for
from flask.typing import ResponseReturnValue

from app import limiter
from app.middleware.rate_limit import PUBLIC_READ_LIMIT
from app.routes.public.posts import _safe_redirect_url
from app.services.skin_preview import (
    PREVIEWABLE_SKINS,
    SESSION_KEY,
    verify_token,
)


def register_skin_preview_routes(public: Any) -> None:
    """Register the skin preview routes on the public blueprint."""

    @public.route("/preview/skin/<skin>")
    @limiter.limit(PUBLIC_READ_LIMIT)
    def skin_preview(skin: str) -> ResponseReturnValue:
        """Wear a skin for this session, without changing the saved skin.

        The token signs the skin and the expiry under the application's
        secret key. A link that does not check out is not a preview, and it
        is answered with a 404 rather than with the skin.
        """
        token = request.args.get("token", "")
        try:
            expires = int(request.args.get("expires", ""))
        except (TypeError, ValueError):
            expires = 0

        if skin not in PREVIEWABLE_SKINS or not verify_token(
            skin, token, expires, current_app.config["SECRET_KEY"]
        ):
            abort(404)

        session[SESSION_KEY] = {"skin": skin, "expires": expires}
        return redirect(url_for("public.index"))

    @public.route("/preview/skin/stop", methods=["POST"])
    def skin_preview_stop() -> ResponseReturnValue:
        """Take the preview off and go back to the saved skin."""
        session.pop(SESSION_KEY, None)
        return redirect(_safe_redirect_url())
