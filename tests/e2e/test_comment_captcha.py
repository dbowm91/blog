"""End-to-end coverage for the self-hosted comment captcha.

A captcha only earns its place when the widget this application serves can
solve a challenge this application mints, and when the server refuses a
comment that arrives without one. Both directions are driven here, in a
real browser, against the vendored widget.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.extensions import db
from app.models import Comment, Post, SiteSettings
from app.utils import utc_now

pytestmark = pytest.mark.e2e

SECRET = "e2e-captcha-signing-secret"

ACCEPTED = "Comment submitted and awaiting approval."
REFUSED = "Please complete the verification before posting your comment."


@pytest.fixture
def captcha_on(app):
    """Turn the comment captcha on for the server the browser talks to.

    The server runs in a thread of this process, so the provider and the
    signing secret are set on the module the service reads at request time.
    """
    from app import config_legacy

    provider = config_legacy.COMMENT_CAPTCHA_PROVIDER
    secret = config_legacy.COMMENT_CAPTCHA_SECRET
    config_legacy.COMMENT_CAPTCHA_PROVIDER = "altcha"
    config_legacy.COMMENT_CAPTCHA_SECRET = SECRET
    yield
    config_legacy.COMMENT_CAPTCHA_PROVIDER = provider
    config_legacy.COMMENT_CAPTCHA_SECRET = secret


@pytest.fixture
def post_with_comments(app):
    """A published post with its comments open."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous = settings.comments_enabled
        settings.comments_enabled = True
        slug = f"captcha-post-{uuid4().hex[:8]}"
        post = Post(
            title="Captcha post",
            slug=slug,
            body="A post that exists so the comment form can be driven. " * 8,
            published=True,
            published_at=utc_now(),
        )
        db.session.add(post)
        db.session.commit()

    yield slug

    with app.app_context():
        settings = SiteSettings.get_instance()
        settings.comments_enabled = previous
        db.session.commit()


@pytest.fixture
def local_app_server(app, app_server):
    """Base URL of the server this process starts for the captcha switch."""
    return f"http://{app.config['SERVER_NAME']}"


def fill_the_comment_form(page, name: str, email: str, content: str) -> None:
    """Type a comment into the form on the post page."""
    page.fill('.comment-form input[name="author_name"]', name)
    page.fill('.comment-form input[name="author_email"]', email)
    page.fill('.comment-form textarea[name="content"]', content)


def wait_for_the_message(page, message: str) -> None:
    """Wait for the answer the server gave the reader.

    The page turns the server's flash into a toast and removes the flash
    from the document, so the message is read from the text of the page.
    """
    page.wait_for_function(
        "expected => document.body.innerText.includes(expected)",
        arg=message,
        timeout=30_000,
    )


def test_the_widget_solves_a_challenge_and_the_comment_is_accepted(
    browser, local_app_server, app, captcha_on, post_with_comments
):
    """The vendored widget solves a minted challenge and the comment lands."""
    context = browser.new_context()
    console_errors: list[str] = []
    challenge_requests: list[str] = []
    try:
        page = context.new_page()
        page.on(
            "console",
            lambda message: (
                console_errors.append(message.text) if message.type == "error" else None
            ),
        )
        page.on("pageerror", lambda error: console_errors.append(str(error)))
        page.on(
            "request",
            lambda request: (
                challenge_requests.append(request.url)
                if "/captcha/challenge" in request.url
                else None
            ),
        )

        page.goto(f"{local_app_server}/post/{post_with_comments}", wait_until="networkidle")
        page.wait_for_selector("altcha-widget", timeout=10_000)

        fill_the_comment_form(
            page,
            "Hana Proof",
            "hana.proof@example.com",
            "A comment sent with a proof of work.",
        )
        page.click('.comment-form button[type="submit"]')
        wait_for_the_message(page, ACCEPTED)

        assert challenge_requests, "the widget never asked this server for a challenge"
        assert not [
            line
            for line in console_errors
            if "content security policy" in line.lower() or "altcha" in line.lower()
        ], console_errors
    finally:
        context.close()

    with app.app_context():
        stored = db.session.execute(
            db.select(Comment).filter_by(content="A comment sent with a proof of work.")
        ).scalar_one()
        assert stored.author_name == "Hana Proof"
        assert stored.approved is False


def test_a_comment_posted_without_a_solution_is_refused(
    browser, local_app_server, app, captcha_on, post_with_comments
):
    """A comment that arrives without a solved payload is turned away.

    The form is submitted directly, which bypasses the submit event the
    widget listens on, so no proof of work is ever produced.
    """
    context = browser.new_context()
    try:
        page = context.new_page()
        page.goto(f"{local_app_server}/post/{post_with_comments}", wait_until="networkidle")
        page.wait_for_selector("altcha-widget", timeout=10_000)

        fill_the_comment_form(
            page,
            "No Proof",
            "no.proof@example.com",
            "A comment posted without a proof of work.",
        )
        page.evaluate(
            "() => {"
            "  const form = document.querySelector('.comment-form');"
            "  const field = form.querySelector('input[name=\"altcha\"]');"
            "  if (field) { field.value = ''; }"
            "  form.submit();"
            "}"
        )
        wait_for_the_message(page, REFUSED)
    finally:
        context.close()

    with app.app_context():
        stored = db.session.execute(
            db.select(Comment).filter_by(content="A comment posted without a proof of work.")
        ).scalar_one_or_none()
        assert stored is None
