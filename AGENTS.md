# Agent Guidelines

Quick reference for AI agents working on this codebase.

For structure and design rationale, start at
[architecture/overview.md](architecture/overview.md) — it is the module map and
the index to every deep dive.

## Project Overview

DevLog is a Flask blog CMS with an admin dashboard, newsletter scheduling, FTS5
search, a Halloy TOML theme system, an appearance layer for fonts and backdrops,
2FA, comments, post series, multi-admin sessions, a standalone operator CLI, and
a managed deployment module.

## Setup Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Set required env vars
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export ADMIN_PASSWORD="your-strong-password"

# Initialize database
export FLASK_APP=run:app
flask db upgrade

# Run tests
ADMIN_PASSWORD=test-password-123 SECRET_KEY=test-secret-key-test-secret-key-1234 python3 -m pytest tests/

# Run a single test file
ADMIN_PASSWORD=test-password-123 SECRET_KEY=test-secret-key-test-secret-key-1234 python3 -m pytest tests/test_models.py -v

# Run linter
ruff check .
ruff format --check .

# Type check — cover BOTH app/ and devlog_cli/
mypy app/ devlog_cli/

# Check dependency manifest consistency
python scripts/check_dependency_manifest_consistency.py

# Release validation (lint + type + tests + build + Docker + Compose config)
./scripts/release_check.sh
```

The full release gate, the known baseline of pre-existing failures, and the
host-specific gotchas are in the `release_validation` skill.

## Agent Override Convention

This codebase uses a **module-level override system** for agent context. Each
module (directory with a specific purpose) may contain an `AGENTS.override.md`
file that provides specialized handling instructions for that module.

When an agent operates within a module, it should:
1. Read the root `AGENTS.md` for general guidance
2. Check for `AGENTS.override.md` in the current module for specialized handling
3. Override files take precedence over root-level guidance when working within that module

### Module Override Files

| Module | Override File | Purpose |
|--------|---------------|---------|
| App Core | `app/AGENTS.override.md` | Flask app, models, extensions, core utilities |
| Routes | `app/routes/AGENTS.override.md` | General routing concerns, API authentication, RSS feeds, error handlers |
| Admin Routes | `app/routes/admin/AGENTS.override.md` | Admin dashboard, post/subscriber/user management |
| Public Routes | `app/routes/public/AGENTS.override.md` | Public page handlers |
| Frontend | `app/static/AGENTS.override.md` | JS/CSS assets, cross-layer contracts, Vite build |
| Templates | `app/templates/AGENTS.override.md` | Jinja2 templates, filters |
| Tests | `tests/AGENTS.override.md` | Testing patterns, fixtures |
| Documentation | `docs/AGENTS.override.md` | Documentation structure |
| Scripts | `scripts/AGENTS.override.md` | Shell scripts, DevOps |
| Services | `app/services/AGENTS.override.md` | Centralized service layer |
| Architecture | `architecture/AGENTS.override.md` | Architecture documentation |
| Plans | `plans/AGENTS.override.md` | Which plans are active, which are historical |
| OpenCode | `.opencode/AGENTS.override.md` | Agent tool configuration, skills |

## Codebase Structure Reference

The full tree is in [architecture/overview.md](architecture/overview.md#directory-structure).
This table lists only the locations that are easy to get wrong.

| Item | Actual Location |
|------|-----------------|
| API routes | `app/routes/api/` — a package: posts, pages, series, tags, subscribers, stats, auth |
| API scope matching | `scope_allows()` in `app/routes/api/auth.py` — exact match, `admin:*` grants all, category wildcards (`posts:*`) |
| API auth header | `X-API-Key` — the same header carries both the legacy `API_KEY` and a scoped `ApiToken` |
| Validators | `app/validators.py` (NOT `app/core/validators.py`) |
| Typed config package | `app/config/` — model, loader, paths, validation, provenance, secrets, profiles, serialization, migration |
| Legacy config globals | `app/config_legacy.py` (NOT `app/config.py`), re-exported via `app/config/__init__.py` |
| Theme system | `app/themes/` — colors, halloy, model, translate, diagnostics, resources, cache, registry, service |
| Bundled themes | `app/themes/bundled/` — 52 packaged `.toml` files |
| Theme source catalogue | `themes/` at the repo root — the authoring source, **not** a runtime override dir |
| Runtime theme overrides | `themes.external_dir` in `config.toml`, or `THEME_EXTERNAL_DIR` |
| Appearance layer | `app/appearance/` — font and backdrop registries, appearance service, SVG sanitiser, uploads |
| Theme settings service | `app/services/theme_settings.py` |
| Shell chrome service | `app/services/shell.py` — the tree navigator, toolbar, properties panel and status bar model |
| Portfolio landing service | `app/services/portfolio.py` — the project-directory landing model, the categories, and the tags the inventory is filtered by |
| Appearance settings service | `app/services/appearance_settings.py` |
| Filesystem layout | `app/filesystem/` — layout, prepare, discovery, migration, verification, lifecycle |
| Onboarding package | `app/onboarding/` — model, state, steps, planner, secrets, metadata, rendering |
| Deployment module | `app/deployment/` — model, systemd, compose, proxy, logrotate, install, drift, lifecycle |
| Operations services | `app/services/operations/` — admin, database, media, transfer, themes, backup, deploy, onboard, doctor, results |
| CLI package | `devlog_cli/` — main, context, output, errors, exit_codes, result, commands/ |
| CLI entry point | `devlog_cli.main:main` — registered as `devlog` in `pyproject.toml [project.scripts]` |
| CLI command groups | `devlog_cli/commands/` — config, admin, db, themes, backup, data, media, onboard, paths, deploy, doctor, lifecycle |
| Flask CLI wrappers | `app/cli.py` — compatibility wrappers over the same services |
| Middleware | `app/middleware/rate_limit.py` |
| Markdown | `app/markdown_renderer.py` — the single producer, exposed as the `markdown_safe` filter |
| Models | `app/models.py` — exactly 25 |
| Backup service | `app/services/backup.py` |
| Tag cache | `app/tag_cache.py` (flask-caching with TTL) |
| DB dialect helpers | `app/db_utils.py` — `get_database_dialect()`, `is_sqlite_database()` |
| Installer | `scripts/install.sh` — one-shot native/Docker installer |
| Dev setup | `scripts/setup-dev.sh` |
| Release gate | `scripts/release_check.sh` |
| Dependency consistency | `scripts/check_dependency_manifest_consistency.py` |
| Checksums / artifact verification | `scripts/generate_checksums.py`, `scripts/check_release_artifacts.py` |

## Security & Privacy Rules

- **Log ID, not Username**: When logging user actions or system events, always use `user.id`. Never log raw User objects or usernames to prevent PII leakage.
- **Credential Protection**: Never log `SECRET_KEY`, `ADMIN_PASSWORD`, or API keys.
- **Route Verification**: Before editing or documenting routes, verify against actual implementation. Routes frequently differ from what documentation or comments claim.

## Code Style

- **Linting**: `ruff check .` and `ruff format --check .`
- **Type checking**: `mypy app/ devlog_cli/`
- **Pinned toolchain**: `ruff>=0.15.2,<0.16`, `mypy>=2.4.0,<2.5`, `pytest>=9.0.2,<10.0` in `requirements-dev.txt`. Ruff's rule selection is declared explicitly in `pyproject.toml` (`select = ["E4", "E7", "E9", "F"]`) so the lint result does not depend on the installed ruff version. Do not widen these bounds without re-running the full gate — a ruff release that changes its defaults otherwise turns the build red on untouched files.
- **SQLAlchemy**: Use SQLAlchemy 2.0 style (`db.session.execute(select(...))` pattern)
- **No comments**: Do not add comments unless explicitly requested
- **Security**: Never commit secrets, keys, or credentials
- **Documentation**: Prefer symbolic references (function names, class names) over line numbers

## Important Notes for Future Agents

### Single-owner rules

These are the seams where a second producer is the defect. Each has one owner.

| Value | Owner |
|---|---|
| Colour | The theme runtime — static CSS consumes tokens only |
| The portfolio's categorical palette | `app/static/css/base.css` (`--cat-*`) — the one deliberate exception to the row above: a category colour is an identity, not a state. `--yellow` and `--purple` are the warning and info *text* foregrounds and read black on a light surface |
| Typeface and backdrop | `app/appearance/service.py` |
| Markdown prose typography | `app/static/css/base.css` (the admin shell does not load `public.css`) |
| The reading measure | `app/static/css/base.css` — `max-width: 34em` on `.prose`, never a pixel width. The shell layout overrides it in `app/static/css/shell.css`; the base rule keeps the measure and the centred margin |
| The shell's type scale | `app/static/css/projects.css` — a project page between the panels is a document: the title is 1.55rem in the title block, the lede 1.02rem and the prose 0.95rem on 1.72 |
| The project page in the shell | `app/templates/projects/_layout_document.html` — the shell renders one layout for every project and ignores `landing_style`. The classic site renders the landing style the project chose |
| The pages in the navigator | `app/services/shell.py` — each published page is a place, listed by name beside Home, Posts and Projects. There is no "Pages" group, and the `/pages` index is not linked from the shell's chrome |
| The navigator's glyphs | `app/services/shell.py` (`ShellNode.icon`) and the `shell_icon` macro in `app/templates/shell/_tree_nav.html` — the model names the glyph, the template holds the path |
| The navigator's filter | `app/templates/shell/_tree_nav.html` and `app/static/js/public/shell.js` — one input, above the projects; it narrows the tree and the table together, and the group that holds it is never hidden while it is in use |
| The project inventory | `app/templates/projects/portfolio.html` and `app/static/css/projects.css` — a table of rows, never a grid of cards |
| The focus areas | `app/services/portfolio.py` (`focus_areas`) and `app/static/css/shell.css` (`.shell-chip.is-filter`) — the categories, drawn once on the shell's toolbar, in the category's colour. The classic layout draws them in the page body as `.portfolio-focus*` in `public.css` |
| The inventory's tags | `app/services/portfolio.py` — the category, the language, then the repository's own topics. Tags are filters, not pages |
| The post placeholder mark | `app/static/css/public.css` — the `.img-placeholder` mask rule; the SVG is never loaded as an image |
| The post list grid | `app/static/css/public.css` — the `.posts-list` grid and its 1024px breakpoint |
| The card's tag row | `app/templates/macros.html` — `post_tag_row` owns the cap; `app/static/css/public.css` owns `.tag-more` |
| The structural voice | The stylesheet that owns the label — `app/static/css/public.css` for `.post-toc-title` and `.share-label`, `app/static/css/layout.css` for `.sidebar-title` |
| The share bar's position | `app/templates/_post_content.html` |
| The "no profile picture" portrait | `app/templates/_default_avatar.html` — one macro, never an initial letter |
| Heading IDs | `app/static/js/shared/heading-slug.js` |
| Heading anchors | `app/static/js/public/anchor-links.js` — a direct child of the heading, never wrapped |
| The shell chrome controls | `app/static/js/public/shell.js` — the navigator filter, the inventory filter, the inventory sort, the panel collapse and the navigator drawer; the preference key is `devlog.shell.*` in `localStorage` |
| The page transition | `app/static/css/base.css` — the cross-document transition, and the content fade where the browser has no View Transition API. The shell's content column travels under `view-transition-name: shell-content`; the chrome around it stays put |
| Markdown rendering | `app/markdown_renderer.py` / the `markdown_safe` filter — one sanitizer for preview/public/feed; uploaded video origins and YouTube-nocookie embed URLs are explicitly validated |
| Post image URL | The `post_image_url` filter — a URL, never re-wrapped with `url_for('static', …)` |
| Uploaded media | The `/static/uploads/` route in `app/routes/public/media.py` — served from `UPLOAD_FOLDER`, not from the installation directory |
| The CSRF header name | `CSRF_HEADER_NAME` in `app/csrf.py`, published as `data-csrf-header` |
| Filesystem paths | `RuntimePaths` in `app/filesystem/layout.py` |
| Operational logic | `app/services/operations/` — never in a CLI handler |
| Route → JS module mapping | `app/static/js/main.js` — path-segment boundary, longest match first |
| The comment captcha | `app/services/captcha.py` — the challenge, the verdict and the replay claim. The widget is the vendored `app/static/js/lib/altcha.min.js`, the challenge route is `GET /captcha/challenge`, and the form field is `altcha` |

`tests/test_css_contracts.py` enforces the CSS halves of these.

### APScheduler multi-container limitation

APScheduler uses FileLock with `timeout=0`, which only works on a single machine. Multiple container replicas will each run their own APScheduler and execute jobs concurrently. **Set `ENABLE_SCHEDULER=true` on exactly ONE container to prevent duplicate jobs.** It is disabled by default so replicas can run without duplicate jobs.

The scheduler handles newsletters, subscriber cleanup, scheduled post publishing, and daily backups. When SMTP_HOST is not configured, only the daily newsletter job is disabled; other jobs continue to run.

See [architecture/tasks/scheduler.md](architecture/tasks/scheduler.md).

### Vite build required for production

`npm run build` must run before production deployment, and `app/static/dist/.vite/manifest.json` must exist. Without it, JS assets resolve to hashed paths that do not exist.

Docker builds handle this automatically via the multi-stage `Dockerfile` — the `frontend-builder` stage runs `npm run build`. This note applies to non-Docker deployments only.

**Restart the Flask server after every build** — `app/vite.py` caches the manifest process-wide.

### Entry point

`run.py` is the development entry point. It wraps the WSGI app with `asgiref.wsgi.WsgiToAsgi` for ASGI compatibility (used by Granian in production). For production, use Granian via Docker Compose rather than `python run.py`.

### Template context and filters

- Context variables are `site_title` and `site_description` (NOT `site_name` or `site_tagline`).
- Filters in `app/filters.py`: `markdown_safe`, `reading_time`, `sanitize_css`, `post_image_url`, `post_image_srcset`, and `post_image_avif_url_stub` (deprecated stub, always returns `None`). There is no `format_date`, `markdown` or `slugify` filter.
- Admin templates (`admin/base.html`) and public templates (`base.html`) are **standalone** root templates. `admin/base.html` does NOT extend `base.html`.

### Critical CSS

`app/static/css/critical.css` provides above-the-fold CSS for fast initial paint. It is loaded in `base.html` with `media="screen"` for immediate loading.

### Docker Compose profiles

All services require explicit profiles. There is no default profile:
- `--profile production`: blog, celery, redis (app on `127.0.0.1:5000`)
- `--profile reverse-proxy`: nginx (optional reverse proxy with TLS)
- `--profile backup`: backup service

### CI workflow

CI configuration is at `.github/workflows/ci.yml`. It includes 11 jobs: `lint-and-type`, `test`, `theme-policy`, `migration-chain`, `theme-package-verification`, `frontend-build`, `security-audit`, `docker-build`, `e2e-tests`, `dependency-consistency`, and `release1-package-smoke`. The E2E job runs the `production` compose profile, whose blog service publishes `127.0.0.1:5000` while nginx sits in the `reverse-proxy` profile, so the suite reaches the application directly. There is no CI compose overlay: Compose merges port lists rather than replacing them, so a second binding of host port 5000 stops the container from starting. The `E2E_BASE_URL` env var controls the test target URL. The suite and the container share one database: `BLOG_DATA_VOLUME` bind-mounts a host directory as the container's `/data` and `E2E_DATABASE_URI` points the suite at the same file, so the browser sees the data the suite seeds. `security-audit` runs `pip-audit -r requirements.txt -S` and fails on any known vulnerability, so a runtime bound must be raised whenever an advisory lands. See [architecture/deployment/cicd.md](architecture/deployment/cicd.md) for the pinned toolchain and the per-job contract.

### Webhook delivery

Two-level dispatch: `deliver_webhook_task` fans out to one `deliver_single_webhook_task` per webhook, so one failing endpoint does not block the others. Retries live at the subtask level.

See [architecture/infrastructure/webhooks.md](architecture/infrastructure/webhooks.md).

### Model count

There are exactly 25 model classes in `app/models.py`: User, Post, Tag, Subscriber, ContactMessage, Page, Project, ProjectDocument, ProjectDocumentAsset, ProjectDocsSnapshot, ProjectRelease, ProjectReleaseAsset, PageView, ShareEvent, AdminSession, SiteSettings, Webhook, WebhookEvent, Series, PostSeries, Comment, CommentRule, PostRevision, AdminAuditLog, ApiToken. `OperationResult` and its subclasses in `app/services/operations/results.py` are plain dataclasses, not SQLAlchemy models.

See [architecture/core/models.md](architecture/core/models.md).

### Filesystem layout

The codebase has a centralized filesystem path system at `app/filesystem/`:

- `app/filesystem/layout.py` — `RuntimePaths` dataclass with `InstallMode` (system, user, docker, development) and `PathProvenance` tracking
- `app/filesystem/prepare.py` — directory creation with permissions and security checks
- `app/filesystem/discovery.py` — legacy layout discovery (read-only)
- `app/filesystem/migration.py` — migration planner and executor; `MigrationPlan` (dry-run) and `execute_migration()` (apply)
- `app/filesystem/verification.py` — post-migration verification
- `app/filesystem/lifecycle.py` — path categories and lifecycle policy

CLI: `devlog paths status`, `devlog paths discover-legacy`, `devlog paths migrate`, `devlog paths check`.

Key rules: all paths are absolute after resolution; explicit overrides always win over env vars and mode defaults; legacy discovery is read-only; migration planning defaults to dry-run; production services must not require write access to source directories.

The application writes only to the directories the typed configuration names. `create_app()` derives the Flask instance path from `paths.runtime_dir`, the upload folder from `paths.uploads_dir` (falling back to `paths.data_dir/uploads`) and the log directory from `paths.log_dir`. The container image sets `DEVLOG_DATA_DIR=/data`, `DEVLOG_LOG_DIR=/var/log/devlog` and `DEVLOG_RUNTIME_DIR=/run/devlog`, because the installation directory itself is read-only for the unprivileged runtime user. Without those variables the application falls back to `instance/`, `app/static/uploads/` and `logs/` inside the source tree, which is correct for a development checkout. See [architecture/deployment/docker.md](architecture/deployment/docker.md) and `tests/test_runtime_directories.py`.

`execute_migration()` returns a `MigrationExecutionResult` tracking `ok`, `completed_steps`, `total_steps`, `errors`, `completed_paths`, and performs a SQLite WAL checkpoint (`PRAGMA wal_checkpoint(TRUNCATE)`) on the source database before executing move/copy steps.

See [architecture/core/filesystem.md](architecture/core/filesystem.md).

### Service extraction

Operational business logic lives in `app/services/operations/`. The standalone `devlog` CLI commands in `devlog_cli/commands/` call these services; Flask commands in `app/cli.py` remain as compatibility wrappers.

Service functions never depend on Click, terminal output or process exit. They return typed `OperationResult` subclasses, require an application context, and use `commit_with_rollback()` for transaction boundaries.

```
CLI handler → CliContext.ensure_app_context() → call service function → render Result
Flask command wrapper → call same service function → render compatibility output
```

See [architecture/services/operations.md](architecture/services/operations.md).

### Typed configuration

`app/config/` replaces the legacy globals in `app/config_legacy.py`:

- `app/config/model.py` — 24 frozen dataclasses (`DevLogConfig` + 23 section classes)
- `app/config/loader.py` — `load_effective_config()` with precedence chain (env vars > config.toml > defaults)
- `app/config/paths.py` — path resolution with source tracking
- `app/config/validation.py` — multi-layer validation (schema, security, filesystem, dependencies, compatibility)
- `app/config/provenance.py` — source tracking for config values
- `app/config/secrets.py` — secret field identification and redaction
- `app/config/profiles.py` — deployment profiles (development, native-production, docker-production, minimal, full)
- `app/config/serialization.py` — TOML/JSON output with redaction
- `app/config/migration.py` — config version migration support

**`app/config/model.py` is the canonical source of truth for all configuration fields and their defaults.** It defines 24 frozen dataclasses — `DevLogConfig` plus 23 section classes — one per `[section]` in `config.toml`. `config.toml.example` mirrors these defaults. When adding or modifying a config field, update the dataclass first — the loader and example file follow from it.

Env var fallback chains, defined in `app/config/loader.py`:

| Setting | Chain |
|---|---|
| Database URI | `SQLALCHEMY_DATABASE_URI` → `DATABASE_URL` → SQLite default |
| Cache Redis | `CACHE_REDIS_URL` → `REDIS_URL` → `redis://localhost:6379/0` |
| Rate limit Redis | `RATELIMIT_STORAGE_URI` → `redis_url` → `redis://localhost:6379/0` |
| Celery broker | `CELERY_BROKER_URL` → `REDIS_URL` → `redis://localhost:6379/0` |

The full env var → config field mapping is in `_ENV_OVERRIDE_MAP`.

`app/config_legacy.py:_env_str(key, default="")` treats an empty string as unset. Use it instead of `os.environ.get()` when empty-string-means-unset is wanted.

See [architecture/core/configuration.md](architecture/core/configuration.md).

### Health and metrics endpoints

`/health` has two modes:
- **Basic** (`/health`): database + scheduler status only. Fast, no auth. Used for Docker healthchecks.
- **Detailed** (`/health?detailed=true`): all checks with details. Requires `HEALTH_CHECK_SECRET` via header (`X-Health-Secret`), Bearer token, or `?secret=`. In production without the secret, returns 403.

`/metrics` is disabled by default (`ENABLE_METRICS=false`). When enabled, production requires `METRICS_SECRET`; without it, returns 403. Startup validation raises `RuntimeError` if `ENABLE_METRICS=true` + production + no `METRICS_SECRET`.

See [architecture/infrastructure/overview.md](architecture/infrastructure/overview.md).

### SESSION_COOKIE_SECURE

Defaults to `"true"` (read in `app/__init__.py`). In production behind HTTPS, keep it `true`. For local HTTP testing at `http://localhost:5000`, set it to `false` or admin login cookies will not persist. Never use `false` in production behind HTTPS.

The startup guard is `if not app.debug and not app.testing`, so `SESSION_COOKIE_SECURE=false` also requires debug mode: the server raises `RuntimeError: SESSION_COOKIE_SECURE must be True in production` at boot otherwise. A plain-HTTP local server therefore needs `DEBUG=true` (which sets `app.config["DEBUG"]` from `cfg.server.debug` before the guard runs) together with `SESSION_COOKIE_SECURE=false`. `DEBUG=true` also enables the Werkzeug debugger, so keep such a server bound to `127.0.0.1`.

### STORAGE_BACKEND

`STORAGE_BACKEND` (default `"local"`) controls media storage. Set to `"s3"` for S3-compatible storage, which requires `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`; optional `S3_REGION`, `S3_ENDPOINT`, `S3_PUBLIC_URL`. If the required vars are missing, it falls back to local storage with a warning.

See [architecture/infrastructure/storage.md](architecture/infrastructure/storage.md).

### config.toml and .env

`config.toml.example` is the committed template; `config.toml` is gitignored. `scripts/setup-dev.sh` copies it if absent. If `config.toml` is missing, `app/config_legacy.py` falls back to `config.toml.example` with a warning.

`.env` files are loaded automatically, so manual `source` commands are unnecessary. `app/config/paths.py` owns the env file: `resolve_env_file_path()` picks it — candidates are the `--env-file` argument, `DEVLOG_ENV_FILE`, the system path, the XDG path, the home path and finally the working-directory `.env` — and `load_env_file_into_environment()` puts it into the process environment. `app/config_legacy.py` and `run.py` both go through that one owner, and a variable already exported in the environment wins over the file.

### Theme system

The project migrated from a 4-preset hardcoded theme system to a Halloy-compatible system with 56 bundled themes. The migration is complete.

- `BlogTheme` is a frozen dataclass with **52 fields: 43 `RGB` + 9 `RGBA`**. `CSS_VARS` has **52 entries**, `ALIASES` has **40 entries**.
- `THEME_PRESETS` and the `SiteSettings.theme_preset` column were removed. The emergency fallback is `EMERGENCY_DEFAULT`.
- `SiteSettings.theme_dark_name` (default `Catppuccin Mocha`), `theme_light_name` (default `Catppuccin Latte`), `theme_default_scheme` (`system`).
- `ThemeService` is per-process, stored on `app.extensions["theme_service"]`. `inject_theme()` in `app/context_processors.py` builds `theme_vars`.
- Cache freshness requires an explicit `invalidate()` / `invalidate(name)` — there is no automatic mtime refresh. Entries carry a `source_fingerprint` computed with `hashlib.sha256()`.
- Accessibility policy is three-tier: `recommended`, `compatible-with-exceptions`, `experimental`. The exception manifest is `app/themes/ACCESSIBILITY_EXCEPTIONS.json` (`schema_version: 2`). CI enforces it via the `theme-policy` job.
- Bundled resources use `importlib.resources`, never a cwd-relative path.

The phased plan is at `plans/halloy_theme_system_roadmap.md`; the schema, token contract and operator guide are in `docs/themes/`.

See [architecture/core/themes.md](architecture/core/themes.md).

### Appearance layer

The theme system owns colour. The appearance layer (`app/appearance/`) owns the typeface and the page backdrop — the questions the theme registry does not answer. It mirrors the theme mechanism exactly: registry → service → `SiteSettings` → admin UI → runtime CSS, so there is one customisation mechanism, not two.

- Ten families ship locally (4 sans, 6 mono), including one Nerd Font (`meslo-nerd-font`) whose `unicode-range` names the powerline and devicons blocks in the Private Use Area. `app/static/css/base.css` declares every `@font-face`.
- Eight backdrops ship in `app/static/img/backdrops/`: `grid` (blueprint grid, the default), `pixel-dither`, `neural-mesh`, `circuit-bloom`, `circuit-tree`, `nexus`, `hex-core`, `quantum-orb`, `lattice` and `signal`.
- The backdrop SVG supplies **shape only** — it is applied through `mask-image`, so its own fill is irrelevant. A mask keeps only the alpha channel, so a dark shape drawn over a light one is opaque and invisible: a bundled graphic is one colour, and any detail is cut by leaving the space empty rather than by drawing a dark fill.
- The tint is deliberately faint, so a bundled graphic needs heavy strokes and large filled forms to read at all.
- Uploaded SVGs are sanitised before storage (`app/appearance/svg.py`).
- Panels are translucent via `color-mix(in srgb, var(--bg-surface) 94%, transparent)` with a plain `var(--bg-surface)` fallback first.
- The page background is three layers: the theme `bg` on the canvas, a gradient mixed from `bg` and `bg-surface` (`body::before`), and the backdrop shape (`body::after`).
- The stored key is the family key — `SiteSettings.font_sans` holds either `inter` or `custom-font-<slug>-<hash>.woff2`, so no second column is needed.
- **A choice whose file is gone falls back.** Both registries check storage before resolving a custom font or backdrop, so a missing file resolves to a bundled family instead of emitting a stack whose first entry never loads.

Settings: `SiteSettings.font_sans`, `font_mono`, `backdrop`. Admin route: `admin.settings_appearance` (`POST /admin/settings/appearance`).

See [architecture/frontend/appearance.md](architecture/frontend/appearance.md).

### Frontend styling ownership

- **Markdown prose lives in `base.css`.** The admin shell does not load `public.css`, and the admin live preview renders `.prose` content, so prose rules in `public.css` are missing in the preview.
- **The heading anchor is a child of the heading**, so the heading is its containing block and the `#` sits in the left gutter, revealed on hover or focus. It is never wrapped in a span — that broke the positioning rule and painted a `#` at the end of every title.
- **The "no profile picture" portrait is one macro**, `app/templates/_default_avatar.html`, used by the account page, the author page, the post footer and the admin profile page.
- **The post page owns the full tag list.** A post card shows at most four tags and counts the rest in a `+N` label; `_post_content.html` renders every tag in the post's footer, so a card never hides the only copy of a tag.
- **The footer belongs to the classic layout.** In the shell layout the chrome is fixed, the columns scroll inside it and the document never scrolls — so there is no footer to arrive at. The status bar is the footer: it carries the newsletter, the feed in its bottom-right corner, and the closing line in its middle. The blog's own columns live in the properties panel on `/posts`.
- **The shell has one sidebar.** The panel on the right carries the tags and the feed, so the page's own tag cloud and feed card are not rendered inside the frame. Rendering them twice is a duplicate of the chrome already on screen.
- **A fact is drawn once.** The categories live on the toolbar, the places and the projects in the navigator, the shortlist in the properties panel, and the projects themselves in the table in the middle. The index page used to carry the counts under the headline and again in the panel, and the categories in the middle of the page and again in the navigator's Tags group — a page that says the same thing in two panels reads as two pages. The status bar does not count the work either: it says the site is online and where you are.
- **An arrival ends.** `.animate-in` fills with `backwards`, not `both`. A lasting fill keeps the animation's last keyframe alive for good, and an animated value outranks a plain one — so a card that lifts on hover never lifts again. `backwards` still holds the first keyframe through the delay, which is what makes a staggered arrival work.
- **An arrival is seen from the first frame.** The arrival's first keyframe does not set `opacity: 0`. An element at zero opacity is not painted at all, so the browser has no candidate for the page's largest content until the fade is nearly over: the home page's headline was reported as its largest contentful paint half a second after it had already arrived. The first frame is the one that counts.
- **The arrival is declared in the sheet that paints the first frame.** `.animate-in` lives in `critical.css`, which the browser waits for, not in `base.css`, which every page loads deferred. A reader on a slow connection was shown the finished page and then the sheet arrived and the page jumped back to the first keyframe and arrived a second time. An arrival that arrives twice is not an arrival.
- **Every panel arrives, on every page.** The arrival is the shell's, not the template's: the navigator's entries come in one after another, the properties panel's blocks come in in the order they are read, and the page's own block arrives with them. A template that marks nothing leaves the page silent, and the navigator and the properties panel are marked by no template at all — the navigator never moved, and the properties panel moved only on the home page. A block belongs to one panel and arrives once: a section that arrived and a card that arrived inside it would be two arrivals laid over one another.
- **A preload names the file the stylesheet names.** The bundled fonts are declared in `base.css` with a plain relative path, and a preload that names a different path is a different resource to the browser — the font is fetched twice, and the copy the preload fetched is never the one that is painted. `FontFamily.preload_url` names the path `base.css` names; `app/vite.py` has `vite_static_path()` for an unhashed path.
- **A public page carries no parser it does not use.** The markdown renderer lives on the server: the editor's preview posts to `/admin/preview-markdown` and is answered there. No template loads `marked.min.js`.
- **The modules are grouped by who asks for them.** `import.meta.glob` gives every module a chunk of its own, so a public page was asking for eighteen of them. `vite.config.js` groups them — the public site's modules together, and the ones a public page shares with the admin — so a public page asks for five files. A new module that is not in a group gets a chunk of its own, which is fine; a module that is in the wrong group is fetched by pages that do not want it.
- **gzip reaches the static files.** Every static file is served as a stream, and gzip cannot stream a file whose length is not yet known, so flask-compress leaves it out of the streaming algorithms by default. `app/__init__.py` puts it back: a client offering only gzip was handed the whole stylesheet uncompressed.
- **A message is kept before it is notified.** The contact form stores a message and only then sends the email about it. A mail server that is down must not swallow a message a reader took the trouble to write; the table is the inbox, and the administrator reads it at `/admin/contact` whether or not the notification went out.
- **A section with nothing in it is not rendered.** The properties panel's "Latest from the blog" and "Browse by tag" headings are conditional on their lists, not on the settings alone — a heading over an empty list reads as a broken panel.
- **The maturity vocabulary is four words.** `stable`, `beta`, `alpha`, `experimental` — declared once in `app/services/portfolio.py` and validated by `app/services/projects.py`. A template reads the status through the `project_status` and `project_status_color` filters, never by naming a colour of its own.
- **An archived project is not listed.** It is absent from the portfolio table, the navigator's tree and the counts. Its own address still answers. `list_published_projects()` is the one filter that enforces this.
- **The focus areas are the toolbar's chips.** They are filters, and a filter belongs beside the section it narrows. The toolbar carries no chip for an individual project — the navigator already lists them all.
- **The shortlist is a flag, not a list.** `Project.featured` says a project is in it; the list is read from the projects and capped at four. An administrator sets it from the **Feature** button on the project page, which only an administrator is shown.
- **The contact page is the one public page that does something.** It has a template of its own (`contact.html`) because it carries a form that has to work. Its lead is the page's Markdown body, so the author writes it in the admin panel; the form and the details around it belong to `app/services/contact.py`.
- **The navigation highlights; it does not underline.** The global `a:hover { text-decoration: underline }` rule is for prose. The shell's links — bar, tree, chips, buttons, properties panel, status bar — are exempt, and the exemption is scoped to `.public-shell` because `a:where(...):hover` computes to specificity (0,1,1).
- **The chrome is glass, and the glass is tokens.** The shell's panes — top bar, toolbar, navigator, properties panel, status bar — are `var(--glass-surface)` with `var(--glass-blur)` behind them, and the ground runs the whole width of the window under them. A pane that names its own colour is a pane that ignores the theme, and a pane that hard-codes one is a pane the light scheme cannot reach.
- **The ground is one gradient, held in one token.** `base.css` declares `--ground` and the shell builds its washes on top of it. A second copy of the page's gradient in a second stylesheet is two owners of one thing. `critical.css` mirrors the shell's chrome — including the glass tokens — because the chrome is the first paint, and a pane that changes colour when the deferred sheet lands is a pane that jumps.
- **A component's styles live in a sheet every user of it loads.** The toast is built by `app/static/js/shared/toast.js` on every page, so its styles live in `base.css`, which every page loads. They used to live in `admin.css`, which the public pages do not load: a flash on a public page arrived as an unstyled block with a full-viewport icon. A shared component in a sheet only half the site loads is a component that only half the site can see.
- **The status bar is a row of the frame.** It is a flex item of the shell's column, so the document ends where the bar begins and nothing slides underneath it. The reference gives its status bar a row of its own. `critical.css` copies the rule, and it out-ranks `shell.css` on specificity — a change made only in `shell.css` is a change that does not happen.
- **Readable text takes the caption role.** The shell's chrome is glass, and the dim role does not clear the AA floor against it — the status bar's own text measured 3.6:1. An icon beside a label is decoration and keeps the dim role.
- **The site is one pairing.** IBM Plex Sans with IBM Plex Mono: the same superfamily, so the mono that labels the chrome and the sans that carries the document read as one system rather than as two sites side by side. The pairing is stored in `site_settings` and is site-wide.
- **A band takes the whole column.** The project document's lede and body are no longer capped at 46rem while the title block runs to 832px. A band that stops short of the column edge reads as a mistake.
- **The corners are cut.** The site holds the reference's scale — `--radius-sm` 3px, `--radius` 4px, `--radius-lg` 6px — and nothing is allowed above it. A rounded corner on a rectangle of chrome reads as soft where the rest of the frame reads as machined.
- **Nothing is marked by a coloured left edge.** A left border that is the only thing carrying a colour is the way a callout says "look at me", and a page that says it everywhere says it nowhere. The neutral seam down a panel's edge is not a mark. A spine drawn with a pseudo-element is a left border all the same. Where a card must show which group it belongs to, the mark goes beside the thing it belongs to.
- **The contact page's details live in the properties panel.** The shell frames the page with a navigator down the left and a panel down the right, and the panel is what the details are for. The column carries the lead and the form and nothing else — a column that carried its own second column would be a third frame, and the details would be said twice. The classic chrome has no panel, so the details sit under the form there; either way the markup is one partial and the facts are said once. The panel is not always on the page — it is gone below 1180px and the reader can collapse it — so the column carries a second copy that the stylesheet swaps in exactly when the panel is not showing.
- **The closing line belongs to the site.** It is centred in the status bar by three tracks, and it names the site rather than the framework that serves it.
- **A window that does not scroll has no bottom to reach.** The shell is one viewport tall and the columns scroll inside it, so the unit is the whole argument: `100vh` counts the space the browser's own bars take, which puts the status bar below the fold on a phone with no way to scroll to it. The shell is sized in `dvh`, and `critical.css` says so too, because it paints the first frame.
- **A mouse does not care how small a thing is.** The chrome was drawn for a mouse — 26px icon buttons, 12px marks, 19px links. Below 900px the controls that are meant to be touched grow to a size a finger can find, and the smallest type in the chrome grows with them. The house measures a target at 44px; `base.css` holds `.btn` and `.theme-toggle` to it and the shell chrome now does too. A tag chip is a name and not a control: it is 26px on the desktop, and it grows back to the house target where the pointer is coarse — the target belongs to the pointer, not to the width of the window. The mobile rules live at the **end** of `shell.css`: a rule written earlier in the sheet is overridden by the same selector later on.
- **A field under 16px makes a phone zoom the page.** iOS Safari zooms the moment a field smaller than 16px is focused. Every text input on the public site keeps that floor.
- **A button that opens nothing is worse than no button.** Below 1180px the properties panel is not drawn, so `#shell-toggle-right` goes with it — it changed a class that had no effect at that width, and on a phone it pushed the topbar onto a second row.
- **The article runs to the edges of its column in the shell.** The window already has two side panels and the article does not take a third share. The column's own gutter is 32px — at 22px the words sat close enough to the glass to read as part of it — and the article's margin inside the tile is that same gutter, so the projects, the pages and the posts all keep one distance from the panels. The classic layout is untouched — there the column is the page, and the reading measure still holds.
- `main.js` must not import a stylesheet — Flask links them so dev and production share one cascade order.
- **A skin is a sheet, not a theme.** The shell offers fifteen skins: `glass` (the default), `pixel` (hard edges, opaque panes, block shadows, sprite icons, stepped motion), `pixel-horizon` (the same pixel chrome plus an illustrated twilight backdrop), `lucid` (the cybrcore design system — one monospaced face, cut corners, hairline frames, a lit ground), `aurora` (a deep indigo ground lit by three washes, glass panes, soft corners and three voices — Inter for the interface, Space Grotesk for the display type, JetBrains Mono for the code), `ember` (warm copper and brass on a deep espresso ground, matte plates, straight-edged drafting marks and three voices — IBM Plex Sans for the interface, Spline Sans Mono for the display type, JetBrains Mono for the code) and `cobalt` (azure and cobalt blue on a midnight-navy ground, tinted translucent laminate panes, a fine blueprint grid ruled under the whole window and three voices — Atkinson Hyperlegible for the interface, Cascadia Code for the display type, Fira Code for the code) and `basalt` (machine green on a carbon-black ground under a woven twill, smoked graphite panes that grey the carbon behind them, one machine-stencil voice in IBM Plex Mono and marks drawn as machine parts taken apart into solid straight-edged pieces) and `meridian` (a deep petrol ground with one warm wash of gold in the corner and cold water everywhere else, glass panes with a warm seam along their top edge, and marks drawn twice over — a faint fill of their own colour under a firm outline — in three voices: IBM Plex Sans for the interface, Cascadia Code for the display type, JetBrains Mono for the code) and `glacier` (a pane of blue ice — an abyss-blue ground under three cold washes, glass panes that carry the light, a cold seam along their top edge, and marks drawn twice — once hard and once as the echo of themselves — in three voices: Space Grotesk for the interface, Cascadia Code for the display type, Fira Code for the code) and `cardinal` (a piece of red hardware — a blackened oxblood ground under one hot wash of cardinal red, glass panes with a hot seam along their top edge, and marks drawn twice in the same place — a sleeve with the bright filament inside it — in three voices: IBM Plex Sans for the interface, Spline Sans Mono for the display type, Fira Code for the code) and `verdant` (a greenhouse at night — a deep pine ground under one living wash of green, glass panes with a green seam along their top edge, and marks drawn as a single trace on a board that ends in a pad — in three voices: Space Grotesk for the interface, Spline Sans Mono for the display type, JetBrains Mono for the code) and `citron` (a two-colour letterpress — a warm ink-black ground under a wash of citron and a second ink of vermilion, the chrome printed as an opaque card rather than a pane of glass, and every mark printed twice by two plates that do not line up — in three voices: IBM Plex Sans for the interface, Meslo for the display type, JetBrains Mono for the code) and `tidemark` (a survey sheet over deep water — a tide-water teal ground ruled with a chart grid, bone paper for the light scheme, matte panels, a tide line painted along the lower edge of the top bar, and every mark cut at the waterline so that one shape prints in two inks — in three voices: Atkinson Hyperlegible for the interface, Space Grotesk for the display type, IBM Plex Mono for the code) and `bindery` (a bound working book — a near-black morocco ground blind-tooled with a grey lattice, cool laid paper for the light scheme, opaque boards with a headband of silver and azure that runs out to nothing along the lower edge of the top bar, and every mark cut by a tide line so that one drawing is printed twice, the half below the line in the lead ink — in three voices: IBM Plex Sans for the interface, IBM Plex Mono for the display type, Cascadia Code for the code). A theme is a palette and cannot change the chrome's shape, so each skin is a sheet of its own, chosen by `SiteSettings.site_skin` in the admin beside the site layout. Glass remains the default.
- **A preview is worn, not saved.** The skin picker carries a selector for any of the fifteen skins and a preview toggle. The toggle mints a signed, expiring link; opening the link wears the skin for that session alone, the saved `site_skin` is left exactly as it is, and the status bar carries a chip that says a preview is on and offers the way out of it. `app/services/skin_preview.py` owns the signature and the session state, `app/routes/public/skin_preview.py` owns the public side, and the classic layout is never dressed by a preview because the skin dresses the shell.
- **A skin in a deferred sheet is a skin the reader watches change.** Every public sheet except `critical.css` is loaded deferred. The active skin sheets use `media="screen"` and follow `shell.css`; Pixel Horizon's additional sheet follows `pixel.css`, so its backdrop is in force at first paint too.
- **A skin is scoped to what it dresses.** Every rule in `pixel.css` is scoped under `.public-shell.pixel-skin`; every rule in `pixel-horizon.css` is scoped under `.public-shell.pixel-skin.pixel-horizon-skin`; Lucid's sheet is scoped under `.public-shell.lucid-skin`, Aurora's under `.public-shell.aurora-skin`, Ember's under `.public-shell.ember-skin`, Cobalt's under `.public-shell.cobalt-skin`, Basalt's under `.public-shell.basalt-skin`, Meridian's under `.public-shell.meridian-skin`, Glacier's under `.public-shell.glacier-skin`, Cardinal's under `.public-shell.cardinal-skin` and Verdant's under `.public-shell.verdant-skin`, Citron's under
`.public-shell.citron-skin`, Tidemark's under `.public-shell.tidemark-skin` and Bindery's under `.public-shell.bindery-skin`. The classic layout is the blog's own chrome and is not the skin's business; a sheet-level scope would be one forgotten brace away from reaching it.
- **A skin that draws its own mark does not also wear the house's.** The house paints a small square in front of every filter chip on the shell's toolbar, which is how a skin that carries no glyph of its own says which category a chip stands for. Aurora, Ember, Cobalt, Basalt, Meridian, Glacier, Cardinal, Verdant, Citron
and Tidemark and Bindery draw the category's own glyph in front of the label instead, so each of their sheets switches that square off — a bullet beside an icon says the same thing twice, and the row reads as noise. Pixel Horizon and Lucid already did. Glass and the plain Pixel skin have no glyph and keep the square, which is their only mark.
- **The skin does not own the prose.** The prose's typography belongs to `base.css` alone, so that the admin's live preview and the published page are set the same way. The skin dresses the display type — the headline, the post's title, the section headings, the brand, the panel's heading — and not the running text. The skin's faces are declared in the skin's sheet, so a reader who does not wear the skin never fetches them.
- **The pixels are whole.** The skin's glyphs are drawn by hand on a sixteen-by-sixteen grid with integer coordinates and `shape-rendering="crispEdges"`, and they are shown at sixteen pixels and at no other size: a sprite scaled to a size that is not a whole multiple of its grid lands its edges between pixels. The sprite is inline rather than a file, because the navigator draws forty-one glyphs on one page. The GitHub mark and the RSS mark are brand marks and keep their own shapes.
- **A skin may bring its own palette and its own ground.** Lucid publishes its colours; Aurora paints a ground of its own — three washes of light over a deep indigo — Ember paints a warmer one — a copper glow over a deep espresso, with no picture behind the chrome either — and Cobalt rules its navy like a drafting table, with a fine blueprint grid under the whole window — and Meridian washes one warm gold over a deep petrol ground — and Glacier lays three cold washes over an abyss-blue ground — and Cardinal lays one hot wash of cardinal red over a blackened oxblood ground — and Verdant lays one living green over a deep pine ground — and Citron lays a
wash of citron over a warm ink-black ground — and Tidemark rules a
tide-water teal ground with a chart grid and lays bone paper over the same
water on the light scheme — and Bindery tool a near-black morocco ground with
a blind-tooled lattice ruled in a slight grey and lay cool laid paper over the
same cover on the light scheme — and each carries both of its
schemes in the sheet, so a skin is a complete design system rather than a recolouring of the active theme. A gradient in a skin is a mark, a button and a rule; it is never a fill behind a paragraph of text.
- **Every `var(--x)` a stylesheet references must be emitted by the theme runtime or defined in a stylesheet.** `tests/test_css_contracts.py` enforces this.

See `app/static/AGENTS.override.md` for the full cross-layer contract list.

### Onboarding and the installation contract

`devlog onboard` provides first-run and reconfiguration onboarding: 17 ordered steps in `app/onboarding/steps.py` — detect, resolve mode/paths, collect inputs, build config, resolve secrets, plan changes, validate, write config/env, create dirs, run migrations, create admin, verify assets, readiness check, write metadata, render completion.

The installer/onboarding boundary is strict:

- `scripts/install.sh` installs verified code artifacts and creates only minimal release/bundle scaffolding (symlink, launcher). It must not create configuration, database state, or secrets.
- `devlog onboard` creates and validates configuration, secrets, state directories, database schema, administrator state, and installation metadata.
- `RuntimePaths` is the sole authority for runtime path resolution. Neither the installer nor onboarding derives paths independently.
- The installer must not maintain a parallel configuration schema, secret generator, profile system, or database migration implementation.

Scope and mode: `--scope system` resolves to system-level paths via `RuntimePaths.for_mode(InstallMode.SYSTEM)`; `--scope user` to user-level paths; Docker mode ignores `--scope`. **When `--scope` is omitted, `step_resolve_paths()` falls back to `InstallMode.DEVELOPMENT`** — it does not detect the scope from the current installation.

Key rules: secrets never appear in JSON output or logs; config writes are atomic (temp + rename); existing files are backed up before overwrite; non-interactive mode never prompts.

**Dry-run skips the file writes, but `step_resolve_paths()` still creates the config and data directories.** The env file is rewritten from a fixed key set, so a re-run drops any hand-added `.env` key — onboarding is re-runnable but not idempotent in the strict sense.

Metadata is written as `onboarding-metadata.json` in the data directory.

See [architecture/core/onboarding.md](architecture/core/onboarding.md).

### Deployment commands

- `devlog deploy render --mode <mode> --target <target>` — renders deployment files (systemd, compose, caddy, nginx, logrotate)
- `devlog deploy install --mode <mode>` — installs deployment files atomically
- `devlog deploy check --mode <mode>` — checks for deployment drift
- `devlog start|stop|restart|status|logs` — lifecycle commands (backend-aware)

Backend detection: system mode uses systemd, user mode uses systemd user units, docker mode uses compose, development mode reports foreground guidance.

See [architecture/deployment/managed-deployment.md](architecture/deployment/managed-deployment.md).

### Thread-safe storage singleton

`app/storage.py:get_storage()` uses a double-checked locking pattern with `threading.Lock()` for thread-safe singleton initialization.

### E2E test isolation

`tests/e2e/conftest.py` defines its own session-scoped `app` fixture with a separate database (`blog_e2e`). Running `pytest tests/e2e/` alone works. The `app_server` fixture uses readiness polling for server startup. Browser-level tests belong under `tests/e2e/` — a live server thread on the session-scoped application shares its database with the migration tests and corrupts their DDL. `E2E_DATABASE_URI` points the fixture at a database owned by another process (CI shares one with the container); without it the suite keeps its own `blog_e2e` database and never touches the developer's.

### Session IP binding

`SESSION_IP_BINDING` is enforced via the `admin_required` decorator in `app/routes/admin/__init__.py`, not in the global `before_request_handler`. When IP mismatch is detected and mode is `enforce`, the admin session is invalidated and the user is redirected to login. When mode is `warn`, a warning is logged but the session continues.

### Silent FTS initialization

`app/__init__.py` catches `OperationalError` during FTS init silently. The user is never informed if search will not work.

### LOGIN_FAILURE_DELAY

`app/routes/admin/auth.py` has `time.sleep(LOGIN_FAILURE_DELAY)` after invalid credentials. A minimum of 0.1s is enforced in `app/config_legacy.py`.

### CSRF applies to all POSTs except the API blueprint

CSRF validation is enforced globally for all POST requests in `app/__init__.py`, except API endpoints. The `should_skip_csrf()` predicate in `app/csrf.py` exempts requests where `request.blueprint == "api"`. API-key authenticated requests are protected by token secrecy, HTTPS, scopes, rate limits, and audit logging instead of browser CSRF tokens. Browser form POSTs (admin, public, subscribe, comments, logout) all require valid CSRF tokens.

### SiteSettings.get_instance() flush side effect

`SiteSettings.get_instance()` does `db.session.flush()` when creating a new instance. If called within a session that has other uncommitted changes, those changes are flushed (but not committed) as a side effect. Use `db.session.merge()` or `SELECT FOR UPDATE` to avoid this.

### Test conventions

All tests use `os.environ["ADMIN_PASSWORD"]` to stay in sync with the environment variable; it must be set when running tests.

`clean_analytics_cache` and `ensure_buffer_disabled` are defined in `tests/shared_fixtures.py` and imported into all conftest files via `from tests.shared_fixtures import *`. The `api_client` fixture in `tests/conftest.py` is functionally identical to `authenticated_client`.

`tests/benchmarks/conftest.py` configures `task_always_eager=True` for benchmark tests.

`Post.published` and `Page.published` have `nullable=False`. `User.failed_login_count` has `nullable=False`.

### Line number references in documentation

Line number references in architecture documentation drift over time. Prefer symbolic references (function names, class names) over exact line numbers when possible. When line numbers are required, verify against the current codebase before publishing.

### Maintainer context

For detailed implementation history, deprecated features, actual route corrections, test interference notes, encryption module details, and other maintainer context, see:

> [docs/internals/agent-maintainer-notes.md](docs/internals/agent-maintainer-notes.md)

## Known Defects

Verified against the source on 2026-10-29. Every defect listed at that time
was repaired in the passes below; each has a "Notes and Gotchas" entry in the
relevant architecture document.

### Fixed in the quality pass (2026-12-20)

| Defect | Fix |
|---|---|
| `shift_lightness()` computed `q` identically in both branches of the `lightness < 0.5` test, so dark colours took the light-colour path (`#161b22` +0.06 → `#002459`, not `#222a35`) | `app/themes/colors.py` computes `q = lightness * (1 + s)` below the midpoint and `lightness + s - lightness * s` above it |
| Create/update/delete handlers exposed internal exception text via `flash(f"Error …: {str(e)}")` | `app/routes/admin/series.py` routes every failure through `_rollback_series_write()`, which rolls the transaction back, logs the exception and returns the fixed `_SLUG_CONFLICT_MESSAGE` / `_DATABASE_ERROR_MESSAGE` constants |
| `--quiet` and `--no-color` were stored on `CliContext` but never read | `devlog_cli/output.py` resolves quiet through `_resolve_quiet()`, and `devlog_cli/main.py` applies `no_color` to the Click context |
| `db.migration_head` passed whenever the Alembic state could be read, so a database with pending migrations reported PASS and its remediation was unreachable | The check fails when `pending_count` is greater than zero and reports the pending count |
| `_apply_safe_fixes()` returned its outcomes and `run_doctor()` discarded them, so `devlog doctor --fix-safe` never reported which fixes ran or whether they succeeded | `DoctorResult.applied_fixes` carries the outcomes, `to_dict()` emits them, and the CLI prints them instead of recomputing the plan |
| `run_doctor(dry_run=True)` was unreachable from the command line | `devlog doctor --fix-safe --dry-run` previews the plan without applying anything |
| The generated Compose stack had no `internal` network and so diverged from `templates/docker/compose.yaml` | `app/deployment/compose.py` declares the `internal` bridge network, attaches `blog`, `celery`, `redis` and `nginx`, and `validate_compose()` requires both the declaration and the attachments |
| `app/services/operations/__init__.py` imported the eight `deploy` names twice, so `__all__` listed each of them twice | The duplicate import block was removed; `__all__` now holds 34 distinct names |

### Fixed in the deployment-audit pass (2026-10-28)

These were listed above and are now repaired; the notes are kept here so the
history is not lost.

| Defect | Fix |
|---|---|
| **The backup tests shared one directory, so `test_download_backup` failed at random.** `tests/services/test_operations_backup.py` wrote `blog_verify_<uuid>.db` into the session's backup directory; `tests/test_phase8.py` downloaded the first entry of an *unsorted* listing, and the route refuses a name that is not `blog_<timestamp>.db`. On an unmodified checkout the test failed 10 runs out of 10 when the two modules shared a session | The services fixture writes into `tmp_path`; `test_download_backup` selects a name the route's own `validate_backup_filename()` accepts |
| **`test_backup_retention_policy` never created a backup.** It passed `app.instance_path/blog.db` to `create_backup()`, which is not where the application keeps its database, so every call returned `None` and the assertion counted whatever other tests had left in the shared directory — it failed on CI with `assert 4 <= 3` and passed locally by luck | The test resolves the live database through `resolve_database_file()`, backs up into `tmp_path`, and asserts that exactly the retention limit survives and that the oldest one is the file removed |
| The scheduled backup looked for `instance/blog.db` instead of the configured database | `resolve_database_file()` / `resolve_backup_dir()` in `app/services/backup.py`; `app/tasks.py`, `app/services/operations/backup.py` and `backup.py` all use them |
| `_build_context()` read `current_app.config["DEVLOG_CONFIG"]`, which the app factory never set — the whole `devlog deploy` group raised `KeyError` | `create_app()` sets `app.config["DEVLOG_CONFIG"]` |
| `deploy render` defaulted `--target` to `["all"]` but the service dispatched only on concrete names, rendering zero files | `_resolve_targets()` expands `all` to the five concrete targets |
| `deploy render --output DIR` created the directory and wrote nothing — the service emitted `filename`, the CLI read `path` | The CLI reads `filename`/`target` and writes `{target}-{basename}` |
| `config explain` raised `TypeError` for fields without an environment variable | The command tolerates a missing `env_var` |
| The `[storage]` section in `config.toml` was inert — `app/storage.py` read env vars only | `_storage_settings()` prefers the typed configuration |
| Environment variables did not override `config.toml` section fields (`APP_TITLE`, `BASE_URL`, `SMTP_HOST`, …) | `_build_section()` prefers the section-prefixed key and coerces the value to the field type |
| `config_to_toml()` dropped ten sections, so onboarding's config file carried no database URI | The serialiser writes every section of the model |
| The installed systemd units pointed at `/opt/devlog/current` even for a user-scope install, and `RuntimePaths` resolved the system release to `/etc/devlog/releases/current` | The release dir is `/opt/devlog/current` (overridable with `DEVLOG_RELEASE_DIR`); the units derive their paths from `ctx.paths.release_dir` |
| The installer extracted the Docker bundle one directory too deep and the release never published that bundle | `tar --strip-components=1`; `release.yml` builds and publishes `docker-bundle-<version>.tar.gz` |
| The Docker image excluded `migrations/` and nothing applied the schema | `.dockerignore` keeps `migrations`; the container CMD runs `flask db upgrade` before granian |
| The admin backup endpoints and the backup services used different directories, and the restore path fell back to `instance/blog.db` | The admin routes resolve the database and the backup directory through the same helpers as the services |
| The systemd unit's `WorkingDirectory` was the data directory, so `run:asgi_app` could not be imported | The unit runs from the release directory, and the ASGI application is exposed as `app.asgi:asgi_app` inside the package |
| The user-scope units ran `devlog serve`, `devlog worker` and `devlog scheduler`, none of which existed; the system unit ran `flask scheduler-start`, which was not registered | The three commands exist, and `flask scheduler-start` starts the scheduler in the foreground |
| `devlog deploy install` wrote every file into one directory, so the systemd unit never reached `/etc/systemd/system` | Each target has its own default directory; `--base-dir` still overrides it |
| The logrotate `postrotate` hook called `invoke-rc.d devlog`, a SysV unit that is never produced | It reloads `devlog-web` |
| `/health` reported `backup_freshness` from the legacy `instance/backups` directory, so a healthy install always looked like it had no backups | The check resolves the directory through `resolve_backup_dir()` |
| `/health?detailed=true` reported the database path as `//Users/…/data/devlog.sqlite3` — the URI prefix was replaced without accounting for the absolute-path slash | The detail uses `resolve_database_file()` |
| The hard-coded-path guard's `instance_backups` pattern matched nothing once the backup path was fixed, failing its own effectiveness check | The patterns are consolidated into `instance_data_path` and `hardcoded_data_filename`, which still match the remaining allowlisted fallbacks |
| The release wheel shipped stale `migrations/**/__pycache__/*.pyc` bytecode, and the sdist check flagged the committed `config.toml.example` template as a secret | `MANIFEST.in` excludes bytecode and cache directories, `pyproject.toml` adds `exclude-package-data`, and the packaging test allows the template by name |
| The rendered systemd units ran as `devlog`, but nothing created that account — and no document said to | Creating a system account is the operator's step: it is documented in `DEPLOY.md` and `docs/installation.md`, onboarding warns when it is missing, and `devlog doctor --check fs.service_account` reports it |
| `/var/log/devlog` was never created and `/run/devlog` is a tmpfs, so the unit's own `ExecStartPre` directory checks failed | Onboarding creates the log and runtime directories and hands them to the service account; the units declare `RuntimeDirectory=devlog` so systemd recreates the runtime path on every start |
| `DEPLOY.md` told non-Docker operators to run `npm ci && npm run build`, but a release wheel already contains the built assets | The build step is documented as a source-checkout step only; a release install needs no Node.js |
| `tests/config/test_legacy_import_boundary.py` scanned the whole repository root, so a nested worktree copy of the project failed the test | The scan is scoped to this project's source and skips VCS, cache and worktree directories |

### Fixed in the E2E-gate pass (2026-10-29)

The browser suite browses the container the E2E job starts. Getting it to
run at all exposed four defects that no other gate covered.

| Defect | Fix |
|---|---|
| **The suite browsed a container that had none of its data.** The job set `E2E_BASE_URL` to the container, but `tests/e2e/conftest.py` seeded its own database in a temporary directory, so the container answered every request without the data the suite had just written and the browser tests waited for selectors that were never rendered | `BLOG_DATA_VOLUME` bind-mounts a host directory as the container's `/data` and `E2E_DATABASE_URI` points the suite at the same file. The administrator is updated instead of inserted when the shared database already holds one |
| **Uploaded media was not served outside nginx.** The storage backend publishes uploads as `/static/uploads/<name>`, but Flask's own static route answered that prefix from the installation directory, so a deployment that keeps its uploads elsewhere — every container deployment, where the upload folder is `/data/uploads` — answered every image with a 404. Only nginx papered over it by aliasing the same prefix onto the volume | The application serves the configured upload folder under the same prefix (`app/routes/public/media.py`) |
| **The storage backend resolved its directory from the ambient application context.** Built outside one — a background task, or the first call in a process — it fell back to `app/static/uploads` in the source tree, so an upload landed outside the deployment's data directory | The app factory binds the backend to the application's configuration when it creates the application (`init_storage()`) |
| **A theme change stayed invisible in the other workers for five minutes.** The theme and appearance contexts are derived from the `SiteSettings` row and cached per process for `_SETTINGS_CACHE_TTL` (300 s), so a change saved by one worker only reached that worker | The app factory drops both caches at the start of every request, so a change reaches every worker with the next request |
| **The theme catalogue could raise an `AssertionError` while it was rebuilt.** `list_themes()` read `self._catalog` twice and asserted on the second read; a thread that invalidated the catalogue in between turned that into an exception, which is what the concurrency tests in `tests/themes/test_reliability.py` hit depending on the machine's load | The catalogue is snapshotted into a local variable, and a catalogue invalidated during the rebuild yields an empty list |


## Architecture Cross-Reference

`architecture/overview.md` is the index. Each row links the deep dive that
covers it.

| Topic | Document |
|-------|----------|
| **Birds-eye module map (start here)** | [architecture/overview.md](architecture/overview.md) |
| App factory, configuration | [architecture/core/app-factory.md](architecture/core/app-factory.md), [architecture/core/configuration.md](architecture/core/configuration.md) |
| Data models (25 models) | [architecture/core/models.md](architecture/core/models.md) |
| Filesystem layout, install modes | [architecture/core/filesystem.md](architecture/core/filesystem.md) |
| Onboarding (first-run setup) | [architecture/core/onboarding.md](architecture/core/onboarding.md) |
| Theme system (Halloy) | [architecture/core/themes.md](architecture/core/themes.md) |
| Routes (admin, public, API, RSS) | [architecture/routes/admin-routes.md](architecture/routes/admin-routes.md), [architecture/routes/public-routes.md](architecture/routes/public-routes.md), [architecture/routes/api-routes.md](architecture/routes/api-routes.md), [architecture/routes/rss-feeds.md](architecture/routes/rss-feeds.md) |
| Services (overview) | [architecture/services/overview.md](architecture/services/overview.md) |
| Services (individual) | [architecture/services/backup.md](architecture/services/backup.md), [architecture/services/encryption.md](architecture/services/encryption.md), [architecture/services/search.md](architecture/services/search.md), [architecture/services/serialization.md](architecture/services/serialization.md), [architecture/services/slug.md](architecture/services/slug.md), [architecture/services/tag.md](architecture/services/tag.md), [architecture/services/tag_cache.md](architecture/services/tag_cache.md) |
| Operations services | [architecture/services/operations.md](architecture/services/operations.md) |
| Doctor diagnostics | [architecture/services/doctor.md](architecture/services/doctor.md) |
| Celery tasks, APScheduler | [architecture/tasks/celery-tasks.md](architecture/tasks/celery-tasks.md), [architecture/tasks/scheduler.md](architecture/tasks/scheduler.md) |
| Infrastructure (overview) | [architecture/infrastructure/overview.md](architecture/infrastructure/overview.md) |
| Infrastructure (individual) | [architecture/infrastructure/search.md](architecture/infrastructure/search.md), [architecture/infrastructure/email.md](architecture/infrastructure/email.md), [architecture/infrastructure/storage.md](architecture/infrastructure/storage.md), [architecture/infrastructure/webhooks.md](architecture/infrastructure/webhooks.md) |
| Frontend (overview) | [architecture/frontend/overview.md](architecture/frontend/overview.md) |
| Frontend (individual) | [architecture/frontend/templates.md](architecture/frontend/templates.md), [architecture/frontend/static-assets.md](architecture/frontend/static-assets.md), [architecture/frontend/appearance.md](architecture/frontend/appearance.md) |
| Testing (pytest, E2E, benchmarks) | [architecture/testing/test-suite.md](architecture/testing/test-suite.md) |
| Security (2FA, CSRF, rate limiting) | [architecture/deployment/security.md](architecture/deployment/security.md) |
| Operator CLI (`devlog`) | [architecture/deployment/cli.md](architecture/deployment/cli.md) |
| Managed deployment (systemd, proxy, drift) | [architecture/deployment/managed-deployment.md](architecture/deployment/managed-deployment.md) |
| Deployment (Docker, CI/CD) | [architecture/deployment/deployment.md](architecture/deployment/deployment.md), [architecture/deployment/docker.md](architecture/deployment/docker.md), [architecture/deployment/cicd.md](architecture/deployment/cicd.md) |
| Theme authoring (schema, tokens, operator guide) | [docs/themes/supported-schema.md](docs/themes/supported-schema.md), [docs/themes/blog-theme-contract.md](docs/themes/blog-theme-contract.md), [docs/themes/operator-guide.md](docs/themes/operator-guide.md) |

## Skills

Load a specialized skill using the `skill` tool with the skill name. The
canonical files live in `.skills/`; `.opencode/skills/<name>/SKILL.md` is a
symlink to them.

| Skill | Description | Triggers |
|-------|-------------|----------|
| `blog_cms` | The codebase map, hard rules, gotchas and known defects | Flask app, SQLAlchemy, CSRF, newsletter, APScheduler, FTS5, REST API, 2FA, comments, themes, appearance layer, `devlog` CLI, config.toml, onboarding, filesystem paths, systemd, compose, nginx |
| `release_validation` | The pre-release gate and how to diagnose a failing stage | release, tag, version bump, release check, lint, mypy, pytest, vite build, docker build, compose config |
| `e2e_testing` | Browser-level testing with Playwright | E2E tests, playwright, pytest-playwright, UI testing |
| `architecture_review` | Architecture documentation review workflow | architecture, review, documentation, verify, cross-reference |

When adding a skill, create `.skills/<skill_name>/skill.md` and add the matching
symlink `.opencode/skills/<skill_name>/SKILL.md` → `../../../.skills/<skill_name>/skill.md`.

## Plans

Plan status lives in [plans/AGENTS.override.md](plans/AGENTS.override.md). It
declares which series are active and which are historical, and points at the
architecture document that now holds each outcome. Read it before planning new
work — do not derive a plan from a phase file in isolation.

Three series still have work outstanding:

- **Site Identity, Authorship and Layout** — phase 06 (comment layout) is not
  started. CSS and template work only; it needs no migration.
- **Media Library and Inline Authoring** — phases 01–02 (categorized uploads, safe downloads, Markdown video/embed rendering and CSP) are implemented; phase 03 (editor Media/Attachment pickers and insertion UX) is not started.
- **Config/CLI Release 4** — the backup phase is partially implemented (create,
  verify, inspect and encryption shipped; the manifest, listing, restore
  planner and prune commands did not), and the update/uninstall phase has not
  started at all. There is no `devlog update` and no `devlog uninstall`.
- **Project Pages, Documentation and Distribution** — phases 01–02 are
  implemented, phases 03–05 are partially implemented and phase 06 ships the
  DevLog-native manifest only. Binary mirrors and any eggpack/eggup support
  are deferred by operator decision. The open gates are recorded per phase in
  `plans/`.

