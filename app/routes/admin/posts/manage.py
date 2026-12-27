"""Manage routes - delete post, preview post."""

import os

from flask import (
    render_template,
    redirect,
    url_for,
    request,
    flash,
    jsonify,
    abort,
    current_app,
)
from typing import Any

from app.extensions import db
from app.models import NewsletterDelivery, Post
from app.routes.admin import admin_required
from app.routes.admin.helpers import (
    _cleanup_orphan_tags,
    logger,
)
from app.cache_invalidation import invalidate_post_caches
from app.utils import safe_delete_file
from app.search import remove_fts
from app.config import BASE_URL, PREVIEW_TOKEN_EXPIRY_DAYS
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError, OperationalError


def _generate_preview_token(post_id: int, expiry_timestamp: int) -> str:
    """Generate HMAC signature for preview URL."""
    import hmac
    import hashlib
    import base64

    message = f"{post_id}:{expiry_timestamp}"
    signature = hmac.new(
        current_app.config["SECRET_KEY"].encode(),
        message.encode(),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(signature).decode().rstrip("=")


def _build_preview_url(post_id: int, expiry_timestamp: int) -> str:
    """Build full public preview URL with token."""
    token = _generate_preview_token(post_id, expiry_timestamp)
    return f"{BASE_URL}/preview/{post_id}?token={token}&expires={expiry_timestamp}"


def register_manage_routes(admin: Any) -> None:
    """Register manage routes on the admin Blueprint."""

    @admin.route("/delete/<int:post_id>", methods=["POST"])
    @admin_required
    def delete_post(post_id: int) -> Any:
        """Delete a blog post."""
        post = db.session.get(Post, post_id)
        if not post:
            abort(404)
        old_image = post.image
        post_id_for_fts = post.id
        post_title = post.title
        db.session.execute(
            delete(NewsletterDelivery).where(NewsletterDelivery.post_id == post_id_for_fts)
        )
        db.session.delete(post)
        invalidate_post_caches()
        _cleanup_orphan_tags()
        try:
            db.session.commit()
        except (IntegrityError, OperationalError):
            db.session.rollback()
            flash("Database error occurred while deleting post.", "error")
            return redirect(url_for("admin.dashboard"))
        if remove_fts(post_id_for_fts):
            try:
                db.session.commit()
            except (IntegrityError, OperationalError) as e:
                db.session.rollback()
                logger.warning("Failed to commit FTS removal for post %d: %s", post_id_for_fts, e)
        if old_image:
            safe_delete_file(
                os.path.join(current_app.config["UPLOAD_FOLDER"], old_image),
                allowed_root=current_app.config["UPLOAD_FOLDER"],
            )
        logger.info("Post deleted: id=%d title=%s", post_id, post_title)
        flash("Post deleted.", "success")
        return redirect(url_for("admin.dashboard"))

    @admin.route("/preview/<int:post_id>")
    @admin_required
    def preview_post(post_id: int) -> Any:
        """Preview a post before publishing."""
        post = db.session.get(Post, post_id)
        if not post:
            abort(404)

        if request.args.get("share") == "1":
            from time import time

            expiry_timestamp = int(time()) + (PREVIEW_TOKEN_EXPIRY_DAYS * 86400)
            preview_url = _build_preview_url(post_id, expiry_timestamp)
            return jsonify(
                {
                    "preview_url": preview_url,
                    "expires_at": expiry_timestamp,
                }
            )

        short_code = post.short_code()
        share_url = f"{BASE_URL}/s/{short_code}"
        return render_template(
            "admin/preview.html",
            post=post,
            related=[],
            share_url=share_url,
            short_code=short_code,
            preview_mode=True,
        )
