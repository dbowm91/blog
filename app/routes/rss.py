from flask import Blueprint, Response, request, current_app, abort
from typing import Any, cast
from sqlalchemy import select
from sqlalchemy.orm import joinedload, QueryableAttribute
from app.models import Post, Tag, Series, PostSeries
from app.extensions import db
from app import cache as flask_cache
from app.config import APP_TITLE, APP_DESCRIPTION, BASE_URL, AUTHOR_NAME
from app.utils import xml_escape, utc_now
from app.markdown_renderer import FEED_EXTENSIONS, render_markdown
import re
import hashlib
from datetime import datetime, timezone
from email.utils import format_datetime

_MARKDOWN_RE = re.compile(r"[#*_`~\[\]|]+")

rss = Blueprint("rss", __name__)


def _strip_markdown(text: str) -> str:
    return _MARKDOWN_RE.sub("", text)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso_utc(value: datetime) -> str:
    return _as_utc(value).isoformat().replace("+00:00", "Z")


def _rfc822(value: datetime) -> str:
    return format_datetime(_as_utc(value), usegmt=True)


def _generate_etag(posts: list[Any], feed_type: str = "rss") -> str:
    """Generate ETag from post metadata and tags."""
    parts = []
    for p in posts:
        timestamp = int((p.updated_at or p.created_at).timestamp())
        tag_names = ",".join(sorted(tag.name for tag in cast(list[Any], p.tags)))
        parts.append(f"{p.id}:{timestamp}:{p.title}:{p.slug}:{tag_names}")
    content = "|".join(parts)
    return hashlib.md5(content.encode()).hexdigest() + f"_{feed_type}"


def _get_feed_posts(limit: int = 20) -> tuple[list[Post], str]:
    """Get posts for feed with conditional GET support.

    Returns (posts, etag) tuple.
    """
    posts = (
        db.session.execute(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .filter_by(published=True)
            .order_by(Post.published_at.desc().nullslast(), Post.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .unique()
        .all()
    )
    etag = _generate_etag(list(posts))
    return list(posts), etag


@flask_cache.cached(timeout=300, key_prefix="atom_feed_posts")
def _get_cached_atom_posts(limit: int = 20) -> list[Post]:
    """Cached version for Atom feed."""
    posts, _ = _get_feed_posts(limit)
    return posts


@flask_cache.cached(timeout=300, key_prefix="rss_feed_posts")
def _get_cached_rss_posts(limit: int = 20) -> list[Post]:
    """Cached version for RSS feed."""
    posts, _ = _get_feed_posts(limit)
    return posts


@flask_cache.cached(timeout=300, key_prefix="json_feed_posts")
def _get_cached_json_posts(limit: int = 20) -> list[Post]:
    """Cached version for JSON feed."""
    posts, _ = _get_feed_posts(limit)
    return posts


def _get_rss_feed_posts(limit: int = 20) -> list[Post]:
    """Get posts for RSS feed with caching."""
    if current_app.testing:
        return _get_feed_posts()[0]
    return _get_cached_rss_posts(limit)


def _get_json_feed_posts(limit: int = 20) -> list[Post]:
    """Get posts for JSON feed with caching."""
    if current_app.testing:
        return _get_feed_posts()[0]
    return _get_cached_json_posts(limit)


def _add_cache_headers(response: Any, etag: str, is_feed: bool = True) -> Any:
    """Add cache headers to feed response."""
    response.headers["ETag"] = f'"{etag}"'
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    """Check whether an If-None-Match header matches the feed ETag."""
    if not if_none_match:
        return False
    for candidate in if_none_match.split(","):
        candidate = candidate.strip()
        if not candidate:
            continue
        if candidate == "*":
            return True
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate.strip('"') == etag:
            return True
    return False


def _not_modified(etag: str) -> Response:
    """Return a 304 response that keeps the feed validators."""
    return _add_cache_headers(Response(status=304), etag)


def invalidate_rss_cache() -> None:
    """Invalidate RSS feed cache."""
    flask_cache.delete("rss_feed_posts")
    flask_cache.delete("atom_feed_posts")
    flask_cache.delete("json_feed_posts")


def _get_tag_posts(tag_slug: str, limit: int = 20) -> tuple[list[Post], str]:
    """Get posts for a specific tag feed.

    Returns (posts, etag) tuple.
    """
    tag_obj = db.session.execute(select(Tag).filter_by(slug=tag_slug)).scalar_one_or_none()
    if not tag_obj:
        abort(404)

    posts = (
        db.session.execute(
            select(Post)
            .options(joinedload(cast(QueryableAttribute, Post.tags)))
            .filter_by(published=True)
            .filter(Post.tags.any(Tag.id == tag_obj.id))
            .order_by(Post.published_at.desc().nullslast(), Post.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .unique()
        .all()
    )
    etag = _generate_etag(list(posts), f"tag_{tag_slug}_{tag_obj.name}")
    return list(posts), etag


def _get_series_posts(series_slug: str, limit: int = 20) -> tuple[list[Post], str]:
    """Get published posts for a specific series in order.

    Returns (posts, etag) tuple.
    """
    series_obj = db.session.execute(select(Series).filter_by(slug=series_slug)).scalar_one_or_none()
    if not series_obj:
        abort(404)

    series_posts = (
        db.session.execute(
            select(PostSeries)
            .options(joinedload(cast("QueryableAttribute[Any]", PostSeries.post)))
            .filter_by(series_id=series_obj.id)
            .order_by(PostSeries.order_index)
        )
        .scalars()
        .unique()
        .all()
    )
    posts = [cast(Post, sp.post) for sp in series_posts if sp.post and sp.post.published][:limit]
    etag = _generate_etag(posts, f"series_{series_slug}_{series_obj.name}")
    return posts, etag


def _render_tag_feed_header(tag_slug: str, tag_name: str, feed_type: str, updated: datetime) -> str:
    """Render feed header for tag-specific feed."""
    feed_id = xml_escape(f"{BASE_URL}/tag/{tag_slug}/{feed_type}")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>{feed_id}</id>
  <title>{xml_escape(f"Posts tagged #{tag_name}")} - {xml_escape(APP_TITLE)}</title>
  <subtitle>{xml_escape(f"All posts tagged with #{tag_name}")}</subtitle>
  <updated>{_iso_utc(updated)}</updated>
  <link href="{xml_escape(BASE_URL)}" rel="alternate"/>
  <link href="{feed_id}" rel="self" type="application/atom+xml"/>
  <author>
    <name>{xml_escape(AUTHOR_NAME or "admin")}</name>
  </author>"""


def _render_series_feed_header(
    series_slug: str, series_name: str, feed_type: str, updated: datetime
) -> str:
    """Render feed header for series-specific feed."""
    feed_id = xml_escape(f"{BASE_URL}/series/{series_slug}/{feed_type}")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>{feed_id}</id>
  <title>{xml_escape(series_name)} - {xml_escape(APP_TITLE)}</title>
  <subtitle>{xml_escape(f"Posts in the {series_name} series")}</subtitle>
  <updated>{_iso_utc(updated)}</updated>
  <link href="{xml_escape(BASE_URL)}" rel="alternate"/>
  <link href="{feed_id}" rel="self" type="application/atom+xml"/>
  <author>
    <name>{xml_escape(AUTHOR_NAME or "admin")}</name>
  </author>"""


@rss.route("/tag/<slug>/atom")
def tag_atom_feed(slug: str) -> Any:
    """Atom 1.0 feed for a specific tag."""
    posts, etag = _get_tag_posts(slug)

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    tag_obj = db.session.execute(select(Tag).filter_by(slug=slug)).scalar_one()
    feed_updated = utc_now()
    if posts:
        feed_updated = max(post.updated_at or post.created_at for post in posts)

    entries = []
    for post in posts:
        post_link = f"{BASE_URL}/post/{post.slug}"
        post_id = xml_escape(post_link)
        post_title = xml_escape(post.title)
        post_updated = _iso_utc(post.updated_at or post.created_at)
        post_published = _iso_utc(post.published_at or post.created_at)

        content_html = render_markdown(post.body, extensions=FEED_EXTENSIONS)

        categories = "".join(
            f'    <category term="{xml_escape(tag.name)}"/>\n' for tag in cast(list[Any], post.tags)
        )

        entries.append(f"""    <entry>
      <id>{post_id}</id>
      <title>{post_title}</title>
      <link href="{xml_escape(post_link)}"/>
      <updated>{post_updated}</updated>
      <published>{post_published}</published>
      <author>
        <name>{xml_escape(AUTHOR_NAME or "admin")}</name>
      </author>
{categories}      <content type="html">{xml_escape(content_html)}</content>
    </entry>""")

    header = _render_tag_feed_header(slug, tag_obj.name, "atom", feed_updated)
    xml = f"""{header}
{"".join(entries)}
</feed>"""

    response = Response(xml, mimetype="application/atom+xml")
    return _add_cache_headers(response, etag, is_feed=False)


@rss.route("/tag/<slug>/rss")
def tag_rss_feed(slug: str) -> Any:
    """RSS 2.0 feed for a specific tag."""
    posts, etag = _get_tag_posts(slug)

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    tag_obj = db.session.execute(select(Tag).filter_by(slug=slug)).scalar_one()
    feed_updated = _rfc822(utc_now())
    if posts:
        latest = max(post.updated_at or post.created_at for post in posts)
        feed_updated = _rfc822(latest)

    items = []
    for post in posts:
        item = _render_post_item(post)
        categories = "".join(
            f"        <category>{xml_escape(tag)}</category>\n" for tag in item["tags"]
        )
        items.append(f"""  <item>
    <title>{xml_escape(item["title"])}</title>
    <link>{xml_escape(item["link"])}</link>
    <guid isPermaLink="false">{xml_escape(item["slug"])}</guid>
    <pubDate>{xml_escape(item["published_rfc822"])}</pubDate>
    <updated>{xml_escape(item["updated"])}</updated>
{categories}    <description>{xml_escape(_strip_markdown(item["content_html"][:500]))}</description>
    <content:encoded><![CDATA[{item["content_html"]}]]></content:encoded>
  </item>""")

    tag_feed_url = f"{BASE_URL}/tag/{slug}/rss"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>{xml_escape(f"#{tag_obj.name}")} - {xml_escape(APP_TITLE)}</title>
    <link>{xml_escape(BASE_URL)}</link>
    <description>{xml_escape(f"Posts tagged with #{tag_obj.name}")}</description>
    <language>en-us</language>
    <lastBuildDate>{xml_escape(feed_updated)}</lastBuildDate>
    <atom:link href="{xml_escape(tag_feed_url)}" rel="self" type="application/rss+xml"/>
    <managingEditor>{xml_escape(AUTHOR_NAME or "admin")}</managingEditor>
    <generator>Blog CMS</generator>
{"".join(items)}
  </channel>
</rss>"""

    response = Response(xml, mimetype="application/rss+xml")
    return _add_cache_headers(response, etag)


@rss.route("/tag/<slug>/json")
def tag_json_feed(slug: str) -> Any:
    """JSON Feed for a specific tag."""
    posts, etag = _get_tag_posts(slug)

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    tag_obj = db.session.execute(select(Tag).filter_by(slug=slug)).scalar_one()

    items = []
    for post in posts:
        item = _render_post_item(post)
        items.append(
            {
                "id": item["slug"],
                "title": item["title"],
                "url": item["link"],
                "date_published": item["published"],
                "date_modified": item["updated"],
                "content_html": item["content_html"],
                "tags": item["tags"],
            }
        )

    import json

    tag_feed_url = f"{BASE_URL}/tag/{slug}/json"
    feed = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": f"#{tag_obj.name} - {APP_TITLE}",
        "home_page_url": BASE_URL,
        "feed_url": tag_feed_url,
        "description": f"Posts tagged with #{tag_obj.name}",
        "authors": [{"name": AUTHOR_NAME or "admin"}],
        "language": "en-us",
        "items": items,
    }

    response = Response(json.dumps(feed, ensure_ascii=False), mimetype="application/feed+json")
    return _add_cache_headers(response, etag)


@rss.route("/series/<slug>/atom")
def series_atom_feed(slug: str) -> Any:
    """Atom 1.0 feed for a specific series."""
    posts, etag = _get_series_posts(slug)

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    series_obj = db.session.execute(select(Series).filter_by(slug=slug)).scalar_one()
    feed_updated = utc_now()
    if posts:
        feed_updated = max(post.updated_at or post.created_at for post in posts)

    entries = []
    for post in posts:
        post_link = f"{BASE_URL}/post/{post.slug}"
        post_id = xml_escape(post_link)
        post_title = xml_escape(post.title)
        post_updated = _iso_utc(post.updated_at or post.created_at)
        post_published = _iso_utc(post.published_at or post.created_at)

        content_html = render_markdown(post.body, extensions=FEED_EXTENSIONS)

        categories = "".join(
            f'    <category term="{xml_escape(tag.name)}"/>\n' for tag in cast(list[Any], post.tags)
        )

        entries.append(f"""    <entry>
      <id>{post_id}</id>
      <title>{post_title}</title>
      <link href="{xml_escape(post_link)}"/>
      <updated>{post_updated}</updated>
      <published>{post_published}</published>
      <author>
        <name>{xml_escape(AUTHOR_NAME or "admin")}</name>
      </author>
{categories}      <content type="html">{xml_escape(content_html)}</content>
    </entry>""")

    header = _render_series_feed_header(slug, series_obj.name, "atom", feed_updated)
    xml = f"""{header}
{"".join(entries)}
</feed>"""

    response = Response(xml, mimetype="application/atom+xml")
    return _add_cache_headers(response, etag, is_feed=False)


@rss.route("/series/<slug>/rss")
def series_rss_feed(slug: str) -> Any:
    """RSS 2.0 feed for a specific series."""
    posts, etag = _get_series_posts(slug)

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    series_obj = db.session.execute(select(Series).filter_by(slug=slug)).scalar_one()
    feed_updated = _rfc822(utc_now())
    if posts:
        latest = max(post.updated_at or post.created_at for post in posts)
        feed_updated = _rfc822(latest)

    items = []
    for post in posts:
        item = _render_post_item(post)
        categories = "".join(
            f"        <category>{xml_escape(tag)}</category>\n" for tag in item["tags"]
        )
        items.append(f"""  <item>
    <title>{xml_escape(item["title"])}</title>
    <link>{xml_escape(item["link"])}</link>
    <guid isPermaLink="false">{xml_escape(item["slug"])}</guid>
    <pubDate>{xml_escape(item["published_rfc822"])}</pubDate>
    <updated>{xml_escape(item["updated"])}</updated>
{categories}    <description>{xml_escape(_strip_markdown(item["content_html"][:500]))}</description>
    <content:encoded><![CDATA[{item["content_html"]}]]></content:encoded>
  </item>""")

    series_feed_url = f"{BASE_URL}/series/{slug}/rss"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>{xml_escape(series_obj.name)} - {xml_escape(APP_TITLE)}</title>
    <link>{xml_escape(BASE_URL)}</link>
    <description>{xml_escape(f"Posts in the {series_obj.name} series")}</description>
    <language>en-us</language>
    <lastBuildDate>{xml_escape(feed_updated)}</lastBuildDate>
    <atom:link href="{xml_escape(series_feed_url)}" rel="self" type="application/rss+xml"/>
    <managingEditor>{xml_escape(AUTHOR_NAME or "admin")}</managingEditor>
    <generator>Blog CMS</generator>
{"".join(items)}
  </channel>
</rss>"""

    response = Response(xml, mimetype="application/rss+xml")
    return _add_cache_headers(response, etag)


@rss.route("/series/<slug>/json")
def series_json_feed(slug: str) -> Any:
    """JSON Feed for a specific series."""
    posts, etag = _get_series_posts(slug)

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    series_obj = db.session.execute(select(Series).filter_by(slug=slug)).scalar_one()

    items = []
    for post in posts:
        item = _render_post_item(post)
        items.append(
            {
                "id": item["slug"],
                "title": item["title"],
                "url": item["link"],
                "date_published": item["published"],
                "date_modified": item["updated"],
                "content_html": item["content_html"],
                "tags": item["tags"],
            }
        )

    import json

    series_feed_url = f"{BASE_URL}/series/{slug}/json"
    feed = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": f"{series_obj.name} - {APP_TITLE}",
        "home_page_url": BASE_URL,
        "feed_url": series_feed_url,
        "description": f"Posts in the {series_obj.name} series",
        "authors": [{"name": AUTHOR_NAME or "admin"}],
        "language": "en-us",
        "items": items,
    }

    response = Response(json.dumps(feed, ensure_ascii=False), mimetype="application/feed+json")
    return _add_cache_headers(response, etag)


@rss.route("/atom")
def atom_feed() -> Any:
    """Atom 1.0 feed implementation."""
    posts = _get_cached_atom_posts()
    etag = _generate_etag(posts, "atom")

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    feed_id = xml_escape(f"{BASE_URL}/atom")
    feed_updated = _iso_utc(utc_now())
    if posts:
        latest = max(post.updated_at or post.created_at for post in posts)
        feed_updated = _iso_utc(latest)

    entries = []
    for post in posts:
        post_link = f"{BASE_URL}/post/{post.slug}"
        post_id = xml_escape(post_link)
        post_title = xml_escape(post.title)
        post_updated = _iso_utc(post.updated_at or post.created_at)
        post_published = _iso_utc(post.published_at or post.created_at)

        content_html = render_markdown(post.body, extensions=FEED_EXTENSIONS)

        categories = "".join(
            f'    <category term="{xml_escape(tag.name)}"/>\n' for tag in cast(list[Any], post.tags)
        )

        entries.append(f"""    <entry>
      <id>{post_id}</id>
      <title>{post_title}</title>
      <link href="{xml_escape(post_link)}"/>
      <updated>{post_updated}</updated>
      <published>{post_published}</published>
      <author>
        <name>{xml_escape(AUTHOR_NAME or "admin")}</name>
      </author>
{categories}      <content type="html">{xml_escape(content_html)}</content>
    </entry>""")

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>{feed_id}</id>
  <title>{xml_escape(APP_TITLE)}</title>
  <subtitle>{xml_escape(APP_DESCRIPTION)}</subtitle>
  <updated>{feed_updated}</updated>
  <link href="{xml_escape(BASE_URL)}" rel="alternate"/>
  <link href="{feed_id}" rel="self" type="application/atom+xml"/>
  <author>
    <name>{xml_escape(AUTHOR_NAME or "admin")}</name>
  </author>
{"".join(entries)}
</feed>"""

    response = Response(xml, mimetype="application/atom+xml")
    return _add_cache_headers(response, etag, is_feed=False)


def _render_post_item(post: Post) -> dict[str, Any]:
    """Render a post item for RSS/JSON feeds."""
    post_link = f"{BASE_URL}/post/{post.slug}"
    content_html = render_markdown(post.body, extensions=FEED_EXTENSIONS)
    return {
        "title": post.title,
        "link": post_link,
        "slug": post.slug,
        "updated": _iso_utc(post.updated_at or post.created_at),
        "published": _iso_utc(post.published_at or post.created_at),
        "published_rfc822": _rfc822(post.published_at or post.created_at),
        "content_html": content_html,
        "tags": [tag.name for tag in cast(list[Any], post.tags)],
    }


@rss.route("/rss")
def rss_feed() -> Any:
    """RSS 2.0 feed implementation."""
    posts = _get_rss_feed_posts()
    etag = _generate_etag(posts, "rss")

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    feed_updated = _rfc822(utc_now())
    if posts:
        latest = max(post.updated_at or post.created_at for post in posts)
        feed_updated = _rfc822(latest)

    items = []
    for post in posts:
        item = _render_post_item(post)
        categories = "".join(
            f"        <category>{xml_escape(tag)}</category>\n" for tag in item["tags"]
        )
        items.append(f"""  <item>
    <title>{xml_escape(item["title"])}</title>
    <link>{xml_escape(item["link"])}</link>
    <guid isPermaLink="false">{xml_escape(item["slug"])}</guid>
    <pubDate>{xml_escape(item["published_rfc822"])}</pubDate>
    <updated>{xml_escape(item["updated"])}</updated>
{categories}    <description>{xml_escape(_strip_markdown(item["content_html"][:500]))}</description>
    <content:encoded><![CDATA[{item["content_html"]}]]></content:encoded>
  </item>""")

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>{xml_escape(APP_TITLE)}</title>
    <link>{xml_escape(BASE_URL)}</link>
    <description>{xml_escape(APP_DESCRIPTION)}</description>
    <language>en-us</language>
    <lastBuildDate>{xml_escape(feed_updated)}</lastBuildDate>
    <atom:link href="{xml_escape(BASE_URL)}/rss" rel="self" type="application/rss+xml"/>
    <managingEditor>{xml_escape(AUTHOR_NAME or "admin")}</managingEditor>
    <generator>Blog CMS</generator>
{"".join(items)}
  </channel>
</rss>"""

    response = Response(xml, mimetype="application/rss+xml")
    return _add_cache_headers(response, etag)


@rss.route("/json")
def json_feed() -> Any:
    """JSON Feed (https://jsonfeed.org) implementation."""
    posts = _get_json_feed_posts()
    etag = _generate_etag(posts, "json")

    if _etag_matches(request.headers.get("If-None-Match"), etag):
        return _not_modified(etag)

    items = []
    for post in posts:
        item = _render_post_item(post)
        items.append(
            {
                "id": item["slug"],
                "title": item["title"],
                "url": item["link"],
                "date_published": item["published"],
                "date_modified": item["updated"],
                "content_html": item["content_html"],
                "tags": item["tags"],
            }
        )

    import json

    feed = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": APP_TITLE,
        "home_page_url": BASE_URL,
        "feed_url": f"{BASE_URL}/json",
        "description": APP_DESCRIPTION,
        "authors": [{"name": AUTHOR_NAME or "admin"}],
        "language": "en-us",
        "items": items,
    }

    response = Response(json.dumps(feed, ensure_ascii=False), mimetype="application/feed+json")
    return _add_cache_headers(response, etag)
