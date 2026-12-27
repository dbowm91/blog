import os
from pathlib import Path

import pytest
from tests.shared_fixtures import *  # noqa: F401, F403
import time

os.environ.setdefault("SECRET_KEY", "test-secret-key-test-secret-key-1234")
os.environ.setdefault("ADMIN_PASSWORD", "test-password-123")
os.environ["PAGE_VIEW_BUFFER_SIZE"] = "0"


def _the_uploads_folder_the_server_under_test_serves(shared_uri: str) -> Path | None:
    """Where the server the browser talks to keeps its media.

    The suite shares another process's database when it browses a container,
    and that process keeps its media beside its database. The browser reads
    the image the suite wrote back through that server, so the suite has to
    write there too, and not in a folder of its own.
    """
    if not shared_uri.startswith("sqlite:///"):
        return None
    return Path(shared_uri[len("sqlite:///") :]).parent / "uploads"


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    """Create application for the test session."""
    db_dir = tmp_path_factory.mktemp("blog_e2e")
    db_path = db_dir / "test.db"

    # The suite owns its database so it never touches the developer's one.
    # E2E_DATABASE_URI points the suite at a database shared with another
    # process, which is how CI browses the container it just started.
    shared_uri = os.environ.get("E2E_DATABASE_URI", "").strip()
    os.environ["SQLALCHEMY_DATABASE_URI"] = shared_uri or f"sqlite:///{db_path}"

    from app import create_app

    application = create_app()
    application.config.update(
        {
            "TESTING": True,
            "CSRF_ENABLED": False,
        }
    )

    # The suite's media belongs to the suite. The application's own upload
    # folder is where the published posts' cover art lives, and the suite's
    # database knows nothing about that art, so a browser run that cleans up
    # orphaned media would take the real cover art with it. The folder is
    # given to the session before the storage backend is bound to it.
    #
    # The one exception is the server the browser talks to: when the suite
    # browses a container, the image it writes has to land in the folder
    # that container serves from.
    uploads_dir = _the_uploads_folder_the_server_under_test_serves(shared_uri)
    if uploads_dir is None:
        uploads_dir = db_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    application.config["UPLOAD_FOLDER"] = str(uploads_dir)

    # The storage backend is a process-wide singleton, and it binds to the
    # first application the process creates. The browser tests upload media
    # through this application and read it back through its static folder,
    # so the backend has to point at this application's folder and not at
    # whichever application happened to be built first.
    from app.storage import rebind_storage

    with application.app_context():
        rebind_storage()

    import app.config as _app_config

    _app_config.PAGE_VIEW_BUFFER_SIZE = 0
    from app.page_view_buffer import shutdown_page_view_buffer

    shutdown_page_view_buffer()

    from celery import current_app as celery_app

    celery_app.conf.update(
        task_always_eager=True,
        task_eager_propagates=True,
    )

    yield application


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    """Configure browser launch arguments."""
    return {
        **browser_type_launch_args,
        "args": ["--no-sandbox", "--disable-setuid-sandbox"],
    }


@pytest.fixture(scope="session")
def app_url():
    """Base URL for the Flask application."""
    return os.environ.get("E2E_BASE_URL", "http://127.0.0.1:5010")


@pytest.fixture(scope="session")
def app_server(app, app_url):
    """Start the Flask server for e2e tests."""
    from app.extensions import db

    with app.app_context():
        db.create_all()
        from app.search import init_fts

        init_fts()

        from app.models import User

        # The application creates the first administrator when it starts. A
        # shared database already has one, so update it instead of adding a
        # second row with the same username.
        admin = db.session.execute(
            db.select(User).filter_by(username="admin").limit(1)
        ).scalar_one_or_none()
        if admin is None:
            admin = User(username="admin", is_admin=True)
            db.session.add(admin)
        else:
            admin.is_admin = True
        admin.set_password(os.environ["ADMIN_PASSWORD"])
        db.session.commit()

    app.config["SERVER_NAME"] = "127.0.0.1:5010"

    from threading import Thread

    def run_server():
        from werkzeug.serving import BaseWSGIServer, WSGIRequestHandler

        server = BaseWSGIServer("127.0.0.1", 5010, app.wsgi_app, WSGIRequestHandler)
        app._e2e_server = server
        server.serve_forever()

    thread = Thread(target=run_server, daemon=True)
    thread.start()

    import socket

    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", 5010), timeout=0.5):
                break
        except OSError:
            time.sleep(0.1)

    yield app_url

    server = getattr(app, "_e2e_server", None)
    if server:
        server.shutdown()
        server.server_close()

    app.config["SERVER_NAME"] = None
