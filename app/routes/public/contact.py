"""The contact form's submission route.

The form itself is drawn by the contact page template; this is where a
submission is read, checked, kept and announced.
"""

from __future__ import annotations

import logging

from flask import abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue
from sqlalchemy import select

from app import limiter
from app.extensions import db
from app.models import Page
from app.services.contact import (
    CONTACT_DETAILS,
    CONTACT_TOPICS,
    contact_github_accounts,
    notify_contact_message,
    parse_contact_form,
    save_contact_message,
)

logger = logging.getLogger(__name__)

# The ceiling on a public write. A reader sends a message; a crawler sends a
# thousand. The limit is low enough to stop the second and high enough that
# nobody sending three messages in a row notices it.
CONTACT_LIMIT = "5 per minute"

# The slug the contact page lives under.
CONTACT_SLUG = "contact"

_REGISTERED_BLUEPRINTS: set[str] = set()


def contact_page() -> Page | None:
    """Return the published contact page, if there is one."""
    return db.session.execute(
        select(Page).filter_by(slug=CONTACT_SLUG, published=True)
    ).scalar_one_or_none()


def contact_context(page: Page, form_values: dict | None = None) -> dict:
    """Return everything the contact template draws."""
    from app.services.projects import list_published_projects

    try:
        projects = list_published_projects()
    except Exception:
        logger.warning("contact: could not list the published projects", exc_info=True)
        projects = []

    return {
        "page": page,
        "contact": CONTACT_DETAILS,
        "topics": CONTACT_TOPICS,
        "accounts": contact_github_accounts(projects),
        "form_values": form_values or {},
    }


def render_contact_page(page: Page, form_values: dict | None = None) -> ResponseReturnValue:
    """Render the contact page.

    The form values are passed back when a submission was refused, so a
    reader who mistyped their email address does not lose the message they
    wrote.
    """
    return render_template("contact.html", **contact_context(page, form_values))


def register_contact_routes(public: object) -> None:
    """Register the contact form route on the Blueprint.

    Registration is idempotent: calling it twice for the same blueprint is a
    no-op.
    """
    name = getattr(public, "name", "")
    if name in _REGISTERED_BLUEPRINTS:
        return
    _REGISTERED_BLUEPRINTS.add(name)

    @public.route("/contact", methods=["POST"])  # type: ignore[attr-defined]
    @limiter.limit(CONTACT_LIMIT)
    def contact() -> ResponseReturnValue:
        """Receive a message from the contact form."""
        submission, errors = parse_contact_form(request.form)
        page = contact_page()

        if page is None:
            abort(404)

        if submission is None:
            for error in errors:
                flash(error, "error")
            logger.info("contact: a submission was refused — %s", "; ".join(errors))
            return render_contact_page(page, dict(request.form)), 400

        try:
            message = save_contact_message(submission)
        except Exception:
            logger.exception("contact: the message could not be stored")
            flash("The message could not be sent. Please try again.", "error")
            return render_contact_page(page, dict(request.form)), 500

        if notify_contact_message(message):
            flash("Thanks — your message is on its way.", "success")
        else:
            # The message is stored, so the reader's message has arrived even
            # though the notification did not. Say so honestly rather than
            # reporting a failure that did not happen.
            logger.warning("contact: message %d was stored but not notified", message.id)
            flash("Thanks — your message has arrived.", "success")

        return redirect(url_for("public.page", slug=CONTACT_SLUG))
