import gzip
import os
import sqlite3
from unittest.mock import patch

import pytest
from app.models import Post
from app.utils import utc_now

from app.services.backup import resolve_backup_dir

pytestmark = pytest.mark.slow


def _add_restore_sentinel(db, slug: str) -> int:
    post = Post(title=slug, slug=slug, body="keep this row")
    db.session.add(post)
    db.session.commit()
    return post.id


def _assert_restore_sentinel(db, db_path: str, post_id: int, title: str) -> None:
    db.session.remove()
    with sqlite3.connect(db_path) as connection:
        row = connection.execute("SELECT title FROM posts WHERE id = ?", (post_id,)).fetchone()
    assert row == (title,)


def _new_backup_files(backup_dir: str, before: set[str], suffix: str) -> list[str]:
    return sorted(
        name
        for name in os.listdir(backup_dir)
        if name not in before
        and name.startswith("blog_")
        and name.endswith(suffix)
        and os.path.isfile(os.path.join(backup_dir, name))
    )


def test_backup_creation_uncompressed(app, db, authenticated_client, tmp_path):
    """Test creating an uncompressed backup."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        response = authenticated_client.post("/admin/backup/create")

    assert response.status_code == 302
    assert response.headers["Location"] == "/admin/backup"
    created_backups = _new_backup_files(str(backup_dir), before, ".db")
    assert len(created_backups) == 1, "a new uncompressed backup must be created"


def test_backup_creation_compressed(app, db, authenticated_client, tmp_path):
    """Test creating a compressed backup."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        response = authenticated_client.post("/admin/backup/create", data={"compress": "on"})

    assert response.status_code == 302
    created_backups = _new_backup_files(str(backup_dir), before, ".db.gz")
    assert len(created_backups) == 1, "a new compressed backup must be created"


def test_backup_list(app, db, authenticated_client):
    """Test listing backups."""
    response = authenticated_client.get("/admin/backup")
    assert response.status_code == 200
    assert b"backup" in response.data.lower()


def test_backup_download_uncompressed(app, db, authenticated_client, tmp_path):
    """Test downloading an uncompressed backup."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        created = authenticated_client.post("/admin/backup/create")
        assert created.status_code == 302
        created_backups = _new_backup_files(str(backup_dir), before, ".db")
        assert len(created_backups) == 1, "a new uncompressed backup must be created"

        response = authenticated_client.get(f"/admin/backup/download/{created_backups[0]}")

    assert response.status_code == 200
    assert response.headers["Content-Disposition"]


def test_backup_download_compressed(app, db, authenticated_client, tmp_path):
    """Test downloading a compressed backup."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        created = authenticated_client.post("/admin/backup/create", data={"compress": "on"})
        assert created.status_code == 302
        created_backups = _new_backup_files(str(backup_dir), before, ".db.gz")
        assert len(created_backups) == 1, "a new compressed backup must be created"

        response = authenticated_client.get(f"/admin/backup/download/{created_backups[0]}")

    assert response.status_code == 200


def test_backup_download_path_traversal_rejected(app, db, authenticated_client):
    """Test path traversal attempt is rejected."""
    response = authenticated_client.get("/admin/backup/download/../../../etc/passwd")
    assert response.status_code in (400, 404)


def test_backup_download_invalid_filename_rejected(app, db, authenticated_client):
    """Test invalid backup filename is rejected."""
    response = authenticated_client.get("/admin/backup/download/malicious.db")
    assert response.status_code == 400


def test_backup_delete(app, db, authenticated_client, tmp_path):
    """Test deleting a backup."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        created = authenticated_client.post("/admin/backup/create")
        assert created.status_code == 302
        created_backups = _new_backup_files(str(backup_dir), before, ".db")
        assert len(created_backups) == 1, "a new uncompressed backup must be created"
        backup_name = created_backups[0]

        response = authenticated_client.post(f"/admin/backup/delete/{backup_name}")

    assert response.status_code == 302
    assert not os.path.exists(os.path.join(backup_dir, backup_name))


def test_backup_restore(app, db, authenticated_client, admin_user, tmp_path):
    """Test restoring a backup."""
    post = Post(
        title="Restore Test",
        slug="restore-test",
        body="Test body",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    post_id = post.id

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        created = authenticated_client.post("/admin/backup/create")
        assert created.status_code == 302
        created_backups = _new_backup_files(str(backup_dir), before, ".db")
        assert len(created_backups) == 1, "a new uncompressed backup must be created"
        backup_name = created_backups[0]

        with sqlite3.connect(os.path.join(backup_dir, backup_name)) as backup_database:
            restored_title = backup_database.execute(
                "SELECT title FROM posts WHERE id = ?", (post_id,)
            ).fetchone()
        assert restored_title == ("Restore Test",)
        db.session.remove()
        response = authenticated_client.post(f"/admin/backup/restore/{backup_name}")

    assert response.status_code == 302
    db.session.remove()
    database_path = app.config["SQLALCHEMY_DATABASE_URI"][10:]
    with sqlite3.connect(database_path) as restored_database:
        restored_title = restored_database.execute(
            "SELECT title FROM posts WHERE id = ?", (post_id,)
        ).fetchone()
    assert restored_title == ("Restore Test",)

    from app.models import Post as PostModel

    post = db.session.get(PostModel, post_id)
    assert post is not None


def test_backup_restore_compressed(app, db, authenticated_client, admin_user, tmp_path):
    """Test restoring a compressed backup."""
    post = Post(
        title="Compressed Restore Test",
        slug="compressed-restore-test",
        body="Test body for compressed restore",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    post_id = post.id

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        created = authenticated_client.post("/admin/backup/create", data={"compress": "on"})
        assert created.status_code == 302
        created_backups = _new_backup_files(str(backup_dir), before, ".db.gz")
        assert len(created_backups) == 1, "a new compressed backup must be created"
        backup_name = created_backups[0]

        backup_path = os.path.join(backup_dir, backup_name)
        with gzip.open(backup_path, "rb") as compressed_backup:
            backup_bytes = compressed_backup.read()
        decompressed_backup_path = tmp_path / "compressed-backup.db"
        decompressed_backup_path.write_bytes(backup_bytes)
        with sqlite3.connect(decompressed_backup_path) as backup_database:
            restored_title = backup_database.execute(
                "SELECT title FROM posts WHERE id = ?", (post_id,)
            ).fetchone()
        assert restored_title == ("Compressed Restore Test",)
        db.session.remove()
        response = authenticated_client.post(f"/admin/backup/restore/{backup_name}")

    assert response.status_code == 302
    db.session.remove()
    database_path = app.config["SQLALCHEMY_DATABASE_URI"][10:]
    with sqlite3.connect(database_path) as restored_database:
        restored_title = restored_database.execute(
            "SELECT title FROM posts WHERE id = ?", (post_id,)
        ).fetchone()
    assert restored_title == ("Compressed Restore Test",)

    from app.models import Post as PostModel

    post = db.session.get(PostModel, post_id)
    assert post is not None
    assert post.title == "Compressed Restore Test"


def test_backup_restore_corrupted_file(app, db, authenticated_client):
    """A corrupt plain backup is rejected without changing the live database."""
    from app.services.backup import resolve_database_file

    post_id = _add_restore_sentinel(db, "corrupt-restore-sentinel")
    db_path = resolve_database_file(app)
    assert db_path
    backup_dir = resolve_backup_dir(app)
    os.makedirs(backup_dir, exist_ok=True)

    corrupted_name = "blog_20260101_120000.db"
    corrupted_path = os.path.join(backup_dir, corrupted_name)
    with open(corrupted_path, "wb") as f:
        f.write(b"this is not a valid sqlite database")

    try:
        response = authenticated_client.post(f"/admin/backup/restore/{corrupted_name}")
        assert response.status_code == 302
    finally:
        if os.path.exists(corrupted_path):
            os.remove(corrupted_path)
    _assert_restore_sentinel(db, db_path, post_id, "corrupt-restore-sentinel")


def test_backup_restore_corrupted_compressed(app, db, authenticated_client):
    """A corrupt gzip backup is rejected without changing the live database."""
    from app.services.backup import resolve_database_file

    post_id = _add_restore_sentinel(db, "corrupt-gzip-restore-sentinel")
    db_path = resolve_database_file(app)
    assert db_path
    backup_dir = resolve_backup_dir(app)
    os.makedirs(backup_dir, exist_ok=True)

    corrupted_name = "blog_20260101_120000.db.gz"
    corrupted_path = os.path.join(backup_dir, corrupted_name)
    with open(corrupted_path, "wb") as f:
        f.write(b"this is not a valid gzip file")

    try:
        response = authenticated_client.post(f"/admin/backup/restore/{corrupted_name}")
        assert response.status_code == 302
    finally:
        if os.path.exists(corrupted_path):
            os.remove(corrupted_path)
    _assert_restore_sentinel(db, db_path, post_id, "corrupt-gzip-restore-sentinel")


def test_admin_encrypted_compressed_backup_verify_list_and_restore(
    app, db, authenticated_client, monkeypatch, tmp_path
):
    from app.backup_encryption import CRYPTOGRAPHY_AVAILABLE
    from app.services.backup import create_backup, resolve_database_file

    assert CRYPTOGRAPHY_AVAILABLE, "cryptography is required for encrypted backup coverage"
    key = "admin-encrypted-restore-test-key"
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", key)
    backup_dir = tmp_path / "admin-backups"
    backup_dir.mkdir()
    db_path = resolve_database_file(app)
    assert db_path

    post = Post(
        title="Encrypted Restore Test",
        slug="encrypted-restore-test",
        body="Encrypted test body",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    post_id = post.id
    backup_path = create_backup(
        db_path, str(backup_dir), compress=True, keep=2, encrypt=True, uploads_dir=None
    )
    assert backup_path and backup_path.endswith(".db.gz.gpg")
    backup_name = os.path.basename(backup_path)

    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        listing = authenticated_client.get("/admin/backup")
        assert listing.status_code == 200
        assert backup_name.encode() in listing.data
        verification = authenticated_client.get(f"/admin/backup/verify/{backup_name}")
        assert verification.status_code == 200
        assert verification.json["valid"] is True

    db.session.delete(db.session.get(Post, post_id))
    db.session.commit()
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "wrong-admin-restore-key")
    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        failed_restore = authenticated_client.post(f"/admin/backup/restore/{backup_name}")
    assert failed_restore.status_code == 302
    with sqlite3.connect(db_path) as connection:
        assert (
            connection.execute("SELECT id FROM posts WHERE id = ?", (post_id,)).fetchone() is None
        )

    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", key)
    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        restored = authenticated_client.post(f"/admin/backup/restore/{backup_name}")
    assert restored.status_code == 302
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT title FROM posts WHERE id = ?", (post_id,)
        ).fetchone() == ("Encrypted Restore Test",)


def test_backup_delete_nonexistent(app, db, authenticated_client):
    """Test deleting a nonexistent backup returns 404."""
    response = authenticated_client.post("/admin/backup/delete/blog_20260101_120000.db")
    assert response.status_code == 404


def test_backup_retention_policy(app, db, tmp_path):
    """Test that old backups are cleaned up when retention limit is exceeded."""
    from app.services.backup import create_backup, resolve_database_file

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    db_path = resolve_database_file(app)
    assert db_path and os.path.exists(db_path), "the configured database must exist"

    keep = 3
    # create_backup() names files with second resolution, so repeated calls
    # inside one second reuse a single name. Seed distinct, older backups so
    # the retention policy has a full set to prune.
    base_mtime = 1_700_000_000
    seeded = []
    for index in range(keep):
        seeded_path = backup_dir / f"blog_2026010{index + 1}_120000.db"
        seeded_path.write_bytes(b"")
        os.utime(seeded_path, (base_mtime + index, base_mtime + index))
        seeded.append(seeded_path.name)

    created = create_backup(db_path, str(backup_dir), compress=False, keep=keep)
    assert created is not None, "the backup must be created from the live database"

    files = [f for f in os.listdir(backup_dir) if f.startswith("blog_") and f.endswith(".db")]
    assert len(files) == keep
    assert os.path.basename(created) in files
    assert seeded[0] not in files, "the oldest backup must be the one removed"


def test_backup_creation_includes_a_correlated_uploads_archive(
    app, db, authenticated_client, monkeypatch, tmp_path
):
    from app.services.backup import list_uploads_archive, uploads_archive_path_for_backup

    uploads_dir = tmp_path / "source-uploads"
    nested = uploads_dir / "nested"
    nested.mkdir(parents=True)
    (nested / "image.png").write_bytes(b"restorable media")
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(uploads_dir))

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    with patch("app.routes.admin.backup._get_backup_dir", return_value=str(backup_dir)):
        before = set(os.listdir(backup_dir))
        response = authenticated_client.post("/admin/backup/create")

    assert response.status_code == 302
    created_backups = _new_backup_files(str(backup_dir), before, ".db")
    assert len(created_backups) == 1, "a new uncompressed backup must be created"
    backup_path = os.path.join(backup_dir, created_backups[0])
    archive_path = uploads_archive_path_for_backup(backup_path)
    assert archive_path is not None
    assert os.path.isfile(archive_path)
    assert "nested/image.png" in list_uploads_archive(archive_path)
