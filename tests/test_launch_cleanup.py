import json

import pytest
from click.testing import CliRunner
from sqlalchemy import event, func, select, text

from app.models import (
    Comment,
    NewsletterDelivery,
    PageView,
    Post,
    PostRevision,
    ShareEvent,
    Subscriber,
    Tag,
    User,
)
from app.search import sync_fts
from app.utils import utc_now
from devlog_cli.main import main


def _user(db, username, *, is_admin=False, email=None):
    user = User(username=username, is_admin=is_admin, email=email)
    user.set_password("test-password-123")
    db.session.add(user)
    db.session.commit()
    return user


def _post(db, title, slug, *, author=None, tags=None, published=True):
    post = Post(
        title=title,
        slug=slug,
        body=f"Body for {slug}",
        summary=f"Summary for {slug}",
        published=published,
        published_at=utc_now() if published else None,
        author=author,
        tags=tags or [],
    )
    db.session.add(post)
    db.session.commit()
    sync_fts(post.id, post.title, post.body, post.summary, post.published)
    db.session.commit()
    return post


def _row_count(db, model):
    return db.session.scalar(select(func.count()).select_from(model))


def _fts_rows(db):
    return {row[0] for row in db.session.execute(text("SELECT rowid FROM posts_fts")).all()}


def test_dry_run_lists_exact_seed_rows_and_changes_nothing(app, db):
    from app.services.launch_cleanup import cleanup_launch_data

    author1 = _user(db, "author1")
    author2 = _user(db, "author2", email="writer@example.com")
    real_post = _post(db, "Real post", "real-post", author=author2)
    sample1 = _post(db, "Sample Post 1: Testing the Blog", "sample-post-1")
    sample2 = _post(db, "Sample Post 2: Testing the Blog", "sample-post-2", published=False)
    mismatch = _post(db, "Sample Post 3: Testing the Blog", "sample-post-4")
    db.session.add_all(
        [
            Subscriber(email="subscriber1@example.com", confirmed=True),
            Subscriber(email="subscriber20@example.com", confirmed=False),
            Subscriber(email="member@example.com", confirmed=True),
            PageView(post_id=real_post.id, referrer="https://example.test/"),
            PageView(post_id=sample1.id, referrer="https://example.test/"),
        ]
    )
    db.session.commit()

    before_posts = _row_count(db, Post)
    before_users = _row_count(db, User)
    before_subscribers = _row_count(db, Subscriber)
    before_views = _row_count(db, PageView)
    before_fts = _fts_rows(db)
    result = cleanup_launch_data()

    assert result.ok
    assert result.details["applied"] is False
    assert result.details["posts"]["items"] == [
        {"id": sample1.id, "title": sample1.title, "slug": sample1.slug},
        {"id": sample2.id, "title": sample2.title, "slug": sample2.slug},
    ]
    assert result.details["users"]["items"] == [{"id": author1.id, "username": "author1"}]
    assert result.details["users"]["skipped"][0]["username"] == "author2"
    assert result.details["subscribers"]["items"] == [
        {
            "id": db.session.scalar(
                select(Subscriber.id).where(Subscriber.email == "subscriber1@example.com")
            ),
            "email": "subscriber1@example.com",
        },
        {
            "id": db.session.scalar(
                select(Subscriber.id).where(Subscriber.email == "subscriber20@example.com")
            ),
            "email": "subscriber20@example.com",
        },
    ]
    assert result.details["page_views"]["available_count"] == 2
    assert result.details["page_views"]["removed_with_posts_items"] == [
        {
            "id": db.session.scalar(select(PageView.id).where(PageView.post_id == sample1.id)),
            "post_id": sample1.id,
        }
    ]
    assert result.details["page_views"]["global_clear_selected"] is False
    assert "apply was not run" in result.summary
    assert _row_count(db, Post) == before_posts
    assert _row_count(db, User) == before_users
    assert _row_count(db, Subscriber) == before_subscribers
    assert _row_count(db, PageView) == before_views
    assert _fts_rows(db) == before_fts
    assert db.session.get(Post, mismatch.id) is not None


def test_apply_removes_only_seed_rows_and_is_idempotent(app, db):
    from app.services.launch_cleanup import cleanup_launch_data

    author1 = _user(db, "author1")
    author2 = _user(db, "author2", email="writer@example.com")
    author3 = _user(db, "author3", is_admin=True)
    orphan_tag = Tag(name="seed-only", slug="seed-only")
    shared_tag = Tag(name="shared", slug="shared")
    db.session.add_all([orphan_tag, shared_tag])
    db.session.commit()
    sample = _post(
        db,
        "Sample Post 1: Testing the Blog",
        "sample-post-1",
        tags=[orphan_tag, shared_tag],
    )
    mismatched = _post(db, "Sample Post 2: Testing the Blog", "sample-post-22")
    real_post = _post(db, "Real post", "real-post", author=author2, tags=[shared_tag])
    db.session.add_all(
        [
            Subscriber(email="subscriber1@example.com", confirmed=True),
            Subscriber(email="real@example.com", confirmed=True),
            Comment(
                post_id=sample.id,
                author_name="Visitor",
                author_email="visitor@example.com",
                content="Sample comment",
            ),
            PostRevision(
                post_id=sample.id,
                title=sample.title,
                slug=sample.slug,
                body=sample.body,
            ),
            PageView(post_id=sample.id, referrer="https://example.test/sample"),
            PageView(post_id=real_post.id, referrer="https://example.test/real"),
            ShareEvent(post_id=sample.id, platform="test"),
        ]
    )
    db.session.commit()
    seed_view_id = db.session.scalar(select(PageView.id).where(PageView.post_id == sample.id))
    real_view_id = db.session.scalar(select(PageView.id).where(PageView.post_id == real_post.id))
    assert sample.id in _fts_rows(db)
    assert real_post.id in _fts_rows(db)

    result = cleanup_launch_data(apply=True)

    assert result.ok and result.details["applied"] is True
    assert result.details["posts"]["deleted_count"] == 1
    assert result.details["users"]["deleted_count"] == 1
    assert result.details["users"]["skipped_count"] == 2
    assert {entry["username"] for entry in result.details["users"]["skipped"]} == {
        "author2",
        "author3",
    }
    assert result.details["orphan_tags"]["deleted_count"] == 1
    assert db.session.get(Post, sample.id) is None
    assert db.session.get(Post, mismatched.id) is not None
    assert db.session.get(Post, real_post.id) is not None
    assert db.session.get(User, author1.id) is None
    assert db.session.get(User, author2.id) is not None
    assert db.session.get(User, author3.id) is not None
    assert (
        db.session.scalar(
            select(Subscriber.id).where(Subscriber.email == "subscriber1@example.com")
        )
        is None
    )
    assert (
        db.session.scalar(select(Subscriber.id).where(Subscriber.email == "real@example.com"))
        is not None
    )
    assert db.session.get(Tag, orphan_tag.id) is None
    retained_shared_tag = db.session.get(Tag, shared_tag.id)
    assert retained_shared_tag is not None
    assert real_post in retained_shared_tag.posts
    assert _row_count(db, Comment) == 0
    assert _row_count(db, PostRevision) == 0
    assert _row_count(db, ShareEvent) == 0
    assert db.session.get(PageView, seed_view_id) is None
    assert db.session.get(PageView, real_view_id) is not None
    assert sample.id not in _fts_rows(db)
    assert real_post.id in _fts_rows(db)

    second = cleanup_launch_data(apply=True)
    assert second.details["posts"]["deleted_count"] == 0
    assert second.details["users"]["deleted_count"] == 0
    assert second.details["subscribers"]["deleted_count"] == 0
    assert second.details["orphan_tags"]["deleted_count"] == 0
    assert db.session.get(Post, real_post.id) is not None


def test_seeded_user_referenced_by_comment_email_is_skipped(app, db):
    from app.services.launch_cleanup import cleanup_launch_data

    author = _user(db, "author1", email="commenter@example.com")
    post = _post(db, "Real post", "real-post")
    db.session.add(
        Comment(
            post_id=post.id,
            author_name="Visitor",
            author_email=author.email,
            content="Existing comment",
        )
    )
    db.session.commit()

    result = cleanup_launch_data(apply=True)

    assert result.details["users"]["deleted_count"] == 0
    assert result.details["users"]["skipped"][0]["username"] == "author1"
    assert result.details["users"]["skipped"][0]["references"] == [
        {"table": "comments", "column": "author_email", "count": 1}
    ]
    assert db.session.get(User, author.id) is not None


def test_clear_analytics_is_opt_in_and_clears_pageviews_only(app, db):
    from app.services.launch_cleanup import cleanup_launch_data

    post = _post(db, "Real post", "real-post")
    db.session.add_all(
        [
            PageView(post_id=post.id, referrer="one"),
            PageView(post_id=post.id, referrer="two"),
            ShareEvent(post_id=post.id, platform="test"),
        ]
    )
    db.session.commit()

    preview = cleanup_launch_data()
    assert preview.details["page_views"]["available_count"] == 2
    assert preview.details["page_views"]["global_clear_selected"] is False
    assert _row_count(db, PageView) == 2

    selected = cleanup_launch_data(clear_analytics=True)
    assert selected.details["page_views"]["global_clear_selected"] is True
    assert selected.details["page_views"]["global_clear_count"] == 2
    assert _row_count(db, PageView) == 2

    applied = cleanup_launch_data(apply=True, clear_analytics=True)
    assert applied.details["page_views"]["deleted_count"] == 2
    assert _row_count(db, PageView) == 0
    assert _row_count(db, ShareEvent) == 1


def test_apply_rolls_back_when_flush_fails(app, db):
    from app.services.launch_cleanup import cleanup_launch_data

    sample = _post(db, "Sample Post 1: Testing the Blog", "sample-post-1")
    session = db.session()

    def fail_before_flush(session, flush_context, instances):
        raise RuntimeError("simulated flush failure")

    event.listen(session, "before_flush", fail_before_flush)
    try:
        with pytest.raises(RuntimeError, match="simulated flush failure"):
            cleanup_launch_data(apply=True)
    finally:
        event.remove(session, "before_flush", fail_before_flush)

    assert db.session.get(Post, sample.id) is not None
    assert sample.id in _fts_rows(db)


def test_cli_cleanup_launch_defaults_to_preview_and_renders_json(app, db):
    _post(db, "Sample Post 1: Testing the Blog", "sample-post-1", published=False)
    runner = CliRunner()

    human = runner.invoke(main, ["data", "cleanup-launch"])
    assert human.exit_code == 0
    assert "Dry run only" in human.output
    assert "apply was not run" in human.output
    assert "sample-post-1" in human.output

    json_result = runner.invoke(main, ["--json", "data", "cleanup-launch"])
    assert json_result.exit_code == 0
    payload = json.loads(json_result.output)
    assert payload["ok"] is True
    assert payload["details"]["applied"] is False
    assert payload["details"]["posts"]["items"][0]["slug"] == "sample-post-1"
    assert db.session.scalar(select(Post.id).where(Post.slug == "sample-post-1")) is not None


def test_apply_removes_delivery_rows_for_seed_posts_and_subscribers(app, db):
    from app.services.launch_cleanup import cleanup_launch_data

    seed_post = _post(db, "Sample Post 1: Testing the Blog", "sample-post-1")
    real_post = _post(db, "Real post", "real-post")
    seed_subscriber = Subscriber(email="subscriber1@example.com", confirmed=True)
    real_subscriber = Subscriber(email="member@example.com", confirmed=True)
    db.session.add_all([seed_subscriber, real_subscriber])
    db.session.commit()
    db.session.add_all(
        [
            NewsletterDelivery(post_id=seed_post.id, subscriber_id=seed_subscriber.id),
            NewsletterDelivery(post_id=seed_post.id, subscriber_id=real_subscriber.id),
            NewsletterDelivery(post_id=real_post.id, subscriber_id=seed_subscriber.id),
            NewsletterDelivery(post_id=real_post.id, subscriber_id=real_subscriber.id),
        ]
    )
    db.session.commit()

    result = cleanup_launch_data(apply=True)

    assert result.ok
    assert result.details["posts"]["deleted_count"] == 1
    assert result.details["subscribers"]["deleted_count"] == 1
    remaining = db.session.execute(select(NewsletterDelivery)).scalars().all()
    assert [(row.post_id, row.subscriber_id) for row in remaining] == [
        (real_post.id, real_subscriber.id)
    ]
