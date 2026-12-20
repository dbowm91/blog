"""Deployment operational service — structured results for deployment rendering, installation, drift checking, and lifecycle management."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flask import current_app

from app.services.operations.results import OperationResult


@dataclass(frozen=True)
class DeployRenderResult(OperationResult):
    files: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class DeployInstallResult(OperationResult):
    installed_files: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DeployCheckResult(OperationResult):
    clean: bool = True
    drift_count: int = 0
    stale_count: int = 0
    unmanaged_count: int = 0


@dataclass(frozen=True)
class LifecycleResult(OperationResult):
    status: str = ""
    backend: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _build_context(mode: str):
    from app.deployment.model import DeploymentContext
    from app.filesystem.layout import InstallMode

    config = current_app.config["DEVLOG_CONFIG"]
    install_mode = InstallMode(mode)
    return DeploymentContext.from_config(config, install_mode)


def _render_target(ctx, target: str):
    renderers: dict[str, Any] = {
        "systemd": _render_systemd,
        "compose": _render_compose,
        "caddy": _render_caddy,
        "nginx": _render_nginx,
        "logrotate": _render_logrotate,
    }
    renderer = renderers.get(target)
    if renderer is None:
        return []
    return renderer(ctx)


def _render_systemd(ctx) -> list:
    from app.deployment.systemd import (
        render_web_unit,
        render_worker_unit,
        render_scheduler_unit,
    )

    user_unit = ctx.is_user
    results = [render_web_unit(ctx, user_unit=user_unit)]
    worker = render_worker_unit(ctx, user_unit=user_unit)
    if worker is not None:
        results.append(worker)
    scheduler = render_scheduler_unit(ctx, user_unit=user_unit)
    if scheduler is not None:
        results.append(scheduler)
    return results


def _render_compose(ctx) -> list:
    from app.deployment.compose import render_compose, render_compose_env

    return [render_compose(ctx), render_compose_env(ctx)]


def _render_caddy(ctx) -> list:
    from app.deployment.proxy import render_caddyfile

    return [render_caddyfile(ctx)]


def _render_nginx(ctx) -> list:
    from app.deployment.proxy import render_nginx_config

    return [render_nginx_config(ctx)]


def _render_logrotate(ctx) -> list:
    from app.deployment.logrotate import render_logrotate

    result = render_logrotate(ctx)
    if result is None:
        return []
    return [result]


ALL_TARGETS = ["systemd", "compose", "caddy", "nginx", "logrotate"]


def _resolve_targets(targets: list[str] | None) -> list[str]:
    """Expand the all alias into the concrete target names.

    The CLI offers --target all as the default, so the service has to
    expand it: a renderer is registered per concrete name, and an unknown
    name renders nothing at all.
    """
    if not targets:
        return list(ALL_TARGETS)
    resolved: list[str] = []
    for target in targets:
        names = ALL_TARGETS if target == "all" else [target]
        for name in names:
            if name not in resolved:
                resolved.append(name)
    return resolved


def _rendered_to_dict(rendered, target: str) -> dict[str, Any]:
    return {
        "target": target,
        "content": rendered.content,
        "filename": rendered.filename,
        "managed": rendered.managed,
        "permissions": oct(rendered.permissions),
        "description": rendered.description,
        "warnings": list(rendered.warnings),
    }


def _validate_context(ctx) -> list[str]:
    from app.deployment.model import validate_deployment_context

    return validate_deployment_context(ctx)


def _validate_rendered(target: str, rendered) -> list[str]:
    if target == "systemd":
        from app.deployment.systemd import validate_unit

        return validate_unit(rendered.content)
    if target == "caddy":
        from app.deployment.proxy import validate_caddyfile

        return validate_caddyfile(rendered.content)
    if target == "nginx":
        from app.deployment.proxy import validate_nginx_config

        return validate_nginx_config(rendered.content)
    if target == "compose":
        from app.deployment.compose import validate_compose, validate_compose_env

        if rendered.filename == "docker-compose.env" or rendered.filename.endswith(".env"):
            return validate_compose_env(rendered.content)
        return validate_compose(rendered.content)
    if target == "logrotate":
        content = rendered.content.strip()
        if not content:
            return ["Logrotate configuration is empty"]
        if "{" not in content or "}" not in content:
            return ["Logrotate configuration has no policy block"]
    return []


def _render_and_validate(ctx, active_targets: list[str]):
    rendered_items: list = []
    warnings: list[str] = []
    errors: list[str] = []

    for target in active_targets:
        try:
            items = _render_target(ctx, target)
        except ImportError as exc:
            errors.append(f"Deployment module for '{target}' is not available: {exc}")
            continue
        except Exception as exc:
            errors.append(f"Failed to render {target}: {exc}")
            continue

        for rendered in items:
            validation_errors = _validate_rendered(target, rendered)
            if validation_errors:
                for error in validation_errors:
                    errors.append(f"{target} ({rendered.filename}): {error}")
            else:
                rendered_items.append((target, rendered))
                warnings.extend(rendered.warnings)

    return rendered_items, warnings, errors


def deploy_render(
    mode: str,
    *,
    targets: list[str] | None = None,
) -> DeployRenderResult:
    try:
        ctx = _build_context(mode)
    except (ValueError, OSError) as exc:
        return DeployRenderResult(
            ok=False,
            code="deploy.render.context_error",
            summary=f"Failed to build deployment context: {exc}",
            remediation=["Check that the deployment mode is valid and config is accessible."],
        )

    context_errors = _validate_context(ctx)
    if context_errors:
        return DeployRenderResult(
            ok=False,
            code="deploy.render.invalid_context",
            summary="Deployment context validation failed: " + "; ".join(context_errors),
            details={"mode": mode, "errors": context_errors},
            remediation=["Fix the configuration or mode before rendering deployment files."],
        )

    active_targets = _resolve_targets(targets)
    rendered_pairs, all_warnings, errors = _render_and_validate(ctx, active_targets)
    if errors:
        return DeployRenderResult(
            ok=False,
            code="deploy.render.validation_failed",
            summary=f"Deployment rendering failed validation: {len(errors)} error(s).",
            details={"mode": mode, "targets": active_targets, "errors": errors},
            warnings=all_warnings,
            remediation=["Fix the reported validation errors; no deployment files were returned."],
        )

    all_rendered = [_rendered_to_dict(rendered, target) for target, rendered in rendered_pairs]

    return DeployRenderResult(
        ok=True,
        code="deploy.render.ok",
        summary=f"Rendered {len(all_rendered)} file(s) for targets: {', '.join(active_targets)}.",
        files=all_rendered,
        details={"mode": mode, "targets": active_targets},
        warnings=all_warnings,
    )


def deploy_install(
    mode: str,
    *,
    targets: list[str] | None = None,
    force: bool = False,
    dry_run: bool = False,
    base_dir: str | None = None,
) -> DeployInstallResult:
    try:
        ctx = _build_context(mode)
    except (ValueError, OSError) as exc:
        return DeployInstallResult(
            ok=False,
            code="deploy.install.context_error",
            summary=f"Failed to build deployment context: {exc}",
            remediation=["Check that the deployment mode is valid and config is accessible."],
        )

    context_errors = _validate_context(ctx)
    if context_errors:
        return DeployInstallResult(
            ok=False,
            code="deploy.install.invalid_context",
            summary="Deployment context validation failed: " + "; ".join(context_errors),
            details={"mode": mode, "errors": context_errors},
            remediation=["Fix the configuration or mode before installing deployment files."],
        )

    active_targets = _resolve_targets(targets)
    rendered_pairs, all_warnings, errors = _render_and_validate(ctx, active_targets)
    if errors:
        return DeployInstallResult(
            ok=False,
            code="deploy.install.validation_failed",
            summary=f"Deployment install failed validation: {len(errors)} error(s).",
            details={"mode": mode, "targets": active_targets, "errors": errors},
            warnings=all_warnings,
            remediation=["Fix the reported validation errors; no deployment files were installed."],
        )

    all_rendered = [rendered for _target, rendered in rendered_pairs]
    if not all_rendered:
        return DeployInstallResult(
            ok=False,
            code="deploy.install.no_files",
            summary="No files were rendered for installation.",
            warnings=all_warnings,
            remediation=["Check deployment targets and configuration."],
        )

    from app.deployment.drift import (
        MANIFEST_FILENAME,
        compute_content_hash,
        load_managed_manifest,
        save_managed_manifest,
    )
    from app.deployment.install import execute_installation, plan_installation

    install_base = Path(base_dir) if base_dir else None
    plan = plan_installation(
        all_rendered,
        force=force,
        base_dir=install_base,
        dry_run=dry_run,
    )
    all_warnings.extend(plan.warnings)

    result = execute_installation(plan, dry_run=dry_run)

    installed = [str(p) for p in result.installed_files]
    manifest_base = install_base if install_base is not None else Path("/etc/devlog")
    manifest_path = manifest_base / MANIFEST_FILENAME

    manifest_written = False
    if result.ok and not dry_run:
        installed_set = {managed.path for managed in plan.files} & set(result.installed_files)
        manifest_files = load_managed_manifest(manifest_path)
        for managed in plan.files:
            if managed.path in installed_set:
                manifest_files[managed.path] = compute_content_hash(managed.content)
        if manifest_files:
            try:
                save_managed_manifest(manifest_path, manifest_files)
                manifest_written = True
            except OSError as exc:
                return DeployInstallResult(
                    ok=False,
                    code="deploy.install.manifest_failed",
                    summary=f"Installed files but failed to write managed manifest: {exc}",
                    installed_files=installed,
                    details={
                        "mode": mode,
                        "targets": active_targets,
                        "force": force,
                        "dry_run": dry_run,
                        "base_dir": str(install_base) if install_base else None,
                        "manifest": str(manifest_path),
                        "errors": [str(exc)],
                    },
                    warnings=all_warnings,
                    remediation=[
                        "Verify permissions on the manifest directory and re-run install."
                    ],
                )
        else:
            all_warnings.append(
                "No managed manifest was written because no files were installed "
                "and no existing manifest was found."
            )

    summary = f"{'Dry run: ' if dry_run else ''}Installed {len(installed)} file(s)."
    if result.errors:
        summary += f" {len(result.errors)} error(s)."

    return DeployInstallResult(
        ok=result.ok,
        code="deploy.install.ok" if result.ok else "deploy.install.failed",
        summary=summary,
        installed_files=installed,
        details={
            "mode": mode,
            "targets": active_targets,
            "force": force,
            "dry_run": dry_run,
            "base_dir": str(install_base) if install_base else None,
            "manifest": str(manifest_path) if manifest_written else None,
            "backed_up": [str(p) for p in result.backed_up_files],
            "errors": result.errors,
        },
        warnings=all_warnings,
    )


def deploy_check(
    mode: str,
    *,
    base_dir: str | None = None,
) -> DeployCheckResult:
    try:
        ctx = _build_context(mode)
    except (ValueError, OSError) as exc:
        return DeployCheckResult(
            ok=False,
            code="deploy.check.context_error",
            summary=f"Failed to build deployment context: {exc}",
            remediation=["Check that the deployment mode is valid and config is accessible."],
        )

    context_errors = _validate_context(ctx)
    if context_errors:
        return DeployCheckResult(
            ok=False,
            code="deploy.check.invalid_context",
            summary="Deployment context validation failed: " + "; ".join(context_errors),
            details={"mode": mode, "errors": context_errors},
            remediation=["Fix the configuration or mode before checking deployment drift."],
        )

    active_targets = ALL_TARGETS
    rendered_pairs, all_warnings, errors = _render_and_validate(ctx, active_targets)
    if errors:
        return DeployCheckResult(
            ok=False,
            code="deploy.check.validation_failed",
            summary=f"Deployment check failed validation: {len(errors)} error(s).",
            details={"mode": mode, "targets": active_targets, "errors": errors},
            warnings=all_warnings,
            remediation=["Fix the reported validation errors before checking installed files."],
        )

    from app.deployment.drift import (
        MANIFEST_FILENAME,
        check_drift,
        inspect_managed_manifest,
    )
    from app.deployment.install import resolve_target_path

    install_base = Path(base_dir) if base_dir else Path("/etc/devlog")
    manifest_path = install_base / MANIFEST_FILENAME
    inspection = inspect_managed_manifest(manifest_path)

    if inspection.error is not None:
        code = (
            "deploy.check.manifest_missing"
            if not inspection.exists
            else "deploy.check.manifest_corrupt"
        )
        return DeployCheckResult(
            ok=False,
            code=code,
            summary=inspection.error,
            clean=False,
            details={
                "mode": mode,
                "manifest": str(manifest_path),
                "errors": [inspection.error],
            },
            warnings=all_warnings,
            remediation=[
                "Run 'devlog deploy install --mode <mode>' to write the managed manifest, "
                "or verify the base directory is correct."
            ],
        )

    active_files = {
        resolve_target_path(rendered, install_base if base_dir else None)
        for _target, rendered in rendered_pairs
    }
    report = check_drift(inspection.files, install_base, active_files=active_files)

    if report.clean:
        summary = "No managed drift detected."
    else:
        summary = (
            f"Drift detected: {report.drift_count} file(s) modified or missing, "
            f"{report.stale_count} stale."
        )

    warnings = list(all_warnings)
    if report.unmanaged_count:
        warnings.append(
            f"{report.unmanaged_count} unmanaged file(s) found; unmanaged files are informational."
        )

    return DeployCheckResult(
        ok=report.clean,
        code="deploy.check.clean" if report.clean else "deploy.check.drift",
        summary=summary,
        clean=report.clean,
        drift_count=report.drift_count,
        stale_count=report.stale_count,
        unmanaged_count=report.unmanaged_count,
        details={
            "mode": mode,
            "manifest": str(manifest_path),
            "managed_count": report.managed_count,
            "unmanaged_count": report.unmanaged_count,
            "stale_count": report.stale_count,
            "items": [
                {
                    "path": str(item.path),
                    "status": item.status.value,
                    "description": item.description,
                }
                for item in report.items
            ],
        },
        warnings=warnings,
    )


def _lifecycle_ctx(mode: str | None = None):
    from app.deployment.lifecycle import (
        detect_backend,
        resolve_compose_dir,
        resolve_install_mode,
        resolve_installation_metadata,
    )

    install_mode = resolve_install_mode(mode)
    metadata = resolve_installation_metadata(install_mode)
    backend = detect_backend(metadata, install_mode)
    user_unit = backend.value == "systemd_user"
    compose_dir = resolve_compose_dir(install_mode, metadata) if backend.value == "docker" else None
    return backend, user_unit, compose_dir


def lifecycle_status(mode: str | None = None) -> LifecycleResult:
    try:
        from app.deployment.lifecycle import get_service_status

        backend, user_unit, compose_dir = _lifecycle_ctx(mode)
        status = get_service_status(backend, user_unit=user_unit, compose_dir=compose_dir)

        return LifecycleResult(
            ok=True,
            code="lifecycle.status.ok",
            summary=f"Service backend: {backend.value}, status: {status.status.value}.",
            status=status.status.value,
            backend=backend.value,
            details={
                "pid": status.pid,
                "uptime": status.uptime,
                "health": status.health,
                **status.details,
            },
        )
    except Exception as exc:
        return LifecycleResult(
            ok=False,
            code="lifecycle.status.error",
            summary=f"Failed to get service status: {exc}",
        )


def lifecycle_start(mode: str | None = None) -> LifecycleResult:
    try:
        from app.deployment.lifecycle import start_service

        backend, user_unit, compose_dir = _lifecycle_ctx(mode)
        ok, message = start_service(backend, user_unit=user_unit, compose_dir=compose_dir)

        return LifecycleResult(
            ok=ok,
            code="lifecycle.start.ok" if ok else "lifecycle.start.failed",
            summary=message or ("Service started." if ok else "Failed to start service."),
            backend=backend.value,
        )
    except Exception as exc:
        return LifecycleResult(
            ok=False,
            code="lifecycle.start.error",
            summary=f"Failed to start service: {exc}",
        )


def lifecycle_stop(mode: str | None = None) -> LifecycleResult:
    try:
        from app.deployment.lifecycle import stop_service

        backend, user_unit, compose_dir = _lifecycle_ctx(mode)
        ok, message = stop_service(backend, user_unit=user_unit, compose_dir=compose_dir)

        return LifecycleResult(
            ok=ok,
            code="lifecycle.stop.ok" if ok else "lifecycle.stop.failed",
            summary=message or ("Service stopped." if ok else "Failed to stop service."),
            backend=backend.value,
        )
    except Exception as exc:
        return LifecycleResult(
            ok=False,
            code="lifecycle.stop.error",
            summary=f"Failed to stop service: {exc}",
        )


def lifecycle_restart(mode: str | None = None) -> LifecycleResult:
    try:
        from app.deployment.lifecycle import restart_service

        backend, user_unit, compose_dir = _lifecycle_ctx(mode)
        ok, message = restart_service(backend, user_unit=user_unit, compose_dir=compose_dir)

        return LifecycleResult(
            ok=ok,
            code="lifecycle.restart.ok" if ok else "lifecycle.restart.failed",
            summary=message or ("Service restarted." if ok else "Failed to restart service."),
            backend=backend.value,
        )
    except Exception as exc:
        return LifecycleResult(
            ok=False,
            code="lifecycle.restart.error",
            summary=f"Failed to restart service: {exc}",
        )


def lifecycle_logs(
    *,
    follow: bool = False,
    tail: int = 50,
    component: str = "web",
    mode: str | None = None,
) -> LifecycleResult:
    try:
        from app.deployment.lifecycle import get_logs

        backend, user_unit, compose_dir = _lifecycle_ctx(mode)
        ok, output = get_logs(
            backend,
            follow=follow,
            tail=tail,
            component=component,
            user_unit=user_unit,
            compose_dir=compose_dir,
        )

        return LifecycleResult(
            ok=ok,
            code="lifecycle.logs.ok" if ok else "lifecycle.logs.failed",
            summary=f"Logs for component '{component}' ({tail} lines{' with follow' if follow else ''}).",
            backend=backend.value,
            details={"component": component, "output": output},
        )
    except Exception as exc:
        return LifecycleResult(
            ok=False,
            code="lifecycle.logs.error",
            summary=f"Failed to get logs: {exc}",
        )
