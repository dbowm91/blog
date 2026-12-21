from __future__ import annotations

import json
import subprocess
from pathlib import Path

from app.config.model import (
    BackupConfig,
    CeleryConfig,
    DevLogConfig,
    EmailConfig,
    RedisConfig,
    SchedulerConfig,
)
from app.deployment.compose import (
    render_compose,
    render_compose_env,
    validate_compose,
    validate_compose_env,
)
from app.deployment.model import DeploymentContext
from app.filesystem.layout import InstallMode

ROOT = Path(__file__).resolve().parents[2]


def _make_ctx(
    app,
    *,
    celery_broker="",
    scheduler_enabled=False,
    redis_url="redis://localhost:6379/0",
):
    config = DevLogConfig(
        celery=CeleryConfig(broker_url=celery_broker),
        scheduler=SchedulerConfig(enabled=scheduler_enabled),
        redis=RedisConfig(url=redis_url),
    )
    return DeploymentContext.from_config(config, mode=InstallMode.DOCKER)


def _parse_yaml(text: str) -> dict:
    code = "import json, sys, yaml; print(json.dumps(yaml.safe_load(sys.stdin.read())))"
    proc = subprocess.run(
        ["python3", "-c", code],
        input=text,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _environment_keys(service: dict) -> set[str]:
    values = service.get("environment", [])
    if isinstance(values, dict):
        return set(values.keys())
    return {value.partition("=")[0] for value in values}


class TestRenderCompose:
    def test_basic_structure(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert result.filename == "docker-compose.yml"
        assert result.managed is True
        assert "services:" in result.content
        assert "volumes:" in result.content

    def test_repository_compatible_services_and_profiles(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        template = _parse_yaml((ROOT / "templates" / "docker" / "compose.yaml").read_text())

        assert set(parsed["services"]) == {
            "blog",
            "celery",
            "redis",
            "caddy",
            "nginx",
            "backup",
        }
        assert set(parsed["services"]) == set(template["services"])
        for name in ("blog", "celery", "redis", "caddy", "nginx", "backup"):
            assert parsed["services"][name]["profiles"] == template["services"][name]["profiles"]
        assert set(parsed["volumes"]) == {"blog_data", "blog_config", "blog_logs"}
        assert set(parsed["volumes"]) == set(template["volumes"])

    def test_network_topology_matches_template(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        template = _parse_yaml((ROOT / "templates" / "docker" / "compose.yaml").read_text())

        assert parsed["networks"] == template["networks"]
        for service in ("blog", "celery", "redis", "caddy", "nginx"):
            assert (
                parsed["services"][service]["networks"] == template["services"][service]["networks"]
            )
        assert "networks" not in parsed["services"]["backup"]

    def test_caddy_service_terminates_tls_automatically(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        caddy = parsed["services"]["caddy"]

        assert caddy["image"] == "caddy:2-alpine"
        assert caddy["profiles"] == ["reverse-proxy"]
        assert caddy["ports"] == ["80:80", "443:443"]
        assert "CADDY_DOMAIN" in _environment_keys(caddy)
        command = caddy["command"]
        assert "caddy reverse-proxy" in command
        assert "--from https://${CADDY_DOMAIN:-localhost}" in command
        assert "--to blog:5000" in command

    def test_caddy_and_nginx_never_share_a_profile(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)

        assert parsed["services"]["caddy"]["profiles"] == ["reverse-proxy"]
        assert parsed["services"]["nginx"]["profiles"] == ["nginx"]

    def test_proxy_services_do_not_depend_on_a_profiled_service(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)

        assert "depends_on" not in parsed["services"]["caddy"]
        assert "depends_on" not in parsed["services"]["nginx"]

    def test_celery_healthcheck_overrides_the_image_probe(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        template = _parse_yaml((ROOT / "templates" / "docker" / "compose.yaml").read_text())

        healthcheck = parsed["services"]["celery"]["healthcheck"]
        assert "inspect" in " ".join(healthcheck["test"])
        assert healthcheck == template["services"]["celery"]["healthcheck"]

    def test_repository_compose_file_matches_the_template(self, app):
        repository = _parse_yaml((ROOT / "docker-compose.yml").read_text())
        template = _parse_yaml((ROOT / "templates" / "docker" / "compose.yaml").read_text())

        assert set(repository["services"]) == set(template["services"])
        for name, service in template["services"].items():
            assert repository["services"][name]["profiles"] == service["profiles"]
        assert set(repository["volumes"]) == set(template["volumes"])

    def test_no_legacy_services(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert "  web:" not in result.content
        assert "  scheduler:" not in result.content

    def test_env_file_references_emitted_file(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        for service in ("blog", "celery", "backup"):
            assert parsed["services"][service]["env_file"] == ["docker-compose.env"]
        assert ".env" not in parsed["services"]["blog"]["env_file"]

    def test_config_and_env_paths_wired(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        for service in ("blog", "celery"):
            env = parsed["services"][service]["environment"]
            assert "DEVLOG_CONFIG=/etc/devlog/config.toml" in env
            assert "DEVLOG_ENV_FILE=/etc/devlog/.env" in env

    def test_required_secret_interpolation(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert "${SECRET_KEY:?SECRET_KEY is required}" in result.content
        assert "${ADMIN_PASSWORD:?ADMIN_PASSWORD is required}" in result.content

    def test_header_uses_existing_cli_command(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert "devlog deploy render --mode docker --target compose" in result.content
        assert "devlog deploy compose" not in result.content

    def test_ports_loopback_only(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert "127.0.0.1:" in result.content

    def test_healthcheck_present(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert "healthcheck:" in result.content

    def test_resource_limits(self, app):
        ctx = _make_ctx(app)
        result = render_compose(ctx)
        assert "memory: 512M" in result.content

    def test_scheduler_is_embedded_in_blog(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True, celery_broker="redis://localhost:6379/0")
        result = render_compose(ctx)
        parsed = _parse_yaml(result.content)
        assert "scheduler" not in parsed["services"]
        env_result = render_compose_env(ctx)
        assert "ENABLE_SCHEDULER=true" in env_result.content

    def test_redis_warning_when_unconfigured(self, app):
        ctx = _make_ctx(app, redis_url="")
        result = render_compose(ctx)
        assert any("Redis is not configured" in w for w in result.warnings)

    def test_no_secret_values_in_output(self, app):
        config = DevLogConfig(
            secret_key="super-secret-key-value-1234567890",
            admin_password="super-admin-password",
            email=EmailConfig(smtp_password="super-smtp-password"),
            backup=BackupConfig(encryption_key="super-backup-key"),
        )
        ctx = DeploymentContext.from_config(config, mode=InstallMode.DOCKER)
        compose_result = render_compose(ctx)
        env_result = render_compose_env(ctx)
        for secret in (
            "super-secret-key-value-1234567890",
            "super-admin-password",
            "super-smtp-password",
            "super-backup-key",
        ):
            assert secret not in compose_result.content
            assert secret not in env_result.content

    def test_validator_accepts_generated_compose(self, app):
        ctx = _make_ctx(app)
        assert validate_compose(render_compose(ctx).content) == []

    def test_pr11_env_parity_with_template(self, app):
        ctx = _make_ctx(app, celery_broker="redis://redis:6379/0")
        compose = _parse_yaml(render_compose(ctx).content)
        template = _parse_yaml((ROOT / "templates" / "docker" / "compose.yaml").read_text())
        env_keys = set()
        for line in render_compose_env(ctx).content.splitlines():
            if line and not line.startswith("#") and "=" in line:
                env_keys.add(line.partition("=")[0])
        for service in ("blog", "celery", "backup"):
            combined = _environment_keys(compose["services"][service]) | env_keys
            assert _environment_keys(template["services"][service]) <= combined


class TestRenderComposeEnv:
    def test_basic_variables(self, app):
        ctx = _make_ctx(app)
        result = render_compose_env(ctx)
        assert result.filename == "docker-compose.env"
        assert result.permissions == 0o600
        for key in (
            "FLASK_APP=",
            "FLASK_ENV=",
            "SERVER_HOST=",
            "SERVER_PORT=",
            "RATE_LIMIT_STORAGE_URI=",
            "LOG_FILE_ENABLED=",
            "ADMIN_EMAIL=",
        ):
            assert key in result.content

    def test_no_secret_variables(self, app):
        ctx = _make_ctx(app)
        result = render_compose_env(ctx)
        lines = [line for line in result.content.splitlines() if not line.startswith("#")]
        secret_vars = {
            "SECRET_KEY=",
            "ADMIN_PASSWORD=",
            "SMTP_PASSWORD=",
            "SMTP_USER=",
            "BACKUP_ENCRYPTION_KEY=",
            "HEALTH_CHECK_SECRET=",
            "METRICS_SECRET=",
            "API_KEY=",
            "S3_ACCESS_KEY=",
            "S3_SECRET_KEY=",
        }
        for line in lines:
            for var in secret_vars:
                assert not line.startswith(var), f"Secret variable found: {line}"

    def test_redis_url_included(self, app):
        ctx = _make_ctx(app)
        result = render_compose_env(ctx)
        assert "REDIS_URL=" in result.content
        assert "CELERY_BROKER_URL=" in result.content

    def test_smtp_vars_when_configured(self, app):
        config = DevLogConfig(
            email=EmailConfig(smtp_host="smtp.example.com", smtp_port=587),
        )
        ctx = DeploymentContext.from_config(config, mode=InstallMode.DOCKER)
        result = render_compose_env(ctx)
        assert "SMTP_HOST=smtp.example.com" in result.content
        assert "SMTP_PORT=587" in result.content

    def test_blank_non_secret_values_are_kept_for_parity(self, app):
        config = DevLogConfig(email=EmailConfig(smtp_host=""))
        ctx = DeploymentContext.from_config(config, mode=InstallMode.DOCKER)
        result = render_compose_env(ctx)
        assert "SMTP_HOST=\n" in result.content

    def test_scheduler_flag(self, app):
        ctx = _make_ctx(app, scheduler_enabled=True)
        result = render_compose_env(ctx)
        assert "ENABLE_SCHEDULER=true" in result.content

    def test_auto_generated_header(self, app):
        ctx = _make_ctx(app)
        result = render_compose_env(ctx)
        assert "Auto-generated" in result.content
        assert "devlog deploy render --mode docker --target compose" in result.content
        assert "devlog deploy compose" not in result.content

    def test_validator_accepts_generated_env(self, app):
        ctx = _make_ctx(app)
        assert validate_compose_env(render_compose_env(ctx).content) == []


class TestComposeValidators:
    def test_missing_network_detected(self, app):
        ctx = _make_ctx(app)
        content = render_compose(ctx).content.replace(
            "networks:\n  internal:", "networks:\n  external:"
        )
        errors = validate_compose(content)
        assert any("Missing required network: internal" in e for e in errors)

    def test_service_without_network_attachment_detected(self, app):
        ctx = _make_ctx(app)
        content = render_compose(ctx).content.replace("    networks:\n      - internal\n", "", 1)
        errors = validate_compose(content)
        assert any("Service blog must attach to network internal" in e for e in errors)

    def test_missing_service_detected(self, app):
        ctx = _make_ctx(app)
        content = render_compose(ctx).content.replace("  backup:\n", "  other:\n")
        errors = validate_compose(content)
        assert any("Missing required service: backup" in e for e in errors)

    def test_missing_env_file_reference_detected(self, app):
        ctx = _make_ctx(app)
        content = render_compose(ctx).content.replace("docker-compose.env", "somewhere.env")
        errors = validate_compose(content)
        assert any("env_file" in e for e in errors)

    def test_missing_required_secret_detected(self, app):
        ctx = _make_ctx(app)
        content = render_compose(ctx).content.replace("SECRET_KEY", "OTHER_KEY")
        errors = validate_compose(content)
        assert any("SECRET_KEY" in e for e in errors)

    def test_tab_indentation_detected(self, app):
        ctx = _make_ctx(app)
        content = "\t" + render_compose(ctx).content
        errors = validate_compose(content)
        assert any("Tab indentation" in e for e in errors)

    def test_empty_compose_rejected(self):
        assert validate_compose("") == ["Compose content is empty"]

    def test_invalid_env_line_detected(self):
        errors = validate_compose_env("NOT A VALID LINE\n")
        assert any("Invalid environment assignment" in e for e in errors)

    def test_secret_env_key_rejected(self):
        errors = validate_compose_env("SECRET_KEY=abc\n")
        assert any("Secret variable" in e for e in errors)

    def test_duplicate_env_key_detected(self):
        errors = validate_compose_env("BASE_URL=http://a\nBASE_URL=http://b\n")
        assert any("Duplicate environment variable" in e for e in errors)

    def test_empty_env_rejected(self):
        assert validate_compose_env("") == ["Compose environment file is empty"]
