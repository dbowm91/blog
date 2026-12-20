from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from click.testing import CliRunner

from devlog_cli.context import CliContext
from devlog_cli.main import main


def _fake_app():
    config = SimpleNamespace(server=SimpleNamespace(host="127.0.0.1", port=5000))
    return SimpleNamespace(config={"DEVLOG_CONFIG": config})


class TestServeChildEnvironment:
    def _files(self, tmp_path):
        config_file = tmp_path / "config.toml"
        config_file.write_text("[server]\nhost = '127.0.0.1'\nport = 5000\n")
        env_file = tmp_path / "devlog.env"
        env_file.write_text("SECRET_KEY=super-secret-value\nADMIN_PASSWORD=admin-secret\n")
        return config_file, env_file

    def _invoke(self, tmp_path, monkeypatch, args):
        config_file, env_file = self._files(tmp_path)
        for key in ("SECRET_KEY", "ADMIN_PASSWORD", "DEVLOG_CONFIG", "DEVLOG_ENV_FILE"):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("INHERITED_FLAG", "keep-me")
        monkeypatch.setattr(CliContext, "ensure_app_context", lambda self: _fake_app())
        completed = SimpleNamespace(returncode=0)
        with patch("devlog_cli.commands.serve.subprocess.run", return_value=completed) as mock_run:
            result = CliRunner().invoke(
                main,
                ["--config", str(config_file), "--env-file", str(env_file), *args],
            )
        return result, mock_run, config_file, env_file

    def test_serve_forwards_selected_paths(self, tmp_path, monkeypatch):
        result, mock_run, config_file, env_file = self._invoke(tmp_path, monkeypatch, ["serve"])
        assert result.exit_code == 0, result.output
        assert mock_run.call_count == 1
        env = mock_run.call_args.kwargs["env"]
        assert env["DEVLOG_CONFIG"] == str(config_file)
        assert env["DEVLOG_ENV_FILE"] == str(env_file)
        assert env["INHERITED_FLAG"] == "keep-me"
        assert "SECRET_KEY" not in env
        assert "super-secret-value" not in env.values()
        command = mock_run.call_args.args[0]
        assert "granian" in command

    def test_worker_forwards_selected_paths(self, tmp_path, monkeypatch):
        result, mock_run, config_file, env_file = self._invoke(tmp_path, monkeypatch, ["worker"])
        assert result.exit_code == 0, result.output
        env = mock_run.call_args.kwargs["env"]
        assert env["DEVLOG_CONFIG"] == str(config_file)
        assert env["DEVLOG_ENV_FILE"] == str(env_file)
        assert "SECRET_KEY" not in env
        command = mock_run.call_args.args[0]
        assert "celery" in command
