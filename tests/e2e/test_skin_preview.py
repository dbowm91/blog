"""End-to-end coverage for the skin preview.

A preview is a link rather than a setting: it wears a skin the site is not
saved with, it wears it for the session that opened the link, and the saved
skin is left exactly as it was.
"""

import time

import pytest

from app.extensions import db
from app.models import SiteSettings
from app.services.skin_preview import generate_token

pytestmark = pytest.mark.e2e


@pytest.fixture
def preview(app, app_server, page):
    """A site in the shell wearing a skin it did not ask for."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "glass"
        db.session.commit()

    expires = int(time.time()) + 600
    token = generate_token("meridian", expires, app.config["SECRET_KEY"])
    link = f"{app_server}/preview/skin/meridian?token={token}&expires={expires}"

    page.devlog_base = app_server
    page.devlog_link = link

    try:
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def test_the_link_wears_the_skin(preview):
    """Opening the link puts the skin on the site, for that session."""
    preview.goto(preview.devlog_link)
    preview.wait_for_selector("body.meridian-skin", timeout=10000)

    sheet = preview.evaluate(
        """() => Array.from(document.querySelectorAll('link[rel=stylesheet]'))
             .map((link) => link.getAttribute('href'))
             .filter((href) => href && href.indexOf('meridian') >= 0)"""
    )
    assert sheet, "the preview did not load the skin's sheet"


def test_the_page_says_it_is_a_preview(preview):
    """A reader who is being shown a preview should know it."""
    preview.goto(preview.devlog_link)
    preview.wait_for_selector(".shell-status-preview", timeout=10000)

    chip = preview.text_content(".shell-status-preview")
    assert "meridian" in chip.lower(), chip


def test_the_stop_takes_the_preview_off(preview):
    """The bar carries the way out of the preview."""
    preview.goto(preview.devlog_link)
    preview.wait_for_selector(".shell-status-preview-stop", timeout=10000)

    preview.click(".shell-status-preview-stop")
    preview.wait_for_load_state("networkidle")

    classes = preview.get_attribute("body", "class") or ""
    assert "meridian-skin" not in classes, (
        f"the preview is still on after it was stopped: {classes}"
    )
    assert preview.query_selector(".shell-status-preview") is None


def test_the_saved_skin_is_untouched(preview, app):
    """The preview is worn, not saved."""
    preview.goto(preview.devlog_link)
    preview.wait_for_selector("body.meridian-skin", timeout=10000)

    with app.app_context():
        settings = SiteSettings.get_instance()
        assert settings.site_skin == "glass", "the preview saved a skin"


def test_a_link_can_wear_any_site_skin(app, app_server, browser):
    """The preview link is not limited to one skin."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "glass"
        db.session.commit()

    expires = int(time.time()) + 600
    token = generate_token("basalt", expires, app.config["SECRET_KEY"])
    link = f"{app_server}/preview/skin/basalt?token={token}&expires={expires}"

    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    try:
        page.goto(link)
        page.wait_for_selector("body.basalt-skin", timeout=10000)

        sheet = page.evaluate(
            """() => Array.from(document.querySelectorAll('link[rel=stylesheet]'))
                 .map((link) => link.getAttribute('href'))
                 .filter((href) => href && href.indexOf('basalt') >= 0)"""
        )
        assert sheet, "the preview did not load the skin's sheet"
        chip = page.text_content(".shell-status-preview")
        assert "basalt" in chip.lower(), chip
    finally:
        context.close()
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()
