"""Tests for app.services.operations.media — orphaned media cleanup."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.models import Page, Post, Project, ProjectDocumentAsset, Series, User
from app.services.operations.media import (
    scan_orphaned_media,
    apply_orphaned_media_cleanup,
    _is_safe_filename,
)


# ---------------------------------------------------------------------------
# _is_safe_filename unit tests
# ---------------------------------------------------------------------------


class TestIsSafeFilename:
    @pytest.mark.parametrize(
        "name",
        [
            "photo.jpg",
            "image-2024.png",
            "deep_nest.webp",
            "a.b.jpg",
        ],
    )
    def test_valid_names(self, name: str) -> None:
        assert _is_safe_filename(name) is True

    @pytest.mark.parametrize(
        "name",
        [
            "",
            ".hidden",
            "../etc/passwd",
            "foo/bar",
            "foo\\bar",
            "a..b.jpg",
            "./foo",
            "..",
        ],
    )
    def test_suspicious_names(self, name: str) -> None:
        assert _is_safe_filename(name) is False


def _mock_image_header(name: str, length: int = 32) -> bytes:
    suffix = name.rsplit(".", 1)[-1].lower()
    signatures = {
        "png": bytes((137, 80, 78, 71, 13, 10, 26, 10)),
        "jpg": bytes((255, 216, 255)),
        "jpeg": bytes((255, 216, 255)),
        "gif": b"GIF89a",
        "webp": b"RIFF" + bytes(4) + b"WEBP",
    }
    return signatures.get(suffix, b"")[:length]


class TestTheSuiteKeepsItsOwnMedia:
    """The suite's media belongs to the suite.

    The application's own upload folder is where the published posts' cover
    art lives, and the suite's database knows nothing about that art: a
    cleanup that ran against the site's folder found every file in it an
    orphan and took the real cover art with it.
    """

    def test_the_session_uploads_are_not_the_sites_uploads(self, app) -> None:
        source = Path(app.root_path) / "static" / "uploads"
        assert Path(app.config["UPLOAD_FOLDER"]) != source

    def test_the_storage_backend_points_at_the_session_folder(self, app) -> None:
        from app.storage import get_storage

        source = Path(app.root_path) / "static" / "uploads"
        with app.app_context():
            backend = get_storage()
        assert Path(backend.base_dir) != source

    def test_an_application_built_by_a_test_keeps_the_suite_media(self) -> None:
        """The command that deletes orphaned media is the one that took the
        cover art with it: it ran against the site's own upload folder,
        because that is where an application built inside a test -- the one
        the command line tests clean up with -- resolved its media.
        """
        from app import create_app

        other = create_app()
        source = Path(other.root_path) / "static" / "uploads"

        assert Path(other.config["UPLOAD_FOLDER"]) != source
        assert Path(other.config["UPLOAD_FOLDER"]).is_dir()


class TestTheVariantsBelongToTheirImage:
    """A responsive variant belongs to the image it was made from.

    The variants are named after the original -- 400_photo.jpg and
    400_photo.webp for photo.jpg -- and nothing in the database points at
    them. The cleanup found every variant of every published post an orphan
    and deleted it, and the post lost its smaller images.
    """

    def test_the_scan_leaves_the_variants_of_a_referenced_image_alone(
        self, app, db
    ) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = [
            "used.jpg",
            "400_used.jpg",
            "400_used.webp",
            "800_used.jpg",
            "1200_used.webp",
            "orphan.png",
        ]
        mock_storage.exists.return_value = True

        post = Post(title="Post", slug="post", body="body", image="used.jpg", published=True)
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = scan_orphaned_media()

        assert result.details["orphaned_files"] == ["orphan.png"]

    def test_the_cleanup_keeps_the_variants_of_a_referenced_image(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = [
            "used.jpg",
            "400_used.jpg",
            "400_used.webp",
            "800_used.jpg",
            "orphan.png",
        ]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = True

        post = Post(title="Post", slug="post", body="body", image="used.jpg", published=True)
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.orphaned_deleted == 1
        mock_storage.delete.assert_called_once_with("orphan.png")

    def test_the_variants_of_an_orphaned_image_are_orphans_too(self, app, db) -> None:
        """Nothing points at the original, so nothing keeps its variants."""
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["gone.jpg", "400_gone.jpg", "400_gone.webp"]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = True

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.orphaned_deleted == 3
        assert mock_storage.delete.call_count == 3

    def test_the_variants_of_an_image_in_a_body_are_kept(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = [
            "400_inline-post.png",
            "400_inline-post.webp",
            "orphan.png",
        ]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = True

        post = Post(
            title="Post",
            slug="post",
            body="![inline](/static/uploads/inline-post.png)",
            published=True,
        )
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.orphaned_deleted == 1
        mock_storage.delete.assert_called_once_with("orphan.png")


class TestTheOtherMediaBelongsToItsOwner:
    """Media owned by projects, profiles and documentation is not an orphan."""

    def test_the_scan_keeps_project_avatar_and_document_media(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = [
            "hero.jpg",
            "400_hero.jpg",
            "shot.png",
            "inline.jpg",
            "avatar.png",
            "doc-asset.png",
            "series-cover.jpg",
            "orphan.png",
        ]
        mock_storage.exists.return_value = True

        owner = User(username="owner", email="owner@example.com")
        owner.set_password("test-password-123")
        owner.avatar_path = "avatar.png"
        project = Project(
            title="Project",
            slug="project",
            summary="",
            body="![inline](/static/uploads/inline.jpg)",
            hero_image="hero.jpg",
            screenshots=["shot.png"],
        )
        series = Series(name="Series", slug="series", image="series-cover.jpg")
        db.session.add_all([owner, project, series])
        db.session.flush()
        db.session.add(
            ProjectDocumentAsset(
                project_id=project.id,
                path="assets/diagram.png",
                storage_key="doc-asset.png",
                content_type="image/png",
                file_size=10,
                sha256="digest",
            )
        )
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = scan_orphaned_media()

        assert result.details["orphaned_files"] == ["orphan.png"]

    def test_the_cleanup_keeps_project_media_and_variants(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["hero.jpg", "400_hero.jpg", "orphan.png"]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = True

        project = Project(
            title="Project",
            slug="project",
            summary="",
            body="",
            hero_image="hero.jpg",
        )
        db.session.add(project)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.orphaned_deleted == 1
        mock_storage.delete.assert_called_once_with("orphan.png")


# ---------------------------------------------------------------------------
# scan_orphaned_media
# ---------------------------------------------------------------------------


class TestScanOrphanedMedia:
    def test_finds_orphaned_files(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["orphan.png", "used.jpg"]
        mock_storage.exists.return_value = True

        post = Post(
            title="Post",
            slug="post",
            body="body",
            image="used.jpg",
            published=True,
        )
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = scan_orphaned_media()

        assert result.ok is True
        assert result.orphaned_deleted == 0
        assert result.missing_cleared == 0
        assert "orphan.png" in result.details["orphaned_files"]
        assert "used.jpg" not in result.details["orphaned_files"]

    def test_finds_missing_db_references(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = []
        mock_storage.exists.return_value = False

        post = Post(
            title="Post",
            slug="post",
            body="body",
            image="missing.png",
            published=True,
        )
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = scan_orphaned_media()

        assert result.ok is True
        assert "missing.png" in result.details["missing_refs"]

    def test_no_orphans(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["used.jpg"]
        mock_storage.exists.return_value = True

        post = Post(
            title="Post",
            slug="post",
            body="body",
            image="used.jpg",
            published=True,
        )
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = scan_orphaned_media()

        assert result.ok is True
        assert result.details["orphaned_files"] == []
        assert result.details["missing_refs"] == []

    def test_skips_suspicious_filenames(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["good.jpg", "../escape.png", "sub/dir.webp"]
        mock_storage.exists.return_value = True

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = scan_orphaned_media()

        assert result.ok is True
        assert "good.jpg" in result.details["orphaned_files"]
        assert "../escape.png" not in result.details["orphaned_files"]
        assert "sub/dir.webp" not in result.details["orphaned_files"]
        assert any("suspicious" in w.lower() for w in result.warnings)


# ---------------------------------------------------------------------------
# apply_orphaned_media_cleanup
# ---------------------------------------------------------------------------


class TestApplyOrphanedMediaCleanup:
    def test_deletes_orphans_and_clears_references(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["orphan.png", "used.jpg"]
        mock_storage.exists.side_effect = lambda name: name != "missing-ref.png"

        post_with_orphan = Post(
            title="Missing",
            slug="missing",
            body="body",
            image="missing-ref.png",
            published=True,
        )
        post_with_valid = Post(
            title="Valid",
            slug="valid",
            body="body",
            image="used.jpg",
            published=True,
        )
        db.session.add_all([post_with_orphan, post_with_valid])
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.ok is True
        assert result.orphaned_deleted == 1
        assert result.missing_cleared == 1
        mock_storage.delete.assert_called_once_with("orphan.png")
        db.session.refresh(post_with_orphan)
        assert post_with_orphan.image is None

    def test_preserves_videos_and_attachments(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = [
            "orphan.png",
            "inline-post.png",
            "inline-page.jpg",
            "0123456789abcdef0123456789abcdef-report.pdf.attachment",
            "video.mp4",
        ]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = True
        post = Post(
            title="Inline image post",
            slug="inline-image-post",
            body="![inline](/static/uploads/inline-post.png)",
            published=True,
        )
        page = Page(
            title="Inline image page",
            slug="inline-image-page",
            body="![inline](https://media.example/inline-page.jpg)",
        )
        db.session.add_all([post, page])
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.orphaned_deleted == 1
        mock_storage.delete.assert_called_once_with("orphan.png")

    def test_handles_storage_errors_gracefully(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.side_effect = OSError("disk error")
        mock_storage.exists.return_value = True

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.ok is True
        assert result.orphaned_deleted == 0
        assert result.missing_cleared == 0
        assert any("disk error" in w for w in result.warnings)

    def test_no_false_positive_on_concurrent_upload(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        post = Post(
            title="Post",
            slug="post",
            body="body",
            image="known.jpg",
            published=True,
        )
        db.session.add(post)
        db.session.commit()

        call_count = 0

        def list_files_side_effect(prefix=""):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return ["known.jpg"]
            return ["known.jpg", "concurrent.jpg"]

        mock_storage.list_files.side_effect = list_files_side_effect
        mock_storage.exists.return_value = True

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.ok is True
        assert result.orphaned_deleted == 0
        mock_storage.delete.assert_not_called()

    def test_handles_delete_failure(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["orphan.png"]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = False

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.ok is True
        assert result.orphaned_deleted == 0
        assert any("Failed to delete" in w for w in result.warnings)

    def test_no_commit_when_no_missing_refs(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["orphan.png"]
        mock_storage.exists.side_effect = lambda name: name == "used.jpg"

        post = Post(
            title="Post",
            slug="post",
            body="body",
            image="used.jpg",
            published=True,
        )
        db.session.add(post)
        db.session.commit()

        with patch("app.storage.get_storage", return_value=mock_storage):
            with patch("app.extensions.db.session.commit") as mock_commit:
                result = apply_orphaned_media_cleanup()

        assert result.ok is True
        assert result.missing_cleared == 0
        mock_commit.assert_not_called()

    def test_skips_suspicious_filenames_during_cleanup(self, app, db) -> None:
        mock_storage = MagicMock()
        mock_storage.read_header.side_effect = _mock_image_header
        mock_storage.list_files.return_value = ["good.jpg", "../escape.png"]
        mock_storage.exists.return_value = True
        mock_storage.delete.return_value = True

        with patch("app.storage.get_storage", return_value=mock_storage):
            result = apply_orphaned_media_cleanup()

        assert result.ok is True
        assert result.orphaned_deleted == 1
        mock_storage.delete.assert_called_once_with("good.jpg")
        assert any("suspicious" in w.lower() for w in result.warnings)
