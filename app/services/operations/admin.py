"""Admin service functions — reusable logic for user/admin management."""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AdminAuditLog, AdminSession, User
from app.utils import is_valid_email
from app.services.operations.results import (
    AdminCreatedResult,
    AdminListResult,
    AdminPasswordResetResult,
    AdminPromotedResult,
)
from app.transaction import commit_with_rollback


def _check_password_complexity(password: str) -> bool:
    if len(password) < 8:
        return False
    has_lower = any(c.islower() for c in password)
    has_upper = any(c.isupper() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_special = any(not c.isalnum() for c in password)
    return sum((has_lower, has_upper, has_digit, has_special)) >= 3


def normalize_user_email(email: str | None, *, exclude_user_id: int | None = None) -> str | None:
    """Trim, validate, and enforce case-insensitive email uniqueness."""
    normalized = (email or "").strip().casefold()
    if not normalized:
        return None
    if len(normalized) > 120 or not is_valid_email(normalized):
        raise ValueError("Enter a valid email address.")

    query = select(User.id).where(func.lower(User.email) == normalized)
    if exclude_user_id is not None:
        query = query.where(User.id != exclude_user_id)
    if db.session.execute(query).first():
        raise ConflictError("Email address is already in use.")
    return normalized


def change_user_password(
    user: User,
    password: str,
    *,
    actor_id: int | None = None,
    action: str = "user.password_change",
    details: str = "Password changed by an administrator",
    commit: bool = True,
) -> None:
    """Set a password and revoke tracked admin sessions atomically."""
    if not _check_password_complexity(password):
        raise ValueError(
            "Password must be at least 8 characters and contain "
            "at least 3 of 4: lowercase, uppercase, digit, special character."
        )

    user.set_password(password)
    user.reset_token = None
    user.reset_token_expires_at = None
    db.session.execute(delete(AdminSession).where(AdminSession.user_id == user.id))
    db.session.add(
        AdminAuditLog(
            actor_id=actor_id,
            action=action,
            target_id=user.id,
            target_type="user",
            details=details,
        )
    )
    if commit:
        commit_with_rollback()


def create_admin(
    username: str, password: str, *, email: str | None = None, update_existing: bool = False
) -> AdminCreatedResult:
    if not _check_password_complexity(password):
        raise ValueError(
            "Password must be at least 8 characters and contain "
            "at least 3 of 4: lowercase, uppercase, digit, special character."
        )

    existing = db.session.execute(select(User).filter_by(username=username)).scalar_one_or_none()
    email_value = (
        normalize_user_email(email, exclude_user_id=existing.id if existing else None)
        if email is not None
        else None
    )

    if existing:
        if not update_existing:
            raise ConflictError(f"User '{username}' already exists.")

        old_email = existing.email
        existing.is_admin = True
        if email is not None:
            existing.email = email_value
            if existing.email != old_email:
                db.session.add(
                    AdminAuditLog(
                        actor_id=None,
                        action="user.email_update",
                        target_id=existing.id,
                        target_type="user",
                        details="Email address updated by an administrator",
                    )
                )
        change_user_password(existing, password, commit=False)
        try:
            commit_with_rollback()
        except IntegrityError as error:
            db.session.rollback()
            if email is not None:
                raise ConflictError("Email address is already in use.") from error
            raise
        return AdminCreatedResult(
            ok=True,
            code="admin.created",
            summary=f"User '{username}' promoted to admin.",
            username=username,
            details={"action": "promoted", "existing_user": True},
        )

    user = User(username=username, is_admin=True, email=email_value)
    user.set_password(password)
    db.session.add(user)
    try:
        if email_value is not None:
            db.session.flush()
            db.session.add(
                AdminAuditLog(
                    actor_id=None,
                    action="user.email_create",
                    target_id=user.id,
                    target_type="user",
                    details="Email address set during admin creation",
                )
            )
        commit_with_rollback()
    except IntegrityError as error:
        db.session.rollback()
        if email is not None:
            raise ConflictError("Email address is already in use.") from error
        raise ConflictError(f"User '{username}' already exists.") from error

    return AdminCreatedResult(
        ok=True,
        code="admin.created",
        summary=f"Admin user '{username}' created.",
        username=username,
        details={"action": "created", "existing_user": False},
    )


def promote_admin(username: str) -> AdminPromotedResult:
    user = db.session.execute(select(User).filter_by(username=username)).scalar_one_or_none()

    if not user:
        raise ValueError(f"User '{username}' not found.")

    if user.is_admin:
        raise ConflictError(f"User '{username}' is already an admin.")

    user.is_admin = True
    commit_with_rollback()

    return AdminPromotedResult(
        ok=True,
        code="admin.promoted",
        summary=f"User '{username}' promoted to admin.",
        username=username,
    )


def reset_admin_password(username: str, password: str) -> AdminPasswordResetResult:
    if not _check_password_complexity(password):
        raise ValueError(
            "Password must be at least 8 characters and contain "
            "at least 3 of 4: lowercase, uppercase, digit, special character."
        )

    user = db.session.execute(select(User).filter_by(username=username)).scalar_one_or_none()

    if not user:
        raise ValueError(f"User '{username}' not found.")

    change_user_password(
        user,
        password,
        action="user.password_reset",
        details="Password reset by an administrator",
    )

    return AdminPasswordResetResult(
        ok=True,
        code="admin.password_reset",
        summary=f"Password reset for user '{username}'.",
        username=username,
    )


def list_admins() -> AdminListResult:
    admins = (
        db.session.execute(select(User).filter_by(is_admin=True).order_by(User.username))
        .scalars()
        .all()
    )

    admin_dicts = [{"id": u.id, "username": u.username, "email": u.email} for u in admins]

    return AdminListResult(
        ok=True,
        code="admin.list",
        summary=f"Found {len(admins)} admin user(s).",
        admins=admin_dicts,
        details={"count": len(admins)},
    )


class ConflictError(Exception):
    pass
