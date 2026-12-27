"""CLI context object passed through Click commands."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config.paths import PathResolution


def _system_install_detected() -> bool:
    """Report whether the host carries a system-scope installation."""
    from app.filesystem.layout import InstallMode, detect_mode

    return detect_mode().detected_mode == InstallMode.SYSTEM


@dataclass
class CliContext:
    config_path: Path | None = None
    env_file: Path | None = None
    json_mode: bool = False
    quiet: bool = False
    verbose: bool = False
    no_color: bool = False

    @classmethod
    def from_env(cls) -> CliContext:
        is_tty = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
        return cls(no_color=not is_tty)

    def path_resolutions(self) -> tuple[PathResolution, PathResolution]:
        """Resolve the config and env files of the installation on this host."""
        from app.config.paths import resolve_config_path, resolve_env_file_path

        system_mode = _system_install_detected()
        return (
            resolve_config_path(self.config_path, system_mode=system_mode),
            resolve_env_file_path(self.env_file, system_mode=system_mode),
        )

    def selected_paths(self) -> tuple[Path | None, Path | None]:
        """Resolve the config and env files the same way create_app does."""
        config_resolution, env_resolution = self.path_resolutions()
        config_path = (
            config_resolution.selected.path if config_resolution.selected is not None else None
        )
        env_file = env_resolution.selected.path if env_resolution.selected is not None else None
        return config_path, env_file

    def ensure_app_context(self) -> Any:
        """Construct Flask app and return it. Deferred import to avoid app creation for --help/--version."""
        from app import create_app

        return create_app()
