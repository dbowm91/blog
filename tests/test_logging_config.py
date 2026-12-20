from __future__ import annotations

from logging.handlers import RotatingFileHandler, WatchedFileHandler
from pathlib import Path
from types import SimpleNamespace

from flask import Flask

from app import configure_logging


def _make_app(log_dir: Path, *, file_enabled: bool) -> Flask:
    app = Flask(f"logging_contract_{file_enabled}")
    app.devlog_config = SimpleNamespace(
        logging=SimpleNamespace(file_enabled=file_enabled),
        paths=SimpleNamespace(log_dir=str(log_dir)),
    )
    return app


def _close_managed_handlers(app: Flask) -> None:
    for handler in list(app.logger.handlers):
        if getattr(handler, "_devlog_managed", False):
            app.logger.removeHandler(handler)
            handler.close()


def test_console_logging_is_enabled_without_file_logging(tmp_path: Path, capsys) -> None:
    app = _make_app(tmp_path, file_enabled=False)
    try:
        configure_logging(app)
        app.logger.info("console-contract-message")

        captured = capsys.readouterr()
        handlers = app.logger.handlers
        assert "console-contract-message" in captured.err
        assert not any(isinstance(handler, RotatingFileHandler) for handler in handlers)
        assert not any(isinstance(handler, WatchedFileHandler) for handler in handlers)
        assert not (tmp_path / "blog.log").exists()
    finally:
        _close_managed_handlers(app)


def test_file_logging_uses_watched_handler_and_reopens_rotated_file(tmp_path: Path) -> None:
    app = _make_app(tmp_path, file_enabled=True)
    try:
        configure_logging(app)
        file_handlers = [
            handler for handler in app.logger.handlers if isinstance(handler, WatchedFileHandler)
        ]
        assert len(file_handlers) == 1
        assert not any(isinstance(handler, RotatingFileHandler) for handler in app.logger.handlers)

        log_file = tmp_path / "blog.log"
        archived = tmp_path / "blog.log.1"
        app.logger.info("before-external-rotation")
        log_file.rename(archived)
        log_file.write_text("", encoding="utf-8")
        app.logger.info("after-external-rotation")

        assert "before-external-rotation" in archived.read_text(encoding="utf-8")
        assert "after-external-rotation" in log_file.read_text(encoding="utf-8")
    finally:
        _close_managed_handlers(app)
