"""Regression tests for the seventh bug audit cycle."""

from __future__ import annotations

import pytest

from app.models import Page, Post, Project, Series, Subscriber, Tag
from app.utils import generate_slug

API_KEY = "test-api-key-12345"
HEADERS = {"X-API-Key": API_KEY}


def test_list_posts_clamps_non_positive_pagination(api_client, db):
    for i in range(3):
        db.session.add(Post(title=f"Post {i}", slug=f"post-{i}", body="Body", published=True))
    db.session.commit()

    response = api_client.get("/api/posts?page=0&per_page=0", headers=HEADERS)

    assert response.status_code == 200
    data = response.get_json()
    assert data["page"] == 1
    assert data["per_page"] == 1
    assert data["total"] == 3
    assert len(data["posts"]) == 1

    response = api_client.get("/api/posts?page=-3&per_page=-5", headers=HEADERS)

    assert response.status_code == 200
    data = response.get_json()
    assert data["page"] == 1
    assert data["per_page"] == 1
    assert len(data["posts"]) == 1


def test_list_posts_caps_per_page_at_100(api_client, db):
    response = api_client.get("/api/posts?per_page=101", headers=HEADERS)

    assert response.status_code == 200
    assert response.get_json()["per_page"] == 100


def test_list_subscribers_clamps_non_positive_pagination(api_client, db):
    for i in range(3):
        db.session.add(Subscriber(email=f"subscriber-{i}@example.com"))
    db.session.commit()

    response = api_client.get("/api/subscribers?page=0&per_page=-5", headers=HEADERS)

    assert response.status_code == 200
    data = response.get_json()
    assert data["page"] == 1
    assert data["per_page"] == 1
    assert data["total"] == 3
    assert len(data["subscribers"]) == 1


def test_list_series_clamps_non_positive_pagination(api_client, db):
    for i in range(3):
        db.session.add(Series(name=f"Series {i}", slug=f"series-{i}"))
    db.session.commit()

    response = api_client.get("/api/series?page=-1&per_page=0", headers=HEADERS)

    assert response.status_code == 200
    data = response.get_json()
    assert data["page"] == 1
    assert data["per_page"] == 1
    assert data["total"] == 3
    assert len(data["series"]) == 1


@pytest.mark.parametrize("tags", [123, ["Alpha", 123], "Alpha", {"Alpha": 1}])
def test_create_post_rejects_non_list_or_non_string_tags(api_client, db, tags):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Bad Tags", "body": "Body", "tags": tags},
    )

    assert response.status_code == 400
    assert "tags" in response.get_json()["error"]
    assert db.session.execute(db.select(Tag)).scalars().all() == []


@pytest.mark.parametrize("tags", [123, ["Alpha", 123], "Alpha", {"Alpha": 1}])
def test_update_post_rejects_non_list_or_non_string_tags(api_client, db, tags):
    post = Post(title="Tags", slug="tags-post", body="Body")
    db.session.add(post)
    db.session.commit()

    response = api_client.put(f"/api/posts/{post.id}", headers=HEADERS, json={"tags": tags})

    assert response.status_code == 400
    assert "tags" in response.get_json()["error"]
    db.session.rollback()
    refreshed = db.session.get(Post, post.id)
    assert refreshed is not None
    assert refreshed.tags == []


def test_post_tags_accept_list_with_spaces(api_client, db):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Good Tags", "body": "Body", "tags": ["Good Tag"]},
    )

    assert response.status_code == 201
    assert response.get_json()["tags"] == ["Good Tag"]


def test_create_post_normalizes_the_supplied_slug(api_client, db):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Slug Test", "body": "Body", "slug": "My Slug/Weird?Name"},
    )

    assert response.status_code == 201
    assert response.get_json()["slug"] == "my-slugweirdname"
    assert response.get_json()["slug"] == generate_slug("My Slug/Weird?Name")


def test_create_post_normalizes_slug_before_uniqueness_check(api_client, db):
    db.session.add(Post(title="Existing", slug="my-slug", body="Body"))
    db.session.commit()

    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Duplicate", "body": "Body", "slug": "My Slug"},
    )

    assert response.status_code == 201
    assert response.get_json()["slug"] == "my-slug-2"


def test_update_post_normalizes_the_supplied_slug(api_client, db):
    post = Post(title="Slug Test", slug="slug-test", body="Body")
    db.session.add(post)
    db.session.commit()

    response = api_client.put(
        f"/api/posts/{post.id}",
        headers=HEADERS,
        json={"slug": "Another Slug/What?WOW"},
    )

    assert response.status_code == 200
    assert response.get_json()["slug"] == "another-slugwhatwow"


def test_update_post_empty_slug_falls_back_to_title(api_client, db):
    post = Post(title="Fallback Title", slug="old-slug", body="Body")
    db.session.add(post)
    db.session.commit()

    response = api_client.put(f"/api/posts/{post.id}", headers=HEADERS, json={"slug": ""})

    assert response.status_code == 200
    assert response.get_json()["slug"] == "fallback-title"


def test_post_symbol_only_slug_becomes_untitled(api_client, db):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Symbols", "body": "Body", "slug": "???"},
    )

    assert response.status_code == 201
    assert response.get_json()["slug"] == "untitled"


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("POST", "/api/posts", []),
        ("POST", "/api/pages", 123),
        ("POST", "/api/subscribers", 123),
        ("POST", "/api/tags", []),
        ("POST", "/api/series", []),
    ],
)
def test_api_mutations_reject_non_object_json(api_client, method, path, payload):
    response = api_client.open(path, method=method, headers=HEADERS, json=payload)

    assert response.status_code == 400
    assert response.get_json()["error"] == "Invalid JSON body"


def _seed_related_records(db):
    post = Post(title="Existing Post", slug="existing-post", body="Body", published=True)
    page = Page(title="Existing Page", slug="existing-page", body="Body")
    tag = Tag(name="ExistingTag", slug="existingtag")
    series = Series(name="Existing Series", slug="existing-series")
    db.session.add_all([post, page, tag, series])
    db.session.commit()
    return post, page, tag, series


@pytest.mark.parametrize(
    ("method", "path_template", "payload"),
    [
        ("POST", "/api/series/{series}/posts", []),
        ("POST", "/api/series/{series}/reorder", []),
        ("PUT", "/api/posts/{post}", ["x"]),
        ("PUT", "/api/pages/{page}", "x"),
        ("PUT", "/api/tags/{tag}", []),
        ("PUT", "/api/series/{series}", []),
    ],
)
def test_api_mutations_with_ids_reject_non_object_json(
    api_client, db, method, path_template, payload
):
    post, page, tag, series = _seed_related_records(db)
    path = path_template.format(post=post.id, page=page.id, tag=tag.id, series=series.id)

    response = api_client.open(path, method=method, headers=HEADERS, json=payload)

    assert response.status_code == 400
    assert response.get_json()["error"] == "Invalid JSON body"


@pytest.mark.parametrize("payload", [123, True, ["post_id", "platform"], "post_id platform"])
def test_track_share_rejects_non_object_json(client, db, sample_post, payload):
    response = client.post("/api/track-share", json=payload)

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid"


def test_track_share_still_accepts_json_object(client, db, sample_post):
    response = client.post(
        "/api/track-share", json={"post_id": sample_post.id, "platform": "twitter"}
    )

    assert response.status_code == 200
    assert response.get_json() == {"ok": True}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("summary", 0),
        ("summary", False),
        ("image", 0),
        ("image", False),
        ("slug", 0),
        ("slug", False),
    ],
)
def test_create_post_rejects_falsy_non_string_fields(api_client, db, field, value):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Falsy", "body": "Body", field: value},
    )

    assert response.status_code == 400
    assert field in response.get_json()["error"]
    assert db.session.execute(db.select(Post)).scalars().all() == []


def test_create_post_keeps_null_summary_and_image_behavior(api_client, db):
    response = api_client.post(
        "/api/posts",
        headers=HEADERS,
        json={"title": "Nulls", "body": "Body", "summary": None, "image": None},
    )

    assert response.status_code == 201
    data = response.get_json()
    assert data["summary"] == ""
    assert data["image"] is None


@pytest.mark.parametrize("value", [0, False])
def test_create_series_rejects_falsy_non_string_description(api_client, db, value):
    response = api_client.post(
        "/api/series", headers=HEADERS, json={"name": "ZeroDesc", "description": value}
    )

    assert response.status_code == 400
    assert "description" in response.get_json()["error"]
    assert db.session.execute(db.select(Series)).scalars().all() == []


def test_create_series_keeps_null_description_behavior(api_client, db):
    response = api_client.post(
        "/api/series", headers=HEADERS, json={"name": "NullDesc", "description": None}
    )

    assert response.status_code == 201
    assert response.get_json()["description"] == ""


def test_generate_unique_project_slug_normalizes_explicit_slug(db):
    from app.services.projects import generate_unique_project_slug

    slug = generate_unique_project_slug("Fallback", slug="My Project/Weird?Slug")

    assert slug == "my-projectweirdslug"


def test_create_project_normalizes_the_supplied_slug(api_client, db):
    response = api_client.post(
        "/api/projects",
        headers=HEADERS,
        json={"title": "Proj", "body": "Body", "slug": "My Project/Weird?Slug"},
    )

    assert response.status_code == 201
    assert response.get_json()["slug"] == "my-projectweirdslug"


def test_update_project_normalizes_the_supplied_slug(api_client, db):
    created = api_client.post(
        "/api/projects",
        headers=HEADERS,
        json={"title": "Project", "body": "Body"},
    )
    assert created.status_code == 201
    project_id = created.get_json()["id"]

    response = api_client.put(
        f"/api/projects/{project_id}",
        headers=HEADERS,
        json={"slug": "New Project Name"},
    )

    assert response.status_code == 200
    assert response.get_json()["slug"] == "new-project-name"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", 123),
        ("summary", 123),
        ("body", 123),
        ("landing_style", 123),
        ("repo_url", 123),
        ("nav_label", 123),
        ("hero_image", 123),
    ],
)
def test_create_project_rejects_non_string_fields(api_client, db, field, value):
    payload = {"title": "Project", "body": "Body", field: value}

    response = api_client.post("/api/projects", headers=HEADERS, json=payload)

    assert response.status_code == 400
    assert response.get_json()["error"] == f"{field} must be a string"
    assert db.session.execute(db.select(Project)).scalars().all() == []


def test_update_project_rejects_non_string_title(api_client, db):
    created = api_client.post(
        "/api/projects",
        headers=HEADERS,
        json={"title": "Project", "body": "Body"},
    )
    assert created.status_code == 201
    project_id = created.get_json()["id"]

    response = api_client.put(f"/api/projects/{project_id}", headers=HEADERS, json={"title": 123})

    assert response.status_code == 400
    assert response.get_json()["error"] == "title must be a string"


def test_project_api_still_creates_with_valid_strings(api_client, db):
    response = api_client.post(
        "/api/projects",
        headers=HEADERS,
        json={"title": "Good Project", "body": "Body"},
    )

    assert response.status_code == 201
    assert response.get_json()["slug"] == "good-project"
