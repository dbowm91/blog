"""Tests for the comment captcha route and the comment it guards."""

from __future__ import annotations

import altcha
import pytest

from app.models import Comment
from app.services import captcha


SECRET = "test-captcha-secret"


@pytest.fixture
def enabled(monkeypatch):
    """Turn the captcha on with a known signing secret."""
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "altcha")
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_SECRET", SECRET)


def solve(challenge: dict) -> str:
    signed = altcha.Challenge.from_dict(challenge)
    solution = altcha.solve_challenge(signed)
    assert solution is not None
    return altcha.Payload(signed, solution).to_base64()


def test_the_challenge_route_is_closed_when_the_captcha_is_off(client):
    response = client.get("/captcha/challenge")
    assert response.status_code == 404


def test_the_challenge_route_answers_with_a_signed_challenge(client, enabled):
    response = client.get("/captcha/challenge")
    assert response.status_code == 200
    challenge = response.get_json()
    assert challenge["parameters"]["algorithm"] == "PBKDF2/SHA-256"
    assert challenge["signature"]
    assert response.headers["Cache-Control"] == "no-store"


def test_the_challenge_route_reports_a_missing_secret(client, monkeypatch):
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_PROVIDER", "altcha")
    monkeypatch.setattr("app.config_legacy.COMMENT_CAPTCHA_SECRET", "")
    response = client.get("/captcha/challenge")
    assert response.status_code == 503


def test_a_comment_without_a_captcha_is_refused(client, db, sample_post, enabled):
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "Great post!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Please complete the verification" in response.data
    assert db.session.execute(db.select(Comment)).scalar_one_or_none() is None


def test_a_comment_with_a_solved_captcha_is_accepted(client, db, sample_post, enabled):
    challenge = client.get("/captcha/challenge").get_json()
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "Great post!",
            captcha.FORM_FIELD: solve(challenge),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Comment submitted" in response.data
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.author_name == "Test Author"
    assert comment.approved is False


def test_a_field_error_does_not_spend_the_readers_proof_of_work(client, db, sample_post, enabled):
    """A typo in the form must not cost the reader their proof of work.

    The comment is checked for its own mistakes before the captcha is
    judged, so the same solved payload can be posted again.
    """
    challenge = client.get("/captcha/challenge").get_json()
    payload = solve(challenge)
    refused = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "not-an-email",
            "content": "Great post!",
            captcha.FORM_FIELD: payload,
        },
        follow_redirects=True,
    )
    assert b"valid email address" in refused.data
    assert db.session.execute(db.select(Comment)).scalar_one_or_none() is None

    accepted = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "Great post!",
            captcha.FORM_FIELD: payload,
        },
        follow_redirects=True,
    )
    assert b"Comment submitted" in accepted.data
    assert db.session.execute(db.select(Comment)).scalar_one().author_name == "Test Author"


def test_a_comment_form_carries_the_widget_when_the_captcha_is_on(client, sample_post, enabled):
    response = client.get(f"/post/{sample_post.slug}")
    assert response.status_code == 200
    assert b"altcha-widget" in response.data
    assert b"/captcha/challenge" in response.data


def test_a_comment_form_has_no_widget_when_the_captcha_is_off(client, sample_post):
    response = client.get(f"/post/{sample_post.slug}")
    assert response.status_code == 200
    assert b"altcha-widget" not in response.data
