from __future__ import annotations

import json
import os

from app.config.model import CeleryConfig, DevLogConfig, SchedulerConfig
from app.deployment import install as install_module
from app.deployment.drift import MANIFEST_FILENAME, compute_content_hash
from app.deployment.model import RenderResult
from app.services.operations.deploy import (
    deploy_check,
    deploy_install,
    deploy_render,
)


def _use_config(app, config):
    app.config["DEVLOG_CONFIG"] = config
    return config


class TestDeployInstallManifest:
    def test_install_writes_manifest_for_installed_files(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        result = deploy_install("system", base_dir=str(tmp_path))
        assert result.ok is True, result.summary
        manifest_path = tmp_path / MANIFEST_FILENAME
        assert manifest_path.exists()
        assert os.stat(manifest_path).st_mode & 0o777 == 0o644
        manifest = json.loads(manifest_path.read_text())
        assert manifest
        installed = {str(p) for p in result.installed_files}
        assert set(manifest) <= installed
        for path_str, digest in manifest.items():
            assert digest == compute_content_hash(open(path_str).read())
        assert str(tmp_path / "config.toml") not in manifest
        assert str(tmp_path / ".env") not in manifest

    def test_dry_run_does_not_write_files_or_manifest(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        result = deploy_install("system", targets=["nginx"], dry_run=True, base_dir=str(tmp_path))
        assert result.ok is True
        assert result.installed_files
        assert not any(tmp_path.iterdir())
        assert not (tmp_path / MANIFEST_FILENAME).exists()

    def test_failed_install_rolls_back_and_writes_no_manifest(self, app, tmp_path, monkeypatch):
        _use_config(app, DevLogConfig())
        real_atomic_write = install_module._atomic_write

        def fail_env(path, content, mode=0o644):
            if path.name == "docker-compose.env":
                raise OSError("simulated failure")
            return real_atomic_write(path, content, mode)

        monkeypatch.setattr(install_module, "_atomic_write", fail_env)
        result = deploy_install("docker", targets=["compose"], base_dir=str(tmp_path))
        assert result.ok is False
        assert result.code == "deploy.install.failed"
        assert not (tmp_path / MANIFEST_FILENAME).exists()
        assert not (tmp_path / "docker-compose.yml").exists()
        assert not (tmp_path / "docker-compose.env").exists()

    def test_dry_run_with_force_does_not_create_backups(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        target = tmp_path / "devlog.conf"
        target.write_text("original\n")
        result = deploy_install(
            "system",
            targets=["nginx"],
            force=True,
            dry_run=True,
            base_dir=str(tmp_path),
        )
        assert result.ok is True
        assert target.read_text() == "original\n"
        assert not (tmp_path / "devlog.conf.bak").exists()
        assert not (tmp_path / MANIFEST_FILENAME).exists()

    def test_repeated_install_without_force_preserves_manifest(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        first = deploy_install("system", base_dir=str(tmp_path))
        assert first.ok is True, first.summary
        manifest_path = tmp_path / MANIFEST_FILENAME
        before = manifest_path.read_text()
        second = deploy_install("system", base_dir=str(tmp_path))
        assert second.ok is True
        assert second.installed_files == []
        assert manifest_path.read_text() == before
        check = deploy_check("system", base_dir=str(tmp_path))
        assert check.ok is True
        assert check.clean is True

    def test_partial_install_merges_existing_manifest(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        first = deploy_install("system", targets=["nginx"], base_dir=str(tmp_path))
        assert first.ok is True, first.summary
        second = deploy_install("system", targets=["compose"], base_dir=str(tmp_path))
        assert second.ok is True, second.summary
        manifest = json.loads((tmp_path / MANIFEST_FILENAME).read_text())
        assert str(tmp_path / "devlog.conf") in manifest
        assert str(tmp_path / "docker-compose.yml") in manifest
        assert str(tmp_path / "docker-compose.env") in manifest
        check = deploy_check("system", base_dir=str(tmp_path))
        assert check.ok is True
        assert check.clean is True

    def test_force_reinstall_restores_managed_file_and_manifest(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        first = deploy_install("system", targets=["nginx"], base_dir=str(tmp_path))
        assert first.ok is True, first.summary
        target = tmp_path / "devlog.conf"
        target.write_text("tampered\n")
        second = deploy_install("system", targets=["nginx"], force=True, base_dir=str(tmp_path))
        assert second.ok is True, second.summary
        check = deploy_check("system", base_dir=str(tmp_path))
        assert check.ok is True
        assert check.drift_count == 0


class TestDeployCheckManifest:
    def _install(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        result = deploy_install("system", base_dir=str(tmp_path))
        assert result.ok is True, result.summary
        return result

    def test_clean_install_with_config_secrets_and_unmanaged(self, app, tmp_path):
        self._install(app, tmp_path)
        (tmp_path / "config.toml").write_text("[server]\n")
        (tmp_path / ".env").write_text("SECRET_KEY=abcd\n")
        (tmp_path / "extra.txt").write_text("unmanaged\n")
        result = deploy_check("system", base_dir=str(tmp_path))
        assert result.ok is True
        assert result.clean is True
        assert result.drift_count == 0
        assert result.unmanaged_count == 1

    def test_modified_managed_file_is_drift(self, app, tmp_path):
        self._install(app, tmp_path)
        target = tmp_path / "devlog.conf"
        target.write_text(target.read_text() + "\n# changed\n")
        result = deploy_check("system", base_dir=str(tmp_path))
        assert result.ok is False
        assert result.clean is False
        assert result.drift_count == 1
        statuses = {item["status"] for item in result.details["items"]}
        assert "modified" in statuses

    def test_missing_managed_file_is_drift(self, app, tmp_path):
        self._install(app, tmp_path)
        (tmp_path / "devlog.conf").unlink()
        result = deploy_check("system", base_dir=str(tmp_path))
        assert result.ok is False
        assert result.drift_count == 1
        statuses = {item["status"] for item in result.details["items"]}
        assert "missing" in statuses

    def test_stale_manifest_entry_is_reported(self, app, tmp_path):
        self._install(app, tmp_path)
        manifest_path = tmp_path / MANIFEST_FILENAME
        manifest = json.loads(manifest_path.read_text())
        stale_path = tmp_path / "removed-old.conf"
        manifest[str(stale_path)] = compute_content_hash("old")
        manifest_path.write_text(json.dumps(manifest))
        result = deploy_check("system", base_dir=str(tmp_path))
        assert result.ok is False
        assert result.stale_count == 1
        statuses = {item["status"] for item in result.details["items"]}
        assert "stale" in statuses

    def test_missing_manifest_is_explicit_failure(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        result = deploy_check("system", base_dir=str(tmp_path))
        assert result.ok is False
        assert result.code == "deploy.check.manifest_missing"
        assert result.clean is False

    def test_corrupt_manifest_is_explicit_failure(self, app, tmp_path):
        _use_config(app, DevLogConfig())
        (tmp_path / MANIFEST_FILENAME).write_text("not json {")
        result = deploy_check("system", base_dir=str(tmp_path))
        assert result.ok is False
        assert result.code == "deploy.check.manifest_corrupt"


class TestDeploymentValidation:
    def test_context_validation_blocks_render_install_check(self, app, tmp_path):
        _use_config(
            app,
            DevLogConfig(
                scheduler=SchedulerConfig(enabled=True),
                celery=CeleryConfig(broker_url=""),
            ),
        )
        render_result = deploy_render("system", targets=["nginx"])
        assert render_result.ok is False
        assert render_result.code == "deploy.render.invalid_context"
        assert render_result.files == []

        install_result = deploy_install("system", targets=["nginx"], base_dir=str(tmp_path))
        assert install_result.ok is False
        assert install_result.code == "deploy.install.invalid_context"
        assert not any(tmp_path.iterdir())

        check_result = deploy_check("system", base_dir=str(tmp_path))
        assert check_result.ok is False
        assert check_result.code == "deploy.check.invalid_context"

    def test_malformed_proxy_output_fails_render_and_install(self, app, tmp_path, monkeypatch):
        _use_config(app, DevLogConfig())
        bad = RenderResult(
            content="server {\n    listen 80;\n",
            filename="devlog.conf",
            managed=True,
            target="nginx",
        )

        def fake_render_nginx(ctx):
            return [bad]

        monkeypatch.setattr("app.services.operations.deploy._render_nginx", fake_render_nginx)
        render_result = deploy_render("system", targets=["nginx"])
        assert render_result.ok is False
        assert render_result.code == "deploy.render.validation_failed"
        assert render_result.files == []
        assert any("nginx" in error for error in render_result.details["errors"])

        install_result = deploy_install("system", targets=["nginx"], base_dir=str(tmp_path))
        assert install_result.ok is False
        assert install_result.code == "deploy.install.validation_failed"
        assert not any(tmp_path.iterdir())

    def test_malformed_unit_output_fails_render(self, app, monkeypatch):
        _use_config(app, DevLogConfig())

        def fake_render_systemd(ctx):
            return [
                RenderResult(
                    content="[Unit]\nDescription=broken\n",
                    filename="devlog-web.service",
                    managed=True,
                    target="systemd",
                )
            ]

        monkeypatch.setattr("app.services.operations.deploy._render_systemd", fake_render_systemd)
        result = deploy_render("system", targets=["systemd"])
        assert result.ok is False
        assert result.code == "deploy.render.validation_failed"
        assert any("Missing required section" in error for error in result.details["errors"])

    def test_malformed_compose_output_fails_render(self, app, monkeypatch):
        _use_config(app, DevLogConfig())

        def fake_render_compose(ctx):
            return [
                RenderResult(
                    content="services:\n  blog:\n",
                    filename="docker-compose.yml",
                    managed=True,
                    target="compose",
                )
            ]

        monkeypatch.setattr("app.services.operations.deploy._render_compose", fake_render_compose)
        result = deploy_render("docker", targets=["compose"])
        assert result.ok is False
        assert result.code == "deploy.render.validation_failed"
        assert any("Missing required service" in error for error in result.details["errors"])

    def test_malformed_compose_env_fails_render(self, app, monkeypatch):
        _use_config(app, DevLogConfig())

        def fake_render_compose_env(ctx):
            return [
                RenderResult(
                    content="SECRET_KEY=leaked\n",
                    filename="docker-compose.env",
                    managed=True,
                    target="compose",
                )
            ]

        monkeypatch.setattr(
            "app.services.operations.deploy._render_compose", fake_render_compose_env
        )
        result = deploy_render("docker", targets=["compose"])
        assert result.ok is False
        assert any("Secret variable" in error for error in result.details["errors"])
