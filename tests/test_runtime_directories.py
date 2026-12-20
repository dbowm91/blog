"""The application must never write into its own installation directory.

The container image copies the source tree into a root-owned directory and
runs the application as an unprivileged user, with DEVLOG_DATA_DIR,
DEVLOG_LOG_DIR and DEVLOG_RUNTIME_DIR pointing at writable volumes. Before
the fix the factory created ``<source>/instance``, ``<source>/logs`` and
``<source>/app/static/uploads``, which raised PermissionError in the
container and restarted the service in a loop.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture()
def runtime_dirs(tmp_path, monkeypatch):
    """Point the application at writable directories outside the source tree."""
    data = tmp_path / "data"
    logs = tmp_path / "var-log"
    runtime = tmp_path / "run"
    for directory in (data, logs, runtime):
        directory.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SECRET_KEY", "runtime-directories-secret-key-32-chars")
    monkeypatch.setenv("ADMIN_PASSWORD", "runtime-directories-password")
    monkeypatch.setenv("DEVLOG_DATA_DIR", str(data))
    monkeypatch.setenv("DEVLOG_LOG_DIR", str(logs))
    monkeypatch.setenv("DEVLOG_RUNTIME_DIR", str(runtime))

    # The suite exports the folder it keeps its media in, so the factory
    # does not resolve the upload folder from the data directory unless the
    # environment says nothing about it.
    monkeypatch.delenv("UPLOAD_FOLDER", raising=False)
    monkeypatch.delenv("DEVLOG_UPLOADS_DIR", raising=False)

    # The factory reads its configuration from the environment, and that
    # search ends at the current directory. Without these the suite would
    # pick up the machine's own config.toml and .env, and a debug flag in
    # either of them would quietly change what the application does.
    config_file = tmp_path / "config.toml"
    config_file.write_text("")
    env_file = tmp_path / ".env"
    env_file.write_text("")
    monkeypatch.setenv("DEVLOG_CONFIG", str(config_file))
    monkeypatch.setenv("DEVLOG_ENV_FILE", str(env_file))
    return data, logs, runtime


def test_instance_path_follows_the_runtime_directory(runtime_dirs):
    """Lock files and the legacy database fallback belong to the runtime dir."""
    from app import create_app

    _, _, runtime = runtime_dirs
    app = create_app()

    assert Path(app.instance_path) == runtime


def test_upload_folder_follows_the_data_directory(runtime_dirs):
    """Uploaded media belongs beside the database, not in the source tree."""
    from app import create_app

    data, _, _ = runtime_dirs
    app = create_app()

    assert Path(app.config["UPLOAD_FOLDER"]) == data / "uploads"
    assert Path(app.config["UPLOAD_FOLDER"]).is_dir()


def test_the_storage_backend_follows_the_data_directory(runtime_dirs):
    """The storage backend writes where the upload folder points."""
    import app.storage as storage_module
    from app import create_app
    from app.storage import LocalStorageBackend, get_storage

    data, _, _ = runtime_dirs
    original_storage = storage_module._storage
    storage_module._storage = None
    try:
        create_app()

        storage = get_storage()
        assert isinstance(storage, LocalStorageBackend)
        assert Path(storage.base_dir) == data / "uploads"
    finally:
        storage_module._storage = original_storage


def test_log_directory_follows_the_configured_directory(runtime_dirs, monkeypatch):
    """Opt-in file logs are written to the configured log directory."""
    from app import configure_logging, create_app

    _, logs, _ = runtime_dirs
    monkeypatch.setenv("LOG_FILE_ENABLED", "true")
    app = create_app()

    configure_logging(app)

    assert (logs / "blog.log").exists()


def test_explicit_config_and_env_file_arguments_are_used(runtime_dirs, monkeypatch):
    from app import create_app

    data, _, _ = runtime_dirs
    config_file = data.parent / "alternate.toml"
    config_file.write_text(
        "[app]\ntitle = 'Explicit Config'\n[site]\nbase_url = 'https://config.example.com'\n"
    )
    env_file = data.parent / "alternate.env"
    env_file.write_text("BASE_URL=https://env-file.example.com\n")
    monkeypatch.setenv("BASE_URL", "")

    app = create_app(config_path=str(config_file), env_file=env_file)

    assert app.devlog_config.app.title == "Explicit Config"
    assert app.devlog_config.site.base_url == "https://env-file.example.com"


def test_repeated_app_factory_calls_do_not_duplicate_managed_handlers(runtime_dirs):
    from app import create_app

    create_app()
    app = create_app()
    console_handlers = [
        handler
        for handler in app.logger.handlers
        if getattr(handler, "_devlog_managed", False) and handler.get_name() == "devlog-console"
    ]

    assert len(console_handlers) == 1


def test_no_directory_is_created_inside_the_source_tree(runtime_dirs):
    """The factory must not create anything next to the application code."""
    from app import create_app

    source_root = Path(__file__).resolve().parent.parent
    before = {p.name for p in source_root.iterdir()}

    create_app()

    after = {p.name for p in source_root.iterdir()}
    assert after == before, "the factory created a directory in the source tree"


def test_defaults_are_unchanged_without_configuration(monkeypatch):
    """Without the environment variables the legacy locations still apply."""
    from flask import Flask

    from app import create_app

    for name in (
        "DEVLOG_DATA_DIR",
        "DEVLOG_LOG_DIR",
        "DEVLOG_RUNTIME_DIR",
        "UPLOAD_FOLDER",
        "DEVLOG_UPLOADS_DIR",
    ):
        monkeypatch.delenv(name, raising=False)

    app = create_app()

    assert Path(app.instance_path) == Path(Flask("app").instance_path)
    assert app.config["UPLOAD_FOLDER"].endswith(os.path.join("app", "static", "uploads"))


def test_bootstrap_admin_email_is_applied_without_overwriting(runtime_dirs, monkeypatch):
    from app import create_app
    from app.extensions import db
    from app.models import User

    monkeypatch.setenv("ADMIN_EMAIL", " FirstAdmin@Example.com ")
    first = create_app()
    with first.app_context():
        db.create_all()

    second = create_app()
    with second.app_context():
        admin = db.session.execute(db.select(User).filter_by(username="admin")).scalar_one()
        assert admin.email == "firstadmin@example.com"

    monkeypatch.setenv("ADMIN_EMAIL", "changed@example.com")
    third = create_app()
    with third.app_context():
        admin = db.session.execute(db.select(User).filter_by(username="admin")).scalar_one()
        assert admin.email == "firstadmin@example.com"
