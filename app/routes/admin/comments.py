from __future__ import annotations

from typing import Any, cast

from flask import abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue
from flask_login import current_user
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import QueryableAttribute, joinedload

from app.extensions import db
from app.models import AdminAuditLog, Comment, CommentRule
from app.routes.admin import admin, admin_required
from app.routes.admin.helpers import logger
from app.services.comment_moderation import (
    ACTION_LABELS,
    ACTIONS,
    RuleValidationError,
    test_rules,
    validate_rule_form,
)

BULK_ACTIONS: dict[str, str] = {
    "approve": "approved",
    "reject": "rejected",
    "spam": "marked as spam",
    "delete": "deleted",
}


def _filters() -> dict[str, Any]:
    """Return the list filters, preferring the submitted form to the query string."""
    approved = request.form.get("approved") or request.args.get("approved") or "no"
    spam = request.form.get("spam") or request.args.get("spam") or "all"
    page = request.form.get("page", type=int) or request.args.get("page", type=int) or 1
    return {"approved": approved, "spam": spam, "page": page}


def _back_to_list() -> ResponseReturnValue:
    return redirect(url_for("admin.comments_list", **_filters()))


def _audit(
    action: str,
    target_id: Any,
    details: str,
    target_type: str = "comment",
) -> None:
    db.session.add(
        AdminAuditLog(
            actor_id=current_user.id,
            action=action,
            target_id=target_id,
            target_type=target_type,
            details=details[:200],
            ip_address=request.remote_addr,
        )
    )


def _commit(action: str) -> bool:
    try:
        db.session.commit()
    except (IntegrityError, OperationalError):
        db.session.rollback()
        flash("Database error occurred.", "error")
        return False
    logger.info(action)
    return True


@admin.route("/comments")
@admin_required
def comments_list() -> Any:
    """
    List all comments for moderation.

    Methods: GET
    GET: Renders comments list with filtering by approved/spam status.
    Query params:
        approved: Filter by approval status (yes/no/all)
        spam: Filter by spam/quarantine status (yes/no/all)
        page: Page number (default 1)
    Requires: Admin authentication.
    """
    approved_filter = request.args.get("approved", "no")
    spam_filter = request.args.get("spam", "all")
    page = request.args.get("page", 1, type=int)

    query = (
        select(Comment)
        .options(
            joinedload(cast(QueryableAttribute, Comment.post)),
            joinedload(cast(QueryableAttribute, Comment.parent)),
        )
        .order_by(Comment.created_at.desc())
    )

    if approved_filter == "yes":
        query = query.filter(Comment.approved.is_(True))
    elif approved_filter == "no":
        query = query.filter(Comment.approved.is_(False))

    if spam_filter == "yes":
        query = query.filter(Comment.is_spam.is_(True))
    elif spam_filter == "no":
        query = query.filter(Comment.is_spam.is_(False))

    pagination = db.paginate(query, page=page, per_page=50, error_out=False)
    comments = pagination.items

    counts = {
        "pending": db.session.execute(
            select(func.count()).select_from(Comment).where(Comment.approved.is_(False))
        ).scalar_one(),
        "spam": db.session.execute(
            select(func.count()).select_from(Comment).where(Comment.is_spam.is_(True))
        ).scalar_one(),
        "rules": db.session.execute(
            select(func.count()).select_from(CommentRule)
        ).scalar_one(),
    }

    return render_template(
        "admin/comments.html",
        comments=comments,
        pagination=pagination,
        approved_filter=approved_filter,
        spam_filter=spam_filter,
        counts=counts,
    )


@admin.route("/comments/<int:comment_id>/approve", methods=["POST"])
@admin_required
def approve_comment(comment_id: int) -> Any:
    """Approve a comment. Also clears spam flag if present."""
    comment = db.session.get(Comment, comment_id)
    if not comment:
        abort(404)
    comment.approved = True
    if comment.is_spam:
        comment.is_spam = False
    _audit("comment.approve", comment.id, comment.author_email)
    if _commit("Comment approved: comment_id=%d" % comment_id):
        flash("Comment approved.", "success")
    return _back_to_list()


@admin.route("/comments/<int:comment_id>/reject", methods=["POST"])
@admin_required
def reject_comment(comment_id: int) -> Any:
    """Send an approved comment back to the queue."""
    comment = db.session.get(Comment, comment_id)
    if not comment:
        abort(404)
    comment.approved = False
    _audit("comment.reject", comment.id, comment.author_email)
    if _commit("Comment rejected: comment_id=%d" % comment_id):
        flash("Comment rejected.", "success")
    return _back_to_list()


@admin.route("/comments/<int:comment_id>/spam", methods=["POST"])
@admin_required
def mark_comment_spam(comment_id: int) -> Any:
    """Quarantine a comment and take it off the public page."""
    comment = db.session.get(Comment, comment_id)
    if not comment:
        abort(404)
    comment.approved = False
    comment.is_spam = True
    if not comment.moderation_reason:
        comment.moderation_reason = "Marked as spam by a moderator"
    _audit("comment.spam", comment.id, comment.author_email)
    if _commit("Comment marked as spam: comment_id=%d" % comment_id):
        flash("Comment marked as spam.", "success")
    return _back_to_list()


@admin.route("/comments/<int:comment_id>/delete", methods=["POST"])
@admin_required
def delete_comment(comment_id: int) -> Any:
    """Delete a comment and every reply beneath it."""
    comment = db.session.get(Comment, comment_id)
    if not comment:
        abort(404)
    _audit("comment.delete", comment.id, comment.author_email)
    db.session.delete(comment)
    if _commit("Comment deleted: comment_id=%d" % comment_id):
        flash("Comment deleted.", "success")
    return _back_to_list()


@admin.route("/comments/bulk", methods=["POST"])
@admin_required
def bulk_comments() -> Any:
    """Apply one moderation action to every selected comment."""
    action = request.form.get("action", "")
    if action not in BULK_ACTIONS:
        flash("Choose one of the available actions.", "error")
        return _back_to_list()

    selected = [
        int(value) for value in request.form.getlist("comment_ids") if str(value).isdigit()
    ]
    if not selected:
        flash("Select at least one comment.", "error")
        return _back_to_list()

    comments = (
        db.session.execute(select(Comment).where(Comment.id.in_(selected))).scalars().all()
    )
    if not comments:
        flash("Those comments no longer exist.", "error")
        return _back_to_list()

    if action == "approve":
        for comment in comments:
            comment.approved = True
            comment.is_spam = False
    elif action == "reject":
        for comment in comments:
            comment.approved = False
    elif action == "spam":
        for comment in comments:
            comment.approved = False
            comment.is_spam = True
            if not comment.moderation_reason:
                comment.moderation_reason = "Marked as spam by a moderator"
    else:
        for comment in comments:
            if comment.parent_id is not None and comment.parent_id in selected:
                continue
            db.session.delete(comment)

    _audit(
        f"comment.bulk_{action}",
        None,
        f"{len(comments)} comments",
    )
    if not _commit("Bulk comment action: action=%s count=%d" % (action, len(comments))):
        return _back_to_list()

    noun = "comment" if len(comments) == 1 else "comments"
    flash(f"{len(comments)} {noun} {BULK_ACTIONS[action]}.", "success")
    return _back_to_list()


def _render_rules_page(test_text: str = "", test_results: Any = None) -> Any:
    rules = (
        db.session.execute(select(CommentRule).order_by(CommentRule.id.asc())).scalars().all()
    )
    return render_template(
        "admin/comment_rules.html",
        rules=rules,
        actions=ACTIONS,
        action_labels=ACTION_LABELS,
        test_text=test_text,
        test_results=test_results,
    )


@admin.route("/comments/rules")
@admin_required
def comment_rules() -> Any:
    """
    List the keyword rules that decide how a comment is handled.

    Methods: GET
    GET: Renders the rule list, the add form and the test box.
    Requires: Admin authentication.
    """
    return _render_rules_page()


@admin.route("/comments/rules", methods=["POST"])
@admin_required
def add_comment_rule() -> Any:
    """Add a rule, refusing a pattern that cannot be safely used."""
    try:
        pattern, action, note = validate_rule_form(request.form)
    except RuleValidationError as error:
        flash(str(error), "error")
        return redirect(url_for("admin.comment_rules"))

    duplicate = db.session.execute(
        select(CommentRule).where(CommentRule.pattern == pattern)
    ).scalar_one_or_none()
    if duplicate is not None:
        flash("That pattern already has a rule.", "error")
        return redirect(url_for("admin.comment_rules"))

    rule = CommentRule(pattern=pattern, action=action, note=note, enabled=True)
    db.session.add(rule)
    try:
        db.session.flush()
        _audit(
            "comment.rule_add",
            rule.id,
            f"{action}: {pattern}",
            target_type="comment_rule",
        )
    except (IntegrityError, OperationalError):
        db.session.rollback()
        flash("Database error occurred.", "error")
        return redirect(url_for("admin.comment_rules"))

    if not _commit("Comment rule added: rule_id=%d" % rule.id):
        return redirect(url_for("admin.comment_rules"))
    flash("Rule added.", "success")
    return redirect(url_for("admin.comment_rules"))


@admin.route("/comments/rules/<int:rule_id>/toggle", methods=["POST"])
@admin_required
def toggle_comment_rule(rule_id: int) -> Any:
    """Enable or disable a rule without deleting it."""
    rule = db.session.get(CommentRule, rule_id)
    if not rule:
        abort(404)
    rule.enabled = not rule.enabled
    _audit(
        "comment.rule_toggle",
        rule.id,
        f"enabled={rule.enabled}",
        target_type="comment_rule",
    )
    if _commit("Comment rule toggled: rule_id=%d enabled=%s" % (rule_id, rule.enabled)):
        flash("Rule enabled." if rule.enabled else "Rule disabled.", "success")
    return redirect(url_for("admin.comment_rules"))


@admin.route("/comments/rules/<int:rule_id>/delete", methods=["POST"])
@admin_required
def delete_comment_rule(rule_id: int) -> Any:
    """Delete a rule."""
    rule = db.session.get(CommentRule, rule_id)
    if not rule:
        abort(404)
    _audit("comment.rule_delete", rule.id, rule.pattern, target_type="comment_rule")
    db.session.delete(rule)
    if _commit("Comment rule deleted: rule_id=%d" % rule_id):
        flash("Rule deleted.", "success")
    return redirect(url_for("admin.comment_rules"))


@admin.route("/comments/rules/test", methods=["POST"])
@admin_required
def test_comment_rules() -> Any:
    """Run every rule against a sample comment and show what matches."""
    text = (request.form.get("test_text") or "").strip()
    if not text:
        flash("Paste some comment text to test.", "error")
        return redirect(url_for("admin.comment_rules"))
    return _render_rules_page(test_text=text, test_results=test_rules(text))
