"""Stats API endpoint."""

from datetime import timedelta
from typing import Any

from flask import jsonify
from sqlalchemy import func, select

from app.extensions import db
from app.models import PageView, Post, ShareEvent, Subscriber
from app.utils import utc_now
from app import limiter
from app.routes.api import api
from app.routes.api.auth import require_api_key, require_scope

DEFAULT_LIMIT = "20 per minute"


@api.route("/stats", methods=["GET"])
@require_api_key
@require_scope("analytics:read")
@limiter.limit(DEFAULT_LIMIT)
def get_stats() -> Any:
    """Get dashboard statistics.

    Returns:
        JSON with total views, posts, shares, subscribers, and trends
    """
    now = utc_now()
    thirty_days_ago = now - timedelta(days=30)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_views = db.session.execute(select(func.count(PageView.id))).scalar() or 0
    total_posts = (
        db.session.execute(select(func.count(Post.id)).filter(Post.published.is_(True))).scalar()
        or 0
    )
    total_shares = db.session.execute(select(func.count(ShareEvent.id))).scalar() or 0
    total_subscribers = (
        db.session.execute(
            select(func.count(Subscriber.id)).filter(Subscriber.confirmed.is_(True))
        ).scalar()
        or 0
    )
    views_this_month = (
        db.session.execute(
            select(func.count(PageView.id)).filter(PageView.created_at >= thirty_days_ago)
        ).scalar()
        or 0
    )
    new_subscribers_this_month = (
        db.session.execute(
            select(func.count(Subscriber.id)).filter(Subscriber.created_at >= month_start)
        ).scalar()
        or 0
    )

    return jsonify(
        {
            "total_views": total_views,
            "total_posts": total_posts,
            "total_shares": total_shares,
            "total_subscribers": total_subscribers,
            "views_this_month": views_this_month,
            "new_subscribers_this_month": new_subscribers_this_month,
        }
    )
