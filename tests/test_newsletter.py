from datetime import timedelta
from unittest.mock import patch, MagicMock
from sqlalchemy import select
from app.models import NewsletterDelivery, Post, Subscriber
from app.utils import utc_now
import pytest

pytestmark = pytest.mark.slow


@pytest.fixture
def csrf_enabled(app):
    original_csrf = app.config.get("CSRF_ENABLED", True)
    original_testing = app.config.get("TESTING", False)
    app.config["CSRF_ENABLED"] = True
    app.config["TESTING"] = False
    try:
        yield
    finally:
        app.config["CSRF_ENABLED"] = original_csrf
        app.config["TESTING"] = original_testing


def test_scheduler_filters_unsent_posts(app, db):
    """Test scheduler only picks up posts without newsletter_sent_at."""
    unsent = Post(
        title="Unsent", slug="unsent", body="Content", published=True, published_at=utc_now()
    )
    sent = Post(
        title="Sent",
        slug="sent",
        body="Content",
        published=True,
        published_at=utc_now(),
        newsletter_sent_at=utc_now(),
    )
    sub = Subscriber(email="sub@example.com", confirmed=True)
    db.session.add_all([unsent, sent, sub])
    db.session.commit()

    # Manually replicate the scheduler query
    posts = (
        db.session.execute(
            select(Post).filter(
                Post.published,
                Post.published_at.isnot(None),
                Post.newsletter_sent_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    slugs = [p.slug for p in posts]
    assert "unsent" in slugs
    assert "sent" not in slugs


def test_scheduler_confirmed_subscriber_filter(app, db):
    """Test scheduler query only includes confirmed, non-unsubscribed subscribers."""
    confirmed = Subscriber(email="confirmed@example.com", confirmed=True)
    unconfirmed = Subscriber(email="unconfirmed@example.com", confirmed=False)
    unsubscribed = Subscriber(email="unsub@example.com", confirmed=True, unsubscribed_at=utc_now())
    db.session.add_all([confirmed, unconfirmed, unsubscribed])
    db.session.commit()

    subs = (
        db.session.execute(
            select(Subscriber)
            .filter_by(confirmed=True)
            .filter(Subscriber.unsubscribed_at.is_(None))
        )
        .scalars()
        .all()
    )
    emails = [s.email for s in subs]
    assert emails == ["confirmed@example.com"]


def test_newsletter_test_endpoint(authenticated_client, db, sample_post):
    """Test POST /admin/newsletter-test works."""
    response = authenticated_client.post("/admin/newsletter-test", follow_redirects=True)
    assert response.status_code == 200


def test_newsletter_test_endpoint_reports_a_failed_send(authenticated_client, db, sample_post):
    """A failed send is not announced as success."""
    with patch("app.routes.admin.newsletter.send_newsletter", return_value=False):
        response = authenticated_client.post(
            "/admin/newsletter-test",
            data={"test_email": "reader@example.com"},
            follow_redirects=True,
        )
    assert response.status_code == 200
    assert b"Failed to send test newsletter" in response.data
    assert b"Test newsletter sent to" not in response.data


def test_newsletter_test_endpoint_reports_a_successful_send(authenticated_client, db, sample_post):
    """A successful send keeps the success message."""
    with patch("app.routes.admin.newsletter.send_newsletter", return_value=True):
        response = authenticated_client.post(
            "/admin/newsletter-test",
            data={"test_email": "reader@example.com"},
            follow_redirects=True,
        )
    assert response.status_code == 200
    assert b"Test newsletter sent to reader@example.com" in response.data


def test_newsletter_reset_endpoint(authenticated_client, db, sample_post):
    """Test POST /admin/newsletter-reset/<id> clears flag."""
    sample_post.newsletter_sent_at = utc_now()
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/newsletter-reset/{sample_post.id}", follow_redirects=True
    )
    assert response.status_code == 200
    assert b"newsletter flag reset" in response.data.lower()


def test_newsletter_returns_false_on_smtp_failure(app, db):
    """Test send_newsletter returns False on SMTP connection failure."""
    from app.email import send_newsletter

    post = Post(
        title="Post", slug="post-fail", body="Content", published=True, published_at=utc_now()
    )
    sub = Subscriber(email="test@example.com", confirmed=True)
    db.session.add_all([post, sub])
    db.session.commit()

    with patch("app.email.render_template", return_value="<html>Mock</html>"):
        with patch("app.email._connect_smtp", return_value=None):
            result = send_newsletter([post], [sub])

    assert result is False


def test_newsletter_returns_true_on_success(app, db):
    """Test send_newsletter returns True when all emails sent successfully."""
    from app.email import send_newsletter

    post = Post(
        title="Post", slug="post-ok", body="Content", published=True, published_at=utc_now()
    )
    sub = Subscriber(email="test@example.com", confirmed=True)
    db.session.add_all([post, sub])
    db.session.commit()

    mock_server = MagicMock()
    with patch("app.email.render_template", return_value="<html>Mock</html>"):
        with patch("app.email._connect_smtp", return_value=mock_server):
            result = send_newsletter([post], [sub])

    assert result is True


def test_newsletter_returns_true_for_empty(app, db):
    """Test send_newsletter returns True (no-op) when no posts or subscribers."""
    from app.email import send_newsletter

    assert send_newsletter([], []) is True
    assert send_newsletter([1], []) is True
    assert send_newsletter([], [1]) is True


def test_newsletter_attempts_skip_after_max(app, db):
    """Test posts with >= max retry attempts are skipped."""
    max_attempts = 5
    exhausted = Post(
        title="Exhausted",
        slug="exhausted",
        body="Content",
        published=True,
        published_at=utc_now(),
        newsletter_attempts=max_attempts,
    )
    fresh = Post(
        title="Fresh",
        slug="fresh",
        body="Content",
        published=True,
        published_at=utc_now(),
        newsletter_attempts=0,
    )
    db.session.add_all([exhausted, fresh])
    db.session.commit()

    posts = (
        db.session.execute(
            select(Post).filter(
                Post.published,
                Post.published_at.isnot(None),
                Post.newsletter_sent_at.is_(None),
                Post.newsletter_attempts < max_attempts,
            )
        )
        .scalars()
        .all()
    )
    slugs = [p.slug for p in posts]
    assert "fresh" in slugs
    assert "exhausted" not in slugs


def test_newsletter_reset_clears_attempts(authenticated_client, db, sample_post):
    """Test newsletter reset also clears attempt count."""
    sample_post.newsletter_sent_at = utc_now()
    sample_post.newsletter_attempts = 3
    db.session.commit()

    authenticated_client.post(f"/admin/newsletter-reset/{sample_post.id}", follow_redirects=True)

    from app.models import Post

    post = db.session.get(Post, sample_post.id)
    assert post.newsletter_attempts == 0
    assert post.newsletter_sent_at is None


def test_newsletter_returns_true_after_reconnect(app, db):
    """Test send_newsletter returns True after successful SMTP reconnection."""
    import smtplib
    from app.email import send_newsletter

    post = Post(
        title="Post", slug="post-reconnect", body="Content", published=True, published_at=utc_now()
    )
    sub = Subscriber(email="test@example.com", confirmed=True)
    db.session.add_all([post, sub])
    db.session.commit()

    mock_server = MagicMock()
    # First call raises disconnect, second succeeds
    mock_server.sendmail.side_effect = [
        smtplib.SMTPServerDisconnected(),
        None,  # retry sendmail succeeds
    ]
    with patch("app.email.render_template", return_value="<html>Mock</html>"):
        with patch("app.email._connect_smtp") as mock_connect:
            mock_connect.return_value = mock_server
            result = send_newsletter([post], [sub])

    assert result is True


def test_unsubscribe_one_click_post_skips_csrf(app, client, db, csrf_enabled):
    sub = Subscriber(email="oneclick@example.com", confirmed=True, token="oneclick-token")
    db.session.add(sub)
    db.session.commit()
    sub_id = sub.id

    response = client.post("/unsubscribe/oneclick-token")

    assert response.status_code == 200
    assert response.mimetype == "text/plain"
    assert response.get_data(as_text=True) == "Unsubscribed"
    db.session.expire_all()
    updated = db.session.get(Subscriber, sub_id)
    assert updated.confirmed is False
    assert updated.unsubscribed_at is not None


def test_unsubscribe_get_keeps_redirect_and_flash(app, client, db, csrf_enabled):
    sub = Subscriber(email="getunsub@example.com", confirmed=True, token="get-unsub-token")
    db.session.add(sub)
    db.session.commit()
    sub_id = sub.id

    response = client.get("/unsubscribe/get-unsub-token", follow_redirects=True)

    assert response.status_code == 200
    assert response.history[0].status_code == 302
    assert b"You have been unsubscribed." in response.data
    db.session.expire_all()
    updated = db.session.get(Subscriber, sub_id)
    assert updated.confirmed is False
    assert updated.unsubscribed_at is not None


def test_other_post_endpoints_still_require_csrf(app, client, db, csrf_enabled):
    response = client.post("/subscribe", data={"email": "csrf-check@example.com"})

    assert response.status_code == 403
    created = db.session.execute(
        select(Subscriber).filter_by(email="csrf-check@example.com")
    ).scalar_one_or_none()
    assert created is None


def test_unsubscribe_invalid_token_post_is_plain_2xx(app, client, csrf_enabled):
    response = client.post("/unsubscribe/not-a-real-token")

    assert response.status_code == 200
    assert response.mimetype == "text/plain"
    assert response.get_data(as_text=True) == "Unsubscribed"


def test_confirm_after_unsubscribe_clears_unsubscribed_at(client, db):
    sub = Subscriber(email="stale@example.com", confirmed=True, token="stale-token")
    db.session.add(sub)
    db.session.commit()
    sub_id = sub.id

    client.get("/unsubscribe/stale-token")
    response = client.get("/confirm/stale-token", follow_redirects=True)

    assert response.status_code == 200
    assert b"Subscription confirmed" in response.data
    db.session.expire_all()
    updated = db.session.get(Subscriber, sub_id)
    assert updated.confirmed is True
    assert updated.unsubscribed_at is None
    assert updated.expires_at is None


def test_confirm_repairs_confirmed_and_unsubscribed_subscriber(client, db):
    sub = Subscriber(
        email="legacy-stale@example.com",
        confirmed=True,
        unsubscribed_at=utc_now(),
        token="legacy-stale-token",
    )
    db.session.add(sub)
    db.session.commit()
    sub_id = sub.id

    response = client.get("/confirm/legacy-stale-token", follow_redirects=True)

    assert response.status_code == 200
    assert b"Subscription confirmed" in response.data
    assert b"Already confirmed." not in response.data
    db.session.expire_all()
    updated = db.session.get(Subscriber, sub_id)
    assert updated.confirmed is True
    assert updated.unsubscribed_at is None


def test_newsletter_reset_removes_delivery_rows(
    authenticated_client, db, sample_post, sample_subscriber
):
    post_id = sample_post.id
    db.session.add(NewsletterDelivery(post_id=post_id, subscriber_id=sample_subscriber.id))
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/newsletter-reset/{post_id}", follow_redirects=True
    )

    assert response.status_code == 200
    assert b"newsletter flag reset" in response.data.lower()
    db.session.expire_all()
    updated_post = db.session.get(Post, post_id)
    assert updated_post.newsletter_sent_at is None
    assert updated_post.newsletter_attempts == 0
    rows = db.session.execute(select(NewsletterDelivery).filter_by(post_id=post_id)).scalars().all()
    assert rows == []


def test_delete_subscriber_removes_delivery_rows(
    authenticated_client, db, sample_post, sample_subscriber
):
    post_id = sample_post.id
    sub_id = sample_subscriber.id
    db.session.add(NewsletterDelivery(post_id=post_id, subscriber_id=sub_id))
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/subscribers/delete/{sub_id}", follow_redirects=True
    )

    assert response.status_code == 200
    db.session.expire_all()
    assert db.session.get(Subscriber, sub_id) is None
    rows = (
        db.session.execute(select(NewsletterDelivery).filter_by(subscriber_id=sub_id))
        .scalars()
        .all()
    )
    assert rows == []


def test_bulk_delete_subscribers_removes_delivery_rows(authenticated_client, db, sample_post):
    post_id = sample_post.id
    deleted = [
        Subscriber(email="bulk-delete-1@example.com", confirmed=True),
        Subscriber(email="bulk-delete-2@example.com", confirmed=True),
    ]
    kept = Subscriber(email="bulk-keep@example.com", confirmed=True)
    db.session.add_all([*deleted, kept])
    db.session.commit()
    deleted_ids = [subscriber.id for subscriber in deleted]
    kept_id = kept.id
    for subscriber_id in [*deleted_ids, kept_id]:
        db.session.add(NewsletterDelivery(post_id=post_id, subscriber_id=subscriber_id))
    db.session.commit()

    response = authenticated_client.post(
        "/admin/subscribers/bulk",
        data={"action": "delete", "sub_ids": [str(value) for value in deleted_ids]},
        follow_redirects=True,
    )

    assert response.status_code == 200
    db.session.expire_all()
    assert db.session.get(Subscriber, deleted_ids[0]) is None
    assert db.session.get(Subscriber, deleted_ids[1]) is None
    assert db.session.get(Subscriber, kept_id) is not None
    remaining = db.session.execute(select(NewsletterDelivery)).scalars().all()
    assert [(row.post_id, row.subscriber_id) for row in remaining] == [(post_id, kept_id)]


def test_api_delete_subscriber_removes_delivery_rows(client, db, sample_post, sample_subscriber):
    post_id = sample_post.id
    sub_id = sample_subscriber.id
    db.session.add(NewsletterDelivery(post_id=post_id, subscriber_id=sub_id))
    db.session.commit()

    response = client.delete(
        f"/api/subscribers/{sub_id}",
        headers={"X-API-Key": "test-api-key-12345"},
    )

    assert response.status_code == 200
    assert response.get_json()["message"] == "Subscriber deleted successfully"
    db.session.expire_all()
    assert db.session.get(Subscriber, sub_id) is None
    rows = (
        db.session.execute(select(NewsletterDelivery).filter_by(subscriber_id=sub_id))
        .scalars()
        .all()
    )
    assert rows == []


def test_api_delete_missing_subscriber_is_still_404(client, db):
    response = client.delete(
        "/api/subscribers/9999",
        headers={"X-API-Key": "test-api-key-12345"},
    )

    assert response.status_code == 404


def test_confirm_expired_token_removes_subscriber_and_deliveries(client, db, sample_post):
    sub = Subscriber(
        email="expired-confirm@example.com",
        confirmed=False,
        token="expired-confirm-token",
        expires_at=utc_now() - timedelta(hours=1),
    )
    db.session.add(sub)
    db.session.commit()
    sub_id = sub.id
    db.session.add(NewsletterDelivery(post_id=sample_post.id, subscriber_id=sub_id))
    db.session.commit()

    response = client.get("/confirm/expired-confirm-token", follow_redirects=True)

    assert response.status_code == 200
    assert b"This confirmation link has expired" in response.data
    db.session.expire_all()
    assert db.session.get(Subscriber, sub_id) is None
    rows = (
        db.session.execute(select(NewsletterDelivery).filter_by(subscriber_id=sub_id))
        .scalars()
        .all()
    )
    assert rows == []


def test_subscribe_resubscribe_race_removes_expired_subscriber_and_deliveries(
    client, db, sample_post, monkeypatch
):
    old_sub = Subscriber(
        email="race@example.com",
        confirmed=False,
        token="old-race-token",
        expires_at=utc_now() - timedelta(hours=1),
    )
    db.session.add(old_sub)
    db.session.commit()
    old_id = old_sub.id
    old_token = old_sub.token
    db.session.add(NewsletterDelivery(post_id=sample_post.id, subscriber_id=old_id))
    db.session.commit()

    real_execute = db.session.execute
    state = {"skipped": False}

    class _MissingResult:
        def scalar_one_or_none(self):
            return None

    def skip_first_subscriber_lookup(statement, *args, **kwargs):
        descriptions = getattr(statement, "column_descriptions", ()) or ()
        entities = [item.get("entity") for item in descriptions if isinstance(item, dict)]
        if not state["skipped"] and Subscriber in entities:
            state["skipped"] = True
            return _MissingResult()
        return real_execute(statement, *args, **kwargs)

    monkeypatch.setattr(db.session, "execute", skip_first_subscriber_lookup)

    with patch("app.routes.public.subscribe.send_confirmation_task"):
        response = client.post(
            "/subscribe", data={"email": "race@example.com"}, follow_redirects=True
        )

    assert response.status_code == 200
    assert state["skipped"] is True
    db.session.expire_all()
    remaining = (
        db.session.execute(select(Subscriber).filter_by(email="race@example.com")).scalars().all()
    )
    assert len(remaining) == 1
    assert remaining[0].token != old_token
    assert remaining[0].confirmed is False
    deliveries = db.session.execute(select(NewsletterDelivery)).scalars().all()
    assert deliveries == []
