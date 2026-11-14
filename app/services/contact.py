"""The contact form: what it accepts, what it keeps and who it tells.

The contact page is a page like any other, but the form on it is not. It
accepts a message from a reader, keeps it, and tells the author that it
arrived.

The order matters: the message is **stored before it is notified**. A mail
server that is down, misconfigured or missing must not swallow a message the
reader took the trouble to write. The table is the inbox; the email is the
notification, and a notification that fails is a problem to look at rather
than a reason to lose the message.

The author's own details — the address, where they are, how quickly they
answer — live here rather than in a template, so the template draws them and
the service owns them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.extensions import db
from app.models import ContactMessage
from app.utils import is_valid_email

logger = logging.getLogger(__name__)

# The maximum length of each field. A contact form that accepts a megabyte of
# message is a place to put something other than a message.
NAME_MAX_LENGTH = 120
EMAIL_MAX_LENGTH = 320
TOPIC_MAX_LENGTH = 80
MESSAGE_MAX_LENGTH = 8000

# The topics the form offers. They are the kinds of thing a reader of a
# systems engineer's portfolio actually writes about.
CONTACT_TOPICS: tuple[str, ...] = (
    "Collaboration on a project",
    "Consulting / review",
    "Security research collaboration",
    "Speaking or writing",
    "Something else",
)

# The default topic when a client sends one the form does not offer.
DEFAULT_TOPIC = "Something else"


@dataclass(frozen=True, slots=True)
class ContactDetails:
    """The author's own facts, as the contact page states them."""

    name: str
    role: str
    email: str
    location: str
    status: str
    response: str
    timezone: str


CONTACT_DETAILS = ContactDetails(
    name="David Bowman",
    role="Rust systems engineer — networks, security, AI agent tooling",
    email="dbowm91@users.noreply.github.com",
    location="Remote — building from wherever the network is good",
    status="Open to collaboration on security tooling, Rust infrastructure, and MCP agent tooling",
    response="Usually within a few days",
    timezone="Flexible",
)


@dataclass(frozen=True, slots=True)
class ContactSubmission:
    """One message, parsed and checked."""

    name: str
    email: str
    topic: str
    message: str


def parse_contact_form(form: Any) -> tuple[ContactSubmission | None, list[str]]:
    """Read a contact form submission.

    Returns the submission and the reasons it was refused. An empty list of
    reasons means the submission was accepted.

    The "I am a human" box has to be ticked. It costs the reader one click
    and it is the only thing between a public form and a mail queue full of
    spam — a checkbox is not proof, but it is enough to stop the naive.
    """
    errors: list[str] = []

    name = (form.get("name") or "").strip()
    email = (form.get("email") or "").strip().lower()
    topic = (form.get("topic") or "").strip()
    message = (form.get("message") or "").strip()

    if not name:
        errors.append("Please say who you are.")
    elif len(name) > NAME_MAX_LENGTH:
        errors.append("That name is too long.")

    if not email:
        errors.append("Please give an address to reply to.")
    elif not is_valid_email(email):
        errors.append("That address does not look like an email address.")
    elif len(email) > EMAIL_MAX_LENGTH:
        errors.append("That address is too long.")

    if not message:
        errors.append("Please write a message.")
    elif len(message) > MESSAGE_MAX_LENGTH:
        errors.append("That message is too long.")

    # A topic the form does not offer is not an error — the reader may have
    # come from an older page, or a client may have added one.
    if topic and topic not in CONTACT_TOPICS:
        topic = DEFAULT_TOPIC
    if not topic:
        topic = DEFAULT_TOPIC

    if not form.get("human"):
        errors.append("Please confirm that you are a human.")

    if errors:
        return None, errors

    return (
        ContactSubmission(
            name=name[:NAME_MAX_LENGTH],
            email=email[:EMAIL_MAX_LENGTH],
            topic=topic[:TOPIC_MAX_LENGTH],
            message=message[:MESSAGE_MAX_LENGTH],
        ),
        [],
    )


def save_contact_message(submission: ContactSubmission) -> ContactMessage:
    """Keep a submission and return the stored message."""
    message = ContactMessage(
        name=submission.name,
        email=submission.email,
        topic=submission.topic,
        message=submission.message,
    )
    db.session.add(message)
    db.session.commit()
    return message


def notify_contact_message(message: ContactMessage) -> bool:
    """Tell the author that a message arrived.

    Returns whether the notification was sent. A failure is logged and
    swallowed: the message is already stored, and the author can read it in
    the admin panel whether or not the mail server is working.
    """
    try:
        from app.email import send_contact_message

        send_contact_message(message)
    except Exception:
        logger.warning("contact: could not send the notification", exc_info=True)
        return False
    return True


def contact_github_accounts(projects: list[Any]) -> tuple[str, ...]:
    """Return the GitHub accounts the published work lives under.

    The accounts are read from the projects rather than written down, so the
    contact page names the accounts the site actually has.
    """
    owners: list[str] = []
    for project in projects:
        owner = (getattr(project, "github_owner", "") or "").strip()
        if owner and owner not in owners:
            owners.append(owner)
    return tuple(owners)


def unread_contact_count() -> int:
    """Return how many messages the author has not read."""
    return int(db.session.query(ContactMessage).filter(ContactMessage.is_read.is_(False)).count())
