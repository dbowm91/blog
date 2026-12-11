"""Shared test fixtures."""

import pytest
from app.page_view_buffer import shutdown_page_view_buffer
import app.config as _app_config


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
