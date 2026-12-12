"""Shared test fixtures."""

import os
from pathlib import Path

import pytest
from app.page_view_buffer import shutdown_page_view_buffer
import app.config as _app_config


MEDIA_ENVIRONMENT_VARIABLES = ("UPLOAD_FOLDER", "DEVLOG_UPLOADS_DIR")


def point_the_environment_at(folder: Path) -> dict[str, str | None]:
    """Tell the environment where the media lives.

    An application resolves its upload folder from the configuration file,
    the environment and the data directory, in that order. The suite
    exports the folder it keeps its media in, so every application the
    suite builds -- including the ones a test builds for itself -- keeps
    its media there and never in the source tree, where the published
    posts' cover art lives.

    The values that were there before are returned, so the caller can put
    them back.
    """
    previous = {name: os.environ.get(name) for name in MEDIA_ENVIRONMENT_VARIABLES}
    for name in MEDIA_ENVIRONMENT_VARIABLES:
        os.environ[name] = str(folder)
    return previous


def restore_the_environment(previous: dict[str, str | None]) -> None:
    """Put the media environment variables back as they were."""
    for name, value in previous.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture(autouse=True)
def ensure_buffer_disabled():
    """Ensure page view buffer is disabled during tests."""
    _app_config.PAGE_VIEW_BUFFER_SIZE = 0
    shutdown_page_view_buffer()
    yield
    shutdown_page_view_buffer()


@pytest.fixture
def isolated_uploads(app, tmp_path):
    """Give a test a storage folder of its own.

    The uploads directory is shared by the whole session: the e2e suite
    writes its fixtures into it and other tests save files there too. A test
    that asserts the store holds nothing but its own files fails on whatever
    the session left lying around, and fails differently depending on the
    order the suite ran in. Pointing the storage at a folder of its own makes
    the assertion about the test's own files.
    """
    from app import storage

    folder = tmp_path / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    original_backend = storage.get_storage()
    original_folder = app.config.get("UPLOAD_FOLDER")

    app.config["UPLOAD_FOLDER"] = str(folder)
    with app.app_context():
        storage.rebind_storage()
    try:
        yield folder
    finally:
        app.config["UPLOAD_FOLDER"] = original_folder
        storage.rebind_storage(original_backend)


@pytest.fixture(scope="function")
def clean_analytics_cache():
    """Clear analytics cache before each test to prevent cross-test pollution."""
    from app.routes.admin.helpers.analytics import _clear_analytics_cache

    _clear_analytics_cache()
    yield
    _clear_analytics_cache()
