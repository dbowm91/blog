"""Browser-level coverage for the shell palette's post links.

The palette used to build a post result as a bare slug path, so pressing
Enter on a post opened /<slug> and returned 404. A post result has to carry
the same URL as the public post route.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.extensions import db
from app.models import Post, SiteSettings
from app.utils import utc_now

pytestmark = pytest.mark.e2e


def _make_post(app, title: str, slug: str) -> None:
    with app.app_context():
        post = Post(
            title=title,
            slug=slug,
            body="Palette body",
            published=True,
            published_at=utc_now(),
        )
        db.session.add(post)
        db.session.commit()


@pytest.fixture
def shell(app, app_server, page):
    """The e2e site in the shell layout."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        settings.site_layout = "shell"
        db.session.commit()
    try:
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            db.session.commit()


def test_enter_on_a_palette_post_opens_the_post(shell, app, app_server):
    token = uuid4().hex[:10]
    slug = f"palette-post-{token}"
    title = f"Palette Post {token}"
    _make_post(app, title, slug)

    page = shell
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{app_server}/")
    page.click("#shell-palette-trigger")
    page.wait_for_selector("#shell-palette-input", state="visible")
    page.fill("#shell-palette-input", token)
    page.wait_for_selector(".shell-palette-item")

    labels = page.locator(".shell-palette-item").all_inner_texts()
    assert any(title in label for label in labels), labels

    with page.expect_navigation() as navigation:
        page.keyboard.press("Enter")
    response = navigation.value
    assert response is not None and response.status == 200
    assert page.url.endswith(f"/post/{slug}"), page.url
    assert page.locator("h1").inner_text().strip() == title
