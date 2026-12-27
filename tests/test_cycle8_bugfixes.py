"""Regression tests for the eighth bug audit cycle."""

from __future__ import annotations

import base64
import html
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from app.models import Post, Project, ProjectDocument, SiteSettings, Tag

API_KEY = "test-api-key-12345"
HEADERS = {"X-API-Key": API_KEY}


def _docs_project(db, *, root: str = "docs") -> Project:
    project = Project(
        title="Docs Project",
        slug="docs-project",
        body="",
        summary="",
        published=True,
        docs_enabled=True,
        github_owner="example",
        github_repository="sample",
        github_docs_ref="main",
        github_docs_root=root,
    )
    db.session.add(project)
    db.session.commit()
    return project


class _DocsClient:
    def __init__(self, files: dict[str, str]):
        self.files = files
        self.commit_sha = "a" * 40
        self.etag = '"v1"'
        self.sent_etags: list[str | None] = []
        self.tree_requests = 0
        self.content_requests: list[str] = []

    def get_json(self, path_segments, *, params=None, etag=None):
        kind = path_segments[3]
        if kind == "commits":
            self.sent_etags.append(etag)
            if etag is not None:
                return SimpleNamespace(data=None, etag=etag, not_modified=True)
            return SimpleNamespace(
                data={"sha": self.commit_sha}, etag=self.etag, not_modified=False
            )
        if kind == "git":
            self.tree_requests += 1
            tree = [
                {
                    "path": path,
                    "type": "blob",
                    "mode": "100644",
                    "size": len(body.encode()),
                }
                for path, body in self.files.items()
            ]
            return SimpleNamespace(
                data={"tree": tree, "truncated": False}, etag=None, not_modified=False
            )
        upstream_path = "/".join(path_segments[4:])
        self.content_requests.append(upstream_path)
        payload = base64.b64encode(self.files[upstream_path].encode()).decode()
        return SimpleNamespace(
            data={"encoding": "base64", "content": payload},
            etag=None,
            not_modified=False,
        )


def test_docs_sync_refreshes_snapshot_when_the_source_root_changes(db):
    from app.services.project_docs_sync import sync_project_docs

    project = _docs_project(db)
    local_document = ProjectDocument(
        project=project,
        version_key="current",
        path="local.md",
        title="Local",
        body="Local body",
        published=True,
    )
    db.session.add(local_document)
    db.session.commit()
    files = {"docs/one.md": "# One", "guides/two.md": "# Two"}

    first_client = _DocsClient(files)
    snapshot = sync_project_docs(project.id, client=first_client)
    assert first_client.sent_etags == [None]
    assert first_client.tree_requests == 1
    assert snapshot.source_config is not None
    assert len(snapshot.source_config) == 64
    first_fingerprint = snapshot.source_config
    assert {doc.path for doc in project.documents if doc.snapshot_id == snapshot.id} == {"one.md"}

    second_client = _DocsClient(files)
    same = sync_project_docs(project.id, client=second_client)
    assert second_client.sent_etags == ['"v1"']
    assert second_client.tree_requests == 0
    assert same.id == snapshot.id

    project.github_docs_root = "guides"
    db.session.commit()
    third_client = _DocsClient(files)
    refreshed = sync_project_docs(project.id, client=third_client)
    assert third_client.sent_etags == [None]
    assert third_client.tree_requests == 1
    assert third_client.content_requests == ["guides/two.md"]
    assert refreshed.id == snapshot.id
    assert refreshed.source_config != first_fingerprint
    assert refreshed.file_count == 1
    assert {doc.path for doc in project.documents if doc.snapshot_id == refreshed.id} == {"two.md"}
    assert local_document.snapshot_id is None
    assert db.session.get(ProjectDocument, local_document.id) is not None


def test_docs_sync_rescans_a_legacy_snapshot_without_source_config(db):
    from app.services.project_docs_sync import sync_project_docs

    project = _docs_project(db)
    files = {"docs/one.md": "# One"}
    snapshot = sync_project_docs(project.id, client=_DocsClient(files))
    snapshot.source_config = None
    db.session.commit()

    client = _DocsClient(files)
    refreshed = sync_project_docs(project.id, client=client)

    assert client.sent_etags == [None]
    assert client.tree_requests == 1
    assert refreshed.id == snapshot.id
    assert refreshed.source_config is not None
    assert {doc.path for doc in project.documents if doc.snapshot_id == refreshed.id} == {"one.md"}


def _project(db, title: str, slug: str, *, archived: bool, show_in_nav: bool) -> Project:
    project = Project(
        title=title,
        slug=slug,
        body="",
        summary="",
        published=True,
        show_in_nav=show_in_nav,
        archived=archived,
    )
    db.session.add(project)
    db.session.commit()
    return project


def test_classic_navigation_and_project_helpers_exclude_archived_projects(app, db):
    from app.services.navigation import PROJECTS_GROUP_KEY, resolve_navigation
    from app.services.projects import (
        get_published_project,
        list_dropdown_projects,
        list_nav_projects,
        list_published_projects,
    )

    active_nav = _project(db, "Active Nav", "active-nav", archived=False, show_in_nav=True)
    archived_nav = _project(db, "Retired Nav", "retired-nav", archived=True, show_in_nav=True)
    active_drop = _project(db, "Active Drop", "active-drop", archived=False, show_in_nav=False)
    archived_drop = _project(db, "Retired Drop", "retired-drop", archived=True, show_in_nav=False)
    settings = SiteSettings.get_instance()
    settings.show_projects_in_menu = True
    settings.projects_menu_label = "Projects"
    db.session.commit()

    with app.test_request_context("/"):
        nav = resolve_navigation()

    item_keys = {item.key for item in nav.items}
    assert f"project:{active_nav.id}" in item_keys
    assert f"project:{archived_nav.id}" not in item_keys
    group = next(item for item in nav.items if item.key == PROJECTS_GROUP_KEY)
    child_keys = {child.key for child in group.children}
    assert f"project:{active_drop.id}" in child_keys
    assert f"project:{archived_drop.id}" not in child_keys

    assert [project.slug for project in list_published_projects()] == [
        "active-drop",
        "active-nav",
    ]
    assert [project.slug for project in list_nav_projects()] == ["active-nav"]
    assert [project.slug for project in list_dropdown_projects()] == ["active-drop"]
    assert get_published_project("retired-nav").id == archived_nav.id


def _archive_post(index: int, created_at: datetime) -> Post:
    return Post(
        title=f"Entry {index:03d}",
        slug=f"entry-{index:03d}",
        body="Body",
        summary="",
        published=True,
        created_at=created_at,
    )


def _older_link(body: str) -> str | None:
    match = re.search(r'<a href="([^"]+)" class="page-link">Older', body)
    return html.unescape(match.group(1)) if match else None


def _newer_link(body: str) -> str | None:
    match = re.search(r'<a href="([^"]+)" class="page-link">&larr; Newer', body)
    return html.unescape(match.group(1)) if match else None


def _archive_section(body: str) -> str:
    return body.split('class="archive-list', 1)[1].split("</section>", 1)[0]


def test_archive_newer_navigation_returns_the_previous_page_and_keeps_its_link(client, db):
    base = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    db.session.add_all(
        [_archive_post(index, base - timedelta(minutes=index)) for index in range(450)]
    )
    db.session.commit()

    first = client.get("/archive")
    assert first.status_code == 200
    first_body = first.get_data(as_text=True)
    first_section = _archive_section(first_body)
    assert 'href="/post/entry-000"' in first_section
    assert 'href="/post/entry-200"' not in first_section
    assert _newer_link(first_body) is None

    second_body = client.get(_older_link(first_body)).get_data(as_text=True)
    second_section = _archive_section(second_body)
    assert 'href="/post/entry-200"' in second_section
    assert 'href="/post/entry-399"' in second_section
    assert 'href="/post/entry-400"' not in second_section

    third_body = client.get(_older_link(second_body)).get_data(as_text=True)
    third_section = _archive_section(third_body)
    assert 'href="/post/entry-400"' in third_section
    assert 'href="/post/entry-449"' in third_section
    newer_from_third = _newer_link(third_body)
    assert newer_from_third is not None

    back_body = client.get(newer_from_third).get_data(as_text=True)
    back_section = _archive_section(back_body)
    assert 'href="/post/entry-200"' in back_section
    assert 'href="/post/entry-399"' in back_section
    assert 'href="/post/entry-000"' not in back_section
    assert 'href="/post/entry-400"' not in back_section
    newer_from_back = _newer_link(back_body)
    assert newer_from_back is not None

    first_again = client.get(newer_from_back).get_data(as_text=True)
    first_again_section = _archive_section(first_again)
    assert 'href="/post/entry-000"' in first_again_section
    assert 'href="/post/entry-200"' not in first_again_section
    assert _newer_link(first_again) is None


def test_archive_does_not_offer_older_when_no_matching_posts_are_older(client, db):
    base = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    db.session.add_all(
        [_archive_post(index, base - timedelta(minutes=index)) for index in range(200)]
    )
    db.session.add(_archive_post(999, datetime(2024, 12, 31, 12, 0, 0, tzinfo=timezone.utc)))
    db.session.commit()

    response = client.get("/archive?year=2025")

    assert response.status_code == 200
    assert _older_link(response.get_data(as_text=True)) is None


def test_year_filtered_cursor_cannot_hide_in_year_posts(client, db):
    base = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    db.session.add_all(
        [
            _archive_post(0, base),
            _archive_post(1, base - timedelta(days=1)),
            _archive_post(2, datetime(2026, 2, 1, 12, 0, 0, tzinfo=timezone.utc)),
        ]
    )
    db.session.commit()
    cursor = quote(datetime(2027, 1, 1, tzinfo=timezone.utc).isoformat())

    response = client.get(f"/archive?year=2025&direction=next&cursor={cursor}")

    assert response.status_code == 200
    section = _archive_section(response.get_data(as_text=True))
    assert 'href="/post/entry-000"' in section
    assert 'href="/post/entry-001"' in section
    assert 'href="/post/entry-002"' not in section


def test_search_suggestions_follow_fts_order_and_hide_unpublished_posts(client, db, monkeypatch):
    low = Post(
        title="Low Rank",
        slug="low-rank",
        body="common term",
        summary="Low",
        published=True,
    )
    high = Post(
        title="High Rank",
        slug="high-rank",
        body="common term",
        summary="High",
        published=True,
    )
    secret = Post(
        title="Secret Draft",
        slug="secret-draft",
        body="common term",
        summary="Secret",
        published=False,
    )
    db.session.add_all([low, high, secret])
    db.session.commit()

    import app.routes.public.browse as browse

    monkeypatch.setattr(
        browse,
        "_fts_search",
        lambda query: [(secret.id, -99.0), (high.id, -9.0), (low.id, -1.0)],
    )

    response = client.get("/search/suggest?q=common")

    assert response.status_code == 200
    suggestions = response.get_json()["suggestions"]
    assert [item["title"] for item in suggestions] == ["High Rank", "Low Rank"]


def _release(release_id: int) -> dict:
    return {
        "id": release_id,
        "tag_name": f"v{release_id}",
        "name": f"Release {release_id}",
        "html_url": f"https://github.com/example/sample/releases/tag/v{release_id}",
        "published_at": "2026-01-01T00:00:00Z",
        "created_at": "2026-01-01T00:00:00Z",
        "prerelease": False,
        "draft": False,
        "assets": [],
    }


class _ReleasesClient:
    def __init__(self, pages: dict[int, list[dict]]):
        self.pages = pages
        self.calls: list[tuple[int, str | None]] = []

    def get_json(self, path_segments, *, params=None, etag=None):
        page = (params or {}).get("page", 1)
        self.calls.append((page, etag))
        return SimpleNamespace(
            data=self.pages.get(page, []), etag='"release-etag"', not_modified=False
        )


def _releases_project(db) -> Project:
    project = Project(
        title="Releases",
        slug="releases",
        body="",
        summary="",
        published=True,
        github_owner="example",
        github_repository="sample",
        releases_enabled=True,
    )
    db.session.add(project)
    db.session.commit()
    return project


def test_release_sync_accepts_exactly_the_maximum_pages(db, monkeypatch):
    from app.services import project_releases

    monkeypatch.setattr(project_releases, "PAGE_SIZE", 2)
    monkeypatch.setattr(project_releases, "MAX_RELEASE_PAGES", 2)
    project = _releases_project(db)
    releases = [_release(index) for index in range(1, 5)]
    client = _ReleasesClient({1: releases[:2], 2: releases[2:4], 3: []})

    result = project_releases.sync_project_releases(project.id, client=client)

    assert sorted(release.tag_name for release in result) == ["v1", "v2", "v3", "v4"]
    assert client.calls == [(1, None), (2, None), (3, None)]


def test_release_sync_rejects_more_than_the_maximum_pages(db, monkeypatch):
    from app.services import project_releases

    monkeypatch.setattr(project_releases, "PAGE_SIZE", 2)
    monkeypatch.setattr(project_releases, "MAX_RELEASE_PAGES", 2)
    project = _releases_project(db)
    releases = [_release(index) for index in range(1, 6)]
    client = _ReleasesClient({1: releases[:2], 2: releases[2:4], 3: releases[4:]})

    with pytest.raises(project_releases.ProjectDocsSyncError, match="page limit"):
        project_releases.sync_project_releases(project.id, client=client)


def test_validate_tags_rejects_a_trailing_newline():
    from app.validators import validate_tags

    tags, error = validate_tags(["python\n"])
    assert tags is None
    assert error is not None

    valid, valid_error = validate_tags(["python-flask_3"])
    assert valid == ["python-flask_3"]
    assert valid_error is None


def test_create_tag_api_rejects_a_trailing_newline(api_client, db):
    response = api_client.post("/api/tags", headers=HEADERS, json={"name": "python\n"})

    assert response.status_code == 400
    assert response.get_json() is not None
    assert db.session.execute(db.select(Tag)).scalars().all() == []


def test_highlight_query_does_not_match_or_break_html_entities():
    from app.search import highlight_query

    assert highlight_query("Tom & Jerry", "amp") == "Tom &amp; Jerry"
    assert highlight_query("Tom & Jerry", "Jerry") == "Tom &amp; <mark>Jerry</mark>"
    assert highlight_query("a < b & c", "a < b") == "<mark>a &lt; b</mark> &amp; c"
