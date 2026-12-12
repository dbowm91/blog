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
    MAX_PATTERNS_PER_SUBMIT,
    RuleValidationError,
    compile_pattern,
    parse_rule_lines,
    test_rules,
    validate_action_note,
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


def _skipped_note(duplicates: int, refused: list[str]) -> str:
    """Explain the lines that did not become rules, without listing all of them."""
    parts: list[str] = []
    if duplicates:
        noun = "line" if duplicates == 1 else "lines"
        parts.append(f"{duplicates} {noun} already had a rule")
    if refused:
        shown = refused[:3]
        rest = len(refused) - len(shown)
        detail = "; ".join(shown)
        if rest > 0:
            detail = f"{detail}; and {rest} more"
        noun = "line was" if len(refused) == 1 else "lines were"
        parts.append(f"{len(refused)} {noun} refused: {detail}")
    if not parts:
        return ""
    return ". ".join(parts) + "."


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
    List the patterns that decide how a comment is handled.

    Methods: GET
    GET: Renders the rule list, the add form and the test box.
    Requires: Admin authentication.
    """
    return _render_rules_page()


@admin.route("/comments/rules", methods=["POST"])
@admin_required
def add_comment_rule() -> Any:
    """Add every pattern in the submitted text, one rule per line.

    A pasted list is one submission, so a list of twenty words does not take
    twenty saves. A line that is refused or already stored is reported by
    count, and the remaining lines still land.
    """
    submitted = request.form.get("patterns") or request.form.get("pattern") or ""
    patterns = parse_rule_lines(submitted)
    if not patterns:
        flash("Add at least one pattern, one per line.", "error")
        return redirect(url_for("admin.comment_rules"))
    if len(patterns) > MAX_PATTERNS_PER_SUBMIT:
        flash(
            f"Add at most {MAX_PATTERNS_PER_SUBMIT} patterns at a time.",
            "error",
        )
        return redirect(url_for("admin.comment_rules"))

    try:
        action, note = validate_action_note(request.form)
    except RuleValidationError as error:
        flash(str(error), "error")
        return redirect(url_for("admin.comment_rules"))

    existing = set(db.session.execute(select(CommentRule.pattern)).scalars().all())
    added: list[str] = []
    duplicates = 0
    refused: list[str] = []
    for pattern in patterns:
        try:
            stored = compile_pattern(pattern).pattern
        except RuleValidationError as error:
            refused.append(f"{pattern} {error}")
            continue
        if stored in existing:
            duplicates += 1
            continue
        existing.add(stored)
        db.session.add(
            CommentRule(pattern=stored, action=action, note=note, enabled=True)
        )
        added.append(stored)

    if not added:
        flash(_skipped_note(duplicates, refused), "error")
        return redirect(url_for("admin.comment_rules"))

    try:
        db.session.flush()
        _audit(
            "comment.rule_add",
            None,
            f"{len(added)} rules, action {action}",
            target_type="comment_rule",
        )
    except (IntegrityError, OperationalError):
        db.session.rollback()
        flash("Database error occurred.", "error")
        return redirect(url_for("admin.comment_rules"))

    if not _commit("Comment rules added: count=%d" % len(added)):
        return redirect(url_for("admin.comment_rules"))

    noun = "rule" if len(added) == 1 else "rules"
    flash(f"Added {len(added)} {noun}.", "success")
    if duplicates or refused:
        flash(_skipped_note(duplicates, refused), "info")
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


@admin.route("/comments/rules/delete-bulk", methods=["POST"])
@admin_required
def delete_comment_rules() -> Any:
    """Delete the rules selected in the list."""
    selected = [
        int(value) for value in request.form.getlist("rule_ids") if str(value).isdigit()
    ]
    if not selected:
        flash("Select at least one rule.", "error")
        return redirect(url_for("admin.comment_rules"))

    rules = (
        db.session.execute(select(CommentRule).where(CommentRule.id.in_(selected)))
        .scalars()
        .all()
    )
    if not rules:
        flash("Those rules no longer exist.", "error")
        return redirect(url_for("admin.comment_rules"))

    for rule in rules:
        db.session.delete(rule)
    _audit(
        "comment.rule_delete",
        None,
        f"{len(rules)} rules",
        target_type="comment_rule",
    )
    noun = "rule" if len(rules) == 1 else "rules"
    if _commit("Comment rules deleted: count=%d" % len(rules)):
        flash(f"Deleted {len(rules)} {noun}.", "success")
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
