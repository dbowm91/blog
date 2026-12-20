from __future__ import annotations

from unittest.mock import MagicMock

from devlog_cli.context import CliContext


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
