from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest
from click.testing import CliRunner

from devlog_cli.main import main

_TEST_ENV = {
    "SECRET_KEY": "test-secret-key-for-cli-testing-1234567890",
    "ADMIN_PASSWORD": "test-admin-password-1234567890",
}


@pytest.fixture
def runner():
    return CliRunner(env=_TEST_ENV)


@pytest.fixture
def isolated_config_environment(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in ("DEVLOG_CONFIG", "DEVLOG_CONFIG_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("devlog_cli.context._system_install_detected", lambda: False)
    monkeypatch.chdir(work)
    return tmp_path


def _write_config(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def _minimal_toml() -> str:
    return textwrap.dedent("""\
        config_version = 1

        [app]
        title = "Test Blog"
        description = "A test blog"
        posts_per_page = 10
        max_viewed_posts = 100
        session_lifetime_hours = 24
        session_ip_binding = "warn"
        tag_cache_ttl_seconds = 60
        dashboard_per_page = 20
        subscribers_per_page = 50
        media_per_page = 50
        media_max_files = 1000
        max_upload_size = 10485760
        export_batch_size = 500
        fts_result_limit = 100
        page_view_buffer_size = 0
        token_enumeration_delay = 0.1
        login_failure_delay = 0.1
        preview_token_expiry_days = 7
        analytics_days_min = 7
        analytics_days_max = 365

        [admin]
        username = "admin"

        [server]
        host = "0.0.0.0"
        port = 5000
        debug = false

        [author]
        name = ""
        role = ""
        avatar = ""

        [site]
        base_url = "http://localhost:5000"
        cdn_url = ""
        related_posts_count = 3

        [email]
        smtp_host = ""
        smtp_port = 587
        smtp_user = ""
        smtp_password = ""
        from_address = "blog@example.com"
        smtp_timeout = 30

        [newsletter]
        send_time = "08:00"
        confirmation_expiry_hours = 1
        max_retry_attempts = 5

        [comments]
        min_length = 3
        max_length = 5000
        rate_limit_per_ip = "5 per minute"
        rate_limit_per_post = "3 per minute"
        notify_pending = false
        spam_words = ""

        [themes]
        external_dir = ""
        allow_external = true
        strict_validation = false
        default_dark = "Catppuccin Mocha"
        default_light = "Catppuccin Latte"
        default_scheme = "system"

        [database]
        uri = ""
        pool_size = 10
        max_overflow = 20
        pool_recycle = 3600

        [redis]
        url = "redis://localhost:6379/0"
        cache_url = ""
        rate_limit_url = ""

        [celery]
        broker_url = ""

        [scheduler]
        enabled = false

        [storage]
        backend = "local"
        s3_bucket = ""
        s3_region = ""
        s3_access_key = ""
        s3_secret_key = ""
        s3_endpoint = ""
        s3_public_url = ""

        [health]
        check_secret = ""

        [metrics]
        enabled = false
        secret = ""

        [backup]
        data_backup_dir = "backups"
        encryption_key = ""

        [security]
        max_failed_attempts = 5
        lockout_duration_minutes = 15

        [webhook]
        timeout = 10
        encryption_key = ""

        [logging]
        level = "INFO"

        [search]
        provider = "sqlite"
    """)


class TestConfigCheck:
    def test_check_ok(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        assert result.exit_code == 0

    def test_check_json_output(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--json", "config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["code"] in ("config.check.ok", "config.check.warnings")
        assert "findings" in data["details"]

    def test_check_production_elevates_warnings(self, runner, tmp_path):
        toml = (
            _minimal_toml()
            .replace("debug = false", "debug = true")
            .replace(
                'base_url = "http://localhost:5000"',
                'base_url = "https://example.com"',
            )
        )
        config_file = _write_config(tmp_path / "config.toml", toml)
        result = runner.invoke(
            main,
            ["config", "check", "--config", str(config_file), "--production"],
            env={"FLASK_ENV": "production"},
        )
        assert result.exit_code != 0

    def test_check_allow_warnings_exits_successfully_with_warnings(self, runner, tmp_path):
        toml = _minimal_toml().replace("login_failure_delay = 0.1", "login_failure_delay = 0.05")
        config_file = _write_config(tmp_path / "config.toml", toml)
        result = runner.invoke(
            main,
            [
                "--json",
                "config",
                "check",
                "--config",
                str(config_file),
                "--no-filesystem",
                "--allow-warnings",
            ],
        )
        data = json.loads(result.output)
        assert result.exit_code == 0, result.output
        assert data["code"] == "config.check.warnings"
        codes = [f["code"] for f in data["details"]["findings"]]
        assert "security.login_failure_delay_low" in codes

    def test_check_without_allow_warnings_stays_degraded(self, runner, tmp_path):
        toml = _minimal_toml().replace("login_failure_delay = 0.1", "login_failure_delay = 0.05")
        config_file = _write_config(tmp_path / "config.toml", toml)
        result = runner.invoke(
            main,
            ["--json", "config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        data = json.loads(result.output)
        assert result.exit_code == 8
        assert data["status"] == "degraded"

    def test_check_allow_warnings_still_fails_on_errors(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        empty_env = tmp_path / "empty.env"
        empty_env.write_text("")
        result = runner.invoke(
            main,
            ["config", "check", "--config", str(config_file), "--allow-warnings"],
            env={
                "SECRET_KEY": "",
                "ADMIN_PASSWORD": "test-password-123",
                "DEVLOG_ENV_FILE": str(empty_env),
            },
        )
        assert result.exit_code != 0

    def test_check_no_filesystem(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        assert result.exit_code == 0

    def test_check_reads_the_config_named_by_the_group(self, runner, tmp_path):
        """`devlog --config PATH config check` checks PATH.

        The group and the command both offer --config. The command's own
        value wins; without one the group's applies.
        """
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "check", "--no-filesystem"],
        )
        assert result.exit_code == 0, result.output

    def test_check_accepts_the_paths_section_and_the_top_level_scalars(self, runner, tmp_path):
        """`[paths]` and `session_cookie_secure` are configuration the loader reads.

        The schema check reported both as unknown, and a versioned file with
        an unknown key fails the check outright.
        """
        toml = _minimal_toml().replace(
            "config_version = 1\n",
            "config_version = 1\nsession_cookie_secure = false\n",
            1,
        ) + (
            "\n[paths]\n"
            'data_dir = "/srv/data"\n'
            'log_dir = "/srv/logs"\n'
            'runtime_dir = "/srv/run"\n'
            'uploads_dir = "/srv/data/uploads"\n'
        )
        config_file = _write_config(tmp_path / "config.toml", toml)
        result = runner.invoke(
            main,
            ["--json", "config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        data = json.loads(result.output)
        codes = [f["code"] for f in data["details"]["findings"]]
        assert [c for c in codes if c.startswith("schema.unknown")] == []
        assert result.exit_code != 3, data

    def test_check_missing_secret_key(self, runner, tmp_path):
        toml = _minimal_toml()
        config_file = _write_config(tmp_path / "config.toml", toml)
        empty_env = tmp_path / "empty.env"
        empty_env.write_text("")
        result = runner.invoke(
            main,
            ["config", "check", "--config", str(config_file)],
            env={
                "SECRET_KEY": "",
                "ADMIN_PASSWORD": "test-password-123",
                "DEVLOG_ENV_FILE": str(empty_env),
            },
        )
        assert result.exit_code != 0

    def test_check_json_failure(self, runner, tmp_path):
        toml = _minimal_toml()
        config_file = _write_config(tmp_path / "config.toml", toml)
        empty_env = tmp_path / "empty.env"
        empty_env.write_text("")
        result = runner.invoke(
            main,
            ["--json", "config", "check", "--config", str(config_file)],
            env={
                "SECRET_KEY": "",
                "ADMIN_PASSWORD": "test-password-123",
                "DEVLOG_ENV_FILE": str(empty_env),
            },
        )
        data = json.loads(result.output)
        assert data["ok"] is False
        assert data["code"] == "config.check.failed"
        assert len(data["details"]["findings"]) > 0


class TestConfigShow:
    def test_show_redacts_secrets(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        env_file = _write_config(
            tmp_path / ".env",
            "SECRET_KEY=my-super-secret-key-123456789012\n"
            "ADMIN_PASSWORD=my-admin-password-1234567890\n",
        )
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--env-file",
                str(env_file),
                "config",
                "show",
            ],
        )
        assert result.exit_code == 0
        assert "my-super-secret-key" not in result.output
        assert "my-admin-password" not in result.output

    def test_show_json_output(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "show"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.show"
        assert "details" in data

    def test_show_redacts_the_ai_key(self, runner, tmp_path):
        """The key is redacted in the listing of the configuration."""
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        secret = "sk-live-a-secret-value-that-must-not-be-printed"
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "show"],
            env={"AI_API_KEY": secret},
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["details"]["ai"]["api_key"] != secret
        assert secret not in result.output

    def test_show_effective(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "show", "--effective"],
        )
        assert result.exit_code == 0

    def test_show_json_effective(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "show", "--effective"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.show.effective"


class TestConfigExplain:
    def test_explain_valid_field(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "explain", "email.smtp_host"],
        )
        assert result.exit_code == 0
        assert "email.smtp_host" in result.output

    def test_explain_a_path_field(self, runner, tmp_path):
        """The paths section is configuration the loader reads, so it explains."""
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "explain", "paths.data_dir"],
        )
        assert result.exit_code == 0
        assert "paths.data_dir" in result.output

    def test_explain_a_path_field_json_output(self, runner, tmp_path):
        """A path names the variable that overrides it."""
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--json",
                "config",
                "explain",
                "paths.uploads_dir",
            ],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["details"]["field"] == "paths.uploads_dir"
        assert data["details"]["type"] == "str"
        assert data["details"]["default"] == ""
        assert data["details"]["env_var"] == "DEVLOG_UPLOADS_DIR"
        assert data["details"]["is_secret"] is False

    def test_explain_an_ai_field(self, runner, tmp_path):
        """The ai section is configuration the loader reads, so it explains."""
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "explain", "ai.provider"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["details"]["field"] == "ai.provider"
        assert data["details"]["type"] == "str"
        assert data["details"]["default"] == "openai_compatible"
        assert data["details"]["env_var"] == "AI_PROVIDER"

    def test_explain_the_ai_key_names_its_source_without_printing_it(self, runner, tmp_path):
        """The key is a secret: the command says where it came from, not what it is."""
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        secret = "sk-live-a-secret-value-that-must-not-be-printed"
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "explain", "ai.api_key"],
            env={"AI_API_KEY": secret},
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["details"]["is_secret"] is True
        assert data["details"]["effective_value"] == "<redacted>"
        assert data["details"]["env_var"] == "AI_API_KEY"
        assert secret not in result.output

    def test_explain_json_output(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "explain", "server.debug"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.explain"
        assert data["details"]["type"] == "bool"
        assert data["details"]["default"] is False

    def test_explain_secret_field_redacted(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        env_file = _write_config(
            tmp_path / ".env",
            "SECRET_KEY=my-super-secret-key-123456789012\n",
        )
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--env-file",
                str(env_file),
                "config",
                "explain",
                "email.smtp_password",
            ],
        )
        assert result.exit_code == 0
        assert "my-super-secret-key" not in result.output

    def test_explain_invalid_field_path(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "explain", "invalid"],
        )
        assert result.exit_code != 0

    def test_explain_unknown_field(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "explain", "nonexistent.field"],
        )
        assert result.exit_code != 0


class TestConfigPaths:
    def test_paths_shows_config(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "config", "paths"],
        )
        assert result.exit_code == 0
        assert str(config_file) in result.output

    def test_paths_json_output(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--config", str(config_file), "--json", "config", "paths"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.paths"
        assert "config_file" in data["details"]
        assert "env_file" in data["details"]
        assert data["details"]["config_file"]["selected"] == str(config_file)

    def test_paths_no_config_found(self, runner, tmp_path):
        result = runner.invoke(
            main,
            ["config", "paths"],
        )
        assert result.exit_code == 0

    def test_paths_with_env_file(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        env_file = _write_config(tmp_path / ".env", "SECRET_KEY=test\n")
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--env-file",
                str(env_file),
                "config",
                "paths",
            ],
        )
        assert result.exit_code == 0
        assert str(env_file) in result.output


class TestConfigInit:
    def test_init_creates_config(self, runner, tmp_path):
        output = tmp_path / "config.toml"
        result = runner.invoke(
            main,
            ["config", "init", "--profile", "development", "--output", str(output)],
        )
        assert result.exit_code == 0
        assert output.exists()
        content = output.read_text()
        assert "config_version" in content
        assert "[server]" in content

    def test_init_json_output(self, runner, tmp_path):
        output = tmp_path / "config.toml"
        result = runner.invoke(
            main,
            ["--json", "config", "init", "--profile", "development", "--output", str(output)],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.init.ok"
        assert data["details"]["profile"] == "development"

    def test_init_refuses_overwrite_without_force(self, runner, tmp_path):
        output = tmp_path / "config.toml"
        output.write_text("existing content")
        result = runner.invoke(
            main,
            ["config", "init", "--profile", "development", "--output", str(output)],
        )
        assert result.exit_code != 0
        assert output.read_text() == "existing content"

    def test_init_force_overwrites_with_backup(self, runner, tmp_path):
        output = tmp_path / "config.toml"
        output.write_text("existing content")
        result = runner.invoke(
            main,
            ["config", "init", "--profile", "development", "--output", str(output), "--force"],
        )
        assert result.exit_code == 0
        assert output.read_text() != "existing content"
        backups = list(tmp_path.glob("config.toml.backup.*"))
        assert len(backups) == 1
        assert backups[0].read_text() == "existing content"

    def test_init_all_profiles(self, runner, tmp_path):
        for profile in ["development", "native-production", "docker-production", "minimal", "full"]:
            output = tmp_path / f"{profile}.toml"
            result = runner.invoke(
                main,
                ["config", "init", "--profile", profile, "--output", str(output)],
            )
            assert result.exit_code == 0, f"Profile {profile} failed"
            assert output.exists()

    def test_init_invalid_profile(self, runner, tmp_path):
        result = runner.invoke(
            main,
            ["config", "init", "--profile", "nonexistent"],
        )
        assert result.exit_code != 0


class TestConfigMigrate:
    def test_migrate_dry_run(self, runner, tmp_path):
        toml = _minimal_toml().replace("config_version = 1", "# no version")
        config_file = _write_config(tmp_path / "config.toml", toml)
        result = runner.invoke(
            main,
            ["config", "migrate", "--config", str(config_file), "--dry-run"],
        )
        assert result.exit_code == 0
        assert "dry_run" in result.output or "Migration plan" in result.output

    def test_migrate_dry_run_json(self, runner, tmp_path):
        toml = _minimal_toml().replace("config_version = 1", "# no version")
        config_file = _write_config(tmp_path / "config.toml", toml)
        result = runner.invoke(
            main,
            ["--json", "config", "migrate", "--config", str(config_file), "--dry-run"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.migrate.dry_run"
        assert "needs_migration" in data["details"]

    def test_migrate_already_current(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["config", "migrate", "--config", str(config_file)],
        )
        assert result.exit_code == 0
        assert "no migration needed" in result.output or "current" in result.output

    def test_migrate_stamps_version_and_preserves_values(self, runner, tmp_path):
        import tomllib

        from app.config.model import CONFIG_VERSION

        toml = _minimal_toml().replace("config_version = 1\n", "")
        prefix = textwrap.dedent("""\
            secret_key = "migrated-secret-key-value"
            admin_password = "migrated-admin-password"
            session_cookie_secure = false
            proxy_count = 3
            flask_env = "production"
            nested_meta = { owner = "ops", enabled = true }
            allowed_hosts = ["example.com", "www.example.com"]

        """)
        config_file = _write_config(tmp_path / "config.toml", prefix + toml)

        result = runner.invoke(
            main,
            ["config", "migrate", "--config", str(config_file)],
        )

        assert result.exit_code == 0, result.output
        migrated = tomllib.loads(config_file.read_text())
        assert migrated["config_version"] == CONFIG_VERSION
        assert migrated["secret_key"] == "migrated-secret-key-value"
        assert migrated["admin_password"] == "migrated-admin-password"
        assert migrated["session_cookie_secure"] is False
        assert migrated["proxy_count"] == 3
        assert migrated["flask_env"] == "production"
        assert migrated["nested_meta"] == {"owner": "ops", "enabled": True}
        assert migrated["allowed_hosts"] == ["example.com", "www.example.com"]
        assert migrated["app"]["title"] == "Test Blog"
        assert migrated["newsletter"]["max_retry_attempts"] == 5
        assert list(tmp_path.glob("config.toml.backup.*"))

    def test_migrate_no_config_specified(self, runner, isolated_config_environment):
        result = runner.invoke(
            main,
            ["config", "migrate"],
        )
        assert result.exit_code != 0

    def test_migrate_missing_config_reports_structured_failure(
        self, runner, isolated_config_environment
    ):
        result = runner.invoke(main, ["--json", "config", "migrate"])

        assert result.exit_code != 0
        data = json.loads(result.output)
        assert data["ok"] is False
        assert data["code"] == "config.migrate.no_config"

    def test_migrate_uses_resolved_default_config_path(self, runner, isolated_config_environment):
        import tomllib

        from app.config.model import CONFIG_VERSION

        root = isolated_config_environment
        config_file = _write_config(
            root / "xdg" / "devlog" / "config.toml",
            _minimal_toml().replace("config_version = 1\n", ""),
        )

        result = runner.invoke(main, ["--json", "config", "migrate"])

        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.migrate.ok"
        assert data["details"]["path"] == str(config_file)
        migrated = tomllib.loads(config_file.read_text())
        assert migrated["config_version"] == CONFIG_VERSION
        assert list(config_file.parent.glob("config.toml.backup.*"))

    def test_migrate_explicit_config_wins_over_default_path(
        self, runner, isolated_config_environment
    ):
        import tomllib

        from app.config.model import CONFIG_VERSION

        root = isolated_config_environment
        toml = _minimal_toml().replace("config_version = 1\n", "")
        default_file = _write_config(root / "xdg" / "devlog" / "config.toml", toml)
        explicit_file = _write_config(root / "explicit.toml", toml)

        result = runner.invoke(
            main,
            ["--json", "config", "migrate", "--config", str(explicit_file)],
        )

        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["ok"] is True
        assert data["code"] == "config.migrate.ok"
        assert data["details"]["path"] == str(explicit_file)
        migrated = tomllib.loads(explicit_file.read_text())
        assert migrated["config_version"] == CONFIG_VERSION
        assert "config_version" not in tomllib.loads(default_file.read_text())

    def test_migrate_config_not_found(self, runner, tmp_path):
        result = runner.invoke(
            main,
            ["config", "migrate", "--config", str(tmp_path / "nonexistent.toml")],
        )
        assert result.exit_code != 0


class TestConfigHelp:
    def test_config_help(self, runner):
        result = runner.invoke(main, ["config", "--help"])
        assert result.exit_code == 0
        assert "check" in result.output
        assert "show" in result.output
        assert "explain" in result.output
        assert "paths" in result.output
        assert "init" in result.output
        assert "migrate" in result.output

    def test_config_check_help(self, runner):
        result = runner.invoke(main, ["config", "check", "--help"])
        assert result.exit_code == 0
        assert "--production" in result.output
        assert "--json" in result.output
        assert "--no-filesystem" in result.output

    def test_config_show_help(self, runner):
        result = runner.invoke(main, ["config", "show", "--help"])
        assert result.exit_code == 0
        assert "--effective" in result.output
        assert "--json" in result.output

    def test_config_explain_help(self, runner):
        result = runner.invoke(main, ["config", "explain", "--help"])
        assert result.exit_code == 0
        assert "FIELD" in result.output

    def test_config_paths_help(self, runner):
        result = runner.invoke(main, ["config", "paths", "--help"])
        assert result.exit_code == 0
        assert "--json" in result.output

    def test_config_init_help(self, runner):
        result = runner.invoke(main, ["config", "init", "--help"])
        assert result.exit_code == 0
        assert "--profile" in result.output
        assert "--force" in result.output
        assert "--output" in result.output

    def test_config_migrate_help(self, runner):
        result = runner.invoke(main, ["config", "migrate", "--help"])
        assert result.exit_code == 0
        assert "--dry-run" in result.output
        assert "--config" in result.output


class TestConfigGlobalOptions:
    def test_json_flag_passthrough(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--json", "config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ok" in data

    def test_verbose_flag(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--verbose", "config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        assert result.exit_code == 0

    def test_no_color_flag(self, runner, tmp_path):
        config_file = _write_config(tmp_path / "config.toml", _minimal_toml())
        result = runner.invoke(
            main,
            ["--no-color", "config", "check", "--config", str(config_file), "--no-filesystem"],
        )
        assert result.exit_code == 0


class TestTheRegistryMatchesTheModel:
    """The CLI keeps its own copy of the configuration, so it has to keep up.

    ``devlog_cli/commands/config.py`` holds the defaults rather than reading
    them from the model. A section the model gains and the copy does not is
    a field ``config explain`` answers "Unknown config field" for, so the two
    are compared here instead of being left to be found by a user.
    """

    def test_every_section_of_the_model_is_in_the_registry(self) -> None:
        from dataclasses import fields, is_dataclass

        from app.config.model import DevLogConfig
        from devlog_cli.commands.config import _SECTION_DEFAULTS

        config = DevLogConfig()
        model_sections = [
            f.name for f in fields(DevLogConfig) if is_dataclass(getattr(config, f.name))
        ]
        assert sorted(_SECTION_DEFAULTS) == sorted(model_sections)

    def test_every_default_in_the_registry_matches_the_model(self) -> None:
        from dataclasses import fields, is_dataclass

        from app.config.model import DevLogConfig
        from devlog_cli.commands.config import _SECTION_DEFAULTS

        config = DevLogConfig()
        mismatches = []
        for name, registry_defaults in _SECTION_DEFAULTS.items():
            section = getattr(config, name, None)
            if not is_dataclass(section):
                continue
            model_defaults = {f.name: getattr(section, f.name) for f in fields(section)}
            if set(registry_defaults) != set(model_defaults):
                mismatches.append(
                    (name, "fields", sorted(model_defaults), sorted(registry_defaults))
                )
                continue
            for field_name, value in model_defaults.items():
                if registry_defaults[field_name] != value:
                    mismatches.append((name, field_name, value, registry_defaults[field_name]))
        assert mismatches == [], mismatches


class TestTheAiKeyProvenance:
    """The key comes from the environment, and the command says which part.

    The loader never reads the key from the configuration file, and under
    the opencode_go provider it takes a different variable from the one
    the ordinary provider uses. A command that names the wrong source
    sends a reader looking in the wrong place, and a command that names
    the configuration file sends them looking where the key never is.
    """

    @pytest.fixture(autouse=True)
    def _no_ambient_ai_variables(self, monkeypatch):
        """The machine's own environment must not decide what these say."""
        for name in (
            "AI_PROVIDER",
            "AI_MODEL",
            "AI_BASE_URL",
            "AI_TIMEOUT_SECONDS",
            "AI_RATE_LIMIT_PER_USER",
            "AI_API_KEY",
            "OPENCODE_GO_API_KEY",
            "ADMIN_USERNAME",
        ):
            monkeypatch.delenv(name, raising=False)

    def _config(self, tmp_path, ai_section=""):
        return _write_config(tmp_path / "config.toml", _minimal_toml() + ai_section)

    def _explain(self, runner, config_file, env_file, field, env=None):
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--env-file",
                str(env_file),
                "--json",
                "config",
                "explain",
                field,
            ],
            env=env,
        )
        assert result.exit_code == 0, result.output
        return result

    def test_the_opencode_key_is_named_when_the_provider_uses_it(self, runner, tmp_path):
        """The provider decides which variable holds the key."""
        config_file = self._config(tmp_path, '\n[ai]\nprovider = "opencode_go"\n')
        env_file = _write_config(tmp_path / ".env", "")
        result = self._explain(
            runner,
            config_file,
            env_file,
            "ai.api_key",
            env={"OPENCODE_GO_API_KEY": "sk-opencode-1234567890"},
        )
        data = json.loads(result.output)
        assert data["details"]["source"] == "env"
        assert data["details"]["env_var"] == "OPENCODE_GO_API_KEY"
        assert data["details"]["env_source"] == "process"
        assert data["details"]["effective_value"] == "<redacted>"
        assert "sk-opencode" not in result.output

    def test_the_key_is_never_attributed_to_the_config_file(self, runner, tmp_path):
        """The loader ignores the key in the file, and so does the command."""
        config_file = self._config(tmp_path, '\n[ai]\napi_key = "sk-in-a-file-1234567890"\n')
        env_file = _write_config(tmp_path / ".env", "")
        result = self._explain(runner, config_file, env_file, "ai.api_key")
        data = json.loads(result.output)
        assert data["details"]["source"] == "default"
        assert data["details"]["env_source"] is None
        assert data["details"]["effective_value"] == "<redacted>"
        assert "sk-in-a-file" not in result.output

    def test_the_key_in_the_environment_file_is_named(self, runner, tmp_path):
        """A key set in the environment file is still the environment."""
        config_file = self._config(tmp_path, '\n[ai]\nprovider = "opencode_go"\n')
        env_file = _write_config(
            tmp_path / ".env",
            "OPENCODE_GO_API_KEY=sk-from-the-file-1234567890\n",
        )
        result = self._explain(runner, config_file, env_file, "ai.api_key")
        data = json.loads(result.output)
        assert data["details"]["source"] == "env"
        assert data["details"]["env_var"] == "OPENCODE_GO_API_KEY"
        assert data["details"]["env_source"] == "env_file"
        assert "sk-from-the-file" not in result.output

    def test_the_opencode_key_wins_over_the_ordinary_one(self, runner, tmp_path):
        """Under that provider the loader takes its own key, wherever it is."""
        config_file = self._config(tmp_path, '\n[ai]\nprovider = "opencode_go"\n')
        env_file = _write_config(
            tmp_path / ".env",
            "OPENCODE_GO_API_KEY=sk-from-the-file-1234567890\n",
        )
        result = self._explain(
            runner,
            config_file,
            env_file,
            "ai.api_key",
            env={"AI_API_KEY": "sk-ordinary-1234567890"},
        )
        data = json.loads(result.output)
        assert data["details"]["env_var"] == "OPENCODE_GO_API_KEY"
        assert data["details"]["env_source"] == "env_file"

    def test_the_opencode_key_is_ignored_for_another_provider(self, runner, tmp_path):
        """Another provider never looks at that variable."""
        config_file = self._config(tmp_path, "")
        env_file = _write_config(tmp_path / ".env", "")
        result = self._explain(
            runner,
            config_file,
            env_file,
            "ai.api_key",
            env={"OPENCODE_GO_API_KEY": "sk-opencode-1234567890"},
        )
        data = json.loads(result.output)
        assert data["details"]["source"] == "default"
        assert data["details"]["env_var"] == "AI_API_KEY"

    def test_show_effective_names_the_opencode_key(self, runner, tmp_path):
        """The same answer, from the command that lists every field."""
        config_file = self._config(tmp_path, '\n[ai]\nprovider = "opencode_go"\n')
        env_file = _write_config(tmp_path / ".env", "")
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--env-file",
                str(env_file),
                "--json",
                "config",
                "show",
                "--effective",
            ],
            env={"OPENCODE_GO_API_KEY": "sk-opencode-1234567890"},
        )
        assert result.exit_code == 0, result.output
        field = json.loads(result.output)["details"]["ai"]["api_key"]
        assert field["source"] == "env"
        assert field["env_var"] == "OPENCODE_GO_API_KEY"
        assert field["env_source"] == "process"
        assert "sk-opencode-1234567890" not in result.output

    def test_a_provider_set_to_an_empty_value_falls_through_to_the_file(self, runner, tmp_path):
        """A blank environment value means not provided, so the file supplies it."""
        config_file = self._config(tmp_path, "")
        env_file = _write_config(
            tmp_path / ".env",
            "AI_PROVIDER=opencode_go\nOPENCODE_GO_API_KEY=sk-from-the-file-1234567890\n",
        )
        result = self._explain(
            runner,
            config_file,
            env_file,
            "ai.api_key",
            env={"AI_PROVIDER": "", "AI_API_KEY": "sk-ordinary-1234567890"},
        )
        data = json.loads(result.output)
        assert data["details"]["env_var"] == "OPENCODE_GO_API_KEY"
        assert data["details"]["env_source"] == "env_file"

    def test_an_empty_opencode_key_is_not_the_key(self, runner, tmp_path):
        """The loader needs a value in it before it takes that key."""
        config_file = self._config(tmp_path, '\n[ai]\nprovider = "opencode_go"\n')
        env_file = _write_config(tmp_path / ".env", "")
        result = self._explain(
            runner,
            config_file,
            env_file,
            "ai.api_key",
            env={
                "OPENCODE_GO_API_KEY": "",
                "AI_API_KEY": "sk-ordinary-1234567890",
            },
        )
        data = json.loads(result.output)
        assert data["details"]["env_var"] == "AI_API_KEY"
        assert data["details"]["env_source"] == "process"

    def test_explain_names_the_variable_that_overrides_the_admin_username(self, runner, tmp_path):
        """The variable was named by the loader's own path, not the registry's."""
        config_file = self._config(tmp_path, "")
        env_file = _write_config(tmp_path / ".env", "")
        result = self._explain(
            runner,
            config_file,
            env_file,
            "admin.username",
            env={"ADMIN_USERNAME": "root"},
        )
        data = json.loads(result.output)
        assert data["details"]["env_var"] == "ADMIN_USERNAME"
        assert data["details"]["source"] == "env"

    def test_explain_names_the_variable_that_overrides_the_ai_rate_limit(self, runner, tmp_path):
        """The loader reads this one; the registry did not know it."""
        config_file = self._config(tmp_path, "")
        env_file = _write_config(tmp_path / ".env", "")
        result = self._explain(
            runner,
            config_file,
            env_file,
            "ai.rate_limit_per_user",
            env={"AI_RATE_LIMIT_PER_USER": "12"},
        )
        data = json.loads(result.output)
        assert data["details"]["env_var"] == "AI_RATE_LIMIT_PER_USER"
        assert data["details"]["source"] == "env"


class TestTheProvenanceMatchesTheLoader:
    """The command's answer must be the one the loader gives.

    Each case sets the environment one way and the files another, then
    asks both: the loader which key it would end up using, and the
    command which variable it names. The named variable must be the one
    that holds the key the loader chose.
    """

    CASES = [
        (
            "opencode key in the process",
            "opencode_go",
            "",
            {"OPENCODE_GO_API_KEY": "sk-opencode-1234567890"},
        ),
        (
            "opencode key in the file",
            "opencode_go",
            "OPENCODE_GO_API_KEY=sk-opencode-file-1234567890\n",
            {},
        ),
        (
            "opencode beats the plain one",
            "opencode_go",
            "",
            {
                "OPENCODE_GO_API_KEY": "sk-opencode-1234567890",
                "AI_API_KEY": "sk-process-1234567890",
            },
        ),
        ("plain key in the process", "", "", {"AI_API_KEY": "sk-process-1234567890"}),
        ("plain key in the file", "", "AI_API_KEY=sk-file-1234567890\n", {}),
        (
            "empty opencode key",
            "opencode_go",
            "",
            {"OPENCODE_GO_API_KEY": "", "AI_API_KEY": "sk-process-1234567890"},
        ),
        (
            "empty opencode key falls through to the file",
            "opencode_go",
            "OPENCODE_GO_API_KEY=sk-opencode-file-1234567890\n",
            {"OPENCODE_GO_API_KEY": "", "AI_API_KEY": "sk-process-1234567890"},
        ),
        (
            "empty provider falls through to the file",
            "",
            "AI_PROVIDER=opencode_go\nOPENCODE_GO_API_KEY=sk-opencode-file-1234567890\n",
            {"AI_PROVIDER": "", "AI_API_KEY": "sk-process-1234567890"},
        ),
        (
            "provider from the process",
            "",
            "",
            {"AI_PROVIDER": "opencode_go", "OPENCODE_GO_API_KEY": "sk-opencode-1234567890"},
        ),
        ("no key at all", "", "", {}),
    ]

    @pytest.fixture(autouse=True)
    def _no_ambient_ai_variables(self, monkeypatch):
        for name in ("AI_PROVIDER", "AI_API_KEY", "OPENCODE_GO_API_KEY"):
            monkeypatch.delenv(name, raising=False)

    @staticmethod
    def _file_value(file_vars: str, name: str) -> str | None:
        for line in file_vars.splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1]
        return None

    @pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
    def test_the_named_variable_holds_the_key_the_loader_uses(
        self, runner, tmp_path, monkeypatch, case
    ):
        from app.config.loader import load_effective_config

        _name, file_provider, file_vars, env = case

        toml = "config_version = 1\n"
        if file_provider:
            toml += f'\n[ai]\nprovider = "{file_provider}"\n'
        config_file = _write_config(tmp_path / "config.toml", toml)
        env_file = _write_config(tmp_path / ".env", file_vars)

        for key, value in env.items():
            monkeypatch.setenv(key, value)

        config = load_effective_config(config_path=config_file, env_file=env_file)
        result = runner.invoke(
            main,
            [
                "--config",
                str(config_file),
                "--env-file",
                str(env_file),
                "--json",
                "config",
                "explain",
                "ai.api_key",
            ],
        )
        assert result.exit_code == 0, result.output
        details = json.loads(result.output)["details"]

        if not config.ai.api_key:
            assert details["source"] in ("default", "env"), details
            return

        assert details["source"] == "env", details
        named = details["env_var"]
        assert named is not None, details
        value = env.get(named)
        if not (value or "").strip():
            value = self._file_value(file_vars, named)
        assert value == config.ai.api_key, (named, details)


class TestTheRegistryMatchesTheLoader:
    """The CLI keeps its own copy of the environment variables as well.

    The CLI holds the map from a variable to the field it writes rather
    than reading the loader's. A variable one side knows and the other
    does not is a setting the CLI either cannot explain or explains
    wrongly, so the two are compared here.
    """

    # The loader keeps the opencode_go key in a slot of its own and folds
    # it into ai.api_key when the provider asks for it. It is the one
    # loader path that is not a field of the model.
    PSEUDO_FIELDS = {"ai_opencode_go_api_key": "ai.opencode_go_api_key"}

    @staticmethod
    def _model_sections() -> dict[str, set[str]]:
        from dataclasses import fields, is_dataclass

        from app.config.model import DevLogConfig

        config = DevLogConfig()
        sections: dict[str, set[str]] = {}
        for f in fields(DevLogConfig):
            value = getattr(config, f.name)
            if is_dataclass(value):
                sections[f.name] = {sf.name for sf in fields(value)}
        return sections

    @staticmethod
    def _top_level_fields() -> set[str]:
        from dataclasses import fields, is_dataclass

        from app.config.model import DevLogConfig

        config = DevLogConfig()
        return {f.name for f in fields(DevLogConfig) if not is_dataclass(getattr(config, f.name))}

    @classmethod
    def _as_field(cls, path: str) -> str | None:
        """Turn a loader path into the field it writes."""
        if path in cls.PSEUDO_FIELDS:
            return cls.PSEUDO_FIELDS[path]
        if path in cls._top_level_fields():
            return path
        for section, names in cls._model_sections().items():
            for name in names:
                if path == f"{section}_{name}":
                    return f"{section}.{name}"
        return None

    @classmethod
    def _loader_fields(cls) -> dict[str, str]:
        from app.config.loader import _ENV_OVERRIDE_MAP

        fields_by_var: dict[str, str] = {}
        for var, path in _ENV_OVERRIDE_MAP.items():
            field = cls._as_field(path)
            assert field is not None, f"the loader's {path} is not a field of the model"
            fields_by_var[var] = field
        return fields_by_var

    def test_every_variable_the_loader_reads_is_in_the_registry(self) -> None:
        from devlog_cli.commands.config import _ENV_OVERRIDE_MAP

        missing = sorted(set(self._loader_fields()) - set(_ENV_OVERRIDE_MAP))
        assert missing == [], missing

    def test_the_registry_reads_no_variable_the_loader_does_not(self) -> None:
        from devlog_cli.commands.config import _ENV_OVERRIDE_MAP

        extra = sorted(set(_ENV_OVERRIDE_MAP) - set(self._loader_fields()))
        assert extra == [], extra

    def test_the_two_agree_on_the_field_each_variable_writes(self) -> None:
        from devlog_cli.commands.config import _ENV_OVERRIDE_MAP

        loader_fields = self._loader_fields()
        mismatches = [
            (var, loader_fields[var], _ENV_OVERRIDE_MAP[var])
            for var in sorted(loader_fields)
            if var in _ENV_OVERRIDE_MAP and loader_fields[var] != _ENV_OVERRIDE_MAP[var]
        ]
        assert mismatches == [], mismatches

    def test_every_variable_in_the_registry_points_at_a_field_that_exists(self) -> None:
        from devlog_cli.commands.config import _ENV_OVERRIDE_MAP

        known = {f"{s}.{n}" for s, names in self._model_sections().items() for n in names}
        known |= self._top_level_fields()
        known |= set(self.PSEUDO_FIELDS.values())
        unknown = sorted(
            f"{var} -> {path}" for var, path in _ENV_OVERRIDE_MAP.items() if path not in known
        )
        assert unknown == [], unknown

    def test_the_secret_fields_are_the_same_on_both_sides(self) -> None:
        from app.config.loader import _SECRET_FIELDS as LOADER_SECRETS
        from devlog_cli.commands.config import _SECRET_FIELDS as REGISTRY_SECRETS

        loader_secrets = {self._as_field(path) for path in LOADER_SECRETS}
        assert None not in loader_secrets
        assert sorted(loader_secrets) == sorted(REGISTRY_SECRETS)

    def test_no_loader_path_can_name_two_fields(self) -> None:
        """A path that could be read two ways would be read one way by accident."""
        from app.config.loader import _ENV_OVERRIDE_MAP

        ambiguous = []
        for path in sorted(set(_ENV_OVERRIDE_MAP.values())):
            matches = [
                f"{section}.{name}"
                for section, names in self._model_sections().items()
                for name in names
                if path == f"{section}_{name}"
            ]
            if len(matches) > 1:
                ambiguous.append((path, matches))
        assert ambiguous == [], ambiguous
