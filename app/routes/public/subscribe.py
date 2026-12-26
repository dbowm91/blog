"""Subscription routes - subscribe, confirm, unsubscribe."""

import logging
import uuid
import time
from datetime import timedelta

from flask import (
    redirect,
    request,
    flash,
    Response,
)
from flask.typing import ResponseReturnValue
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.extensions import db
from app.models import NewsletterDelivery, Subscriber
from app.config import CONFIRMATION_EXPIRY_HOURS, TOKEN_ENUMERATION_DELAY
from app.tasks import send_confirmation_task

from app.utils import is_valid_email, utc_now
from app.routes.public.posts import _safe_redirect_url
from app import limiter

logger = logging.getLogger(__name__)


def _try_send_confirmation(subscriber: Subscriber) -> bool:
    """Queue confirmation email task. Returns True (task queued)."""
    try:
        send_confirmation_task.delay(subscriber.id)
    except Exception:
        logger.warning("Failed to queue confirmation email for sub_id=%d", subscriber.id)
        return False
    return True


def _reset_subscriber_token(subscriber: Subscriber) -> None:
    """Reset subscriber token and expiry for new confirmation."""
    subscriber.token = uuid.uuid4().hex
    subscriber.expires_at = utc_now() + timedelta(hours=CONFIRMATION_EXPIRY_HOURS)


def _delete_subscriber_with_deliveries(subscriber: Subscriber) -> None:
    db.session.execute(
        delete(NewsletterDelivery).where(NewsletterDelivery.subscriber_id == subscriber.id)
    )
    db.session.delete(subscriber)


def _send_or_flash_confirmation(
    subscriber: Subscriber, skip_conflict: bool = False
) -> ResponseReturnValue:
    """Send confirmation and flash appropriate message. Returns redirect target."""
    if _try_send_confirmation(subscriber):
        flash("Check your inbox to confirm your subscription.", "success")
    else:
        flash("Subscribed, but confirmation email could not be sent.", "error")
    return redirect(_safe_redirect_url())


def register_subscribe_routes(public):
    """Register subscription-related routes on the Blueprint."""

    @public.route("/subscribe", methods=["POST"])
    @limiter.limit("10 per minute")
    def subscribe() -> ResponseReturnValue:
        """Subscribe to the newsletter."""
        email = request.form.get("email", "").strip().lower()[:256]
        if not is_valid_email(email):
            flash("Please enter a valid email address.", "error")
            return redirect(_safe_redirect_url())

        existing = db.session.execute(
            select(Subscriber).filter_by(email=email)
        ).scalar_one_or_none()
        if existing:
            if existing.unsubscribed_at:
                existing.unsubscribed_at = None
                existing.confirmed = False
                _reset_subscriber_token(existing)
                try:
                    db.session.commit()
                except (IntegrityError, OperationalError):
                    db.session.rollback()
                    flash("An error occurred. Please try again.", "error")
                    return redirect(_safe_redirect_url())
                return _send_or_flash_confirmation(existing)
            elif existing.confirmed:
                logger.info(
                    "Already-subscribed user attempted to resubscribe: sub_id=%d", existing.id
                )
                flash("You're already subscribed!", "info")
                return redirect(_safe_redirect_url())
            else:
                _reset_subscriber_token(existing)
                try:
                    db.session.commit()
                except (IntegrityError, OperationalError):
                    db.session.rollback()
                    flash("An error occurred. Please try again.", "error")
                    return redirect(_safe_redirect_url())
                return _send_or_flash_confirmation(existing)

        sub = Subscriber(
            email=email, expires_at=utc_now() + timedelta(hours=CONFIRMATION_EXPIRY_HOURS)
        )
        db.session.add(sub)
        try:
            db.session.commit()
            return _send_or_flash_confirmation(sub)
        except (IntegrityError, OperationalError):
            db.session.rollback()
            existing = db.session.execute(
                select(Subscriber).filter_by(email=email)
            ).scalar_one_or_none()
            if not existing:
                flash("Please enter a valid email address.", "error")
                return redirect(_safe_redirect_url())
            if existing.confirmed:
                flash("Check your inbox to confirm your subscription.", "success")
                return redirect(_safe_redirect_url())
            if existing.expires_at and existing.expires_at < utc_now():
                _delete_subscriber_with_deliveries(existing)
                try:
                    db.session.commit()
                except (IntegrityError, OperationalError):
                    db.session.rollback()
                    flash("An error occurred. Please try again.", "error")
                    return redirect(_safe_redirect_url())
                sub = Subscriber(
                    email=email,
                    expires_at=utc_now() + timedelta(hours=CONFIRMATION_EXPIRY_HOURS),
                )
                db.session.add(sub)
                try:
                    db.session.commit()
                except (IntegrityError, OperationalError):
                    db.session.rollback()
                    flash("An error occurred. Please try again.", "error")
                    return redirect(_safe_redirect_url())
                return _send_or_flash_confirmation(sub)
            _reset_subscriber_token(existing)
            try:
                db.session.commit()
            except (IntegrityError, OperationalError):
                db.session.rollback()
                flash("An error occurred. Please try again.", "error")
                return redirect(_safe_redirect_url())
            return _send_or_flash_confirmation(existing)

    @public.route("/confirm/<token>")
    @limiter.limit("5 per minute")
    def confirm(token: str) -> ResponseReturnValue:
        """Confirm newsletter subscription via token."""
        time.sleep(TOKEN_ENUMERATION_DELAY)
        sub = db.session.execute(select(Subscriber).filter_by(token=token)).scalar_one_or_none()
        if not sub:
            logger.warning(
                "Confirm enumeration attempt with invalid token from %s",
                request.remote_addr,
            )
            flash("Subscription confirmed! You'll receive our newsletter.", "success")
            return redirect("/")
        if sub.confirmed:
            if sub.unsubscribed_at is None:
                flash("Already confirmed.", "info")
                return redirect("/")
            sub.unsubscribed_at = None
            try:
                db.session.commit()
            except (IntegrityError, OperationalError):
                db.session.rollback()
                flash("An error occurred. Please try again.", "error")
                return redirect("/")
            flash("Subscription confirmed! You'll receive our newsletter.", "success")
            return redirect("/")
        if sub.expires_at and sub.expires_at < utc_now():
            expired_sub_id = sub.id
            try:
                _delete_subscriber_with_deliveries(sub)
                db.session.commit()
            except (IntegrityError, OperationalError):
                db.session.rollback()
            logger.info("Removed expired unconfirmed subscriber: sub_id=%d", expired_sub_id)
            flash("This confirmation link has expired. Please subscribe again.", "warning")
            return redirect("/")
        sub.confirmed = True
        sub.expires_at = None
        sub.unsubscribed_at = None
        try:
            db.session.commit()
        except (IntegrityError, OperationalError):
            db.session.rollback()
            flash("An error occurred. Please try again.", "error")
            return redirect("/")
        try:
            from app.webhooks import create_webhook_event

            create_webhook_event(
                event_type="subscriber.confirmed",
                payload={"subscriber_id": sub.id, "email": sub.email},
                target_id=sub.id,
                target_type="subscriber",
            )
        except Exception:
            logger.warning("Webhook event creation failed", exc_info=True)
        flash("Subscription confirmed! You'll receive our newsletter.", "success")
        return redirect("/")

    @public.route("/unsubscribe/<token>", methods=["GET", "POST"])
    @limiter.limit("5 per minute")
    def unsubscribe(token: str) -> ResponseReturnValue:
        """Unsubscribe from the newsletter via token (link GET or RFC 8058 one-click POST)."""
        one_click = request.method == "POST"
        time.sleep(TOKEN_ENUMERATION_DELAY)
        sub = db.session.execute(select(Subscriber).filter_by(token=token)).scalar_one_or_none()
        if not sub:
            logger.warning(
                "Unsubscribe enumeration attempt with invalid token from %s",
                request.remote_addr,
            )
            if one_click:
                return Response("Unsubscribed", status=200, mimetype="text/plain")
            flash("You have been unsubscribed.", "success")
            return redirect("/")
        unsub_sub_id = sub.id
        sub.unsubscribed_at = utc_now()
        sub.confirmed = False
        try:
            db.session.commit()
        except (IntegrityError, OperationalError):
            db.session.rollback()
            if one_click:
                return Response("Unsubscribe failed", status=500, mimetype="text/plain")
            flash("An error occurred. Please try again.", "error")
            return redirect("/")
        logger.info("Unsubscribed: sub_id=%d", unsub_sub_id)
        if one_click:
            return Response("Unsubscribed", status=200, mimetype="text/plain")
        flash("You have been unsubscribed.", "success")
        return redirect("/")
