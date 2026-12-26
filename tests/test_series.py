import pytest

from app.models import Post, PostSeries, Series
from app.utils import utc_now
from sqlalchemy.exc import IntegrityError, OperationalError


def test_series_list_authenticated(authenticated_client, db):
    """Test series list page loads for authenticated admin."""
    response = authenticated_client.get("/admin/series")
    assert response.status_code == 200


def test_series_list_empty(authenticated_client, db):
    """Test series list with no series."""
    response = authenticated_client.get("/admin/series")
    assert response.status_code == 200
    assert b"No series found" in response.data or b"series" in response.data.lower()


def test_series_new_get(authenticated_client):
    """Test series new page loads."""
    response = authenticated_client.get("/admin/series/new")
    assert response.status_code == 200
    assert b"New Series" in response.data or b"name" in response.data.lower()


def test_series_new_post_valid(authenticated_client, db):
    """Test creating a valid series."""
    response = authenticated_client.post(
        "/admin/series/new",
        data={"name": "Test Series", "description": "A test series", "slug": "test-series"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Test Series" in response.data
    series = db.session.execute(
        db.select(Series).filter_by(slug="test-series")
    ).scalar_one_or_none()
    assert series is not None
    assert series.name == "Test Series"


def test_series_new_post_duplicate_slug(authenticated_client, db):
    """Test creating series with duplicate slug fails."""
    series = Series(name="Existing Series", slug="existing-series")
    db.session.add(series)
    db.session.commit()
    response = authenticated_client.post(
        "/admin/series/new",
        data={"name": "New Series", "slug": "existing-series"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"already exists" in response.data.lower()


def test_series_edit_get(authenticated_client, db):
    """Test series edit page loads."""
    series = Series(name="Edit Me", slug="edit-me")
    db.session.add(series)
    db.session.commit()
    response = authenticated_client.get(f"/admin/series/{series.id}/edit")
    assert response.status_code == 200
    assert b"Edit Me" in response.data


def test_series_edit_post_valid(authenticated_client, db):
    """Test editing a series."""
    series = Series(name="Old Name", slug="old-slug")
    db.session.add(series)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/series/{series.id}/edit",
        data={"name": "New Name", "slug": "new-slug", "description": "Updated"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"New Name" in response.data
    db.session.expire(series)
    series = db.session.get(Series, series.id)
    assert series.name == "New Name"
    assert series.slug == "new-slug"


def test_series_delete(authenticated_client, db):
    """Test deleting a series."""
    series = Series(name="Delete Me", slug="delete-me")
    db.session.add(series)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/series/{series.id}/delete",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"deleted successfully" in response.data.lower()
    deleted = db.session.execute(db.select(Series).filter_by(id=series.id)).scalar_one_or_none()
    assert deleted is None


def test_series_posts_get(authenticated_client, db, sample_post):
    """Test series posts page loads."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()
    response = authenticated_client.get(f"/admin/series/{series.id}/posts")
    assert response.status_code == 200
    assert b"My Series" in response.data


def test_series_posts_add_post(authenticated_client, db, sample_post):
    """Test adding a post to a series."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/series/{series.id}/posts",
        data={"action": "add", "post_id": sample_post.id},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"added to series" in response.data.lower()
    ps = db.session.execute(
        db.select(PostSeries).filter_by(series_id=series.id, post_id=sample_post.id)
    ).scalar_one_or_none()
    assert ps is not None


def test_series_posts_remove_post(authenticated_client, db, sample_post):
    """Test removing a post from a series."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()
    ps = PostSeries(series_id=series.id, post_id=sample_post.id, order_index=1)
    db.session.add(ps)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/series/{series.id}/posts",
        data={"action": "remove", "post_series_id": ps.id},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"removed from series" in response.data.lower()
    deleted = db.session.execute(db.select(PostSeries).filter_by(id=ps.id)).scalar_one_or_none()
    assert deleted is None


def test_series_create_error_hides_database_detail(authenticated_client, db, monkeypatch):
    """A failed write must not put the driver's exception text into the page."""

    def boom():
        raise IntegrityError("INSERT INTO series", {}, Exception("slug column detail"))

    monkeypatch.setattr(db.session, "commit", boom)
    response = authenticated_client.post(
        "/admin/series/new",
        data={"name": "Broken", "slug": "broken"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "slug column detail" not in body
    assert "INSERT INTO" not in body
    assert "already exists" in body.lower()


def test_series_delete_error_hides_database_detail(authenticated_client, db, monkeypatch):
    """A failed delete must not put the driver's exception text into the page."""
    series = Series(name="Delete Me", slug="delete-me")
    db.session.add(series)
    db.session.commit()

    def boom():
        raise OperationalError("DELETE FROM series", {}, Exception("foreign key detail"))

    monkeypatch.setattr(db.session, "commit", boom)
    response = authenticated_client.post(
        f"/admin/series/{series.id}/delete",
        follow_redirects=True,
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "foreign key detail" not in body
    assert "DELETE FROM" not in body
    assert "database error occurred" in body.lower()


def test_series_reorder_error_hides_database_detail(authenticated_client, db, monkeypatch):
    """A failed reorder must not put the driver's exception text into the JSON body."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()

    def boom():
        raise OperationalError("UPDATE post_series", {}, Exception("order column detail"))

    monkeypatch.setattr(db.session, "commit", boom)
    response = authenticated_client.post(
        f"/admin/series/{series.id}/reorder",
        json={"order": [{"id": 1, "order": 2}]},
        content_type="application/json",
    )
    assert response.status_code == 500
    body = response.get_data(as_text=True)
    assert "order column detail" not in body
    assert "UPDATE" not in body
    assert "error" in body.lower()


def test_series_reorder(authenticated_client, db, sample_post):
    """Test reordering posts in a series via AJAX."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()
    ps = PostSeries(series_id=series.id, post_id=sample_post.id, order_index=1)
    db.session.add(ps)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/series/{series.id}/reorder",
        json={"order": [{"id": ps.id, "order": 2}]},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json["success"] is True
    db.session.expire(ps)
    ps = db.session.get(PostSeries, ps.id)
    assert ps.order_index == 2


def test_post_in_series_with_zero_order_renders_part_one(client, db):
    """A series entry numbered from zero is still the first part to the reader."""
    series = Series(name="Zero Series", slug="zero-series")
    post = Post(
        title="Zero Part",
        slug="zero-part",
        body="Body.",
        summary="",
        published=True,
        published_at=utc_now(),
    )
    db.session.add_all([series, post])
    db.session.commit()
    db.session.add(PostSeries(series_id=series.id, post_id=post.id, order_index=0))
    db.session.commit()

    response = client.get("/post/zero-part")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Part 1 of" in html
    assert "Part 0 of" not in html
    assert "Zero Series" in html


def test_post_series_parts_follow_order_when_order_indexes_have_gaps(client, db):
    """Gaps in order_index do not leak into the part numbers readers see."""
    series = Series(name="Gap Series", slug="gap-series")
    posts = []
    order_indexes = (0, 5, 10)
    for position in range(1, len(order_indexes) + 1):
        post = Post(
            title=f"Gap Part {position}",
            slug=f"gap-part-{position}",
            body="Body.",
            summary="",
            published=True,
            published_at=utc_now(),
        )
        posts.append(post)
        db.session.add(post)
    db.session.add(series)
    db.session.commit()
    db.session.add_all(
        [
            PostSeries(series_id=series.id, post_id=post.id, order_index=order_index)
            for post, order_index in zip(posts, order_indexes)
        ]
    )
    db.session.commit()

    for position, post in enumerate(posts, start=1):
        response = client.get(f"/post/{post.slug}")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert f"Part {position} of" in html
        assert "Gap Series" in html


def test_series_posts_reorder_malformed_value_redirects(authenticated_client, db):
    """A non-numeric reorder value flashes an error and redirects instead of raising."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/series/{series.id}/posts",
        data={"action": "reorder", "post_order[]": ["not-an-int"]},
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/admin/series/{series.id}/posts")


def test_series_posts_add_nonexistent_post_leaves_no_orphan(authenticated_client, db):
    """A post that no longer exists is refused and the management page still renders."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/series/{series.id}/posts",
        data={"action": "add", "post_id": "999999"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Manage Posts" in response.data
    assert b"That post no longer exists." in response.data
    entries = (
        db.session.execute(db.select(PostSeries).filter_by(series_id=series.id)).scalars().all()
    )
    assert entries == []


def test_series_posts_duplicate_add_is_handled(authenticated_client, db, sample_post):
    """Adding a post already in the series warns instead of duplicating or failing."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()
    db.session.add(PostSeries(series_id=series.id, post_id=sample_post.id, order_index=1))
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/series/{series.id}/posts",
        data={"action": "add", "post_id": sample_post.id},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"already in this series" in response.data.lower()
    entries = (
        db.session.execute(
            db.select(PostSeries).filter_by(series_id=series.id, post_id=sample_post.id)
        )
        .scalars()
        .all()
    )
    assert len(entries) == 1


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "not-a-dict",
        {},
        {"order": None},
        {"order": "not-a-list"},
        {"order": {}},
        {"order": ["not-a-dict"]},
        {"order": [None]},
        {"order": [{}]},
        {"order": [{"id": None, "order": 1}]},
        {"order": [{"id": 1, "order": None}]},
        {"order": [{"id": True, "order": 1}]},
        {"order": [{"id": 1, "order": False}]},
        {"order": [{"id": "not-an-int", "order": 1}]},
        {"order": [{"id": 1, "order": "not-an-int"}]},
        {"order": [{"id": [], "order": 1}]},
        {"order": [{"id": {}, "order": 1}]},
        {"order": [{"id": 1, "order": []}]},
        {"order": [{"id": 1, "order": {}}]},
    ],
)
def test_series_reorder_json_rejects_invalid_shapes(authenticated_client, db, payload):
    """Malformed JSON reorder payloads are rejected as bad requests."""
    series = Series(name="My Series", slug="my-series")
    db.session.add(series)
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/series/{series.id}/reorder",
        json=payload,
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json == {"error": "Invalid request"}


def test_series_posts_page_renders_with_a_missing_post(authenticated_client, db):
    """A PostSeries row whose post is gone does not break the management page."""
    series = Series(name="Orphan Series", slug="orphan-series")
    db.session.add(series)
    db.session.commit()
    db.session.add(PostSeries(series_id=series.id, post_id=999999, order_index=1))
    db.session.commit()

    response = authenticated_client.get(f"/admin/series/{series.id}/posts")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Orphan Series" in body
    assert "Missing post" in body


def test_series_new_validation_error_keeps_submitted_values(authenticated_client, db):
    """A rejected new series form keeps the submitted values visible."""
    existing = Series(name="Existing Series", slug="existing-series")
    db.session.add(existing)
    db.session.commit()

    response = authenticated_client.post(
        "/admin/series/new",
        data={
            "name": "Draft Series Name",
            "slug": "existing-series",
            "description": "Draft description text",
        },
    )

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "already exists" in html.lower()
    assert 'value="Draft Series Name"' in html
    assert 'value="existing-series"' in html
    assert ">Draft description text</textarea>" in html


def test_series_edit_validation_error_keeps_submitted_values(authenticated_client, db):
    """A rejected series edit form shows the submitted values, not the stored ones."""
    series = Series(
        name="Original Series Name",
        slug="original-series",
        description="Original description text",
    )
    other = Series(name="Other Series", slug="other-series")
    db.session.add_all([series, other])
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/series/{series.id}/edit",
        data={
            "name": "Edited Series Name",
            "slug": "other-series",
            "description": "Edited description text",
        },
    )

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "already exists" in html.lower()
    assert 'value="Edited Series Name"' in html
    assert 'value="other-series"' in html
    assert ">Edited description text</textarea>" in html
    assert "Original description text" not in html
    assert 'value="Original Series Name"' not in html


def test_series_new_missing_name_keeps_submitted_values(authenticated_client):
    """An empty series name still retains the other submitted fields."""
    response = authenticated_client.post(
        "/admin/series/new",
        data={
            "name": "",
            "slug": "wanted-slug",
            "description": "Kept description",
        },
    )

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Series name is required." in html
    assert 'value="wanted-slug"' in html
    assert ">Kept description</textarea>" in html
