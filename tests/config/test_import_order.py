from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def run_python(code: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_config_modules_import_first_in_fresh_interpreters() -> None:
    modules = (
        "app.config",
        "app.config.paths",
        "app.config.loader",
        "app.config_legacy",
    )
    for module in modules:
        result = run_python(f"import {module}", PROJECT_ROOT)
        assert result.returncode == 0, f"{module}: {result.stderr}"


def test_config_legacy_import_is_independent_of_working_directory() -> None:
    result = run_python("import app.config_legacy", Path("/tmp"))
    assert result.returncode == 0, result.stderr


def test_config_lazy_legacy_exports_preserve_public_surface() -> None:
    code = (
        "import app.config as config\n"
        "namespace = {}\n"
        "exec('from app.config import *', namespace)\n"
        "assert all(name in namespace for name in config.__all__)\n"
        "assert all(name in dir(config) for name in config.__all__)\n"
        "from app.config import APP_TITLE\n"
        "assert APP_TITLE == config.APP_TITLE\n"
        "assert config.SchedulerConfig is namespace['SchedulerConfig']\n"
        "assert all(hasattr(config, name) for name in ('_env', '_env_str', '_env_bool', 'is_production', 'COMPRESS_ALGORITHM'))\n"
    )
    result = run_python(code, PROJECT_ROOT)
    assert result.returncode == 0, result.stderr
