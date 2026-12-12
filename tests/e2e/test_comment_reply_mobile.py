"""End-to-end coverage for the reader reply form at phone width.

The reply form is the only part of the comments block a reader types into, and
it is inserted into a thread that has already indented twice. At 390px the
question is not whether the page loads but whether the form, its fields and the
thread around it stay inside the screen and stay wide enough to use.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.extensions import db
from app.models import Comment, Post, SiteSettings
from app.utils import utc_now

pytestmark = pytest.mark.e2e

PHONE_WIDTH = 390
PHONE = {"width": PHONE_WIDTH, "height": 844}

FIT_JS = """() => {
  const box = (el) => {
    const rect = el.getBoundingClientRect();
    return { left: rect.left, right: rect.right, width: rect.width, height: rect.height };
  };
  const form = document.querySelector('.comment-reply-form');
  const fields = [
    ...form.querySelectorAll('input:not([type="hidden"]):not(.hidden-field), textarea, button'),
  ];
  return {
    viewport: window.innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
    form: box(form),
    fields: fields.map((field) => ({ tag: field.tagName, ...box(field) })),
    replies: [...document.querySelectorAll('.comment-replies')].map(box),
    links: [...document.querySelectorAll('.comment-reply-link')].map(box),
  };
}"""


@pytest.fixture
def phone_thread(app):
    """A three-level thread, with the middle comment as the reply target."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous = settings.comments_enabled
        settings.comments_enabled = True
        slug = f"phone-thread-{uuid4().hex[:8]}"
        post = Post(
            title="Phone thread",
            slug=slug,
            body="A post that exists so the reply form can be measured. " * 8,
            published=True,
            published_at=utc_now(),
        )
        db.session.add(post)
        db.session.commit()

        def add(name, content, parent_id=None, approved=True):
            row = Comment(
                post_id=post.id,
                parent_id=parent_id,
                author_name=name,
                author_email=f"{name.lower().replace(' ', '.')}@example.com",
                content=content,
                approved=approved,
            )
            db.session.add(row)
            db.session.commit()
            return row.id

        root = add("Ada Root", "The root comment.")
        middle = add("Ben First", "A reply to the root.", parent_id=root)
        deep = add("Cara Second", "A reply to the reply.", parent_id=middle)

    yield {"slug": slug, "root": root, "middle": middle, "deep": deep}

    with app.app_context():
        settings = SiteSettings.get_instance()
        settings.comments_enabled = previous
        db.session.commit()


def test_the_reply_form_fits_a_phone_screen(browser, app_server, phone_thread):
    """The form, its fields and the thread around it stay inside 390px."""
    page_url = f"{app_server}/post/{phone_thread['slug']}?reply_to={phone_thread['middle']}"
    context = browser.new_context(viewport=PHONE)
    try:
        page = context.new_page()
        page.goto(page_url, wait_until="networkidle")
        page.wait_for_selector(".comment-reply-form", timeout=10_000)

        fit = page.evaluate(FIT_JS)

        assert fit["viewport"] == PHONE_WIDTH, fit
        assert fit["scrollWidth"] <= PHONE_WIDTH, fit
        assert fit["form"]["left"] >= 0, fit
        assert fit["form"]["right"] <= PHONE_WIDTH, fit
        assert len(fit["fields"]) == 4, fit
        assert [field["tag"] for field in fit["fields"]] == [
            "INPUT",
            "INPUT",
            "TEXTAREA",
            "BUTTON",
        ], fit
        for field in fit["fields"]:
            assert field["left"] >= 0, field
            assert field["right"] <= PHONE_WIDTH, field
            if field["tag"] == "BUTTON":
                assert field["width"] >= 100, field
                assert field["height"] >= 32, field
            else:
                assert field["width"] >= 240, field
        for reply_box in fit["replies"]:
            assert reply_box["right"] <= PHONE_WIDTH, reply_box
        for link in fit["links"]:
            assert link["right"] <= PHONE_WIDTH, link
            assert link["height"] >= 16, link

        heading = page.text_content(".comment-reply-heading")
        assert "Replying to" in heading and "Ben First" in heading, heading
        assert page.is_visible(".comment-reply-heading a")

        deep_reply = page.locator(f"#comment-{phone_thread['deep']} .comment-reply-link")
        assert deep_reply.count() == 0
    finally:
        context.close()


def test_a_reply_can_be_tapped_and_posted_on_a_phone(browser, app_server, app, phone_thread):
    """Tapping Reply opens the form, and the reply lands under its parent."""
    context = browser.new_context(viewport=PHONE)
    try:
        page = context.new_page()
        page.goto(f"{app_server}/post/{phone_thread['slug']}", wait_until="networkidle")
        page.click(f"#comment-{phone_thread['middle']} .comment-reply-link", timeout=10_000)
        page.wait_for_selector(".comment-reply-form", timeout=10_000)

        assert page.url.endswith(
            f"?reply_to={phone_thread['middle']}#comment-{phone_thread['middle']}"
        ), page.url

        page.fill('.comment-reply-form input[name="author_name"]', "Gwen Phone")
        page.fill('.comment-reply-form input[name="author_email"]', "gwen.phone@example.com")
        page.fill(
            '.comment-reply-form textarea[name="content"]',
            "Posted from a phone-width screen.",
        )
        page.click('.comment-reply-form button[type="submit"]', timeout=10_000)
        page.wait_for_url(
            f"**/post/{phone_thread['slug']}#comment-{phone_thread['middle']}", timeout=10_000
        )

        body = page.text_content("body") or ""
        assert "awaiting approval" in body.lower(), body[:400]
        assert page.evaluate("document.documentElement.scrollWidth") <= PHONE_WIDTH
    finally:
        context.close()

    with app.app_context():
        stored = db.session.execute(
            db.select(Comment).filter_by(content="Posted from a phone-width screen.")
        ).scalar_one()
        assert stored.parent_id == phone_thread["middle"]
        assert stored.approved is False
