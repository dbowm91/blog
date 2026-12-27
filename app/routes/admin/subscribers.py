from __future__ import annotations

import uuid
from datetime import timedelta

from flask import (
    render_template,
    redirect,
    url_for,
    request,
    flash,
    Response,
    abort,
    stream_with_context,
)
from flask.typing import ResponseReturnValue

from app.extensions import db
from app.models import NewsletterDelivery, Subscriber
from app.routes.admin import admin, admin_required
from app.routes.admin.helpers import logger
from app.csv_utils import generate_subscribers_csv
from app.config import SUBSCRIBERS_PER_PAGE, EXPORT_BATCH_SIZE, CONFIRMATION_EXPIRY_HOURS
from app.tasks import send_confirmation_task
from app.utils import utc_now
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError


@admin.route("/subscribers")
@admin_required
def subscribers() -> ResponseReturnValue:
    """
    List all subscribers with pagination and filtering.

    Methods: GET
    GET: Renders subscribers list with pagination.
    Query params:
        page: Page number (default 1)
        status: Filter by status (all, confirmed, unconfirmed, unsubscribed)
    Requires: Admin authentication.
    """
    page = request.args.get("page", 1, type=int)
    filter_status = request.args.get("status", "all")

    base_q = select(Subscriber)
    if filter_status == "confirmed":
        base_q = base_q.filter(Subscriber.confirmed.is_(True))
    elif filter_status == "unconfirmed":
        base_q = base_q.filter(Subscriber.confirmed.is_(False))
    elif filter_status == "unsubscribed":
        base_q = base_q.filter(Subscriber.unsubscribed_at.isnot(None))

    pagination = db.paginate(
        base_q.order_by(Subscriber.created_at.desc()),
        page=page,
        per_page=SUBSCRIBERS_PER_PAGE,
        error_out=False,
    )
    return render_template(
        "admin/subscribers.html",
        subscribers=pagination.items,
        pagination=pagination,
        filter_status=filter_status,
    )


@admin.route("/subscribers/delete/<int:sub_id>", methods=["POST"])
@admin_required
def delete_subscriber(sub_id: int) -> ResponseReturnValue:
    """
    Delete a subscriber.

    Methods: POST
    POST: Permanently deletes the subscriber record.
    Requires: Admin authentication.
    Path params: sub_id (int) - ID of the subscriber to delete.
    """
    sub = db.session.get(Subscriber, sub_id)
    if not sub:
        abort(404)
    sub_id_log = sub.id
    db.session.execute(delete(NewsletterDelivery).where(NewsletterDelivery.subscriber_id == sub.id))
    db.session.delete(sub)
    try:
        db.session.commit()
    except (IntegrityError, OperationalError):
        db.session.rollback()
        flash("Database error occurred. Please try again.", "error")
        return redirect(url_for("admin.subscribers"))
    logger.info("Subscriber deleted: sub_id=%d", sub_id_log)
    flash("Subscriber deleted.", "success")
    return redirect(url_for("admin.subscribers"))


@admin.route("/subscribers/export")
@admin_required
def export_subscribers() -> ResponseReturnValue:
    """
    Export all confirmed subscribers to CSV.

    Methods: GET
    GET: Streams a CSV file with columns: email, subscribed_at, confirmed_at.
    Requires: Admin authentication.
    Response: text/csv with Content-Disposition attachment header.
    """

    def generate():
        offset = 0
        batch_size = EXPORT_BATCH_SIZE
        while True:
            rows = (
                db.session.execute(
                    select(Subscriber)
                    .order_by(Subscriber.created_at.desc(), Subscriber.id.desc())
                    .offset(offset)
                    .limit(batch_size)
                )
                .scalars()
                .all()
            )
            if not rows:
                break
            yield from generate_subscribers_csv(rows, include_header=offset == 0)
            offset += batch_size

    return Response(
        stream_with_context(generate()),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=subscribers.csv"},
    )


@admin.route("/subscribers/bulk", methods=["POST"])
@admin_required
def subscribers_bulk() -> ResponseReturnValue:
    """
    Bulk operations on selected subscribers.

    Methods: POST
    POST: Performs action (delete, export, resend) on selected subscribers.
    Requires: Admin authentication.
    Form params:
        action: One of 'delete', 'export', 'resend'
        sub_ids: List of subscriber IDs to operate on
    Query params: status - preserved for redirect
    """
    action = request.form.get("action")
    sub_ids = request.form.getlist("sub_ids")
    filter_status = request.args.get("status", "all")

    if action in ("delete", "export", "resend"):
        if not sub_ids:
            flash("No subscribers selected.", "error")
            return redirect(url_for("admin.subscribers", status=filter_status))

        valid_ids = []
        for sid in sub_ids:
            try:
                valid_ids.append(int(sid))
            except (ValueError, TypeError):
                flash("Invalid subscriber ID.", "error")
                return redirect(url_for("admin.subscribers", status=filter_status))

        if action == "delete":
            subs = (
                db.session.execute(select(Subscriber).filter(Subscriber.id.in_(valid_ids)))
                .scalars()
                .all()
            )
            count = len(subs)
            db.session.execute(
                delete(NewsletterDelivery).where(NewsletterDelivery.subscriber_id.in_(valid_ids))
            )
            for sub in subs:
                db.session.delete(sub)
            try:
                db.session.commit()
            except (IntegrityError, OperationalError):
                db.session.rollback()
                flash("Database error occurred. Please try again.", "error")
                return redirect(url_for("admin.subscribers"))
            flash(f"Deleted {count} subscriber(s).", "success")
        elif action == "export":
            export_subs: list[Subscriber] = list(
                db.session.execute(
                    select(Subscriber)
                    .filter(Subscriber.id.in_(valid_ids))
                    .order_by(Subscriber.created_at.desc())
                )
                .scalars()
                .all()
            )

            return Response(
                generate_subscribers_csv(export_subs),
                mimetype="text/csv",
                headers={"Content-Disposition": "attachment; filename=subscribers_selected.csv"},
            )
        elif action == "resend":
            subs = (
                db.session.execute(select(Subscriber).filter(Subscriber.id.in_(valid_ids)))
                .scalars()
                .all()
            )
            targets = [sub for sub in subs if not (sub.confirmed and not sub.unsubscribed_at)]
            for sub in targets:
                sub.token = uuid.uuid4().hex
                sub.expires_at = utc_now() + timedelta(hours=CONFIRMATION_EXPIRY_HOURS)
                sub.confirmed = False
                sub.unsubscribed_at = None
            if targets:
                try:
                    db.session.commit()
                except (IntegrityError, OperationalError):
                    db.session.rollback()
                    flash("Database error occurred. Please try again.", "error")
                    return redirect(url_for("admin.subscribers", status=filter_status))
            sent_count = 0
            for sub in targets:
                try:
                    send_confirmation_task.delay(sub.id)
                    sent_count += 1
                except Exception:
                    logger.warning("Failed to queue confirmation email for sub_id=%d", sub.id)
            flash(f"Queued {sent_count} confirmation(s).", "success")

    return redirect(url_for("admin.subscribers", status=filter_status))
