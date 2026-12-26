"""Tests for the author role.

An author is a signed-in user without the ``is_admin`` flag. Authors reach
the post editor and nothing else, and may only open the posts they are the
author of.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock

import pytest

from app.config.model import AiConfig
from app.models import Post, User
from app.services import ai_assist
from app.utils import utc_now

TEST_PASSWORD = "test-password-123"


@pytest.fixture
def author_user(db):
    user = User(username="author1", email="author1@example.com", is_admin=False)
    user.set_password(TEST_PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def author_client(client, author_user):
    client.post(
        "/admin/login",
        data={"username": "author1", "password": TEST_PASSWORD},
    )
    return client


def _login(client, username):
    response = client.post(
        "/login",
        data={"identifier": username, "password": TEST_PASSWORD},
    )
    return response


def test_an_author_cannot_sign_in_through_the_admin_login(client, author_user):
    response = client.post(
        "/admin/login",
        data={"username": "author1", "password": TEST_PASSWORD},
    )

    assert response.status_code in (200, 302)
    assert b"Invalid" in response.data or response.status_code == 302


def test_an_author_can_sign_in_through_the_public_login(client, author_user):
    response = _login(client, "author1")

    assert response.status_code in (200, 302)


def test_an_author_can_reach_the_editor(client, author_user):
    _login(client, "author1")

    response = client.get("/admin/new")

    assert response.status_code == 200
    assert b"Title" in response.data


def test_author_can_list_media_for_editor_picker(client, author_user):
    _login(client, "author1")

    response = client.get("/admin/media/items")

    assert response.status_code == 200
    assert isinstance(response.get_json()["items"], list)


def test_an_author_cannot_reach_the_admin_dashboard(client, author_user):
    _login(client, "author1")

    response = client.get("/admin/")

    assert response.status_code == 403


def test_an_author_cannot_reach_the_admin_settings(client, author_user):
    _login(client, "author1")

    assert client.get("/admin/settings").status_code == 403


def test_an_author_cannot_reach_the_user_list(client, author_user):
    _login(client, "author1")

    assert client.get("/admin/users").status_code == 403


def test_an_author_new_post_is_a_draft_authored_by_them(client, db, author_user):
    _login(client, "author1")

    client.post(
        "/admin/new",
        data={
            "title": "An author post",
            "body": "The body of the post.",
            "published": "on",
        },
    )

    post = db.session.execute(db.select(Post)).scalar_one()
    assert post.author_id == author_user.id
    assert post.published is False


def test_an_author_post_is_attached_to_its_author(client, db, author_user):
    _login(client, "author1")

    client.post(
        "/admin/new",
        data={"title": "Another post", "body": "Body text."},
    )

    post = db.session.execute(db.select(Post)).scalar_one()
    assert post.author is not None
    assert post.author.username == "author1"


def test_an_author_cannot_open_a_post_they_do_not_own(client, db, author_user):
    other = User(username="author2", email="author2@example.com", is_admin=False)
    other.set_password(TEST_PASSWORD)
    db.session.add(other)
    post = Post(
        title="Someone else's post",
        slug="someone-elses-post",
        body="Body",
        summary="",
        published=True,
        author_id=other.id,
    )
    db.session.add(post)
    db.session.commit()

    _login(client, "author1")

    response = client.get(f"/admin/edit/{post.id}")

    assert response.status_code == 403


def test_an_author_can_open_their_own_post(client, db, author_user):
    post = Post(
        title="My own post",
        slug="my-own-post",
        body="Body",
        summary="",
        published=False,
        author_id=author_user.id,
    )
    db.session.add(post)
    db.session.commit()

    _login(client, "author1")

    response = client.get(f"/admin/edit/{post.id}")

    assert response.status_code == 200


def test_the_admin_shell_hides_admin_links_from_an_author(client, author_user):
    _login(client, "author1")

    response = client.get("/admin/new")
    html = response.data.decode()

    assert "Write" in html
    assert "/admin/users" not in html
    assert "/admin/settings" not in html


def test_an_administrator_still_reaches_everything(authenticated_client):
    assert authenticated_client.get("/admin/").status_code == 200
    assert authenticated_client.get("/admin/settings").status_code == 200
    assert authenticated_client.get("/admin/users").status_code == 200


def test_author_cannot_request_ai_for_another_authors_post(
    app, db, author_client, author_user, monkeypatch
):
    other = User(username="ai-other-author", email="ai-other@example.com", is_admin=False)
    other.set_password(TEST_PASSWORD)
    db.session.add(other)
    db.session.flush()
    post = Post(
        title="Another author's draft",
        slug="another-authors-ai-draft",
        body="Private body",
        summary="",
        published=False,
        author_id=other.id,
    )
    db.session.add(post)
    db.session.commit()
    original_config = app.config["DEVLOG_CONFIG"]
    app.config["DEVLOG_CONFIG"] = replace(
        original_config, ai=AiConfig(model="test-model", api_key="test-private-key")
    )
    provider = Mock()
    monkeypatch.setattr(ai_assist.http_client, "post", provider)

    _login(author_client, "author1")
    response = author_client.post(
        "/admin/ai-assist",
        json={"action": "summary", "title": "T", "body": "Body", "post_id": post.id},
    )

    app.config["DEVLOG_CONFIG"] = original_config
    assert author_user.is_admin is False
    assert post.author_id != author_user.id
    assert response.status_code == 403
    provider.assert_not_called()


def test_editing_a_published_post_keeps_it_published(client, db, author_user):
    post = Post(
        title="My published post",
        slug="my-published-post",
        body="Original body",
        summary="",
        published=True,
        published_at=utc_now(),
        author_id=author_user.id,
    )
    db.session.add(post)
    db.session.commit()

    _login(client, "author1")
    response = client.post(
        f"/admin/edit/{post.id}",
        data={"title": "My published post", "body": "Updated body"},
    )

    assert response.status_code == 302
    refreshed = db.session.get(Post, post.id)
    assert refreshed.published is True
    assert refreshed.body == "Updated body"


def test_an_author_editing_a_draft_cannot_publish_it(client, db, author_user):
    post = Post(
        title="My draft",
        slug="my-draft",
        body="Draft body",
        summary="",
        published=False,
        author_id=author_user.id,
    )
    db.session.add(post)
    db.session.commit()

    _login(client, "author1")
    client.post(
        f"/admin/edit/{post.id}",
        data={"title": "My draft", "body": "Draft body", "published": "on"},
    )

    refreshed = db.session.get(Post, post.id)
    assert refreshed.published is False


def test_editing_a_scheduled_post_keeps_its_schedule(client, db, author_user):
    due = utc_now() + timedelta(hours=3)
    post = Post(
        title="Scheduled post",
        slug="scheduled-post",
        body="Scheduled body",
        summary="",
        published=False,
        scheduled_publish_at=due,
        author_id=author_user.id,
    )
    db.session.add(post)
    db.session.commit()

    _login(client, "author1")
    client.post(
        f"/admin/edit/{post.id}",
        data={"title": "Scheduled post", "body": "Scheduled body updated"},
    )

    refreshed = db.session.get(Post, post.id)
    assert refreshed.scheduled_publish_at is not None
    assert refreshed.scheduled_publish_at.replace(microsecond=0) == due.replace(microsecond=0)


def test_an_author_editor_hides_publish_and_schedule_controls(client, author_user):
    _login(client, "author1")

    response = client.get("/admin/new")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="published"' not in html
    assert 'name="scheduled_publish_at"' not in html


def test_an_author_editor_of_an_owned_post_hides_publish_controls(client, db, author_user):
    post = Post(
        title="Author owned",
        slug="author-owned",
        body="Body",
        summary="",
        published=False,
        author_id=author_user.id,
    )
    db.session.add(post)
    db.session.commit()

    _login(client, "author1")

    response = client.get(f"/admin/edit/{post.id}")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="published"' not in html
    assert 'name="scheduled_publish_at"' not in html


def test_an_administrator_editor_shows_publish_and_schedule_controls(authenticated_client):
    response = authenticated_client.get("/admin/new")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="published"' in html
    assert 'name="scheduled_publish_at"' in html
