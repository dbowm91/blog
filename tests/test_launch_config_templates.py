from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _compose(path: str) -> tuple[dict, str]:
    compose_path = ROOT / path
    source = compose_path.read_text(encoding="utf-8")
    parse_code = (
        "import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]).read())))"
    )
    parsed = subprocess.run(
        ["python3", "-c", parse_code, str(compose_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(parsed.stdout), source


def _environment(service: dict) -> dict[str, str]:
    values = service.get("environment", [])
    if isinstance(values, dict):
        return values
    return {value.partition("=")[0]: value.partition("=")[2] for value in values}


def test_env_example_documents_supported_production_settings() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    variables = {line.partition("=")[0] for line in lines if line and not line.startswith("#")}

    assert {
        "BASE_URL",
        "FLASK_ENV",
        "DEBUG",
        "SESSION_COOKIE_SECURE",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "FROM_ADDRESS",
        "SMTP_TIMEOUT",
        "BACKUP_ENCRYPTION_KEY",
        "RATE_LIMIT_STORAGE_URI",
        "LOG_FILE_ENABLED",
    } <= variables
    assert "public HTTPS origin" in "\n".join(lines)
    assert "refuses SESSION_COOKIE_SECURE=false" in "\n".join(lines)


def test_image_compose_uses_data_layout_and_nginx_upload_alias() -> None:
    compose, source = _compose("templates/docker/compose.yaml")
    services = compose["services"]
    blog_mounts = services["blog"]["volumes"]
    celery_mounts = services["celery"]["volumes"]
    nginx_mounts = services["nginx"]["volumes"]

    assert any(mount.endswith(":/data") for mount in blog_mounts)
    assert any(mount.endswith(":/data") for mount in celery_mounts)
    assert any(mount.endswith(":/data:ro") for mount in nginx_mounts)
    assert "/home/blog/app/static/uploads" not in source
    assert "/home/blog/instance" not in source
    nginx_config = (ROOT / "nginx/conf.d/blog.conf").read_text(encoding="utf-8")
    assert "alias /data/uploads/;" in nginx_config

    blog_env = _environment(services["blog"])
    assert "BASE_URL" in blog_env
    assert "SMTP_PORT" in blog_env
    assert "FROM_ADDRESS" in blog_env

    backup = services["backup"]
    backup_env = _environment(backup)
    assert backup["entrypoint"] == ["python3", "backup.py", "--dir", "/backups"]
    assert any(mount.endswith(":/data") for mount in backup["volumes"])
    assert "./backups:/backups" in backup["volumes"]
    assert "BACKUP_ENCRYPTION_KEY" in backup_env


def test_main_compose_passes_email_and_backup_environment() -> None:
    compose, _ = _compose("docker-compose.yml")
    services = compose["services"]
    email_variables = {
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "FROM_ADDRESS",
        "SMTP_TIMEOUT",
    }

    for service_name in ("blog", "celery"):
        environment = _environment(services[service_name])
        assert email_variables <= environment.keys()
        assert "BASE_URL" in environment

    assert "BACKUP_ENCRYPTION_KEY" in _environment(services["blog"])
    assert "BACKUP_ENCRYPTION_KEY" in _environment(services["backup"])


def test_deploy_guide_contains_staging_checklist_anchors() -> None:
    guide = (ROOT / "DEPLOY.md").read_text(encoding="utf-8").lower()
    assert "pre-launch and staging verification" in guide
    for anchor in (
        "base_url",
        "secret_key",
        "admin_password",
        "session_cookie_secure=true",
        "smtp_host",
        "redis/celery",
        "health_check_secret",
        "metrics_secret",
        "proxy_count",
        "backup_encryption_key",
        "enable_scheduler=true",
        "sitemap.xml",
        "subscribe confirmation and unsubscribe",
        "contact notification",
        "forgot-password",
        "pending-comment notification",
        "inspect ping",
        "scratch data",
        "copy a verified backup offline",
        "large media file",
        "chunked/range requests",
        "if using s3",
        "templates/docker/compose.yaml",
    ):
        assert anchor in guide


def test_both_compose_files_share_rate_limit_and_logging_contract() -> None:
    for compose_path in ("docker-compose.yml", "templates/docker/compose.yaml"):
        compose, source = _compose(compose_path)
        services = compose["services"]
        blog_env = _environment(services["blog"])
        celery_env = _environment(services["celery"])

        assert blog_env["RATE_LIMIT_STORAGE_URI"] == (
            "${RATE_LIMIT_STORAGE_URI:-redis://redis:6379/1}"
        )
        assert blog_env["LOG_FILE_ENABLED"] == "${LOG_FILE_ENABLED:-}"
        assert celery_env["LOG_FILE_ENABLED"] == "${LOG_FILE_ENABLED:-}"
        assert "RATE_LIMIT_STORAGE_URI=${RATE_LIMIT_STORAGE_URI:-redis://redis:6379/1}" in source

    for env_path in (".env.example", "templates/docker/.env.example"):
        lines = (ROOT / env_path).read_text(encoding="utf-8").splitlines()
        variables = {line.partition("=")[0] for line in lines if line and not line.startswith("#")}
        assert {"RATE_LIMIT_STORAGE_URI", "LOG_FILE_ENABLED"} <= variables
        assert "externally rotated file logging" in "\n".join(lines).lower()


def test_nginx_compose_certificate_and_static_proxy_contract() -> None:
    certificate_mount = "${NGINX_CERT_DIR:-./nginx/certs}:/etc/nginx/certs:ro"
    for compose_path in ("docker-compose.yml", "templates/docker/compose.yaml"):
        compose, _ = _compose(compose_path)
        assert certificate_mount in compose["services"]["nginx"]["volumes"]

    nginx_config = (ROOT / "nginx/conf.d/blog.conf").read_text(encoding="utf-8")
    assert "/home/blog/app/static/" not in nginx_config
    assert "/etc/nginx/certs/fullchain.pem" in nginx_config
    assert "/etc/nginx/certs/privkey.pem" in nginx_config
    assert "/etc/letsencrypt/" not in nginx_config

    attachment_location = 'location ~ "^/static/uploads/([0-9a-f]{32}-[^/]+\\.attachment)$" {'
    uploads_location = "location /static/uploads/ {"
    generic_location = "location /static/ {"
    attachment_index = nginx_config.index(attachment_location)
    uploads_index = nginx_config.index(uploads_location)
    generic_index = nginx_config.index(generic_location)
    assert attachment_index < generic_index
    assert uploads_index < generic_index
    assert "location ^~ /static/uploads/" not in nginx_config

    attachment_block = nginx_config[attachment_index:].split("\n    }", 1)[0]
    uploads_block = nginx_config[uploads_index:].split("\n    }", 1)[0]
    static_block = nginx_config[generic_index:].split("\n    }", 1)[0]
    assert "alias /data/uploads/$1;" in attachment_block
    assert 'add_header Content-Disposition "attachment" always;' in attachment_block
    assert "add_header X-Content-Type-Options nosniff always;" in attachment_block
    assert "alias /data/uploads/;" in uploads_block
    assert "proxy_pass http://blog:5000;" in static_block
    assert "expires 1y;" in static_block
    assert 'add_header Cache-Control "public, immutable";' in static_block
    assert "access_log off;" in static_block


def test_backup_compose_services_share_one_shot_encryption_contract() -> None:
    for compose_path in ("docker-compose.yml", "templates/docker/compose.yaml"):
        compose, source = _compose(compose_path)
        services = compose["services"]

        for service_name in ("blog", "celery", "backup"):
            environment = _environment(services[service_name])
            assert "BACKUP_ENCRYPTION_KEY" in environment

        blog_env = _environment(services["blog"])
        celery_env = _environment(services["celery"])
        backup = services["backup"]
        backup_env = _environment(backup)

        assert blog_env["BACKUP_ENCRYPTION_KEY"] == "${BACKUP_ENCRYPTION_KEY:-}"
        assert celery_env["BACKUP_ENCRYPTION_KEY"] == "${BACKUP_ENCRYPTION_KEY:-}"
        assert backup_env["BACKUP_ENCRYPTION_KEY"] == "${BACKUP_ENCRYPTION_KEY:-}"
        assert backup["restart"] == "no"
        assert backup["entrypoint"] == ["python3", "backup.py", "--dir", "/backups"]
        assert backup["profiles"] == ["backup"]
        assert "ENABLE_SCHEDULER" in blog_env
        assert "one-shot" in source.lower()
        assert "never both" in source.lower()
