"""Shared invalidation for caches derived from published post content."""

from __future__ import annotations


def invalidate_post_caches() -> None:
    """Drop the caches that mirror published posts, tags and feeds."""
    from app.context_processors import invalidate_footer_cache
    from app.routes.admin.helpers.analytics import invalidate_analytics_cache
    from app.routes.admin.helpers.dashboard import invalidate_dashboard_cache
    from app.routes.public.browse import invalidate_archive_cache
    from app.routes.rss import invalidate_rss_cache
    from app.tag_cache import invalidate_tag_cache

    invalidate_tag_cache()
    invalidate_analytics_cache()
    invalidate_dashboard_cache()
    invalidate_footer_cache()
    invalidate_rss_cache()
    invalidate_archive_cache()
