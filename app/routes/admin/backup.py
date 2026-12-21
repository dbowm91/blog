from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone

from flask import render_template, redirect, url_for, request, flash, send_file, abort, current_app
from flask.typing import ResponseReturnValue

from app.extensions import db
from app.routes.admin import admin, admin_required
from app.routes.admin.helpers import _get_backup_dir, _resolve_database_path, logger
from app.utils import safe_delete_file
from app.routes.admin.helpers.shared import validate_backup_filename
from sqlalchemy.exc import SQLAlchemyError


@admin.route("/backup")
@admin_required
def backup() -> ResponseReturnValue:
    """
    Backup management - list available backups.

    Methods: GET
    GET: Renders backup page listing all database backups in instance/backups/.
    Requires: Admin authentication.
    """
    from app.services.backup import is_database_backup_filename

    backup_dir = _get_backup_dir()
    backups = []
    if os.path.isdir(backup_dir):
        for fname in sorted(os.listdir(backup_dir), reverse=True):
            if is_database_backup_filename(fname) and os.path.isfile(
                os.path.join(backup_dir, fname)
            ):
                fpath = os.path.join(backup_dir, fname)
                stat = os.stat(fpath)
                backups.append(
                    {
                        "name": fname,
                        "size": stat.st_size,
                        "mtime": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                        "encrypted": fname.endswith(".gpg"),
                    }
                )
    return render_template("admin/backup.html", backups=backups)


@admin.route("/backup/create", methods=["POST"])
@admin_required
def create_backup() -> ResponseReturnValue:
    """
    Create a new database backup.

    Methods: POST
    POST: Creates a timestamped database backup. Optional gzip compression.
    Requires: Admin authentication.
    Form params:
        compress (checkbox) - Enable gzip compression
        encrypt (checkbox) - Enable AES-256-GCM encryption (requires BACKUP_ENCRYPTION_KEY env var)
    """
    from app.services.backup import create_backup as _create_backup, resolve_uploads_dir

    compress = "compress" in request.form
    encrypt = "encrypt" in request.form
    db_path = _resolve_database_path()
    backup_dir = _get_backup_dir()
    result = _create_backup(
        db_path,
        backup_dir,
        compress=compress,
        keep=10,
        encrypt=encrypt,
        uploads_dir=resolve_uploads_dir(current_app),
    )
    if result:
        flash("Backup created successfully.", "success")
    else:
        flash("Backup failed.", "error")
    return redirect(url_for("admin.backup"))


@admin.route("/backup/download/<filename>")
@admin_required
def download_backup(filename) -> ResponseReturnValue:
    """
    Download a backup file.

    Methods: GET
    GET: Streams the backup file as an attachment.
    Requires: Admin authentication.
    Path params: filename - Name of backup file (validated against regex).
    """
    if not validate_backup_filename(filename):
        abort(400)
    backup_dir = _get_backup_dir()
    filepath = os.path.join(backup_dir, filename)
    real_path = os.path.realpath(filepath)
    if not real_path.startswith(os.path.realpath(backup_dir) + os.sep):
        abort(400)
    if not os.path.exists(real_path):
        abort(404)
    return send_file(real_path, as_attachment=True, download_name=filename)


@admin.route("/backup/restore/<filename>", methods=["POST"])
@admin_required
def restore_backup(filename) -> ResponseReturnValue:
    """
    Restore database from a backup.

    Methods: POST
    POST: Restores database from backup file. Handles gzip decompression and AES-256-GCM decryption.
          Closes existing connections before overwriting.
    Requires: Admin authentication.
    Path params: filename - Name of backup file to restore.
    Warning: Requires app restart for full effect.
    """
    if not validate_backup_filename(filename):
        abort(400)
    backup_dir = _get_backup_dir()
    filepath = os.path.join(backup_dir, filename)
    real_path = os.path.realpath(filepath)
    if not real_path.startswith(os.path.realpath(backup_dir) + os.sep):
        abort(400)
    if not os.path.exists(real_path):
        abort(404)
    db_path = _resolve_database_path()
    from app.services.backup import prepare_database_backup, restore_database

    try:
        with prepare_database_backup(real_path) as prepared_path:
            db.session.remove()
            db.engine.dispose()
            restore_database(db_path, prepared_path)
    except (OSError, EOFError, ValueError, RuntimeError, SQLAlchemyError, sqlite3.Error) as error:
        logger.error("Restore failed for %s: %s", filename, type(error).__name__, exc_info=True)
        flash("Restore failed. Please try again.", "error")
        return redirect(url_for("admin.backup"))

    flash(
        f"Database restored from {filename}. You may need to restart the app for all changes to take effect.",
        "success",
    )
    return redirect(url_for("admin.backup"))


@admin.route("/backup/delete/<filename>", methods=["POST"])
@admin_required
def delete_backup(filename) -> ResponseReturnValue:
    """
    Delete a backup file.

    Methods: POST
    POST: Deletes the backup file from instance/backups/.
    Requires: Admin authentication.
    Path params: filename - Name of backup file to delete.
    """
    if not validate_backup_filename(filename):
        abort(400)
    backup_dir = _get_backup_dir()
    filepath = os.path.join(backup_dir, filename)
    real_path = os.path.realpath(filepath)
    if not real_path.startswith(os.path.realpath(backup_dir) + os.sep):
        abort(400)
    if os.path.exists(real_path):
        if safe_delete_file(real_path):
            from app.services.backup import uploads_archive_path_for_backup

            archive_path = uploads_archive_path_for_backup(real_path)
            if archive_path and os.path.exists(archive_path):
                safe_delete_file(archive_path)
            flash(f"Backup {filename} deleted.", "success")
        else:
            flash("Failed to delete backup file.", "error")
    else:
        abort(404)
    return redirect(url_for("admin.backup"))


@admin.route("/backup/verify/<filename>")
@admin_required
def verify_backup(filename) -> ResponseReturnValue:
    """
    Verify the integrity of a backup file.

    Methods: GET
    GET: Verifies backup file integrity and returns result as JSON.
    Requires: Admin authentication.
    Path params: filename - Name of backup file to verify.
    """
    from pathlib import Path
    from app.backup_integrity import verify_backup_integrity

    if not validate_backup_filename(filename):
        abort(400)
    backup_dir = _get_backup_dir()
    filepath = os.path.join(backup_dir, filename)
    real_path = os.path.realpath(filepath)
    if not real_path.startswith(os.path.realpath(backup_dir) + os.sep):
        abort(400)
    if not os.path.exists(real_path):
        abort(404)

    is_valid, message = verify_backup_integrity(Path(real_path))
    return {"valid": is_valid, "message": message}


@admin.route("/backup/verify-all")
@admin_required
def verify_all_backups() -> ResponseReturnValue:
    """
    Verify integrity of all backups in the backup directory.

    Methods: GET
    GET: Verifies all backup files and returns summary as JSON.
    Requires: Admin authentication.
    """
    from pathlib import Path
    from app.backup_integrity import verify_backup_set

    backup_dir = _get_backup_dir()
    results = verify_backup_set(Path(backup_dir))
    return results
