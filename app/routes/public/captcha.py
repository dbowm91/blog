"""The challenge endpoint for the comment captcha.

The widget on a post page asks this route for a challenge, solves it in the
browser, and posts the solution back with the comment. The route only
mints challenges; the verdict on a solution belongs to the service.
"""

from __future__ import annotations

import logging

from flask import jsonify
from flask.typing import ResponseReturnValue

from app import limiter
from app.middleware.rate_limit import CAPTCHA_CHALLENGE_LIMIT
from app.routes.public import public
from app.services import captcha

logger = logging.getLogger(__name__)


@public.route("/captcha/challenge")
@limiter.limit(CAPTCHA_CHALLENGE_LIMIT)
def captcha_challenge() -> ResponseReturnValue:
    """Mint a challenge for the comment captcha widget."""
    if not captcha.enabled():
        return jsonify({"error": "The comment captcha is not enabled."}), 404
    try:
        challenge = captcha.create_challenge()
    except captcha.CaptchaUnavailableError:
        logger.warning("The comment captcha is enabled but has no signing secret")
        return jsonify({"error": "The comment captcha is not configured."}), 503
    except Exception:
        logger.warning("The comment captcha could not mint a challenge", exc_info=True)
        return jsonify({"error": "The comment captcha is unavailable."}), 503
    response = jsonify(challenge)
    response.headers["Cache-Control"] = "no-store"
    return response
