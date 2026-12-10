"""A skin preview is a link, not a setting.

The preview lets an operator look at a skin the site is not saved with: the
skin is worn by the session that asked for it, the saved skin is untouched,
and the link that starts it is signed and expiring.
"""

from __future__ import annotations

import time

import pytest

from app.services.skin_preview import (
    PREVIEWABLE_SKINS,
    SESSION_KEY,
    generate_token,
    verify_token,
)


def _settings(db):
    """The site's settings row, created if the site has none yet."""
    from app.models import SiteSettings

    row = db.session.execute(
        db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
    ).scalar_one_or_none()
    if row is None:
        row = SiteSettings()
        db.session.add(row)
        db.session.commit()
    return row


def _link(app, skin: str = "meridian", expires: int | None = None) -> str:
    """A signed preview link for a skin."""
    expires = expires if expires is not None else int(time.time()) + 600
    token = generate_token(skin, expires, app.config["SECRET_KEY"])
    return f"/preview/skin/{skin}?token={token}&expires={expires}"


@pytest.fixture
def shell_site(app, client, db):
    """A site in the shell layout, wearing a skin it did not ask for."""
    row = _settings(db)
    row.site_layout = "shell"
    row.site_skin = "glass"
    db.session.commit()
    return client


class TestTheToken:
    """The link is signed, and the signature covers the skin and the expiry."""

    def test_a_token_signs_one_skin_and_one_expiry(self):
        token = generate_token("meridian", 1000, "secret")

        assert verify_token("meridian", token, 1000, "secret", now=999)
        assert not verify_token("basalt", token, 1000, "secret", now=999)
        assert not verify_token("meridian", token, 2000, "secret", now=999)
        assert not verify_token("meridian", token, 1000, "other-secret", now=999)

    def test_an_expired_token_is_not_a_token(self):
        token = generate_token("meridian", 1000, "secret")

        assert not verify_token("meridian", token, 1000, "secret", now=1000)

    def test_meridian_is_the_previewable_skin(self):
        assert "meridian" in PREVIEWABLE_SKINS


class TestThePreviewLink:
    """Opening a signed link wears the skin for the session that opened it."""

    def test_the_link_wears_the_skin_without_saving_it(self, app, shell_site, db):
        response = shell_site.get(_link(app))

        assert response.status_code == 302
        html = shell_site.get("/").get_data(as_text=True)
        assert "meridian-skin" in html, "the preview did not wear the skin"
        assert "css/meridian.css" in html, "the preview did not load the skin's sheet"
        assert _settings(db).site_skin == "glass", "the preview saved a skin"

    def test_the_preview_is_the_session_that_asked_for_it(self, app, shell_site):
        shell_site.get(_link(app))

        assert "meridian-skin" in shell_site.get("/").get_data(as_text=True)

        other = app.test_client()
        assert "meridian-skin" not in other.get("/").get_data(as_text=True)

    def test_the_page_says_that_it_is_a_preview(self, app, shell_site):
        shell_site.get(_link(app))

        html = shell_site.get("/").get_data(as_text=True)
        assert "shell-status-preview" in html, "the page does not say it is a preview"
        assert "preview: meridian" in html

    def test_a_forged_token_is_refused(self, app, shell_site):
        response = shell_site.get(
            f"/preview/skin/meridian?token=forged&expires={int(time.time()) + 600}"
        )

        assert response.status_code == 404
        assert "meridian-skin" not in shell_site.get("/").get_data(as_text=True)

    def test_an_expired_link_is_refused(self, app, shell_site):
        response = shell_site.get(_link(app, expires=int(time.time()) - 10))

        assert response.status_code == 404
        assert "meridian-skin" not in shell_site.get("/").get_data(as_text=True)

    def test_a_skin_that_cannot_be_previewed_is_refused(self, app, shell_site):
        response = shell_site.get(_link(app, skin="basalt"))

        assert response.status_code == 404

    def test_the_stop_takes_the_preview_off(self, app, shell_site):
        shell_site.get(_link(app))
        assert "meridian-skin" in shell_site.get("/").get_data(as_text=True)

        response = shell_site.post("/preview/skin/stop")

        assert response.status_code in (302, 303)
        assert "meridian-skin" not in shell_site.get("/").get_data(as_text=True)

    def test_the_classic_layout_is_not_dressed_by_a_preview(self, app, client, db):
        row = _settings(db)
        row.site_layout = "classic"
        row.site_skin = "glass"
        db.session.commit()

        client.get(_link(app))
        html = client.get("/").get_data(as_text=True)

        assert "meridian-skin" not in html, "a preview dressed the classic chrome"


class TestTheAdminPicker:
    """The picker turns the preview on and hands out the link."""

    def test_the_picker_carries_the_toggle(self, authenticated_client):
        html = authenticated_client.get("/admin/settings").get_data(as_text=True)

        assert "skin-preview-toggle" in html, "the skin picker has no preview toggle"
        assert "Preview Meridian on the public site" in html

    def test_the_toggle_mints_a_link_and_wears_the_skin(self, app, authenticated_client, db):
        row = _settings(db)
        row.site_layout = "shell"
        row.site_skin = "glass"
        db.session.commit()

        response = authenticated_client.post(
            "/admin/settings/skin/preview", data={"skin": "meridian"}
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["url"].startswith("http"), "the link is not one somebody can open"
        assert "/preview/skin/meridian" in payload["url"]
        assert payload["expires"] > int(time.time())
        html = authenticated_client.get("/").get_data(as_text=True)
        assert "meridian-skin" in html, "the admin's own browser does not wear the preview"
        assert row.site_skin == "glass", "the preview saved a skin"

    def test_the_stop_clears_the_preview(self, app, authenticated_client, db):
        row = _settings(db)
        row.site_layout = "shell"
        row.site_skin = "glass"
        db.session.commit()
        authenticated_client.post("/admin/settings/skin/preview", data={"skin": "meridian"})

        response = authenticated_client.post("/admin/settings/skin/preview/stop")

        assert response.status_code == 200
        assert "meridian-skin" not in authenticated_client.get("/").get_data(as_text=True)

    def test_a_skin_that_cannot_be_previewed_is_refused(self, authenticated_client):
        response = authenticated_client.post(
            "/admin/settings/skin/preview", data={"skin": "basalt"}
        )

        assert response.status_code == 400
        assert response.get_json()["error"]

    def test_the_picker_is_not_open_to_anyone(self, client):
        response = client.post("/admin/settings/skin/preview", data={"skin": "meridian"})

        assert response.status_code in (302, 303, 401, 403, 404)
        with client.session_transaction() as sess:
            assert SESSION_KEY not in sess, "an anonymous caller was given a preview"
