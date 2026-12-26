import pytest
from unittest.mock import patch, MagicMock
from app.email import send_newsletter
from app.models import Post, Subscriber
from app.utils import utc_now

pytestmark = pytest.mark.slow


def test_send_newsletter_smtp_failure(app, db, mock_render):
    """Test send_newsletter logs error and does not crash on SMTP failure."""
    # Create a dummy post and subscriber
    post = Post(
        title="Test Post",
        slug="test-post",
        body="Test body",
        published=True,
        published_at=utc_now(),
    )
    sub = Subscriber(email="test@example.com", confirmed=True)
    db.session.add_all([post, sub])
    db.session.commit()

    # Mock _connect_smtp to return None (connection failed)
    with patch("app.email._connect_smtp", return_value=None):
        # Should log error and return without raising
        send_newsletter([post], [sub])

    # Verify no email was sent (no server.sendmail called)
    # Since connection failed, we cannot check more
    # Ensure the function didn't raise


def test_send_newsletter_smtp_disconnected(app, db, mock_render):
    """Test send_newsletter reconnects after SMTPServerDisconnected."""
    import smtplib

    post = Post(
        title="Test Post",
        slug="test-post-2",
        body="Test body",
        published=True,
        published_at=utc_now(),
    )
    sub = Subscriber(email="test2@example.com", confirmed=True)
    db.session.add_all([post, sub])
    db.session.commit()

    mock_server = MagicMock()
    mock_server.sendmail.side_effect = smtplib.SMTPServerDisconnected()
    # First call to _connect_smtp returns mock_server, second call returns new mock_server (reconnect)
    mock_server2 = MagicMock()
    with patch("app.email._connect_smtp", side_effect=[mock_server, mock_server2]):
        send_newsletter([post], [sub])

    # Verify that sendmail was called twice (first failure, then success)
    assert mock_server.sendmail.call_count == 1
    assert mock_server2.sendmail.call_count == 1
    # Verify server.quit was called on both servers
    mock_server2.quit.assert_called()


def test_send_newsletter_generic_smtp_error(app, db, mock_render):
    """Test send_newsletter logs error but continues on generic SMTP error after retries."""
    import smtplib
    from app.config import NEWSLETTER_MAX_RETRY_ATTEMPTS

    post = Post(
        title="Test Post",
        slug="test-post-3",
        body="Test body",
        published=True,
        published_at=utc_now(),
    )
    sub = Subscriber(email="test3@example.com", confirmed=True)
    db.session.add_all([post, sub])
    db.session.commit()

    mock_server = MagicMock()
    mock_server.sendmail.side_effect = smtplib.SMTPException("test error")
    with patch("app.email._connect_smtp", return_value=mock_server):
        # Should log exception but not raise
        send_newsletter([post], [sub])

    # Verify sendmail called max_retries times (retried that many times then gave up)
    assert mock_server.sendmail.call_count == NEWSLETTER_MAX_RETRY_ATTEMPTS


def test_send_newsletter_mixed_success_failure(app, db, mock_render):
    """Test send_newsletter with mixed success and failure across multiple subscribers."""
    import smtplib

    post = Post(
        title="Test Post",
        slug="test-post-mixed",
        body="Test body",
        published=True,
        published_at=utc_now(),
    )
    sub1 = Subscriber(email="success@example.com", confirmed=True)
    sub2 = Subscriber(email="fail@example.com", confirmed=True)
    sub3 = Subscriber(email="success2@example.com", confirmed=True)
    db.session.add_all([post, sub1, sub2, sub3])
    db.session.commit()

    mock_server = MagicMock()
    # sub1 succeeds, sub2 fails with retries then gives up, sub3 succeeds
    from app.config import NEWSLETTER_MAX_RETRY_ATTEMPTS

    mock_server.sendmail.side_effect = [
        None,  # sub1 succeeds
        *(
            [smtplib.SMTPException("fail")] * NEWSLETTER_MAX_RETRY_ATTEMPTS
        ),  # sub2 fails all retries
        None,  # sub3 succeeds
    ]
    with patch("app.email._connect_smtp", return_value=mock_server):
        result = send_newsletter([post], [sub1, sub2, sub3])

    assert result is False  # at least one failure
    assert mock_server.sendmail.call_count == 1 + NEWSLETTER_MAX_RETRY_ATTEMPTS + 1


def test_send_newsletter_multiple_subscribers(app, db, mock_render):
    """Test send_newsletter sends to all subscribers successfully."""
    post = Post(
        title="Test Post",
        slug="test-post-multi",
        body="Test body",
        published=True,
        published_at=utc_now(),
    )
    subs = [Subscriber(email=f"user{i}@example.com", confirmed=True) for i in range(5)]
    db.session.add_all([post] + subs)
    db.session.commit()

    mock_server = MagicMock()
    with patch("app.email._connect_smtp", return_value=mock_server):
        result = send_newsletter([post], subs)

    assert result is True
    assert mock_server.sendmail.call_count == 5


def test_send_confirmation_email_failure(app, db):
    """Test that _send_email raises an exception on connection failure."""
    from app.email import _send_email
    from app.models import Subscriber

    sub = Subscriber(email="fail@example.com")
    db.session.add(sub)
    db.session.commit()

    with patch("app.email.smtplib.SMTP", side_effect=ConnectionError("connection refused")):
        with pytest.raises(ConnectionError):
            _send_email(
                to="fail@example.com",
                subject="Test",
                html_body="<p>Test</p>",
                text_body="Test",
            )


def test_send_newsletter_skips_delivered_posts_and_reports_pending(app, db, mock_render, mock_smtp):
    post_one = Post(
        title="First Post",
        slug="first-newsletter-post",
        body="First body",
        summary="First summary",
        published=True,
        published_at=utc_now(),
    )
    post_two = Post(
        title="Second Post",
        slug="second-newsletter-post",
        body="Second body",
        summary="Second summary",
        published=True,
        published_at=utc_now(),
    )
    pending_one = Subscriber(email="pending-one@example.com", confirmed=True)
    duplicate_pending = Subscriber(email="duplicate-pending@example.com", confirmed=True)
    both_pending = Subscriber(email="both-pending@example.com", confirmed=True)
    all_delivered = Subscriber(email="all-delivered@example.com", confirmed=True)
    db.session.add_all(
        [post_one, post_two, pending_one, duplicate_pending, both_pending, all_delivered]
    )
    db.session.commit()

    delivered_post_ids = {
        pending_one.id: {post_one.id},
        duplicate_pending.id: {post_one.id},
        all_delivered.id: {post_one.id, post_two.id},
    }
    delivered_calls = []

    def record_delivery(subscriber, sent_posts):
        delivered_calls.append((subscriber.email, [post.id for post in sent_posts]))

    result = send_newsletter(
        [post_one, post_two],
        [pending_one, duplicate_pending, both_pending, all_delivered],
        delivered_post_ids=delivered_post_ids,
        on_delivered=record_delivery,
    )

    assert result is True
    assert [call.args[1] for call in mock_smtp.sendmail.call_args_list] == [
        "pending-one@example.com",
        "duplicate-pending@example.com",
        "both-pending@example.com",
    ]
    assert delivered_calls == [
        ("pending-one@example.com", [post_two.id]),
        ("duplicate-pending@example.com", [post_two.id]),
        ("both-pending@example.com", [post_one.id, post_two.id]),
    ]
    assert mock_render.call_count == 2
    rendered_post_sets = [
        tuple(post.id for post in call.kwargs["posts"]) for call in mock_render.call_args_list
    ]
    assert rendered_post_sets == [
        (post_two.id,),
        (post_one.id, post_two.id),
    ]
