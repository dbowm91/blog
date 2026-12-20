from __future__ import annotations

from app.config.model import DevLogConfig, LoggingConfig
from app.deployment.logrotate import render_logrotate
from app.deployment.model import DeploymentContext
from app.filesystem.layout import InstallMode


def _ctx(app, *, mode=InstallMode.SYSTEM, level="INFO", file_enabled=True):
    config = DevLogConfig(logging=LoggingConfig(level=level, file_enabled=file_enabled))
    return DeploymentContext.from_config(config, mode=mode)


class TestRenderLogrotate:
    def test_returns_none_when_file_logging_disabled(self, app):
        ctx = _ctx(app, mode=InstallMode.DOCKER, file_enabled=False)
        assert render_logrotate(ctx) is None

    def test_renders_when_file_logging_enabled_even_in_debug(self, app):
        ctx = _ctx(app, mode=InstallMode.DOCKER, level="DEBUG", file_enabled=True)
        result = render_logrotate(ctx)
        assert result is not None
        assert result.filename == "devlog"

    def test_policy_does_not_depend_on_log_dir_existence(self, app, tmp_path):
        from dataclasses import replace

        from app.filesystem.layout import ResolvedPath

        ctx = _ctx(app, mode=InstallMode.SYSTEM, file_enabled=True)
        missing = ResolvedPath(
            path=tmp_path / "missing" / "logs",
            provenance=ctx.paths.log_dir.provenance,
            source=ctx.paths.log_dir.source,
        )
        ctx = replace(ctx, paths=replace(ctx.paths, log_dir=missing))
        assert not missing.path.exists()
        assert render_logrotate(ctx) is not None

    def test_daily_rotation(self, app):
        result = render_logrotate(_ctx(app))
        assert "daily" in result.content

    def test_rotate_14(self, app):
        result = render_logrotate(_ctx(app))
        assert "rotate 14" in result.content

    def test_compression(self, app):
        result = render_logrotate(_ctx(app))
        assert "compress" in result.content
        assert "delaycompress" in result.content

    def test_create_directive_ownership(self, app):
        result = render_logrotate(_ctx(app))
        assert "create 0640" in result.content
        assert "devlog devlog" in result.content

    def test_missingok_notifempty(self, app):
        result = render_logrotate(_ctx(app))
        assert "missingok" in result.content
        assert "notifempty" in result.content

    def test_postrotate(self, app):
        result = render_logrotate(_ctx(app))
        assert "postrotate" in result.content
        assert "endscript" in result.content

    def test_managed_true(self, app):
        result = render_logrotate(_ctx(app))
        assert result.managed is True

    def test_permissions(self, app):
        result = render_logrotate(_ctx(app))
        assert result.permissions == 0o644

    def test_no_warnings(self, app):
        result = render_logrotate(_ctx(app))
        assert result.warnings == []
