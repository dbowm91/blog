from __future__ import annotations

import os
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.deployment.model import RenderResult


@dataclass(frozen=True)
class ManagedFile:
    path: Path
    content: str
    permissions: int
    backup_path: Path | None = None


@dataclass(frozen=True)
class InstallPlan:
    files: list[ManagedFile] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    dry_run: bool = False


@dataclass(frozen=True)
class InstallResult:
    ok: bool
    installed_files: list[Path] = field(default_factory=list)
    backed_up_files: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


DEFAULT_TARGET_DIRS: dict[str, str] = {
    "systemd": "/etc/systemd/system",
    "compose": "/etc/devlog",
    "caddy": "/etc/caddy",
    "nginx": "/etc/nginx/conf.d",
    "logrotate": "/etc/logrotate.d",
}


def resolve_target_path(
    rendered: RenderResult,
    base_dir: Path | None = None,
) -> Path:
    """Resolve the path an artifact is installed to.

    Without an explicit base directory each target goes to the directory its
    consumer reads: systemd units into /etc/systemd/system, the nginx include
    into /etc/nginx/conf.d and so on. An explicit base directory overrides
    that and sends every rendered file into one directory.
    """
    if rendered.filename.startswith("/"):
        return Path(rendered.filename)
    if base_dir is not None:
        return base_dir / rendered.filename
    default_dir = DEFAULT_TARGET_DIRS.get(rendered.target, DEFAULT_TARGET_DIRS["compose"])
    return Path(default_dir) / rendered.filename


def plan_installation(
    rendered_files: list[RenderResult],
    *,
    force: bool = False,
    base_dir: Path | None = None,
    dry_run: bool = False,
) -> InstallPlan:
    """Plan where the rendered files are written.

    Existing targets are skipped unless force is set. With force, the previous
    file is backed up first so a failed install can restore it.
    """
    managed: list[ManagedFile] = []
    warnings: list[str] = []

    for rendered in rendered_files:
        target = resolve_target_path(rendered, base_dir)
        backup: Path | None = None

        if target.exists():
            if force:
                if not dry_run:
                    backup = _backup_file(target)
                    if backup is None:
                        warnings.append(f"Cannot back up existing file, skipping: {target}")
                        continue
                warnings.append(f"Overwriting existing file: {target}")
            else:
                warnings.append(f"File already exists, skipping: {target}")
                continue

        managed.append(
            ManagedFile(
                path=target,
                content=rendered.content,
                permissions=rendered.permissions,
                backup_path=backup,
            )
        )

    return InstallPlan(
        files=managed,
        warnings=warnings,
        dry_run=dry_run,
    )


def _backup_file(path: Path) -> Path | None:
    if not path.exists():
        return None
    backup_path = path.with_suffix(path.suffix + ".bak")
    try:
        shutil.copy2(str(path), str(backup_path))
        return backup_path
    except OSError:
        return None


def backup_file(path: Path) -> Path | None:
    return _backup_file(path)


def _fsync_directory(directory: Path) -> None:
    try:
        dir_fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _atomic_write(path: Path, content: str, mode: int = 0o644) -> None:
    """Atomically write content with final permissions before replacement.

    The temporary file is created in the destination directory with O_EXCL
    and its final mode is applied with fchmod before any content is written or
    the target is replaced. There is no post-replace chmod window.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
    tmp_path: Path | None = None
    fd = -1
    for _ in range(20):
        candidate = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        try:
            fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
        except FileExistsError:
            continue
        tmp_path = candidate
        break
    if tmp_path is None:
        raise OSError(f"Could not create temporary file for {path}")

    try:
        try:
            os.fchmod(fd, mode)
            with os.fdopen(fd, "wb", closefd=True) as handle:
                fd = -1
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            raise
        try:
            os.replace(str(tmp_path), str(path))
        except BaseException:
            raise
        _fsync_directory(path.parent)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


atomic_write = _atomic_write


def _restore_backups(backups: list[tuple[Path, Path]]) -> bool:
    all_ok = True
    for original, backup in backups:
        if backup is None or not backup.exists():
            all_ok = False
            continue
        try:
            shutil.copy2(str(backup), str(original))
        except OSError:
            all_ok = False
    return all_ok


def restore_backups(backups: list[tuple[Path, Path]]) -> bool:
    return _restore_backups(backups)


def _rollback(
    backups: list[tuple[Path, Path]],
    newly_created: list[Path],
) -> bool:
    restored = _restore_backups(backups)
    removed = True
    for path in newly_created:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            removed = False
    return restored and removed


def execute_installation(
    plan: InstallPlan,
    *,
    dry_run: bool = False,
) -> InstallResult:
    effective_dry_run = dry_run or plan.dry_run
    if effective_dry_run:
        return InstallResult(
            ok=True,
            installed_files=[mf.path for mf in plan.files],
            backed_up_files=[mf.backup_path for mf in plan.files if mf.backup_path],
            warnings=plan.warnings + ["Dry run; no files were written"],
        )

    installed: list[Path] = []
    backed_up: list[Path] = []
    errors: list[str] = []
    rollback_pairs: list[tuple[Path, Path]] = []
    newly_created: list[Path] = []

    for managed in plan.files:
        try:
            if managed.backup_path is not None:
                backed_up.append(managed.backup_path)
                rollback_pairs.append((managed.path, managed.backup_path))

            _atomic_write(managed.path, managed.content, managed.permissions)
            if managed.backup_path is None:
                newly_created.append(managed.path)
            installed.append(managed.path)
        except OSError as exc:
            errors.append(f"Failed to write {managed.path}: {exc}")
            break

    if errors:
        if not _rollback(rollback_pairs, newly_created):
            errors.append("Rollback did not fully restore all files.")
        return InstallResult(
            ok=False,
            installed_files=[],
            backed_up_files=backed_up,
            errors=errors,
            warnings=plan.warnings,
        )

    return InstallResult(
        ok=True,
        installed_files=installed,
        backed_up_files=backed_up,
        warnings=plan.warnings,
    )
