# Launch Readiness Phase 02 — Operations, Backup and Download Safety

> **Plan status: HISTORICAL — shipped.** The outcome is documented in [architecture/services/backup.md](../architecture/services/backup.md), [architecture/infrastructure/storage.md](../architecture/infrastructure/storage.md), [architecture/deployment/cli.md](../architecture/deployment/cli.md), and [architecture/deployment/docker.md](../architecture/deployment/docker.md); this file is the historical record.

**Date:** 2026-12-17  
**Roadmap:** [Launch Readiness](launch_readiness_roadmap.md)  
**Review items:** P0 #1, #2, #3, #4, #5, #6; P2 privacy/ops documentation where applicable.

## Workstreams

### LR-02A — Production configuration and compose template

- Add `BASE_URL` (and any missing SMTP `FROM_ADDRESS`/safe variables already supported by config) to `.env.example` with a clear production note; confirm the existing production validation warns/refuses localhost URLs where appropriate.
- Rewrite `templates/docker/compose.yaml` to match the image's `/data` layout and main `docker-compose.yml`: mount the data volume at `/data`, nginx `/data:ro`, pass `BASE_URL`, `DEBUG`, `SMTP_*`, `FROM_ADDRESS`, storage, proxy, and backup settings; align nginx config references and backup service. Do not leave an outdated uploads mount.
- Keep the development `config.toml` as a dev config; production settings are env-driven and documented in `DEPLOY.md`/plan runbook.

### LR-02B — Uploads backup and restore

- Extend the backup service so a backup covers the SQLite database **and** the uploads directory (or configured storage objects) coherently. Use a timestamp-correlated archive naming/retention scheme, support compression/encryption consistently with existing database backups, and keep existing DB backup commands and tests working.
- Provide verify/list/restore support for the uploads archive (restore into a scratch/configured uploads directory, refusing unsafe archive members/paths), and make the compose backup entrypoint actually run the full backup now that the implementation matches its "Database and file backup service" description.
- Add tests for archive creation, retention, encryption/decryption (when key configured), path traversal refusal, and a full scratch restore where uploaded files still resolve.
- Document a restore procedure and offsite-copy expectation; note S3 environments where local uploads archive does not capture the bucket.

### LR-02C — Streaming media downloads

- Stop loading full media files into memory in `app/routes/public/media.py:download_media`. Add a backend streaming/file-handle hook in `app/storage.py` so local storage serves via a file handle (range-capable where supported) and S3 streams chunks without buffering; keep forced `application/octet-stream`, `Content-Disposition: attachment`, `nosniff`, and `no-store` headers, safe filename validation, and support image/video/audio/attachment objects (attachments by regex).
- Add tests covering local download, missing/unsafe paths, allowed categories including audio, headers, and a mocked S3 stream that does not call full `load()`.

### LR-02D — Launch cleanup CLI

- Add a service and CLI command `devlog data cleanup-launch` that is dry-run by default and requires `--apply` to delete:
  - sample posts matching the seed pattern (`Sample Post N: Testing the Blog` / `sample-post-N`), with FTS sync and unused tag cleanup;
  - seeded non-admin users `author1`–`author3` only when they own no content (report skipped if referenced);
  - seeded subscribers matching `subscriberN@example.com`;
  - optionally/clearly-reported test analytics (page views) with a flag or documented default.
- The dry-run must print exactly what would be removed; `--apply` must be transactional/rollback-safe and never touch non-matching records. Do not run `--apply` on the working database as part of implementation.
- Add CLI/service tests covering dry-run, apply, idempotency, and safety for non-matching users/posts/subscribers.

### LR-02E — Staging verification runbook

Document (in the phase completion/architecture docs and `DEPLOY.md` where appropriate) the staging checks that cannot be proven in the checkout: SMTP confirmation/unsubscribe/contact/password reset/pending-comment notification; Redis + Celery worker; `ENABLE_SCHEDULER=true` on exactly one container; backup/restore including uploads; large-file download memory; chunked video/audio playback; S3 behavior; production headers/feeds/robots with the real `BASE_URL`.

## Acceptance criteria

- [ ] `.env.example` documents `BASE_URL` and production env checklist; `templates/docker/compose.yaml` is consistent with `/data` layout and `nginx/conf.d/blog.conf`.
- [ ] Backup creation covers database and uploads with retention/encryption; a scratch restore reproduces both; compose entrypoint runs it.
- [ ] `/media/download/<file>` streams for local and S3 without full-file memory buffering; headers/security preserved; tests pass.
- [ ] `devlog data cleanup-launch` dry-run lists seed rows, `--apply` is safe/idempotent, and tests prove non-matching data is untouched; working DB untouched.
- [ ] Staging runbook is recorded.
- [ ] Focused tests, `ruff`, and `mypy` pass for changed modules.

## Verification

Filled in under `## Completion` after implementation.

## Completion

**Status:** Complete locally — staging checks remain operator-run.

### What changed

- **LR-02A:** `.env.example` documents `BASE_URL`, the production env checklist, and leaves Redis/Celery URLs commented so a copied file does not point containers at localhost (Compose defaults to `redis://redis:6379/0`); `templates/docker/compose.yaml` matches the image's `/data` layout with a read-only nginx data mount, `BASE_URL`, SMTP/`FROM_ADDRESS`, storage, proxy, and backup env passthrough, and the backup service; `DEPLOY.md` carries the staging checklist and image-based Compose commands.
- **LR-02B:** `app/services/backup.py` creates timestamp-correlated database + uploads sets (`blog_<timestamp>[_uploads.tar][.gz][.gpg]`), verifies archives, skips symlinks, pairs retention cleanup, supports compression and encryption, and warns when S3 remote objects are not covered. `verify_uploads_archive`, `list_uploads_archive`, and `restore_uploads_archive` reject unsafe members and perform a staging-directory swap. `devlog backup verify-uploads`, `list-uploads`, and `restore-uploads --apply` wrap them. Admin backup deletion removes the paired uploads archive; `backup.py` archives uploads by default (`--no-uploads` opts out); `DEPLOY.md`, `USAGE.md`, and architecture docs document restore and offsite/S3 expectations.
- **LR-02C:** storage backends gained `open_stream`/`read_header`/`save_path`; `/media/download/<key>` streams local files via `send_file(..., conditional=True)` and S3 in 64 KiB chunks, keeps attachment/octet-stream/nosniff/no-store headers, allows audio, and rejects unknown keys.
- **LR-02D:** `app/services/launch_cleanup.py` and `devlog data cleanup-launch [--apply] [--clear-analytics]` are dry-run by default. Selection matches only sample posts with matching title/slug numbers, unowned `author1`–`author3`, and `subscriberN@example.com`; referenced users are reported and skipped; orphaned tags are re-checked and removed with FTS cleanup; `--apply` is transactional and rollback-safe. The working database was not modified.
- **LR-02E:** the staging runbook in `DEPLOY.md` and architecture docs lists SMTP flows, Redis/Celery and scheduler checks, backup/restore, large-file download memory, chunked playback, S3, and production headers/feeds/robots at the real `BASE_URL`.

### Verification

- Focused and full suites covering `tests/test_launch_config_templates.py`, `tests/test_launch_cleanup.py`, `tests/test_launch_storage_download.py`, `tests/test_services_backup.py`, `tests/test_backup.py`, `tests/services/test_operations_backup.py`, `tests/test_storage_coverage.py`, `tests/test_phase8.py`, and `tests/cli/test_root_cli.py`: full non-e2e suite 6703 passed, 22 skipped in 272.54s.
- `venv/bin/mypy app devlog_cli`: `Success: no issues found in 204 source files`.
- `venv/bin/ruff check` and `ruff format --check` passed on the modified files (pre-existing repo drift noted in Phase 01).
- **Staging checks not run locally** (recorded as operator checks in `DEPLOY.md`): real SMTP delivery for confirmation/unsubscribe, contact, password reset, and pending-comment notification; live Redis + Celery worker; `ENABLE_SCHEDULER=true` on exactly one container; Docker/Granian image build and Compose run; S3 upload/read/stream behavior; large-file download memory measurement; browser range/seek playback through nginx; production headers, feeds, and robots at the real `BASE_URL`.

