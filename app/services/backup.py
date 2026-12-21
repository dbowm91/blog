"""Unified backup service for CLI, scheduler, and cron jobs.

Centralizes backup logic from root backup.py and app/scheduler.py.
Supports compression, AES-256-GCM encryption, and retention policy using sqlite3.backup() API.
"""

import gzip
import logging
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Literal, Optional
from urllib.parse import urlsplit, urlunsplit


logger = logging.getLogger(__name__)

BACKUP_RETENTION_COUNT = 7
_DATABASE_BACKUP_RE = re.compile(r"^blog_(.+)\.db(?:\.gz)?(?:\.gpg)?$")
_UPLOADS_BACKUP_RE = re.compile(r"^blog_(.+)_uploads\.tar(?:\.gz)?(?:\.gpg)?$")
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:")
MAX_DATABASE_BACKUP_SIZE = 10 * 1024 * 1024 * 1024


def _redact_database_uri(uri: str) -> str:
    try:
        parsed = urlsplit(uri)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return "database URI (credentials redacted)"

    if not parsed.scheme:
        return "database URI (credentials redacted)"

    if hostname is None:
        netloc = ""
    else:
        netloc = f"[{hostname}]" if ":" in hostname else hostname
        if port is not None:
            netloc = f"{netloc}:{port}"

    return urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))


def is_database_backup_filename(filename: str) -> bool:
    """Return whether a name matches one of the supported database formats."""
    return _DATABASE_BACKUP_RE.fullmatch(filename) is not None


def resolve_database_file(app: Any) -> str | None:
    """Resolve the SQLite database file the running app actually uses.

    The app resolves its database to the data directory's devlog.sqlite3; it is not
    at instance/blog.db. create_app records the live URI in
    SQLALCHEMY_DATABASE_URI, so that is the authoritative answer.

    Returns None when the database is not a SQLite file, because there is
    then nothing for sqlite3.backup() to copy.
    """
    uri = ""
    try:
        uri = app.config.get("SQLALCHEMY_DATABASE_URI", "") or ""
    except (AttributeError, RuntimeError):
        uri = ""

    if not isinstance(uri, str):
        return None

    if uri.startswith("sqlite:///"):
        return uri[len("sqlite:///") :]

    if uri:
        logger.warning(
            "Database is not a SQLite file (%s) — skipping file backup",
            _redact_database_uri(uri),
        )
    return None


def resolve_backup_dir(app: Any) -> str:
    """Resolve the directory that holds database backups.

    A relative backup.data_backup_dir is resolved against the data
    directory, so backups land beside the database rather than in whichever
    directory the service happened to start in.
    """
    from app.config import DATA_BACKUP_DIR

    configured = DATA_BACKUP_DIR or "backups"
    if os.path.isabs(configured):
        return configured

    db_file = resolve_database_file(app)
    base = os.path.dirname(db_file) if db_file else ""
    if not base:
        instance_path = getattr(app, "instance_path", "")
        base = instance_path if isinstance(instance_path, str) else ""
    return os.path.join(base, configured)


def resolve_uploads_dir(app: Any) -> str:
    config = getattr(app, "config", {})
    try:
        configured = config.get("UPLOAD_FOLDER")
    except (AttributeError, RuntimeError):
        configured = None
    if isinstance(configured, (str, os.PathLike)) and os.fspath(configured):
        return os.fspath(configured)

    typed_config = None
    try:
        typed_config = config.get("DEVLOG_CONFIG")
    except (AttributeError, RuntimeError):
        pass
    paths = getattr(typed_config, "paths", None)
    configured = getattr(paths, "uploads_dir", "")
    if isinstance(configured, str) and configured:
        return configured
    data_dir = getattr(paths, "data_dir", "")
    if isinstance(data_dir, str) and data_dir:
        return os.path.join(data_dir, "uploads")

    env_uploads = os.environ.get("UPLOAD_FOLDER")
    if env_uploads:
        return env_uploads
    data_dir = os.environ.get("DEVLOG_DATA_DIR")
    if data_dir:
        return os.path.join(data_dir, "uploads")
    db_file = resolve_database_file(app)
    if db_file:
        return os.path.join(os.path.dirname(db_file), "uploads")
    return os.path.join(os.path.dirname(__file__), "..", "static", "uploads")


def restore_database(db_path: str, backup_path: str) -> None:
    source = sqlite3.connect(backup_path)
    destination = None
    try:
        destination = sqlite3.connect(db_path)
        source.backup(destination)
        destination.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        if destination is not None:
            destination.close()
        source.close()


def _copy_bounded(source: Any, destination: Any) -> None:
    copied = 0
    while chunk := source.read(1024 * 1024):
        copied += len(chunk)
        if copied > MAX_DATABASE_BACKUP_SIZE:
            raise ValueError("Prepared database backup exceeds the 10 GiB limit")
        destination.write(chunk)


def _verify_sqlite_file(path: str) -> tuple[bool, str]:
    try:
        with open(path, "rb") as backup_file:
            header = backup_file.read(16)
        if not header:
            return False, "Backup file is empty"
        if not header.startswith(b"SQLite format 3"):
            return False, "Invalid SQLite header"

        connection = sqlite3.connect(path)
        try:
            result = connection.execute("PRAGMA integrity_check").fetchone()
            if result is None or result[0] != "ok":
                detail = result[0] if result else "no result"
                return False, f"Database integrity check failed: {detail}"
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
            if not tables:
                return False, "Database contains no tables"
        finally:
            connection.close()
    except (OSError, sqlite3.Error, ValueError) as error:
        return False, f"Verification error: {error}"
    return True, f"Backup is valid ({len(tables)} tables)"


@contextmanager
def prepare_database_backup(backup_path: str | os.PathLike[str]) -> Iterator[str]:
    """Yield a verified plain SQLite database, cleaning temporary files on exit."""
    source_path = os.fspath(backup_path)
    if not os.path.exists(source_path):
        raise FileNotFoundError(f"Backup file not found: {source_path}")
    if not os.path.isfile(source_path):
        raise ValueError("Backup path is not a regular file")
    if os.path.getsize(source_path) == 0:
        raise ValueError("Backup file is empty")
    if os.path.getsize(source_path) > MAX_DATABASE_BACKUP_SIZE:
        raise ValueError("Backup file exceeds the 10 GiB limit")

    filename = os.path.basename(source_path)
    encrypted = filename.endswith(".gpg")
    compressed = filename.endswith(".gz.gpg") or (filename.endswith(".gz") and not encrypted)
    supported = (
        filename.endswith(".db.gz.gpg")
        or filename.endswith(".db.gpg")
        or filename.endswith(".db.gz")
        or filename.endswith(".db")
    )
    if not supported:
        raise ValueError("Unsupported database backup format")

    with tempfile.TemporaryDirectory(prefix="devlog-database-backup-") as temporary_dir:
        prepared_path = os.path.join(temporary_dir, "prepared.db")
        transformed_path = source_path
        if encrypted:
            transformed_path = os.path.join(temporary_dir, "decrypted.backup")
            if not decrypt_backup_file(source_path, transformed_path):
                raise ValueError("Could not decrypt database backup (wrong key or invalid data)")
        with (
            (
                gzip.open(transformed_path, "rb") if compressed else open(transformed_path, "rb")
            ) as source,
            open(prepared_path, "wb") as destination,
        ):
            _copy_bounded(source, destination)
        is_valid, message = _verify_sqlite_file(prepared_path)
        if not is_valid:
            raise ValueError(message)
        yield prepared_path


def verify_database_backup(backup_path: str | os.PathLike[str]) -> tuple[bool, str]:
    """Verify a supported database backup through the shared format pipeline."""
    source_path = os.fspath(backup_path)
    try:
        with prepare_database_backup(source_path) as prepared_path:
            return _verify_sqlite_file(prepared_path)
    except (OSError, EOFError, ValueError, RuntimeError, sqlite3.Error) as error:
        return False, str(error) or "Backup verification failed"


def _gzip_file(path: str) -> None:
    temporary_path = path + ".tmp"
    try:
        with open(path, "rb") as source, gzip.open(temporary_path, "wb") as destination:
            shutil.copyfileobj(source, destination)
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)


def _create_uploads_archive(uploads_dir: str, archive_path: str, compress: bool) -> None:
    temporary_path = archive_path + ".tmp"
    mode: Literal["w", "w:gz"] = "w:gz" if compress else "w"

    def raise_walk_error(error: OSError) -> None:
        raise error

    try:
        with tarfile.open(temporary_path, mode, format=tarfile.PAX_FORMAT) as archive:
            if os.path.isdir(uploads_dir):
                for root, directories, files in os.walk(uploads_dir, onerror=raise_walk_error):
                    safe_directories = []
                    for name in sorted(directories):
                        path = os.path.join(root, name)
                        if os.path.islink(path):
                            logger.warning("Skipping symlink in uploads backup: %s", path)
                        else:
                            safe_directories.append(name)
                            relative = os.path.relpath(path, uploads_dir).replace(os.sep, "/")
                            archive.add(path, arcname=relative, recursive=False)
                    directories[:] = safe_directories
                    for name in sorted(files):
                        path = os.path.join(root, name)
                        if os.path.islink(path):
                            logger.warning("Skipping symlink in uploads backup: %s", path)
                        elif os.path.isfile(path):
                            relative = os.path.relpath(path, uploads_dir).replace(os.sep, "/")
                            archive.add(path, arcname=relative, recursive=False)
        os.replace(temporary_path, archive_path)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)


def _uploads_archive_name(timestamp: str, compress: bool, encrypt: bool) -> str:
    name = f"blog_{timestamp}_uploads.tar"
    if compress:
        name += ".gz"
    if encrypt:
        name += ".gpg"
    return name


def uploads_archive_path_for_backup(db_backup_path: str) -> str | None:
    match = _DATABASE_BACKUP_RE.fullmatch(os.path.basename(db_backup_path))
    if not match:
        return None
    suffix = os.path.basename(db_backup_path)
    name = f"blog_{match.group(1)}_uploads.tar"
    if ".db.gz" in suffix:
        name += ".gz"
    if suffix.endswith(".gpg"):
        name += ".gpg"
    return os.path.join(os.path.dirname(db_backup_path), name)


def _backup_uploads_dir_from_context() -> str | None:
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            return resolve_uploads_dir(current_app)
    except (ImportError, RuntimeError):
        return None
    return None


def resolve_backup_options(
    compress: bool | None = None,
    encrypt: bool | None = None,
    *,
    production: bool | None = None,
) -> tuple[bool, bool]:
    """Resolve automatic backup defaults and report plaintext-policy exceptions."""
    from app.backup_encryption import get_backup_encryption_key

    key_configured = bool(get_backup_encryption_key())
    resolved_compress = True if compress is None else compress
    resolved_encrypt = key_configured if encrypt is None else encrypt
    if production is None:
        production = os.environ.get("FLASK_ENV", "").lower() == "production"
        try:
            from flask import current_app, has_app_context

            if has_app_context():
                production = current_app.config.get("FLASK_ENV", production) == "production"
        except (ImportError, RuntimeError):
            pass
    if key_configured and not resolved_encrypt:
        logger.warning("BACKUP_ENCRYPTION_KEY is configured but encryption was explicitly disabled")
    elif encrypt is None and not key_configured and production:
        logger.warning(
            "No BACKUP_ENCRYPTION_KEY is configured; automatic backups are not encrypted"
        )
    return resolved_compress, resolved_encrypt


def create_configured_backup(
    db_path: str,
    backup_dir: str,
    compress: bool | None = None,
    keep: int = 7,
    encrypt: bool | None = None,
    uploads_dir: str | None = None,
    *,
    production: bool | None = None,
) -> Optional[str]:
    """Create a backup using automatic compression and key-based encryption defaults."""
    resolved_compress, resolved_encrypt = resolve_backup_options(
        compress, encrypt, production=production
    )
    return create_backup(
        db_path,
        backup_dir,
        compress=resolved_compress,
        keep=keep,
        encrypt=resolved_encrypt,
        uploads_dir=uploads_dir,
    )


def create_backup(
    db_path: str,
    backup_dir: str,
    compress: bool = False,
    keep: int = 7,
    encrypt: bool = False,
    uploads_dir: str | None = None,
) -> Optional[str]:
    """Create a timestamp-correlated database and uploads backup set.

    Returns the database backup path, or None on failure.
    """
    if not os.path.exists(db_path):
        logger.error("Database not found at %s", db_path)
        return None

    if uploads_dir is None:
        uploads_dir = _backup_uploads_dir_from_context()
    if uploads_dir is not None:
        try:
            from flask import has_app_context

            if has_app_context():
                from app.storage import S3StorageBackend, get_storage

                if isinstance(get_storage(), S3StorageBackend):
                    logger.warning(
                        "S3 storage is configured; the uploads archive includes only the local UPLOAD_FOLDER, not remote bucket objects."
                    )
        except (ImportError, RuntimeError):
            pass

    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_name = f"blog_{timestamp}.db"
    if compress:
        backup_name += ".gz"
    if encrypt:
        backup_name += ".gpg"
    backup_path = os.path.join(backup_dir, backup_name)
    archive_path = (
        os.path.join(backup_dir, _uploads_archive_name(timestamp, compress, encrypt))
        if uploads_dir is not None
        else None
    )
    archive_build_path = archive_path[:-4] if archive_path is not None and encrypt else archive_path
    output_paths = [backup_path]
    if archive_path is not None:
        output_paths.append(archive_path)
        if archive_build_path is not None and archive_build_path != archive_path:
            output_paths.append(archive_build_path)

    try:
        source = sqlite3.connect(db_path)
        destination = sqlite3.connect(backup_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()

        if compress:
            _gzip_file(backup_path)

        if archive_build_path is not None and uploads_dir is not None:
            _create_uploads_archive(uploads_dir, archive_build_path, compress)
            if not verify_uploads_archive(archive_build_path):
                raise ValueError("Created uploads archive did not pass verification")

        if encrypt:
            encrypt_paths = [backup_path]
            if archive_build_path is not None:
                encrypt_paths.append(archive_build_path)
            for path in encrypt_paths:
                if not _encrypt_backup_file(path):
                    raise RuntimeError(f"Backup encryption failed for {os.path.basename(path)}")
            if (
                archive_path is not None
                and archive_build_path is not None
                and archive_build_path != archive_path
            ):
                os.replace(archive_build_path, archive_path)

        logger.info("Backup set created: %s", backup_path)
        cleanup_old_backups(backup_dir, keep)
        return backup_path
    except (sqlite3.Error, OSError, tarfile.TarError, ValueError, RuntimeError) as error:
        logger.error("Error creating backup set: %s", error)
        for path in output_paths:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError as cleanup_error:
                logger.warning("Failed to discard incomplete backup %s: %s", path, cleanup_error)
        return None


def _encrypt_backup_file(filepath: str) -> bool:
    """Encrypt a backup file using AES-256-GCM.

    Requires BACKUP_ENCRYPTION_KEY environment variable.
    """
    from app.backup_encryption import encrypt_backup_file, is_encryption_available

    if not is_encryption_available():
        logger.warning(
            "BACKUP_ENCRYPTION_KEY is set but encryption is not available (cryptography library missing or key invalid)"
        )
        return False

    tmp_path = filepath + ".enc.tmp"
    try:
        encrypt_backup_file(filepath, tmp_path)
        os.replace(tmp_path, filepath)
        return True
    except (OSError, ValueError, RuntimeError) as error:
        logger.error("Encryption error for %s: %s", filepath, error)
        return False
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def decrypt_backup_file(input_path: str, output_path: Optional[str] = None) -> bool:
    """Decrypt an AES-256-GCM-encrypted backup file.

    Args:
        input_path: Path to the encrypted backup file
        output_path: Path to write the decrypted output

    Returns:
        True on success, False on failure
    """
    try:
        from app.backup_encryption import decrypt_backup_file as decrypt_file

        if output_path is None:
            if input_path.endswith(".gpg"):
                output_path = input_path[:-4]
            else:
                output_path = input_path + ".decrypted"
        return decrypt_file(input_path, output_path)
    except (OSError, ValueError, RuntimeError) as error:
        logger.error("Decryption error for %s: %s", input_path, error)
        return False


def _archive_members(archive: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members = archive.getmembers()
    node_types: dict[str, str] = {}
    for member in members:
        name = member.name
        if (
            not name
            or name.startswith("/")
            or "\\" in name
            or "\x00" in name
            or _DRIVE_PATH_RE.match(name)
        ):
            raise ValueError(f"Unsafe archive path: {name!r}")
        normalized = name.rstrip("/")
        parts = normalized.split("/")
        if not normalized or any(part in {"", ".", ".."} for part in parts):
            raise ValueError(f"Unsafe archive path: {name!r}")
        if member.isdir():
            kind = "directory"
        elif member.isfile():
            kind = "file"
        else:
            raise ValueError(f"Unsupported archive member type: {name!r}")
        if normalized in node_types:
            raise ValueError(f"Duplicate archive path: {normalized!r}")
        for index in range(1, len(parts)):
            parent = "/".join(parts[:index])
            if node_types.get(parent) == "file":
                raise ValueError(f"Archive path descends through a file: {name!r}")
        if kind == "file" and any(existing.startswith(normalized + "/") for existing in node_types):
            raise ValueError(f"Archive file conflicts with a directory: {name!r}")
        node_types[normalized] = kind
    return members


@contextmanager
def _prepared_uploads_archive(path: str) -> Iterator[str]:
    with tempfile.TemporaryDirectory(prefix="devlog-uploads-archive-") as temporary_dir:
        prepared_path = path
        if path.endswith(".gpg"):
            prepared_path = os.path.join(temporary_dir, os.path.basename(path[:-4]))
            if not decrypt_backup_file(path, prepared_path):
                raise ValueError("Could not decrypt uploads archive")
        yield prepared_path


def verify_uploads_archive(path: str) -> bool:
    try:
        with _prepared_uploads_archive(path) as prepared_path:
            with tarfile.open(prepared_path, mode="r:*") as archive:
                members = _archive_members(archive)
                for member in members:
                    if member.isfile():
                        source = archive.extractfile(member)
                        if source is None:
                            return False
                        with source:
                            while source.read(1024 * 1024):
                                pass
        return True
    except (OSError, EOFError, ValueError, RuntimeError, tarfile.TarError):
        return False


def list_uploads_archive(path: str) -> list[str]:
    with _prepared_uploads_archive(path) as prepared_path:
        with tarfile.open(prepared_path, mode="r:*") as archive:
            return [member.name.rstrip("/") for member in _archive_members(archive)]


def _extract_uploads_archive(archive: tarfile.TarFile, staging_dir: str) -> None:
    for member in _archive_members(archive):
        normalized = member.name.rstrip("/")
        destination = os.path.join(staging_dir, *normalized.split("/"))
        if member.isdir():
            os.makedirs(destination, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError(f"Could not read archive member: {member.name!r}")
            with source, open(destination, "xb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)


def restore_uploads_archive(path: str, uploads_dir: str, apply: bool = False) -> bool:
    if not apply:
        raise ValueError("Uploads restore requires apply=True")

    target = os.path.abspath(uploads_dir)
    if target == os.path.abspath(os.path.sep) or os.path.islink(target):
        raise ValueError("Uploads restore target must be a non-root, non-symlink directory")
    if os.path.lexists(target) and not os.path.isdir(target):
        raise ValueError("Uploads restore target is not a directory")
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    staging_dir = tempfile.mkdtemp(prefix=".uploads-restore-", dir=parent)
    previous_dir = None
    try:
        with _prepared_uploads_archive(path) as prepared_path:
            with tarfile.open(prepared_path, mode="r:*") as archive:
                _extract_uploads_archive(archive, staging_dir)
        if os.path.lexists(target):
            previous_dir = tempfile.mkdtemp(prefix=".uploads-previous-", dir=parent)
            os.rmdir(previous_dir)
            os.replace(target, previous_dir)
        try:
            os.replace(staging_dir, target)
        except OSError:
            if previous_dir is not None and os.path.exists(previous_dir):
                os.replace(previous_dir, target)
                previous_dir = None
            raise
        if previous_dir is not None:
            shutil.rmtree(previous_dir)
            previous_dir = None
        return True
    finally:
        if os.path.exists(staging_dir):
            shutil.rmtree(staging_dir)


def cleanup_old_backups(backup_dir: str, keep: int) -> None:
    if not os.path.isdir(backup_dir):
        return
    backup_sets: dict[str, list[str]] = {}
    modified: dict[str, float] = {}
    for filename in os.listdir(backup_dir):
        database_match = _DATABASE_BACKUP_RE.fullmatch(filename)
        uploads_match = _UPLOADS_BACKUP_RE.fullmatch(filename)
        match = database_match or uploads_match
        if not match:
            continue
        timestamp = match.group(1)
        path = os.path.join(backup_dir, filename)
        if not os.path.isfile(path):
            continue
        backup_sets.setdefault(timestamp, []).append(path)
        modified[timestamp] = max(modified.get(timestamp, 0.0), os.path.getmtime(path))

    retained_timestamps = {
        timestamp
        for timestamp, _ in sorted(modified.items(), key=lambda item: item[1], reverse=True)[
            : max(0, keep)
        ]
    }
    for timestamp, paths in backup_sets.items():
        if timestamp in retained_timestamps:
            continue
        for path in paths:
            try:
                os.remove(path)
                logger.info("Removed old backup set member: %s", path)
            except OSError as error:
                logger.warning("Failed to remove old backup %s: %s", path, error)


def run_daily_backup(app: Any) -> None:
    """Run an automatic compressed backup, encrypting when a key is configured."""
    from app.config import DATA_BACKUP_DIR  # noqa: F401

    backup_dir = resolve_backup_dir(app)
    os.makedirs(backup_dir, exist_ok=True)
    db_path = resolve_database_file(app)

    if not db_path or not os.path.exists(db_path):
        app.logger.warning("Database file not found at %s, skipping backup", db_path)
        return

    # Use sqlite3.backup() for WAL mode consistency (captures WAL/SHM files)
    backup_path = create_configured_backup(
        db_path,
        backup_dir,
        keep=BACKUP_RETENTION_COUNT,
        uploads_dir=resolve_uploads_dir(app),
    )
    if backup_path is None:
        app.logger.warning("Daily database and uploads backup failed")
        return
    app.logger.info("Created backup set: %s", os.path.basename(backup_path))
