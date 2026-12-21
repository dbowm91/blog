from __future__ import annotations

from unittest.mock import patch

import pytest
from click.testing import CliRunner

from devlog_cli.main import main


@pytest.fixture
def runner():
    return CliRunner()


class TestDeployRenderHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["deploy", "render", "--help"])
        assert result.exit_code == 0
        assert "--mode" in result.output
        assert "--target" in result.output

    def test_mode_required(self, runner):
        result = runner.invoke(main, ["deploy", "render"])
        assert result.exit_code != 0
        assert (
            "Missing" in result.output
            or "required" in result.output.lower()
            or "Error" in result.output
        )

    def test_user_flag_accepted(self, runner):
        result = runner.invoke(main, ["deploy", "render", "--help"])
        assert "--user" in result.output


class TestDeployInstallHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["deploy", "install", "--help"])
        assert result.exit_code == 0
        assert "--mode" in result.output
        assert "--force" in result.output
        assert "--dry-run" in result.output

    def test_user_flag_accepted(self, runner):
        result = runner.invoke(main, ["deploy", "install", "--help"])
        assert "--user" in result.output


class TestDeployCheckHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["deploy", "check", "--help"])
        assert result.exit_code == 0
        assert "--mode" in result.output

    def test_user_flag_accepted(self, runner):
        result = runner.invoke(main, ["deploy", "check", "--help"])
        assert "--user" in result.output


class TestStartHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["start", "--help"])
        assert result.exit_code == 0


class TestStopHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["stop", "--help"])
        assert result.exit_code == 0


class TestRestartHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["restart", "--help"])
        assert result.exit_code == 0


class TestStatusHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["status", "--help"])
        assert result.exit_code == 0


class TestLogsHelp:
    def test_help(self, runner):
        result = runner.invoke(main, ["logs", "--help"])
        assert result.exit_code == 0


class TestDeployRenderExitCodes:
    @patch("app.services.operations.deploy.deploy_render")
    def test_success_returns_zero(self, mock_render, runner):
        from app.services.operations.deploy import DeployRenderResult

        mock_render.return_value = DeployRenderResult(
            ok=True,
            code="deploy.render.ok",
            summary="Rendered 1 file(s)",
            files=[],
        )
        result = runner.invoke(main, ["deploy", "render", "--mode", "system"])
        assert result.exit_code == 0

    @patch("app.services.operations.deploy.deploy_render")
    def test_failure_returns_nonzero(self, mock_render, runner):
        from app.services.operations.deploy import DeployRenderResult

        mock_render.return_value = DeployRenderResult(
            ok=False,
            code="deploy.render.error",
            summary="Failed to render",
        )
        result = runner.invoke(main, ["deploy", "render", "--mode", "system"])
        assert result.exit_code != 0

    @patch("app.services.operations.deploy.deploy_render")
    def test_print_writes_content_to_stdout_in_human_mode(self, mock_render, runner):
        from app.services.operations.deploy import DeployRenderResult

        mock_render.return_value = DeployRenderResult(
            ok=True,
            code="deploy.render.ok",
            summary="Rendered 1 file(s)",
            files=[
                {
                    "target": "compose",
                    "filename": "docker-compose.yml",
                    "description": "Compose configuration",
                    "content": "services:\n",
                }
            ],
        )
        result = runner.invoke(
            main,
            ["deploy", "render", "--mode", "docker", "--target", "compose", "--print"],
        )

        assert result.exit_code == 0
        assert result.stdout == "--- compose: docker-compose.yml ---\nservices:\n"
        assert result.stderr == "1 file(s) rendered for docker\n"


class TestDeployInstallExitCodes:
    @patch("app.services.operations.deploy.deploy_install")
    def test_dry_run_returns_zero(self, mock_install, runner):
        from app.services.operations.deploy import DeployInstallResult

        mock_install.return_value = DeployInstallResult(
            ok=True,
            code="deploy.install.ok",
            summary="Dry run: Installed 1 file(s).",
        )
        result = runner.invoke(main, ["deploy", "install", "--mode", "system", "--dry-run"])
        assert result.exit_code == 0

    @patch("app.services.operations.deploy.deploy_install")
    def test_failure_returns_nonzero(self, mock_install, runner):
        from app.services.operations.deploy import DeployInstallResult

        mock_install.return_value = DeployInstallResult(
            ok=False,
            code="deploy.install.failed",
            summary="Failed to install",
        )
        result = runner.invoke(main, ["deploy", "install", "--mode", "system"])
        assert result.exit_code != 0


class TestHeaderCommandRegistered:
    def test_render_command_is_registered(self, runner):
        from devlog_cli.main import main

        deploy_group = main.commands["deploy"]
        commands = getattr(deploy_group, "commands", {})
        assert "render" in commands
        assert "install" in commands
        assert "check" in commands

    def test_generated_header_command_has_no_nonexistent_subcommand(self, runner):
        from app.config.model import DevLogConfig
        from app.deployment.compose import render_compose, render_compose_env
        from app.deployment.model import DeploymentContext
        from app.filesystem.layout import InstallMode

        ctx = DeploymentContext.from_config(DevLogConfig(), mode=InstallMode.DOCKER)
        for content in (render_compose(ctx).content, render_compose_env(ctx).content):
            assert "devlog deploy render --mode docker --target compose" in content
            assert "devlog deploy compose" not in content


class TestLifecycleModeOption:
    @patch("app.services.operations.deploy.lifecycle_start")
    def test_start_passes_mode(self, mock_start, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_start.return_value = LifecycleResult(
            ok=True,
            code="lifecycle.start.ok",
            summary="Service started.",
            backend="systemd",
        )
        result = runner.invoke(main, ["start", "--mode", "system"])
        assert result.exit_code == 0
        mock_start.assert_called_once_with(mode="system")

    @patch("app.services.operations.deploy.lifecycle_status")
    def test_status_passes_mode(self, mock_status, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_status.return_value = LifecycleResult(
            ok=True,
            code="lifecycle.status.ok",
            summary="ok",
            backend="systemd",
        )
        result = runner.invoke(main, ["status", "--mode", "user"])
        assert result.exit_code == 0
        mock_status.assert_called_once_with(mode="user")

    @patch("app.services.operations.deploy.lifecycle_logs")
    def test_logs_passes_mode(self, mock_logs, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_logs.return_value = LifecycleResult(
            ok=True,
            code="lifecycle.logs.ok",
            summary="ok",
            backend="docker",
        )
        result = runner.invoke(main, ["logs", "--mode", "docker", "-c", "worker", "--tail", "5"])
        assert result.exit_code == 0
        mock_logs.assert_called_once_with(follow=False, tail=5, component="worker", mode="docker")

    def test_lifecycle_help_lists_mode(self, runner):
        for command in ("start", "stop", "restart", "status", "logs"):
            result = runner.invoke(main, [command, "--help"])
            assert result.exit_code == 0
            assert "--mode" in result.output


class TestLifecycleExitCodes:
    @patch("app.services.operations.deploy.lifecycle_start")
    def test_start_success_returns_zero(self, mock_start, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_start.return_value = LifecycleResult(
            ok=True,
            code="lifecycle.start.ok",
            summary="Service started.",
            backend="systemd",
        )
        result = runner.invoke(main, ["start"])
        assert result.exit_code == 0

    @patch("app.services.operations.deploy.lifecycle_start")
    def test_start_failure_returns_nonzero(self, mock_start, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_start.return_value = LifecycleResult(
            ok=False,
            code="lifecycle.start.failed",
            summary="Failed to start service.",
            backend="systemd",
        )
        result = runner.invoke(main, ["start"])
        assert result.exit_code != 0

    @patch("app.services.operations.deploy.lifecycle_stop")
    def test_stop_failure_returns_nonzero(self, mock_stop, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_stop.return_value = LifecycleResult(
            ok=False,
            code="lifecycle.stop.failed",
            summary="Failed to stop service.",
            backend="systemd",
        )
        result = runner.invoke(main, ["stop"])
        assert result.exit_code != 0

    @patch("app.services.operations.deploy.lifecycle_restart")
    def test_restart_failure_returns_nonzero(self, mock_restart, runner):
        from app.services.operations.deploy import LifecycleResult

        mock_restart.return_value = LifecycleResult(
            ok=False,
            code="lifecycle.restart.failed",
            summary="Failed to restart service.",
            backend="systemd",
        )
        result = runner.invoke(main, ["restart"])
        assert result.exit_code != 0
