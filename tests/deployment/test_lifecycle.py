from __future__ import annotations

import json
from unittest.mock import patch

from app.deployment.lifecycle import (
    ServiceBackend,
    ServiceStatus,
    detect_backend,
    get_logs,
    get_service_status,
    resolve_compose_dir,
    resolve_install_mode,
    restart_service,
    run_command,
    start_service,
    stop_service,
)
from app.filesystem.layout import InstallationMetadata, InstallMode, ModeDetectionResult


class TestDetectBackend:
    def test_docker_mode(self):
        assert detect_backend(None, InstallMode.DOCKER) == ServiceBackend.DOCKER

    def test_development_mode(self):
        assert detect_backend(None, InstallMode.DEVELOPMENT) == ServiceBackend.FOREGROUND

    def test_system_mode(self):
        assert detect_backend(None, InstallMode.SYSTEM) == ServiceBackend.SYSTEMD

    def test_user_mode(self):
        assert detect_backend(None, InstallMode.USER) == ServiceBackend.SYSTEMD_USER

    def test_metadata_docker(self):
        meta = InstallationMetadata(mode=InstallMode.DOCKER, version="1.0.0")
        assert detect_backend(meta, InstallMode.DOCKER) == ServiceBackend.DOCKER

    def test_metadata_system(self):
        meta = InstallationMetadata(mode=InstallMode.SYSTEM, version="1.0.0")
        assert detect_backend(meta, InstallMode.SYSTEM) == ServiceBackend.SYSTEMD

    def test_metadata_user(self):
        meta = InstallationMetadata(mode=InstallMode.USER, version="1.0.0")
        assert detect_backend(meta, InstallMode.USER) == ServiceBackend.SYSTEMD_USER

    def test_metadata_does_not_override_mode(self):
        meta = InstallationMetadata(mode=InstallMode.DOCKER, version="1.0.0")
        assert detect_backend(meta, InstallMode.SYSTEM) == ServiceBackend.SYSTEMD

    def test_metadata_used_when_mode_omitted(self):
        meta = InstallationMetadata(mode=InstallMode.DOCKER, version="1.0.0")
        assert detect_backend(meta) == ServiceBackend.DOCKER

    def test_no_metadata_mode_omitted_is_unknown(self):
        assert detect_backend(None) == ServiceBackend.UNKNOWN


class TestResolveInstallMode:
    def test_explicit_string(self):
        assert resolve_install_mode("docker") == InstallMode.DOCKER

    def test_explicit_enum(self):
        assert resolve_install_mode(InstallMode.USER) == InstallMode.USER

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("DEVLOG_MODE", "user")
        assert resolve_install_mode() == InstallMode.USER

    def test_invalid_env_raises(self, monkeypatch):
        monkeypatch.setenv("DEVLOG_MODE", "bogus")
        try:
            resolve_install_mode()
        except ValueError as exc:
            assert "DEVLOG_MODE" in str(exc)
        else:
            raise AssertionError("Expected ValueError")

    def test_known_metadata_paths(self, monkeypatch):
        meta = InstallationMetadata(mode=InstallMode.SYSTEM, version="1.0.0")
        monkeypatch.delenv("DEVLOG_MODE", raising=False)
        with patch(
            "app.deployment.lifecycle.InstallationMetadata.load",
            side_effect=[meta, None, None],
        ):
            assert resolve_install_mode() == InstallMode.SYSTEM

    def test_detect_mode_fallback(self, monkeypatch):
        monkeypatch.delenv("DEVLOG_MODE", raising=False)
        with (
            patch("app.deployment.lifecycle.InstallationMetadata.load", return_value=None),
            patch(
                "app.deployment.lifecycle.detect_mode",
                return_value=ModeDetectionResult(InstallMode.DEVELOPMENT, "fallback"),
            ),
        ):
            assert resolve_install_mode() == InstallMode.DEVELOPMENT


class TestResolveComposeDir:
    def test_env_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DEVLOG_COMPOSE_DIR", str(tmp_path))
        assert resolve_compose_dir(InstallMode.DOCKER) == tmp_path

    def test_metadata_install_root(self, tmp_path):
        meta = InstallationMetadata(
            mode=InstallMode.DOCKER,
            version="1.0.0",
            install_root=tmp_path,
        )
        assert resolve_compose_dir(InstallMode.DOCKER, meta) == tmp_path

    def test_cwd_with_compose_file(self, tmp_path, monkeypatch):
        monkeypatch.delenv("DEVLOG_COMPOSE_DIR", raising=False)
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(tmp_path)
        assert resolve_compose_dir(InstallMode.DOCKER) == tmp_path

    def test_non_docker_mode_returns_none(self):
        assert resolve_compose_dir(InstallMode.SYSTEM) is None


class TestRunCommand:
    def test_successful_command(self):
        rc, stdout, stderr = run_command(["echo", "hello"])
        assert rc == 0
        assert "hello" in stdout

    def test_missing_command(self):
        rc, stdout, stderr = run_command(["nonexistent_command_xyz"])
        assert rc == -1
        assert "Command not found" in stderr

    def test_timeout(self):
        rc, stdout, stderr = run_command(["sleep", "10"], timeout=1)
        assert rc == -2
        assert "timed out" in stderr

    def test_nonzero_exit(self):
        rc, stdout, stderr = run_command(["false"])
        assert rc == 1


class TestGetServiceStatus:
    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_running(self, mock_run):
        mock_run.side_effect = [
            (0, "active", ""),
            (0, "1234", ""),
            (0, "  01:30", ""),
        ]
        status = get_service_status(ServiceBackend.SYSTEMD)
        assert status.status == ServiceStatus.RUNNING
        assert status.pid == 1234
        assert status.uptime == "01:30"
        assert mock_run.call_args_list[0].args[0] == [
            "systemctl",
            "is-active",
            "devlog-web.service",
        ]

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_user_uses_user_flag(self, mock_run):
        mock_run.return_value = (0, "active", "")
        get_service_status(ServiceBackend.SYSTEMD_USER)
        assert mock_run.call_args_list[0].args[0] == [
            "systemctl",
            "--user",
            "is-active",
            "devlog-web.service",
        ]

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_inactive(self, mock_run):
        mock_run.return_value = (0, "inactive", "")
        status = get_service_status(ServiceBackend.SYSTEMD)
        assert status.status == ServiceStatus.INSTALLED

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_failed(self, mock_run):
        mock_run.return_value = (0, "failed", "")
        status = get_service_status(ServiceBackend.SYSTEMD)
        assert status.status == ServiceStatus.FAILED

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_activating(self, mock_run):
        mock_run.return_value = (0, "activating", "")
        status = get_service_status(ServiceBackend.SYSTEMD)
        assert status.status == ServiceStatus.DEGRADED

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_unknown_state(self, mock_run):
        mock_run.return_value = (0, "some-unknown-state", "")
        status = get_service_status(ServiceBackend.SYSTEMD)
        assert status.status == ServiceStatus.UNMANAGED

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_running(self, mock_run):
        ps_output = json.dumps({"Service": "blog", "State": "running"})
        mock_run.return_value = (0, ps_output, "")
        status = get_service_status(ServiceBackend.DOCKER)
        assert status.status == ServiceStatus.RUNNING
        assert status.details["service"] == "blog"

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_failed(self, mock_run):
        ps_output = json.dumps({"Service": "blog", "State": "exited"})
        mock_run.return_value = (0, ps_output, "")
        status = get_service_status(ServiceBackend.DOCKER)
        assert status.status == ServiceStatus.FAILED

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_compose_dir_and_file_are_passed(self, mock_run, tmp_path):
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        mock_run.return_value = (0, "", "")
        get_service_status(ServiceBackend.DOCKER, compose_dir=tmp_path)
        cmd = mock_run.call_args.args[0]
        assert "--project-directory" in cmd
        assert str(tmp_path) in cmd
        assert "-f" in cmd
        assert str(tmp_path / "docker-compose.yml") in cmd

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_compose_dir_without_compose_file(self, mock_run, tmp_path):
        mock_run.return_value = (0, "", "")
        get_service_status(ServiceBackend.DOCKER, compose_dir=tmp_path)
        cmd = mock_run.call_args.args[0]
        assert "--project-directory" in cmd
        assert "-f" not in cmd

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_error(self, mock_run):
        mock_run.return_value = (1, "", "error")
        status = get_service_status(ServiceBackend.DOCKER)
        assert status.status == ServiceStatus.UNMANAGED

    @patch("app.deployment.lifecycle.run_command")
    def test_unsupported_component(self, mock_run):
        status = get_service_status(ServiceBackend.DOCKER, component="scheduler")
        assert status.status == ServiceStatus.UNMANAGED
        assert "Unsupported component" in status.details["error"]
        mock_run.assert_not_called()

    def test_foreground(self):
        status = get_service_status(ServiceBackend.FOREGROUND)
        assert status.status == ServiceStatus.UNMANAGED
        assert "hint" in status.details

    def test_unknown_backend(self):
        status = get_service_status(ServiceBackend.UNKNOWN)
        assert status.status == ServiceStatus.UNMANAGED


class TestStartService:
    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = start_service(ServiceBackend.SYSTEMD)
        assert ok is True
        assert mock_run.call_args.args[0] == ["systemctl", "start", "devlog-web.service"]

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_user_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = start_service(ServiceBackend.SYSTEMD_USER)
        assert ok is True
        assert mock_run.call_args.args[0] == ["systemctl", "--user", "start", "devlog-web.service"]

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_failure(self, mock_run):
        mock_run.return_value = (1, "", "error")
        ok, msg = start_service(ServiceBackend.SYSTEMD)
        assert ok is False

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = start_service(ServiceBackend.DOCKER)
        assert ok is True
        assert mock_run.call_args.args[0][-3:] == ["up", "-d", "blog"]

    def test_foreground(self):
        ok, msg = start_service(ServiceBackend.FOREGROUND)
        assert ok is False
        assert "foreground" in msg.lower()

    def test_unknown(self):
        ok, msg = start_service(ServiceBackend.UNKNOWN)
        assert ok is False

    def test_unsupported_docker_component(self):
        ok, msg = start_service(ServiceBackend.DOCKER, component="scheduler")
        assert ok is False
        assert "Unsupported component" in msg


class TestStopService:
    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = stop_service(ServiceBackend.SYSTEMD)
        assert ok is True
        assert mock_run.call_args.args[0] == ["systemctl", "stop", "devlog-web.service"]

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = stop_service(ServiceBackend.DOCKER)
        assert ok is True
        assert mock_run.call_args.args[0][-2:] == ["stop", "blog"]

    def test_foreground(self):
        ok, msg = stop_service(ServiceBackend.FOREGROUND)
        assert ok is False


class TestRestartService:
    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = restart_service(ServiceBackend.SYSTEMD)
        assert ok is True
        assert mock_run.call_args.args[0] == ["systemctl", "restart", "devlog-web.service"]

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_success(self, mock_run):
        mock_run.return_value = (0, "", "")
        ok, msg = restart_service(ServiceBackend.DOCKER)
        assert ok is True
        assert mock_run.call_args.args[0][-2:] == ["restart", "blog"]

    def test_foreground(self):
        ok, msg = restart_service(ServiceBackend.FOREGROUND)
        assert ok is False


class TestGetLogs:
    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_logs(self, mock_run):
        mock_run.return_value = (0, "log line 1\nlog line 2", "")
        ok, output = get_logs(ServiceBackend.SYSTEMD, tail=10)
        assert ok is True
        assert "log line 1" in output
        assert mock_run.call_args.args[0] == [
            "journalctl",
            "-u",
            "devlog-web.service",
            "--no-pager",
            "-n",
            "10",
        ]

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_user_logs_include_user_flag(self, mock_run):
        mock_run.return_value = (0, "log", "")
        get_logs(ServiceBackend.SYSTEMD_USER, tail=5)
        cmd = mock_run.call_args.args[0]
        assert cmd[:2] == ["journalctl", "--user"]
        assert "-u" in cmd
        assert "devlog-web.service" in cmd

    @patch("app.deployment.lifecycle.run_command")
    def test_systemd_component_unit(self, mock_run):
        mock_run.return_value = (0, "scheduler logs", "")
        ok, output = get_logs(ServiceBackend.SYSTEMD, component="scheduler")
        assert ok is True
        assert "devlog-scheduler.service" in mock_run.call_args.args[0]

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_logs(self, mock_run):
        mock_run.return_value = (0, "container log", "")
        ok, output = get_logs(ServiceBackend.DOCKER, tail=50)
        assert ok is True
        assert "container log" in output
        assert mock_run.call_args.args[0][-3:] == ["logs", "--tail=50", "blog"]

    @patch("app.deployment.lifecycle.run_command")
    def test_docker_worker_maps_to_celery(self, mock_run):
        mock_run.return_value = (0, "worker log", "")
        ok, output = get_logs(ServiceBackend.DOCKER, component="worker")
        assert ok is True
        assert mock_run.call_args.args[0][-1] == "celery"

    def test_foreground_logs(self):
        ok, output = get_logs(ServiceBackend.FOREGROUND)
        assert ok is False
        assert "foreground" in output.lower()

    @patch("app.deployment.lifecycle.follow_command")
    def test_follow_mode(self, mock_follow):
        mock_follow.return_value = (0, "")
        ok, output = get_logs(ServiceBackend.SYSTEMD, follow=True)
        assert ok is True
        assert "-f" in mock_follow.call_args.args[0]

    @patch("app.deployment.lifecycle.run_command")
    def test_non_follow_mode_uses_a_bounded_command(self, mock_run):
        mock_run.return_value = (0, "log output", "")
        ok, output = get_logs(ServiceBackend.SYSTEMD, follow=False)
        assert ok is True
        assert output == "log output"
        assert mock_run.call_args.kwargs["timeout"] == 30

    @patch("app.deployment.lifecycle.run_command")
    def test_unsupported_component(self, mock_run):
        ok, output = get_logs(ServiceBackend.DOCKER, component="scheduler")
        assert ok is False
        assert "Unsupported component" in output
        mock_run.assert_not_called()
