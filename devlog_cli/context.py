"""CLI context object passed through Click commands."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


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

    def selected_paths(self) -> tuple[Path | None, Path | None]:
        """Resolve the config and env files the same way create_app does."""
        from app.config.paths import resolve_config_path, resolve_env_file_path

        config_resolution = resolve_config_path(self.config_path)
        env_resolution = resolve_env_file_path(self.env_file)
        config_path = (
            config_resolution.selected.path if config_resolution.selected is not None else None
        )
        env_file = env_resolution.selected.path if env_resolution.selected is not None else None
        return config_path, env_file

    def child_env(self) -> dict[str, str]:
        """Build the environment for child processes with selected paths exported."""
        env = os.environ.copy()
        config_path, env_file = self.selected_paths()
        if config_path is not None:
            env["DEVLOG_CONFIG"] = str(config_path)
        if env_file is not None:
            env["DEVLOG_ENV_FILE"] = str(env_file)
        return env

    def ensure_app_context(self) -> Any:
        """Construct Flask app and return it. Deferred import to avoid app creation for --help/--version."""
        from app import create_app

        return create_app(config_path=self.config_path, env_file=self.env_file)
