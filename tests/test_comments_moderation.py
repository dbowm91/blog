"""Moderation rules, and the admin actions that run the queue."""

import time

import pytest

from app.models import AdminAuditLog, Comment, CommentRule
from app.services.comment_moderation import (
    ACTION_BLOCK,
    ACTION_HOLD,
    ACTION_SPAM,
    RuleValidationError,
    compile_pattern,
    parse_rule_lines,
    scan_limit,
)


def _rule(db, pattern, action=ACTION_HOLD, note="", enabled=True):
    rule = CommentRule(pattern=pattern, action=action, note=note, enabled=enabled)
    db.session.add(rule)
    db.session.commit()
    return rule


def _comment(db, post, content="An ordinary comment", approved=False, is_spam=False, parent_id=None):
    comment = Comment(
        post_id=post.id,
        parent_id=parent_id,
        author_name="Reader",
        author_email="reader@example.com",
        content=content,
        approved=approved,
        is_spam=is_spam,
    )
    db.session.add(comment)
    db.session.commit()
    return comment


def _submit(client, post, content, email="reader@example.com"):
    return client.post(
        f"/post/{post.slug}/comment",
        data={"author_name": "Reader", "author_email": email, "content": content},
        follow_redirects=True,
    )


def test_a_pattern_is_case_insensitive():
    assert compile_pattern("BadWord").search("a badword here") is not None


def test_an_empty_pattern_is_refused():
    with pytest.raises(RuleValidationError):
        compile_pattern("   ")


def test_an_invalid_pattern_is_refused():
    with pytest.raises(RuleValidationError) as error:
        compile_pattern("(")
    assert "not a valid expression" in str(error.value)


def test_an_oversized_pattern_is_refused():
    with pytest.raises(RuleValidationError):
        compile_pattern("a" * 201)


def test_a_repeated_repeated_group_is_refused():
    with pytest.raises(RuleValidationError) as error:
        compile_pattern("(a+)+$")
    assert "too long to match" in str(error.value)


def test_a_bounded_repeat_inside_a_group_is_allowed():
    assert compile_pattern(r"(\d{3})+").search("123456") is not None


def test_a_rule_holds_a_comment_with_its_reason(client, db, sample_post):
    _rule(db, "casino", ACTION_HOLD, "Gambling link")
    _submit(client, sample_post, "Try this casino tonight")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.approved is False
    assert comment.is_spam is False
    assert comment.moderation_reason == "Gambling link"


def test_a_rule_marks_a_comment_as_spam(client, db, sample_post):
    _rule(db, "casino", ACTION_SPAM, "Gambling link")
    _submit(client, sample_post, "Try this casino tonight")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.approved is False
    assert comment.is_spam is True
    assert comment.moderation_reason == "Gambling link"


def test_a_rule_drops_a_comment_without_storing_it(client, db, sample_post):
    _rule(db, "casino", ACTION_BLOCK, "Gambling link")
    response = _submit(client, sample_post, "Try this casino tonight")
    assert response.status_code == 200
    assert b"Comment submitted" in response.data
    assert db.session.execute(db.select(Comment)).scalar_one_or_none() is None


def test_a_disabled_rule_is_ignored(client, db, sample_post):
    _rule(db, "casino", ACTION_HOLD, "Gambling link", enabled=False)
    _submit(client, sample_post, "Try this casino tonight")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.moderation_reason is None


def test_the_first_matching_rule_supplies_the_reason(client, db, sample_post):
    _rule(db, "casino", ACTION_HOLD, "First")
    _rule(db, "casino|poker", ACTION_SPAM, "Second")
    _submit(client, sample_post, "Try this casino tonight")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.moderation_reason == "First"
    assert comment.is_spam is False


def test_a_rule_without_a_note_reports_its_pattern(client, db, sample_post):
    _rule(db, "casino", ACTION_HOLD)
    _submit(client, sample_post, "Try this casino tonight")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.moderation_reason == "Matched the rule casino"


def test_a_rule_that_cannot_compile_does_not_stop_the_comment(client, db, sample_post):
    _rule(db, "(", ACTION_HOLD, "Broken")
    _submit(client, sample_post, "An ordinary comment")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.approved is False
    assert comment.moderation_reason is None


def test_a_rule_matches_the_body_and_not_the_address(client, db, sample_post):
    _rule(db, r"example\.com", ACTION_HOLD, "Address")
    _submit(client, sample_post, "An ordinary comment", email="reader@example.com")
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.moderation_reason is None


def test_a_rule_scans_the_whole_allowed_comment_length(client, db, sample_post):
    _rule(db, "casino", ACTION_SPAM, "Gambling")
    content = "word " * 800 + "casino"
    assert 4000 < len(content) <= scan_limit()
    _submit(client, sample_post, content)
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.is_spam is True
    assert comment.moderation_reason == "Gambling"


def test_the_rules_test_box_takes_the_full_scan_length(authenticated_client):
    response = authenticated_client.get("/admin/comments/rules")
    assert f'maxlength="{scan_limit()}"'.encode() in response.data


def test_the_heuristic_reason_is_recorded_when_a_comment_is_flagged(client, db, sample_post):
    content = "HTTPS://SPAM.EXAMPLE " * 6 + "!!!!!!!"
    _submit(client, sample_post, content)
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.is_spam is True
    assert comment.moderation_reason.startswith("Spam heuristic scored")


def test_the_admin_nav_links_to_the_queue(authenticated_client):
    response = authenticated_client.get("/admin/")
    assert response.status_code == 200
    assert b'href="/admin/comments"' in response.data


def test_the_rules_page_is_admin_only(client):
    response = client.get("/admin/comments/rules")
    assert response.status_code == 302


def test_a_rule_can_be_added(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={"pattern": "casino", "action": ACTION_SPAM, "note": "Gambling"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    rule = db.session.execute(db.select(CommentRule)).scalar_one()
    assert rule.pattern == "casino"
    assert rule.action == ACTION_SPAM
    assert rule.note == "Gambling"
    assert rule.enabled is True


def test_an_invalid_rule_is_refused(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={"pattern": "(", "action": ACTION_HOLD},
        follow_redirects=True,
    )
    assert b"not a valid expression" in response.data
    assert db.session.execute(db.select(CommentRule)).scalar_one_or_none() is None


def test_a_duplicate_rule_is_refused(authenticated_client, db):
    _rule(db, "casino")
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={"pattern": "casino", "action": ACTION_HOLD},
        follow_redirects=True,
    )
    assert b"already had a rule" in response.data
    assert len(db.session.execute(db.select(CommentRule)).scalars().all()) == 1


def test_a_rule_can_be_disabled_and_enabled(authenticated_client, db):
    rule = _rule(db, "casino")
    authenticated_client.post(f"/admin/comments/rules/{rule.id}/toggle", follow_redirects=True)
    db.session.expire_all()
    assert db.session.get(CommentRule, rule.id).enabled is False
    authenticated_client.post(f"/admin/comments/rules/{rule.id}/toggle", follow_redirects=True)
    db.session.expire_all()
    assert db.session.get(CommentRule, rule.id).enabled is True


def test_a_rule_can_be_deleted(authenticated_client, db):
    rule = _rule(db, "casino")
    authenticated_client.post(f"/admin/comments/rules/{rule.id}/delete", follow_redirects=True)
    assert db.session.get(CommentRule, rule.id) is None


def test_the_test_box_reports_a_match(authenticated_client, db):
    _rule(db, "casino", note="Gambling")
    response = authenticated_client.post(
        "/admin/comments/rules/test",
        data={"test_text": "a casino link"},
    )
    assert response.status_code == 200
    assert b"Matched" in response.data
    assert b"Gambling" in response.data


def test_approving_a_reply_waits_for_its_parent(authenticated_client, db, sample_post):
    parent = _comment(db, sample_post, content="parent text")
    child = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    refused = authenticated_client.post(
        f"/admin/comments/{child.id}/approve", follow_redirects=True
    )
    assert b"this reply stays hidden" in refused.data
    db.session.expire_all()
    assert db.session.get(Comment, child.id).approved is False

    authenticated_client.post(
        f"/admin/comments/{parent.id}/approve", follow_redirects=True
    )
    accepted = authenticated_client.post(
        f"/admin/comments/{child.id}/approve", follow_redirects=True
    )
    assert b"Comment approved" in accepted.data
    db.session.expire_all()
    assert db.session.get(Comment, child.id).approved is True


def test_bulk_approve_takes_a_parent_and_reply_together(authenticated_client, db, sample_post):
    parent = _comment(db, sample_post, content="parent text")
    child = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "approve", "comment_ids": [str(parent.id), str(child.id)]},
        follow_redirects=True,
    )
    assert b"2 comments approved" in response.data
    db.session.expire_all()
    assert db.session.get(Comment, parent.id).approved is True
    assert db.session.get(Comment, child.id).approved is True


def test_bulk_approve_skips_replies_whose_parent_is_pending(
    authenticated_client, db, sample_post
):
    parent = _comment(db, sample_post, content="parent text")
    child = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    standalone = _comment(db, sample_post, content="standalone")
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "approve", "comment_ids": [str(child.id), str(standalone.id)]},
        follow_redirects=True,
    )
    assert b"1 comment approved" in response.data
    assert b"1 reply needs an approved parent first" in response.data
    db.session.expire_all()
    assert db.session.get(Comment, standalone.id).approved is True
    assert db.session.get(Comment, child.id).approved is False
    assert db.session.get(Comment, parent.id).approved is False


def test_bulk_approve_refuses_when_every_selected_reply_is_hidden(
    authenticated_client, db, sample_post
):
    parent = _comment(db, sample_post, content="parent text")
    child = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "approve", "comment_ids": [str(child.id)]},
        follow_redirects=True,
    )
    assert b"Approve the parent comments first" in response.data
    db.session.expire_all()
    assert db.session.get(Comment, child.id).approved is False


def test_the_queue_marks_replies_hidden_while_an_ancestor_is_pending(
    authenticated_client, db, sample_post
):
    parent = _comment(db, sample_post, content="parent text")
    child = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    response = authenticated_client.get("/admin/comments?approved=all&spam=all")
    html = response.data.decode()
    assert "hidden until Reader" in html
    assert ">Hidden</span>" in html
    assert f"/admin/comments/{child.id}/approve" not in html


def test_the_queue_warns_before_hiding_replies(authenticated_client, db, sample_post):
    parent = _comment(db, sample_post, content="parent text", approved=True)
    _comment(db, sample_post, content="first reply", approved=True, parent_id=parent.id)
    _comment(db, sample_post, content="second reply", approved=True, parent_id=parent.id)
    response = authenticated_client.get("/admin/comments?approved=yes&spam=all")
    html = response.data.decode()
    assert "2 approved replies beneath it will be hidden until this comment is approved again." in html
    assert "Replies under rejected comments will be hidden" in html
    assert "Replies under them will be hidden" in html


def test_a_single_moderation_action_keeps_the_list_filters(
    authenticated_client, db, sample_post
):
    comment = _comment(db, sample_post, content="approved row", approved=True)
    page = authenticated_client.get(
        "/admin/comments?approved=yes&spam=all"
    ).data.decode()
    start = page.index(f'action="/admin/comments/{comment.id}/reject"')
    form = page[start : page.index("</form>", start)]
    assert 'name="approved" value="yes"' in form
    assert 'name="spam" value="all"' in form
    assert 'name="page" value="1"' in form

    response = authenticated_client.post(
        f"/admin/comments/{comment.id}/reject",
        data={"approved": "yes", "spam": "all", "page": "2"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/admin/comments?approved=yes&spam=all&page=2"
    )


def test_a_comment_can_be_rejected(authenticated_client, db, sample_post):
    comment = _comment(db, sample_post, approved=True)
    response = authenticated_client.post(
        f"/admin/comments/{comment.id}/reject", follow_redirects=True
    )
    assert b"Comment rejected" in response.data
    db.session.expire_all()
    assert db.session.get(Comment, comment.id).approved is False


def test_a_comment_can_be_marked_as_spam(authenticated_client, db, sample_post):
    comment = _comment(db, sample_post)
    response = authenticated_client.post(
        f"/admin/comments/{comment.id}/spam", follow_redirects=True
    )
    assert b"Comment marked as spam" in response.data
    db.session.expire_all()
    stored = db.session.get(Comment, comment.id)
    assert stored.approved is False
    assert stored.is_spam is True
    assert stored.moderation_reason == "Marked as spam by a moderator"


def test_deleting_a_parent_deletes_its_replies(authenticated_client, db, sample_post):
    parent = _comment(db, sample_post, content="parent text", approved=True)
    reply = _comment(db, sample_post, content="reply text", parent_id=parent.id, approved=True)
    authenticated_client.post(f"/admin/comments/{parent.id}/delete", follow_redirects=True)
    assert db.session.get(Comment, parent.id) is None
    assert db.session.get(Comment, reply.id) is None


def test_bulk_approve_approves_every_selected_comment(authenticated_client, db, sample_post):
    first = _comment(db, sample_post, content="first")
    second = _comment(db, sample_post, content="second")
    untouched = _comment(db, sample_post, content="untouched")
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "approve", "comment_ids": [str(first.id), str(second.id)]},
        follow_redirects=True,
    )
    assert b"2 comments approved" in response.data
    db.session.expire_all()
    assert db.session.get(Comment, first.id).approved is True
    assert db.session.get(Comment, second.id).approved is True
    assert db.session.get(Comment, untouched.id).approved is False


def test_bulk_delete_removes_a_parent_and_its_reply(authenticated_client, db, sample_post):
    parent = _comment(db, sample_post, content="parent text")
    reply = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "delete", "comment_ids": [str(parent.id), str(reply.id)]},
        follow_redirects=True,
    )
    assert db.session.get(Comment, parent.id) is None
    assert db.session.get(Comment, reply.id) is None


def test_bulk_delete_counts_replies_removed_with_a_parent(
    authenticated_client, db, sample_post
):
    root = _comment(db, sample_post, content="root text")
    middle = _comment(db, sample_post, content="middle text", parent_id=root.id)
    leaf = _comment(db, sample_post, content="leaf text", parent_id=middle.id)
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "delete", "comment_ids": [str(root.id)]},
        follow_redirects=True,
    )
    assert b"3 comments deleted." in response.data
    assert db.session.get(Comment, root.id) is None
    assert db.session.get(Comment, middle.id) is None
    assert db.session.get(Comment, leaf.id) is None
    entry = db.session.execute(
        db.select(AdminAuditLog).where(AdminAuditLog.action == "comment.bulk_delete")
    ).scalar_one()
    for comment_id in (root.id, middle.id, leaf.id):
        assert f"#{comment_id}" in entry.details


def test_bulk_approval_audit_names_the_comments_it_approved(
    authenticated_client, db, sample_post
):
    first = _comment(db, sample_post, content="first")
    second = _comment(db, sample_post, content="second")
    authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "approve", "comment_ids": [str(first.id), str(second.id)]},
        follow_redirects=True,
    )
    entry = db.session.execute(
        db.select(AdminAuditLog).where(AdminAuditLog.action == "comment.bulk_approve")
    ).scalar_one()
    assert f"#{first.id}" in entry.details
    assert f"#{second.id}" in entry.details


def test_a_rule_batch_audit_names_the_new_rules(authenticated_client, db):
    authenticated_client.post(
        "/admin/comments/rules",
        data={"patterns": "casino\npoker", "action": ACTION_HOLD},
        follow_redirects=True,
    )
    rules = db.session.execute(db.select(CommentRule).order_by(CommentRule.id)).scalars().all()
    entry = db.session.execute(
        db.select(AdminAuditLog).where(AdminAuditLog.action == "comment.rule_add")
    ).scalar_one()
    assert len(rules) == 2
    for rule in rules:
        assert f"#{rule.id}" in entry.details


def test_bulk_without_a_selection_explains(authenticated_client):
    response = authenticated_client.post(
        "/admin/comments/bulk", data={"action": "approve"}, follow_redirects=True
    )
    assert b"Select at least one comment" in response.data


def test_bulk_refuses_an_unknown_action(authenticated_client, db, sample_post):
    comment = _comment(db, sample_post)
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "publish", "comment_ids": [str(comment.id)]},
        follow_redirects=True,
    )
    assert b"Choose one of the available actions" in response.data


def test_bulk_comment_action_skips_a_unicode_digit_id(authenticated_client, db, sample_post):
    comment = _comment(db, sample_post, content="valid selection")
    comment_id = comment.id
    response = authenticated_client.post(
        "/admin/comments/bulk",
        data={"action": "approve", "comment_ids": ["\u00b2", str(comment_id)]},
    )
    assert response.status_code == 302
    db.session.expire_all()
    assert db.session.get(Comment, comment_id).approved is True


def test_moderation_is_written_to_the_audit_log(authenticated_client, db, sample_post):
    comment = _comment(db, sample_post)
    authenticated_client.post(f"/admin/comments/{comment.id}/approve", follow_redirects=True)
    entry = db.session.execute(
        db.select(AdminAuditLog).where(AdminAuditLog.action == "comment.approve")
    ).scalar_one_or_none()
    assert entry is not None
    assert entry.target_id == comment.id
    assert entry.target_type == "comment"


def test_the_queue_shows_the_reason_and_the_parent(authenticated_client, db, sample_post):
    parent = _comment(db, sample_post, content="parent text")
    reply = _comment(db, sample_post, content="reply text", parent_id=parent.id)
    reply.moderation_reason = "Gambling link"
    db.session.commit()
    response = authenticated_client.get("/admin/comments?approved=all&spam=all")
    assert response.status_code == 200
    assert b"Gambling link" in response.data
    assert b"In reply to Reader" in response.data

def test_several_patterns_are_added_from_one_paste(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={
            "patterns": "casino\npayday loan\n\nviagra|cialis\ncasino\n",
            "action": ACTION_SPAM,
            "note": "Pasted list",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    rules = db.session.execute(db.select(CommentRule).order_by(CommentRule.id)).scalars().all()
    assert [rule.pattern for rule in rules] == ["casino", "payday loan", "viagra|cialis"]
    assert all(rule.action == ACTION_SPAM for rule in rules)
    assert all(rule.note == "Pasted list" for rule in rules)
    assert b"Added 3 rules" in response.data


def test_a_refused_line_does_not_stop_the_rest_of_the_paste(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={"patterns": "casino\n(a+)+\npoker", "action": ACTION_HOLD},
        follow_redirects=True,
    )
    assert response.status_code == 200
    patterns = db.session.execute(db.select(CommentRule.pattern)).scalars().all()
    assert sorted(patterns) == ["casino", "poker"]
    assert b"1 line was refused" in response.data


def test_a_paste_of_only_refused_lines_adds_nothing(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={"patterns": "(a+)+\n(\n", "action": ACTION_HOLD},
        follow_redirects=True,
    )
    assert b"2 lines were refused" in response.data
    assert db.session.execute(db.select(CommentRule)).scalar_one_or_none() is None


def test_a_paste_beyond_the_line_limit_is_refused(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/comments/rules",
        data={"patterns": "\n".join(f"word{index}" for index in range(51)), "action": ACTION_HOLD},
        follow_redirects=True,
    )
    assert b"at most 50 patterns" in response.data
    assert db.session.execute(db.select(CommentRule)).scalar_one_or_none() is None


def test_the_patterns_are_split_and_deduplicated():
    assert parse_rule_lines("  casino  \n\npoker\ncasino\n") == ["casino", "poker"]


def test_the_rules_page_takes_one_pattern_per_line(authenticated_client):
    response = authenticated_client.get("/admin/comments/rules")
    assert response.status_code == 200
    assert b'name="patterns"' in response.data
    assert b"one per line" in response.data


def test_selected_rules_are_deleted_together(authenticated_client, db):
    keep = _rule(db, "casino")
    first = _rule(db, "poker")
    second = _rule(db, "payday loan")
    response = authenticated_client.post(
        "/admin/comments/rules/delete-bulk",
        data={"rule_ids": [str(first.id), str(second.id)]},
        follow_redirects=True,
    )
    assert b"Deleted 2 rules" in response.data
    assert db.session.get(CommentRule, keep.id) is not None
    assert db.session.get(CommentRule, first.id) is None
    assert db.session.get(CommentRule, second.id) is None
    entry = db.session.execute(
        db.select(AdminAuditLog).where(AdminAuditLog.action == "comment.rule_delete")
    ).scalar_one()
    assert f"#{first.id}" in entry.details
    assert f"#{second.id}" in entry.details


def test_bulk_rule_delete_skips_a_unicode_digit_id(authenticated_client, db):
    rule = _rule(db, "casino")
    rule_id = rule.id
    response = authenticated_client.post(
        "/admin/comments/rules/delete-bulk",
        data={"rule_ids": ["\u00b2", str(rule_id)]},
    )
    assert response.status_code == 302
    db.session.expire_all()
    assert db.session.get(CommentRule, rule_id) is None


def test_bulk_rule_delete_without_a_selection_explains(authenticated_client):
    response = authenticated_client.post(
        "/admin/comments/rules/delete-bulk", data={}, follow_redirects=True
    )
    assert b"Select at least one rule" in response.data


def test_a_catastrophic_pattern_cannot_stall_the_submit_path(client, db, sample_post):
    _rule(db, "(a|aa)+$", ACTION_HOLD, "Slow")
    started = time.monotonic()
    response = _submit(client, sample_post, "a" * 60 + "!")
    elapsed = time.monotonic() - started
    assert response.status_code == 200
    assert elapsed < 2.0
    comment = db.session.execute(db.select(Comment)).scalar_one()
    assert comment.moderation_reason is None


def test_the_test_box_says_when_it_could_not_reach_a_rule(authenticated_client, db):
    _rule(db, "(a|aa)+$", ACTION_HOLD, "Slow")
    _rule(db, "casino", ACTION_SPAM, "Gambling")
    response = authenticated_client.post(
        "/admin/comments/rules/test",
        data={"test_text": "a" * 60 + "!"},
    )
    assert response.status_code == 200
    assert b"Stopped" in response.data

