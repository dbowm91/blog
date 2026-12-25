"""Tests for the self-hosted comment captcha."""

from __future__ import annotations

import base64
import json

import altcha
import pytest

from app.services import captcha


SECRET = "test-captcha-secret"


@pytest.fixture
def enabled(monkeypatch):
    """Turn the captcha on with a known signing secret."""
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "altcha")
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_SECRET", SECRET)


def solve(challenge: dict) -> str:
    """Solve a challenge the way the browser does and return the payload."""
    signed = altcha.Challenge.from_dict(challenge)
    solution = altcha.solve_challenge(signed)
    assert solution is not None
    return altcha.Payload(signed, solution).to_base64()


def test_the_provider_is_off_by_default(monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "none")
    assert captcha.provider() == "none"
    assert captcha.enabled() is False


def test_an_unknown_provider_is_treated_as_off(monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "recaptcha")
    assert captcha.provider() == "none"
    assert captcha.enabled() is False


def test_a_captcha_that_is_off_verifies_every_payload(monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "none")
    assert captcha.verify("").verified is True


def test_a_missing_payload_does_not_verify(enabled):
    assert captcha.verify("").verified is False


def test_a_forged_payload_does_not_verify(enabled):
    challenge = captcha.create_challenge()
    forged = json.loads(base64.b64decode(solve(challenge)).decode())
    forged["challenge"]["parameters"]["cost"] = 1
    payload = base64.b64encode(json.dumps(forged).encode()).decode()
    assert captcha.verify(payload).verified is False


def test_a_payload_that_is_not_base64_does_not_verify(enabled):
    assert captcha.verify("not a payload").verified is False


def test_a_challenge_cannot_be_minted_without_a_secret(monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "altcha")
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_SECRET", "")
    with pytest.raises(captcha.CaptchaUnavailableError):
        captcha.create_challenge()


def test_an_enabled_captcha_without_a_secret_does_not_verify(monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "altcha")
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_SECRET", "")
    assert captcha.verify("anything").verified is False


def test_a_challenge_is_signed_and_expires(enabled):
    challenge = captcha.create_challenge()
    assert challenge["parameters"]["algorithm"] == "PBKDF2/SHA-256"
    assert challenge["parameters"]["expiresAt"]
    assert challenge["signature"]


def test_a_solved_challenge_verifies(enabled):
    payload = solve(captcha.create_challenge())
    assert captcha.verify(payload).verified is True


def test_a_payload_cannot_be_spent_twice(enabled):
    payload = solve(captcha.create_challenge())
    assert captcha.verify(payload).verified is True
    assert captcha.verify(payload).verified is False


def test_a_re_encoded_payload_cannot_be_spent_twice(enabled):
    payload = solve(captcha.create_challenge())
    assert captcha.verify(payload).verified is True
    decoded = json.loads(base64.b64decode(payload))
    variant = base64.b64encode(json.dumps(decoded, indent=1, sort_keys=True).encode()).decode()
    assert variant != payload
    assert captcha.verify(variant).verified is False


def test_a_cache_outage_does_not_refuse_a_challenge_that_was_paid_for(enabled, monkeypatch):
    """The proof of work is already paid for, so an outage must not refuse it."""

    def unreachable(*args, **kwargs):
        raise RuntimeError("the cache is unreachable")

    monkeypatch.setattr("app.cache.add", unreachable)
    payload = solve(captcha.create_challenge())
    assert captcha.verify(payload).verified is True


def test_the_challenge_answers_with_the_configured_algorithm(enabled, monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_ALGORITHM", "PBKDF2/SHA-512")
    challenge = captcha.create_challenge()
    assert challenge["parameters"]["algorithm"] == "PBKDF2/SHA-512"
