#!/usr/bin/env python3
"""SQLite backup utility for DevLog blog.

Creates timestamped backups of the SQLite database using the .backup API.
Supports compression, AES-256-GCM encryption, and retention policy.

Usage:
    python backup.py                    # Compress; encrypt automatically when a key is set
    python backup.py --no-compress      # Disable compression
    python backup.py --encrypt          # Require encryption (fails without a valid key)
    python backup.py --no-encrypt       # Explicitly disable encryption (warns if a key is set)
    python backup.py --keep 5           # Keep only last 5 backups
    python backup.py --decrypt backup.db.enc  # Decrypt a backup file
"""

import argparse
import os
import sys


def get_db_path():
    """Resolve the database file the application actually uses.

    The app resolves its database to ``<data_dir>/devlog.sqlite3`` — not to
    ``instance/blog.db`` — so the effective configuration is the only honest
    source for the path. ``DEVLOG_DATA_DIR`` and the config file both feed it.
    """
    from app.config.loader import load_effective_config

    uri = load_effective_config().database.uri
    if uri.startswith("sqlite:///"):
        return uri[len("sqlite:///") :]
    return uri


def get_uploads_dir():
    from app.config.loader import load_effective_config

    config = load_effective_config()
    if config.paths.uploads_dir:
        return config.paths.uploads_dir
    if os.environ.get("UPLOAD_FOLDER"):
        return os.environ["UPLOAD_FOLDER"]
    if config.paths.data_dir:
        return os.path.join(config.paths.data_dir, "uploads")
    db_path = get_db_path()
    if db_path.startswith("sqlite:///"):
        db_path = db_path[len("sqlite:///") :]
    if db_path:
        return os.path.join(os.path.dirname(db_path), "uploads")
    return os.path.join(os.path.dirname(__file__), "app", "static", "uploads")


def main():
    from app.services.backup import (
        create_backup,
        decrypt_backup_file,
        resolve_backup_options,
        uploads_archive_path_for_backup,
    )

    parser = argparse.ArgumentParser(description="Create a policy-aware SQLite backup for DevLog")
    compression = parser.add_mutually_exclusive_group()
    compression.add_argument(
        "--compress", dest="compress", action="store_true", help="Compress backup with gzip"
    )
    compression.add_argument(
        "--no-compress", dest="compress", action="store_false", help="Disable gzip compression"
    )
    encryption = parser.add_mutually_exclusive_group()
    encryption.add_argument(
        "--encrypt",
        dest="encrypt",
        action="store_true",
        help="Require AES-256-GCM encryption (requires BACKUP_ENCRYPTION_KEY)",
    )
    encryption.add_argument(
        "--no-encrypt",
        dest="encrypt",
        action="store_false",
        help="Disable encryption explicitly (warns if a key is configured)",
    )
    parser.set_defaults(compress=None, encrypt=None)
    parser.add_argument(
        "--decrypt", type=str, metavar="FILE", help="Decrypt an AES-256-GCM-encrypted backup file"
    )
    parser.add_argument(
        "--keep", type=int, default=7, help="Number of backups to retain (default: 7)"
    )
    parser.add_argument(
        "--db", type=str, help="Path to database file (default: the configured database)"
    )
    parser.add_argument(
        "--dir", type=str, default="backups", help="Backup directory (default: backups)"
    )
    uploads_group = parser.add_mutually_exclusive_group()
    uploads_group.add_argument("--uploads-dir", type=str, help="Uploads directory to archive")
    uploads_group.add_argument(
        "--no-uploads", action="store_true", help="Create only a database backup"
    )

    args = parser.parse_args()

    if args.decrypt:
        output_path = args.db
        if output_path:
            success = decrypt_backup_file(args.decrypt, output_path)
        else:
            success = decrypt_backup_file(args.decrypt)
        if success:
            print("Decryption completed successfully!")
            return 0
        else:
            print("Decryption failed!")
            return 1

    if args.keep < 1:
        parser.error("--keep must be at least 1")

    db_path = args.db or get_db_path()
    backup_dir = args.dir
    uploads_dir = None if args.no_uploads else args.uploads_dir or get_uploads_dir()

    print(f"Database: {db_path}")
    print(f"Backup directory: {backup_dir}")
    print(f"Uploads directory: {uploads_dir or 'disabled'}")
    if os.environ.get("STORAGE_BACKEND", "local").lower() == "s3" and uploads_dir:
        print(
            "Warning: the uploads archive covers the local uploads directory, not remote S3 objects."
        )
    compress, encrypt = resolve_backup_options(args.compress, args.encrypt)
    print(f"Compression: {'enabled' if compress else 'disabled'}")
    print(f"Encryption: {'enabled' if encrypt else 'disabled'}")
    print(f"Retention: {args.keep} backups")
    print()

    result = create_backup(
        db_path,
        backup_dir,
        compress,
        args.keep,
        encrypt,
        uploads_dir=uploads_dir,
    )

    if result:
        archive_path = uploads_archive_path_for_backup(result)
        if archive_path and os.path.exists(archive_path):
            print(f"Uploads archive: {archive_path}")
        print("\nBackup completed successfully!")
        return 0
    else:
        print("\nBackup failed!")
        return 1


if __name__ == "__main__":
    sys.exit(main())
