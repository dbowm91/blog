# Launch Readiness Roadmap

> **Plan status: HISTORICAL — shipped.** All three phases are implemented and locally verified; outcome documentation is under `architecture/`, while staging checks that need real services remain operator-run. This file is the historical record.

**Date:** 2026-12-17  
**Origin:** pre-launch review at [`review-artifacts/REVIEW.md`](../../review-artifacts/REVIEW.md)  
**Scope:** close the review's P0 and P1 findings that can be implemented in the checkout, plus the P2 items that are concrete defects or required launch guidance. Real SMTP delivery, a live Celery worker, Docker/Granian deployment, S3 storage, and the full browser acceptance pass are staging checks, not locally provable.

## Operator decisions

- **Audio is first-class:** an Audio upload category, signature validation, safe inline `<audio>` authoring/player, media-library and editor-picker support, chunked uploads, and tests.
- **Seed cleanup ships as a command only:** `devlog data cleanup-launch` is dry-run by default and requires `--apply`. The working database (`data/devlog.sqlite3`) is not modified by this work.
- **The checkout's development `config.toml` stays a dev config:** production values are supplied through environment variables and documented; `.env.example` gains `BASE_URL`.

## Phases

| Phase | File | Scope | Status |
|---|---|---|---|
| 01 | [Public, admin and content fixes](launch_readiness_phase_01_public_admin.md) | P1 public shell, admin polish, comments/contact/privacy, mypy | Complete |
| 02 | [Operations, backup and download safety](launch_readiness_phase_02_operations_media_safety.md) | Production URL/docs, uploads backup and restore, streaming downloads, compose template, launch cleanup CLI, staging runbook | Complete |
| 03 | [Audio hosting and media hardening](launch_readiness_phase_03_audio_media_hardening.md) | First-class audio, image decode/pixel/EXIF hardening, upload retry, media docs | Complete |

## Single-owner contracts

| Value | Owner |
|---|---|
| Prose reading measure | `app/static/css/base.css`; the shell removes its `max-width: none` override rather than declaring a second measure |
| Audio classification and signatures | `app/routes/admin/helpers/media.py` — `classify_media`, `_AUDIO_SIGNATURES` |
| Markdown sanitizer allowlist | `app/markdown_config.py` and `app/markdown_renderer.py` |
| Safe media download streaming | `app/storage.py` backend streaming hook and `app/routes/public/media.py` |
| Uploads backup archive | `app/services/backup.py`; CLI/operation wrappers consume it |
| Launch cleanup selection | `app/services/launch_cleanup.py` and `devlog_cli/commands/data.py` |
| Pending comment count (excluding spam) | `app/routes/admin/comments.py` and the admin nav/dashboard consumers |
| Comments form guidance and shared line-break CSS | Phase 01 content workstream |

## Launch sequence after implementation

1. Run local checks: `ruff check .`, `ruff format --check .`, `mypy app devlog_cli`, focused pytest suites, `npm run build`.
2. Deploy to staging with HTTPS, `BASE_URL`, `SECRET_KEY`, `ADMIN_PASSWORD`, `SESSION_COOKIE_SECURE=true`, SMTP, Redis, one Celery worker, `ENABLE_SCHEDULER=true` on exactly one container, and backup retention/offsite copy.
3. Execute the staging acceptance list in Phase 02: email confirmation/unsubscribe, contact notification, password reset, pending-comment notification, uploads backup and scratch restore, large-file download memory, chunked video/audio playback, S3 if used.
4. Run `devlog data cleanup-launch` dry-run, review the list, then `--apply` on the production data set once its contents are confirmed to be seed data.

## Completion

**Status:** Complete — all three phases implemented and locally verified; staging checks remain operator-run.

| Phase | Result |
|---|---|
| 01 | Complete — public shell/reading UX, admin charts/comments/preview, comments/contact/privacy, mypy. |
| 02 | Complete locally — config/compose template, uploads backup/restore, streaming downloads, cleanup CLI, staging runbook. |
| 03 | Complete — first-class audio, image decode/EXIF hardening, variant warning, upload retry. |

### Verification

- `venv/bin/mypy app devlog_cli`: `Success: no issues found in 204 source files`.
- `venv/bin/ruff check app devlog_cli`: `All checks passed!`; focused/modified files pass `ruff check` and `ruff format --check` except the pre-existing drift recorded in Phase 01.
- `npm run build`: succeeded.
- Full non-e2e pytest suite: 6703 passed, 22 skipped in 272.54s. Affected e2e browser suites: 33 passed.
- Browser probes on a snapshot of working data (desktop 1280×900, mobile 390×844) verified reading progress/back-to-top, prose measure, palette search/navigation, project filter persistence, privacy/contact/comment forms, admin dashboard/analytics label layout and overflow, editor preview, mobile drawer subscribe form and touch targets, and audio upload/playback/editor insertion.
- The working database and uploads directory were not modified; cleanup was exercised only through tests and the dry-run-by-default service.

### Staging checks still operator-run

Real SMTP delivery and unsubscribe/contact/password-reset/pending-comment flows; Redis + Celery worker; `ENABLE_SCHEDULER=true` on exactly one container; Docker/Granian build and Compose run; S3 storage/download/playback; backup restore including uploads in a real volume; large-file download memory; production headers/feeds/robots at the real `BASE_URL`. These are listed as a checklist in `DEPLOY.md`.

