"""Browse routes - index, archive, tags, search, series, pages."""

import logging
from datetime import datetime

from flask import (
    render_template,
    request,
    redirect,
    abort,
    g,
    jsonify,
)
from flask.typing import ResponseReturnValue
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import joinedload, defer, QueryableAttribute
from typing import cast

from app.extensions import db
from app.models import Post, Tag, Series, PostSeries, post_tags
from app.config import (
    POSTS_PER_PAGE,
    RELATED_POSTS_COUNT,
    FTS_RESULT_LIMIT,
)
from app.tag_cache import _get_tag_counts
from app.search import (
    search as _fts_search,
    get_search_snippets,
    get_did_you_mean,
    get_indexed_terms,
)
from app import limiter, cache as flask_cache
from app.routes.public.pages import render_page
from app.routes.public.projects import render_project
from app.services.site_settings import HOME_KIND_PAGE, HOME_KIND_PROJECT, resolve_homepage_target

logger = logging.getLogger(__name__)

HARD_RELATED_POST_LIMIT = 20


def _get_cached_tags_and_counts():
    """Get tags and tag counts with request-level caching via Flask g."""
    if not hasattr(g, "_cached_tags"):
        g._cached_tags = db.session.execute(select(Tag).order_by(Tag.name)).scalars().all()
    if not hasattr(g, "_cached_tag_counts"):
        g._cached_tag_counts = _get_tag_counts()
    return g._cached_tags, g._cached_tag_counts


@flask_cache.cached(timeout=3600, key_prefix="archive_available_years")
def _get_available_years():
    """Get available years for archive with caching."""
    years_query = (
        select(func.extract("year", Post.created_at).label("year"))
        .filter(Post.published)
        .distinct()
        .order_by(func.extract("year", Post.created_at).desc())
    )
    return [int(row.year) for row in db.session.execute(years_query).fetchall()]


def invalidate_archive_cache():
    """Invalidate archive years cache."""
    flask_cache.delete("archive_available_years")


def render_post_index(pagination_endpoint: str = "public.index") -> ResponseReturnValue:
    """Render the paginated post index.

    The renderer is shared by the homepage dispatcher and by ``/posts``, so
    there is one post index and one set of queries. The pagination target is
    passed in because the two routes live at different addresses.
    """
    page = request.args.get("page", 1, type=int)
    pagination = db.paginate(
        select(Post)
        .options(joinedload(cast(QueryableAttribute, Post.tags)))
        .filter_by(published=True)
        .order_by(Post.created_at.desc()),
        page=page,
        per_page=POSTS_PER_PAGE,
        error_out=False,
    )
    tags, tag_counts = _get_cached_tags_and_counts()
    return render_template(
        "index.html",
        posts=pagination.items,
        pagination=pagination,
        tags=tags,
        tag_counts=tag_counts,
        pagination_endpoint=pagination_endpoint,
    )


def _get_related_posts(post):
    if not post.tags:
        return []
    tag_ids = [t.id for t in post.tags]
    limit = min(RELATED_POSTS_COUNT, HARD_RELATED_POST_LIMIT)
    shared_tags_subq = (
        select(post_tags.c.post_id, func.count(post_tags.c.tag_id).label("shared_count"))
        .filter(
            post_tags.c.tag_id.in_(tag_ids),
            post_tags.c.post_id != post.id,
        )
        .group_by(post_tags.c.post_id)
        .subquery()
    )
    related = (
        db.session.execute(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .join(shared_tags_subq, Post.id == shared_tags_subq.c.post_id)
            .filter(Post.published)
            .order_by(shared_tags_subq.c.shared_count.desc(), Post.created_at.desc())
            .limit(limit)
        )
        .unique()
        .scalars()
        .all()
    )
    return related


def register_browse_routes(public):
    """Register browse-related routes on the Blueprint."""

    @public.route("/")
    @limiter.limit("60 per minute")
    def index() -> ResponseReturnValue:
        """The homepage.

        The homepage renders the blog index, one published page or one
        published project, depending on the site settings. It never
        redirects: the root is the address the operator selected, and the
        selected target is the canonical address of its content.
        """
        target = resolve_homepage_target()

        if target.kind == HOME_KIND_PAGE and target.page is not None:
            return render_page(target.page, is_homepage=True)

        if target.kind == HOME_KIND_PROJECT and target.project is not None:
            return render_project(target.project, is_homepage=True)

        return render_post_index(pagination_endpoint="public.index")

    @public.route("/posts")
    @limiter.limit("60 per minute")
    def posts() -> ResponseReturnValue:
        """The post index.

        The blog stays reachable at its own address even when the homepage
        renders something else.
        """
        return render_post_index(pagination_endpoint="public.posts")

    ARCHIVE_PER_PAGE = 200

    @public.route("/archive")
    @limiter.limit("30 per minute")
    def archive() -> ResponseReturnValue:
        """Chronological archive of all published posts grouped by year/month."""
        year_filter = request.args.get("year", type=int)
        cursor = request.args.get("cursor", type=str)
        direction = request.args.get("direction", "next", type=str)

        available_years = _get_available_years()

        if year_filter and year_filter not in available_years:
            year_filter = None

        cursor_dt = None
        cursor_id = None
        if cursor:
            cursor_name, _, cursor_suffix = cursor.partition("|")
            try:
                cursor_dt = datetime.fromisoformat(cursor_name)
            except ValueError:
                cursor = None
            else:
                if cursor_suffix.isdigit():
                    cursor_id = int(cursor_suffix)
                elif cursor_suffix:
                    cursor = None
                    cursor_dt = None

        next_cursor_clause = None
        prev_cursor_clause = None
        if cursor_dt is not None:
            if cursor_id is not None:
                next_cursor_clause = or_(
                    Post.created_at < cursor_dt,
                    and_(Post.created_at == cursor_dt, Post.id < cursor_id),
                )
                prev_cursor_clause = or_(
                    Post.created_at > cursor_dt,
                    and_(Post.created_at == cursor_dt, Post.id > cursor_id),
                )
            else:
                next_cursor_clause = Post.created_at < cursor_dt
                prev_cursor_clause = Post.created_at > cursor_dt

        base_filters = [Post.published]
        if year_filter:
            base_filters.extend(
                [
                    Post.created_at >= datetime(year_filter, 1, 1),
                    Post.created_at < datetime(year_filter + 1, 1, 1),
                ]
            )

        posts_query = select(Post).options(
            joinedload(cast(QueryableAttribute, Post.tags)), defer(Post.body)
        )
        if direction == "prev" and prev_cursor_clause is not None:
            posts = list(
                db.session.execute(
                    posts_query.filter(*base_filters, prev_cursor_clause)
                    .order_by(Post.created_at.asc(), Post.id.asc())
                    .limit(ARCHIVE_PER_PAGE)
                )
                .scalars()
                .unique()
                .all()
            )
            posts.reverse()
        else:
            if next_cursor_clause is not None:
                posts_query = posts_query.filter(*base_filters, next_cursor_clause)
            else:
                posts_query = posts_query.filter(*base_filters)
            posts = list(
                db.session.execute(
                    posts_query.order_by(Post.created_at.desc(), Post.id.desc()).limit(
                        ARCHIVE_PER_PAGE
                    )
                )
                .scalars()
                .unique()
                .all()
            )

        has_prev = False
        has_next = False
        if posts:
            first = posts[0]
            last = posts[-1]
            has_prev = (
                db.session.execute(
                    select(Post.id)
                    .filter(
                        *base_filters,
                        or_(
                            Post.created_at > first.created_at,
                            and_(Post.created_at == first.created_at, Post.id > first.id),
                        ),
                    )
                    .limit(1)
                ).first()
                is not None
            )
            has_next = (
                db.session.execute(
                    select(Post.id)
                    .filter(
                        *base_filters,
                        or_(
                            Post.created_at < last.created_at,
                            and_(Post.created_at == last.created_at, Post.id < last.id),
                        ),
                    )
                    .limit(1)
                ).first()
                is not None
            )

        archive_data: dict[int, dict[int, list[Post]]] = {}
        for p in posts:
            p_year = p.created_at.year
            p_month = p.created_at.month
            if year_filter and p_year != year_filter:
                continue
            if p_year not in archive_data:
                archive_data[p_year] = {}
            if p_month not in archive_data[p_year]:
                archive_data[p_year][p_month] = []
            archive_data[p_year][p_month].append(p)

        tags, tag_counts = _get_cached_tags_and_counts()

        next_cursor = (
            f"{posts[-1].created_at.isoformat()}|{posts[-1].id}" if posts and has_next else None
        )
        prev_cursor = (
            f"{posts[0].created_at.isoformat()}|{posts[0].id}" if posts and has_prev else None
        )

        pagination_info = {
            "has_next": has_next,
            "has_prev": has_prev,
            "next_cursor": next_cursor,
            "prev_cursor": prev_cursor,
            "current_year": year_filter,
            "available_years": available_years,
        }

        return render_template(
            "archive.html",
            archive_data=archive_data,
            tags=tags,
            tag_counts=tag_counts,
            pagination=pagination_info,
        )

    @public.route("/page/<slug>")
    @limiter.limit("60 per minute")
    def page(slug) -> ResponseReturnValue:
        """Static content page."""
        from app.models import Page

        page_obj = db.session.execute(
            select(Page).filter_by(slug=slug, published=True)
        ).scalar_one_or_none()
        if not page_obj:
            abort(404)
        return render_page(page_obj)

    @public.route("/tag/<slug>")
    @limiter.limit("60 per minute")
    def tag(slug) -> ResponseReturnValue:
        """Posts filtered by tag with pagination."""
        tag_obj = db.session.execute(select(Tag).filter_by(slug=slug)).scalar_one_or_none()
        if not tag_obj:
            abort(404)
        page_num = request.args.get("page", 1, type=int)
        pagination = db.paginate(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .filter(Post.published, Post.tags.any(Tag.id == tag_obj.id))
            .order_by(Post.created_at.desc()),
            page=page_num,
            per_page=POSTS_PER_PAGE,
            error_out=False,
        )
        total_posts = pagination.total
        tags, tag_counts = _get_cached_tags_and_counts()
        return render_template(
            "tag.html",
            tag=tag_obj,
            posts=pagination.items,
            pagination=pagination,
            tags=tags,
            tag_counts=tag_counts,
            total_posts=total_posts,
        )

    @public.route("/search")
    @limiter.limit("20 per minute")
    def search() -> ResponseReturnValue:
        """Full-text search for published posts."""
        query = request.args.get("q", "", type=str)[:200].strip()
        page_num = request.args.get("page", 1, type=int)

        if not query:
            return redirect("/")

        tags, tag_counts = _get_cached_tags_and_counts()

        post_results = _fts_search(query)
        if post_results:
            if not all(isinstance(r, tuple) and len(r) == 2 for r in post_results):
                logging.warning("FTS returned invalid results: %s", post_results)
                post_results = []
            post_ids = [pid for pid, _ in post_results]
            pagination = db.paginate(
                select(Post)
                .options(joinedload(cast(QueryableAttribute, Post.tags)))
                .filter(Post.published, Post.id.in_(post_ids))
                .order_by(case({pid: rank for pid, rank in post_results}, value=Post.id)),
                page=page_num,
                per_page=POSTS_PER_PAGE,
                error_out=False,
            )
        else:
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            search_term = f"%{escaped}%"
            pagination = db.paginate(
                select(Post)
                .options(joinedload(cast(QueryableAttribute, Post.tags)))
                .filter(
                    Post.published,
                    or_(
                        Post.title.ilike(search_term, escape="\\"),
                        Post.body.ilike(search_term, escape="\\"),
                        Post.summary.ilike(search_term, escape="\\"),
                    ),
                )
                .order_by(Post.created_at.desc())
                .limit(FTS_RESULT_LIMIT),
                page=page_num,
                per_page=POSTS_PER_PAGE,
                error_out=False,
            )

        snippets = get_search_snippets(list(pagination.items), query)
        did_you_mean = None
        if not pagination.items:
            indexed_terms = get_indexed_terms()
            did_you_mean = get_did_you_mean(query, indexed_terms)
        return render_template(
            "search.html",
            query=query,
            posts=pagination.items,
            pagination=pagination,
            tags=tags,
            tag_counts=tag_counts,
            search_snippets=snippets,
            did_you_mean=did_you_mean,
        )

    @public.route("/search/suggest")
    @limiter.limit("20 per minute")
    def search_suggest() -> ResponseReturnValue:
        """Public live-search suggestions for the navbar."""
        query = request.args.get("q", "", type=str)[:200].strip()
        if not query:
            return jsonify({"suggestions": []})

        post_results = _fts_search(query)
        if post_results:
            if not all(isinstance(r, tuple) and len(r) == 2 for r in post_results):
                logging.warning("FTS returned invalid results: %s", post_results)
                post_results = []
            post_ids = [pid for pid, _ in post_results[:5]]
        else:
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            search_term = f"%{escaped}%"
            post_ids = [
                pid
                for (pid,) in db.session.execute(
                    select(Post.id)
                    .filter(
                        Post.published,
                        or_(
                            Post.title.ilike(search_term, escape="\\"),
                            Post.summary.ilike(search_term, escape="\\"),
                        ),
                    )
                    .order_by(Post.created_at.desc())
                    .limit(5)
                ).all()
            ]

        if not post_ids:
            return jsonify({"suggestions": []})

        posts = db.session.execute(
            select(Post.id, Post.title, Post.slug, Post.summary).filter(
                Post.published.is_(True), Post.id.in_(post_ids)
            )
        ).all()
        by_id = {p.id: p for p in posts}
        ordered_posts = [by_id[post_id] for post_id in post_ids if post_id in by_id]

        suggestions = [
            {
                "title": p.title,
                "slug": p.slug,
                "summary": (p.summary or "")[:120],
            }
            for p in ordered_posts
        ]
        return jsonify({"suggestions": suggestions})

    @public.route("/series/<slug>")
    @limiter.limit("60 per minute")
    def series_view(slug) -> ResponseReturnValue:
        """View a series and all its posts in order."""
        series = db.session.execute(select(Series).filter_by(slug=slug)).scalar_one_or_none()
        if not series:
            abort(404)

        series_posts = (
            db.session.execute(
                select(PostSeries)
                .options(joinedload(PostSeries.post))  # type: ignore[arg-type]  # type cast not needed for PostSeries
                .filter_by(series_id=series.id)
                .order_by(PostSeries.order_index)
            )
            .scalars()
            .unique()
            .all()
        )

        posts = [sp.post for sp in series_posts if sp.post and sp.post.published]

        return render_template(
            "series.html",
            series=series,
            posts=posts,
        )
