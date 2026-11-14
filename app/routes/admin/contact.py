"""The contact inbox: the messages the contact form has kept.

The form stores a message before it notifies, so this list is where every
message the site has received actually is.
"""

from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.extensions import db
from app.models import ContactMessage
from app.routes.admin import admin, admin_required
from app.routes.admin.helpers import logger


@admin.route("/contact")
@admin_required
def contact_inbox() -> ResponseReturnValue:
    """
    List the messages the contact form has received.

    Methods: GET
    GET: Renders the inbox, newest first.
    Query params:
        page: Page number (default 1)
        filter: 'unread' to see only what has not been read, 'all' for everything
    Requires: Admin authentication.
    """
    page = request.args.get("page", 1, type=int)
    filter_status = request.args.get("filter", "all")

    base_q = select(ContactMessage)
    if filter_status == "unread":
        base_q = base_q.filter(ContactMessage.is_read.is_(False))

    pagination = db.paginate(
        base_q.order_by(ContactMessage.created_at.desc()),
        page=page,
        per_page=25,
        error_out=False,
    )
    return render_template(
        "admin/contact.html",
        messages=pagination.items,
        pagination=pagination,
        filter_status=filter_status,
    )


@admin.route("/contact/<int:message_id>/read", methods=["POST"])
@admin_required
def mark_contact_message(message_id: int) -> ResponseReturnValue:
    """
    Mark a message as read, or as unread again.

    Methods: POST
    POST: Sets the message's read flag to the form's 'read' value.
    Requires: Admin authentication.
    Path params: message_id (int) - ID of the contact message.
    """
    message = db.session.get(ContactMessage, message_id)
    if not message:
        abort(404)

    message.is_read = request.form.get("read", "1") != "0"
    try:
        db.session.commit()
    except (IntegrityError, OperationalError):
        db.session.rollback()
        flash("Database error occurred. Please try again.", "error")
        return redirect(url_for("admin.contact_inbox"))

    logger.info("Contact message %d marked read=%s", message_id, message.is_read)
    return redirect(url_for("admin.contact_inbox"))
