"""Systemd unit file renderers.

Pure functions that take a DeploymentContext and return RenderResult
with the rendered unit content.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from app.deployment.model import DeploymentContext, RenderResult


_REQUIRED_SECTIONS = frozenset({"[Unit]", "[Service]", "[Install]"})
_SHELL_INTERPOLATION_RE = re.compile(r"\$\{?\w+\}?|\$\w+")
_SAFE_ENV_VALUE_RE = re.compile(r"^[A-Za-z0-9_./:@,+-]+$")
_USER_PATH_ENV = "PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin"


def _has_unescaped_percent(value: str) -> bool:
    """Return True when value contains a percent systemd would expand.

    Systemd expands percent specifiers in unit directives unless a literal
    percent is written as two percent characters. Only the specifiers this
    module emits are accepted: the escaped percent and the home directory
    specifier used by the user-scope PATH. Every other percent is a value
    that systemd would silently rewrite.
    """
    index = 0
    while index < len(value):
        if value[index] != "%":
            index += 1
            continue
        if value[index : index + 2] in ("%%", "%h"):
            index += 2
            continue
        return True
    return False


def _validate_env_value(value: str) -> None:
    if any(char in value for char in ("\n", "\r", "\x00")):
        raise ValueError("Systemd environment value must not contain newlines or NUL bytes")
    if _has_unescaped_percent(value):
        raise ValueError("Systemd environment value contains an unescaped '%' specifier")


def _environment_line(key: str, value: str) -> str:
    """Format one systemd Environment= assignment safely."""
    _validate_env_value(value)
    if _SAFE_ENV_VALUE_RE.match(value):
        return f"Environment={key}={value}"
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'Environment="{key}={escaped}"'


def _environment_lines(ctx: DeploymentContext) -> str:
    """Return the explicit path environment shared by all unit variants.

    These are paths only. Secrets remain in EnvironmentFile and are never
    embedded in the unit.
    """
    assignments = [
        ("DEVLOG_CONFIG", str(ctx.paths.config_file.path)),
        ("DEVLOG_ENV_FILE", str(ctx.paths.env_file.path)),
        ("DEVLOG_DATA_DIR", str(ctx.paths.data_dir.path)),
        ("DEVLOG_LOG_DIR", str(ctx.paths.log_dir.path)),
        ("DEVLOG_RUNTIME_DIR", str(ctx.paths.runtime_dir.path)),
    ]
    return "\n".join(_environment_line(key, value) for key, value in assignments)


def _env_file_path(ctx: DeploymentContext) -> str:
    return str(ctx.paths.env_file.path)


def _read_write_paths(ctx: DeploymentContext) -> list[str]:
    paths = [
        str(ctx.paths.data_dir.path),
        str(ctx.paths.log_dir.path),
        str(ctx.paths.runtime_dir.path),
    ]
    return sorted(set(p for p in paths if p))


def _working_directory(ctx: DeploymentContext) -> str:
    """Return the directory the service runs from.

    The application code lives in the release directory because
    app.asgi:asgi_app and the bundled migrations are only importable from
    there, so a system install runs from the release and not from the data
    directory.
    """
    release_dir = ctx.paths.release_dir
    if release_dir is not None:
        return str(release_dir.path)
    return str(ctx.paths.data_dir.path)


def _runtime_directory(ctx: DeploymentContext) -> str:
    """Return the systemd RuntimeDirectory directive for the runtime path.

    /run is a tmpfs, so the runtime directory has to be recreated on every
    boot. RuntimeDirectory= is how systemd does that: it creates the
    directory before ExecStartPre runs and removes it on stop, owned by the
    service account.

    The directive is derived from the resolved runtime directory, so it is
    only emitted when that directory sits directly in the systemd runtime
    root. A runtime directory elsewhere (a state-directory fallback, or a
    development path) is left to the operator.
    """
    runtime_dir = ctx.paths.runtime_dir
    if runtime_dir is None:
        return ""
    path = runtime_dir.path
    if path.name != "devlog":
        return ""
    parent = path.parent
    if parent == Path("/run"):
        return "RuntimeDirectory=devlog"
    xdg_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if xdg_runtime and parent == Path(xdg_runtime):
        return "RuntimeDirectory=devlog"
    return ""


def _release_venv(ctx: DeploymentContext) -> str | None:
    """Return the virtualenv bin directory of the active release, if known."""
    release_dir = ctx.paths.release_dir
    if release_dir is None:
        return None
    return str(release_dir.path / "venv" / "bin")


def _release_exec_start(ctx: DeploymentContext) -> str:
    release_venv = _release_venv(ctx)
    if release_venv is not None:
        return f"{release_venv}/python -m granian --interface asgi --workers 4 --host {ctx.bind_address} --port {ctx.bind_port} app.asgi:asgi_app"
    return f"devlog serve --host {ctx.bind_address} --port {ctx.bind_port}"


def _user_release_exec_start(ctx: DeploymentContext) -> str:
    """Return the ExecStart command for a user-scope unit.

    A user manager does not read the login shell profile, so the launcher is
    resolved through an explicit PATH instead of the interactive environment.
    """
    return f"env devlog serve --host {ctx.bind_address} --port {ctx.bind_port}"


def _build_service_section(
    ctx: DeploymentContext,
    *,
    exec_start: str,
    system_mode: bool,
    pre_start: str = "",
) -> str:
    rw_paths = _read_write_paths(ctx)
    lines: list[str] = ["Type=simple"]
    if system_mode:
        lines.extend([f"User={ctx.service_user}", f"Group={ctx.service_group}"])
    lines.extend(
        [
            f"EnvironmentFile={_env_file_path(ctx)}",
            _environment_lines(ctx),
        ]
    )
    if not system_mode:
        lines.append(f"Environment={_USER_PATH_ENV}")
    if pre_start:
        lines.append(pre_start)
    lines.extend(
        [
            f"ExecStart={exec_start}",
            f"WorkingDirectory={_working_directory(ctx)}",
            "StandardOutput=journal",
            "StandardError=journal",
            "Restart=on-failure",
            "RestartSec=5",
            "TimeoutStartSec=30",
            "UMask=0027",
            _runtime_directory(ctx),
            "",
            "NoNewPrivileges=true",
            "PrivateTmp=true",
            "ProtectSystem=strict",
            "ProtectHome=true",
            f"ReadWritePaths={' '.join(rw_paths)}",
        ]
    )
    return "\n".join(lines)


def _pre_start_lines(ctx: DeploymentContext) -> str:
    lines: list[str] = []
    release_venv = _release_venv(ctx)
    if release_venv is not None:
        lines.append(
            f"ExecStartPre={release_venv}/devlog config check "
            f"--config {ctx.paths.config_file.path} --allow-warnings"
        )
    for path in _read_write_paths(ctx):
        lines.append(f"ExecStartPre=/usr/bin/test -d {path}")
    return "\n".join(lines)


def render_web_unit(
    ctx: DeploymentContext,
    *,
    user_unit: bool = False,
) -> RenderResult:
    warnings: list[str] = []
    unit_name = "devlog-web.service"

    if user_unit:
        service_section = _build_service_section(
            ctx,
            exec_start=_user_release_exec_start(ctx),
            system_mode=False,
            pre_start=_pre_start_lines(ctx),
        )
        install_section = "WantedBy=default.target"
    else:
        service_section = _build_service_section(
            ctx,
            exec_start=_release_exec_start(ctx),
            system_mode=True,
            pre_start=_pre_start_lines(ctx),
        )
        install_section = "WantedBy=multi-user.target"

    content = f"""[Unit]
Description=DevLog Blog CMS (version {ctx.version})
After=network.target
Documentation=https://github.com/dbowm91/blog

[Service]
{service_section}

[Install]
{install_section}
"""

    return RenderResult(
        content=content,
        filename=unit_name,
        target="systemd",
        managed=True,
        warnings=warnings,
        permissions=0o644,
        description=f"Systemd unit for the DevLog web server ({'user' if user_unit else 'system'} mode)",
    )


def render_worker_unit(
    ctx: DeploymentContext,
    *,
    user_unit: bool = False,
) -> RenderResult | None:
    if not ctx.has_celery:
        return None

    warnings: list[str] = []
    unit_name = "devlog-worker.service"

    if user_unit:
        service_section = _build_service_section(
            ctx,
            exec_start="devlog worker",
            system_mode=False,
        )
        install_section = "WantedBy=default.target"
    else:
        release_venv = _release_venv(ctx)
        celery_bin = f"{release_venv}/celery" if release_venv else "celery"
        exec_start = f"{celery_bin} -A app.celery_app worker --loglevel=info --concurrency=1"
        service_section = _build_service_section(
            ctx,
            exec_start=exec_start,
            system_mode=True,
        )
        install_section = "WantedBy=multi-user.target"

    content = f"""[Unit]
Description=DevLog Celery Worker (version {ctx.version})
After=network.target devlog-web.service
Documentation=https://github.com/dbowm91/blog

[Service]
{service_section}

[Install]
{install_section}
"""

    return RenderResult(
        content=content,
        filename=unit_name,
        target="systemd",
        managed=True,
        warnings=warnings,
        permissions=0o644,
        description=f"Systemd unit for the DevLog Celery worker ({'user' if user_unit else 'system'} mode)",
    )


def render_scheduler_unit(
    ctx: DeploymentContext,
    *,
    user_unit: bool = False,
) -> RenderResult | None:
    if not ctx.has_scheduler:
        return None

    warnings: list[str] = []
    unit_name = "devlog-scheduler.service"

    if user_unit:
        service_section = _build_service_section(
            ctx,
            exec_start="devlog scheduler",
            system_mode=False,
        )
        install_section = "WantedBy=default.target"
    else:
        release_venv = _release_venv(ctx)
        flask_bin = f"{release_venv}/flask" if release_venv else "flask"
        service_section = _build_service_section(
            ctx,
            exec_start=f"{flask_bin} scheduler-start",
            system_mode=True,
        )
        install_section = "WantedBy=multi-user.target"

    content = f"""[Unit]
Description=DevLog Scheduler (version {ctx.version})
After=network.target devlog-web.service
Documentation=https://github.com/dbowm91/blog

[Service]
{service_section}

[Install]
{install_section}
"""

    return RenderResult(
        content=content,
        filename=unit_name,
        target="systemd",
        managed=True,
        warnings=warnings,
        permissions=0o644,
        description=f"Systemd unit for the DevLog APScheduler ({'user' if user_unit else 'system'} mode)",
    )


def validate_unit(content: str) -> list[str]:
    errors: list[str] = []
    lines = content.strip().splitlines()
    sections_found: set[str] = set()

    for line in lines:
        if "\x00" in line or "\r" in line:
            errors.append("Unit content contains a NUL byte or carriage return")
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            sections_found.add(stripped)

    for section in _REQUIRED_SECTIONS:
        if section not in sections_found:
            errors.append(f"Missing required section: {section}")

    in_service = False
    for line in lines:
        stripped = line.strip()
        if stripped == "[Service]":
            in_service = True
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            in_service = False
            continue
        if in_service and stripped.startswith("ExecStart="):
            value = stripped[len("ExecStart=") :]
            if _SHELL_INTERPOLATION_RE.search(value):
                errors.append(f"Shell interpolation in ExecStart: {stripped}")
        if in_service and stripped.startswith("Environment="):
            value = stripped[len("Environment=") :]
            if _has_unescaped_percent(value):
                errors.append(f"Unescaped '%' specifier in Environment: {stripped}")
    return errors
