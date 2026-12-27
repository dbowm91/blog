"""Self-hosted proof-of-work captcha for public comment submission.

The captcha is served and judged by this application. The widget is a
static file in this repository, the challenge is minted by a route in this
application, and the solution is verified in this process, so no reader's
request leaves the host and no third party is asked to judge who is human.

A challenge is a signed set of key derivation parameters. The browser
derives a key from them, finds the counter whose key starts with the
required prefix, and returns that key with the counter. Verification
checks the signature first, so an edited or forged challenge is refused
before any work is done, and then re-derives the key to confirm the
solution.

The proof of work costs a reader and a bot the same, which is the point:
it prices the form. It does not tell a person from a machine, so it does
not replace the moderation queue that every comment already passes
through.

The difficulty has two parts. The cost is how many rounds of the key
derivation one attempt costs, and the prefix is how many attempts the
browser is expected to make before its derived key starts with the
required prefix. A one-byte prefix takes about 256 attempts, so the
default asks for roughly 13 million rounds: a moment of a reader's
time, and the same price for a bot.

A payload stays valid until it expires, and the server does not track it,
so a verified payload is claimed once here and a second submission of the
same payload is refused.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import time
from dataclasses import dataclass

import altcha

logger = logging.getLogger(__name__)

PROVIDER_NONE = "none"
PROVIDER_ALTCHA = "altcha"
SUPPORTED_PROVIDERS = (PROVIDER_NONE, PROVIDER_ALTCHA)

DEFAULT_ALGORITHM = "PBKDF2/SHA-256"
DEFAULT_COST = 50000
DEFAULT_EXPIRY_SECONDS = 600

FORM_FIELD = "altcha"


class CaptchaUnavailableError(RuntimeError):
    """The captcha is enabled but cannot mint a challenge."""


@dataclass(frozen=True)
class CaptchaResult:
    """The verdict on a submitted captcha payload."""

    verified: bool
    reason: str = ""


def provider() -> str:
    """Return the configured provider, or none when it is not usable."""
    from app import config_legacy

    value = (config_legacy.COMMENT_CAPTCHA_PROVIDER or PROVIDER_NONE).strip().lower()
    return value if value in SUPPORTED_PROVIDERS else PROVIDER_NONE


def enabled() -> bool:
    """Whether a comment must carry a solved captcha."""
    return provider() != PROVIDER_NONE


def algorithm() -> str:
    """Return the key derivation algorithm the challenge is built on."""
    from app import config_legacy

    return config_legacy.COMMENT_CAPTCHA_ALGORITHM or DEFAULT_ALGORITHM


def cost() -> int:
    """Return the key derivation cost a browser has to pay."""
    from app import config_legacy

    value = config_legacy.COMMENT_CAPTCHA_COST or DEFAULT_COST
    return value if value > 0 else DEFAULT_COST


def expiry_seconds() -> int:
    """Return how long a challenge stays solvable."""
    from app import config_legacy

    value = config_legacy.COMMENT_CAPTCHA_EXPIRY_SECONDS or DEFAULT_EXPIRY_SECONDS
    return value if value > 0 else DEFAULT_EXPIRY_SECONDS


def secret() -> str:
    """Return the signing secret, or an empty string when none is set."""
    from app import config_legacy

    return config_legacy.COMMENT_CAPTCHA_SECRET or ""


def create_challenge() -> dict:
    """Mint a signed challenge for the widget to solve.

    Raises CaptchaUnavailableError when the captcha is enabled without a
    secret, because an unsigned challenge can never be verified.
    """
    key = secret()
    if not key:
        raise CaptchaUnavailableError("The comment captcha has no signing secret")
    challenge = altcha.create_challenge(
        algorithm=algorithm(),
        cost=cost(),
        hmac_secret=key,
        expires_at=int(time.time()) + expiry_seconds(),
    )
    return challenge.to_dict()


def verify(payload: str) -> CaptchaResult:
    """Return the verdict on a submitted captcha payload.

    A captcha that is not enabled verifies every payload, so the comment
    path stays the same whether the feature is on or off. A payload that
    is missing, forged, expired or already spent does not verify.
    """
    if not enabled():
        return CaptchaResult(verified=True)
    key = secret()
    if not key:
        logger.warning("The comment captcha is enabled but has no signing secret")
        return CaptchaResult(verified=False, reason="the captcha is not configured")
    if not payload:
        return CaptchaResult(verified=False, reason="no captcha was submitted")
    try:
        outcome = altcha.verify_solution(payload, key)
    except Exception:
        logger.warning("The comment captcha could not be verified", exc_info=True)
        return CaptchaResult(verified=False, reason="the captcha could not be verified")
    if not outcome.verified:
        return CaptchaResult(verified=False, reason=outcome.error or "the captcha was not solved")
    if not _claim(payload):
        return CaptchaResult(verified=False, reason="the captcha was already used")
    return CaptchaResult(verified=True)


def _payload_signature(payload: str) -> str | None:
    """Return the signed challenge signature a verified payload carries."""
    try:
        normalized = payload.replace("-", "+").replace("_", "/")
        padded = normalized + "=" * (-len(normalized) % 4)
        decoded = base64.b64decode(padded)
        data = json.loads(decoded)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    challenge = data.get("challenge")
    if not isinstance(challenge, dict):
        return None
    signature = challenge.get("signature")
    if isinstance(signature, str) and signature:
        return signature
    return None


def _claim_key(payload: str) -> str:
    signature = _payload_signature(payload)
    material = signature or payload
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
    return f"captcha:spent:{digest}"


def _claim(payload: str) -> bool:
    """Claim a verified payload, returning False when it was already spent.

    The cache is shared between workers in a production deployment. When it
    cannot be reached the payload is accepted, because the proof of work
    has already been verified and a reader should not lose a comment to a
    cache outage.
    """
    try:
        from app import cache

        return bool(cache.add(_claim_key(payload), "1", timeout=expiry_seconds()))
    except Exception:
        logger.warning("The captcha replay cache could not be used", exc_info=True)
        return True
