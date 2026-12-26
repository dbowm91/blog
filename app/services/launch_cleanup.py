"""Dry-run-first removal of launch seed data."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import delete, func, select

from app.extensions import db
from app.models import (
    Comment,
    NewsletterDelivery,
    PageView,
    Post,
    PostRevision,
    PostSeries,
    ShareEvent,
    Subscriber,
    Tag,
    User,
    post_tags,
)
from app.search import remove_fts
from app.services.operations.results import OperationResult
from app.transaction import commit_with_rollback


_SEED_TITLE = re.compile(r"^Sample Post ([0-9]+): Testing the Blog$")
_SEED_SLUG = re.compile(r"^sample-post-([0-9]+)$")
_SEED_SUBSCRIBER = re.compile(r"^subscriber[0-9]+@example\.com$")
_SEED_USERNAMES = ("author1", "author2", "author3")


@dataclass
class _CleanupPlan:
    posts: list[Post]
    users: list[User]
    skipped_users: list[dict[str, Any]]
    subscribers: list[Subscriber]
    candidate_tags: list[Tag]
    orphan_tags: list[Tag]
    page_views: list[dict[str, int]]
    post_dependents: dict[str, int]


def _count_post_dependents(model: Any, post_ids: list[int]) -> int:
    if not post_ids:
        return 0
    return int(
        db.session.scalar(
            select(func.count()).select_from(model).where(model.post_id.in_(post_ids))
        )
        or 0
    )


def _user_references(user_id: int, email: str | None) -> list[dict[str, Any]]:
    references = []
    for table in db.metadata.tables.values():
        for column in table.columns:
            if any(
                foreign_key.target_fullname == "users.id" for foreign_key in column.foreign_keys
            ):
                count = int(
                    db.session.scalar(
                        select(func.count()).select_from(table).where(column == user_id)
                    )
                    or 0
                )
                if count:
                    references.append({"table": table.name, "column": column.name, "count": count})
    if email:
        comment_count = int(
            db.session.scalar(
                select(func.count())
                .select_from(Comment)
                .where(func.lower(Comment.author_email) == email.lower())
            )
            or 0
        )
        if comment_count:
            references.append(
                {"table": Comment.__tablename__, "column": "author_email", "count": comment_count}
            )
    return references


def _build_plan() -> _CleanupPlan:
    post_candidates = (
        db.session.execute(
            select(Post).where(
                Post.title.like("Sample Post %: Testing the Blog"),
                Post.slug.like("sample-post-%"),
            )
        )
        .scalars()
        .all()
    )
    posts = []
    for post in post_candidates:
        title_match = _SEED_TITLE.fullmatch(post.title)
        slug_match = _SEED_SLUG.fullmatch(post.slug)
        if title_match and slug_match and title_match.group(1) == slug_match.group(1):
            posts.append(post)
    posts.sort(key=lambda post: post.id)
    post_ids = [post.id for post in posts]

    candidates = (
        db.session.execute(
            select(User).where(User.username.in_(_SEED_USERNAMES)).order_by(User.username)
        )
        .scalars()
        .all()
    )
    users = []
    skipped_users = []
    for user in candidates:
        if user.is_admin:
            skipped_users.append(
                {"id": user.id, "username": user.username, "reason": "admin account is protected"}
            )
            continue
        references = _user_references(user.id, user.email)
        if references:
            skipped_users.append(
                {
                    "id": user.id,
                    "username": user.username,
                    "reason": "account has referenced content",
                    "references": references,
                }
            )
            continue
        users.append(user)

    subscriber_candidates = (
        db.session.execute(
            select(Subscriber).where(Subscriber.email.like("subscriber%@example.com"))
        )
        .scalars()
        .all()
    )
    subscribers = [
        subscriber
        for subscriber in subscriber_candidates
        if _SEED_SUBSCRIBER.fullmatch(subscriber.email)
    ]
    subscribers.sort(key=lambda subscriber: subscriber.email)

    tag_map = {tag.id: tag for post in posts for tag in cast(Any, post.tags)}
    candidate_tags = list(tag_map.values())
    orphan_tags = []
    if candidate_tags and post_ids:
        candidate_tag_ids = [tag.id for tag in candidate_tags]
        retained_tag_ids = set(
            db.session.execute(
                select(post_tags.c.tag_id)
                .join(Post, Post.id == post_tags.c.post_id)
                .where(
                    post_tags.c.tag_id.in_(candidate_tag_ids),
                    ~Post.id.in_(post_ids),
                )
            )
            .scalars()
            .all()
        )
        orphan_tags = [tag for tag in candidate_tags if tag.id not in retained_tag_ids]
    candidate_tags.sort(key=lambda tag: tag.id)
    orphan_tags.sort(key=lambda tag: tag.id)

    page_views = [
        {"id": row.id, "post_id": row.post_id}
        for row in db.session.execute(select(PageView.id, PageView.post_id).order_by(PageView.id))
    ]
    post_id_set = set(post_ids)
    post_dependents = {
        "comments": _count_post_dependents(Comment, post_ids),
        "post_revisions": _count_post_dependents(PostRevision, post_ids),
        "share_events": _count_post_dependents(ShareEvent, post_ids),
        "post_series": _count_post_dependents(PostSeries, post_ids),
        "tag_associations": int(
            db.session.scalar(
                select(func.count()).select_from(post_tags).where(post_tags.c.post_id.in_(post_ids))
            )
            or 0
        )
        if post_ids
        else 0,
    }
    post_dependents["page_views"] = sum(
        1 for page_view in page_views if page_view["post_id"] in post_id_set
    )
    return _CleanupPlan(
        posts=posts,
        users=users,
        skipped_users=skipped_users,
        subscribers=subscribers,
        candidate_tags=candidate_tags,
        orphan_tags=orphan_tags,
        page_views=page_views,
        post_dependents=post_dependents,
    )


def _details(
    plan: _CleanupPlan,
    *,
    apply: bool,
    clear_analytics: bool,
    deleted_tag_ids: set[int] | None = None,
) -> dict[str, Any]:
    post_items = [{"id": post.id, "title": post.title, "slug": post.slug} for post in plan.posts]
    user_items = [{"id": user.id, "username": user.username} for user in plan.users]
    subscriber_items = [
        {"id": subscriber.id, "email": subscriber.email} for subscriber in plan.subscribers
    ]
    orphan_items = [{"id": tag.id, "name": tag.name, "slug": tag.slug} for tag in plan.orphan_tags]
    post_ids = {post.id for post in plan.posts}
    post_page_views = [
        page_view for page_view in plan.page_views if page_view["post_id"] in post_ids
    ]
    clear_ids = [page_view["id"] for page_view in plan.page_views] if clear_analytics else []
    return {
        "applied": apply,
        "clear_analytics": clear_analytics,
        "posts": {
            "count": len(post_items),
            "items": post_items,
            "deleted_count": len(post_items) if apply else 0,
        },
        "users": {
            "count": len(user_items),
            "items": user_items,
            "deleted_count": len(user_items) if apply else 0,
            "skipped_count": len(plan.skipped_users),
            "skipped": plan.skipped_users,
        },
        "subscribers": {
            "count": len(subscriber_items),
            "items": subscriber_items,
            "deleted_count": len(subscriber_items) if apply else 0,
        },
        "orphan_tags": {
            "count": len(orphan_items),
            "items": orphan_items,
            "deleted_count": len(deleted_tag_ids or ()) if apply else 0,
            "deleted_items": [
                {"id": tag.id, "name": tag.name, "slug": tag.slug}
                for tag in plan.candidate_tags
                if deleted_tag_ids and tag.id in deleted_tag_ids
            ],
            "retained_after_recheck_count": (
                len(plan.candidate_tags) - len(deleted_tag_ids or ()) if apply else 0
            ),
        },
        "post_dependents": plan.post_dependents,
        "page_views": {
            "available_count": len(plan.page_views),
            "available_items": plan.page_views,
            "global_clear_selected": clear_analytics,
            "global_clear_count": len(clear_ids),
            "global_clear_items": clear_ids,
            "removed_with_posts_count": len(post_page_views),
            "removed_with_posts_items": post_page_views,
            "deleted_count": (
                len(plan.page_views)
                if apply and clear_analytics
                else len(post_page_views)
                if apply
                else 0
            ),
            "scope": "PageView only; ShareEvent is not globally cleared.",
        },
    }


def _summary(
    plan: _CleanupPlan,
    *,
    apply: bool,
    clear_analytics: bool,
) -> str:
    post_view_count = plan.post_dependents["page_views"]
    if apply:
        summary = (
            f"Launch cleanup applied: removed {len(plan.posts)} posts, {len(plan.users)} users, "
            f"{len(plan.subscribers)} subscribers, and their orphan tags."
        )
        if clear_analytics:
            summary += f" Cleared {len(plan.page_views)} PageView rows."
        elif post_view_count:
            summary += f" Removed {post_view_count} PageView rows with the deleted posts."
        else:
            summary += (
                f" Global PageView clearing was not selected ({len(plan.page_views)} available)."
            )
        return summary

    summary = (
        f"Dry run only — apply was not run. Would remove {len(plan.posts)} posts, "
        f"{len(plan.users)} users, {len(plan.subscribers)} subscribers, and their orphan tags."
    )
    if clear_analytics:
        summary += f" Would clear all {len(plan.page_views)} PageView rows."
    else:
        summary += f" Global PageView clearing was not selected ({len(plan.page_views)} available)."
        if post_view_count:
            summary += (
                f" {post_view_count} PageView rows are attached to posts selected for removal."
            )
    return summary


def cleanup_launch_data(*, apply: bool = False, clear_analytics: bool = False) -> OperationResult:
    """Preview or transactionally remove only launch seed data."""
    try:
        plan = _build_plan()
        deleted_tag_ids: set[int] = set()
        details = _details(plan, apply=apply, clear_analytics=clear_analytics)
        if apply:
            post_ids = [post.id for post in plan.posts]
            subscriber_ids = [subscriber.id for subscriber in plan.subscribers]
            if post_ids:
                db.session.execute(
                    delete(NewsletterDelivery).where(NewsletterDelivery.post_id.in_(post_ids))
                )
            if subscriber_ids:
                db.session.execute(
                    delete(NewsletterDelivery).where(
                        NewsletterDelivery.subscriber_id.in_(subscriber_ids)
                    )
                )
            for post in plan.posts:
                if not remove_fts(post.id):
                    raise RuntimeError(
                        f"Could not remove FTS entry for post id {post.id}; cleanup rolled back."
                    )
            for post in plan.posts:
                db.session.delete(post)
            for user in plan.users:
                db.session.delete(user)
            for subscriber in plan.subscribers:
                db.session.delete(subscriber)
            db.session.flush()

            candidate_tag_ids = [tag.id for tag in plan.candidate_tags]
            retained_tag_ids = set()
            if candidate_tag_ids:
                retained_tag_ids = set(
                    db.session.execute(
                        select(post_tags.c.tag_id).where(post_tags.c.tag_id.in_(candidate_tag_ids))
                    )
                    .scalars()
                    .all()
                )
            orphan_tags = [tag for tag in plan.candidate_tags if tag.id not in retained_tag_ids]
            for tag in orphan_tags:
                db.session.delete(tag)
                deleted_tag_ids.add(tag.id)
            details["orphan_tags"]["deleted_count"] = len(deleted_tag_ids)
            details["orphan_tags"]["deleted_items"] = [
                {"id": tag.id, "name": tag.name, "slug": tag.slug} for tag in orphan_tags
            ]
            details["orphan_tags"]["retained_after_recheck_count"] = len(plan.candidate_tags) - len(
                deleted_tag_ids
            )
            if clear_analytics:
                db.session.execute(delete(PageView))
            commit_with_rollback()
    except Exception:
        db.session.rollback()
        raise
    return OperationResult(
        ok=True,
        code="data.cleanup_launch.applied" if apply else "data.cleanup_launch.dry_run",
        summary=_summary(plan, apply=apply, clear_analytics=clear_analytics),
        details=details,
    )
