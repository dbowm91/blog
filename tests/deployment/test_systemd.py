from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from app.config.model import (
    CeleryConfig,
    DevLogConfig,
    SchedulerConfig,
)
from app.deployment.model import DeploymentContext
from app.deployment.systemd import (
    render_web_unit,
    render_worker_unit,
    render_scheduler_unit,
    validate_unit,
)
from app.filesystem.layout import InstallMode, ResolvedPath


def _make_ctx(app, *, mode=InstallMode.SYSTEM, celery_broker="", scheduler_enabled=False):
    config = DevLogConfig(
        celery=CeleryConfig(broker_url=celery_broker),
        scheduler=SchedulerConfig(enabled=scheduler_enabled),
    )
    return DeploymentContext.from_config(config, mode=mode)


class TestRenderWebUnit:
    def test_system_mode_has_user_group(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        result = render_web_unit(ctx)
        assert "User=devlog" in result.content
        assert "Group=devlog" in result.content

    def test_system_mode_wanted_by_multi_user(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        result = render_web_unit(ctx)
        assert "WantedBy=multi-user.target" in result.content

    def test_user_mode_wanted_by_default(self, app):
        ctx = _make_ctx(app, mode=InstallMode.USER)
        result = render_web_unit(ctx, user_unit=True)
        assert "WantedBy=default.target" in result.content

    def test_user_mode_no_user_group(self, app):
        ctx = _make_ctx(app, mode=InstallMode.USER)
        result = render_web_unit(ctx, user_unit=True)
        assert "User=" not in result.content
        assert "Group=" not in result.content

    def test_required_sections_present(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert "[Unit]" in result.content
        assert "[Service]" in result.content
        assert "[Install]" in result.content

    def test_hardening_directives(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert "NoNewPrivileges=true" in result.content
        assert "PrivateTmp=true" in result.content
        assert "ProtectSystem=strict" in result.content
        assert "ProtectHome=true" in result.content

    def test_read_write_paths_present(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert "ReadWritePaths=" in result.content

    def test_env_file_reference(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert "EnvironmentFile=" in result.content

    def test_config_check_preflight_tolerates_warnings(self, app):
        """A configuration advisory must not stop the service.

        The check reports warnings as a degraded exit code, which the unit
        would read as a failed preflight.
        """
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        result = render_web_unit(ctx)
        preflight = [line for line in result.content.splitlines() if "config check" in line]
        assert len(preflight) == 1
        assert "--allow-warnings" in preflight[0]

    def test_filename_system(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        result = render_web_unit(ctx)
        assert result.filename == "devlog-web.service"

    def test_filename_user(self, app):
        ctx = _make_ctx(app, mode=InstallMode.USER)
        result = render_web_unit(ctx, user_unit=True)
        assert result.filename == "devlog-web.service"

    def test_umask_uses_the_systemd_spelling(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert "UMask=0027" in result.content
        assert "Umask=0027" not in result.content

    def test_user_unit_resolves_the_launcher_through_a_path(self, app):
        ctx = _make_ctx(app, mode=InstallMode.USER)
        result = render_web_unit(ctx, user_unit=True)
        assert "Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin" in result.content
        assert "ExecStart=env devlog serve" in result.content
        assert validate_unit(result.content) == []

    def test_system_unit_has_no_user_path_line(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        result = render_web_unit(ctx)
        assert "Environment=PATH=" not in result.content

    def test_managed_true(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert result.managed is True

    def test_permissions(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert result.permissions == 0o644


class TestRenderWorkerUnit:
    def test_returns_none_without_celery(self, app):
        ctx = _make_ctx(app, celery_broker="")
        result = render_worker_unit(ctx)
        assert result is None

    def test_renders_when_celery_configured(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0")
        result = render_worker_unit(ctx)
        assert result is not None
        assert "celery" in result.content.lower() or "worker" in result.content.lower()

    def test_system_mode_user_group(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0", mode=InstallMode.SYSTEM)
        result = render_worker_unit(ctx)
        assert "User=devlog" in result.content
        assert "Group=devlog" in result.content

    def test_user_mode_no_user_group(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0", mode=InstallMode.USER)
        result = render_worker_unit(ctx, user_unit=True)
        assert "User=" not in result.content

    def test_required_sections(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0")
        result = render_worker_unit(ctx)
        assert "[Unit]" in result.content
        assert "[Service]" in result.content
        assert "[Install]" in result.content

    def test_filename_system(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0")
        result = render_worker_unit(ctx)
        assert result.filename == "devlog-worker.service"

    def test_filename_user(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0")
        result = render_worker_unit(ctx, user_unit=True)
        assert result.filename == "devlog-worker.service"


class TestRenderSchedulerUnit:
    def test_returns_none_without_scheduler(self, app):
        ctx = _make_ctx(app, scheduler_enabled=False)
        result = render_scheduler_unit(ctx)
        assert result is None

    def test_renders_when_scheduler_enabled(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True)
        result = render_scheduler_unit(ctx)
        assert result is not None
        assert "scheduler" in result.content.lower()

    def test_system_mode_user_group(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True, mode=InstallMode.SYSTEM)
        result = render_scheduler_unit(ctx)
        assert "User=devlog" in result.content

    def test_user_mode_no_user_group(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True, mode=InstallMode.USER)
        result = render_scheduler_unit(ctx, user_unit=True)
        assert "User=" not in result.content

    def test_required_sections(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True)
        result = render_scheduler_unit(ctx)
        assert "[Unit]" in result.content
        assert "[Service]" in result.content
        assert "[Install]" in result.content

    def test_filename_system(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True)
        result = render_scheduler_unit(ctx)
        assert result.filename == "devlog-scheduler.service"

    def test_filename_user(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True)
        result = render_scheduler_unit(ctx, user_unit=True)
        assert result.filename == "devlog-scheduler.service"


class TestEnvironmentSpecifiers:
    def test_home_specifier_is_accepted(self):
        unit = "[Unit]\n[Service]\nEnvironment=PATH=%h/.local/bin:/usr/bin\n[Install]\n"
        assert validate_unit(unit) == []

    def test_unknown_specifier_is_rejected(self):
        unit = "[Unit]\n[Service]\nEnvironment=VALUE=50%discount\n[Install]\n"
        assert validate_unit(unit)


class TestValidateUnit:
    def test_valid_unit_no_errors(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
ExecStart=/usr/bin/test

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert errors == []

    def test_missing_unit_section(self):
        content = """[Service]
Type=simple
ExecStart=/usr/bin/test

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert any("Missing required section: [Unit]" in e for e in errors)

    def test_missing_service_section(self):
        content = """[Unit]
Description=Test

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert any("Missing required section: [Service]" in e for e in errors)

    def test_missing_install_section(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
ExecStart=/usr/bin/test
"""
        errors = validate_unit(content)
        assert any("Missing required section: [Install]" in e for e in errors)

    def test_shell_interpolation_detected(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
ExecStart=/bin/sh -c $HOME/script.sh

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert any("Shell interpolation" in e for e in errors)

    def test_shell_variable_braces_detected(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
ExecStart=${MY_VAR}

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert any("Shell interpolation" in e for e in errors)

    def test_safe_exec_start(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
ExecStart=/opt/devlog/current/venv/bin/python -m granian

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert not any("Shell interpolation" in e for e in errors)


class TestEnvironmentHandoff:
    def _units(self, app, *, system: bool):
        mode = InstallMode.SYSTEM if system else InstallMode.USER
        ctx = _make_ctx(
            app,
            mode=mode,
            celery_broker="redis://localhost:6379/0",
            scheduler_enabled=True,
        )
        user_unit = not system
        return ctx, [
            render_web_unit(ctx, user_unit=user_unit),
            render_worker_unit(ctx, user_unit=user_unit),
            render_scheduler_unit(ctx, user_unit=user_unit),
        ]

    def test_all_units_export_paths_system_and_user(self, app):
        for system in (True, False):
            ctx, units = self._units(app, system=system)
            for result in units:
                assert result is not None
                fields = {
                    "DEVLOG_CONFIG": str(ctx.paths.config_file.path),
                    "DEVLOG_ENV_FILE": str(ctx.paths.env_file.path),
                    "DEVLOG_DATA_DIR": str(ctx.paths.data_dir.path),
                    "DEVLOG_LOG_DIR": str(ctx.paths.log_dir.path),
                    "DEVLOG_RUNTIME_DIR": str(ctx.paths.runtime_dir.path),
                }
                for key, value in fields.items():
                    assert f"Environment={key}={value}" in result.content
                assert f"EnvironmentFile={ctx.paths.env_file.path}" in result.content
                assert validate_unit(result.content) == []

    def test_units_log_to_journal(self, app):
        _, units = self._units(app, system=True)
        for result in units:
            assert result is not None
            assert "StandardOutput=journal" in result.content
            assert "StandardError=journal" in result.content

    def test_environment_path_with_spaces_is_quoted(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        spaced = ResolvedPath(
            path=Path("/tmp/devlog data/logs"),
            provenance=ctx.paths.log_dir.provenance,
            source=ctx.paths.log_dir.source,
        )
        ctx = replace(ctx, paths=replace(ctx.paths, log_dir=spaced))
        result = render_web_unit(ctx)
        assert 'Environment="DEVLOG_LOG_DIR=/tmp/devlog data/logs"' in result.content
        assert validate_unit(result.content) == []

    def test_unescaped_percent_is_rejected_by_renderer(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        bad = ResolvedPath(
            path=Path("/tmp/100%/data"),
            provenance=ctx.paths.data_dir.provenance,
            source=ctx.paths.data_dir.source,
        )
        ctx = replace(ctx, paths=replace(ctx.paths, data_dir=bad))
        with pytest.raises(ValueError):
            render_web_unit(ctx)

    def test_newline_is_rejected_by_renderer(self, app):
        ctx = _make_ctx(app, mode=InstallMode.SYSTEM)
        bad = ResolvedPath(
            path=Path("/tmp/bad\npath/data"),
            provenance=ctx.paths.data_dir.provenance,
            source=ctx.paths.data_dir.source,
        )
        ctx = replace(ctx, paths=replace(ctx.paths, data_dir=bad))
        with pytest.raises(ValueError):
            render_web_unit(ctx)

    def test_validator_rejects_unescaped_percent_in_environment(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
Environment=DEVLOG_DATA_DIR=/tmp/100%/data
ExecStart=/usr/bin/test

[Install]
WantedBy=multi-user.target
"""
        errors = validate_unit(content)
        assert any("Unescaped '%'" in error for error in errors)

    def test_validator_accepts_escaped_percent_in_environment(self):
        content = """[Unit]
Description=Test

[Service]
Type=simple
Environment="DEVLOG_DATA_DIR=/tmp/100%%/data"
ExecStart=/usr/bin/test

[Install]
WantedBy=multi-user.target
"""
        assert validate_unit(content) == []


class TestNoSecretsInOutput:
    def test_web_unit_no_secrets(self, app):
        ctx = _make_ctx(app)
        result = render_web_unit(ctx)
        assert "SECRET_KEY" not in result.content
        assert "ADMIN_PASSWORD" not in result.content

    def test_worker_unit_no_secrets(self, app):
        ctx = _make_ctx(app, celery_broker="redis://localhost:6379/0")
        result = render_worker_unit(ctx)
        assert "SECRET_KEY" not in result.content
        assert "ADMIN_PASSWORD" not in result.content

    def test_scheduler_unit_no_secrets(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True)
        result = render_scheduler_unit(ctx)
        assert "SECRET_KEY" not in result.content
        assert "ADMIN_PASSWORD" not in result.content
