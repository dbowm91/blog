"""The contact page and the form on it.

The contact page is the one public page that has to do something rather than
only show something. These tests cover the three things it owes a reader: a
form that is drawn, a form that refuses what it should refuse, and a form
that keeps what it accepts.
"""

from __future__ import annotations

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
        assert 'class="prose"' in body
        assert 'name="message"' not in body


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
