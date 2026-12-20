# Pre-launch Review Fixes — 2026-12-18 Review

> **Plan status: PHASES 01–02 COMPLETE; PHASE 03 PROPOSED — not started.** PR-01 to PR-08 are implemented and verified; Phase 03 (PR-09–PR-12) remains proposed and operator-run. The Completion section at the end records the evidence. See the Active Plans section of [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-18
**Origin:** second pre-launch review of the running site, measured on a snapshot of working data.
**Scope:** fix the P1, P2 and P3 findings that should be addressed before launch, and add regression coverage. No new features, no transcoding, no migrations, and no changes to the working database or uploads.

## Evidence base

- Snapshot data: /tmp/devlog-review2-data; review server on http://127.0.0.1:5050; the working database hash was unchanged (60f50939…).
- 36 renders across 12 public paths at 1440×900 and 390×844 in light and dark; screenshots and report.json live in /tmp/devlog-review2-shots/.
- Live probes covered the command palette, scroll chrome, project filters, mobile drawer, moderation hold/approve and nested replies, image EXIF stripping and rejection, real WAV/WebM/MP4 playback, ranged audio/video, chunked upload and abort, Markdown allowlists, forced attachments, production headers and production guards.

| Ref | Severity | Finding | Evidence | Phase |
|---|---|---|---|---|
| PR-01 | P1 | Palette post links 404 | Enter on “permission” result went to /permission-boundary-in-the-interface, not /post/… | 01 |
| PR-02 | P2 | Mobile header GitHub icon wraps to a second row | .nav-container 96px tall; GitHub at y=52 at 360/390 | 01 |
| PR-03 | P2 | Chip strip squeezed; touch targets below 44px | 122px viewport for 805px content; fade mask only at ≤640px | 01 |
| PR-04 | P2 | Project spec status clipped | “Experimental” shown as “Experiment:” on /projects/optimizations | 01 |
| PR-05 | P2 | Public light active sort chip contrast | #0B62B8 on #D0DCEB = 4.37:1 at 10.88–12px | 01 |
| PR-06 | P3 | Home and /projects are near-duplicates | Same title, h1 and 35-project list; separate canonicals | 01 |
| PR-07 | P2 | Admin dark muted text fails contrast | #4D5A80 = 2.85:1 on panels, 3.02:1 on page | 02 |
| PR-08 | P3 | Admin and public brand split | Red/burgundy admin and {Admin} wordmark vs blue public shell | 02 |
| PR-09 | P1 for S3 | S3-hosted images blocked by CSP img-src | Production test_client: img-src lacked the S3/media origin | 03 |
| PR-10 | P2 | S3 path throws a raw boto3 import error | Startup logged ModuleNotFoundError: boto3 with STORAGE_BACKEND=s3 | 03 |
| PR-11 | P2 | Source Compose drops CDN/S3/webhook/rate-limit env | Source Compose env list is shorter than the template | 03 |
| PR-12 | P2 | Staging operator checks remain unexecuted | DEPLOY.md pre-launch checklist, including SMTP, Celery, TLS, restore | 03 |

## Phases

| Phase | File | Scope | Status |
|---|---|---|---|
| 01 | [Public UX and theme fixes](prelaunch_review_phase_01_public_ux.md) | PR-01 to PR-06: palette post URLs, mobile header, chip strip, project facts, light-chip contrast, home/projects decision | **Complete** (2026-12-18) — PR-01 to PR-06 implemented and verified; the hybrid home was approved and `/projects` kept as the catalogue |
| 02 | [Admin dark theme and brand decision](prelaunch_review_phase_02_admin_dark_theme.md) | PR-07, PR-08: admin dark readable-text contrast, brand-split decision | **Complete** (2026-12-18) — PR-07 implemented and audited; PR-08 decided: keep the admin/public brand split |
| 03 | [Production hosting and staging](prelaunch_review_phase_03_production_hosting.md) | PR-09 to PR-12: S3 CSP, boto3 dependency, Compose env drift, staging verification | Proposed — not started |

## Order and merge

Run 01 → 02 → 03. Phase 01 owns public CSS and shell JS/templates; Phase 02 owns admin CSS/theme usage; they are disjoint and may be built in parallel, but merge 01 before 02. Phases 01 and 02 have shipped; Phase 03 is the remaining open phase. Phase 03 owns app CSP, storage dependency handling, Compose files and deployment docs; it has no source overlap with 01 or 02 and may be developed in parallel, but merge last. Do not close a phase until its Acceptance criteria have evidence in its own Completion section.

No Alembic migration is required by any phase. Do not modify data/devlog.sqlite3 or data/uploads during development or verification; use a snapshot or scratch copies.

## Single-owner contracts

| Value | Owner |
|---|---|
| Command-palette item URLs | app/services/shell.py — _build_palette; use url_for, never string-built paths |
| Bindery public active-chip colours | app/static/css/bindery.css — .public-shell.bindery-skin .portfolio-chip.is-active and the Bindery palette tokens |
| Mobile header and toolbar layout | app/templates/base.html header markup plus app/static/css/shell.css .public-shell .nav-container, .nav-actions and .shell-toolbar-chips |
| Project facts strip | app/templates/projects/_layout_document.html markup and app/static/css/projects.css .project-sheet-fact dd |
| Admin readable text roles | app/static/css/admin.css (and forms.css/layout.css consumers); themes/Lucid.toml and app/themes/translate.py only if a token itself must change |
| CSP policy | app/__init__.py — the Content-Security-Policy builder; app/storage.py owns media URL origins |
| Compose environment contract | docker-compose.yml, templates/docker/compose.yaml and .env.example, kept in one pass |
| Staging evidence | DEPLOY.md pre-launch checklist and the Phase 03 Completion record |

Do not solve one finding by changing a shared token or component that another phase owns unless the owning phase records the measured effect. Preserve the existing text-role contract: --text-caption and --accent-text are readable roles; --text-muted and --text-dim stay decorative.

## Verification

- Unit/contract tests: tests/test_launch_public_shell.py, tests/test_css_contracts.py, tests/test_frontend_contracts.py, tests/test_project_pages.py, tests/test_security.py, tests/themes/test_text_roles.py, tests/themes/test_text_on_background_contrast.py.
- Browser checks: tests/e2e/test_bindery_skin.py, tests/e2e/test_color_scheme.py, tests/e2e/test_accessibility.py, tests/e2e/test_visual_regression.py, plus the palette and mobile measurements named in each phase.
- Run npm run build; run focused pytest suites; run ruff and mypy on touched files.
- Measure on a snapshot at 360, 390, 414, 768, 900, 1024 and 1440px in both colour schemes. Record computed colours, contrast ratios and element rectangles in the phase Completion section.
- Confirm the working database hash remains 60f50939… after verification.

## Completion

**Status:** Phase 01 and Phase 02 complete (2026-12-18); Phase 03 proposed and not started. PR-01 to PR-08 are implemented and verified; PR-09 to PR-12 remain untouched, and Phase 03 owns CSP, storage, Compose and staging. No migration was needed in either shipped phase. The working database hash is unchanged (`60f50939a9165990c78a3cd3d191507b02a9921b477c4548785eb42ef38ce817`).

**Operator decisions.**

- PR-06: the hybrid/featured home was approved; `/projects` stays as the full catalogue and canonical project list (not a redirect).
- PR-08: the admin/public brand split is kept and documented as intentional; no colour changes were made for it.

**Shipped phases.**

| Phase | Evidence | Outcome |
|---|---|---|
| 01 | [`prelaunch_review_phase_01_public_ux.md`](prelaunch_review_phase_01_public_ux.md) `## Completion` — 864 focused tests passed, 5 new contrast audits, browser measurements at 360–1440px | [`architecture/frontend/overview.md`](../architecture/frontend/overview.md) (hybrid home, narrow shell chrome) |
| 02 | [`prelaunch_review_phase_02_admin_dark_theme.md`](prelaunch_review_phase_02_admin_dark_theme.md) `## Completion` — 149 label instances measured in admin dark, minimum 4.65:1; keep decision recorded | [`architecture/core/themes.md`](../architecture/core/themes.md) (admin identity, readable text roles) |

**Not started.** Phase 03 — PR-09 (S3-hosted images under CSP), PR-10 (raw boto3 import), PR-11 (source Compose env drift) and PR-12 (staging operator checks). These remain operator-run; Docker CLI is absent locally and S3 needs the optional `boto3` dependency.

**What the review left untouched.** The working database and uploads were not modified; all verification ran against `/tmp/devlog-review2-data` with the server on `http://127.0.0.1:5050`.

