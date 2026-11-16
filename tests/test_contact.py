"""The contact page and the form on it.

The contact page is the one public page that has to do something rather than
only show something. These tests cover the three things it owes a reader: a
form that is drawn, a form that refuses what it should refuse, and a form
that keeps what it accepts.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import ContactMessage, Page
from app.services.contact import (
    CONTACT_DETAILS,
    CONTACT_TOPICS,
    parse_contact_form,
    unread_contact_count,
)


@pytest.fixture
def contact_page(db):
    """Publish a contact page."""
    page = Page(
        title="Contact",
        slug="contact",
        body="# Let's talk.\n\nEverything that arrives is read.",
        published=True,
    )
    db.session.add(page)
    db.session.commit()
    return page


def _form(**overrides):
    """Return a complete, valid contact submission."""
    fields = {
        "name": "A Reader",
        "email": "reader@example.com",
        "topic": "Consulting / review",
        "message": "Could you look at a protocol implementation?",
        "human": "1",
    }
    fields.update(overrides)
    return fields


class TestTheContactPageIsDrawn:
    def test_the_page_carries_the_form(self, client, contact_page):
        response = client.get("/page/contact")
        assert response.status_code == 200
        body = response.get_data(as_text=True)
        assert 'name="message"' in body
        assert 'name="email"' in body
        assert 'name="human"' in body

    def test_the_form_offers_the_topics(self, client, contact_page):
        body = client.get("/page/contact").get_data(as_text=True)
        for topic in CONTACT_TOPICS:
            assert topic in body

    def test_the_page_carries_the_authors_details(self, client, contact_page):
        body = client.get("/page/contact").get_data(as_text=True)
        assert CONTACT_DETAILS.name in body
        assert CONTACT_DETAILS.email in body
        assert CONTACT_DETAILS.location in body

    def test_the_lead_is_the_page_body(self, client, contact_page):
        body = client.get("/page/contact").get_data(as_text=True)
        assert "Let's talk." in body
        assert "Everything that arrives is read." in body

    def test_an_ordinary_page_is_still_an_ordinary_page(self, client, db):
        page = Page(title="About", slug="about", body="# About\n\nHello.", published=True)
        db.session.add(page)
        db.session.commit()

        body = client.get("/page/about").get_data(as_text=True)
        # The article carries the arrival as well as the prose, so the class
        # list is matched rather than the whole attribute.
        assert re.search(r'class="[^"]*\bprose\b[^"]*"', body)
        assert 'name="message"' not in body


class TestTheDetailsAreSaidOnce:
    """The contact page says the author's details once, in one place.

    The shell frames the page with a navigator down the left and a properties
    panel down the right, and the panel is where the details live. A column
    that carried its own second column would be a third frame, and the
    details would be said twice.

    The panel is not always on the page — it is gone below 1180px, and the
    reader can collapse it at any width above that — so the column carries a
    copy too, and the stylesheet swaps them. Exactly one is ever on screen.
    """

    def _enable_shell(self, db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
        row.site_layout = "shell"
        db.session.commit()

    def test_the_classic_chrome_draws_the_details_once(self, client, contact_page):
        """The classic chrome has no panel, so the column's copy is the only one."""
        body = client.get("/page/contact").get_data(as_text=True)
        assert body.count('class="contact-details"') == 1

    def test_the_direct_and_availability_blocks_are_drawn_once(self, client, contact_page):
        body = client.get("/page/contact").get_data(as_text=True)
        assert body.count("Direct") == 1
        assert body.count("Availability") == 1

    def test_the_column_is_one_column(self, client, contact_page):
        """The page never carries a second column of its own."""
        body = client.get("/page/contact").get_data(as_text=True)
        assert "contact-grid" not in body
        assert "contact-aside" not in body

    def test_the_role_is_not_stated_twice(self, client, contact_page):
        """Nothing says the role twice, and nothing else says it at all.

        The head repeats it in the meta tags, which is what a meta tag is
        for; the body the reader sees says it once per copy of the details,
        and the stylesheet keeps only one copy on screen.
        """
        body = client.get("/page/contact").get_data(as_text=True)
        _, _, visible = body.partition("</head>")
        copies = visible.count('class="contact-details"')
        assert copies >= 1
        assert visible.count(CONTACT_DETAILS.role) == copies

    def test_the_shell_puts_the_details_in_the_properties_panel(self, client, contact_page, db):
        """In the shell the panel carries the details as well as the column."""
        self._enable_shell(db)

        body = client.get("/page/contact").get_data(as_text=True)
        column, _, panel = body.partition('<aside class="shell-properties"')
        assert panel, "the shell did not draw its properties panel"
        assert "contact-details" in panel, "the details are not in the panel"
        assert "contact-details" in column, "the column carries no copy"

    def test_the_column_copy_is_the_one_that_is_hidden_or_shown(self, client, contact_page, db):
        """The swap is done by the stylesheet, so the copy is in the column."""
        self._enable_shell(db)

        body = client.get("/page/contact").get_data(as_text=True)
        assert 'class="contact-details-column"' in body


class TestTheFormRefusesWhatItShould:
    def test_an_empty_submission_is_refused(self, client, contact_page):
        response = client.post("/contact", data={})
        assert response.status_code == 400
        assert db.session.query(ContactMessage).count() == 0

    def test_each_missing_field_is_named(self, client, contact_page):
        response = client.post("/contact", data={})
        body = response.get_data(as_text=True)
        assert "Please say who you are." in body
        assert "Please give an address to reply to." in body
        assert "Please write a message." in body

    def test_the_human_box_has_to_be_ticked(self, client, contact_page):
        response = client.post("/contact", data=_form(human=""))
        assert response.status_code == 400
        assert "Please confirm that you are a human." in response.get_data(as_text=True)
        assert db.session.query(ContactMessage).count() == 0

    def test_a_malformed_address_is_refused(self, client, contact_page):
        response = client.post("/contact", data=_form(email="not-an-address"))
        assert response.status_code == 400
        assert "does not look like an email address" in response.get_data(as_text=True)

    def test_a_refused_submission_keeps_what_the_reader_typed(self, client, contact_page):
        response = client.post("/contact", data=_form(human="", message="A message worth keeping"))
        body = response.get_data(as_text=True)
        assert "A message worth keeping" in body
        assert 'value="A Reader"' in body

    def test_the_service_refuses_the_same_way(self):
        submission, errors = parse_contact_form({})
        assert submission is None
        assert errors

        submission, errors = parse_contact_form(_form())
        assert submission is not None
        assert errors == []


class TestTheFormKeepsWhatItAccepts:
    def test_a_valid_submission_is_stored(self, client, contact_page):
        response = client.post("/contact", data=_form())
        assert response.status_code == 302

        stored = db.session.execute(select(ContactMessage)).scalar_one()
        assert stored.name == "A Reader"
        assert stored.email == "reader@example.com"
        assert stored.topic == "Consulting / review"
        assert stored.message == "Could you look at a protocol implementation?"
        assert stored.is_read is False

    def test_the_reader_is_thanked(self, client, contact_page):
        response = client.post("/contact", data=_form(), follow_redirects=True)
        assert "Thanks" in response.get_data(as_text=True)

    def test_a_message_is_kept_even_when_the_notification_fails(
        self, client, contact_page, monkeypatch
    ):
        """A mail server that is down must not swallow a message."""
        import app.services.contact as contact_service

        def _fail(message):
            raise RuntimeError("the mail server is not there")

        monkeypatch.setattr(contact_service, "notify_contact_message", _fail)

        response = client.post("/contact", data=_form())
        assert response.status_code == 302
        assert db.session.query(ContactMessage).count() == 1

    def test_a_topic_the_form_does_not_offer_falls_back(self, client, contact_page):
        client.post("/contact", data=_form(topic="Something the form never offered"))
        stored = db.session.execute(select(ContactMessage)).scalar_one()
        assert stored.topic == "Something else"


class TestTheInbox:
    def test_the_administrator_sees_the_messages(self, authenticated_client, contact_page):
        client = authenticated_client
        client.post("/contact", data=_form())

        body = client.get("/admin/contact").get_data(as_text=True)
        assert "A Reader" in body
        assert "Could you look at a protocol implementation?" in body

    def test_an_unread_message_is_counted(self, authenticated_client, contact_page):
        client = authenticated_client
        client.post("/contact", data=_form())
        assert unread_contact_count() == 1

        client.post("/admin/contact/1/read", data={"read": "1"})
        assert unread_contact_count() == 0

    def test_a_message_can_be_made_unread_again(self, authenticated_client, contact_page):
        client = authenticated_client
        client.post("/contact", data=_form())
        client.post("/admin/contact/1/read", data={"read": "1"})
        client.post("/admin/contact/1/read", data={"read": "0"})

        stored = db.session.execute(select(ContactMessage)).scalar_one()
        assert stored.is_read is False

    def test_a_reader_may_not_reach_the_inbox(self, client, contact_page):
        response = client.get("/admin/contact")
        assert response.status_code in (302, 401, 403, 404)
