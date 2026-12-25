"""Deleting a post removes it from the full-text index in a committed transaction."""

from __future__ import annotations

from app.models import Post
from app.search import search, sync_fts
from app.utils import utc_now

API_KEY = "test-api-key-12345"


def _indexed_post(db, title: str, slug: str) -> Post:
    post = Post(
        title=title,
        slug=slug,
        body=f"{title} body text",
        summary="",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    assert sync_fts(post.id, post.title, post.body, post.summary, True) is True
    db.session.commit()
    return post


def _found_ids(term: str) -> list[int]:
    return [row[0] for row in search(term)]


def test_admin_delete_commits_the_fts_removal(authenticated_client, db):
    post = _indexed_post(db, "Zebra Quantum", "zebra-quantum")
    post_id = post.id

    response = authenticated_client.post(f"/admin/delete/{post_id}")

    assert response.status_code == 302
    db.session.remove()
    assert post_id not in _found_ids("Zebra")


def test_admin_bulk_delete_commits_the_fts_removal(authenticated_client, db):
    first = _indexed_post(db, "Rhino Quantum", "rhino-quantum")
    second = _indexed_post(db, "Rhino Nebula", "rhino-nebula")
    first_id, second_id = first.id, second.id

    response = authenticated_client.post(
        "/admin/bulk",
        data={"action": "delete", "post_ids": [str(first_id), str(second_id)]},
    )

    assert response.status_code == 302
    db.session.remove()
    found = _found_ids("Rhino")
    assert first_id not in found
    assert second_id not in found


def test_api_delete_commits_the_fts_removal(api_client, db):
    post = _indexed_post(db, "Rhino Quantum", "rhino-quantum")
    post_id = post.id

    response = api_client.delete(
        f"/api/posts/{post_id}",
        headers={"X-API-Key": API_KEY},
    )

    assert response.status_code == 200
    db.session.remove()
    assert post_id not in _found_ids("Rhino")
