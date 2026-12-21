from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from app.filesystem.layout import (
    InstallationMetadata,
    InstallMode,
    RuntimePaths,
    detect_mode,
)


class ServiceBackend(Enum):
    SYSTEMD = "systemd"
    SYSTEMD_USER = "systemd_user"
    DOCKER = "docker"
    FOREGROUND = "foreground"
    UNKNOWN = "unknown"


class ServiceStatus(Enum):
    INSTALLED = "installed"
    RUNNING = "running"
    DEGRADED = "degraded"
    FAILED = "failed"
    UNMANAGED = "unmanaged"


@dataclass(frozen=True)
class LifecycleStatus:
    backend: ServiceBackend
    status: ServiceStatus
    version: str = ""
    pid: int | None = None
    uptime: str = ""
    health: str = ""
    details: dict[str, str] = field(default_factory=dict)


COMPOSE_FILENAMES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
)

_SYSTEMD_UNITS = {
    "web": "devlog-web.service",
    "worker": "devlog-worker.service",
    "celery": "devlog-worker.service",
    "scheduler": "devlog-scheduler.service",
}

_DOCKER_SERVICES = {
    "web": "blog",
    "blog": "blog",
    "worker": "celery",
    "celery": "celery",
}


def run_command(cmd: list[str], *, timeout: int | None = 30) -> tuple[int, str, str]:
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return result.returncode, result.stdout, result.stderr
    except FileNotFoundError:
        return -1, "", f"Command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return -2, "", f"Command timed out after {timeout}s"


def follow_command(cmd: list[str]) -> tuple[int, str]:
    """Run a command with the terminal attached until the operator interrupts it."""
    try:
        process = subprocess.Popen(cmd)
    except FileNotFoundError:
        return -1, f"Command not found: {cmd[0]}"
    try:
        return process.wait(), ""
    except KeyboardInterrupt:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return 0, ""


def detect_backend(
    metadata: InstallationMetadata | None,
    mode: InstallMode | None = None,
) -> ServiceBackend:
    """Map an explicit install mode or installation metadata to a backend."""
    resolved_mode = mode
    if resolved_mode is None and metadata is not None:
        resolved_mode = metadata.mode
    if resolved_mode == InstallMode.DOCKER:
        return ServiceBackend.DOCKER
    if resolved_mode == InstallMode.SYSTEM:
        return ServiceBackend.SYSTEMD
    if resolved_mode == InstallMode.USER:
        return ServiceBackend.SYSTEMD_USER
    if resolved_mode == InstallMode.DEVELOPMENT:
        return ServiceBackend.FOREGROUND
    return ServiceBackend.UNKNOWN


def resolve_install_mode(explicit: str | InstallMode | None = None) -> InstallMode:
    """Resolve the lifecycle mode from explicit input, env, or installation state."""
    if isinstance(explicit, InstallMode):
        return explicit
    if explicit:
        return InstallMode(str(explicit).strip().lower())

    env_mode = os.environ.get("DEVLOG_MODE", "").strip()
    if env_mode:
        try:
            return InstallMode(env_mode.lower())
        except ValueError as exc:
            raise ValueError(f"Invalid DEVLOG_MODE value: {env_mode}") from exc

    for candidate_mode in (InstallMode.SYSTEM, InstallMode.USER, InstallMode.DOCKER):
        paths = RuntimePaths.for_mode(candidate_mode)
        metadata = InstallationMetadata.load(paths.installation_metadata.path)
        if metadata is not None:
            return metadata.mode

    return detect_mode().detected_mode


def resolve_installation_metadata(mode: InstallMode) -> InstallationMetadata | None:
    paths = RuntimePaths.for_mode(mode)
    metadata = InstallationMetadata.load(paths.installation_metadata.path)
    if metadata is not None:
        return metadata
    return None


def resolve_compose_dir(
    mode: InstallMode,
    metadata: InstallationMetadata | None = None,
) -> Path | None:
    """Return the directory containing the installed Compose project, if known."""
    if mode != InstallMode.DOCKER:
        return None
    env_dir = os.environ.get("DEVLOG_COMPOSE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if metadata is not None:
        if metadata.install_root is not None:
            return Path(metadata.install_root)
        if metadata.env_file is not None:
            return metadata.env_file.parent
        if metadata.config_file is not None:
            return metadata.config_file.parent
    known = Path("/etc/devlog")
    if any((known / name).exists() for name in COMPOSE_FILENAMES):
        return known
    cwd = Path.cwd()
    if any((cwd / name).exists() for name in COMPOSE_FILENAMES):
        return cwd
    return None


def _systemd_unit_for(component: str) -> str | None:
    return _SYSTEMD_UNITS.get(component.strip().lower())


def _docker_service_for(component: str) -> str | None:
    return _DOCKER_SERVICES.get(component.strip().lower())


def _systemctl_cmd(*, user_unit: bool = False) -> list[str]:
    if user_unit:
        return ["systemctl", "--user"]
    return ["systemctl"]


def _find_compose_file(project_dir: Path) -> Path | None:
    for name in COMPOSE_FILENAMES:
        candidate = project_dir / name
        if candidate.is_file():
            return candidate
    return None


def _docker_compose_cmd(*, project_dir: Path | None = None) -> list[str]:
    base = ["docker", "compose"]
    if project_dir is not None:
        base.extend(["--project-directory", str(project_dir)])
        compose_file = _find_compose_file(project_dir)
        if compose_file is not None:
            base.extend(["-f", str(compose_file)])
    return base


def _unsupported_component_status(
    backend: ServiceBackend,
    component: str,
) -> LifecycleStatus:
    return LifecycleStatus(
        backend=backend,
        status=ServiceStatus.UNMANAGED,
        details={"error": f"Unsupported component '{component}' for {backend.value} backend."},
    )


def get_service_status(
    backend: ServiceBackend,
    *,
    user_unit: bool = False,
    compose_dir: Path | None = None,
    component: str = "web",
) -> LifecycleStatus:
    if backend == ServiceBackend.SYSTEMD or backend == ServiceBackend.SYSTEMD_USER:
        use_user = backend == ServiceBackend.SYSTEMD_USER or user_unit
        unit_name = _systemd_unit_for(component)
        if unit_name is None:
            return _unsupported_component_status(backend, component)
        base = _systemctl_cmd(user_unit=use_user)
        rc, stdout, stderr = run_command([*base, "is-active", unit_name])
        active = stdout.strip()
        if active == "active":
            status = ServiceStatus.RUNNING
        elif active in ("activating", "reloading"):
            status = ServiceStatus.DEGRADED
        elif active == "failed":
            status = ServiceStatus.FAILED
        elif active == "inactive":
            status = ServiceStatus.INSTALLED
        else:
            status = ServiceStatus.UNMANAGED

        pid: int | None = None
        if status == ServiceStatus.RUNNING:
            rc_pid, out_pid, _ = run_command(
                [*base, "show", unit_name, "--property=MainPID", "--value"]
            )
            if rc_pid == 0:
                try:
                    pid = int(out_pid.strip())
                except (ValueError, TypeError):
                    pid = None

        uptime_str = ""
        if status == ServiceStatus.RUNNING and pid is not None:
            rc_uptime, out_uptime, _ = run_command(["ps", "-o", "etime=", "-p", str(pid)])
            if rc_uptime == 0:
                uptime_str = out_uptime.strip()

        return LifecycleStatus(
            backend=backend,
            status=status,
            pid=pid,
            uptime=uptime_str,
            details={
                "active_state": active,
                "unit": unit_name,
                "stderr": stderr.strip() if stderr else "",
            },
        )

    if backend == ServiceBackend.DOCKER:
        service_name = _docker_service_for(component)
        if service_name is None:
            return _unsupported_component_status(backend, component)
        base = _docker_compose_cmd(project_dir=compose_dir)
        rc, stdout, stderr = run_command([*base, "ps", "--format", "json"])
        if rc != 0:
            return LifecycleStatus(
                backend=backend,
                status=ServiceStatus.UNMANAGED,
                details={"error": stderr.strip()},
            )

        statuses: dict[str, str] = {}
        for line in stdout.strip().splitlines():
            if not line.strip():
                continue
            try:
                svc = json.loads(line)
                name = svc.get("Service", svc.get("Name", ""))
                state = svc.get("State", "")
                statuses[name] = state
            except json.JSONDecodeError:
                continue

        service_state = statuses.get(service_name, "")
        if service_state == "running":
            status = ServiceStatus.RUNNING
        elif service_state in ("restarting", "starting"):
            status = ServiceStatus.DEGRADED
        elif service_state in ("exited", "dead"):
            status = ServiceStatus.FAILED
        elif service_state == "created":
            status = ServiceStatus.INSTALLED
        else:
            status = ServiceStatus.UNMANAGED

        return LifecycleStatus(
            backend=backend,
            status=status,
            details={"service": service_name, "containers": json.dumps(statuses)},
        )

    if backend == ServiceBackend.FOREGROUND:
        return LifecycleStatus(
            backend=backend,
            status=ServiceStatus.UNMANAGED,
            details={
                "hint": (
                    "Development mode: run with 'python run.py' directly. "
                    "No service manager to query."
                )
            },
        )

    return LifecycleStatus(
        backend=backend,
        status=ServiceStatus.UNMANAGED,
        details={"hint": "Unknown service backend; cannot determine status."},
    )


def _service_action(
    backend: ServiceBackend,
    *,
    component: str,
    user_unit: bool,
    compose_dir: Path | None,
    systemd_verb: str,
    docker_verb: str,
) -> tuple[bool, str]:
    if backend == ServiceBackend.SYSTEMD or backend == ServiceBackend.SYSTEMD_USER:
        use_user = backend == ServiceBackend.SYSTEMD_USER or user_unit
        unit_name = _systemd_unit_for(component)
        if unit_name is None:
            return False, f"Unsupported component '{component}' for {backend.value} backend."
        base = _systemctl_cmd(user_unit=use_user)
        rc, stdout, stderr = run_command([*base, systemd_verb, unit_name])
        return rc == 0, stderr.strip() or stdout.strip()

    if backend == ServiceBackend.DOCKER:
        service_name = _docker_service_for(component)
        if service_name is None:
            return False, f"Unsupported component '{component}' for Docker backend."
        base = _docker_compose_cmd(project_dir=compose_dir)
        rc, stdout, stderr = run_command([*base, docker_verb, service_name])
        return rc == 0, stderr.strip() or stdout.strip()

    if backend == ServiceBackend.FOREGROUND:
        return False, "Cannot manage foreground service via service manager."

    return False, "Unknown service backend."


def start_service(
    backend: ServiceBackend,
    *,
    user_unit: bool = False,
    compose_dir: Path | None = None,
    component: str = "web",
) -> tuple[bool, str]:
    if backend == ServiceBackend.DOCKER:
        service_name = _docker_service_for(component)
        if service_name is None:
            return False, f"Unsupported component '{component}' for Docker backend."
        base = _docker_compose_cmd(project_dir=compose_dir)
        rc, stdout, stderr = run_command([*base, "up", "-d", service_name])
        return rc == 0, stderr.strip() or stdout.strip()
    return _service_action(
        backend,
        component=component,
        user_unit=user_unit,
        compose_dir=compose_dir,
        systemd_verb="start",
        docker_verb="up",
    )


def stop_service(
    backend: ServiceBackend,
    *,
    user_unit: bool = False,
    compose_dir: Path | None = None,
    component: str = "web",
) -> tuple[bool, str]:
    return _service_action(
        backend,
        component=component,
        user_unit=user_unit,
        compose_dir=compose_dir,
        systemd_verb="stop",
        docker_verb="stop",
    )


def restart_service(
    backend: ServiceBackend,
    *,
    user_unit: bool = False,
    compose_dir: Path | None = None,
    component: str = "web",
) -> tuple[bool, str]:
    return _service_action(
        backend,
        component=component,
        user_unit=user_unit,
        compose_dir=compose_dir,
        systemd_verb="restart",
        docker_verb="restart",
    )


def get_logs(
    backend: ServiceBackend,
    *,
    follow: bool = False,
    tail: int = 50,
    component: str = "web",
    user_unit: bool = False,
    compose_dir: Path | None = None,
) -> tuple[bool, str]:
    if backend == ServiceBackend.SYSTEMD or backend == ServiceBackend.SYSTEMD_USER:
        use_user = backend == ServiceBackend.SYSTEMD_USER or user_unit
        unit_name = _systemd_unit_for(component)
        if unit_name is None:
            return False, f"Unsupported component '{component}' for {backend.value} backend."
        cmd = ["journalctl"]
        if use_user:
            cmd.append("--user")
        cmd.extend(["-u", unit_name, "--no-pager", "-n", str(tail)])
        if follow:
            cmd.append("-f")
            rc, message = follow_command(cmd)
            return rc == 0, message
        rc, stdout, stderr = run_command(cmd, timeout=30)
        return rc == 0, stdout or stderr

    if backend == ServiceBackend.DOCKER:
        service_name = _docker_service_for(component)
        if service_name is None:
            return False, f"Unsupported component '{component}' for Docker backend."
        base = _docker_compose_cmd(project_dir=compose_dir)
        cmd = [*base, "logs", f"--tail={tail}", service_name]
        if follow:
            cmd.append("--follow")
            rc, message = follow_command(cmd)
            return rc == 0, message
        rc, stdout, stderr = run_command(cmd, timeout=30)
        return rc == 0, stdout or stderr

    if backend == ServiceBackend.FOREGROUND:
        return False, "No service logs available for foreground mode."

    return False, "Unknown service backend."
