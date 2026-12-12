"""Comment moderation rules: validation, compilation and evaluation.

An administrator writes a regular expression and the action it takes. The
first enabled rule whose pattern matches the comment body decides what
happens to the submission, and the reason travels with the comment so the
queue can say why it is there.

Patterns run on the public submit path, so they are treated as untrusted even
though only an administrator can write one. The pattern length is capped, the
text is truncated before it is scanned, and a group that is repeated while it
already contains an unbounded repeat is refused: Python's re module has no
match timeout, so (a+)+ against a long body would otherwise be able to stall
a worker. The check guards against a typo rather than proving a pattern safe —
an alternation such as (a|aa)+ can still backtrack badly, which is why the
scanned text is bounded as well. Evaluation fails open: a rule that cannot be
read or compiled never costs a visitor their comment.

The rules match the comment body only. The author name and address are not
scanned, so a pattern cannot quietly hold every comment from a mail domain.
"""

from __future__ import annotations

import logging
import re

from dataclasses import dataclass
from typing import Any, Mapping, Optional

logger = logging.getLogger(__name__)

ACTION_HOLD = "hold"
ACTION_SPAM = "spam"
ACTION_BLOCK = "block"
ACTIONS: tuple[str, ...] = (ACTION_HOLD, ACTION_SPAM, ACTION_BLOCK)

ACTION_LABELS: dict[str, str] = {
    ACTION_HOLD: "Hold for review",
    ACTION_SPAM: "Mark as spam",
    ACTION_BLOCK: "Drop silently",
}

MAX_PATTERN_LENGTH = 200
MAX_NOTE_LENGTH = 200
MAX_SCAN_LENGTH = 4000


class RuleValidationError(ValueError):
    """The submitted rule was rejected."""


@dataclass(frozen=True)
class Verdict:
    action: Optional[str] = None
    reason: Optional[str] = None
    rule_id: Optional[int] = None

    @property
    def matched(self) -> bool:
        return self.action is not None

    @property
    def blocks(self) -> bool:
        return self.action == ACTION_BLOCK

    @property
    def is_spam(self) -> bool:
        return self.action == ACTION_SPAM


@dataclass(frozen=True)
class RuleTestResult:
    rule_id: int
    pattern: str
    action: str
    note: str
    enabled: bool
    matched: bool
    excerpt: Optional[str]


def _quantifier_at(pattern: str, index: int) -> bool:
    if index >= len(pattern):
        return False
    char = pattern[index]
    if char in "*+":
        return True
    if char == "{":
        end = pattern.find("}", index)
        if end != -1 and re.fullmatch(r"\d+,", pattern[index + 1 : end]):
            return True
    return False


def _has_unbounded_quantifier(body: str) -> bool:
    index = 0
    while index < len(body):
        char = body[index]
        if char == "\\":
            index += 2
            continue
        if char in "*+":
            return True
        if char == "{":
            end = body.find("}", index)
            if end != -1 and re.fullmatch(r"\d+,", body[index + 1 : end]):
                return True
        index += 1
    return False


def _repeats_a_repeated_group(pattern: str) -> bool:
    stack: list[int] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\":
            index += 2
            continue
        if char == "(":
            stack.append(index + 1)
        elif char == ")" and stack:
            body_start = stack.pop()
            if _quantifier_at(pattern, index + 1) and _has_unbounded_quantifier(
                pattern[body_start:index]
            ):
                return True
        index += 1
    return False


def compile_pattern(pattern: str) -> re.Pattern[str]:
    """Compile a rule pattern, or explain why it was refused.

    Raises RuleValidationError for an empty pattern, an oversized one, an
    invalid expression, or one that nests an unbounded repeat inside a
    repeated group.
    """
    text = (pattern or "").strip()
    if not text:
        raise RuleValidationError("A rule needs a pattern.")
    if len(text) > MAX_PATTERN_LENGTH:
        raise RuleValidationError(
            f"A pattern can be at most {MAX_PATTERN_LENGTH} characters."
        )
    if _repeats_a_repeated_group(text):
        raise RuleValidationError(
            "That pattern repeats a group that already repeats, which can take "
            "too long to match. Remove the quantifier inside the repeated group."
        )
    try:
        return re.compile(text, re.IGNORECASE)
    except re.error as error:
        raise RuleValidationError(f"That pattern is not valid: {error.msg}.") from error


def validate_rule_form(form: Mapping[str, Any]) -> tuple[str, str, str]:
    """Validate the rule form and return the stored pattern, action and note."""
    compiled = compile_pattern(form.get("pattern", ""))
    action = (form.get("action") or ACTION_HOLD).strip()
    if action not in ACTIONS:
        raise RuleValidationError("Choose one of the available actions.")
    note = (form.get("note") or "").strip()
    if len(note) > MAX_NOTE_LENGTH:
        raise RuleValidationError(
            f"A note can be at most {MAX_NOTE_LENGTH} characters."
        )
    return compiled.pattern, action, note


def _load_rules(only_enabled: bool) -> list[Any]:
    from sqlalchemy import select
    from sqlalchemy.exc import SQLAlchemyError

    from app.extensions import db
    from app.models import CommentRule

    query = select(CommentRule).order_by(CommentRule.id.asc())
    if only_enabled:
        query = query.where(CommentRule.enabled.is_(True))
    try:
        return list(db.session.execute(query).scalars().all())
    except SQLAlchemyError:
        logger.warning("Comment rules could not be read", exc_info=True)
        return []


def _reason_for(rule: Any) -> str:
    note = (rule.note or "").strip()
    if note:
        return note[:MAX_NOTE_LENGTH]
    return f"Matched the rule {rule.pattern}"


def evaluate_comment(content: str) -> Verdict:
    """Return the verdict the enabled rules give this comment body.

    The first matching rule wins, so the queue can name one reason rather than
    a pile of them. Nothing matching, an unreadable table or an unusable
    pattern all return an empty verdict, and the comment is handled by the
    spam heuristic as before.
    """
    body = (content or "")[:MAX_SCAN_LENGTH]
    if not body:
        return Verdict()

    for rule in _load_rules(only_enabled=True):
        try:
            compiled = compile_pattern(rule.pattern)
        except RuleValidationError:
            logger.warning("Skipping unusable comment rule %s", rule.id)
            continue
        if compiled.search(body) is None:
            continue
        return Verdict(
            action=rule.action,
            reason=_reason_for(rule),
            rule_id=rule.id,
        )
    return Verdict()


def test_rules(text: str) -> list[RuleTestResult]:
    """Report every rule against a sample body, for the rules page."""
    body = (text or "")[:MAX_SCAN_LENGTH]
    results: list[RuleTestResult] = []
    for rule in _load_rules(only_enabled=False):
        try:
            compiled = compile_pattern(rule.pattern)
        except RuleValidationError:
            results.append(
                RuleTestResult(
                    rule_id=rule.id,
                    pattern=rule.pattern,
                    action=rule.action,
                    note=rule.note or "",
                    enabled=rule.enabled,
                    matched=False,
                    excerpt=None,
                )
            )
            continue
        found = compiled.search(body) if body else None
        results.append(
            RuleTestResult(
                rule_id=rule.id,
                pattern=rule.pattern,
                action=rule.action,
                note=rule.note or "",
                enabled=rule.enabled,
                matched=found is not None,
                excerpt=found.group(0) if found is not None else None,
            )
        )
    return results
