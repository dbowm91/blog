"""Posts API endpoints."""

import logging
import os
from typing import Any, cast

from flask import current_app, jsonify, request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import joinedload, QueryableAttribute

from app.extensions import db
from app.models import NewsletterDelivery, Post, Tag, User
from app.utils import utc_now, safe_delete_file, generate_slug
from app.validators import validate_string, validate_boolean, validate_list
from app import limiter
from app.routes.api import api
from app.routes.api.auth import require_api_key, require_scope, scope_allows
from app.cache_invalidation import invalidate_post_caches
from app.services.authors import author_url, default_author_id

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = "20 per minute"
WRITE_LIMIT = "10 per minute"


def _post_to_dict(post: Post) -> dict:
    """Serialize a Post model to a dictionary."""
    data = {
        "id": post.id,
        "title": post.title,
        "slug": post.slug,
        "body": post.body,
        "summary": post.summary,
        "image": post.image,
        "created_at": post.created_at.isoformat() if post.created_at else None,
        "updated_at": post.updated_at.isoformat() if post.updated_at else None,
        "published": post.published,
        "published_at": post.published_at.isoformat() if post.published_at else None,
        "scheduled_publish_at": (
            post.scheduled_publish_at.isoformat() if post.scheduled_publish_at else None
        ),
        "newsletter_sent_at": (
            post.newsletter_sent_at.isoformat() if post.newsletter_sent_at else None
        ),
        "newsletter_attempts": post.newsletter_attempts,
        "tags": [tag.name for tag in cast(list[Tag], post.tags)],
    }
    author = post.author
    if author is not None:
        data["author"] = {
            "username": author.username,
            "name": author.profile_name,
            "url": author_url(author.username),
        }
    else:
        data["author"] = {"username": None, "name": None}
    return data


def _parse_author_id(value: Any) -> tuple[int | None, str | None]:
    """Validate the author id of an API payload.

    Returns:
        A tuple of the author id and an error message.
    """
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, int):
        return None, "author_id must be an integer"
    if db.session.get(User, value) is None:
        return None, "Unknown author"
    return value, None


def _author_scope_error() -> str | None:
    """Return an error message when the token may not set the author."""
    auth_info = getattr(request, "api_auth", None) or {}
    if not scope_allows(auth_info.get("scopes", []), "posts:write"):
        return "Missing scope: posts:write"
    return None


def _validate_tag_names(tags: list[str]) -> tuple[list[str], str | None]:
    """Validate and normalize tag names supplied to the API.

    Returns:
        A tuple of the cleaned tag names and an error message.
    """
    from app.routes.admin.helpers.tags import validate_tag_name

    cleaned: list[str] = []
    for raw in tags:
        name = raw.strip()
        is_valid, error = validate_tag_name(name)
        if not is_valid:
            return [], f"Invalid tag '{name[:60]}': {error}"
        cleaned.append(name)
    return cleaned, None


@api.route("/posts", methods=["GET"])
@require_api_key
@require_scope("posts:read")
@limiter.limit(DEFAULT_LIMIT)
def list_posts() -> Any:
    """List posts with pagination.

    Query params:
        page: Page number (default 1)
        per_page: Items per page (default 20, max 100)
        published: Filter by published status (true/false)

    Returns:
        JSON with posts array and pagination info
    """
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(max(1, request.args.get("per_page", 20, type=int)), 100)
    published_filter = request.args.get("published")

    query = (
        select(Post)
        .options(joinedload(cast(QueryableAttribute, Post.tags)))
        .order_by(Post.created_at.desc())
    )

    if published_filter is not None:
        published_val = published_filter.lower() in ("true", "1", "yes")
        query = query.filter(Post.published == published_val)

    pagination = db.paginate(query, page=page, per_page=per_page, error_out=False)

    return jsonify(
        {
            "posts": [_post_to_dict(p) for p in pagination.items],
            "total": pagination.total,
            "pages": pagination.pages,
            "page": page,
            "per_page": per_page,
        }
    )


@api.route("/posts/<int:post_id>", methods=["GET"])
@require_api_key
@require_scope("posts:read")
@limiter.limit(DEFAULT_LIMIT)
def get_post(post_id: int) -> Any:
    """Get a single post by ID.

    Returns:
        JSON with post data or 404 error
    """
    post = (
        db.session.execute(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .filter(Post.id == post_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if not post:
        return jsonify({"error": "Post not found"}), 404

    return jsonify(_post_to_dict(post))


@api.route("/posts", methods=["POST"])
@require_api_key
@require_scope("posts:write")
@limiter.limit(WRITE_LIMIT)
def create_post() -> Any:
    """Create a new post.

    JSON body:
        title: Post title (required)
        slug: URL slug (optional, auto-generated if not provided)
        body: Post content (required)
        summary: Post summary (optional)
        image: Image filename (optional)
        published: Published status (default false)
        tags: List of tag names (optional)
        author_id: Id of the author (optional, requires posts:write)

    Returns:
        JSON with created post data
    """
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON body"}), 400

    title = data.get("title")
    if not title:
        return jsonify({"error": "title is required"}), 400
    title, err = validate_string(title, 200, "title")
    if err:
        return jsonify({"error": err}), 400

    body = data.get("body")
    if not body:
        return jsonify({"error": "body is required"}), 400
    body, err = validate_string(body, 50000, "body")
    if err:
        return jsonify({"error": err}), 400

    slug = data.get("slug")
    if slug is not None:
        slug, err = validate_string(slug, 100, "slug")
        if err:
            return jsonify({"error": err}), 400
        if slug:
            slug = generate_slug(slug)

    if not slug:
        slug = generate_slug(title)

    from app.routes.admin.helpers.slug import _generate_unique_slug

    slug = _generate_unique_slug(Post, title, slug=slug)

    summary = data.get("summary", "")
    if summary is not None:
        summary, err = validate_string(summary, 500, "summary")
        if err:
            return jsonify({"error": err}), 400
    else:
        summary = ""

    image = data.get("image")
    if image is not None:
        image, err = validate_string(image, 200, "image")
        if err:
            return jsonify({"error": err}), 400

    published = data.get("published", False)
    published, err = validate_boolean(published, "published")
    if err:
        return jsonify({"error": err}), 400

    if "author_id" in data:
        scope_error = _author_scope_error()
        if scope_error:
            return jsonify({"error": scope_error}), 403
        author_id, author_error = _parse_author_id(data["author_id"])
        if author_error:
            return jsonify({"error": author_error}), 400
    else:
        author_id = default_author_id()

    post = Post(
        title=title,
        slug=slug,
        body=body,
        summary=summary,
        image=image,
        published=published,
        published_at=utc_now() if published else None,
        author_id=author_id,
    )

    tags = data.get("tags")
    if tags is not None:
        tag_list, err = validate_list(tags, "tags", item_type=str)
        if err or tag_list is None:
            return jsonify({"error": err or "tags must be a list"}), 400
        tags, err = _validate_tag_names(tag_list)
        if err:
            return jsonify({"error": err}), 400
    if tags:
        from app.routes.admin.helpers.tags import _get_or_create_tags

        setattr(post, "tags", _get_or_create_tags(tags))

    db.session.add(post)
    db.session.flush()

    from app.search import sync_fts

    if not sync_fts(post.id, post.title, post.body, post.summary, post.published):
        db.session.rollback()
        return jsonify({"error": "Search index unavailable"}), 503

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Duplicate slug or database constraint violation"}), 409
    except OperationalError:
        db.session.rollback()
        return jsonify({"error": "Database operational error"}), 500

    invalidate_post_caches()
    if post.published:
        from app.webhooks import emit_post_publish_event

        emit_post_publish_event(post, False)
    return jsonify(_post_to_dict(post)), 201


@api.route("/posts/<int:post_id>", methods=["PUT"])
@require_api_key
@require_scope("posts:write")
@limiter.limit(WRITE_LIMIT)
def update_post(post_id: int) -> Any:
    """Update an existing post.

    JSON body (all optional):
        title: Post title
        slug: URL slug
        body: Post content
        summary: Post summary
        image: Image filename
        published: Published status
        tags: List of tag names
        author_id: Id of the author (requires posts:write)

    Returns:
        JSON with updated post data or 404 error
    """
    post = (
        db.session.execute(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .filter(Post.id == post_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if not post:
        return jsonify({"error": "Post not found"}), 404

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON body"}), 400

    was_published = post.published

    if "title" in data:
        title, err = validate_string(data["title"], 200, "title")
        if err:
            return jsonify({"error": err}), 400
        post.title = title
    if "slug" in data:
        new_slug, err = validate_string(data["slug"], 100, "slug")
        if err:
            return jsonify({"error": err}), 400
        if new_slug:
            new_slug = generate_slug(new_slug)
        if new_slug != post.slug:
            from app.routes.admin.helpers.slug import _generate_unique_slug

            post.slug = _generate_unique_slug(Post, post.title, slug=new_slug, exclude_id=post_id)
    if "body" in data:
        body, err = validate_string(data["body"], 50000, "body")
        if err:
            return jsonify({"error": err}), 400
        post.body = body
    if "summary" in data:
        summary, err = validate_string(data["summary"], 500, "summary")
        if err:
            return jsonify({"error": err}), 400
        post.summary = summary
    if "image" in data:
        image, err = validate_string(data["image"], 200, "image")
        if err:
            return jsonify({"error": err}), 400
        post.image = image
    if "published" in data:
        published, err = validate_boolean(data["published"], "published")
        if err:
            return jsonify({"error": err}), 400
        post.published = published
        if published and not post.published_at:
            post.published_at = utc_now()
    if "author_id" in data:
        scope_error = _author_scope_error()
        if scope_error:
            return jsonify({"error": scope_error}), 403
        author_id, author_error = _parse_author_id(data["author_id"])
        if author_error:
            return jsonify({"error": author_error}), 400
        post.author_id = author_id

    if "tags" in data:
        tag_names = data["tags"]
        if tag_names is None:
            tag_names = []
        else:
            validated_names, err = validate_list(tag_names, "tags", item_type=str)
            if err or validated_names is None:
                return jsonify({"error": err or "tags must be a list"}), 400
            tag_names, err = _validate_tag_names(validated_names)
            if err:
                return jsonify({"error": err}), 400

        from app.routes.admin.helpers.tags import _cleanup_orphan_tags, _get_or_create_tags

        setattr(post, "tags", _get_or_create_tags(tag_names))
        _cleanup_orphan_tags()

    from app.search import sync_fts

    if not sync_fts(post.id, post.title, post.body, post.summary, post.published):
        db.session.rollback()
        return jsonify({"error": "Search index unavailable"}), 503

    response_data = _post_to_dict(post)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Duplicate slug or database constraint violation"}), 409
    except OperationalError:
        db.session.rollback()
        return jsonify({"error": "Database operational error"}), 500

    invalidate_post_caches()

    from app.webhooks import emit_post_publish_event

    emit_post_publish_event(post, was_published)

    return jsonify(response_data)


@api.route("/posts/<int:post_id>", methods=["DELETE"])
@require_api_key
@require_scope("posts:write")
@limiter.limit(WRITE_LIMIT)
def delete_post(post_id: int) -> Any:
    """Delete a post.

    Returns:
        JSON with success message or 404 error
    """
    post = (
        db.session.execute(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .filter(Post.id == post_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if not post:
        return jsonify({"error": "Post not found"}), 404

    old_image = post.image
    list(post.tags)

    db.session.execute(delete(NewsletterDelivery).where(NewsletterDelivery.post_id == post_id))
    db.session.delete(post)
    from app.routes.admin.helpers.tags import _cleanup_orphan_tags

    _cleanup_orphan_tags()
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Database constraint violation"}), 409
    except OperationalError:
        db.session.rollback()
        return jsonify({"error": "Database operational error"}), 500

    invalidate_post_caches()

    if old_image:
        safe_delete_file(
            os.path.join(current_app.config["UPLOAD_FOLDER"], old_image),
            allowed_root=current_app.config["UPLOAD_FOLDER"],
        )

    from app.search import remove_fts

    if remove_fts(post_id):
        try:
            db.session.commit()
        except (IntegrityError, OperationalError) as e:
            db.session.rollback()
            logger.warning("Failed to commit FTS removal for post %s: %s", post_id, e)

    return jsonify({"message": "Post deleted successfully"})
