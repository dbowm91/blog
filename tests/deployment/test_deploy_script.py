from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from app.filesystem.layout import InstallMode, RuntimePaths

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy.sh"


def _managed_system_files() -> list[str]:
    script = SCRIPT.read_text(encoding="utf-8")
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("for managed_file in"):
            body = stripped.removeprefix("for managed_file in")
            return body.removesuffix("; do").split()
    return []


def _run(args, cwd):
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        cwd=str(cwd),
    )


def _copy_checkout(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, root / "scripts" / "deploy.sh")
    (root / ".env.example").write_text("SECRET_KEY=\nADMIN_PASSWORD=\n")
    return root


class TestDeployScriptSyntax:
    def test_script_is_syntactically_valid(self):
        result = subprocess.run(
            ["bash", "-n", str(SCRIPT)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_help_documents_both_paths(self, tmp_path):
        root = _copy_checkout(tmp_path)
        result = _run(["--help"], root)
        assert result.returncode == 0
        assert "--docker" in result.stdout
        assert "--native" in result.stdout
        assert "--domain" in result.stdout

    def test_unknown_option_fails(self, tmp_path):
        root = _copy_checkout(tmp_path)
        result = _run(["--nonsense"], root)
        assert result.returncode != 0
        assert "Unknown option" in result.stderr


class TestDeployScriptDryRun:
    def test_docker_dry_run_writes_nothing(self, tmp_path):
        root = _copy_checkout(tmp_path)
        result = _run(["--docker", "--dry-run"], root)
        assert not (root / ".env").exists()
        assert "dry-run" in result.stdout

    def test_native_dry_run_writes_nothing(self, tmp_path):
        root = _copy_checkout(tmp_path)
        result = _run(["--native", "--dry-run"], root)
        assert not (root / ".env").exists()
        assert "dry-run" in result.stdout

    def test_domain_and_no_tls_conflict(self, tmp_path):
        root = _copy_checkout(tmp_path)
        result = _run(["--docker", "--domain", "blog.example.com", "--no-tls"], root)
        assert result.returncode != 0


class TestDeployScriptServiceAccess:
    def test_service_account_is_granted_access_to_the_system_configuration(self, monkeypatch):
        for name in ("DEVLOG_CONFIG", "DEVLOG_CONFIG_FILE", "DEVLOG_ENV_FILE"):
            monkeypatch.delenv(name, raising=False)
        paths = RuntimePaths.for_mode(InstallMode.SYSTEM)
        managed = _managed_system_files()
        assert str(paths.config_file.path) in managed
        assert str(paths.env_file.path) in managed

    def test_managed_files_are_shared_with_the_service_account(self):
        script = SCRIPT.read_text(encoding="utf-8")
        assert 'chown "root:${SERVICE_USER}"' in script
        assert "chmod 640" in script
