"""CLI commands for backup operations."""

from __future__ import annotations

import click

from devlog_cli.context import CliContext
from devlog_cli.exit_codes import ExitCode
from devlog_cli.output import render
from devlog_cli.result import Result


@click.group()
def backup() -> None:
    """Backup and restore."""


@backup.command("create")
@click.option("--compress", is_flag=True, default=False, help="Compress the backup with gzip.")
@click.option("--encrypt", is_flag=True, default=False, help="Encrypt the backup with AES-256-GCM.")
@click.option("--keep", default=7, type=int, help="Number of backups to retain.")
@click.pass_context
def backup_create(ctx: click.Context, compress: bool, encrypt: bool, keep: int) -> None:
    """Create a database backup."""
    cli_ctx: CliContext = ctx.obj

    try:
        app = cli_ctx.ensure_app_context()
    except Exception as exc:
        r = Result.failure(
            code="backup.create.app_context_failed",
            summary=f"Failed to initialize application: {exc}",
            exit_code=ExitCode.GENERAL_FAILURE,
        )
        render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
        raise SystemExit(r.exit_code)

    with app.app_context():
        try:
            from app.services.operations.backup import create_backup_operation
        except ImportError as exc:
            r = Result.failure(
                code="backup.create.import_failed",
                summary=f"Backup service unavailable: {exc}",
                exit_code=ExitCode.MISSING_DEPENDENCY,
            )
            render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
            raise SystemExit(r.exit_code)

        try:
            op_result = create_backup_operation(
                compress=compress,
                encrypt=encrypt,
                keep=keep,
            )
        except Exception as exc:
            r = Result.failure(
                code="backup.create.error",
                summary=f"Backup failed: {exc}",
                exit_code=ExitCode.BACKUP_ERROR,
            )
            render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
            raise SystemExit(r.exit_code)

    details = dict(op_result.details)
    if op_result.path:
        details["path"] = op_result.path
    details["verified"] = op_result.verified

    if op_result.ok:
        r = Result.success(
            code=op_result.code,
            summary=op_result.summary,
            details=details,
            warnings=op_result.warnings,
        )
    else:
        exit_code = ExitCode.BACKUP_ERROR
        if op_result.code == "backup.create.db_not_found":
            exit_code = ExitCode.DATABASE_ERROR
        elif op_result.code == "backup.create.encryption_unavailable":
            exit_code = ExitCode.MISSING_DEPENDENCY
        r = Result.failure(
            code=op_result.code,
            summary=op_result.summary,
            exit_code=exit_code,
            details=details,
            warnings=op_result.warnings,
            remediation=op_result.remediation,
        )

    render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
    raise SystemExit(r.exit_code)


@backup.command("verify")
@click.argument("path", type=click.Path(exists=True))
@click.pass_context
def backup_verify(ctx: click.Context, path: str) -> None:
    """Verify a backup file exists and is readable."""
    cli_ctx: CliContext = ctx.obj

    try:
        app = cli_ctx.ensure_app_context()
    except Exception as exc:
        r = Result.failure(
            code="backup.verify.app_context_failed",
            summary=f"Failed to initialize application: {exc}",
            exit_code=ExitCode.GENERAL_FAILURE,
        )
        render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
        raise SystemExit(r.exit_code)

    with app.app_context():
        try:
            from app.services.operations.backup import verify_backup
        except ImportError as exc:
            r = Result.failure(
                code="backup.verify.import_failed",
                summary=f"Backup service unavailable: {exc}",
                exit_code=ExitCode.MISSING_DEPENDENCY,
            )
            render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
            raise SystemExit(r.exit_code)

        try:
            op_result = verify_backup(path)
        except Exception as exc:
            r = Result.failure(
                code="backup.verify.error",
                summary=f"Verification failed: {exc}",
                exit_code=ExitCode.BACKUP_ERROR,
            )
            render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
            raise SystemExit(r.exit_code)

    details = dict(op_result.details)
    details["path"] = op_result.path

    if op_result.ok:
        r = Result.success(
            code=op_result.code,
            summary=op_result.summary,
            details=details,
            warnings=op_result.warnings,
        )
    else:
        r = Result.failure(
            code=op_result.code,
            summary=op_result.summary,
            exit_code=ExitCode.BACKUP_ERROR,
            details=details,
            warnings=op_result.warnings,
            remediation=op_result.remediation,
        )

    render(r, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
    raise SystemExit(r.exit_code)


@backup.command("inspect")
@click.argument("path", type=click.Path(exists=True))
@click.option("--json", "json_mode", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def backup_inspect(ctx: click.Context, path: str, json_mode: bool) -> None:
    """Inspect a backup file's type and properties."""
    cli_ctx: CliContext = ctx.obj
    json_mode = json_mode or cli_ctx.json_mode

    try:
        app = cli_ctx.ensure_app_context()
    except Exception as exc:
        r = Result.failure(
            code="backup.inspect.app_context_failed",
            summary=f"Failed to initialize application: {exc}",
            exit_code=ExitCode.GENERAL_FAILURE,
        )
        render(r, json_mode=json_mode, verbose=cli_ctx.verbose)
        raise SystemExit(r.exit_code)

    with app.app_context():
        try:
            from app.services.operations.backup import inspect_backup
        except ImportError as exc:
            r = Result.failure(
                code="backup.inspect.import_failed",
                summary=f"Backup service unavailable: {exc}",
                exit_code=ExitCode.MISSING_DEPENDENCY,
            )
            render(r, json_mode=json_mode, verbose=cli_ctx.verbose)
            raise SystemExit(r.exit_code)

        try:
            op_result = inspect_backup(path)
        except Exception as exc:
            r = Result.failure(
                code="backup.inspect.error",
                summary=f"Inspection failed: {exc}",
                exit_code=ExitCode.BACKUP_ERROR,
            )
            render(r, json_mode=json_mode, verbose=cli_ctx.verbose)
            raise SystemExit(r.exit_code)

    details = dict(op_result.details)
    details["path"] = op_result.path

    if op_result.ok:
        r = Result.success(
            code=op_result.code,
            summary=op_result.summary,
            details=details,
        )
    else:
        r = Result.failure(
            code=op_result.code,
            summary=op_result.summary,
            exit_code=ExitCode.BACKUP_ERROR,
            details=details,
            remediation=op_result.remediation,
        )

    render(r, json_mode=json_mode, verbose=cli_ctx.verbose)
    raise SystemExit(r.exit_code)


@backup.command("verify-uploads")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.pass_context
def backup_verify_uploads(ctx: click.Context, path: str) -> None:
    """Verify an uploads archive and its member paths."""
    cli_ctx: CliContext = ctx.obj
    try:
        from app.services.backup import verify_uploads_archive

        valid = verify_uploads_archive(path)
        if not valid:
            raise ValueError("Uploads archive verification failed")
        result = Result.success(
            code="backup.uploads.verify.ok",
            summary="Uploads archive is valid.",
            details={"path": path, "valid": True},
        )
    except (OSError, ValueError, RuntimeError) as exc:
        result = Result.failure(
            code="backup.uploads.verify.failed",
            summary=f"Uploads archive verification failed: {exc}",
            exit_code=ExitCode.BACKUP_ERROR,
            details={"path": path, "valid": False},
        )
    render(result, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
    raise SystemExit(result.exit_code)


@backup.command("list-uploads")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.pass_context
def backup_list_uploads(ctx: click.Context, path: str) -> None:
    """List safe member paths in an uploads archive."""
    cli_ctx: CliContext = ctx.obj
    try:
        from app.services.backup import list_uploads_archive

        members = list_uploads_archive(path)
        result = Result.success(
            code="backup.uploads.list.ok",
            summary=f"Uploads archive contains {len(members)} member(s).",
            details={"path": path, "members": members},
        )
    except (OSError, ValueError, RuntimeError) as exc:
        result = Result.failure(
            code="backup.uploads.list.failed",
            summary=f"Could not list uploads archive: {exc}",
            exit_code=ExitCode.BACKUP_ERROR,
            details={"path": path},
        )
    render(result, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
    raise SystemExit(result.exit_code)


@backup.command("restore-uploads")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.option("--uploads-dir", type=click.Path(file_okay=False), help="Target uploads directory.")
@click.option(
    "--apply",
    is_flag=True,
    default=False,
    help="Replace the target directory with archive contents.",
)
@click.pass_context
def backup_restore_uploads(
    ctx: click.Context, path: str, uploads_dir: str | None, apply: bool
) -> None:
    """Restore an uploads archive to an explicit target directory."""
    cli_ctx: CliContext = ctx.obj
    try:
        app = cli_ctx.ensure_app_context()
        with app.app_context():
            from flask import current_app

            from app.services.backup import resolve_uploads_dir, restore_uploads_archive

            target = uploads_dir or resolve_uploads_dir(current_app)
            restore_uploads_archive(path, target, apply=apply)
        result = Result.success(
            code="backup.uploads.restore.ok",
            summary=f"Uploads archive restored to {target}.",
            details={"path": path, "uploads_dir": target, "applied": True},
        )
    except Exception as exc:
        result = Result.failure(
            code="backup.uploads.restore.failed",
            summary=f"Uploads restore failed: {exc}",
            exit_code=ExitCode.BACKUP_ERROR,
            details={"path": path, "uploads_dir": uploads_dir, "applied": False},
        )
    render(result, json_mode=cli_ctx.json_mode, verbose=cli_ctx.verbose)
    raise SystemExit(result.exit_code)


def register_backup_commands(backup_group: click.Group) -> None:
    """Register backup subcommands on the given Click group."""
    for cmd in [
        backup_create,
        backup_verify,
        backup_inspect,
        backup_verify_uploads,
        backup_list_uploads,
        backup_restore_uploads,
    ]:
        backup_group.add_command(cmd)
