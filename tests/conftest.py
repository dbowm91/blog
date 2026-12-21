import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-test-secret-key-1234")
os.environ.setdefault("ADMIN_PASSWORD", "test-password-123")
os.environ.setdefault("WEBHOOK_ENCRYPTION_KEY", "0123456789abcdef0123456789abcdef")
os.environ["API_KEY"] = "test-api-key-12345"
os.environ["TESTING"] = "True"
os.environ["PAGE_VIEW_BUFFER_SIZE"] = "0"

import shutil  # noqa: E402
import time  # noqa: E402
import pytest  # noqa: E402
from tests.shared_fixtures import *  # noqa: E402, F403
from tests.shared_fixtures import (  # noqa: E402
    point_the_environment_at,
    restore_the_environment,
)
from unittest.mock import patch, MagicMock  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

TEST_PASSWORD = os.environ["ADMIN_PASSWORD"]

from app import create_app  # noqa: E402
from app.extensions import db as _db  # noqa: E402
from app.models import User, Post, Tag  # noqa: E402
from app.utils import utc_now  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "slow: marks tests as slow (deselect with '-m \"not slow\"')"
    )


@pytest.fixture(scope="session", autouse=True)
def suite_uploads(tmp_path_factory):
    """The folder the suite keeps its media in.

    The site's own upload folder holds the published posts' cover art, and
    the suite's database knows nothing about that art: a cleanup that ran
    against the site's folder found every file in it an orphan and deleted
    the real cover art with it.

    The folder is exported to the environment, so every application the
    suite builds -- including the ones a test builds for itself, such as
    the one the command line tests run the cleanup with -- keeps its media
    here.
    """
    folder = tmp_path_factory.mktemp("uploads")
    previous = point_the_environment_at(folder)
    yield folder
    restore_the_environment(previous)


@pytest.fixture(scope="session")
def app(tmp_path_factory, suite_uploads):
    """Create application for the test session."""
    db_dir = tmp_path_factory.mktemp("blog_test")
    db_path = db_dir / "test.db"

    os.environ["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    app = create_app()
    app.config.update(
        {
            "TESTING": True,
            "CSRF_ENABLED": False,
        }
    )

    # The suite's media belongs to the suite. The application's own upload
    # folder is where the published posts' cover art lives, and the suite's
    # database knows nothing about that art, so a test that cleans up
    # orphaned media would take the real cover art with it. The folder is
    # given to the session before the storage backend is bound to it.
    app.config["UPLOAD_FOLDER"] = str(suite_uploads)

    # The storage backend is a process-wide singleton, and it binds to the
    # first application the process creates. Without this, an application
    # built by an earlier test would keep that binding and this
    # application's uploads would be written to another application's
    # folder.
    from app.storage import rebind_storage

    with app.app_context():
        rebind_storage()

    # Disable page view buffer in tests
    import app.config as _app_config

    _app_config.PAGE_VIEW_BUFFER_SIZE = 0
    # Stop any running buffer
    from app.page_view_buffer import shutdown_page_view_buffer

    shutdown_page_view_buffer()

    # Configure Celery to run tasks eagerly (synchronously) in tests
    from celery import current_app as celery_app

    celery_app.conf.update(
        task_always_eager=True,
        task_eager_propagates=True,
    )

    yield app


@pytest.fixture(scope="function", autouse=True)
def _the_storage_follows_the_application(app):
    """The storage backend follows the application under test.

    The backend is a process-wide singleton, and the suite serves several
    applications in one process: the browser suite writes its media through
    the application it browses, and the unit suite through the one it
    builds. The binding the browser suite leaves behind would send the
    unit suite's media to the browser suite's folder, and a file written
    there is not the file the application serves.
    """
    from app.storage import get_storage, rebind_storage

    with app.app_context():
        backend = get_storage()
        if getattr(backend, "base_dir", None) != str(app.config["UPLOAD_FOLDER"]):
            rebind_storage()


@pytest.fixture(autouse=True)
def _ensure_celery_eager():
    """Ensure Celery runs tasks eagerly before every test.

    test_config.py reloads app.celery_app which recreates the Celery app
    without task_always_eager=True. This fixture restores it.
    """
    from celery import current_app as celery_app

    celery_app.conf.update(
        task_always_eager=True,
        task_eager_propagates=True,
    )
    yield


@dataclass
class FakeSubscriber:
    """Test fixture for newsletter testing without real subscribers."""

    email: str
    token: str = "test"
    confirmed: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime | None = None
    unsubscribed_at: datetime | None = None


def _drop_the_schema() -> None:
    """Drop the test schema, tolerating a transient SQLite lock.

    Another connection can hold the database's write lock for a moment. The
    drop used to fail outright, and the connection it had checked out was
    never returned to the pool, so one locked moment turned every later
    teardown into a failure as well.
    """
    for attempt in range(3):
        try:
            _db.drop_all()
            return
        except OperationalError:
            if attempt == 2:
                raise
            time.sleep(0.5)


@pytest.fixture(scope="function")
def db(app):
    """Create database tables for each test."""
    with app.app_context():
        _db.session.remove()
        _db.create_all()
        from app.search import init_fts

        init_fts()
        yield _db
        _db.session.remove()
        conn = None
        try:
            conn = _db.engine.connect()
            conn.execute(_db.text("DROP TABLE IF EXISTS posts_fts"))
            conn.execute(_db.text("DROP TABLE IF EXISTS posts_fts_vocab"))
            conn.commit()
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()
        _drop_the_schema()
        _db.session.remove()


@pytest.fixture(scope="function")
def client(app, db):
    """Create test client."""
    return app.test_client()


@pytest.fixture(scope="function")
def admin_user(db):
    """Create an admin user."""
    existing = db.session.execute(db.select(User).filter_by(username="admin")).scalar_one_or_none()
    if existing:
        return existing
    user = User(username="admin", email="admin@example.com", is_admin=True)
    user.set_password(TEST_PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture(scope="function")
def authenticated_client(client, admin_user):
    """Create authenticated test client."""
    client.post(
        "/admin/login",
        data={
            "username": "admin",
            "password": TEST_PASSWORD,
        },
    )
    return client


@pytest.fixture(scope="function")
def api_client(client, admin_user):
    """Create test client with valid API key."""
    client.post(
        "/admin/login",
        data={
            "username": "admin",
            "password": TEST_PASSWORD,
        },
    )
    return client


@pytest.fixture(scope="function")
def sample_post(db, admin_user):
    """Create a sample published post."""
    post = Post(
        title="Test Post",
        slug="test-post",
        body="# Hello World\n\nThis is a test post.",
        summary="A test post summary",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()
    return post


@pytest.fixture(scope="function")
def sample_tag(db):
    """Create a sample tag."""
    tag = Tag(name="Python", slug="python")
    db.session.add(tag)
    db.session.commit()
    return tag


@pytest.fixture(scope="function")
def sample_subscriber(db):
    """Create a sample confirmed subscriber."""
    from app.models import Subscriber

    sub = Subscriber(email="test@example.com", confirmed=True)
    db.session.add(sub)
    db.session.commit()
    return sub


@pytest.fixture(scope="function")
def mock_render():
    """Mock for email template rendering."""
    with patch("app.email.render_template") as mock:
        mock.return_value = "<html>Mock</html>"
        yield mock


@pytest.fixture(scope="function")
def mock_smtp():
    """Mock SMTP connection and sendmail for email tests."""
    mock_server = MagicMock()
    mock_server.sendmail = MagicMock()
    mock_server.quit = MagicMock()
    with patch("app.email._connect_smtp", return_value=mock_server):
        yield mock_server


@pytest.fixture(scope="function")
def mock_email(mock_render, mock_smtp):
    """Combined mock for email rendering and SMTP sending.

    Function-scoped fixtures that must be explicitly requested by tests,
    not autouse.
    """
    yield


@pytest.fixture(scope="session", autouse=True)
def cleanup_uploads(suite_uploads):
    """Remove the files a test session added to the uploads directory.

    The directory holds the site's own media as well as whatever a test
    writes into it, so the session notes what was there when it started and
    removes only what it did not find. Emptying the folder wholesale took
    the real cover art of the published posts with it.

    The folder here is the session's own: the application under test is
    given a temporary upload folder, so nothing in it is ever the site's
    media.
    """
    upload_folder = str(suite_uploads)
    if not os.path.isdir(upload_folder):
        yield
        return
    before = set(os.listdir(upload_folder))
    yield
    for item in os.listdir(upload_folder):
        if item in before:
            continue
        item_path = os.path.join(upload_folder, item)
        if os.path.isfile(item_path):
            os.remove(item_path)
        elif os.path.isdir(item_path):
            shutil.rmtree(item_path)
