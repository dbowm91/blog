from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from app.deployment.install import atomic_write


class DriftStatus(Enum):
    MISSING = "missing"
    MODIFIED = "modified"
    UNMANAGED = "unmanaged"
    STALE = "stale"


@dataclass(frozen=True)
class DriftItem:
    path: Path
    status: DriftStatus
    expected_hash: str | None = None
    actual_hash: str | None = None
    description: str = ""


@dataclass(frozen=True)
class DriftReport:
    items: list[DriftItem] = field(default_factory=list)
    clean: bool = True
    managed_count: int = 0
    drift_count: int = 0
    unmanaged_count: int = 0
    stale_count: int = 0


@dataclass(frozen=True)
class ManifestInspection:
    files: dict[Path, str] = field(default_factory=dict)
    exists: bool = False
    error: str | None = None


MANIFEST_FILENAME = ".devlog-manifest.json"
IGNORED_UNMANAGED_NAMES = frozenset(
    {
        "config.toml",
        ".env",
        "devlog.env",
        MANIFEST_FILENAME,
        ".devlog-installation.json",
    }
)


def compute_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def check_drift(
    managed_files: dict[Path, str],
    scan_dir: Path,
    *,
    active_files: set[Path] | None = None,
) -> DriftReport:
    items: list[DriftItem] = []
    managed_count = len(managed_files)
    drift_count = 0
    unmanaged_count = 0
    stale_count = 0
    active_set = {Path(path) for path in active_files} if active_files is not None else None

    for expected_path, expected_hash in managed_files.items():
        actual_hash: str | None = None
        readable = False
        if expected_path.exists():
            try:
                actual_hash = compute_content_hash(expected_path.read_text(encoding="utf-8"))
                readable = True
            except (OSError, UnicodeDecodeError):
                readable = False

        if active_set is not None and expected_path not in active_set:
            items.append(
                DriftItem(
                    path=expected_path,
                    status=DriftStatus.STALE,
                    expected_hash=expected_hash,
                    actual_hash=actual_hash if readable else None,
                    description=(
                        "Managed file is no longer rendered by the current deployment "
                        f"configuration: {expected_path}"
                    ),
                )
            )
            stale_count += 1
            continue

        if not expected_path.exists():
            items.append(
                DriftItem(
                    path=expected_path,
                    status=DriftStatus.MISSING,
                    expected_hash=expected_hash,
                    description=f"Expected file missing: {expected_path}",
                )
            )
            drift_count += 1
            continue

        if not readable:
            items.append(
                DriftItem(
                    path=expected_path,
                    status=DriftStatus.MODIFIED,
                    expected_hash=expected_hash,
                    description=f"Cannot read file: {expected_path}",
                )
            )
            drift_count += 1
            continue

        if actual_hash != expected_hash:
            items.append(
                DriftItem(
                    path=expected_path,
                    status=DriftStatus.MODIFIED,
                    expected_hash=expected_hash,
                    actual_hash=actual_hash,
                    description=f"Content mismatch: {expected_path}",
                )
            )
            drift_count += 1

    if scan_dir.exists():
        for child in scan_dir.iterdir():
            if not child.is_file():
                continue
            if child.suffix in (".bak", ".tmp"):
                continue
            if child.name in IGNORED_UNMANAGED_NAMES:
                continue
            if child not in managed_files:
                items.append(
                    DriftItem(
                        path=child,
                        status=DriftStatus.UNMANAGED,
                        description=f"Unmanaged file found: {child}",
                    )
                )
                unmanaged_count += 1

    return DriftReport(
        items=items,
        clean=drift_count == 0 and stale_count == 0,
        managed_count=managed_count,
        drift_count=drift_count,
        unmanaged_count=unmanaged_count,
        stale_count=stale_count,
    )


def inspect_managed_manifest(manifest_path: Path) -> ManifestInspection:
    if not manifest_path.exists():
        return ManifestInspection(
            exists=False,
            error=f"Managed manifest not found: {manifest_path}",
        )
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return ManifestInspection(
            exists=True,
            error=f"Managed manifest is unreadable or corrupt: {manifest_path} ({exc})",
        )
    if not isinstance(raw, dict):
        return ManifestInspection(
            exists=True,
            error=f"Managed manifest is corrupt: {manifest_path} (expected a JSON object)",
        )
    files: dict[Path, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str) or not key:
            return ManifestInspection(
                exists=True,
                error=f"Managed manifest is corrupt: {manifest_path} (invalid entry)",
            )
        files[Path(key)] = value
    if not files:
        return ManifestInspection(
            exists=True,
            error=f"Managed manifest is empty: {manifest_path}",
        )
    return ManifestInspection(files=files, exists=True)


def load_managed_manifest(manifest_path: Path) -> dict[Path, str]:
    inspection = inspect_managed_manifest(manifest_path)
    if inspection.error is not None:
        return {}
    return inspection.files


def save_managed_manifest(manifest_path: Path, files: dict[Path, str]) -> None:
    serializable = {str(k): v for k, v in sorted(files.items(), key=lambda x: str(x[0]))}
    content = json.dumps(serializable, indent=2, sort_keys=True) + "\n"
    atomic_write(manifest_path, content, 0o644)
