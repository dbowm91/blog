"""Caches derived from published posts follow API, admin and scheduler changes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.cache_invalidation import invalidate_post_caches
from app.models import Post, Tag
from app.utils import utc_now

API_KEY = "test-api-key-12345"
HEADERS = {"X-API-Key": API_KEY}


@pytest.fixture(autouse=True)
def _clear_post_caches(app):
    with app.app_context():
        invalidate_post_caches()
    yield
    with app.app_context():
        invalidate_post_caches()


def _cached_get(app, client, path: str):
    previous = app.config["TESTING"]
    app.config["TESTING"] = False
    try:
        return client.get(path)
    finally:
        app.config["TESTING"] = previous


def test_api_create_invalidates_the_rss_feed_and_archive_years(app, api_client):
    assert b"Fresh Feed Post" not in _cached_get(app, api_client, "/rss").data
    assert b"archive-year-nav" not in _cached_get(app, api_client, "/archive").data

    created = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Fresh Feed Post", "body": "Fresh body", "published": True},
    )

    assert created.status_code == 201
    assert b"Fresh Feed Post" in _cached_get(app, api_client, "/rss").data
    assert b"archive-year-nav" in _cached_get(app, api_client, "/archive").data


def test_api_update_invalidates_the_rss_feed(app, api_client, db):
    post = Post(
        title="Feed Update Target",
        slug="feed-update-target",
        body="Body",
        summary="",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    post_id = post.id
    assert b"Feed Update Target" in _cached_get(app, api_client, "/rss").data

    response = api_client.put(
        f"/api/posts/{post_id}",
        headers=HEADERS,
        json={"published": False},
    )

    assert response.status_code == 200
    assert b"Feed Update Target" not in _cached_get(app, api_client, "/rss").data


def test_api_delete_invalidates_the_rss_feed(app, api_client, db):
    post = Post(
        title="Feed Delete Target",
        slug="feed-delete-target",
        body="Body",
        summary="",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    post_id = post.id
    assert b"Feed Delete Target" in _cached_get(app, api_client, "/rss").data

    response = api_client.delete(f"/api/posts/{post_id}", headers=HEADERS)

    assert response.status_code == 200
    feed = _cached_get(app, api_client, "/rss")
    assert feed.status_code == 200
    assert b"Feed Delete Target" not in feed.data


def test_admin_new_post_invalidates_the_rss_feed(app, authenticated_client):
    assert b"Admin Fresh Post" not in _cached_get(app, authenticated_client, "/rss").data

    response = authenticated_client.post(
        "/admin/new",
        data={"title": "Admin Fresh Post", "body": "Admin fresh body", "published": "on"},
    )

    assert response.status_code == 302
    assert b"Admin Fresh Post" in _cached_get(app, authenticated_client, "/rss").data


def test_scheduler_publish_invalidates_the_rss_feed_and_archive_years(app, client, db):
    post = Post(
        title="Scheduled Awakening",
        slug="scheduled-awakening",
        body="Scheduled body",
        summary="",
        published=False,
        scheduled_publish_at=utc_now() - timedelta(minutes=5),
        created_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )
    db.session.add(post)
    db.session.commit()
    assert b"Scheduled Awakening" not in _cached_get(app, client, "/rss").data
    assert b"2099" not in client.get("/archive").data

    from app.scheduler import publish_scheduled_posts

    publish_scheduled_posts(app)

    assert b"Scheduled Awakening" in _cached_get(app, client, "/rss").data
    assert b"2099" in client.get("/archive").data


def test_api_update_cleans_up_tags_left_without_posts(api_client, db):
    created = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Tagged Post", "body": "Body", "tags": ["Retired Tag"]},
    )
    assert created.status_code == 201
    post_id = created.get_json()["id"]

    updated = api_client.put(
        f"/api/posts/{post_id}",
        headers=HEADERS,
        json={"tags": ["Current Tag"]},
    )

    assert updated.status_code == 200
    slugs = db.session.execute(db.select(Tag.slug)).scalars().all()
    assert "retired-tag" not in slugs
    assert "current-tag" in slugs


def test_api_delete_cleans_up_tags_left_without_posts(api_client, db):
    created = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Lonely Tag Post", "body": "Body", "tags": ["Lonely Tag"]},
    )
    assert created.status_code == 201
    post_id = created.get_json()["id"]

    deleted = api_client.delete(f"/api/posts/{post_id}", headers=HEADERS)

    assert deleted.status_code == 200
    assert (
        db.session.execute(db.select(Tag).filter_by(slug="lonely-tag")).scalar_one_or_none() is None
    )
