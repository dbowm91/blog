"""Comment moderation rules: validation, compilation and evaluation.

An administrator writes a regular expression and the action it takes. The
first enabled rule whose pattern matches the comment body decides what
happens to the submission, and the reason travels with the comment so the
queue can say why it is there.

Patterns run on the public submit path, and Python's re module has no match
timeout. A pattern such as (a|aa)+ against a few hundred characters can
backtrack for minutes, and the thread running it cannot be interrupted, so a
rule would be able to wedge a worker and every visitor behind it. Matching
therefore happens in a separate interpreter, with the body written to its
standard input and its results read back as one JSON record per rule. The
caller kills that process at a wall clock deadline, measured at 18ms to start
and scan on this machine, and keeps whatever results arrived before the kill.
A rule can delay one submission by the deadline and nothing more.

A structural check refuses the textbook catastrophic shape when the pattern is
saved: a group that repeats while it already contains an unbounded repeat,
such as (a+)+. That keeps the obvious mistake out of the table and out of the
queue's explanations, but it is not what makes the path safe -- the deadline
is. Evaluation fails open: a guard that cannot start, a rule that cannot
compile, or a table that cannot be read all leave the comment to the existing
heuristic rather than costing a visitor their comment.

The rules match the comment body only. The author name and address are not
scanned, so a pattern cannot quietly hold every comment from a mail domain.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys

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
MAX_PATTERNS_PER_SUBMIT = 50
MAX_EXCERPT_LENGTH = 80

GUARD_TIMEOUT_SECONDS = 0.25
GUARD_SOFT_LIMIT_SECONDS = 0.15

_GUARD_PROGRAM = """
import json
import re
import sys
import time

payload = json.loads(sys.stdin.read())
body = payload["body"]
deadline = time.monotonic() + payload["soft_limit"]
stopped = False
for rule in payload["rules"]:
    if time.monotonic() > deadline:
        stopped = True
        break
    try:
        compiled = re.compile(rule["pattern"], re.IGNORECASE)
    except re.error:
        continue
    found = compiled.search(body)
    record = {
        "id": rule["id"],
        "matched": found is not None,
        "excerpt": found.group(0) if found is not None else None,
    }
    print(json.dumps(record), flush=True)
    if found is not None and payload["stop_at_first"]:
        break
print(json.dumps({"done": True, "stopped": stopped}), flush=True)
"""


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
    evaluated: bool = True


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
    repeated group. A pattern that passes can still be slow to match, which is
    why evaluation runs under a deadline.
    """
    text = (pattern or "").strip()
    if not text:
        raise RuleValidationError("A pattern needs some text.")
    if len(text) > MAX_PATTERN_LENGTH:
        raise RuleValidationError(
            f"A pattern can be at most {MAX_PATTERN_LENGTH} characters."
        )
    if _repeats_a_repeated_group(text):
        raise RuleValidationError(
            "repeats a group that already repeats, which can take too long to match"
        )
    try:
        return re.compile(text, re.IGNORECASE)
    except re.error as error:
        raise RuleValidationError(f"is not a valid expression: {error.msg}") from error


def validate_action_note(form: Mapping[str, Any]) -> tuple[str, str]:
    """Validate the action and the reason that accompany a submission."""
    action = (form.get("action") or ACTION_HOLD).strip()
    if action not in ACTIONS:
        raise RuleValidationError("Choose one of the available actions.")
    note = (form.get("note") or "").strip()
    if len(note) > MAX_NOTE_LENGTH:
        raise RuleValidationError(
            f"A reason can be at most {MAX_NOTE_LENGTH} characters."
        )
    return action, note


def parse_rule_lines(text: str) -> list[str]:
    """Return the patterns in the submitted text, one per line, without repeats."""
    seen: set[str] = set()
    patterns: list[str] = []
    for line in (text or "").splitlines():
        pattern = line.strip()
        if not pattern or pattern in seen:
            continue
        seen.add(pattern)
        patterns.append(pattern)
    return patterns


def scan_limit() -> int:
    """Return how many characters of a comment the rules may scan.

    The 4000-character baseline is a floor, not the whole comment: the submit
    path accepts up to COMMENT_MAX_LENGTH characters (5000 by default), and a
    rule that stopped at the floor could be evaded by padding a comment inside
    the allowed length. Following the configured maximum keeps every
    character a reader can submit in scope while still bounding the payload
    sent to the guard.
    """
    from app.config import COMMENT_MAX_LENGTH

    return max(MAX_SCAN_LENGTH, COMMENT_MAX_LENGTH)


def _clip_body(text: str) -> str:
    """Return the part of a body the rules are allowed to scan."""
    return (text or "")[: scan_limit()]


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


def _parse_guard_output(stdout: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("done"):
            continue
        if "id" in record:
            records.append(record)
    return records


def _run_guard(
    rules: list[Any],
    body: str,
    stop_at_first: bool,
) -> list[dict[str, Any]]:
    """Run the patterns in a child interpreter and return the records it sent.

    The child gets a soft limit so it stops cleanly between rules and reports
    what it skipped. The deadline here is the guarantee: it ends the process
    even when a single pattern is still backtracking, and the records already
    written stay usable.
    """
    if not rules or not sys.executable:
        return []
    payload = json.dumps(
        {
            "body": body,
            "stop_at_first": stop_at_first,
            "soft_limit": GUARD_SOFT_LIMIT_SECONDS,
            "rules": [{"id": rule.id, "pattern": rule.pattern} for rule in rules],
        }
    )
    try:
        completed = subprocess.run(
            [sys.executable, "-I", "-S", "-c", _GUARD_PROGRAM],
            input=payload,
            capture_output=True,
            text=True,
            timeout=GUARD_TIMEOUT_SECONDS,
            check=False,
        )
        stdout = completed.stdout or ""
    except subprocess.TimeoutExpired as expired:
        logger.warning(
            "Comment rules were stopped after %.2f seconds", GUARD_TIMEOUT_SECONDS
        )
        stdout = expired.output or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
    except OSError:
        logger.warning("The comment rule guard could not start", exc_info=True)
        return []
    return _parse_guard_output(stdout)


def evaluate_comment(content: str) -> Verdict:
    """Return the verdict the enabled rules give this comment body.

    The first matching rule wins, so the queue can name one reason rather than
    a pile of them. Nothing matching, an unreadable table, a guard that cannot
    start or a pattern still running at the deadline all return an empty
    verdict, and the comment is handled by the spam heuristic as before.
    """
    body = _clip_body(content)
    if not body:
        return Verdict()

    rules = _load_rules(only_enabled=True)
    if not rules:
        return Verdict()

    records = _run_guard(rules, body, stop_at_first=True)
    match = next((record for record in records if record.get("matched")), None)
    if match is None:
        return Verdict()

    rule = next((item for item in rules if item.id == match["id"]), None)
    if rule is None:
        return Verdict()
    return Verdict(action=rule.action, reason=_reason_for(rule), rule_id=rule.id)


def test_rules(text: str) -> list[RuleTestResult]:
    """Report every rule against a sample body, for the rules page.

    A rule the guard never reached is reported as not evaluated, so the page
    can say it was stopped rather than claim the pattern did not match.
    """
    body = _clip_body(text)
    rules = _load_rules(only_enabled=False)
    if not rules:
        return []

    records = _run_guard(rules, body, stop_at_first=False) if body else []
    by_id = {record["id"]: record for record in records}
    results: list[RuleTestResult] = []
    for rule in rules:
        record = by_id.get(rule.id)
        excerpt = None
        if record is not None and record.get("excerpt"):
            excerpt = str(record["excerpt"])[:MAX_EXCERPT_LENGTH]
        results.append(
            RuleTestResult(
                rule_id=rule.id,
                pattern=rule.pattern,
                action=rule.action,
                note=rule.note or "",
                enabled=rule.enabled,
                matched=bool(record is not None and record.get("matched")),
                excerpt=excerpt,
                evaluated=record is not None,
            )
        )
    return results
