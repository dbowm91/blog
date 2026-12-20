# Production Readiness Phase 03 — Backup and Restore Integrity

> **Plan status: COMPLETE — implemented and verified locally.** The outcome is documented in [architecture/services/backup.md](../architecture/services/backup.md) and [architecture/tasks/scheduler.md](../architecture/tasks/scheduler.md); this file is the historical record. Operator runtime checks remain unrun as recorded under Completion. See Historical Plans in [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-19
**Roadmap:** [Production Readiness Fixes](production_readiness_roadmap.md)
**Review items:** PDR-07 (P1), PDR-08 (P1), PDR-09 (P2)
**Scope:** the database/uploads backup format matrix, integrity verification, scheduled encryption policy, admin restore, and the Compose one-shot backup service. Uploads archive streaming and CLI restore-uploads behavior are already covered by existing code; verify them in the shared matrix without expanding the admin restore UI beyond database restore.

## PDR-07 — Verification gives false positives and combined encrypted/compressed backups fail verify/restore/list (P1)

**Evidence.** `create_backup(..., compress=True, encrypt=True)` produces `blog_<timestamp>.db.gz.gpg` and a matching uploads archive. In an isolated temporary-directory check, that file produced:

- `verify_backup_integrity(path)` → `(False, 'Invalid SQLite header')` because it only handles a `.gz` suffix and never decrypts `.gpg` or a combined suffix.
- `app.services.operations.backup.verify_backup(path)` → `ok=True, valid=True` because its fallback path treats any non-SQLite readable file as valid with a warning.
- `verify_backup_set(backups)` → `{'total': 0, 'valid': 0, 'invalid': 0, 'backups': []}` because it only includes names ending in `.db` or `.db.gz`; `.db.gpg` and `.db.gz.gpg` are omitted.

`tests/services/test_operations_backup.py::TestVerifyBackup::test_verify_backup_unreadable` currently asserts that `not a database` is `valid=True`, so the test suite encodes the false positive. The admin backup list in `app/routes/admin/backup.py` also excludes `.db.gz.gpg` (its condition checks `.db`, `.db.gz`, or `.db.gpg`). `validate_backup_filename()` / `BACKUP_FILENAME_RE` do accept the combined suffix, and admin restore checks encryption before compression: it decrypts a `.db.gz.gpg` file to a temp file named `.db` containing gzip bytes, then calls `verify_backup_integrity()` and fails with `Invalid SQLite header`. The `.db.gpg` and `.db.gz` branches do not share one pipeline, and encrypted files are not verified through the operation-level helper.

**Fix specification.**

- Establish one format-aware database backup pipeline in `app/services/backup.py` (used by `app/backup_integrity.py`, `app/services/operations/backup.py`, admin routes, tasks, scheduler, CLI, and `backup.py`). It must detect and handle all four database formats: `.db`, `.db.gz`, `.db.gpg`, and `.db.gz.gpg` (plus uploads archives `.tar`, `.tar.gz`, `.tar.gpg`, `.tar.gz.gpg` through the existing upload verification helpers). Apply transforms in the correct order: decrypt when `.gpg`, then decompress when gzip, into a bounded temporary directory; verify SQLite header, nonempty schema/tables, and `PRAGMA integrity_check`; clean up every temp file on success and failure. Wrong key, truncated gzip, wrong format, empty file, missing file, and non-SQLite content must return an explicit invalid result, never `valid=True` with a warning.
- Make `verify_backup_integrity()` and `verify_backup_set()` delegate to the same pipeline. Include all four database suffixes in `verify_backup_set` (and use one filename regex/helper rather than a second suffix list). Update admin backup list filtering to show `.db.gz.gpg` and keep `validate_backup_filename()` consistent. Update `/admin/backup/verify/<filename>` and `/admin/backup/verify-all` to use the shared verifier; a valid encrypted backup must verify as valid, and an unreadable/corrupt file must verify invalid.
- Replace the manual encrypted/compressed branches in `app/routes/admin/backup.py::restore_backup()` with a shared preparation context/function that returns a verified plain SQLite temp path for any of the four formats. Verify before touching the live database, restore from the prepared path, and clean up on every error path. Do not report success before verification and restore complete. Keep the existing download/delete guards and filename/path traversal checks.
- Update `tests/services/test_operations_backup.py::TestVerifyBackup::test_verify_backup_unreadable` to assert `valid=False` and a failure code/message. Add a matrix test that creates a source SQLite database, runs `create_backup` for plain/gzip/encrypted/compressed+encrypted (with uploads enabled and disabled), verifies the set, restores the database into a scratch target for every format, and confirms the restored schema/data. Add corruption tests per format and CLI/admin route tests for verify, verify-all, and restore of `.db.gz.gpg`.
- Update `architecture/services/backup.md` (and any admin route docs) to describe the one pipeline and the supported format matrix. Do not change the historical `.gpg` extension or switch encryption algorithms.

**Acceptance.**

- [ ] `verify_backup`, `verify_backup_integrity`, and `verify_backup_set` agree on validity for `.db`, `.db.gz`, `.db.gpg`, and `.db.gz.gpg`; non-database/corrupt files never verify as valid.
- [ ] `verify_backup_set` and the admin list include encrypted and combined backups; encrypted backups verify without exposing plaintext persistently.
- [ ] Admin restore and CLI/shared restore both handle all four database formats, verify into a temp path, and leave no temp files on failure.
- [ ] The existing false-positive test is corrected and the full format/corruption matrix passes in focused tests; operator restore into scratch storage is recorded in the PR-12 staging evidence.

## PDR-08 — Scheduled and automatic backups remain plaintext when a backup key is configured (P1)

**Evidence.** `app/services/backup.py::run_daily_backup()` calls `create_backup(db_path, backup_dir, keep=BACKUP_RETENTION_COUNT, uploads_dir=...)` with the default `encrypt=False` and `compress=False`; its docstring records a plain database/uploads set. `app/tasks.py::run_backup_task()` calls `create_backup(db_path, backup_dir, compress=True, keep=7, encrypt=False)`. The source and template Compose `backup` services pass `BACKUP_ENCRYPTION_KEY` in the environment, but their entrypoint is `python3 backup.py --dir /backups`, which omits `--encrypt` and therefore also writes plaintext. This contradicts the Compose comments (`Encryption key for scheduled backups created by app container` / `Encryption key for encrypted database and upload backups`) and leaves operators believing configured keys protect scheduled backups. `create_backup(..., encrypt=True)` already fails closed by discarding a plaintext file if encryption is unavailable or the key is invalid; that behavior must be preserved.

**Fix specification.**

- Put the automatic-backup policy in one helper in `app/services/backup.py`, for example `create_configured_backup(...)` or `resolve_backup_options(...)`: automatic backups compress by default and encrypt whenever `BACKUP_ENCRYPTION_KEY` is configured. When the key is configured but encryption is unavailable or invalid, fail the run and leave no plaintext member, preserving the current fail-closed behavior of `create_backup(encrypt=True)`. When no key is configured, allow the documented plain/compressed behavior and emit/record an operator warning in production; do not silently ignore a configured key.
- Apply the policy to every automatic path: APScheduler `run_daily_backup`, Celery `run_backup_task`, `backup.py` when invoked by the Compose backup service (including default invocation with no flags), and any scheduler/CLI wrapper that currently relies on defaults. Keep explicit CLI flags meaningful; if a no-encrypt override is added, document it clearly and test it.
- Ensure both Compose backup services pass `BACKUP_ENCRYPTION_KEY` and `DEVLOG_DATA_DIR=/data` consistently, and keep the entrypoint one-shot based on the policy (no key means plain allowed; key set means encrypted). Update `architecture/services/backup.md`, `architecture/tasks/scheduler.md`, `DEPLOY.md`, and Compose comments so they state the same policy instead of describing scheduled backups as plain.
- Tests: call each automatic path with a configured key and mocked `is_encryption_available`/valid key, assert the output suffix is `.db.gz.gpg` (and uploads `.tar.gz.gpg`) and no plaintext files remain; test missing key, invalid key, and failure cleanup. Check Compose/backup script tests for the default invocation. Operator check: run scheduler/task/backup service in staging and inspect output names and decrypt/restore.

**Acceptance.**

- [ ] With `BACKUP_ENCRYPTION_KEY` set, every scheduled/automatic backup path produces encrypted database and uploads members and fails closed on key/encryption failure.
- [ ] With no key, the documented plain/compressed policy is clear and a production warning is available; no path silently ignores a configured key.
- [ ] Compose comments, `architecture/services/backup.md`, scheduler docs, and `DEPLOY.md` agree; tests cover all automatic entry points.

## PDR-09 — One-shot Compose backup service is configured to restart forever (P2)

**Evidence.** The source `docker-compose.yml` `backup` service has `restart: unless-stopped` with the one-shot entrypoint `python3 backup.py --dir /backups`. Starting the `backup` profile with `docker compose --profile backup up -d` therefore restarts the container after every successful backup, repeatedly creating backup sets and churning retention/disk until stopped. `templates/docker/compose.yaml` omits the restart policy, so the two Compose contracts diverge.

**Fix specification.**

- Set the source Compose `backup` service to `restart: "no"` (or remove the restart key) and keep the template without a restart policy. Keep both services one-shot and align their environment/mount contract (`DEVLOG_DATA_DIR=/data`, `BACKUP_ENCRYPTION_KEY`, data volume read-write, backups output mount, and required `SECRET_KEY` where the config loader needs it).
- Document the intended scheduling model in `DEPLOY.md` and `architecture/deployment/docker.md`: invoke the backup service once with `docker compose --profile backup run --rm backup` from a host cron/systemd timer, or run the existing in-app scheduler on exactly one container; do not expect `up -d` to schedule a recurring job.
- Add a Compose contract test asserting the source and template backup services are one-shot (no `unless-stopped`/`always` restart) and expose the same backup env names. Operator check: run the service once, confirm exit code 0 and no second container/backup set after waiting; verify retention output.

**Acceptance.**

- [ ] Starting the backup profile once does not restart the container or create repeated backups; both Compose files agree.
- [ ] The documented cron/timer and in-app scheduler options are clear and match the service entrypoint.
- [ ] Contract test covers restart policy and backup env parity; operator run-once check is recorded.

## Tests and verification

- Focused tests: `tests/test_backup.py`, `tests/services/test_operations_backup.py`, `tests/test_tasks.py`, scheduler tests, admin backup route tests, and Compose env contract tests. Run `ruff check` and `mypy` on touched files.
- Operator checks (not run here): create/verify/restore every format into scratch storage, verify automatic encrypted output and fail-closed key handling, verify Compose backup runs once. Extend PR-12 staging evidence; never restore over the working database or uploads during development.
- No Alembic migration is involved. Do not modify `data/devlog.sqlite3`, `data/uploads`, or `config.toml`.

## Completion

**Status:** Complete locally — operator runtime checks remain unrun.

### What changed

- **PDR-07:** Backup handling now uses one format matrix in `app/services/backup.py`: `.db`, `.db.gz`, `.db.gpg`, `.db.gz.gpg` and uploads `.tar`, `.tar.gz`, `.tar.gpg`, `.tar.gz.gpg`. `prepare_database_backup()` decrypts first, decompresses second, validates the SQLite header/schema and `PRAGMA integrity_check`, bounds temporary files and removes them on every exit path; `verify_backup_set()` and the admin backup list recognise all suffixes; `app/backup_integrity.py` delegates to the shared pipeline; the false-positive expectation in `tests/services/test_operations_backup.py` was corrected.
- **PDR-08:** `resolve_backup_options()` and `create_configured_backup()` implement the automatic policy: compress by default and encrypt whenever `BACKUP_ENCRYPTION_KEY` is configured. APScheduler (`run_daily_backup`), Celery (`run_backup_task`) and the Compose `backup.py` service use it. Missing key logs a production warning; invalid key or unavailable encryption fails closed and removes partial sets.
- **PDR-09:** The source `docker-compose.yml` backup service now has `restart: "no"` and matches the template; both keep the same backup environment contract. `architecture/services/backup.md`, `architecture/tasks/scheduler.md`, `architecture/deployment/docker.md` and `DEPLOY.md` describe one-shot execution with `docker compose --profile backup run --rm backup` or the in-app scheduler.

### Verification

- Focused backup, integrity, tasks, operations, admin route and Compose contract tests passed; final `pytest tests/packaging/test_wheel_contents.py` passed **51** tests.
- Final broad non-E2E suite: **6,882 passed, 22 skipped, 7 deselected** in 272.83s; the seven env-sensitive layout/path tests passed separately without `DEVLOG_ENV_FILE` (**126 passed** across the two test files).
- `mypy app/ devlog_cli/`: **Success: no issues found in 204 source files**. `ruff check` and `ruff format --check` passed on touched files; full-repo ruff still has pre-existing findings in unrelated files.
- **Not run locally:** restoring each database/uploads format into scratch storage, automatic encrypted backup creation through staging scheduler/task/Compose entrypoint, and confirming the Compose backup container exits once without restarting. No live backup or container run was executed against working data.
