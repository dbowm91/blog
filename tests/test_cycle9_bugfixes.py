"""Regression tests for the ninth bug audit cycle."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

import pytest

from app.models import PageView, Post, PostSeries, Project, Series, Subscriber, Tag
from app.utils import safe_delete_file, utc_now

API_KEY = "test-api-key-12345"
HEADERS = {"X-API-Key": API_KEY}

FEED_PATHS = [
    "/atom",
    "/rss",
    "/json",
    "/tag/python/atom",
    "/tag/python/rss",
    "/tag/python/json",
    "/series/guide-series/atom",
    "/series/guide-series/rss",
    "/series/guide-series/json",
]

FIXED_UPDATED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clear_caches(app):
    from app.routes.admin.helpers.dashboard import invalidate_dashboard_cache
    from app.routes.rss import invalidate_rss_cache
    from app.tag_cache import invalidate_tag_cache

    with app.app_context():
        invalidate_rss_cache()
        invalidate_dashboard_cache()
        invalidate_tag_cache()
    yield
    with app.app_context():
        invalidate_rss_cache()
        invalidate_dashboard_cache()
        invalidate_tag_cache()


def _seed_feed_content(
    db,
    *,
    tag_name: str = "Python",
    tag_slug: str = "python",
    updated_at: datetime | None = None,
):
    tag = Tag(name=tag_name, slug=tag_slug)
    series = Series(name="Guide Series", slug="guide-series", description="A guide")
    post = Post(
        title="Feed Post",
        slug="feed-post",
        body="Feed body",
        summary="Feed summary",
        published=True,
        published_at=FIXED_UPDATED,
    )
    if updated_at is not None:
        post.updated_at = updated_at
    post.tags.append(tag)
    db.session.add_all([tag, series, post])
    db.session.flush()
    db.session.add(PostSeries(series_id=series.id, post_id=post.id, order_index=0))
    db.session.commit()
    return tag, series, post


def test_feed_304_responses_keep_validator_and_cache_headers(client, db):
    _seed_feed_content(db)

    for path in FEED_PATHS:
        first = client.get(path)
        assert first.status_code == 200, path
        etag = first.headers.get("ETag")
        assert etag, path

        second = client.get(path, headers={"If-None-Match": etag})
        assert second.status_code == 304, path
        assert second.headers.get("ETag") == etag, path
        assert second.headers.get("Cache-Control") == "public, max-age=3600", path
        assert second.get_data() == b""


@pytest.mark.parametrize(
    "build_header",
    [
        lambda etag: f"W/{etag}",
        lambda etag: f'"stale-etag", {etag}',
        lambda etag: "*",
    ],
)
def test_feed_conditional_get_accepts_weak_lists_and_wildcard(client, db, build_header):
    _seed_feed_content(db)

    for path in ("/rss", "/tag/python/json", "/series/guide-series/atom"):
        etag = client.get(path).headers["ETag"]
        response = client.get(path, headers={"If-None-Match": build_header(etag)})
        assert response.status_code == 304, path
        assert response.headers.get("ETag") == etag


def test_tag_and_series_atom_updated_uses_latest_post_timestamp(client, db, monkeypatch):
    import app.routes.rss as rss_module

    _seed_feed_content(db, updated_at=FIXED_UPDATED)
    monkeypatch.setattr(
        rss_module,
        "utc_now",
        lambda: datetime(2030, 6, 1, tzinfo=timezone.utc),
    )

    for path in ("/tag/python/atom", "/series/guide-series/atom"):
        first = client.get(path)
        assert first.status_code == 200, path
        first_body = first.get_data(as_text=True)
        match = re.search(r"<updated>(.*?)</updated>", first_body)
        assert match is not None, path
        assert match.group(1) == "2026-01-02T03:04:05Z", path

        second = client.get(path)
        assert second.get_data(as_text=True) == first_body


def test_admin_tag_rename_changes_feed_etag_and_clears_rss_cache(app, authenticated_client, db):
    from app import cache as flask_cache

    tag, _, _ = _seed_feed_content(db)
    first = authenticated_client.get("/rss")
    old_etag = first.headers["ETag"]
    assert "Python" in first.get_data(as_text=True)

    with app.app_context():
        flask_cache.set("rss_feed_posts", ["stale"], timeout=300)
        assert flask_cache.get("rss_feed_posts") == ["stale"]

    response = authenticated_client.post(
        f"/admin/tags/rename/{tag.id}", data={"name": "Renamed Tag"}
    )
    assert response.status_code == 302

    with app.app_context():
        assert flask_cache.get("rss_feed_posts") is None

    after = authenticated_client.get("/rss", headers={"If-None-Match": old_etag})
    assert after.status_code == 200
    assert after.headers["ETag"] != old_etag
    assert "Renamed Tag" in after.get_data(as_text=True)


def test_api_post_tag_update_changes_feed_etag_and_clears_rss_cache(app, api_client, db):
    from app import cache as flask_cache

    created = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={
            "title": "Tagged API Post",
            "body": "Body",
            "published": True,
            "tags": ["Alpha"],
        },
    )
    assert created.status_code == 201
    post_id = created.get_json()["id"]
    first = api_client.get("/rss")
    old_etag = first.headers["ETag"]
    assert "<category>Alpha</category>" in first.get_data(as_text=True)

    with app.app_context():
        flask_cache.set("rss_feed_posts", ["stale"], timeout=300)
        assert flask_cache.get("rss_feed_posts") == ["stale"]

    updated = api_client.put(f"/api/posts/{post_id}", headers=HEADERS, json={"tags": ["Beta"]})
    assert updated.status_code == 200
    assert updated.get_json()["tags"] == ["Beta"]

    with app.app_context():
        assert flask_cache.get("rss_feed_posts") is None

    after = api_client.get("/rss", headers={"If-None-Match": old_etag})
    assert after.status_code == 200
    assert after.headers["ETag"] != old_etag
    assert "<category>Beta</category>" in after.get_data(as_text=True)


def test_api_tag_mutations_clear_feed_cache(app, api_client, db):
    from app import cache as flask_cache

    created = api_client.post("/api/tags", headers=HEADERS, json={"name": "CacheTag"})
    assert created.status_code == 201
    tag_id = created.get_json()["id"]

    for method, path, payload in (
        ("post", "/api/tags", {"name": "AnotherTag"}),
        ("put", f"/api/tags/{tag_id}", {"name": "RenamedCacheTag"}),
        ("delete", f"/api/tags/{tag_id}", None),
    ):
        with app.app_context():
            flask_cache.set("rss_feed_posts", ["stale"], timeout=300)
            assert flask_cache.get("rss_feed_posts") == ["stale"]

        if payload is None:
            response = getattr(api_client, method)(path, headers=HEADERS)
        else:
            response = getattr(api_client, method)(path, headers=HEADERS, json=payload)
        assert response.status_code in (200, 201), method

        with app.app_context():
            assert flask_cache.get("rss_feed_posts") is None


def test_dashboard_views_trend_compares_last_30_days_to_prior_30_days(db):
    from app.routes.admin.helpers.dashboard import (
        _get_dashboard_metrics,
        invalidate_dashboard_cache,
    )

    post = Post(title="Views", slug="views-post", body="Body", published=True)
    db.session.add(post)
    db.session.flush()
    now = utc_now()
    db.session.add_all(
        [
            PageView(post_id=post.id, created_at=now - timedelta(days=40)),
            PageView(post_id=post.id, created_at=now - timedelta(days=45)),
            PageView(post_id=post.id, created_at=now - timedelta(days=50)),
            PageView(post_id=post.id, created_at=now - timedelta(days=1)),
        ]
    )
    db.session.commit()
    invalidate_dashboard_cache()

    metrics = _get_dashboard_metrics()

    assert metrics["total_views"] == 4
    assert metrics["views_trend"] == -66.7


def test_boundary_date_counts_include_same_day_rows_in_dashboard_and_api(
    db, api_client, monkeypatch
):
    import app.routes.admin.helpers.dashboard as dashboard_module
    import app.routes.api.stats as stats_module
    from app.routes.admin.helpers.dashboard import (
        _get_dashboard_metrics,
        invalidate_dashboard_cache,
    )

    fixed_now = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(dashboard_module, "utc_now", lambda: fixed_now)
    monkeypatch.setattr(stats_module, "utc_now", lambda: fixed_now)

    post = Post(title="Boundary", slug="boundary-post", body="Body", published=True)
    db.session.add(post)
    db.session.flush()
    db.session.add_all(
        [
            PageView(
                post_id=post.id,
                created_at=datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc),
            ),
            PageView(
                post_id=post.id,
                created_at=datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc),
            ),
            PageView(
                post_id=post.id,
                created_at=datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc),
            ),
            PageView(
                post_id=post.id,
                created_at=datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc),
            ),
        ]
    )
    db.session.add_all(
        [
            Subscriber(
                email="month@example.com",
                confirmed=True,
                created_at=datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc),
            ),
            Subscriber(
                email="before@example.com",
                confirmed=True,
                created_at=datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc),
            ),
        ]
    )
    db.session.commit()

    invalidate_dashboard_cache()
    metrics = _get_dashboard_metrics()

    assert metrics["total_views"] == 4
    assert metrics["new_this_month"] == 1
    assert metrics["views_trend"] == 100.0

    response = api_client.get("/api/stats", headers=HEADERS)
    assert response.status_code == 200
    data = response.get_json()
    assert data["total_views"] == 4
    assert data["total_subscribers"] == 2
    assert data["views_this_month"] == 2
    assert data["new_subscribers_this_month"] == 1


def test_sitemap_excludes_archived_projects(client, db):
    active = Project(title="Active", slug="active-project", body="", summary="", published=True)
    archived = Project(
        title="Archived",
        slug="archived-project",
        body="",
        summary="",
        published=True,
        archived=True,
    )
    db.session.add_all([active, archived])
    db.session.commit()

    response = client.get("/sitemap.xml")

    assert response.status_code == 200
    xml = response.get_data(as_text=True)
    assert "/projects/active-project" in xml
    assert "/projects/archived-project" not in xml


def test_safe_delete_file_with_allowed_root_deletes_only_inside_root(tmp_path):
    root = tmp_path / "uploads"
    root.mkdir()
    inside = root / "cover.png"
    inside.write_bytes(b"image")
    outside = tmp_path / "victim.txt"
    outside.write_text("keep")

    assert safe_delete_file(str(outside), allowed_root=str(root)) is False
    assert outside.exists()
    assert safe_delete_file(str(root / ".." / "victim.txt"), allowed_root=str(root)) is False
    assert outside.exists()
    assert safe_delete_file(str(root), allowed_root=str(root)) is False
    assert root.exists()

    assert safe_delete_file(str(inside), allowed_root=str(root)) is True
    assert not inside.exists()


def test_api_post_delete_keeps_files_outside_upload_root(app, api_client, db):
    upload_folder = app.config["UPLOAD_FOLDER"]
    victim = os.path.join(os.path.dirname(upload_folder), "cycle9-delete-victim.txt")
    with open(victim, "w", encoding="utf-8") as handle:
        handle.write("keep")
    try:
        relative = os.path.relpath(victim, upload_folder)
        post = Post(title="Delete Me", slug="delete-me", body="Body", image=relative)
        db.session.add(post)
        db.session.commit()

        response = api_client.delete(f"/api/posts/{post.id}", headers=HEADERS)

        assert response.status_code == 200
        assert os.path.exists(victim)
    finally:
        if os.path.exists(victim):
            os.remove(victim)


@pytest.mark.parametrize(
    "bad_tags",
    [
        ["Bad!!Tag"],
        ["   "],
        ["x" * 51],
        ["Bad\nTag"],
    ],
)
def test_api_post_create_rejects_invalid_tag_names(api_client, db, bad_tags):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Bad Tags", "body": "Body", "tags": bad_tags},
    )

    assert response.status_code == 400
    assert "tag" in response.get_json()["error"].lower()
    assert db.session.execute(db.select(Post)).scalars().all() == []
    assert db.session.execute(db.select(Tag)).scalars().all() == []


def test_api_post_create_accepts_valid_tag_with_space(api_client, db):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Good Tags", "body": "Body", "tags": ["Good Tag"]},
    )

    assert response.status_code == 201
    assert response.get_json()["tags"] == ["Good Tag"]


def test_api_post_update_rejects_invalid_tag_names_without_changing_tags(api_client, db):
    created = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Keep Tags", "body": "Body", "tags": ["Good Tag"]},
    )
    assert created.status_code == 201
    post_id = created.get_json()["id"]

    response = api_client.put(
        f"/api/posts/{post_id}",
        headers=HEADERS,
        json={"tags": ["Bad!!Tag", "Another"]},
    )

    assert response.status_code == 400
    assert "Bad!!Tag" in response.get_json()["error"]
    db.session.expire_all()
    post = db.session.get(Post, post_id)
    assert post is not None
    assert [tag.name for tag in post.tags] == ["Good Tag"]

    cleared = api_client.put(f"/api/posts/{post_id}", headers=HEADERS, json={"tags": None})
    assert cleared.status_code == 200
    assert cleared.get_json()["tags"] == []


def test_shared_tag_validator_rejects_tabs_and_newlines():
    from app.routes.admin.helpers.tags import validate_tag_name

    valid, _ = validate_tag_name("Web Security")
    assert valid is True
    for bad in ("Bad\tTab", "Bad\nNewline", "Bad!!Tag"):
        valid, _ = validate_tag_name(bad)
        assert valid is False
