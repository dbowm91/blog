from unittest.mock import patch, MagicMock
import os
import tempfile

import pytest


def test_create_backup_success():
    """Test create_backup creates backup file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        backup_dir = os.path.join(tmpdir, "backups")
        os.makedirs(backup_dir, exist_ok=True)
        # Create dummy db
        import sqlite3

        conn = sqlite3.connect(db_path)
        conn.close()
        # Mock encrypt to False
        with patch("app.services.backup._encrypt_backup_file", return_value=True):
            from app.services.backup import create_backup

            result = create_backup(db_path, backup_dir, compress=False, keep=1)
            assert result is not None
            assert os.path.exists(result)


def test_create_backup_db_not_found():
    """Test create_backup returns None if db not found."""
    from app.services.backup import create_backup

    result = create_backup("/nonexistent/db.db", "/tmp/backups")
    assert result is None


def test_create_backup_encrypt_failure():
    """Test create_backup discards backup when encryption fails."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        backup_dir = os.path.join(tmpdir, "backups")
        import sqlite3

        conn = sqlite3.connect(db_path)
        conn.close()
        with patch("app.services.backup._encrypt_backup_file", return_value=False):
            from app.services.backup import create_backup

            result = create_backup(db_path, backup_dir, encrypt=True, keep=1)
            assert result is None
            import glob as glob_module

            backups = glob_module.glob(os.path.join(backup_dir, "blog_*"))
            assert backups == []


def test_cleanup_old_backups():
    """Test cleanup_old_backups removes old backups."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create dummy backup files
        for i in range(10):
            open(os.path.join(tmpdir, f"blog_20260{i}_00000{i}.db"), "w").close()
        from app.services.backup import cleanup_old_backups

        cleanup_old_backups(tmpdir, keep=3)
        # Should have 3 files left
        backups = [f for f in os.listdir(tmpdir) if f.startswith("blog_")]
        assert len(backups) == 3


def test_run_daily_backup(monkeypatch):
    """Test automatic scheduler backups compress and encrypt when configured."""
    from app.backup_encryption import CRYPTOGRAPHY_AVAILABLE

    if not CRYPTOGRAPHY_AVAILABLE:
        pytest.skip("cryptography is unavailable")
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "automatic-scheduler-test-key")
    with tempfile.TemporaryDirectory() as tmpdir:
        app = MagicMock()
        app.instance_path = os.path.join(tmpdir, "instance")
        app.logger = MagicMock()
        # Create dummy db
        db_path = os.path.join(app.instance_path, "devlog.sqlite3")
        os.makedirs(app.instance_path, exist_ok=True)
        import sqlite3

        conn = sqlite3.connect(db_path)
        conn.close()
        # The backup services read the live database URI from the app config.
        app.config = {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}"}

        from app.services.backup import run_daily_backup

        run_daily_backup(app)

        # The backup lands beside the database, in the resolved backup dir.
        backup_dir = os.path.join(app.instance_path, "backups")
        backups = os.listdir(backup_dir)
        assert any(name.endswith(".db.gz.gpg") for name in backups)
        assert any(name.endswith("_uploads.tar.gz.gpg") for name in backups)


def test_encrypt_backup_file_missing_key():
    """Test _encrypt_backup_file returns False if no key."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_file = os.path.join(tmpdir, "test.db")
        open(test_file, "w").close()
        with patch("os.environ.get", return_value=None):
            from app.services.backup import _encrypt_backup_file

            result = _encrypt_backup_file(test_file)
            assert result is False


def test_decrypt_backup_file_missing_key():
    """Test decrypt_backup_file returns False if no key."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_file = os.path.join(tmpdir, "test.db.gpg")
        open(test_file, "w").close()
        with patch("os.environ.get", return_value=None):
            from app.services.backup import decrypt_backup_file

            result = decrypt_backup_file(test_file)
            assert result is False


def test_create_backup_archives_and_restores_uploads_to_scratch(tmp_path):
    import sqlite3

    from app.services.backup import (
        create_backup,
        list_uploads_archive,
        restore_uploads_archive,
        uploads_archive_path_for_backup,
        verify_uploads_archive,
    )
    from app.storage import LocalStorageBackend

    db_path = tmp_path / "source.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
    backup_dir = tmp_path / "backups"
    uploads_dir = tmp_path / "uploads"
    media_dir = uploads_dir / "nested"
    media_dir.mkdir(parents=True)
    (media_dir / "picture.bin").write_bytes(b"uploaded content")

    backup_path = create_backup(
        str(db_path), str(backup_dir), compress=True, keep=3, uploads_dir=str(uploads_dir)
    )

    assert backup_path is not None and backup_path.endswith(".db.gz")
    archive_path = uploads_archive_path_for_backup(backup_path)
    assert archive_path is not None and archive_path.endswith(".tar.gz")
    assert verify_uploads_archive(archive_path)
    assert "nested/picture.bin" in list_uploads_archive(archive_path)

    restored = tmp_path / "restored-uploads"
    restored.mkdir()
    (restored / "stale.txt").write_text("stale", encoding="utf-8")
    with pytest.raises(ValueError, match="apply=True"):
        restore_uploads_archive(archive_path, str(restored))
    assert (restored / "stale.txt").is_file()

    assert restore_uploads_archive(archive_path, str(restored), apply=True)
    restored_storage = LocalStorageBackend(str(restored))
    assert not restored_storage.exists("stale.txt")
    assert restored_storage.load("nested/picture.bin") == b"uploaded content"


def test_uploads_archive_rejects_traversal_without_changing_target(tmp_path):
    import io
    import tarfile

    from app.services.backup import (
        list_uploads_archive,
        restore_uploads_archive,
        verify_uploads_archive,
    )

    archive_path = tmp_path / "unsafe.tar"
    with tarfile.open(archive_path, "w") as archive:
        member = tarfile.TarInfo("../outside.txt")
        member.size = len(b"unsafe")
        archive.addfile(member, io.BytesIO(b"unsafe"))

    assert not verify_uploads_archive(str(archive_path))
    with pytest.raises(ValueError, match="Unsafe archive path"):
        list_uploads_archive(str(archive_path))

    target = tmp_path / "target"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe archive path"):
        restore_uploads_archive(str(archive_path), str(target), apply=True)
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_uploads_archive_encryption_round_trip_when_configured(tmp_path, monkeypatch):
    import sqlite3

    from app import backup_encryption
    import tempfile

    from app.services.backup import (
        create_backup,
        list_uploads_archive,
        restore_uploads_archive,
        uploads_archive_path_for_backup,
        verify_uploads_archive,
    )

    if not backup_encryption.CRYPTOGRAPHY_AVAILABLE:
        pytest.skip("cryptography is unavailable")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "backup-test-encryption-key")
    db_path = tmp_path / "source.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    (uploads_dir / "image.png").write_bytes(b"image data")

    backup_path = create_backup(
        str(db_path),
        str(tmp_path / "backups"),
        compress=True,
        keep=2,
        encrypt=True,
        uploads_dir=str(uploads_dir),
    )

    assert backup_path is not None and backup_path.endswith(".db.gz.gpg")
    archive_path = uploads_archive_path_for_backup(backup_path)
    assert archive_path is not None and archive_path.endswith(".tar.gz.gpg")
    assert verify_uploads_archive(archive_path)
    assert list_uploads_archive(archive_path) == ["image.png"]

    restored = tmp_path / "restored-encrypted-uploads"
    restored.mkdir()
    assert restore_uploads_archive(archive_path, str(restored), apply=True)
    assert (restored / "image.png").read_bytes() == b"image data"

    (restored / "keep.txt").write_text("keep", encoding="utf-8")
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "wrong-backup-test-key")
    assert not verify_uploads_archive(archive_path)
    with pytest.raises(ValueError, match="Could not decrypt uploads archive"):
        restore_uploads_archive(archive_path, str(restored), apply=True)
    assert (restored / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert not list(tmp_path.glob("devlog-uploads-archive-*"))


def test_retention_keeps_database_and_uploads_archives_as_pairs(tmp_path):
    import os

    from app.services.backup import cleanup_old_backups

    timestamps = ["20260101_010101", "20260102_010101", "20260103_010101"]
    for index, timestamp in enumerate(timestamps):
        database = tmp_path / f"blog_{timestamp}.db"
        uploads = tmp_path / f"blog_{timestamp}_uploads.tar"
        database.write_bytes(b"db")
        uploads.write_bytes(b"tar")
        os.utime(database, (100 + index * 2, 100 + index * 2))
        os.utime(uploads, (101 + index * 2, 101 + index * 2))

    cleanup_old_backups(str(tmp_path), keep=1)

    assert sorted(path.name for path in tmp_path.iterdir()) == [
        f"blog_{timestamps[-1]}.db",
        f"blog_{timestamps[-1]}_uploads.tar",
    ]


def test_database_backup_format_matrix_and_temporary_cleanup(tmp_path, monkeypatch):
    import gzip
    import shutil
    import sqlite3
    import tempfile
    from pathlib import Path

    from app.backup_encryption import CRYPTOGRAPHY_AVAILABLE, encrypt_backup_file
    from app.services.backup import prepare_database_backup, verify_database_backup

    if not CRYPTOGRAPHY_AVAILABLE:
        pytest.skip("cryptography is unavailable")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "format-matrix-test-key")

    source = tmp_path / "source.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")
        connection.execute("INSERT INTO sample VALUES ('round trip')")
    backup_dir = tmp_path / "format-matrix"
    backup_dir.mkdir()
    paths = [
        backup_dir / "blog_20260101_010101.db",
        backup_dir / "blog_20260101_010102.db.gz",
        backup_dir / "blog_20260101_010103.db.gpg",
        backup_dir / "blog_20260101_010104.db.gz.gpg",
    ]
    shutil.copyfile(source, paths[0])
    with open(source, "rb") as raw, gzip.open(paths[1], "wb") as compressed:
        shutil.copyfileobj(raw, compressed)
    assert encrypt_backup_file(str(source), str(paths[2]))
    compressed_source = tmp_path / "compressed-source.gz"
    with open(source, "rb") as raw, gzip.open(compressed_source, "wb") as compressed:
        shutil.copyfileobj(raw, compressed)
    assert encrypt_backup_file(str(compressed_source), str(paths[3]))

    for backup_path in paths:
        valid, message = verify_database_backup(backup_path)
        assert valid, message
        with prepare_database_backup(backup_path) as prepared_path:
            assert Path(prepared_path).is_file()
            with sqlite3.connect(prepared_path) as connection:
                assert connection.execute("SELECT value FROM sample").fetchone() == ("round trip",)
        assert not Path(prepared_path).exists()
        assert not list(tmp_path.glob("devlog-database-backup-*"))


def test_database_backup_corruption_and_wrong_key_leave_no_temporary_files(tmp_path, monkeypatch):
    import gzip
    import sqlite3
    import tempfile

    from app.backup_encryption import CRYPTOGRAPHY_AVAILABLE, encrypt_backup_file
    from app.services.backup import prepare_database_backup, verify_database_backup

    if not CRYPTOGRAPHY_AVAILABLE:
        pytest.skip("cryptography is unavailable")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "corruption-test-key")
    source = tmp_path / "valid.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")

    invalid_plain = tmp_path / "blog_invalid.db"
    invalid_plain.write_bytes(b"not a SQLite database")
    invalid_gzip = tmp_path / "blog_invalid.db.gz"
    invalid_gzip.write_bytes(b"not a gzip stream")
    invalid_sqlite_gzip = tmp_path / "blog_invalid_sqlite.db.gz"
    with gzip.open(invalid_sqlite_gzip, "wb") as compressed:
        compressed.write(b"not a SQLite database")
    wrong_key_backup = tmp_path / "blog_wrong_key.db.gpg"
    assert encrypt_backup_file(str(source), str(wrong_key_backup))
    tampered_backup = tmp_path / "blog_tampered.db.gpg"
    assert encrypt_backup_file(str(source), str(tampered_backup))
    tampered_bytes = bytearray(tampered_backup.read_bytes())
    tampered_bytes[-1] ^= 1
    tampered_backup.write_bytes(tampered_bytes)

    for backup_path in (invalid_plain, invalid_gzip, invalid_sqlite_gzip, tampered_backup):
        valid, _ = verify_database_backup(backup_path)
        assert not valid
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "a-different-wrong-key")
    valid, message = verify_database_backup(wrong_key_backup)
    assert not valid
    assert "decrypt" in message.lower()
    with pytest.raises(ValueError, match="Could not decrypt"):
        with prepare_database_backup(wrong_key_backup):
            pytest.fail("wrong-key backup unexpectedly prepared")
    assert not list(tmp_path.glob("devlog-database-backup-*"))


def test_root_backup_script_defaults_to_compression_and_key_encryption(tmp_path, monkeypatch):
    import sys

    import backup as backup_script
    from app.backup_encryption import CRYPTOGRAPHY_AVAILABLE

    if not CRYPTOGRAPHY_AVAILABLE:
        pytest.skip("cryptography is unavailable")
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "root-script-test-key")
    db_path = str(tmp_path / "source.db")
    backup_dir = str(tmp_path / "backups")
    monkeypatch.setattr(
        sys,
        "argv",
        ["backup.py", "--db", db_path, "--dir", backup_dir, "--no-uploads"],
    )
    result_path = str(tmp_path / "blog_20260101_010101.db.gz.gpg")
    with patch("app.services.backup.create_backup", return_value=result_path) as create:
        assert backup_script.main() == 0
    assert create.call_args.args == (db_path, backup_dir, True, 7, True)
    assert create.call_args.kwargs["uploads_dir"] is None


def test_root_backup_script_explicit_no_encrypt_warns_when_key_is_set(
    tmp_path, monkeypatch, caplog
):
    import logging
    import sys

    import backup as backup_script

    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "root-script-test-key")
    caplog.set_level(logging.WARNING, logger="app.services.backup")
    db_path = str(tmp_path / "source.db")
    backup_dir = str(tmp_path / "backups")
    monkeypatch.setattr(
        sys,
        "argv",
        ["backup.py", "--db", db_path, "--dir", backup_dir, "--no-uploads", "--no-encrypt"],
    )
    result_path = str(tmp_path / "blog_20260101_010101.db.gz")
    with patch("app.services.backup.create_backup", return_value=result_path) as create:
        assert backup_script.main() == 0
    assert create.call_args.args == (db_path, backup_dir, True, 7, False)
    assert "encryption was explicitly disabled" in caplog.text
