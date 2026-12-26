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
    scan_limit,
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
    spam = (
        request.form.get("spam")
        or request.args.get("spam")
        or ("no" if approved == "no" else "all")
    )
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


def _first_unapproved_ancestor(
    comment: Comment, also_approving: set[int] | None = None
) -> Comment | None:
    """Return the first comment above this one that is not approved.

    A reply is public only while every comment above it is approved. The walk
    is cycle-safe like Comment.depth, and ``also_approving`` lets a bulk
    approval count selected ancestors as approved before the rows are written.
    """
    approving = also_approving or set()
    seen = {comment.id}
    node = cast(Comment | None, comment.parent)
    steps = 0
    while node is not None and node.id not in seen and steps < 32:
        if not node.approved and node.id not in approving:
            return node
        seen.add(node.id)
        node = cast(Comment | None, node.parent)
        steps += 1
    return None


def _count_approved_descendants(comment: Comment) -> int:
    """Count approved replies that a reject or spam would hide."""
    seen = {comment.id}
    stack = list(comment.replies)
    count = 0
    while stack:
        node = stack.pop()
        if node.id in seen:
            continue
        seen.add(node.id)
        if node.approved:
            count += 1
        stack.extend(node.replies)
    return count


def _subtree_ids(comment: Comment) -> set[int]:
    """Return this comment and every reply beneath it, without repeats."""
    seen: set[int] = set()
    stack = [comment]
    while stack:
        node = stack.pop()
        if node.id in seen:
            continue
        seen.add(node.id)
        stack.extend(node.replies)
    return seen


def _parse_selected_ids(values: list[str]) -> list[int]:
    """Parse submitted row ids, skipping values that are not integers."""
    selected: list[int] = []
    for value in values:
        try:
            selected.append(int(value))
        except (TypeError, ValueError):
            continue
    return selected


def _listed_ids(values: list[int] | set[int], limit: int = 15) -> str:
    """Format a bounded list of row ids for an audit detail string."""
    ordered = sorted(values)
    shown = ", ".join(f"#{value}" for value in ordered[:limit])
    rest = len(ordered) - limit
    if rest > 0:
        return f"{shown}, +{rest} more"
    return shown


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
    spam_filter = request.args.get("spam") or ("no" if approved_filter == "no" else "all")
    page = request.args.get("page", 1, type=int)

    query = (
        select(Comment)
        .options(
            joinedload(cast(QueryableAttribute[Any], Comment.post)),
            joinedload(cast(QueryableAttribute[Any], Comment.parent)),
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

    ancestor_blockers: dict[int, Comment] = {}
    hidden_reply_counts: dict[int, int] = {}
    for comment in comments:
        blocker = _first_unapproved_ancestor(comment)
        if blocker is not None:
            ancestor_blockers[comment.id] = blocker
        hidden_reply_counts[comment.id] = _count_approved_descendants(comment)

    counts = {
        "pending": db.session.execute(
            select(func.count())
            .select_from(Comment)
            .where(Comment.approved.is_(False), Comment.is_spam.is_(False))
        ).scalar_one(),
        "spam": db.session.execute(
            select(func.count()).select_from(Comment).where(Comment.is_spam.is_(True))
        ).scalar_one(),
        "rules": db.session.execute(select(func.count()).select_from(CommentRule)).scalar_one(),
    }

    return render_template(
        "admin/comments.html",
        comments=comments,
        pagination=pagination,
        approved_filter=approved_filter,
        spam_filter=spam_filter,
        counts=counts,
        ancestor_blockers=ancestor_blockers,
        hidden_reply_counts=hidden_reply_counts,
    )


@admin.route("/comments/<int:comment_id>/approve", methods=["POST"])
@admin_required
def approve_comment(comment_id: int) -> Any:
    """Approve a comment. Also clears spam flag if present."""
    comment = db.session.get(Comment, comment_id)
    if not comment:
        abort(404)
    blocker = _first_unapproved_ancestor(comment)
    if blocker is not None:
        flash(
            f"Approve {blocker.author_name}'s comment first; this reply stays hidden "
            "until every comment above it is approved.",
            "error",
        )
        return _back_to_list()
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

    selected = _parse_selected_ids(request.form.getlist("comment_ids"))
    if not selected:
        flash("Select at least one comment.", "error")
        return _back_to_list()

    comments = db.session.execute(select(Comment).where(Comment.id.in_(selected))).scalars().all()
    if not comments:
        flash("Those comments no longer exist.", "error")
        return _back_to_list()

    blocked_replies = 0
    affected_ids: set[int] = set()

    if action == "approve":
        approving = {comment.id for comment in comments}
        accepted: list[Comment] = []
        for comment in comments:
            if _first_unapproved_ancestor(comment, approving) is not None:
                continue
            comment.approved = True
            comment.is_spam = False
            accepted.append(comment)
        blocked_replies = len(comments) - len(accepted)
        if not accepted:
            noun = "reply" if blocked_replies == 1 else "replies"
            flash(
                f"Approve the parent comments first; the {blocked_replies} selected "
                f"{noun} would stay hidden.",
                "error",
            )
            return _back_to_list()
        affected_ids = {comment.id for comment in accepted}
    elif action == "reject":
        for comment in comments:
            comment.approved = False
            affected_ids.add(comment.id)
    elif action == "spam":
        for comment in comments:
            comment.approved = False
            comment.is_spam = True
            if not comment.moderation_reason:
                comment.moderation_reason = "Marked as spam by a moderator"
            affected_ids.add(comment.id)
    else:
        existing_ids = {comment.id for comment in comments}
        for comment in comments:
            affected_ids |= _subtree_ids(comment)
        for comment in comments:
            if comment.parent_id is not None and comment.parent_id in existing_ids:
                continue
            db.session.delete(comment)

    affected_count = len(affected_ids)
    noun = "comment" if affected_count == 1 else "comments"
    detail = f"{affected_count} {noun} {BULK_ACTIONS[action]} ({_listed_ids(affected_ids)})"
    if blocked_replies:
        noun = "reply" if blocked_replies == 1 else "replies"
        verb = "needs" if blocked_replies == 1 else "need"
        detail += f"; {blocked_replies} {noun} {verb} an approved parent"
    _audit(
        f"comment.bulk_{action}",
        None,
        detail,
    )
    if not _commit("Bulk comment action: action=%s count=%d" % (action, affected_count)):
        return _back_to_list()

    noun = "comment" if affected_count == 1 else "comments"
    message = f"{affected_count} {noun} {BULK_ACTIONS[action]}."
    if blocked_replies:
        noun = "reply" if blocked_replies == 1 else "replies"
        verb = "needs" if blocked_replies == 1 else "need"
        message += f" {blocked_replies} {noun} {verb} an approved parent first."
    flash(message, "info" if blocked_replies else "success")
    return _back_to_list()


def _render_rules_page(test_text: str = "", test_results: Any = None) -> Any:
    rules = db.session.execute(select(CommentRule).order_by(CommentRule.id.asc())).scalars().all()
    return render_template(
        "admin/comment_rules.html",
        rules=rules,
        actions=ACTIONS,
        action_labels=ACTION_LABELS,
        test_text=test_text,
        test_results=test_results,
        test_max_length=scan_limit(),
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
    added: list[CommentRule] = []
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
        rule = CommentRule(pattern=stored, action=action, note=note, enabled=True)
        db.session.add(rule)
        added.append(rule)

    if not added:
        flash(_skipped_note(duplicates, refused), "error")
        return redirect(url_for("admin.comment_rules"))

    try:
        db.session.flush()
        _audit(
            "comment.rule_add",
            None,
            f"{len(added)} rules, action {action} ({_listed_ids([rule.id for rule in added])})",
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
    selected = _parse_selected_ids(request.form.getlist("rule_ids"))
    if not selected:
        flash("Select at least one rule.", "error")
        return redirect(url_for("admin.comment_rules"))

    rules = (
        db.session.execute(select(CommentRule).where(CommentRule.id.in_(selected))).scalars().all()
    )
    if not rules:
        flash("Those rules no longer exist.", "error")
        return redirect(url_for("admin.comment_rules"))

    rule_ids = [rule.id for rule in rules]
    for rule in rules:
        db.session.delete(rule)
    _audit(
        "comment.rule_delete",
        None,
        f"{len(rules)} rules deleted ({_listed_ids(rule_ids)})",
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
