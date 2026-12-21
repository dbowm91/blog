from __future__ import annotations

import types
from pathlib import Path
from unittest.mock import MagicMock

import app.config.paths as paths_module
from devlog_cli.context import CliContext


class _StubResolution:
    def __init__(self, path: Path) -> None:
        self.selected = types.SimpleNamespace(path=path)


class TestSystemInstallResolution:
    def test_system_install_resolves_in_system_mode(self, monkeypatch):
        recorded: dict[str, bool] = {}

        def fake_config_path(cli_path=None, *, system_mode=False):
            recorded["config"] = system_mode
            return _StubResolution(Path("/etc/devlog/config.toml"))

        def fake_env_path(cli_path=None, *, system_mode=False):
            recorded["env"] = system_mode
            return _StubResolution(Path("/etc/devlog/.env"))

        monkeypatch.setattr(paths_module, "resolve_config_path", fake_config_path)
        monkeypatch.setattr(paths_module, "resolve_env_file_path", fake_env_path)
        monkeypatch.setattr("devlog_cli.context._system_install_detected", lambda: True)

        config_path, env_file = CliContext().selected_paths()

        assert recorded == {"config": True, "env": True}
        assert config_path == Path("/etc/devlog/config.toml")
        assert env_file == Path("/etc/devlog/.env")

    def test_other_installs_resolve_without_system_mode(self, monkeypatch):
        recorded: dict[str, bool] = {}

        def fake_config_path(cli_path=None, *, system_mode=False):
            recorded["config"] = system_mode
            return _StubResolution(Path("config.toml"))

        def fake_env_path(cli_path=None, *, system_mode=False):
            recorded["env"] = system_mode
            return _StubResolution(Path(".env"))

        monkeypatch.setattr(paths_module, "resolve_config_path", fake_config_path)
        monkeypatch.setattr(paths_module, "resolve_env_file_path", fake_env_path)
        monkeypatch.setattr("devlog_cli.context._system_install_detected", lambda: False)

        CliContext().selected_paths()

        assert recorded == {"config": False, "env": False}


class TestEnsureAppContext:
    def test_passes_config_and_env_paths_to_create_app(self, monkeypatch, tmp_path):
        config_file = tmp_path / "config.toml"
        config_file.write_text("[server]\n")
        env_file = tmp_path / "devlog.env"
        env_file.write_text("SECRET_KEY=test\n")
        sentinel = object()
        create_app = MagicMock(return_value=sentinel)
        monkeypatch.setattr("app.create_app", create_app)

        ctx = CliContext(config_path=config_file, env_file=env_file)
        assert ctx.ensure_app_context() is sentinel
        create_app.assert_called_once_with(config_path=config_file, env_file=env_file)


class TestChildEnv:
    def test_exports_selected_paths_without_injecting_secrets(self, monkeypatch, tmp_path):
        config_file = tmp_path / "config.toml"
        config_file.write_text("[server]\n")
        env_file = tmp_path / "devlog.env"
        env_file.write_text("SECRET_KEY=super-secret-value\nADMIN_PASSWORD=admin-secret\n")
        for key in (
            "SECRET_KEY",
            "ADMIN_PASSWORD",
            "SMTP_PASSWORD",
            "DEVLOG_CONFIG",
            "DEVLOG_ENV_FILE",
        ):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("INHERITED_FLAG", "keep-me")

        env = CliContext(config_path=config_file, env_file=env_file).child_env()
        assert env["DEVLOG_CONFIG"] == str(config_file)
        assert env["DEVLOG_ENV_FILE"] == str(env_file)
        assert env["INHERITED_FLAG"] == "keep-me"
        assert "SECRET_KEY" not in env
        assert "ADMIN_PASSWORD" not in env
        assert "super-secret-value" not in env.values()

    def test_auto_discovered_paths_are_exported(self, monkeypatch, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        for key in (
            "DEVLOG_CONFIG",
            "DEVLOG_CONFIG_FILE",
            "DEVLOG_ENV_FILE",
            "DEVLOG_MODE",
        ):
            monkeypatch.delenv(key, raising=False)
        work = tmp_path / "work"
        work.mkdir()
        (work / "config.toml").write_text("[server]\n")
        (work / ".env").write_text("")
        monkeypatch.chdir(work)

        env = CliContext().child_env()
        assert env["DEVLOG_CONFIG"].endswith("config.toml")
        assert env["DEVLOG_ENV_FILE"].endswith(".env")
