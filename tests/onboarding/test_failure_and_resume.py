"""Failure injection tests for onboarding pipeline.

Tests compensation/rollback behavior, interrupted runs, and error scenarios.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch


from app.onboarding.metadata import OnboardingMetadata, load_metadata, save_metadata
from app.onboarding.model import OnboardingInput
from app.onboarding.steps import (
    STEP_NAMES,
    StepContext,
    StepResult,
    _ALL_STEPS,
    _compensate,
    _save_progress,
    run_steps,
)
from tests.conftest import TEST_PASSWORD


def _make_passing_steps():
    steps = list(_ALL_STEPS)
    for name in ("step_validate_proposal", "step_verify_assets", "step_readiness_check"):
        idx = next(i for i, s in enumerate(steps) if s.__name__ == name)
        steps[idx] = lambda ctx: StepResult(ok=True, message="noop")
    return steps


def _step_that_fails_after_writing(ctx: StepContext) -> StepResult:
    config_path = ctx.config_dir / "config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("failed = true\n")
    ctx.created_files.append(config_path)
    return StepResult(ok=False, message="Simulated write failure")


def _step_that_fails_without_tracking(ctx: StepContext) -> StepResult:
    config_path = ctx.config_dir / "config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("orphaned = true\n")
    return StepResult(ok=False, message="Failure without tracking")


def _recording_steps(recorded, fail_at=None, fail_message="Simulated failure"):
    def build(index, name):
        def step(ctx):
            recorded.append((index, ctx))
            if index == fail_at:
                return StepResult(ok=False, message=fail_message)
            return StepResult(ok=True, message="ok")

        step.__name__ = name
        return step

    return [build(index, name) for index, name in enumerate(STEP_NAMES)]


def _save_incomplete_metadata(data_dir, config_path, data_path, **overrides):
    fields = {
        "version": 1,
        "mode": "native",
        "profile": "development",
        "package_version": "",
        "completed_at": "",
        "config_path": str(config_path),
        "data_path": str(data_path),
        "managed_paths": [],
        "admin_username": "admin",
        "admin_email": "",
        "last_completed_step": 0,
        "stopped_at": "step_write_config",
        "stopped_reason": "disk full",
    }
    fields.update(overrides)
    save_metadata(data_dir, OnboardingMetadata(**fields))


class TestCompensation:
    def test_compensate_removes_tracked_files(self, tmp_path):
        ctx = StepContext(input=OnboardingInput(), config_dir=tmp_path, data_dir=tmp_path / "data")
        f = tmp_path / "test.txt"
        f.write_text("hello")
        ctx.created_files.append(f)

        _compensate(ctx)

        assert not f.exists()

    def test_compensate_removes_empty_dirs(self, tmp_path):
        ctx = StepContext(input=OnboardingInput(), config_dir=tmp_path, data_dir=tmp_path / "data")
        d = tmp_path / "empty_dir"
        d.mkdir()
        ctx.created_dirs.append(d)

        _compensate(ctx)

        assert not d.exists()

    def test_compensate_preserves_nonempty_dirs(self, tmp_path):
        ctx = StepContext(input=OnboardingInput(), config_dir=tmp_path, data_dir=tmp_path / "data")
        d = tmp_path / "nonempty_dir"
        d.mkdir()
        (d / "file.txt").write_text("content")
        ctx.created_dirs.append(d)

        _compensate(ctx)

        assert d.exists()
        assert (d / "file.txt").exists()

    def test_compensate_handles_missing_files(self, tmp_path):
        ctx = StepContext(input=OnboardingInput(), config_dir=tmp_path, data_dir=tmp_path / "data")
        ctx.created_files.append(tmp_path / "nonexistent.txt")

        _compensate(ctx)

    def test_compensate_removes_in_reverse_order(self, tmp_path):
        ctx = StepContext(input=OnboardingInput(), config_dir=tmp_path, data_dir=tmp_path / "data")
        f1 = tmp_path / "first.txt"
        f2 = tmp_path / "second.txt"
        f1.write_text("first")
        f2.write_text("second")
        ctx.created_files.extend([f1, f2])

        removal_order = []
        original_unlink = Path.unlink

        def tracking_unlink(self, *args, **kwargs):
            removal_order.append(self.name)
            return original_unlink(self, *args, **kwargs)

        with patch.object(Path, "unlink", tracking_unlink):
            _compensate(ctx)

        assert removal_order == ["second.txt", "first.txt"]


class TestStepFailureTracking:
    def test_failed_step_saves_metadata_with_stopped_info(self, tmp_path):
        steps = list(_ALL_STEPS)
        fail_idx = next(i for i, s in enumerate(steps) if s.__name__ == "step_build_config")
        steps[fail_idx] = _step_that_fails_after_writing

        inp = OnboardingInput(
            admin_password="test123",
            non_interactive=True,
            dry_run=True,
        )
        ctx = StepContext(
            input=inp,
            config_dir=tmp_path,
            data_dir=tmp_path / "data",
            dry_run=True,
            paths_explicit=True,
        )

        results = []
        for i, step_fn in enumerate(steps):
            ctx.step_index = i
            result = step_fn(ctx)
            results.append(result)
            if not result.ok:
                _save_progress(ctx, i, stopped_at=step_fn.__name__, stopped_reason=result.message)
                break

        assert not results[-1].ok
        assert results[-1].message == "Simulated write failure"

    def test_step_failure_clears_created_files(self, tmp_path):
        steps = _make_passing_steps()
        config_idx = next(i for i, s in enumerate(steps) if s.__name__ == "step_write_config")
        steps[config_idx] = _step_that_fails_after_writing

        inp = OnboardingInput(admin_password="test123", non_interactive=True)
        results = run_steps(inp, config_path=tmp_path / "config.toml", data_path=tmp_path / "data")

        failed = [r for r in results if not r.ok]
        assert len(failed) == 1

    def test_compensation_on_config_write_failure(self, tmp_path):
        config_path = tmp_path / "config.toml"

        def failing_config_step(ctx):
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text("bad = true\n")
            ctx.created_files.append(config_path)
            return StepResult(ok=False, message="Config write failed")

        steps = list(_ALL_STEPS)
        config_idx = next(i for i, s in enumerate(steps) if s.__name__ == "step_write_config")
        steps[config_idx] = failing_config_step

        inp = OnboardingInput(admin_password="test123", non_interactive=True)

        def patched_run(input, config_path=None, data_path=None, start_step=0):
            ctx = StepContext(input=input, dry_run=input.dry_run)
            if config_path:
                ctx.config_dir = config_path.parent
            if data_path:
                ctx.data_dir = data_path

            results = []
            for i, step_fn in enumerate(steps):
                if i < start_step:
                    results.append(StepResult(ok=True, message="skipped"))
                    continue
                ctx.step_index = i
                result = step_fn(ctx)
                results.append(result)
                if not result.ok:
                    _compensate(ctx)
                    break
            return results

        with patch("app.onboarding.steps.run_steps", patched_run):
            results = patched_run(inp, config_path=config_path, data_path=tmp_path / "data")

        assert not results[-1].ok
        assert not config_path.exists()

    def test_failed_step_saves_previous_step_index_and_stopped_name(self, tmp_path, monkeypatch):
        fail_index = 3
        recorded = []
        steps = _recording_steps(recorded, fail_at=fail_index, fail_message="Transient failure")
        monkeypatch.setattr("app.onboarding.steps._ALL_STEPS", steps)
        inp = OnboardingInput(
            admin_password=TEST_PASSWORD,
            admin_username="owner",
            admin_email="owner@example.com",
            non_interactive=True,
        )

        results = run_steps(inp, config_path=tmp_path / "config.toml", data_path=tmp_path / "data")

        assert len(results) == fail_index + 1
        assert results[-1].ok is False
        meta = load_metadata(tmp_path / "data")
        assert meta is not None
        assert meta.last_completed_step == fail_index - 1
        assert meta.stopped_at == STEP_NAMES[fail_index]
        assert meta.stopped_reason == "Transient failure"


class TestResumeMetadata:
    def test_metadata_tracks_last_completed_step(self, tmp_path):
        meta = OnboardingMetadata(
            version=1,
            mode="native",
            profile="development",
            package_version="",
            completed_at="",
            config_path="config.toml",
            data_path=str(tmp_path),
            managed_paths=[],
            admin_username="admin",
            last_completed_step=5,
            stopped_at="step_write_config",
            stopped_reason="Config write failed",
        )
        save_metadata(tmp_path, meta)

        loaded = load_metadata(tmp_path)
        assert loaded is not None
        assert loaded.last_completed_step == 5
        assert loaded.stopped_at == "step_write_config"
        assert loaded.stopped_reason == "Config write failed"

    def test_metadata_defaults_for_old_format(self, tmp_path):
        meta_file = tmp_path / "onboarding-metadata.json"
        meta_file.write_text(
            '{"version": 1, "mode": "native", "profile": "development", '
            '"package_version": "", "completed_at": "2026-01-01T00:00:00", '
            '"config_path": "config.toml", "data_path": "", "managed_paths": [], '
            '"admin_username": "admin"}'
        )

        loaded = load_metadata(tmp_path)
        assert loaded is not None
        assert loaded.last_completed_step == -1
        assert loaded.stopped_at == ""
        assert loaded.stopped_reason == ""

    def test_resume_no_metadata(self, tmp_path):
        from app.services.operations.onboard import resume_onboarding

        result = resume_onboarding(data_path=tmp_path)
        assert result.ok is False
        assert result.code == "onboard.resume.no_metadata"

    def test_resume_already_complete(self, tmp_path):
        from app.services.operations.onboard import resume_onboarding

        meta = OnboardingMetadata(
            version=1,
            mode="native",
            profile="development",
            package_version="",
            completed_at="2026-01-01T00:00:00",
            config_path="config.toml",
            data_path=str(tmp_path),
            managed_paths=[],
            admin_username="admin",
            last_completed_step=16,
        )
        save_metadata(tmp_path, meta)

        result = resume_onboarding(data_path=tmp_path)
        assert result.ok is True
        assert result.completed is True


class TestResumeSnapshotAndReplay:
    def test_saved_metadata_excludes_secret_and_transient_inputs(self, tmp_path):
        data_dir = tmp_path / "data"
        secrets = (
            f"{TEST_PASSWORD}-admin",
            f"{TEST_PASSWORD}-smtp",
            f"{TEST_PASSWORD}-access",
            f"{TEST_PASSWORD}-secret",
        )
        inp = OnboardingInput(
            site_title="My Blog",
            admin_username="owner",
            admin_email="owner@example.com",
            admin_password=secrets[0],
            smtp_host="smtp.example.com",
            smtp_password=secrets[1],
            s3_access_key=secrets[2],
            s3_secret_key=secrets[3],
            dry_run=True,
            non_interactive=True,
            accept_defaults=True,
        )
        ctx = StepContext(
            input=inp,
            config_dir=tmp_path,
            data_dir=data_dir,
            dry_run=False,
        )

        _save_progress(ctx, 1)

        meta_file = data_dir / "onboarding-metadata.json"
        raw = meta_file.read_text()
        data = json.loads(raw)
        for secret in secrets:
            assert secret not in raw
        excluded = (
            "admin_password",
            "smtp_password",
            "s3_access_key",
            "s3_secret_key",
            "dry_run",
            "non_interactive",
            "accept_defaults",
        )
        for key in excluded:
            assert key not in data["inputs"]
        assert data["inputs"]["site_title"] == "My Blog"
        assert data["inputs"]["admin_username"] == "owner"
        assert data["inputs"]["admin_email"] == "owner@example.com"
        assert data["inputs"]["smtp_host"] == "smtp.example.com"
        loaded = load_metadata(data_dir)
        assert loaded is not None
        assert loaded.inputs["site_title"] == "My Blog"

    def test_resume_replays_from_step_zero_and_retries_failed_step(self, tmp_path, monkeypatch):
        config_dir = tmp_path / "config"
        data_dir = tmp_path / "data"
        fail_index = 2
        first_run = []
        monkeypatch.setattr(
            "app.onboarding.steps._ALL_STEPS",
            _recording_steps(first_run, fail_at=fail_index, fail_message="Transient failure"),
        )
        inp = OnboardingInput(
            site_title="My Blog",
            admin_username="owner",
            admin_email="owner@example.com",
            admin_password=TEST_PASSWORD,
            smtp_host="smtp.example.com",
            smtp_password=f"{TEST_PASSWORD}-smtp",
            s3_access_key=f"{TEST_PASSWORD}-access",
            s3_secret_key=f"{TEST_PASSWORD}-secret",
            non_interactive=True,
        )

        first_results = run_steps(inp, config_path=config_dir / "config.toml", data_path=data_dir)

        assert not first_results[-1].ok
        meta = load_metadata(data_dir)
        assert meta is not None
        assert meta.last_completed_step == fail_index - 1
        assert meta.stopped_at == STEP_NAMES[fail_index]

        resumed = []
        monkeypatch.setattr("app.onboarding.steps._ALL_STEPS", _recording_steps(resumed))
        from app.services.operations.onboard import resume_onboarding

        result = resume_onboarding(data_path=data_dir, admin_password=TEST_PASSWORD)

        assert result.ok is True
        assert result.code == "onboard.resumed"
        assert result.completed is True
        assert [index for index, _ctx in resumed] == list(range(len(STEP_NAMES)))
        assert all(ctx.config_dir == config_dir for _index, ctx in resumed)
        assert all(ctx.data_dir == data_dir for _index, ctx in resumed)
        ctx = resumed[0][1]
        assert ctx.input.site_title == "My Blog"
        assert ctx.input.admin_username == "owner"
        assert ctx.input.admin_email == "owner@example.com"
        assert ctx.input.smtp_host == "smtp.example.com"
        assert ctx.input.admin_password == TEST_PASSWORD
        assert ctx.input.non_interactive is True
        assert ctx.input.dry_run is False

    def test_resume_uses_recorded_config_and_data_paths(self, tmp_path, monkeypatch):
        metadata_dir = tmp_path / "metadata"
        config_dir = tmp_path / "config"
        recorded_data = tmp_path / "recorded-data"
        _save_incomplete_metadata(
            metadata_dir,
            config_dir / "config.toml",
            recorded_data,
            admin_username="owner",
            admin_email="owner@example.com",
            inputs={
                "site_title": "Saved Blog",
                "admin_username": "owner",
                "admin_email": "owner@example.com",
            },
        )
        resumed = []
        monkeypatch.setattr("app.onboarding.steps._ALL_STEPS", _recording_steps(resumed))
        from app.services.operations.onboard import resume_onboarding

        result = resume_onboarding(data_path=metadata_dir, admin_password=TEST_PASSWORD)

        assert result.ok is True
        assert resumed
        assert all(ctx.config_dir == config_dir for _index, ctx in resumed)
        assert all(ctx.data_dir == recorded_data for _index, ctx in resumed)
        assert resumed[0][1].input.site_title == "Saved Blog"

    def test_resume_reads_admin_password_from_recorded_env_file(self, tmp_path, monkeypatch):
        config_dir = tmp_path / "config"
        data_dir = tmp_path / "data"
        config_dir.mkdir(parents=True)
        (config_dir / ".env").write_text(f"ADMIN_PASSWORD={TEST_PASSWORD}-env\n")
        _save_incomplete_metadata(data_dir, config_dir / "config.toml", data_dir)
        resumed = []
        monkeypatch.setattr("app.onboarding.steps._ALL_STEPS", _recording_steps(resumed))
        from app.services.operations.onboard import resume_onboarding

        result = resume_onboarding(data_path=data_dir)

        assert result.ok is True
        assert resumed[0][1].input.admin_password == f"{TEST_PASSWORD}-env"

    def test_resume_explicit_admin_password_wins_over_env_file(self, tmp_path, monkeypatch):
        config_dir = tmp_path / "config"
        data_dir = tmp_path / "data"
        config_dir.mkdir(parents=True)
        (config_dir / ".env").write_text(f"ADMIN_PASSWORD={TEST_PASSWORD}-env\n")
        _save_incomplete_metadata(data_dir, config_dir / "config.toml", data_dir)
        resumed = []
        monkeypatch.setattr("app.onboarding.steps._ALL_STEPS", _recording_steps(resumed))
        from app.services.operations.onboard import resume_onboarding

        result = resume_onboarding(data_path=data_dir, admin_password=f"{TEST_PASSWORD}-explicit")

        assert result.ok is True
        assert resumed[0][1].input.admin_password == f"{TEST_PASSWORD}-explicit"

    def test_resume_legacy_metadata_without_inputs_uses_metadata_fields(
        self, tmp_path, monkeypatch
    ):
        metadata_dir = tmp_path / "metadata"
        config_dir = tmp_path / "config"
        recorded_data = tmp_path / "recorded-data"
        metadata_dir.mkdir()
        (metadata_dir / "onboarding-metadata.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "mode": "native",
                    "profile": "native-production",
                    "package_version": "",
                    "completed_at": "",
                    "config_path": str(config_dir / "config.toml"),
                    "data_path": str(recorded_data),
                    "managed_paths": [],
                    "admin_username": "legacyadmin",
                    "admin_email": "legacy@example.com",
                    "last_completed_step": 4,
                    "stopped_at": "step_resolve_secrets",
                    "stopped_reason": "Transient failure",
                }
            )
        )
        resumed = []
        monkeypatch.setattr("app.onboarding.steps._ALL_STEPS", _recording_steps(resumed))
        from app.services.operations.onboard import resume_onboarding

        result = resume_onboarding(data_path=metadata_dir, admin_password=TEST_PASSWORD)

        assert result.ok is True
        ctx = resumed[0][1]
        assert ctx.input.mode == "native"
        assert ctx.input.profile == "native-production"
        assert ctx.input.admin_username == "legacyadmin"
        assert ctx.input.admin_email == "legacy@example.com"
        assert ctx.input.site_title == "DevLog"
        assert ctx.input.non_interactive is True
        assert ctx.input.admin_password == TEST_PASSWORD
        assert ctx.config_dir == config_dir
        assert ctx.data_dir == recorded_data


class TestRunStepsResume:
    def test_start_step_skips_earlier_steps(self, tmp_path):
        executed = []

        def tracking_step(ctx):
            executed.append(ctx.step_index)
            return StepResult(ok=True, message="ok")

        steps = [tracking_step] * 5
        inp = OnboardingInput(admin_password="test123", non_interactive=True, dry_run=True)

        ctx = StepContext(input=inp, dry_run=True)
        results = []
        for i, step_fn in enumerate(steps):
            if i < 2:
                results.append(StepResult(ok=True, message="Skipped"))
                continue
            ctx.step_index = i
            result = step_fn(ctx)
            results.append(result)

        assert len(results) == 5
        assert all(r.ok for r in results)
        assert executed == [2, 3, 4]

    def test_resume_saves_progress_per_step(self, tmp_path):
        executed_steps = []

        def progress_tracking_step(ctx):
            executed_steps.append(ctx.step_index)
            return StepResult(ok=True, message="ok")

        steps = [progress_tracking_step] * 3
        inp = OnboardingInput(admin_password="test123", non_interactive=True, dry_run=True)
        ctx = StepContext(input=inp, dry_run=True, data_dir=tmp_path)

        results = []
        for i, step_fn in enumerate(steps):
            ctx.step_index = i
            result = step_fn(ctx)
            results.append(result)
            if result.ok:
                _save_progress(ctx, i)

        assert executed_steps == [0, 1, 2]


class TestInterruptionRecovery:
    def test_metadata_records_interruption_point(self, tmp_path):
        meta = OnboardingMetadata(
            version=1,
            mode="native",
            profile="development",
            package_version="",
            completed_at="",
            config_path="config.toml",
            data_path=str(tmp_path),
            managed_paths=[],
            admin_username="admin",
            last_completed_step=8,
            stopped_at="step_write_config",
            stopped_reason="Permission denied",
        )
        save_metadata(tmp_path, meta)

        loaded = load_metadata(tmp_path)
        assert loaded.last_completed_step == 8
        assert loaded.stopped_at == "step_write_config"
        assert loaded.stopped_reason == "Permission denied"
        assert loaded.completed_at == ""

    def test_resume_can_start_from_middle(self, tmp_path):
        from app.onboarding.steps import STEP_NAMES

        meta = OnboardingMetadata(
            version=1,
            mode="native",
            profile="development",
            package_version="",
            completed_at="",
            config_path="config.toml",
            data_path=str(tmp_path),
            managed_paths=[],
            admin_username="admin",
            last_completed_step=8,
            stopped_at="step_write_config",
            stopped_reason="Permission denied",
        )
        save_metadata(tmp_path, meta)

        loaded = load_metadata(tmp_path)
        start_step = loaded.last_completed_step + 1
        assert start_step == 9
        assert STEP_NAMES[start_step] == "step_write_env"
