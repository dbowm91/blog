from unittest.mock import patch, MagicMock
import json
from pathlib import Path


def test_generate_image_variants_local_file_not_found(db):
    """Test generate_image_variants returns False if file not found."""
    from app.tasks import generate_image_variants

    with patch("os.path.exists", return_value=False):
        result = generate_image_variants.apply(args=("nonexistent.jpg",))
        assert result.get() is False


def test_generate_image_variants_local_success(db, tmp_path):
    """Test generate_image_variants works for local storage."""
    from app.tasks import generate_image_variants
    from PIL import Image

    # Create a test image
    img_path = tmp_path / "test.jpg"
    img = Image.new("RGB", (1200, 800), color="red")
    img.save(img_path)

    # Mock storage to return local path
    with patch("app.storage.get_storage") as mock_get_storage:
        storage = MagicMock()
        storage.__class__.__name__ = "LocalStorageBackend"
        storage.base_dir = str(tmp_path)
        storage.exists.return_value = True
        mock_get_storage.return_value = storage

        result = generate_image_variants.apply(args=("test.jpg",))
        assert result.get() is True


def test_the_variants_are_written_beside_the_original(app):
    """The folder is the application's own upload folder.

    The variants used to be written to the folder named by the
    UPLOAD_FOLDER environment variable, falling back to the folder in the
    source tree. A deployment that keeps its media in a data directory had
    its variants written to the wrong place, and the image that was served
    was never the one that was resized.
    """
    from app.tasks import generate_image_variants
    from PIL import Image

    folder = Path(app.config["UPLOAD_FOLDER"])
    with app.app_context():
        Image.new("RGB", (1200, 800), color="red").save(folder / "cover.jpg")

        result = generate_image_variants.apply(args=("cover.jpg",))

        assert result.get() is True
        assert (folder / "400_cover.jpg").exists()
        assert (folder / "400_cover.webp").exists()

        for name in ("cover.jpg", "400_cover.jpg", "400_cover.webp"):
            (folder / name).unlink(missing_ok=True)


def test_send_newsletter_task_no_posts(db):
    """Test send_newsletter_task returns False with no valid posts."""
    from app.tasks import send_newsletter_task

    result = send_newsletter_task.apply(args=([999],))
    assert result.get() is False


def test_send_newsletter_task_no_subscribers(db, sample_post):
    """Test send_newsletter_task returns False with no confirmed subscribers."""
    from app.tasks import send_newsletter_task

    result = send_newsletter_task.apply(args=([sample_post.id],))
    assert result.get() is False


def test_send_newsletter_task_success(db, sample_post, sample_subscriber, mock_email):
    """Test send_newsletter_task succeeds with valid posts and subscribers."""
    from app.tasks import send_newsletter_task

    sample_subscriber.confirmed = True
    db.session.commit()
    result = send_newsletter_task.apply(args=([sample_post.id],))
    assert result.get() is True


def test_deliver_webhook_task_event_not_found(db):
    """Test deliver_webhook_task returns False if event not found."""
    from app.tasks import deliver_webhook_task

    result = deliver_webhook_task.apply(args=(999,))
    assert result.get() is False


def test_deliver_webhook_task_no_webhooks(db):
    """Test deliver_webhook_task marks event delivered if no webhooks."""
    from app.tasks import deliver_webhook_task
    from app.models import WebhookEvent as _WebhookEvent

    event = _WebhookEvent(event_type="test", payload=json.dumps({"test": "data"}))
    db.session.add(event)
    db.session.commit()
    event_id = event.id
    result = deliver_webhook_task.apply(args=(event_id,))
    assert result.get() is True
    # Re-query event
    event = db.session.execute(db.select(_WebhookEvent).filter_by(id=event_id)).scalar_one()
    assert event.delivered is True


def test_deliver_webhook_task_ssrf_block(db):
    """Test deliver_webhook_task blocks unsafe URLs via subtask."""
    from app.tasks import deliver_single_webhook_task
    from app.models import Webhook as _Webhook
    from app.models import WebhookEvent as _WebhookEvent

    webhook = _Webhook(
        name="Test Webhook", url="http://169.254.169.254/latest", secret="secret", event_type="test"
    )
    db.session.add(webhook)
    event = _WebhookEvent(event_type="test", payload=json.dumps({"test": "data"}))
    db.session.add(event)
    db.session.commit()
    webhook_id = webhook.id
    event_id = event.id

    with patch("app.utils.is_safe_webhook_url", return_value=(False, "SSRF risk")):
        result = deliver_single_webhook_task.apply(args=(event_id, webhook_id))
        assert result.get() is False

    event = db.session.get(_WebhookEvent, event_id)
    assert event.failed_deliveries == 1


def test_send_confirmation_task_user_not_found(db):
    """Test send_confirmation_task returns False if subscriber not found."""
    from app.tasks import send_confirmation_task

    result = send_confirmation_task.apply(args=(999,))
    assert result.get() is False


def test_send_confirmation_task_success(db, sample_subscriber):
    """Test send_confirmation_task succeeds."""
    from app.tasks import send_confirmation_task

    with patch("app.email.send_confirmation", return_value=True) as mock_send:
        result = send_confirmation_task.apply(args=(sample_subscriber.id,))
        assert result.get() is True
        mock_send.assert_called_once()


def test_send_password_reset_task_user_not_found(db):
    """Test send_password_reset_task returns False if user not found."""
    from app.tasks import send_password_reset_task

    result = send_password_reset_task.apply(args=(999, "token"))
    assert result.get() is False


def test_send_password_reset_task_success(db, admin_user, mock_email):
    """Test send_password_reset_task succeeds."""
    from app.tasks import send_password_reset_task

    admin_user.email = "admin@example.com"
    db.session.commit()
    with patch("app.email._send_email") as mock_send:
        mock_send.return_value = True
        result = send_password_reset_task.apply(args=(admin_user.id, "test-token"))
        assert result.get() is True


def test_task_runs_in_callers_app_context(db, sample_subscriber):
    """Test a task reuses the caller's app context instead of building its own."""
    from flask import current_app

    from app.tasks import send_confirmation_task

    caller_app_id = id(current_app._get_current_object())
    seen = {}

    def _capture(subscriber):
        seen["app_id"] = id(current_app._get_current_object())
        return True

    with patch("app.email.send_confirmation", side_effect=_capture):
        result = send_confirmation_task.apply(args=(sample_subscriber.id,))

    assert result.get() is True
    assert seen["app_id"] == caller_app_id


def test_deliver_single_webhook_task_survives_lookup_failure(db):
    """Test a failed webhook lookup is reported instead of raising UnboundLocalError."""
    from app.models import Webhook as _Webhook
    from app.models import WebhookEvent as _WebhookEvent
    from app.tasks import deliver_single_webhook_task

    event = _WebhookEvent(event_type="test", payload=json.dumps({"test": "data"}))
    db.session.add(event)
    db.session.commit()
    event_id = event.id

    original_get = db.session.get

    def _get(model, ident):
        if model is _Webhook:
            raise RuntimeError("webhook lookup failed")
        return original_get(model, ident)

    with patch.object(db.session, "get", side_effect=_get):
        result = deliver_single_webhook_task.apply(args=(event_id, 999))

    assert result.get() is False


def test_send_password_reset_task_skips_user_without_email(db, admin_user):
    """A user with no recipient is skipped without sending or retrying."""
    from app.models import User
    from app.tasks import send_password_reset_task

    user = db.session.get(User, admin_user.id)
    user.email = None
    db.session.commit()

    with patch("app.email._send_email") as mock_send:
        result = send_password_reset_task.apply(args=(admin_user.id, "test-token"))

    assert result.get() is False
    mock_send.assert_not_called()


def test_send_password_reset_skips_missing_recipient():
    """The email helper guards a missing recipient instead of sending to None."""
    from types import SimpleNamespace
    from app.email import send_password_reset

    with patch("app.email._send_email") as mock_send:
        send_password_reset(SimpleNamespace(id=1, email=None), "token")
        send_password_reset(SimpleNamespace(id=2, email="   "), "token")

    mock_send.assert_not_called()


def test_notify_pending_comment_sends_only_to_admins_with_email(db, admin_user, sample_post):
    """Pending-comment notifications skip admins without a deliverable email."""
    from app.models import Comment, User
    from app.tasks import notify_pending_comment_task

    second = User(username="secondadmin", email="second@example.com", is_admin=True)
    second.set_password("SecondPass1!")
    silent = User(username="silentadmin", email=None, is_admin=True)
    silent.set_password("SilentPass1!")
    comment = Comment(
        post_id=sample_post.id,
        author_name="Reader",
        author_email="reader@example.com",
        content="Pending comment body",
        approved=False,
    )
    db.session.add_all([second, silent, comment])
    db.session.commit()
    comment_id = comment.id

    with patch("app.email._send_email") as mock_send:
        result = notify_pending_comment_task.apply(args=(comment_id,))

    assert result.get() is True
    recipients = [call.args[0] for call in mock_send.call_args_list]
    assert sorted(recipients) == ["admin@example.com", "second@example.com"]
