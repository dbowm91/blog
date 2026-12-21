"""Database and search service functions — reusable logic for integrity checks and search rebuilds."""

from __future__ import annotations

import logging

from sqlalchemy import func, select, text
from sqlalchemy.exc import DatabaseError, OperationalError, ProgrammingError

from app.db_utils import get_database_dialect, is_sqlite_database
from app.extensions import db
from app.search import rebuild_fts
from app.services.operations.results import (
    DatabaseCheckResult,
    SearchRebuildResult,
    MigrationStatusResult,
)

logger = logging.getLogger(__name__)


def check_database_integrity() -> DatabaseCheckResult:
    """Run database integrity check.

    SQLite: PRAGMA integrity_check.
    Non-SQLite: returns unsupported status.

    Returns DatabaseCheckResult with ok=True if healthy, ok=False if degraded or unsupported.
    """
    backend = get_database_dialect()

    if not is_sqlite_database():
        return DatabaseCheckResult(
            ok=False,
            code="db.integrity.unsupported",
            summary=f"Integrity check not supported for {backend} backend.",
            backend=backend,
            healthy=False,
            details={"dialect": backend},
            remediation=["Use the native integrity check tool for this database backend."],
        )

    try:
        result = db.session.execute(text("PRAGMA integrity_check"))
        row = result.scalar()
    except (OperationalError, ProgrammingError, DatabaseError) as e:
        db.session.rollback()
        return DatabaseCheckResult(
            ok=False,
            code="db.integrity.error",
            summary=f"Integrity check failed: {e}",
            backend=backend,
            healthy=False,
            details={"dialect": backend, "error": str(e)},
            remediation=["Consider restoring from a backup."],
        )
    finally:
        db.session.remove()

    if row == "ok":
        return DatabaseCheckResult(
            ok=True,
            code="db.integrity.ok",
            summary="Database integrity check passed.",
            backend=backend,
            healthy=True,
            details={"result": row},
        )

    return DatabaseCheckResult(
        ok=False,
        code="db.integrity.failed",
        summary=f"Database integrity check failed: {row}",
        backend=backend,
        healthy=False,
        details={"result": row},
        remediation=["Consider restoring from a backup."],
    )


def rebuild_search_index() -> SearchRebuildResult:
    """Rebuild the FTS5 search index from scratch.

    Returns SearchRebuildResult with the count of indexed published posts.
    """
    from app.models import Post

    try:
        rebuild_fts()
    except Exception as e:
        logger.warning("FTS5 rebuild raised: %s", e)
        return SearchRebuildResult(
            ok=False,
            code="db.search.rebuild_error",
            summary=f"Search rebuild failed: {e}",
            indexed_count=0,
            details={"error": str(e)},
            remediation=["Check database connectivity and FTS5 availability."],
        )

    try:
        count = (
            db.session.execute(
                select(func.count(Post.id)).where(Post.published == True)  # noqa: E712
            ).scalar()
            or 0
        )
    except (OperationalError, ProgrammingError, DatabaseError) as e:
        db.session.rollback()
        logger.warning("Failed to count indexed posts: %s", e)
        count = 0
    finally:
        db.session.remove()

    return SearchRebuildResult(
        ok=True,
        code="db.search.rebuilt",
        summary=f"Search index rebuilt. {count} post(s) indexed.",
        indexed_count=count,
        details={"dialect": get_database_dialect()},
    )


def _applied_revisions(script, head: str) -> set[str]:
    """Every revision the given head already includes, branches included."""
    applied: set[str] = set()
    stack = [head]
    while stack:
        current = stack.pop()
        if not current or current in applied:
            continue
        applied.add(current)
        revision = script.get_revision(current)
        if revision is None:
            continue
        down = revision.down_revision
        if isinstance(down, (tuple, list)):
            stack.extend(down)
        elif down:
            stack.append(down)
    return applied


def _migration_state() -> tuple[str, int | None]:
    """Report the applied migration head and the number of unapplied revisions.

    The count is None when Alembic cannot read the revision state, so the
    caller says the count is unknown instead of claiming the database is
    current.
    """
    try:
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from flask import current_app

        extension = current_app.extensions.get("migrate")
        if extension is None:
            return "", None
        script = ScriptDirectory.from_config(extension.migrate.get_config())
        revisions = {revision.revision for revision in script.walk_revisions()}
        applied: set[str] = set()
        with extension.db.engine.connect() as connection:
            context = MigrationContext.configure(connection)
            heads = list(context.get_current_heads())
        for head in heads:
            applied |= _applied_revisions(script, head)
        current_head = heads[0] if heads else ""
        return current_head, len(revisions - applied)
    except Exception as exc:
        logger.warning("Could not read the migration state: %s", exc)
        return "", None


def get_migration_status() -> MigrationStatusResult:
    """Report current Alembic migration head and pending migrations.

    Requires application context.
    """
    head, pending = _migration_state()
    if pending is None:
        return MigrationStatusResult(
            ok=False,
            code="db.migration.status_error",
            summary="Could not determine migration status.",
            current_head=head,
            pending_count=None,
            details={"pending_count": None},
            remediation=["Ensure Flask-Migrate is configured and the database is initialized."],
        )

    summary = (
        f"Current migration head: {head}"
        if head
        else "No migration has been applied to this database."
    )
    return MigrationStatusResult(
        ok=True,
        code="db.migration.status",
        summary=summary,
        current_head=head,
        pending_count=pending,
        details={"pending_count": pending},
    )


def run_migrations() -> MigrationStatusResult:
    """Run ``flask db upgrade`` to apply pending migrations.

    Requires application context. In production, a backup-before-migration
    policy belongs to the update lifecycle; this function only applies migrations.
    """
    try:
        from flask_migrate import upgrade as flask_migrate_upgrade

        flask_migrate_upgrade()
    except Exception as e:
        return MigrationStatusResult(
            ok=False,
            code="db.migration.failed",
            summary=f"Migration failed: {e}",
            current_head="",
            pending_count=None,
            details={"error": str(e)},
            remediation=[
                "Check migration files and database state.",
                "Consider restoring from a backup if the database is corrupted.",
            ],
        )

    head, pending = _migration_state()

    summary = (
        f"Migrations applied. Current head: {head}"
        if head
        else "Migrations applied. Current head: unknown"
    )
    return MigrationStatusResult(
        ok=True,
        code="db.migration.applied",
        summary=summary,
        current_head=head,
        pending_count=pending,
        details={"pending_count": pending},
    )
