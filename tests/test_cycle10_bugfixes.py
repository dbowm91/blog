"""Regression tests for the tenth bug audit cycle."""

from __future__ import annotations

import base64
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from app.models import Post, Project, ProjectDocumentAsset, Subscriber
from app.utils import utc_now

API_KEY = "test-api-key-12345"
HEADERS = {"X-API-Key": API_KEY}
MAX_CSS_BYTES = 50 * 1024


def _directive(csp: str, name: str) -> list[str]:
    for part in csp.split(";"):
        stripped = part.strip()
        if stripped.startswith(name + " "):
            return stripped.split()[1:]
    return []


@pytest.mark.parametrize(
    ("storage_kwargs", "expected_origin", "unexpected_fragment"),
    [
        (
            {"s3_bucket": "blog-media", "s3_region": "eu-west-1"},
            "https://blog-media.s3.eu-west-1.amazonaws.com",
            None,
        ),
        (
            {
                "s3_bucket": "blog-media",
                "s3_region": "eu-west-1",
                "s3_public_url": "https://media.example.test/files",
            },
            "https://media.example.test",
            "blog-media.s3",
        ),
    ],
)
def test_csp_allows_s3_storage_origin_for_images_and_fonts(
    app, client, storage_kwargs, expected_origin, unexpected_fragment
):
    original_storage = app.devlog_config.storage
    replacement = replace(original_storage, backend="s3", **storage_kwargs)
    previous_debug = app.debug
    object.__setattr__(app.devlog_config, "storage", replacement)
    try:
        response = client.get("/media/download/not-an-attachment")
        csp = response.headers["Content-Security-Policy"]
        assert expected_origin in _directive(csp, "img-src")
        assert expected_origin in _directive(csp, "font-src")
        assert expected_origin in _directive(csp, "media-src")

        app.debug = True
        debug_response = client.get("/media/download/not-an-attachment")
        report_only = debug_response.headers["Content-Security-Policy-Report-Only"]
        assert expected_origin in _directive(report_only, "img-src")
        assert expected_origin in _directive(report_only, "font-src")
        assert expected_origin in _directive(report_only, "media-src")
        if unexpected_fragment is not None:
            assert unexpected_fragment not in csp
    finally:
        app.debug = previous_debug
        object.__setattr__(app.devlog_config, "storage", original_storage)


def _tamper(ciphertext: str) -> str:
    raw = bytearray(base64.b64decode(ciphertext))
    raw[-1] ^= 0xFF
    return base64.b64encode(bytes(raw)).decode("ascii")


def test_decrypt_wraps_invalid_tag_in_encryption_error():
    from app.services import encryption

    encrypted = encryption.encrypt("sensitive value")
    with pytest.raises(encryption.EncryptionError):
        encryption.decrypt(_tamper(encrypted))


def test_webhook_decrypt_wraps_invalid_tag_in_webhook_encryption_error():
    from app import webhook_encryption

    encrypted = webhook_encryption.encrypt_webhook_secret("hook secret")
    with pytest.raises(webhook_encryption.WebhookEncryptionError):
        webhook_encryption.decrypt_webhook_secret(_tamper(encrypted))


def test_api_create_subscriber_returns_existing_for_different_case(api_client, db):
    existing = Subscriber(email="reader@example.com", confirmed=True)
    db.session.add(existing)
    db.session.commit()

    response = api_client.post(
        "/api/subscribers",
        headers=HEADERS,
        json={"email": "Reader@Example.COM"},
    )

    assert response.status_code == 200
    assert response.get_json()["id"] == existing.id
    subscribers = db.session.execute(select(Subscriber)).scalars().all()
    assert [subscriber.email for subscriber in subscribers] == ["reader@example.com"]


def test_api_create_subscriber_normalizes_email_against_public_route(api_client, db):
    response = api_client.post(
        "/api/subscribers",
        headers=HEADERS,
        json={"email": "  Reader@Example.COM  "},
    )

    assert response.status_code == 201
    assert response.get_json()["email"] == "reader@example.com"

    with patch("app.routes.public.subscribe._try_send_confirmation", return_value=True):
        public_response = api_client.post("/subscribe", data={"email": "reader@example.com"})

    assert public_response.status_code == 302
    subscribers = db.session.execute(select(Subscriber)).scalars().all()
    assert [subscriber.email for subscriber in subscribers] == ["reader@example.com"]


def test_save_profile_deletes_new_avatar_when_user_row_is_missing(db, monkeypatch):
    from app.services import profile as profile_service

    deleted: list[str] = []
    monkeypatch.setattr(profile_service, "_store_avatar", lambda avatar: ("new-avatar.png", ""))
    monkeypatch.setattr(profile_service, "_delete_stored_file", deleted.append)

    ok, error = profile_service.save_profile(
        SimpleNamespace(id=999999),
        profile_service.ProfilePayload(display_name="Name", bio_short="", bio_full=""),
        object(),
        False,
    )

    assert ok is False
    assert error == "User not found."
    assert deleted == ["new-avatar.png"]


def test_theme_preview_truncates_multibyte_css_by_bytes(authenticated_client):
    loaded_dark = SimpleNamespace(
        descriptor=SimpleNamespace(canonical_name="Dark"),
        legacy_vars={},
        is_dark=True,
        diagnostics=SimpleNamespace(warnings=[]),
    )
    loaded_light = SimpleNamespace(
        descriptor=SimpleNamespace(canonical_name="Light"),
        legacy_vars={},
        is_dark=False,
        diagnostics=SimpleNamespace(warnings=[]),
    )
    mock_service = MagicMock()
    mock_registry = MagicMock()
    mock_registry.resolve.return_value = MagicMock()
    mock_registry.load.side_effect = [loaded_dark, loaded_light]
    mock_service.get_registry.return_value = mock_registry

    oversized = "é" * 30000
    with (
        patch("app.routes.admin.settings.get_theme_service", return_value=mock_service),
        patch(
            "app.routes.admin.settings.to_legacy_css",
            side_effect=[oversized, ":root { --text: #000; }"],
        ),
    ):
        response = authenticated_client.post(
            "/admin/settings/theme/preview",
            data={"theme_dark_name": "Dark", "theme_light_name": "Light"},
        )

    assert response.status_code == 200
    payload = response.get_json()
    assert len(payload["dark_css"].encode("utf-8")) <= MAX_CSS_BYTES
    assert len(payload["dark_css"]) < len(oversized)
    assert "Dark theme CSS truncated (exceeded 50KB limit)." in payload["warnings"]
    assert payload["light_css"] == ":root { --text: #000; }"
    assert "Light theme CSS truncated (exceeded 50KB limit)." not in payload["warnings"]


def _project_with_asset(db, slug: str, storage_key: str) -> tuple[int, int]:
    project = Project(title="Docs", slug=slug, body="", summary="", published=True)
    db.session.add(project)
    db.session.flush()
    asset = ProjectDocumentAsset(
        project_id=project.id,
        path="images/diagram.png",
        storage_key=storage_key,
        content_type="image/png",
        file_size=10,
        sha256="0" * 64,
    )
    db.session.add(asset)
    db.session.commit()
    return project.id, asset.id


def test_admin_project_delete_removes_document_asset_files(authenticated_client, db):
    project_id, asset_id = _project_with_asset(db, "admin-delete-docs", "admin-asset.png")
    storage = MagicMock()
    storage.delete.return_value = True

    with patch("app.storage.get_storage", return_value=storage):
        response = authenticated_client.post(f"/admin/projects/delete/{project_id}")

    assert response.status_code == 302
    assert db.session.get(Project, project_id) is None
    assert db.session.get(ProjectDocumentAsset, asset_id) is None
    storage.delete.assert_called_once_with("admin-asset.png")


def test_api_project_delete_removes_document_asset_files(api_client, db):
    project_id, asset_id = _project_with_asset(db, "api-delete-docs", "api-asset.png")
    storage = MagicMock()
    storage.delete.return_value = True

    with patch("app.storage.get_storage", return_value=storage):
        response = api_client.delete(f"/api/projects/{project_id}", headers=HEADERS)

    assert response.status_code == 200
    assert db.session.get(Project, project_id) is None
    assert db.session.get(ProjectDocumentAsset, asset_id) is None
    storage.delete.assert_called_once_with("api-asset.png")


def test_newsletter_preview_matches_the_pending_newsletter_queue(authenticated_client, db):
    from app.config import NEWSLETTER_MAX_RETRY_ATTEMPTS

    now = utc_now()
    posts = [
        Post(
            title="Already Sent",
            slug="already-sent",
            body="Sent",
            published=True,
            published_at=now - timedelta(hours=1),
            created_at=now,
            newsletter_sent_at=now,
        ),
        Post(
            title="Pending New",
            slug="pending-new",
            body="New",
            published=True,
            published_at=now - timedelta(minutes=5),
            created_at=now - timedelta(days=10),
        ),
        Post(
            title="Pending Mid One",
            slug="pending-mid-one",
            body="Mid 1",
            published=True,
            published_at=now - timedelta(days=2),
            created_at=now - timedelta(days=9),
        ),
        Post(
            title="Pending Mid Two",
            slug="pending-mid-two",
            body="Mid 2",
            published=True,
            published_at=now - timedelta(days=3),
            created_at=now - timedelta(days=8),
        ),
        Post(
            title="Pending Old",
            slug="pending-old",
            body="Old",
            published=True,
            published_at=now - timedelta(days=4),
            created_at=now - timedelta(days=7),
        ),
        Post(
            title="Exhausted",
            slug="exhausted",
            body="Exhausted",
            published=True,
            published_at=now - timedelta(hours=2),
            created_at=now - timedelta(days=1),
            newsletter_attempts=NEWSLETTER_MAX_RETRY_ATTEMPTS,
        ),
        Post(
            title="No Published At",
            slug="no-published-at",
            body="No timestamp",
            published=True,
            published_at=None,
            created_at=now - timedelta(minutes=30),
        ),
    ]
    db.session.add_all(posts)
    db.session.commit()

    response = authenticated_client.get("/admin/newsletter/preview")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    pending_titles = ["Pending New", "Pending Mid One", "Pending Mid Two", "Pending Old"]
    positions = [html.index(title) for title in pending_titles]
    assert positions == sorted(positions)
    assert "Already Sent" not in html
    assert "Exhausted" not in html
    assert "No Published At" not in html


def test_newsletter_preview_reports_no_pending_posts(authenticated_client, db):
    now = utc_now()
    db.session.add(
        Post(
            title="Already Sent",
            slug="already-sent-only",
            body="Sent",
            published=True,
            published_at=now - timedelta(hours=1),
            newsletter_sent_at=now,
        )
    )
    db.session.commit()

    response = authenticated_client.get("/admin/newsletter/preview", follow_redirects=True)

    assert response.status_code == 200
    assert b"No posts are pending for the next newsletter." in response.data
