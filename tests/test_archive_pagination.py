"""Archive cursor pagination keeps posts that share the boundary timestamp."""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from app.models import Post

TITLE_PATTERN = re.compile(r'class="archive-post-title"')


def _post(index: int, created_at: datetime) -> Post:
    return Post(
        title=f"Tied {index}",
        slug=f"tied-{index}",
        body="Body",
        summary="",
        published=True,
        created_at=created_at,
    )


def _older_link(html_body: str) -> str:
    match = re.search(r'<a href="([^"]+)" class="page-link">Older', html_body)
    assert match is not None
    return html.unescape(match.group(1))


def test_a_page_of_tied_posts_hands_the_rest_to_the_next_cursor(client, db):
    shared = datetime(2025, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    db.session.add_all([_post(index, shared) for index in range(201)])
    db.session.commit()

    first = client.get("/archive")
    assert first.status_code == 200
    first_body = first.get_data(as_text=True)
    assert len(TITLE_PATTERN.findall(first_body)) == 200
    assert 'href="/post/tied-0"' not in first_body

    second = client.get(_older_link(first_body))
    assert second.status_code == 200
    second_body = second.get_data(as_text=True)
    assert len(TITLE_PATTERN.findall(second_body)) == 1
    assert 'href="/post/tied-0"' in second_body


def test_a_year_filtered_page_keeps_tied_posts_in_that_year(client, db):
    shared = datetime(2025, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    db.session.add_all([_post(index, shared) for index in range(201)])
    db.session.commit()

    first = client.get("/archive?year=2025")
    assert first.status_code == 200
    first_body = first.get_data(as_text=True)
    assert 'href="/post/tied-0"' not in first_body

    second = client.get(_older_link(first_body))
    assert second.status_code == 200
    assert 'href="/post/tied-0"' in second.get_data(as_text=True)


def test_a_legacy_iso_cursor_still_paginates(client, db):
    base = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    db.session.add_all(
        [
            Post(
                title="Newest Post",
                slug="newest-post",
                body="Body",
                published=True,
                created_at=base,
            ),
            Post(
                title="Middle Post",
                slug="middle-post",
                body="Body",
                published=True,
                created_at=base - timedelta(hours=1),
            ),
            Post(
                title="Oldest Post",
                slug="oldest-post",
                body="Body",
                published=True,
                created_at=base - timedelta(hours=2),
            ),
        ]
    )
    db.session.commit()
    cursor = quote((base - timedelta(minutes=30)).isoformat())

    response = client.get(f"/archive?cursor={cursor}&direction=next")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Newest Post" not in body
    assert "Middle Post" in body
    assert "Oldest Post" in body
