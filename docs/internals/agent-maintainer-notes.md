# Agent Maintainer Notes

Historical implementation caveats, known gotchas, and maintainer context for AI agents. This is a living record of things that aren't obvious from the code alone.

## Table of Contents

- [High-Risk Files](#high-risk-files)
- [Test Interference](#test-interference)
- [Implemented Features](#implemented-features)
- [Future-Agent Reminders](#future-agent-reminders)
- [Deprecated Implementations](#deprecated-implementations)
- [Actual Routes vs. Assumed](#actual-routes)
- [Context Processors](#context-processors)
- [Template Filters](#template-filters)
- [Encryption Modules](#encryption-modules)
- [S3 Storage Gotchas](#s3-storage-gotchas)
- [Task Names](#task-names)
- [Test Structure](#test-structure)
- [Misc Implementation Notes](#misc-implementation-notes)
- [Verifying Frontend Visual Defects](#verifying-frontend-visual-defects)
- [Second Frontend Review Pass (2026-10-23)](#second-frontend-review-pass-2026-10-23)
- [Code Block Line Numbers (2026-10-23)](#code-block-line-numbers-2026-10-23)
- [Admin Theme Preview Placement (2026-10-24)](#admin-theme-preview-placement-2026-10-24)
- [Site Identity, Authorship and Page Navigation (2026-10-24)](#site-identity-authorship-and-page-navigation-2026-10-24)
- [Editor Layout, Markdown Toolbar and Footer Subscribe (2026-10-24)](#editor-layout-markdown-toolbar-and-footer-subscribe-2026-10-24)
- [Themed SVG Art (2026-10-27)](#themed-svg-art-2026-10-27)
- [Index Layout and Article Furniture (2026-10-27)](#index-layout-and-article-furniture-2026-10-27)
- [See Also](#see-also)

---

## High-Risk Files

These files have been flagged for exception handling issues (all now fixed):

| File | Issue | Status |
|------|-------|--------|
| `app/routes/public/meta.py` | Previously broad exception | FIXED |
| `app/email.py` | SMTP exception too broad | FIXED |
| `app/backup_integrity.py` | Previously broad exception | FIXED |
| `app/webhooks.py` | Silent failure with `pass` | FIXED |
| `app/tasks.py` | Email task retry logic | FIXED |
| `app/page_view_buffer.py` | Previously broad exception | FIXED |

---

## Test Interference

### Page View Buffer

- The page view buffer (`app/page_view_buffer.py`) can cause test interference when running full suite
- Buffer is started during `create_app()` if `PAGE_VIEW_BUFFER_SIZE > 0`
- In tests: disable via `app.config.PAGE_VIEW_BUFFER_SIZE = 0` and call `shutdown_page_view_buffer()`
- The `ensure_buffer_disabled` fixture is in `tests/shared_fixtures.py`

### Test Database Session Issues

- `db.session.refresh()` fails if object isn't in current session
- Fix: Re-query object from database instead of using `refresh()`

### The Backup Tests Shared One Directory

**Fixed on 2026-10-29.** `tests/test_phase8.py::TestBackupRestore::test_download_backup`
downloaded `backups[0]` — the first entry of an **unsorted** `os.listdir()` of
the session's backup directory. The admin route validates the name against
`BACKUP_FILENAME_RE` (`^blog_\d{8}_\d{6}\.db(\.gz)?(\.gpg)?$`) and answers
400 for anything else.

`tests/services/test_operations_backup.py::TestVerifyBackup::test_verify_backup_valid`
wrote `blog_verify_<uuid>.db` into that same directory — its `backup_dir`
fixture was `resolve_backup_dir(app)`, not a tmp path. That name starts with
`blog_`, so the other test's filter kept it, and it does not match the
regex, so the download was refused.

The two tests therefore passed or failed depending on the directory's listing
order, which depends on the random uuid. Measured on 2026-10-27: with
`tests/services/test_operations_backup.py` running earlier in the same
session, `test_download_backup` failed **10 runs out of 10** on an unmodified
checkout. It fails intermittently in a full-suite run, and the failure set of
a full-suite run is not reproducible run to run.

Nothing about the backup code was wrong — `app/routes/admin/backup.py` and
`app/services/backup.py` behave correctly. The defect was in the tests: one
wrote an invalidly named file into a shared directory, and the other assumed
the first entry of an unsorted listing is downloadable. The services fixture
now writes into `tmp_path`, and `test_download_backup` selects a name the
route's own `validate_backup_filename()` accepts.

A second test in the same area was broken in a way that only CI exposed.
`tests/test_backup.py::test_backup_retention_policy` passed
`app.instance_path/blog.db` to `create_backup()`, but that is not where the
application keeps its database, so every call logged *"Database not found"*
and returned `None`. No backup was ever created, no retention ran, and the
assertion counted whatever other tests had left in the shared directory — on
CI it failed with `assert 4 <= 3`, while locally it passed by luck. The test
now resolves the live database through `resolve_database_file()`, backs up
into `tmp_path`, and asserts that exactly the retention limit survives and
that the oldest file is the one removed.

### The Test Suite Used to Overwrite the Developer's `.env`

Fixed on 2026-10-24. Running `pytest tests/` replaced the repository root's
`.env` with the onboarding test's own secrets, leaving the developer with
`ADMIN_PASSWORD=SecurePass1!` and a rewritten `SECRET_KEY`. It happened 28
times before it was caught, and every stale copy was left behind as
`.env.backup.<timestamp>`.

Three causes, three fixes:

- `tests/onboarding/test_e2e_onboarding.py` replaced the path-resolution step
  with a stub that set `ctx.config_dir` and `ctx.data_dir` but left
  `ctx.env_file` at its default of `Path(".env")` - the repository root. The
  stub now sets `ctx.env_file = ctx.config_dir / ".env"`, so the test writes
  into its own tmp directory.
- `app/onboarding/steps.py::step_resolve_paths` overwrote `ctx.config_dir`,
  `ctx.data_dir` and `ctx.env_file` with the install-mode paths, discarding
  whatever the caller had passed to `run_steps`. That is how
  `tests/onboarding/test_failure_and_resume.py` ended up writing
  `failed = true` over the repository's `config.toml`. `StepContext` now
  carries a `paths_explicit` flag, set by `run_steps` when the caller gives
  paths, and `step_resolve_paths` leaves those paths alone. Both production
  callers of `run_steps` pass no paths, so the install-mode resolution is
  unchanged for them.
- `app/onboarding/state.py::_find_database` appended the working-directory
  candidates (`data/devlog.sqlite3`, `blog.db`, ...) to the list even when
  `data_path` was given explicitly, so detection reported the developer's own
  working copy as the installation being detected. An explicit `data_path` is
  now authoritative, matching what `_find_config` already did.
  `detect_installation` also takes an `env_path` argument so the env file can
  be scoped the same way.

A fourth bug came out of the same investigation: the admin check in
`detect_installation` queried a table called `user`, but the table is
`users`, so the query always raised, `admin_exists` was always false, and
`devlog onboard detect` reported every installation as `partial`. It now
reports `complete` for an installation that is complete.

**If the `.env` looks wrong after running the tests, restore it from
`.env.backup.*` - and note that the backup is the *pre-test* copy.**

### The Test Suite Used to Empty the Uploads Folder

Fixed on 2026-12-07. The session fixture `cleanup_uploads` in
`tests/conftest.py` emptied `app/static/uploads/` after every test session.
That folder holds the site's own media as well as the files a test writes
into it, so a run of the suite took the published posts' cover art with it and
the posts fell back to the placeholder drawing. The fixture now notes what
was in the folder when the session started and removes only what it did not
find.

A test that writes into the real uploads folder still cleans up after
itself. A session that empties the folder destroys the site's media, and
the cover art of a published post is not test output.

---

## Implemented Features

### Halloy Theme Parser (Phase 02)

Phase 02 of the Halloy theme migration is complete. The `app/themes/` package provides a typed TOML parser (`app/themes/halloy.py`) and color primitives (`app/themes/colors.py`). All 50 catalog themes parse successfully. The parser uses Python stdlib `tomllib` with zero Flask/SQLAlchemy/templates/registry coupling. Errors carry `.source` and `.field_path` attributes for structured context. No raw color string reaches CSS without validation — all colors pass through `from_hex` → RGBA. See `plans/halloy_theme_system_roadmap.md` for the full migration plan.

### 2FA Implementation

- TOTP secrets are encrypted at rest using AES-256-GCM (`app/services/encryption.py`)
- `User.totp_secret` is now a property that decrypts on access
- Backup codes are SHA-256 hashed and single-use (8 codes generated, not 10)
- Routes: `/admin/2fa/setup`, `/admin/2fa/verify`, `/admin/2fa/backup-codes`, `/admin/2fa/disable`

### Rate Limiting

- Flask-Limiter is integrated with `key_func=get_client_ip`.
- Rate limits are module-level constants: public routes use `PUBLIC_READ_LIMIT`
  from `app/middleware/rate_limit.py`, while API modules such as
  `app/routes/api/posts.py` define `DEFAULT_LIMIT` and `WRITE_LIMIT`.
- `/static/` is exempt from the limiter through a request filter registered in
  `app/__init__.py`.
- Flask-Limiter reports a limit in its normalised form (`1200 per 1 minute`),
  not the string written on the decorator. Assert on the normalised form.

### Session IP Binding

- `SESSION_IP_BINDING` config in `app/config_legacy.py` (default: `"warn"`)
- `"warn"`: logs warning on IP change during session
- `"enforce"`: invalidates session and requires re-login (implemented in `app/routes/admin/__init__.py`)

### Search Abstraction

- `SearchProvider` abstract class in `app/services/search/__init__.py`
- `SQLiteSearchProvider` wraps existing FTS5 functionality
- `PostgreSQLSearchProvider` is a stub for future implementation (falls back to SQLite silently)
- `get_search_provider()` factory function selects provider by `SEARCH_PROVIDER` config

### Frontend

- Vite configured for code splitting with `manualChunks`
- `post_image_avif_url_stub` filter is DEPRECATED - always returns None (no conditional AVIF check)
- A dev server started with `--no-reload` **caches its templates**: editing a
  Jinja template and reloading the browser serves the old markup, and the page
  looks as though the change never happened. Restart the server after editing
  a template, not just after a build
- A class name in `projects.css` may already be taken by another part of the
  document. `.project-feature` is a feature tile, not the administrator's
  *Feature* button; a form wearing that name is drawn as a tile
- `animation-fill-mode: both` **kills a hover transform**. An animated value
  outranks a plain one, so a lasting fill keeps the animation's last keyframe
  — `translateY(0)` — alive for good, and a card that lifts on hover never
  lifts again. `.animate-in` fills with `backwards`, which still holds the
  first keyframe through the delay (that is what makes a staggered arrival
  work) and lets go the moment the animation is over
- A `<tr>` that is transformed **drags its border out of line** while the
  animation runs. The portfolio's rows fade through their own
  `portfolio-row-in` keyframe for that reason; only the cards lift

### Brotli

- Nginx configuration includes commented Brotli settings
- Requires custom nginx image with `--with-http_brotli_module`

### The Contact Form

- The contact page is the page with the slug `contact`, and it is the only
  public page with a template of its own: `render_page()` in
  `app/routes/public/pages.py` dispatches it to `contact.html` instead of
  `page.html`.
- A submission is **stored before it is notified**. The order is the point: a
  mail server that is down must not swallow a message a reader took the
  trouble to write. `notify_contact_message()` returns `False` on failure and
  the route still tells the reader the message arrived, because it did.
- `app/services/contact.py` owns the form's rules — the topics, the field
  limits, the author's own details — so the template draws them and the
  service owns them.
- The `human` checkbox is the only spam control. A checkbox is not proof, but
  it stops the naive.
- `scripts/dev_check_contact.py` sends a real message to check the form, so it
  deletes that message again afterwards. A check script must not leave its
  test letters in the inbox it is checking.

### The Glass and the Ground

- The shell's chrome is a pane of glass: `background: var(--glass-surface)`
  with `backdrop-filter: var(--glass-blur)`. The tokens are static and live
  in `base.css`; `critical.css` mirrors them, because the shell's chrome is
  the first paint and a pane that changes colour when the deferred sheet
  arrives is a pane that jumps.
- **A `backdrop-filter` element does not blur what is beside it.** The
  backdrop is what is painted *underneath* the element. The blur is doing
  real work only where something overlaps the pane — the status bar over the
  scrolling columns, the navigator drawer over the page. Over the smooth
  ground it is nearly invisible, and it is the translucency that carries the
  effect.
- **`critical.css` out-ranks the sheet it copies.** The first-paint sheet
  declares `.public-shell .shell-tree` and friends at a specificity the
  later sheet's bare `.shell-tree` cannot beat. A change to a pane's
  background that is only made in `shell.css` is a change that does not
  happen. When Chrome is asked which rule won, it names `critical.css`.
- The ground is `--ground` plus the shell's two washes, and the ground is
  the **whole width of the window**. The document column wears
  `background: transparent` so the ground runs under the text.
- The shell switches the **theme's backdrop layer off**
  (`.public-shell::after { display: none }`). The blueprint grid is the
  classic layout's backdrop; the shell's ground replaces it. It was hidden
  here before by an opaque column, and a bare column lets it through.
- The **toast is shared**: `app/static/js/shared/toast.js` draws one on every
  page, so its styles live in `base.css`. When they lived in `admin.css` a
  flash on a public page arrived as an unstyled block with a full-viewport
  icon, because an SVG with a viewBox and no width fills whatever box it is
  given.

### Measuring the Glass

- The chrome is a pane of glass, so its contrast is **composited**, not the
  contrast of a colour against a swatch. The right way to measure it is to
  hide the glyphs (`element.style.color = 'transparent'`), screenshot the
  region, take the median pixel as the background, and compare it with the
  element's own colour. Compositing the ancestor chain by hand is close
  enough to catch a failure, but it cannot see the gradient behind the pane.
- The dim role does not clear the AA floor on glass. The status bar's own
  text measured **3.6:1** on the glass and **3.6:1** in the light scheme —
  it is the one line that is always on screen. Readable text takes the
  caption role; an icon beside a label keeps the dim role.
- The pane's fill is 58% of the surface over the ground. The ground is the
  only thing behind it, so the pane's contrast depends on where in the
  gradient it sits — which is why the *role* of the text matters more than
  the fill.

### The Narrow Bar

- Seven categories never fit on a narrow toolbar, so the strip scrolls, and
  the strip fades at its right edge at ≤640px. The fade is safe to apply
  unconditionally at that width because the strip always overflows there —
  a fade on a strip that fits would dim the last chip for no reason.
- The shell's column has no horizontal overflow at 390, 430, 768 or 1024.
  The only elements that cross the edge are the skip link (off-screen on
  purpose) and the toolbar chips (inside a scroller).

### Seeding the Portfolio

- `scripts/dev_seed_projects.py` reads the dataset from
  `portfoliooriginal.zip` and adds `EXTRA_PROJECTS` — the repositories that
  have appeared since the dataset was taken. `eggstack/eggpass` is one of
  them.
- The prose in an `EXTRA_PROJECTS` entry is written from that repository's
  README and **checked** by `scripts/dev_verify_projects.py`. The check
  compares every content word of the summary with the README three ways: the
  word as it stands; the word's stem, because a summary says "reads" where the
  README says "read" and says "reproducible" where the README says
  "reproducibly"; and the repository's own language metadata, because a
  README need not name the language its crates are written in. A word the
  README does not support fails the check; either the wording changes or the
  word goes into `ALLOWED_PARAPHRASE` with a reason.
- The stem and near-match rules are deliberately narrow: a stem is only
  accepted when it leaves at least three letters, and a near match needs five
  shared letters and most of the shorter word. Without those bounds the check
  would accept "reads" because the README says "readme".
- The facts — stars, language, licence, topics, archived — are read live from
  the GitHub API and cached under `data/github-cache/`. The unauthenticated
  API allows 60 requests an hour, so a run that spends the limit reads what
  it can from the cache.

---

## Future-Agent Reminders

### Backup Implementations

There are two separate backup implementations:

- `app/services/backup.py:create_backup()` - Used by Celery task, supports AES-256-GCM encryption with PBKDF2/compression, uses `blog_*.db` naming
- `app/scheduler.py:run_daily_backup()` - Used by APScheduler, no encryption/compression, uses `blog_*.db` naming

Both now use `blog_*.db` naming, so `cleanup_old_backups()` correctly cleans both.

### Backup Encryption

Backup encryption uses AES-256-GCM with PBKDF2-HMAC-SHA256 key derivation (600,000 iterations) via `app/backup_encryption.py`, NOT GPG. Webhook encryption uses `app/webhook_encryption.py` with a direct 32-byte key (not PBKDF2).

`InvalidTag` is imported from `cryptography.exceptions`, not from `cryptography.hazmat.primitives.exceptions` — the latter module does not exist in any cryptography release this project supports. The import sits inside a `try: ... except ImportError:` block that sets `CRYPTOGRAPHY_AVAILABLE = False`, so a wrong import path disables backup encryption silently instead of raising. `tests/test_backup_encryption.py` asserts the availability flag and the round trip so this cannot regress unnoticed.

### Slug Generation

Slug collision limit is hardcoded to 100 tries before falling back to UUID suffix (`app/services/slug.py`).

### APScheduler Job Schedules

- `cleanup_expired_subscribers` runs every 5 minutes (`minute="*/5"`), NOT hourly
- `run_daily_backup` runs at 02:00 (`hour=2, minute=0`), NOT midnight

### APScheduler SMTP Handling

When `SMTP_HOST` is not configured, only the daily newsletter job is disabled. Other scheduler jobs (cleanup_expired_subscribers, publish_scheduled_posts, run_daily_backup) continue to run.

### APScheduler Multi-Worker Limitation

APScheduler jobs use FileLock which only works on a single machine. In multi-container deployments, each container runs its own APScheduler. Without external coordination (Redis, etcd), jobs may run on all replicas simultaneously. Set `ENABLE_SCHEDULER=true` on exactly ONE container. This is documented in `architecture/tasks/scheduler.md` and `architecture/deployment/docker.md`.

### Health Check Critical Checks

The health check endpoint (`GET /health`) determines overall status using only critical checks:

- `database`, `scheduler`, `search`, `disk_space`, `db_integrity`
- Optional checks (`backup_freshness`, `email`, `redis`, `celery`) do not affect overall status
- Redis and celery checks are included in detailed health output but don't affect degraded status
- See `architecture/infrastructure/overview.md` for details

### Health Endpoint Split

`/health` has two modes:
- **Basic** (`/health`): Returns only database + scheduler status. Fast, no auth required. Used for Docker healthchecks and uptime monitoring.
- **Detailed** (`/health?detailed=true&secret=...`): Returns all 8 checks with details. Requires `HEALTH_CHECK_SECRET` when set.

### METRICS_SECRET

`METRICS_SECRET` gates the `/metrics` endpoint. When `ENABLE_METRICS=true`, `METRICS_SECRET` must be set; in production without it, `/metrics` returns 403. No fallback to `HEALTH_CHECK_SECRET`.

### python-dotenv Auto-Loading

`python-dotenv` is included in `requirements.txt`. `run.py` calls `load_dotenv()` before importing the app, and `app/config_legacy.py` resolves the env file through `resolve_env_file_path()` in `app/config/paths.py` and loads it with `load_dotenv()`. The candidate order is the `--env-file` argument, `DEVLOG_ENV_FILE`, the system path, the XDG path, the home path and the working-directory `.env`. No manual `source` command is needed.

### Email Retry Count

Newsletter retry count default is 5 (not 3 as some documentation may claim).

### Critical CSS

The `critical.css` file at `app/static/css/critical.css` provides above-the-fold CSS for fast initial paint. It mirrors the actual public and admin shell classes and is loaded immediately by the base templates.

It also carries a copy of the **shell's frame** — the navbar, the toolbar, the three columns, the tree navigator, the properties panel and the fixed status bar — because `shell.css` is deferred and the shell would otherwise paint its chrome unstyled and then jump. The copy is deliberate and the two sheets must be kept in step.

### Celery Queue Names

Tasks declare the queue they are dispatched to in the `shared_task` decorator:
`images`, `newsletter`, `webhooks`, `email`, `backup`. See `app/tasks.py`.

### User Model `__repr__`

Returns `<User id={self.id}>` for PII/security reasons, not username.

### Comment Model Relationships

The Comment model uses `back_populates` for parent/child relationships:

```python
parent = db.relationship("Comment", remote_side=[id], back_populates="replies")
replies = db.relationship(
    "Comment",
    back_populates="parent",
    lazy="select",
    cascade="all, delete-orphan",
)
```

### Health Check Status Logic

Health check only considers critical checks for overall status (optional services don't affect degraded):

```python
critical_checks = {
    k: v for k, v in checks.items()
    if k in ("database", "scheduler", "search", "disk_space", "db_integrity")
}
```

### Snippet Batching

For SQLite parameter limits, batch post_ids. The limit is the module constant
`_SQLITE_MAX_VARS = 500` in `app/search.py`; `get_search_snippets()` splits the
id list into chunks of that size before querying FTS5.

### Backup Isolation

Run backups as Celery tasks to avoid blocking web requests:

```python
@celery_task
def run_backup_task(backup_dir, compress):
    from app.services.backup import create_backup
    return create_backup(db_path, backup_dir, compress=compress)
```

### Webhook Event Triggering

Webhook events are triggered at key state transitions:

```python
# Post publish/unpublish in app/routes/api/posts.py
if "published" in data and was_published != post.published:
    from app.webhooks import create_webhook_event
    create_webhook_event(
        event_type="post.published" if post.published else "post.unpublished",
        payload={"post_id": post.id, "title": post.title, "slug": post.slug},
        target_id=post.id,
        target_type="post"
    )

# Subscriber confirmation in app/routes/public/subscribe.py
sub.confirmed = True
# ... after commit ...
create_webhook_event(
    event_type="subscriber.confirmed",
    payload={"subscriber_id": sub.id, "email": sub.email},
    target_id=sub.id,
    target_type="subscriber"
)
```

### Feed Endpoints

Three main feed endpoints available:

- `/atom` - Atom 1.0 feed
- `/rss` - RSS 2.0 feed
- `/json` - JSON Feed 1.1

Tag-specific feeds:

- `/tag/<slug>/atom` - Atom 1.0 feed for posts with that tag
- `/tag/<slug>/rss` - RSS 2.0 feed for posts with that tag
- `/tag/<slug>/json` - JSON Feed for posts with that tag

Series-specific feeds:

- `/series/<slug>/atom` - Atom 1.0 feed for posts in that series
- `/series/<slug>/rss` - RSS 2.0 feed for posts in that series
- `/series/<slug>/json` - JSON Feed for posts in that series

Tag and series pages include feed discovery links in `<head>` for RSS readers to auto-detect the feeds.

### Webhook Secret Storage

`Webhook.secret` is a property that decrypts `webhook_secret_encrypted` (LargeBinary column) using AES-256-GCM via `app/webhook_encryption.py` (see the `Webhook.secret` getter and setter in `app/models.py`). Do not document `secret` as a plain-text column.

### WebhookEvent Delivery Status

`WebhookEvent` has a `delivery_status` field tracking delivery outcomes:

- `'delivered'` - All webhooks succeeded
- `'partial_failure'` - Some succeeded, some failed
- `'failed'` - All failed

### Search Provider Architecture

`SearchProvider` abstract class in `app/services/search/__init__.py` with implementations:

- `SQLiteSearchProvider` - Current default using FTS5
- `PostgreSQLSearchProvider` - Stub for future PostgreSQL support

Use `get_search_provider()` factory function to get configured provider based on `SEARCH_PROVIDER` config.

**Important**: `SQLiteSearchProvider` wraps the `app/search.py` module-level functions through the `SearchProvider` interface. Each method delegates to the corresponding FTS5 function (`init_fts`, `search`, `sync_fts`, `remove_fts`, `rebuild_fts`, `get_search_snippets`). The `app/search.py` functions are standalone FTS5 implementations that `SQLiteSearchProvider` calls into.

### Comment Submission Rate Limiting

Comments are rate limited by configuration and require CSRF protection via the
global `before_request` hook (route-level `validate_csrf_token()` was removed in
Phase 3).

- Route: `POST /post/<slug>/comment` in `app/routes/public/comments.py`
- Limits: `@limiter.limit(COMMENT_RATE_LIMIT_PER_IP, ...)` and
  `@limiter.limit(COMMENT_RATE_LIMIT_PER_POST, ...)`. The defaults are
  `COMMENT_RATE_LIMIT_PER_IP="5 per minute"` and
  `COMMENT_RATE_LIMIT_PER_POST="3 per minute"`, both overridable through the
  typed `[comments]` config section.
- CSRF: Hidden `csrf_token` field in form, validated before processing

### Comment moderation rules

Every comment is stored unapproved, so the queue is the only destination. A
rule changes what the queue says about a comment, not whether the comment is
published.

- Model: `CommentRule` (`comment_rules`): `pattern`, `action`, `enabled`,
  `note`, `created_at`. `Comment.moderation_reason` records why a comment was
  held.
- Service: `app/services/comment_moderation.py` owns validation and
  evaluation: `compile_pattern()`, `validate_action_note()`,
  `parse_rule_lines()`, `scan_limit()`, `evaluate_comment()` and `test_rules()`.
- Actions: `hold` keeps the comment in the queue with a reason; `spam` also
  sets `is_spam`; `block` accepts the submission and stores nothing, the same
  silent path as the honeypot.
- A pattern matches the comment body only, case-insensitively. It is capped at
  200 characters, and `scan_limit()` scans up to the configured comment
  maximum (`COMMENT_MAX_LENGTH`, 5000 by default) or 4000, whichever is
  larger, so every character the submit path accepts is in scope. The rules
  test box takes the same bound.
- Matching runs in a child interpreter (`_GUARD_PROGRAM`), never in the
  request process. Python's `re` has no match timeout and a match already
  running cannot be interrupted, so `(a|aa)+` against a long body would
  otherwise wedge a worker. `_run_guard()` writes the body and the patterns
  to the child's stdin, reads one JSON record per rule from its stdout, and
  kills the child at `GUARD_TIMEOUT_SECONDS` (0.25s; a normal start and scan
  measures 18ms). Records written before the kill stay usable, so the rules
  that finished still decide the verdict. The child also stops cleanly at
  `GUARD_SOFT_LIMIT_SECONDS` (0.15s) between rules, which is how the test box
  can report a rule as stopped rather than unmatched.
- The structural check `_repeats_a_repeated_group()` is a save-time
  guardrail, not the safety mechanism: it refuses `(a+)+` and `(a{2,})+`
  when a pattern is added, while the deadline is what bounds the public path.
- The admin form takes one pattern per line (`parse_rule_lines()`) and applies
  one action and one reason to the batch; the table deletes the selected rules
  in one request.
- Evaluation fails open. A pattern that cannot compile, a table that cannot be
  read, or a guard that cannot start leaves the comment to the heuristic.
- The admin surface is `/admin/comments/rules`, linked from the queue page and
  the admin chrome. Its test box runs every rule against sample text.
- Visibility follows the whole ancestor chain: a reply is public only while
  every comment above it is approved. `_first_unapproved_ancestor()` in
  `app/routes/admin/comments.py` backs the queue's Hidden badge, refuses a
  single approval until the ancestor is approved, and makes bulk approval skip
  such replies and report how many were skipped. A single reject or spam of a
  comment with approved replies asks for confirmation, and the bulk reject and
  spam prompts note that replies will be hidden.
- Single-row moderation forms carry the `approved`, `spam` and `page` fields so
  `_filters()` returns to the queue the moderator was looking at, the same as
  the bulk form.
- Bulk deletion counts and audits the selected comments plus every reply
  removed by cascade. Bulk comment and rule actions, and rule additions, put a
  bounded list of affected row ids in the audit entry's `details`.
- Deleting a comment deletes its replies: `Comment.replies` carries
  `cascade="all, delete-orphan"`. Without it SQLAlchemy nulls the child's
  `parent_id` and the reply is promoted to a top-level comment on the public
  page.

### Reader-facing replies

A reply is an ordinary comment with a `parent_id`. The reader reaches the form
through a link, not through a script.

- `MAX_COMMENT_DEPTH = 3` in `app/models.py` caps a thread at three levels
  (depths 0, 1 and 2). `Comment.depth` walks the parent chain with a `seen`
  set and a 32-step bound, so a hand-edited row that points at itself reports a
  depth instead of looping. The cap is a safety bound as much as a layout
  choice: `render_comments()` stops descending past `max_reply_depth`, so even
  a hand-edited chain deeper than three levels renders its first three levels
  instead of exhausting the recursion limit and 500ing the post page.
- The post route reads `?reply_to=<id>` through `_reply_target()` in
  `app/routes/public/posts.py`. The target must be approved, must belong to the
  post being viewed, and must not sit at the deepest level, so a link to a
  pending comment never confirms that the comment exists. `post.html` passes
  `reply_target` and `max_reply_depth` into the macros.
- `render_comments(comments, level=0)` draws the Reply link at levels 0 and 1
  only, stops recursing once `level + 1 >= max_reply_depth`, and renders the
  form inside the target comment when `reply_target.id` matches. One form per
  page, no JavaScript, and the link is shareable: this is why the form is not
  a `<details>` under every comment.
- `comment_form()` takes `field_prefix` and `submit_label`. The reply form uses
  the `reply-` prefix so the two forms keep distinct input ids while both post
  the same field names to the same route.
- `resolve_reply_parent()` in `app/routes/public/comments.py` is the submit-side
  counterpart. An unknown id, a comment on another post or a pending comment
  makes the submission top-level, which is what the route did before threading
  existed. A parent deeper than the cap is clamped to the nearest ancestor with
  room, so a crafted POST never loses the reader's text.
- `post_after_comment_url()` returns the reader to `#comment-<parent>`, so the
  flash message is read in the thread they took part in.
  `post_for_reply_error_url()` returns a failed validation to
  `?reply_to=<parent>#comment-<parent>`, keeping the reply form open in its
  thread.
- `tests/e2e/test_comment_reply_mobile.py` measures the form at 390px in a
  real browser, because the in-app Browser panel has a fixed desktop viewport
  and cannot show a phone width. It asserts no sideways scroll, every field
  inside the screen, and a reply tapped at that width stored under its parent.
- The thread styling is the `/* --- Comments --- */` block at the end of
  `app/static/css/public.css`: a neutral seam (`1px solid var(--border)`) and
  `var(--space-md)` per level, `var(--space-lg)` between siblings. CSS is served
  from source with a `?v=` content hash, so a stylesheet change needs no
  rebuild; only `app/static/js/**` needs `npm run build` and a restart.

---

## Deprecated Implementations

### Deprecated Function

`deliver_webhook()` in `app/webhooks.py` is deprecated - use `deliver_webhook_task` Celery task instead for all webhook deliveries.

### S3 Credential Clearing Bug

`_clear_credentials()` method in `S3StorageBackend` was removed because it broke client recreation. The method was called after client initialization in the `S3StorageBackend` constructor path in `app/storage.py`.

### CSRF Token Rotation Is On Every Use

`app/csrf.py` rotates tokens on every successful validation, not specifically on privilege changes. The claim in `architecture/deployment/security.md` about "token rotation on privilege changes" is not accurate - that feature is not implemented.

### Admin Image Preview

The admin image preview module is named `image-preview.js` and is loaded by the editor and media routes through the route map in `main.js`.

---

## Actual Routes

When documenting or referring to routes, verify against actual implementation:

- New post: `/admin/new` (NOT `/admin/posts/new`)
- Edit post: `/admin/edit/<id>` (NOT `/admin/posts/<id>/edit`)
- Tag delete: `POST /admin/tags/delete/<id>` (NOT `DELETE`)
- Comment submission: `POST /post/<slug>/comment` (NOT `/comment/<int:post_id>`)
- Subscribe: Only `POST /subscribe` exists (no GET handler)
- API post publish: Use `PUT /api/posts/<id>` with `{"published": true}` body (NOT `POST /api/posts/<id>/publish`)
- `POST /api/auth` does NOT exist — `app/routes/api/auth.py` contains only `require_api_key` decorator
- `POST /api/subscribers/export` does NOT exist — only admin export at `GET /admin/subscribers/export`

---

## Context Processors

Actual context processor function names (not the injected variable names):

- `inject_csrf()` - Injects `csrf_token` and `csp_nonce`
- `inject_config()` - Injects site config variables
- `inject_theme()` - Injects theme settings and `custom_css`
- `inject_appearance()` - Injects the appearance layer settings (typeface, backdrop)
- `inject_footer_data()` - Injects footer links and data
- `inject_show_footer_posts()` - Injects `show_footer_posts` boolean
- `inject_site_settings()` - Injects the site settings row
- `inject_page_menu()` - Injects the resolved page menu

---

## Template Filters

Actual filters (defined in `app/filters.py`):

- `markdown_safe`, `reading_time`, `sanitize_css`, `post_image_url`, `post_image_srcset`
- `post_image_avif_url_stub` — DEPRECATED: stub, always returns None
- NOT `format_date`, `markdown`, `slugify` (these don't exist)

---

## Encryption Modules

Three distinct encryption modules with different key derivation strategies:

- `app/backup_encryption.py` — PBKDF2-HMAC-SHA256 (600K iterations) for backup files
- `app/webhook_encryption.py` — Direct 32-byte key (no PBKDF2) for webhook secrets
- `app/services/encryption.py` — Direct AES-256-GCM using SECRET_KEY for TOTP secrets

---

## S3 Storage Gotchas

### Client Initialization

S3StorageBackend stores credentials at client creation time (not per-request). Credentials remain on the instance to allow client recreation if needed.

### S3 Storage Configuration

S3 settings are read from environment variables, NOT from config.toml or config files:

- `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_PUBLIC_URL`
- See the module-level `_S3_*` constants in `app/storage.py` for direct env var reading

---

## Task Names

The Celery tasks in `app/tasks.py`, by function name:

| Task | Queue |
|------|-------|
| `generate_image_variants` | `images` |
| `send_newsletter_task` | `newsletter` |
| `deliver_webhook_task` | `webhooks` |
| `send_confirmation_task` | `email` |
| `send_password_reset_task` | `email` |
| `run_backup_task` | `backup` |

`deliver_webhook_task` dispatches to `deliver_single_webhook_task`, which carries
the per-webhook retry logic.

---

## Test Structure

- Tests live under `tests/`, with subdirectories for `benchmarks`, `cli`, `config`,
  `deployment`, `e2e`, `filesystem`, `installer`, `onboarding`, `packaging` and
  `services`
- Run `ADMIN_PASSWORD=test-password-123 SECRET_KEY=test-secret-key-test-secret-key-1234 python -m pytest tests/ --collect-only` to get the current count
- E2E tests use `pytest-playwright`, NOT `@playwright/test`
- All E2E tests are in `tests/e2e/test_e2e.py` with 4 classes: `TestAdminLogin`, `TestPostCreation`, `TestNewsletterSubscription`, `TestMobileResponsiveness`
- RSS/Atom feed tests are in `tests/test_coverage.py`, NOT in a separate `test_rss.py` file
- Benchmark tests in `tests/benchmarks/` don't use a `client` fixture - they create clients ad-hoc with `app.test_client()` within each test function

---

## Misc Implementation Notes

### SMTP Exception Handling

When catching SMTP exceptions, catch both specific subclasses and base classes:

- `smtplib.SMTPException` (base class)
- `smtplib.SMTPServerDisconnected`

These may leak as unhandled exceptions if not explicitly caught.

### Email Task Retry Logic

`send_confirmation_task` and `send_password_reset_task` in `app/tasks.py` now have `max_retries=3` and call `self.retry(exc=e)` on exception for automatic retry with exponential backoff.

### Series.posts Ordering

Series.posts relationship orders by `PostSeries.order_index` (not by date or title).

### Slug Generation Race Condition Mitigated

The slug generation in `app/services/slug.py` has an application-level race condition, but database models have `unique=True` constraints on `Post.slug`, `Page.slug`, and `Tag.slug`. Concurrent requests that generate the same slug will result in one succeeding and one failing with `IntegrityError`. Consider adding retry logic on `IntegrityError` to handle this gracefully.

### Webhook Delivery Per-Webhook Retry (Implemented)

`deliver_webhook_task` dispatches individual webhook deliveries to `deliver_single_webhook_task` for per-webhook retry support. Each webhook gets its own Celery task invocation with independent retry logic (up to 3 retries with exponential backoff). Failed webhooks are no longer silently skipped.

### Login Rate Limiting Lives in the Proxy, Not the Application

As of 2026-10-24 the application does **not** rate limit the login routes. The
operator's position is that the deployment sits behind a reverse proxy or WAF,
so the per-IP limit belongs there and the application should not pay for it -
with a Redis-backed limiter that is a network round trip on every attempt.

What was removed:

- `@limiter.limit("5 per minute")` on `public.login`, `admin.login`,
  `admin.forgot_password` and `admin.login_2fa`.
- Centralized API rate-limit configuration was removed; current limits are
  module-level constants: `PUBLIC_READ_LIMIT` in
  `app/middleware/rate_limit.py` and `DEFAULT_LIMIT`/`WRITE_LIMIT` in API
  route modules such as `app/routes/api/posts.py`. Login routes have no
  application request limit; deployments use a reverse proxy or WAF for
  per-IP protection.

What was kept, deliberately: the **per-account lockout**
(`User.failed_login_count`, `User.locked_until`, `MAX_FAILED_ATTEMPTS`,
`LOCKOUT_DURATION_MINUTES`) and `LOGIN_FAILURE_DELAY`. Those are columns on
the user row and a sleep on the failure path, so they cost no extra request.
A per-IP proxy limit does not stop a distributed attempt against one account;
the lockout does.

Where the limit now lives:

- `nginx/conf.d/blog.conf` - `location = /login` and `location = /admin/login`
  share the `login` zone; `location /admin/` uses the `admin` zone with
  `burst=10 nodelay`. `nginx/nginx.conf` defines the zones at `rate=5r/m` and
  `rate=20r/m`.
- `app/deployment/proxy.py::render_nginx_config` - emits the
  `limit_req_zone` directives, both exact login locations and a `location
  /admin/` block after them on the `admin` zone; `/health` stays exempt. The
  file must be included from the **http** context, because `limit_req_zone` is
  only valid there.
- Caddy has no built-in rate limiting. `render_caddyfile` now warns that the
  proxy needs a plugin (for example `caddy-ratelimit`) or a WAF in front.

### nginx Security Headers

Present in the `add_header` directives of `nginx/conf.d/blog.conf`: `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: strict-origin-when-cross-origin`, `Content-Security-Policy`, `Strict-Transport-Security`, `Cross-Origin-Opener-Policy: same-origin`, `Permissions-Policy`. Missing: `X-Download-Options`, `X-Permitted-Cross-Domain-Policies`.

### Template Context Variables

Use `site_title` and `site_description` as context variables (NOT `site_name` or `site_tagline`).

### Feed Tests Are in test_coverage.py

RSS/Atom feed tests are in `tests/test_coverage.py`, NOT in a separate `test_rss.py` file.

### Benchmark Tests Don't Use Fixture

Benchmark tests in `tests/benchmarks/` don't use a `client` fixture - they create clients ad-hoc with `app.test_client()` within each test function.

## Verifying Frontend Visual Defects

The 2026-10-23 frontend review found several defects that no unit test could detect, because the defect *is* the rendering. The technique used to confirm them is reusable and worth repeating.

**Render and inspect the HTML.** The app can be driven with `app.test_client()` against a scratch database. A defect like the double-prefixed image URL (`/static/uploads//static/uploads/<file>`) is visible in the rendered `src` attribute without a browser at all.

**Boot the app and use headless Chrome.** On macOS:

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --no-sandbox --hide-scrollbars \
  --window-size=375,900 --virtual-time-budget=8000 \
  --screenshot=/tmp/mobile.png "http://127.0.0.1:5599/"
```

Caveats: `--window-size` below ~500px still reports `window.innerWidth` of 500, so the screenshot is cropped rather than the layout reflowing. `--dump-dom` serialises the DOM after JavaScript has run, which is how the state of dynamically created elements was confirmed. Media queries inside an `<iframe>` evaluate against the iframe viewport, but the app's CSP sets `frame-src 'none'`, so iframes are not usable for this.

**Read computed styles.** The Browser tool's `query` kind does not expose computed styles. To read them, serve a harness page that loads the same stylesheets in the same order and reports `getComputedStyle` results. The CSP applies to static files too: `style-src` has no `unsafe-inline`, so an inline `<style>` block is blocked, and `script-src-attr 'unsafe-inline'` permits an inline `onload` handler, which is the way to run a diagnostic script.

**Sample pixels.** For "is this element actually painted", compare the sampled colour against the known colours. A post card image area measured `#181825` (the card's `--bg-surface`) rather than `#0d1117` (the `default-post.svg` fill) — proof that the image was at `opacity: 0` rather than merely dark.

**Contrast.** Read the emitted theme variables from the rendered `<style>` block and compute the ratio directly. The post title's `#000000` on `#11111b` is 1.12:1.

Local environment note: the system Python's `brotli` wheel is x86_64-only on arm64, so `flask_compress` fails to import. A stub `brotli.py` on `PYTHONPATH` (outside the repo) is enough to boot the app for review purposes.

### What the corrective pass added to this technique

**Playwright is the better tool than headless Chrome, and it is a dependency.** `pytest-playwright` and `playwright` are in `pyproject.toml`'s dev group. `python3 -m playwright install chromium` is enough. `page.evaluate` gives computed styles, `bounding_box()` gives geometry, and `page.locator(...).click()` performs a real interaction — which is what caught two defects that inspection missed.

**A synthetic `click()` can mask a real bug.** `element.click()` from JavaScript dispatches the event on the element itself. A real user click dispatches on the *innermost* node — an `<svg>` inside the button. When `mobile-menu.jsx` replaced the button's `innerHTML` to swap its icon, the clicked `<svg>` was detached, so the document-level handler's `contains(e.target)` check failed and the menu closed again immediately. The CSS fix alone left the hamburger inert. Always verify with a real `page.locator(...).click()`.

**`tests/e2e/` was unrunnable and silently so.** `BaseWSGIServer.set_app()` was removed in Werkzeug 3.x; the app must now be passed to the constructor. Until that was fixed, the entire e2e suite errored at setup — and because `app/static/dist/` is gitignored, a checkout with no build has no bundled JS, so `import.meta.glob` is undefined in the source `main.js` and **no module loads at all**. A test that asserts a dynamically-created element exists will then pass or fail for the wrong reason, and a test that asserts a server-rendered element exists will pass for the wrong reason too. Build the frontend before trusting an e2e result.

**`page.evaluate("localStorage.…")` before the first navigation throws.** `about:blank` has an opaque origin, so localStorage access is denied. Navigate first, then set the value and reload — or use `page.add_init_script`, which runs before any page script and is what you want when the app reads the value during first paint.

**Measure contrast across the whole theme catalog, not one theme.** A fix that helps the default theme can break another: `--accent` is below 4.5:1 against `--bg` in 21 of the 56 bundled themes, so "all links use `--accent`" would have introduced widespread AA failures. Measure the worst case across every bundled theme before choosing a token pairing.

**A `box-shadow` using an undefined custom property does not degrade gracefully.** It resolves to `none` — the whole declaration is dropped at computed-value time. Eight elevation shadows were silently missing because `--shadow-color` was referenced by the stylesheets and emitted by no one. Grep for `var(--x)` references and compare against what the runtime actually emits; `tests/test_css_contracts.py` now does this.

**Prefer a `BuildError` regression test over a code review.** The dead series navigation called `url_for('public.series')` when the endpoint was `public.series_view` — a latent 500 in a block that only rendered under conditions nobody hit. A test that renders a post in a series and asserts the navigation's links resolve pins the endpoint name.

**A browser test can break a migration test.** The session-scoped `app` fixture is
shared by every test in a directory tree. Starting a live server thread on that
application puts a live connection on the shared database, and the migration
round-trip tests later run DDL against the same database — SQLite's batch table
rebuild then reflects a stale schema and fails with `duplicate column name:
theme_preset`. The symptom appears far from the cause: the failing test is a
migration test, and the offender is a Playwright test several files earlier.
Browser tests belong under `tests/e2e/`, which has its own application and
database; keep them there.

**Before blaming a change for a suite failure, reproduce the failure on a pristine
checkout.** `git worktree add /tmp/<name> HEAD` gives an unmodified tree to run
the same suite against. In this pass the onboarding tests failed only when a
stray `data/devlog.sqlite3` was present in the working directory — creating that
file in the pristine tree reproduced the failure exactly, proving it was
pre-existing repository pollution rather than a regression. Comparing a failure
*set* against a pristine baseline is the only reliable way to separate a real
regression from environment state.

## Second Frontend Review Pass (2026-10-23)

A second review of the running instance found eight more defects. The
interesting ones were not visual at all.

**A test that mutates session-scoped config poisons every test after it.** The
`app` fixture is session-scoped. A test that set `app.config["CSRF_ENABLED"] =
True` and `app.config["TESTING"] = False` without restoring them left CSRF
enforced for the rest of the session: every later admin POST returned 403,
every admin GET redirected to the login page, and the suite went from 76 to
137 failures — all caused by the new test, not by the change under test. Use
`monkeypatch.setitem(app.config, ...)`, which restores the value at teardown.
The symptom (mass authentication failures in unrelated files) points nowhere
near the cause.

**The CSRF token was single-use, so a page could only submit once.** The
sliding window in `app/csrf.py` removed a token on use and rotated it, but
`inject_csrf` only ever publishes `tokens[-1]`, so the window never held more
than one token. The theme preview endpoint consumed the page's only token, and
the "Save Theme Settings" form that followed it was rejected with a 403 — the
theme never changed. The token is now validated against the window without
being consumed, which is also what Flask-WTF, Django and Rails do. Replay
resistance was the only property lost, and it buys nothing against a token
that is unguessable and session-bound.

**The theme preview injected variables nothing reads.** The preview endpoint
returned `loaded_theme.css`, which `to_css_variables` renders with the
`--blog-*` semantic names. No stylesheet references `var(--blog-*)` — the
cascade consumes the legacy alias names `--bg`, `--text`, `--accent`. The
preview therefore always showed the *current* theme. `to_legacy_css()` now
serialises the legacy names, and the preview stylesheet is scoped to
`#theme-preview-container` so that previewing a theme no longer repaints the
whole admin panel.

**`func.date()` returns a string on SQLite.** `admin/analytics.html` called
`day.date.strftime('%b %d')` on the result of `func.date(PageView.created_at)`,
which is a `str` on SQLite and a `date` elsewhere. The page raised
`'str object' has no attribute 'strftime'` and returned 500 whenever the
period contained any views. `_coerce_date()` normalises the value.

**The admin panel had no colour-scheme toggle.** `color-scheme.js` was only in
the public module list and `admin/base.html` had no `.nav-actions` host, so the
one place you would change the theme was the one place you could not.

**`tests/onboarding/` overwrites `.env` and `config.toml` in the repository
root.** Running the suite replaces the local instance's configuration with
`failed = true` and rewrites `ADMIN_PASSWORD`. It does not affect the test run
itself — the config is loaded at import — but it silently breaks a local
server on the next start, and it leaves `.env.backup.*` files behind. Restore
both files after a full-suite run.

**Grid headers and rows are separate grid containers.** A `.post-list-header`
and a `.post-list-item` sized their own tracks, so an `auto` column ended up a
different width in each and the columns drifted apart — the dashboard header
had two cells over rows with four. The list is now a single grid and the rows
are `subgrid`s of it, so every row shares the parent's tracks. Give the header
a transparent 1px border when the items have one, or the rows sit 1px apart.


## Code Block Line Numbers (2026-10-23)

Code blocks are numbered on the left with a CSS counter. No JavaScript and no
client-side library is involved, but the markup has to carry the structure a
counter needs.

**CSS cannot enumerate the lines of a text node.** Python-Markdown renders a
code block as `<pre><code>one\ntwo</code></pre>` — the code is a single text
node, so a stylesheet has nothing to count. `app/markdown_renderer.py` wraps
every line in `<span class="code-line">` and the stylesheet numbers those
spans with `counter-increment` / `content: counter(code-line)`. The renderer
is the single producer: `app/filters.py` (`markdown_safe`), the admin preview
endpoint and the feed renderers all call `render_markdown()`.

**The newlines stay between the spans, not inside them.** That keeps
`textContent` byte-identical to the un-numbered output, so copy and paste
still yields the code the author wrote, and it means a trailing newline does
not become a numbered line of its own. A code block whose content contains raw
HTML is left alone — splitting it per line could cut a tag in half.

**The counter rules live in `base.css`, not `public.css`.** The admin shell
does not load `public.css`, so the admin live preview would have shown
unnumbered code blocks. `base.css` is the only stylesheet both shells load.

**Prism would destroy the line spans.** `Prism.highlightElement()` replaces
the `<code>` element's `innerHTML` with its own token markup, which removes
the `code-line` spans and with them the numbering. Prism used to be inert:
`nh3` stripped the `class` attribute from `<code>` (there was no `code` entry
in `MARKDOWN_ALLOWED_ATTRIBUTES`), so the `pre[class*="language-"]` selector
that loads Prism never matched, and the copy button in `public/code-copy.js`
did nothing either. The renderer now re-attaches the fence language after
sanitisation, writing `class="language-<slug>"` onto both the `<pre>` and its
`<code>`, so Prism does run. `app/static/js/shared/prism-blocks.js` is the
repair for the line spans: it reads the existing spans from `code.children`,
splits the highlighted markup into one fragment per line and rebalances the
tags, so a token that spans lines keeps its colour on every line. The renderer
is still the only producer of the `code-line` spans.

**`getComputedStyle(el, '::before').content` returns the unresolved
expression.** Chrome reports `counter(code-line)`, not `"1"`. To prove a
counter resolved in a browser test, drop the fixed gutter width through the
CSSOM (`rule.style.width = 'auto'` — an injected `<style>` is blocked by the
CSP) and check that the pseudo-element still has a box: a resolved counter
gives the box the width of a digit, an unresolved one gives it no box at all.

## Admin Theme Preview Placement (2026-10-24)

The "Theme Preview" panel on the admin settings page
(`app/templates/admin/settings.html`) used to sit **below** the "Theme"
section, and it was hidden by an inline `style="display: none;"` until a
preview had been fetched. An operator had to scroll down past the selectors to
find the preview, scroll back up to change the selection, and scroll down
again to look at the result. The panel now sits **above** the "Theme" section,
and the section order is Theme Preview → Theme → Theme Registry.

Only the placement changed. The selector, the request path, the endpoint, the
injected stylesheet and the button wiring are the same code that shipped
before — the mechanism was deliberately **not** redesigned. Re-implementing the
preview would have made a placement change impossible to review as one.

**The panel is visible by default and shows a placeholder.** The inline
`display: none` was removed from `#theme-preview-section`. Until a preview is
fetched the container shows the copy "Select a theme below and press its
Preview button to see it here."; after a successful preview the container is
replaced with the sample markup held in `#theme-preview-content-restore`.

**The `.theme-preview-btn` triggers stay with the two `<select>` controls.**
They are `type="button"` and never submit the form. `fetchPreview()` reads the
*current* — possibly unsaved — values of `#theme_dark_name` and
`#theme_light_name` and POSTs them to `admin.settings_theme_preview`, with the
CSRF header name taken from `document.documentElement.dataset.csrfHeader`.
Moving the panel above the controls did not move the buttons with it, and it
must not: the button's `data-target` attribute is what tells `fetchPreview()`
which colour scheme to preview, and the operator needs each button next to the
control it previews.

**`min-height` equals `max-height`, and that is the point.**
`.theme-preview-container` declares `min-height: 380px` and `max-height: 380px`
(300px under the 768px breakpoint), so the box cannot change height when the
placeholder is swapped for real preview content and the controls below it
cannot move. This matters more after the move than before it: the panel is
*above* the controls, so a height change would push the very controls the
operator is driving. If the preview needs more room, change both values
together and keep them equal.

**"Clear Preview" restores the placeholder, it does not hide the section.** The
handler removes the injected `<style>` element and repopulates the container
with a clone of the placeholder node; the section stays visible. Reinstating
`previewSection.style.display = 'none'` on clear would bring back the original
complaint.

**The preview stylesheet stays scoped.** `applyPreviewCss()` injects a
`<style>` element carrying the CSP nonce whose rules are scoped to
`#theme-preview-container[data-color-scheme="dark"|"light"]`, so previewing a
theme never repaints the rest of the admin panel. That scoping predates this
move and must be preserved — it is the difference between a preview and a
re-skin of the admin shell. All preview CSS is inline in the template's
`<style nonce="{{ csp_nonce }}">` block; there are no preview rules in
`app/static/css/*.css`.

**A successful preview scrolls the panel into view.** The success path calls
`previewSection.scrollIntoView({behavior: reduceMotion ? 'auto' : 'smooth',
block: 'nearest'})`, where `reduceMotion` comes from
`matchMedia('(prefers-reduced-motion: reduce)')`. This is what removes the
up-and-down scrolling the placement change was made to fix.

## Site Identity, Authorship and Page Navigation (2026-10-24)

An operator review of the running instance found that the site had no user
accounts a visitor could actually use, no author behind a post, and pages that
were published but unreachable. This section records the contracts that the
implementation now depends on.

### Site settings are one form, one owner

`POST /admin/settings/site` persists six values through
`app/services/site_settings.py:validate_site_settings()`:

| Value | Meaning |
|---|---|
| `comments_enabled` | Comments are accepted on the public site |
| `footer_text` | Footer line, plain text, capped at 300 characters |
| `footer_show_posts` | Show the "Latest from the blog" footer column |
| `footer_show_tags` | Show the "Browse by tag" footer column |
| `show_pages_in_menu` | Master switch for the pages menu |
| `menu_pages` | JSON array of page ids, in menu order |

**The footer text is plain text, never markup.** It is rendered with Jinja
autoescaping and `white-space: pre-line` (`.footer-text` in
`app/static/css/layout.css`) rather than as markdown, so an admin cannot
inject markup into every page of the site.

**The comments switch fails closed.** `app/routes/public/comments.py` refuses
to create a comment when the switch is off, and the comment block is not
rendered at all. Existing comments stay visible — the switch closes the door,
it does not delete the conversation.

**The menu has two layers, and only one owner.** `menu_pages` is an explicit
ordered list of page ids. When it is empty the menu falls back to every
published page with `Page.show_in_menu` set, ordered by title. The format is
parsed in exactly one place, `app/services/site_settings.py:parse_menu_pages()`;
`app/services/navigation.py:parse_menu_page_ids()` is a thin alias over it.

### `SiteSettings.get_instance()` is not safe on a read path

`get_instance()` performs `db.session.flush()`, which pushes unrelated pending
changes into the transaction. It is fine on an admin write path. Public reads
use `app/context_processors.py:get_site_settings()`, which does a plain
`select(SiteSettings).order_by(id).limit(1)`, and
`app/services/navigation.py:get_menu_settings()`, which does the same.

### Profiles

`User` carries `display_name`, `bio_short`, `bio_full` and `avatar_path`.
`User.profile_name` is the only producer of a display name — it falls back to
`username` — and `User.avatar_url` is the only producer of an avatar URL. The
avatar path is a storage-relative filename written by
`app/services/profile.py`; a client-supplied URL is never stored.

The avatar upload reuses `app/routes/admin/helpers/images.py:_save_image()`,
which already does extension allow-listing and magic-byte detection. Replacing
an avatar deletes the previous file from storage — an avatar edit that leaks a
file per change is a defect.

The full bio is markdown and renders through `app/markdown_renderer.py`, the
single sanitised markdown producer. The short bio is plain text.

### Public authentication is a separate authority from the admin panel

`flask_login` keeps one `current_user` per session, so the public sign-in and
the admin sign-in share a session cookie. Three things keep them apart:

1. **The public login refuses admin accounts.** `app/routes/public/auth.py`
   rejects a user with `is_admin` set and points them at the admin panel.
   Without this, a public session would satisfy `admin_required` on its
   `is_admin` check alone.
2. **`admin_required` also requires an `AdminSession` row.** The admin panel
   binds the session to an IP and to the session row; a public session has
   neither.
3. **`public.logout` deletes the `AdminSession` row** before calling
   `logout_user()`, exactly as the admin logout does. Without this, an admin
   who signs out from the public site leaves an orphaned row.

The public login applies the same controls as the admin login: the shared lockout
counters on the `User` row, the `LOGIN_FAILURE_DELAY` sleep on every failure,
`session.clear()` before `login_user()`, and a second factor for accounts that
have one. A public sign-in must never be a weaker path than the admin sign-in.

There is **no per-IP rate limit in the application** on either login route — the
per-IP limit lives in the reverse proxy, as described under
[Login Rate Limiting Lives in the Proxy](#login-rate-limiting-lives-in-the-proxy-not-the-application).

The `?next=` parameter is validated by `is_safe_next_url()` in
`app/routes/public/auth.py`: a single leading slash, no scheme, no netloc, no
backslash, no control characters. It is deliberately **not** the Referer-based
`safe_redirect_url()` in `app/routes/safe_redirect.py`, which solves a
different problem.

### Authorship

`Post.author_id` points at `User.id`. The migration backfills every existing
post with the oldest administrator, so no post renders authorless after an
upgrade.

`app/services/authors.py:resolve_author()` is the only producer of an author:
the assigned user, then the legacy config-level author (`AUTHOR_NAME`,
`AUTHOR_ROLE`, `AUTHOR_AVATAR`), then the site title. The name is never
empty.

`AuthorView.username` is `None` for a config-level author. Templates link the
name to `/author/<username>` **only** when it is not `None` — a config author
has no profile page, so linking it would produce a 404.

SQLite does not enforce foreign keys in this application (`PRAGMA
foreign_keys` is never set), so deleting a user nulls `posts.author_id` in the
delete route rather than relying on `ON DELETE SET NULL`.

### Page navigation

`app/services/navigation.py:resolve_page_menu()` is the single producer of the
menu and is read fresh on every call — there is no cache to invalidate, so
publishing, unpublishing or deleting a page is reflected immediately.

### Migration chain

The single Alembic head before this work was `drop_theme_preset_column`. Four
migrations were added in series:

```
drop_theme_preset_column
  -> add_site_settings_content_flags
  -> add_user_profile_fields
  -> add_post_author
  -> add_page_menu_fields
```

`add_post_author` adds the `author_id` column and the index, then creates the
foreign key **only on dialects that can alter constraints** — SQLite cannot,
and `op.add_column` silently drops an inline `REFERENCES` clause there. The
application enforces the delete behaviour in code instead, so the constraint
being absent on SQLite is not a behavioural difference.

**Fixed on 2026-10-24: a fresh install now works.** Running `flask db upgrade`
against a *completely empty* database used to fail with
`duplicate column name: newsletter_attempts`. Two branches of the migration
graph both add `posts.newsletter_attempts` (`89a922eae517` and
`16034e1c5a45`), and both create the `post_revisions` table
(`add_post_revisions` and `16034e1c5a45`). The chain worked for an existing
deployment, which is the upgrade path that matters, but a fresh install from
the migrations alone was broken.

The fix was three parts:

- `16034e1c5a45` now checks before it creates anything. A column or table
  that already exists is left alone, and each index is created
  independently of the table that holds it, so the branch that arrives second
  adds only what the branch that arrived first did not. It also no longer
  runs `UPDATE alembic_version SET version_num=...`, which set every branch
  row to a single revision and corrupted the branch tracking.
- `89a922eae517` and `add_post_revisions` tolerate the sibling branch having
  already dropped their column and their table.
- A new head migration, `reconcile_schema_with_models`, brings a database
  built by the migration graph up to the models. The graph predates several
  models, so the columns and tables those models need were never added by a
  migration: `api_tokens` did not exist, `users` was missing `email`,
  `reset_token`, `reset_token_expires_at`, `failed_login_count`,
  `locked_until`, `totp_secret_encrypted`, `totp_enabled` and
  `backup_codes_hashed`, `webhook_events` was missing the delivery
  counters, `post_tags` was missing its tag index, `users.totp_secret` and
  `webhooks.secret` were leftovers the models had replaced, and seven
  columns had the wrong nullability. Every step is conditional, so on a
  database that already matches the models it changes nothing.

**Rewriting the body of an already-applied migration only affects databases
that have not applied it yet.** Existing deployments have the revision
stamped, so they never run it again. That is what makes it safe to make the
historical migrations conditional instead of squashing the history.

**CI now covers it.** `tests/test_migration_chain.py` builds a database from
scratch in a subprocess and compares the resulting schema with the model
metadata. The upgrade runs in a subprocess because `migrations/env.py` takes
its engine from the current Flask application, and the test suite's own
application is bound to a different database.

---

## Editor Layout, Markdown Toolbar and Footer Subscribe (2026-10-24)

### The editor is one shared component

`app/templates/admin/_editor_body.html` holds a `markdown_editor` macro that
renders the whole body field: the markdown toolbar, the textarea, the preview
toggle, the live preview and the word/character counter. Both
`admin/editor.html` and `admin/page_editor.html` call it. The two editors
cannot drift apart again because there is only one copy of the markup.

### The preview sits under the editor, not beside it

`.editor-split` is a **flex column**, not a two-column grid. The textarea is
full width and the live preview renders below it. The preview is collapsed
through the `#toggle-preview-btn` button, which owns the state: it sets
`preview-visible` / `preview-hidden` on `#editor-split` and keeps
`aria-expanded` and the button label in sync. The button is the single
writer of those classes — `app/static/js/admin/shortcuts.js` clicks the
button rather than toggling the classes itself.

The old contract had the toggle hidden on desktop and the preview forced
hidden on mobile by a media query. Both are gone.

**A Jinja escaping trap to avoid.** The page editor used to write the invalid
state with `{{ ' aria-invalid="true"' if errors and errors.body else '' }}`.
Jinja autoescapes the string literal, so the browser received
`aria-invalid=&#34;true&#34;` — a broken attribute. Inline `{% if %}` blocks
write the attribute literally and are the safe way to emit a literal
attribute value.

### The markdown toolbar

`app/static/js/admin/markdown-toolbar.js` inserts markdown at the caret.
Every button carries `data-md-action="<action>"` and the module holds the one
table of actions.

| Action | Inserted |
|--------|----------|
| `bold` | `**text**` |
| `italic` | `*text*` |
| `underline` | `<u>text</u>` |
| `strikethrough` | `~~text~~` |
| `code` | `` `text` `` |
| `codeblock` | a fenced block |
| `link` | `[text](url)`, with `url` selected |
| `heading` | `## ` |
| `quote` | `> ` |
| `bulletlist` | `- ` |
| `numberedlist` | `1. `, `2. `, ... |

Two details that are easy to get wrong:

- The line actions (heading, quote, both lists) replace the **whole line
  block**, not the selection span. Replacing the selection span duplicates the
  rest of the line, because the block runs from the start of the first line to
  the end of the last one. `replaceSpan()` takes explicit from/to offsets for
  this reason.
- The line actions strip an existing marker of the same kind before adding
  theirs, so clicking "Heading" on `## Heading` does not produce `## ## Heading`.

### Undo and redo

`app/static/js/admin/editor-history.js` owns the editor history. It has two
parts: `createHistory()` is pure logic over a `read`/`write` pair, and
`initEditorHistory()` wires it to the textarea, the keyboard and the buttons.

**The native undo stack is not enough here.** The toolbar sets
`textarea.value` directly, which wipes the browser's undo history — so after a
bold insertion, Cmd+Z could not undo it. The blog therefore keeps its own
stack and takes Cmd+Z over completely.

The rules:

- The stack holds `{value, selectionStart, selectionEnd}` snapshots, 200 deep.
- Typing is **coalesced**: edits within 600ms of each other collapse into one
  entry, so undo removes a burst of typing rather than one character.
- A toolbar insertion is **structural** and always gets its own entry. The
  toolbar dispatches an `editor:structural` event on the textarea before it
  mutates the value; the history listens for it and forces the next record.
  Without that, a toolbar click landing inside the coalescing window would be
  merged into the surrounding typing.
- Editing after an undo truncates the redo tail, which is the standard
  behaviour of every editor.
- `undo()` and `redo()` restore the value **and** the selection, and dispatch
  an `input` event so the live preview and the draft autosave follow.

The toolbar carries an undo and a redo button next to the formatting
buttons. They are `disabled` when there is nothing to undo or redo, which is
why they are the only buttons in the toolbar that change state.

**The history is seeded last.** `initEditorHistory()` runs at the end of
`initEditor()`, after the draft restore. A restored draft is the starting
point, not an undo step — otherwise the first undo would wipe the draft the
author had just recovered. The restore also dispatches an `input` event now,
so the live preview and the word count follow it; before that, the preview
kept showing the empty state after a restore.

### Strikethrough is a first-party extension

Python-Markdown has no `strikethrough` extension and `pymdown-extensions` is
not a dependency. `app/markdown_extensions.py` provides one: an
`InlineProcessor` that turns `~~text~~` into `<s>text</s>`. The sanitiser
already allowed the `s` and `u` tags, so no change was needed there.

`render_markdown()` appends the extension to whatever extension list it is
given, so the page, the editor preview and the feeds all speak the same
dialect. `FEED_EXTENSIONS` in `app/markdown_renderer.py` is the feed list;
the feeds drop `footnotes` (footnote references do not survive a feed) but
keep strikethrough.

The editor preview endpoint now calls `render_markdown()` with the default
extensions, so the preview is byte-for-byte what the published page renders.

### The nav has no "Pages" link

The navbar lists the menu pages themselves and nothing else. There is no
separate "Pages" entry. `GET /pages` still exists and still lists every
published page; the **footer** Pages heading links to it, which is where a
published page that is *not* in the menu stays reachable.

### The subscribe form lives in the footer

The newsletter form was removed from the homepage hero and now sits in the
footer as a **Newsletter** column, so it is on every public page. The
`.subscribe-form-footer` rules already existed in `app/static/css/layout.css`;
the `.hero-subscribe` rules were deleted with the form.

### Restart the server after `npm run build`

`app/vite.py` caches the Vite manifest in a module-level global for the life
of the process. After `npm run build` the manifest names new hashed files and
the old ones are gone, but a running server keeps serving the **old** manifest
— so it references bundle files that no longer exist, the admin JavaScript
never loads, and every editor control silently does nothing.

**Restart the Flask server after every frontend build** before you trust a
browser check. The symptom is a page that renders but whose JavaScript is
dead, which looks like a bug in the code you just wrote.

---

## Themed SVG Art (2026-10-27)

**An SVG loaded through `<img>` cannot read the page's colour.** The plan for
Visual Design Phase 04 assumed it could: that `currentColor` inside the SVG
would resolve against the `<img>` element's own `color` property. It does not.
An SVG loaded as an image is an isolated document with no access to the host
page's cascade, and `currentColor` inside it resolves against the SVG
document's own root element — which is black.

Measured in Chromium: a page whose `<img>` sets `color: rgb(255, 0, 0)` and
whose SVG fills with `currentColor` renders **black**, both read back through a
canvas and sampled from a screenshot. Under that assumption the placeholder
would have rendered black in every theme, including the dark ones.

**Two mechanisms work, and they are not interchangeable.**

| Need | Mechanism |
|---|---|
| The colour comes from the theme | `mask-image` with the SVG as the mask, and `background-color` for the ink — the page backdrops already do this |
| The SVG stays an `<img>` | The SVG carries its own palette and cannot be themed |

Because the colour of an `<img>`'s content cannot be changed by CSS, the themed
mark has to be a `<span role="img" aria-label="…">` with the mask applied to
it, not an `<img>`.

**When a plan describes a browser mechanism, measure it before building on it.**
A plan is a specification, not evidence. The `currentColor` claim was plausible
enough to read as established, and it would have shipped a black-on-black
placeholder in fifty themes.

---

## Index Layout and Article Furniture (2026-10-27)

Two findings from the Visual Design phases that a future maintainer would
otherwise rediscover the hard way. Neither is visible by reading one rule.

### Equal specificity is decided by document order, not by intent

The table-of-contents entries never underlined. `base.css` gives every anchor
`text-decoration: none` and restores the underline on hover and focus with
`a:where(:not(.btn):not(.skip-link)):hover`, while `public.css` declared
`.post-toc a { text-decoration: none }`.

The two selectors have the **same** specificity. `:where()` contributes
nothing, so the hover rule counts as `a` (one type) plus `:hover` (one class)
— and `.post-toc a` counts as one class plus one type. `base.html` links
`public.css` after `base.css`, so the later sheet won the tie and the
entries never underlined, not even on hover, where the colour changed to the
accent but the underline did not appear.

**Equal-specificity conflicts are decided by document order, not by which
sheet "feels" more specific.** A rule that reads as more specific because it
names an element more precisely does not outrank a rule from a later sheet.
`public.css` now declares `text-decoration: underline` on `.post-toc a`
itself, so the entries read as links whatever the cascade does.

### The share panel's height comes from its buttons, not its label

The panel is 70px tall, and that number is set by the buttons. `.share-btn`
declares `min-height: 44px` and carries an 18px icon, so the bar's content
box is 44px; `.share-bar` adds `padding: 12px` above and below and a 1px
border on each side — 44 + 24 + 2 = 70px. The label is not what sets the
height, and the padding alone does not either.

**Any plan or issue that quotes the panel's height has to measure it.** The
same is true of the 94px the move gained: the panel stood above the article
body and is now below it, so the article's first paragraph starts 94px higher
— the 70px panel plus the 24px margin that used to separate it from the body.
Neither figure can be derived from the label.

### A left border can be drawn without a border

The site's rule is that nothing is marked by a coloured edge down one side,
and the rule has to cover two ways of drawing one. The featured cards wore a
**2px coloured spine down their left edge** — and they drew it with a
pseudo-element, not with `border-left`:

```css
.portfolio-featured-card::before {
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 2px;
    background: var(--cat);
}
```

A grep for `border-left` finds nothing on that card, and a grep for
`border-left` on the whole stylesheet finds only the neutral seams. The
spine was invisible to both.

**Searching for `border-left` is not enough.** The contract
(`TestTheLeftEdge`) parses the stylesheets and looks for a pseudo-element
that is anchored to the left, runs the full height of its parent, and has a
background. A bar along the *bottom* is not a spine — the admin flash
message's progress line is a bar, and it stays.

The same trap is open on the other side of the fence: the rule is about
*colour*, so a left border in the neutral seam colour is allowed. An earlier
version of the contract rejected every `border-left` and had to be loosened;
the shell and the panels are divided by 1px seams and cannot lose them.

### The radius scale lives in two sheets

`base.css` declares `--radius`, `--radius-lg` and `--radius-sm`;
`critical.css` mirrors `--radius` alone, because it paints the first frame.
A corner that changes after the first paint is a panel that jumps.

The scale is `3px / 4px / 6px`, the reference's. A stylesheet may not
declare a radius above `6px`, and `50%` is exempt — a circle is a circle,
not a softened corner.

### The contact page's details are drawn by two templates

`contact/_details.html` is one partial with the author's details in it. It is
included by `contact.html` in the column, and by `shell/_properties.html` when
the shell model says the page being read is the contact page.

**The shell model decides, not the template.** `ShellModel.is_contact` is
set by `_is_contact_page()`, which checks the request endpoint and the slug.
If that flag is wrong, the details are drawn in both places or in neither.

**The properties panel is not always on the page.** It is `display: none`
below 1180px, and `#shell-toggle-right` collapses it at any width above that.
A detail that lives only in the panel is invisible to a reader on a phone —
and the contact page's detail is the address they are about to write to. So
the column carries a second copy, and `shell.css` swaps them: the column's
copy is `display: none` while the panel is showing, and comes back at
≤1180px and when the body carries `.shell-hide-right`. Exactly one copy is
ever on screen.

**Two copies in the markup is not two copies on the page.** `display: none`
removes the hidden one from the accessibility tree and from find-in-page, so
the reader meets the facts once. The contract
(`TestTheContactDetailsAreSaidOnce`) checks the swap rules exist; the check
that only one is visible is a browser check, not a stylesheet check.

The partial reads `contact` and `accounts` from the template context, not
from the shell model. Those come from `contact_context()`, which the contact
route builds — and the properties panel is included by `base.html`, so it
inherits the same context. An `{% include %}` inside a template that extends
another sees the outer context, but it does **not** see the outer template's
`{% from ... import ... %}`: the partial imports `default_avatar` for itself.

---

## A window that does not scroll has no bottom to reach

The shell is exactly one viewport tall: the chrome is fixed and the columns
scroll inside it. That makes the *unit* the whole argument.

`100vh` is the height of the window with the browser's own bars out of the
way — on a phone that is taller than the part of the screen anyone can see.
The status bar along the bottom therefore sat below the fold, and because the
document does not scroll, nothing could bring it up. `dvh` is the height
actually on screen.

Both `shell.css` and `critical.css` declare it, and `critical.css` is not
optional here: it paints the first frame, and a shell that is a different
height once the deferred sheet arrives is a shell that jumps. The `vh` goes
beneath the `dvh` as the fallback for engines that do not know the unit.

### A rule written earlier in a sheet is not a rule

`shell.css` declares `.shell-palette-trigger` in the command palette
section, which is *after* the frame. A mobile override of it written in the
frame's media query is overridden by the later declaration, and the change
silently does not happen — the same trap as `critical.css` out-ranking
`shell.css`, one level down.

The mobile rules therefore live at the **end** of the sheet, in a section of
their own, where nothing can follow them.

### A button that opens nothing is worse than no button

Below 1180px the properties panel is `display: none`. `#shell-toggle-right`
still changed a body class that has no effect at that width — and on a phone
it was the button that pushed the topbar onto a second row once the icon
buttons grew.

A control goes where its subject goes. The button is hidden at the same width
as the panel, and the contract (`TestTheThumb`) checks the two widths
together.

### A mouse does not care how small a thing is

The chrome was drawn for a mouse: 26px icon buttons, 12px marks, 19px links,
10px type. A finger lands on a target rather than on a pixel.

The house already measures a target at 44px — `base.css` holds `.btn` and
`.theme-toggle` to it — and none of the shell chrome had been held to it.

Two techniques are used, and the choice between them matters:

- **Grow the control** where the chrome has room: the icon buttons, the
  chips, the toolbar's button.
- **Grow the hit area** where the chrome does not: the contact addresses,
  the way back from a post, the breadcrumb links. These are inline links, so
  they take `padding` with a matching negative `margin`. The margin box is
  unchanged, so the layout does not move, and the padding box — which is what
  a browser hit-tests — is larger.

The negative margin must match the padding on both sides, or the flow grows
by the difference. With `padding: 7px 0` and `margin: -7px 0` the margin box
is exactly the content height, and the target is 14px taller than the text.

Where two links sit in a column, the gap between them has to grow with the
padding, or the hit areas overlap and the wrong link is taken.

### A field under 16px makes a phone zoom the page

iOS Safari zooms the page the moment a field smaller than 16px is focused.
The subscribe form already kept this rule; the contact form and the
newsletter in the status bar did not.

The rule is the same everywhere: `font-size: 16px` on a phone. The
newsletter in the status bar needed its height growing with it, which is
why the bar is a little taller there.

### A `#` drawn on hover is an invisible target on a phone

The heading anchor copies a section's link, and it appears on hover. A phone
has no hover, so it was an invisible target in the middle of a paragraph —
present in the accessibility tree, hit-testable, and never seen.

On a phone it carries a permanent, faint mark instead.

---

## The weight of a page (2026-11-16)

A round of measuring rather than guessing. Four things were wrong, and one
that looked wrong was not.

### A preload that names another URL is a second copy of the file

The bundled fonts are declared in `base.css` with a plain relative path, and
the preload named the same file with a content hash. The browser does not
care that the two are the same file: the query string is part of the cache
key, so the font was downloaded twice, and the copy the preload fetched was
never the one that was painted.

The preload now names the path the stylesheet names — `FontFamily.preload_url`
calls `vite_static_path()` from `app/vite.py`, which is `vite_asset()` without
the hash. Fifty kilobytes and two requests, on every cold load.

`vite_asset()` is right for the stylesheets and the scripts: their URL is the
only thing that changes when the file does. A font is named by the
stylesheet that declares it, and the stylesheet's URL is not the font's URL.

### An element at zero opacity is not painted at all

This one looked like a CSS problem and was not. The home page's largest
contentful paint was 572ms, and the headline was the element it named — a
headline that had arrived at the first frame.

The cause was the arrival. `fadeInUp` began at `opacity: 0`, and an element
at zero opacity is not painted, so the browser had no candidate for the
page's largest content until the fade was nearly over. The paint it was
waiting for was the one it had been given at the first frame.

Two things were tried and only one is the answer:

- Injecting `animation: none` at `DOMContentLoaded` changed nothing. The
  animation had already started, and the browser was already tracking the
  element's repaints. **A late override is not an override.**
- `prefers-reduced-motion: reduce`, which the stylesheet already honours,
  took the paint from 572ms to 66ms. That is the honest experiment: it
  applies from the first frame.

The fix is a first keyframe that starts from an opacity the reader can see.
The fade is still there; it does not begin from nothing. Every public page's
largest contentful paint is now its first paint.

### gzip cannot stream, so gzip was not offered

Every static file is served as a stream, and `flask-compress` leaves gzip out
of the streaming algorithms: gzip cannot stream a file whose length is not yet
known. So a client offering only gzip — Safari before 16.4, curl, some
proxies — was handed the whole stylesheet uncompressed, while a client
offering brotli got an eighth of it.

`app/__init__.py` sets `COMPRESS_ALGORITHM_STREAMING` to the list of what the
machine can actually compress with, before `compress.init_app(app)` runs —
the extension reads its configuration when it is initialised, so a setting
made afterwards is not read.

### A page carried a parser it had no use for

The editor's live preview posts to `/admin/preview-markdown` and the server
answers it, so the markdown parser in the browser has nothing to do. It was
loaded on every public page anyway.

`marked-wrapper.js` has no importers, and the preview is server-side. Both
templates dropped the script tag.

### The modules were grouped by hand, not by the glob

`import.meta.glob` gives every module a chunk of its own, so a public page
asked for eighteen of them. `vite.config.js` now groups them by who asks for
them, and a public page asks for five files.

The build is a build artefact and is not committed, so `npm run build` has to
be run before the change is visible. The manifest changes with it: a module
inside a group has no entry of its own any more, only the group's chunk. One
contract read `manifest["js/shared/utils.js"]` and had to be rewritten
against the group's chunk.

### The classic layout's stylesheet is load-bearing in the shell

`layout.css` looks like the classic layout's stylesheet, and twenty-seven of
its thirty-nine classes are that layout's alone — so it was the obvious
candidate for dropping from the shell's pages, which would have saved
thirteen kilobytes.

It was not dropped, because dropping it changes the picture: the shell's top
bar, its search field, the links in it and the mobile menu's scrim are
declared there. The pixel diff said so before anything was edited.

**Measure the sheet before you drop it.** "Twenty-seven of its classes are
unused" is not the same as "it changes nothing".

### A test that flips on a two-millisecond window is a bad test

The AI assist test in `tests/e2e/test_ai_assist.py` was failing about half
the time, and it was not the code under test.

It wrote the saved draft onto the editor's own page, with a one-shot dialog
handler waiting for the editor's prompt. The editor starts when its chunk
arrives, about twenty-five milliseconds after the navigation — and the test
wrote the draft as soon as the page had loaded. If the editor started first,
there was no prompt on that page and the next one was answered. If the editor
started second, it found the draft, raised a prompt, and **that** prompt took
the handler, so the prompt on the next page was dismissed by default and the
draft was not restored.

The window was two or three milliseconds wide. Anything that moved the
editor's start by a millisecond moved the coin.

The fix is not to hold the editor's start still — it is to stop asking the
test to win a coin. The draft is now written on a page with no editor on it,
so the editor asks exactly once, when it is next opened.

**Measure the thing the test depends on before you blame the test.** The
editor's ready time was the same before and after the change that appeared
to break it: twenty-three milliseconds against twenty-four.

---

## The arrival of every panel (2026-11-16)

A round about the arrival: the fade and lift a page makes as it comes into
place. It was asked for as a bug — the load animation worked on some panels
and not others, and on some pages and not others — and the cause was that the
arrival belonged to the templates rather than to the shell.

### A panel that holds no marked block never moves

`.animate-in` is the arrival, and a template asked for it by putting the
class on a block. That made the arrival a property of the content rather
than of the frame, and the frame is what the reader sees first.

Measured, frame by frame, on every public page:

| Page | Document column | Navigator | Properties panel |
|---|---|---|---|
| home | ✓ | ✗ | ✓ (the shortlist's cards) |
| a post | ✓ | ✗ | ✗ |
| a project | ✗ | ✗ | ✗ |
| contact | ✓ | ✗ | ✗ |
| about | ✗ | ✗ | ✗ |
| log in | ✗ | ✗ | ✗ |

The navigator never moved, because no template marks it. The properties panel
moved only on the home page, because the only thing inside it that carried
the class was the shortlist's cards. The about page and the log-in page said
nothing at all.

The arrival is the shell's now. The navigator's entries carry it and the
sheet owns their stagger; the properties panel's blocks carry it, in the
order they are read; and the page's own block carries it, on every page. A
block belongs to one panel and arrives once.

### An arrival that arrives twice is not an arrival

`.animate-in` was declared in `base.css`, and every public page loads that
sheet deferred — `media="print"`, switched to `all` when the file arrives.
The browser does not wait for it.

So on a slow connection the page was painted in full, and then the sheet
arrived and the animation began: the page jumped back to the first keyframe
and faded in a second time. Measured by delaying `base.css` by nine hundred
milliseconds, the article sat at full opacity for nine hundred milliseconds
and then dropped to 0.38 and faded in again.

The arrival is declared in `critical.css` now, which the browser waits for.
The measurement after the change: the article is already fading at the first
sample, and it never jumps.

**An arrival must be in force before the first paint.** A sheet that paints
later cannot own a motion that has to happen at the first paint.

### An entry that lifts draws its spine out of line

The portfolio's rows fade rather than slide, because a row is a line in a
table and a line that slides leaves its border behind. The navigator's
entries have the same problem for the same reason: each entry carries a
spine — a `::before` border — drawn against its neighbour. A lifted entry
would draw its spine out of line with the entries around it, and forty-one
entries lifting at once would draw a ragged tree.

So the entries fade through their own `shell-tree-in` keyframe, and the sheet
that owns them says so.

### A contract that cannot fail is not a contract

The first version of the test that checks every panel arrives passed with
the bug reintroduced. It found the document column's closing tag by looking
for the next `</aside>`, and the properties panel is an `<aside>` that comes
*after* the document column — so the column's region swallowed the panel
after it, and the panel's arrival satisfied the column's assertion.

The closing tag is now named rather than guessed. The test fails when the
about page loses its arrival and when the navigator's entries lose theirs,
which is the point of writing it.

---

## The pixel skin (2026-11-16)

### A theme cannot make a corner square

The site has fifty-four palettes and a backdrop system and a font registry,
and none of them could produce a pixel-art look. A theme is a palette: it
changes what colour the chrome is. It cannot turn a 4px radius into a 0px
one, cannot remove a `backdrop-filter`, cannot swap a stroked icon for a
sprite and cannot change an easing function.

The first attempt at the pixel look was to add a "pixel" theme to the
catalogue. That would have produced a cyan-and-magenta site that was still
soft: a rounded, blurred, smoothly animated site in pixel colours. A colour
scheme wearing a costume.

The shape needed its own layer, and it needed to be switchable, because the
glass look is the look the site was built towards over several rounds and it
had to remain the default. `SiteSettings.site_skin` carries the choice — a
column rather than a boolean, for the same reason `site_layout` is one — and
`app/static/css/pixel.css` is the layer.

### A skin in a deferred sheet is a skin the reader watches change

Every public sheet except `critical.css` is loaded deferred
(`media="print"`, switched to `all` when the file arrives). A deferred
sheet is not in force at the first paint.

A skin in a deferred sheet would therefore have shown the reader the glass
chrome and then changed it under them: the rounded panes would square off,
the blur would go, the icons would redraw. The skin's sheet is loaded with
`media="screen"` and is linked **last** in the document, because a
stylesheet's place in the cascade is its place in the document and not the
order it happens to arrive in.

The scope is stated on every rule — `.public-shell.pixel-skin` — rather than
on the sheet. A sheet-level scope would be one forgotten brace away from
reaching the classic layout, and the classic layout is the blog's own
chrome and is not the skin's business.

### Nothing in the skin is round, and nothing in it eases

The radius tokens (`--radius`, `--radius-lg`, `--radius-sm`) are the site's
only source of rounded corners, so zeroing them under the skin is the whole
of it for the panels that are built out of them.

It is not the whole of it. The stylesheets also declare radii with literal
values — `4px` on the tree's entries and the icon buttons, `50%` on the
shell's dots and the search clear button — and those are not reachable
through a token. A computed-style audit of the rendered shell found
twenty-five of them, one blur, two soft shadows and ten eased transitions
that the token override had not reached.

The skin now says so in one rule each: `border-radius: 0` for everything
under it, and `transition-timing-function: steps(3, end)` for everything
under it. Both are marked `!important`, because in this skin the shape is
not a suggestion and a future rule that rounds one corner by accident should
not be able to. The audit is now clean on all five public pages: no radius,
no blur, no soft shadow, no eased transition.

### A face set on a wrapper is a face set on everything inside it

The properties panel's heading and the paragraph that describes the page
share a wrapper, `.shell-properties-title`. The display face was first set
on the wrapper, and the description inherited it — a paragraph of running
text set in a display face it was never meant to be set in.

The face is set on the heading itself now. A face set on a wrapper reaches
everything in the wrapper, and a wrapper is not a heading.

### The prose is not the skin's

The prose's typography is owned by `base.css` alone, so that the admin's
live preview and the published page are set the same way. A rule that
reaches `.prose` from the skin would give the published page a face the
preview does not have.

The skin dresses the display type — the page's headline, the post's title,
the section headings, the brand, the panel's heading — and the running text
keeps the site's own face. A body set in an eight-pixel bitmap is
unreadable, and the body is the reason the site exists.

### A sprite scaled off its grid lands its edges between pixels

The skin's glyphs are drawn by hand on a sixteen-by-sixteen grid. The shell
draws its icons at thirteen pixels, and thirteen is not a multiple of
sixteen: a sprite scaled to a size that is not a whole multiple of its grid
lands its edges between pixels, and the edges are the whole point of a pixel
sprite.

The glyphs are drawn at sixteen pixels and shown at sixteen pixels, and the
tree's icon column was widened to match.

The sprite is inline (`app/templates/shell/_pixel_icons.html`) rather than a
file: the navigator draws forty-one glyphs on one page, and an inline sprite
costs one definition and no second request.

The GitHub mark and the RSS mark are not redrawn. A brand mark is not the
site's to redraw.

## The name on a post (2026-11-23)

### A byline that says "admin" is a bug in the data, not in the template

`resolve_author()` prefers the post's assigned user. A user with an empty
`display_name` resolves to their username, so every post assigned to the
local administrator was published under the byline "admin" while the posts
that fall back to the config author said "David Bowman". The template was
right; the profile was empty.

`scripts/dev_ensure_admin.py` now gives the local administrator the site's
author name (`AUTHOR_NAME`) when the profile carries no display name, so the
byline survives a fresh database. The `users` table is dev-time state and the
database is git-ignored, so the fix lives in the script that rebuilds it.

### The username stays in the URL

`/author/admin` keeps its slug. A display name is a label; the slug is the
identifier the database stores, and renaming the label does not move the
profile.

## The About page is written once (2026-11-23)

The About page used to seed as `# About\n\nThis is the about page.` while
`page.html` already prints `<h1>{{ page.title }}</h1>`, so a seeded database
rendered the title twice. The body now carries the site's own copy and no
heading of its own, and `app/cli.py` holds that copy in `ABOUT_PAGE_BODY` so a
seeded database and a hand-written one say the same thing.

The copy counts the projects in prose — thirty-five of them, thirty in Rust
and five in Python — so that number has to be corrected when the inventory
changes.

### The seed leaves the sample posts as drafts

`flask seed` writes the "Sample Post N" rows as drafts unless `--published`
is passed. The published copies that had accumulated on the site were
unpublished rather than deleted: the rows stay, the site stops showing them,
and the decision is reversible.

## The Aurora skin (2026-12-09)

### The colour is in the room, not on the furniture

Glass frosts a picture behind it, Pixel paints a backdrop, Lucid hangs a
photograph behind the chrome. Aurora paints no picture at all: three soft
washes — violet, magenta, rose — over a deep indigo ground, drawn on the
shell's own pseudo-element so that the ground runs the whole width of the
window and the panes are glass laid over it. The colour is therefore in
the room rather than on the furniture, and it shifts across the window
the way a real one does.

### One sheet, two grounds

A theme is a palette; a skin is a sheet. Aurora's sheet carries both of
its schemes — the deep indigo ground and the paper ground — so the skin
is a complete design system rather than a recolouring of the active
theme. The light variant is declared under
`[data-color-scheme="light"]`, the same pattern `lucid.css` uses, so the
skin follows the site's colour-scheme toggle rather than fighting it.

### A missing cover is said with type

A post with no picture was given an empty band with a grey placeholder
standing in it, and in the light scheme that band faded to a dark grey
because the ground behind it was dark-only. A post that has a picture
keeps a band, and the title sits on the page's own ground so that it
reads over the photograph in either scheme. A post with no picture is now
given a head panel instead: the name, the facts, and a rule of light
along the top.

### The marks are the skin's own

The chrome's glyphs come from `shell/_aurora_icons.html` — a sprite drawn
by hand on a twenty-four pixel grid with round caps and round joins,
twenty-five glyphs. It is the soft end of the site's skins: Lucid's are
square with mitred joins, the pixel set's are whole blocks on a sixteen
pixel grid. A mark borrowed from another skin brings another system's
geometry with it.

## The Ember skin (2026-12-09)

### The chrome is matte, and that is the whole difference

Glass frosts what is behind it, Pixel paints a backdrop, Lucid hangs a
photograph behind a frame, Aurora carries light through a film. Ember has
no film at all. The panes are solid warm darks, and the seam between two
of them is a hairline of bronze rather than a frozen one. One declaration
does the work: `--glass-surface` is given the plate colour and
`--glass-blur` is `none`, so every pane built out of those tokens comes
out matte without a rule of its own.

That is the site's third pane material, after glass and Aurora's glass,
and it is worth knowing that the house test on the glass tokens passes
with an opaque value: `TestTheGlass` asserts the declaration, not the
transparency.

### One warm light

Aurora lays three washes of violet and rose over its ground. Ember lays
one — an ember at the top right — and a low brass counter-glow to the
left. The accent is a flat fill and the plates are flat fills; the only
gradient in the sheet is the scrim that fades a post's cover photograph
into the ground.

### The marks are drawn, not moulded

Every mark in the sprite is drawn with butt caps and mitred joins, and the
brand mark is cut at a single corner with a five-pixel chamfer. The sprite
is the squared end of the site's skins: Aurora's are round, the pixel
set's are whole blocks on a sixteen pixel grid. A mark borrowed from
another skin brings another system's geometry with it.

## The Cobalt skin (2026-12-09)

### The chrome is tinted, and that is the whole difference

Glass frosts what is behind it, Pixel paints a backdrop, Lucid hangs a
photograph behind a frame, Aurora carries light through a neutral film,
Ember has no film at all. Cobalt's film is *tinted*: `--glass-surface` is
the panel colour held back to seventy-eight per cent, and `--glass-blur`
is `blur(24px) saturate(150%)`, so a pane built out of the glass tokens
comes out as a laminate of the site's own azure rather than as a neutral
frost.

The saturation in the blur is the part worth remembering. A pane that only
blurs is a pane of frosted glass; a pane that blurs *and* saturates
carries the colour of what is behind it more strongly, and that is what
makes the chrome read as one blue system rather than as glass laid over a
coloured page. The seam between two panes is a hairline of azure rather
than a frozen one.

This is the site's fourth pane material, after glass, Aurora's glass and
Ember's matte plate, and it is the only one whose film carries a colour of
its own.

### One blue light, ruled like a drafting table

The other skins paint their grounds with light alone — Aurora's three
washes, Ember's one ember and a brass counter-glow. Cobalt's ground is
*ruled*: a fine blueprint grid runs under the whole window, with an azure
wash above it and a teal counter-glow below.

The grid is the skin's signature and its one risk. A grid that is too
strong turns the page into graph paper. It sits at six per cent of the
azure on the dark ground and seven per cent on the paper one, which is
the point at which it reads as a drafting table rather than as a texture
competing with the text. It is light, it sits behind the chrome, and it is
never behind a paragraph of prose.

### The marks are filled

The sprite in `shell/_cobalt_icons.html` is drawn on a twenty-four pixel
grid as solid filled silhouettes: no strokes, no round caps, no
primitives beyond paths, and the holes are cut with `fill-rule="evenodd"`
rather than with a second shape. A filled mass at sixteen pixels reads
more surely than a stroked one, and that is the whole reason the set does
not look like Lucid's or Aurora's.

One flaw was caught in review and is worth recording: `cb-cat-web` was
drawn evenodd-inverted, so its bars came out as slots rather than as
bars. It was redrawn as a frame with three solid bars.

### The film is dense enough to hold its contrast

A tinted film is a tint over a ground, so the contrast of the ink on it
is the contrast of the ink over the *composite*, not over the panel
colour. The film was measured rather than assumed: the darkest ink on it
measures 5.59:1 on the dark ground and 5.88:1 on the light one, and the
accent's text clears 8.14:1 and 6.37:1. The category hues were checked
against both grounds, and the chip tint was held at twelve per cent — a
point higher and the darker categories fall under the AA floor.

The light scheme's drawer scrim is lighter than the dark one's, at forty
per cent rather than sixty-six. The drawer pane is translucent, so the
scrim comes through the pane itself, and a heavy veil behind a pale film
turns the drawer grey.

Two decisions came out of the same measuring. A filled control paints
`var(--accent)` rather than a raw colour, because the accent is stepped
in each ground — the bright azure on the navy, the deep azure on the
paper — and a rule that filled with the bright azure in both grounds put
white ink on it in the light one, at 3.88:1. And the breadcrumb is the
house's: the house gives the trail the caption role, and a skin that
lowered it to the dim role would have put it under the floor wherever the
azure wash is strongest.

## The Basalt skin (2026-12-09)

The eighth skin, and the first one whose ground is a *material* rather
than a light. Every skin before it painted its ground with washes, glows,
a grain, a ruled grid or a wallpaper. Basalt weaves it: two crossing
diagonal repeats, cut like a carbon panel, with a green bloom above and a
steel bloom below.

The material is the interesting decision. The house had four pane
materials by then — glass frosts in a neutral grey, Aurora's glass carries
violet and rose, Cobalt's laminate carries blue and *saturates* it, and
Ember has no film at all. Basalt's film is graphite smoked over the weave,
and its blur carries a `saturate(86%)`: it takes the colour *out*. So a
pane built out of the glass tokens comes out as carbon seen through smoke.

The chrome speaks in one voice. IBM Plex Mono is the one face no other skin
wears — Lucid speaks in JetBrains Mono, Aurora in JetBrains Mono, Ember in
IBM Plex Sans, Cobalt in Atkinson Hyperlegible — so the whole chrome is set
as a machine stencil. The reading column keeps the house's own face, which
is the point: a paragraph is the house's to set, and the skin dresses the
shell rather than the prose. That is why the sheet does not declare
`--font-sans` at all.

The marks are **exploded assemblies**: a machine part taken apart into two
to five solid straight-edged pieces, with air between them. No strokes, no
curves, no primitives beyond paths. That grammar is the skin's own, and
the contract enforces it: every symbol in the sprite but the GitHub mark
must have at least two paths, and no path in them may carry a curve. The
GitHub mark is the shared brand silhouette — a logo is not a skin's to
reinvent — and it is the one documented exception.

The accent follows the house rule without exception: a filled control
paints `var(--accent)` and never a raw colour, because the accent is
stepped in each ground — machine green on the carbon, deep green on the
concrete. The light ground needed one correction during the build: the
amber category hue sat at 4.53:1 on its own twelve-per-cent tint, so it
was deepened until every category cleared the floor.

## The Meridian skin (2026-12-10)

The ninth skin, and the answer to "the same sort of layout as Aurora, but
not the same skin". Meridian keeps Aurora's grammar — soft washes, glass
panes, one gradient doing the work that a palette of loud colours would
do badly, three voices of type — and changes everything that makes a skin
recognisable: the ground is a deep petrol rather than an indigo, the
light in it is one warm sun in the corner rather than three violet
washes, the gradient runs gold to aqua to seafoam rather than violet to
magenta to rose, and the marks are drawn twice over instead of in pure
stroke.

The interesting decision is the grammar of the marks. Every closed shape
in `shell/_meridian_icons.html` carries a faint fill of its own colour
under a firm outline, and an open line is only ever a line — a mark drawn
twice, once in shadow and once in light, the way a piece of glass
furniture looks when the room is behind it. That vocabulary is the
skin's own: glass has no sprite at all, the pixel skins draw whole
pixels, Lucid cuts its corners, Aurora is round stroke, Ember is drafted
and Basalt is exploded. The GitHub mark keeps the shared house path, but
it is drawn twice like everything else, because a solid silhouette at
sixteen pixels is a blob.

The warm seam is the small thing that gives the skin its name. The house
lights the top edge of a pane with neutral white; Meridian lights it with
gold, faintly, on the theory that a pane knows where the sun is. The
`--glass-lip` token stays neutral, because the navigator and the
properties panel use that token as a shadow down a side, and a warm edge
there would read as a spine.

The gradient is used four times — the brand mark, the primary button, the
chosen chip and the subscribe button — and never behind a paragraph. The
ink over it is the ink of the ground: dark on the bright sunrise of the
dark scheme, white on the deep water of the light one. Both clear the AA
floor, and the contract test checks both.

The skin was verified in the browser before it was committed: the
projects directory and a post in both grounds, the command palette, and a
390-pixel viewport with the navigator drawer open. The mobile check was
rendered with Playwright rather than the in-app browser, because that
browser's viewport is fixed.

---

## The skin preview (2026-12-10)

The skin picker carries a selector and a preview toggle; any skin in
`SITE_SKINS` can be worn without saving it. Four things are worth knowing
before it is touched.

**A preview is worn, not saved.** `site_skin` is not changed by it. The
preview lives in the session — `session["skin_preview"]` — and the context
processor wears that skin for that session in place of the saved one. The row
in `site_settings` is untouched, which is why the site's own skin and the
skin a visitor sees can be different at the same moment.

**The link is signed.** `app/services/skin_preview.py` signs the skin and
the expiry with the application's secret key, the same shape as the post
preview links in `app/routes/admin/posts/manage.py`. A link that does not
check out is answered with a 404 rather than with the skin, and the link
lives two hours.

**The stop is in the chrome.** The status bar carries the chip
(`PREVIEW: <SKIN>`) and the **Stop** button, which posts to
`/preview/skin/stop`. A preview only the operator can see is not a demo; a
preview a reader cannot leave is a trap.

**The chip owns the bar when room is short.** The status bar switches to two
tracks at 1180px and drops its closing line below 1440px while a preview is
on; below 900px the chip takes the left side with only the feed link beside
it, and its label ellipsizes rather than pushing the Stop button under
another item. The bar's two-track rule must name `.public-shell
.shell-statusbar` so it outranks the `1fr auto 1fr` rule in
`critical.css`.

The stop ends the preview for that session. The link itself keeps working
until it expires, because the signature is stateless and the token is not on
a list to be struck from. A link that could be revoked would need a record
on the server, and a preview that lasts two hours does not need one.

Turning the toggle on in the admin wears the skin in the operator's own
browser at once and mints the link at the same time, so the link the
operator opens is the link they are already in.

## The Glacier skin (2026-12-10)

The tenth skin, and the answer to "the same sort of layout as Aurora, but
not the same skin" a second time. Glacier keeps Aurora's grammar again —
soft washes over a deep ground, glass panes, one gradient doing the work
that a palette of loud colours would do badly, three voices of type — and
changes everything that makes a skin recognisable: the ground is an abyss
blue rather than an indigo, the light in it is cold rather than violet,
the gradient runs frost to ice to melt rather than violet to magenta to
rose, and the marks are a line and its own echo rather than pure stroke.

The vocabulary of the marks is the interesting decision. Every glyph in
`shell/_glacier_icons.html` is drawn twice: once hard, and once a pixel
and a fraction away at a fraction of the opacity, the way a prism splits
one line into two. The geometry is authored once, in `<defs>`, and every
symbol draws it twice with two `<use>` elements, so the doubling is
structural rather than copied — a mark cannot drift out of agreement with
its own echo. That vocabulary is the skin's own: glass has no sprite at
all, the pixel skins draw whole pixels, Lucid cuts its corners, Aurora is
round stroke, Ember is drafted, Basalt is exploded and Meridian is
duotone.

The cold seam is the small thing that gives the skin its feel. The house
lights the top edge of a pane with neutral white; Glacier lights it with
frost, faintly, on the theory that the light in this room comes through
ice. The `--glass-lip` token stays neutral, because the navigator and the
properties panel use that token as a shadow down a side, and a bright
edge there would read as a spine.

The gradient is used four times — the brand mark, the primary button, the
chosen chip and the subscribe button — and never behind a paragraph. Both
schemes keep the gradient inside one brightness band, so a single ink
(`--text-on-accent`) clears the AA floor on every stop of it: near-black on
the bright ice of the dark scheme, white on the deep water of the light
one. The contract test checks both.

The skin was verified in the browser before it was committed: the ground
in both schemes, the chrome, the doubled marks in the toolbar chips, and
the command palette.

## The Cardinal skin (2026-12-10)

The eleventh skin, and the first red one. Cardinal keeps Aurora's grammar
for the third time — soft washes over a deep ground, glass panes, one
gradient doing the work that a palette of loud colours would do badly,
three voices of type — and changes everything that makes a skin
recognisable: the ground is a blackened oxblood rather than an indigo, the
light in it is hot rather than violet, the gradient runs from the brightest
red through the signal to the deep scarlet rather than violet to magenta to
rose, and the marks are a line inside a line rather than pure stroke.

The vocabulary of the marks is the interesting decision, and it is the
hardest one to find, because the house has already spent the obvious
devices. Glass has no sprite, the pixel skins draw whole pixels, Lucid
cuts its corners, Aurora is round stroke, Ember is drafted with mitred
corners, Basalt is a machine part taken apart, Meridian is a faint fill
under a firm outline and Glacier is a line with its own echo beside it.
Glacier's echo is offset; Cardinal's is concentric. Every glyph in
`shell/_cardinal_icons.html` is drawn twice **in the same place**: once as
a sleeve, a stroke of some weight taken down to a fraction of its opacity,
and once as the filament inside it, a hairline at full strength. The reader
sees the casing and the current at once, in one mark. The geometry is
authored once, in `<defs>`, and every symbol draws it twice with two
`<use>` elements, so the doubling is structural rather than copied — a
mark cannot drift out of agreement with its own filament. The joints are
round, because a sheath that joins with a corner reads as a broken wire.

The hot seam is the small thing that gives the skin its feel. The house
lights the top edge of a pane with neutral white; Cardinal lights it with
the red of the ground's own light, faintly, on the theory that this room
is lit from behind and a pane knows what is on the other side of it. The
`--glass-lip` token stays neutral, because the navigator and the properties
panel use that token as a shadow down a side, and a bright edge there would
read as a spine.

The gradient is used four times — the brand mark, the primary button, the
chosen chip and the subscribe button — and never behind a paragraph. Both
schemes keep the gradient inside one brightness band, so a single ink
(`--text-on-accent`) clears the AA floor on every stop of it: near-black on
the hot gradient of the dark scheme, white on the deepened gradient of the
light one. The contract test checks both.

The skin was verified in the browser before it was committed: the ground
in both schemes, the chrome, the sleeved marks in the toolbar chips, and
the command palette.

## The Verdant skin (2026-12-10)

The twelfth skin, and the first green one. Verdant keeps Aurora's grammar
for the fourth time — soft washes over a deep ground, glass panes, one
gradient doing the work that a palette of loud colours would do badly,
three voices of type — and changes everything that makes a skin
recognisable: the ground is a deep pine rather than an indigo, the light
in it is green rather than violet, the gradient runs from a young bright
leaf through the green to the deep shade at the root rather than violet to
magenta to rose, and the marks are a trace that ends in a pad rather than
pure stroke.

The vocabulary of the marks is the interesting decision, and it is the
hardest one to find, because the house has already spent the obvious
devices. Glass has no sprite, the pixel skins draw whole pixels, Lucid
cuts its corners, Aurora is round stroke, Ember is drafted with mitred
corners, Basalt is a machine part taken apart, Meridian is a faint fill
under a firm outline, Glacier is a line with its own echo beside it and
Cardinal is a sleeve with the filament inside it. Verdant's is neither a
doubling nor an echo: every glyph in `shell/_verdant_icons.html` is a
single trace drawn once, in one weight, in straight runs joined at right
angles, and it terminates in a solid disc — the pad, the way a copper
trace ends in a land pad. The geometry is authored once, in the sprite,
and each symbol draws it with a single `<use>` element, so the mark is
structural rather than copied. The joints are round, because a trace that
joins with a corner reads as a broken wire. The two solid marks the house
allows — the star and the GitHub mark — are the exception, and they carry
no pad.

Basalt already had a green in it — one machine-green signal on a carbon
ground — so the risk was that Verdant would read as Basalt in a warmer
light. It does not, because Basalt's green is a signal on carbon while
Verdant's green is the ground itself, and because the mark languages are
unrelated: a machine part taken apart against a trace on a board.

The green seam is the small thing that gives the skin its feel. The house
lights the top edge of a pane with neutral white; Verdant lights it with
the green of the ground's own light, faintly, on the theory that this room
is lit through leaves and a pane knows what is on the other side of it.
The `--glass-lip` token stays neutral, because the navigator and the
properties panel use that token as a shadow down a side, and a bright edge
there would read as a spine.

The gradient is used four times — the brand mark, the primary button, the
chosen chip and the subscribe button — and never behind a paragraph. Both
schemes keep the gradient inside one brightness band, so a single ink
(`--text-on-accent`) clears the AA floor on every stop of it: near-black on
the bright gradient of the dark scheme, white on the deepened gradient of
the light one. The contract test checks both.

The skin was verified in the browser before it was committed: the ground
in both schemes, the chrome, the padded marks in the toolbar chips, and
the command palette.

## The Citron skin (2026-12-11)

The thirteenth skin, and the first one that prints. Citron breaks the
house's grammar in two places at once: its chrome is card rather than
glass, and its marks are printed twice by two plates that do not line up.

The mark language took the longest to find, because the house has already
spent the obvious devices. Glass has no sprite, the pixel skins draw
whole pixels, Lucid cuts its corners, Aurora is round stroke, Ember is
drafted with mitred corners, Basalt is a machine part taken apart,
Meridian is a faint fill under a firm outline, Glacier is a line with its
own echo beside it, Cardinal is a sleeve with the filament inside it and
Verdant is a single trace that ends in a pad. Four candidates were drawn
and compared in the browser at 16, 32 and 64 pixels on both grounds, and
against a dense strip of them at 16 pixels: a single bold mark, a hairline
second plate, a solid second plate offset, and a solid second plate offset
the other way.

What survived is the solid second plate, offset 2.1 units down and to the
right, and the reason it works is that the second plate is a *different
hue*. The candidates that were dropped all failed for the same reason:
an offset plate in a darker shade of its own colour reads as a drop
shadow, and an offset plate in a paler shade of its own colour reads as
Glacier's echo. A shadow is the same colour and darker; an echo is the
same colour and paler. A misregistered press is the same *mark* in a
different *ink*, and the only way to say that with two flat colours is to
change the hue. The ink is a vermilion against the citron lead on the dark
ground, and the same vermilion deepened against the deep ink on the
paper one; the lead ink is what changes with the ground, not the second.

The mechanics are worth writing down, because they are reusable. The
sprite authors each geometry once, in `<defs>`, as a `<g
id="ct-geom-<name>">`; each `<symbol id="ct-<name>">` then draws that
geometry with two `<use>` elements — the lead plate, and the second plate
carrying `stroke="var(--ct-second, currentColor)"` and
`transform="translate(2.1 2.1)"`. A custom property set on the
instance reaches inside a `<use>`'s shadow tree, so the second plate
picks up the ink of the ground it is printed on without the sprite
knowing anything about it. The solid marks — the star and the GitHub
mark — set `fill="var(--ct-second, currentColor)"` instead, and the RSS
dot inherits its fill per `<use>`, because a filled mark cannot be
recoloured by its stroke.

The chrome is card. The house's glass rules still name `--glass-surface`
and `--glass-blur`, and the skin overrides the *values* of those tokens
rather than the rules: `--glass-surface: var(--ct-card)` and
`--glass-blur: none`. The contract test in `tests/test_css_contracts.py`
binds the rules to the tokens, not the tokens to the rules, so a matte
skin is legitimate — Ember already proved that. The `--glass-lip` token
was repurposed rather than left alone: the house uses it as a lit edge
along the top of a pane, and here it is the press's pressed-in shadow, so
the card reads as pressed rather than as lit.

Two contrast problems only measurement found. The first was the light
ground's `--accent-text`: it is a deep vermilion on bone paper and clears
6.65:1, but the first draft of the palette put it at 2.92:1 because the
ink had been checked against the dark ground's `--ct-stock` rather than
against the paper. The second was `--status-experimental`, which
had been set to the second ink itself — correct for a plate, and wrong
for a word, because a state badge is read as text. It now takes a teal from
outside the pair, which measures 5.63:1 on the card.

The category tier is built to avoid the second ink's hue in each scheme,
which is a rule with a reason behind it: the filter chip's mark wears the
category colour as its lead plate and the second ink as its second plate,
so a category that shared the second ink's hue would print as one blurred
mark instead of two.

The skin was verified in the browser before it was committed: the ground
in both schemes, the chrome, the two-plate marks in the toolbar chips, the
tree navigator and the command palette, and the contrast of every ink that
is read as a word on both grounds.

## The Tidemark skin (2026-12-11)

The fourteenth skin, and the one that draws water. Tidemark breaks the
house's grammar in three places at once: the ground is ruled like a chart
rather than washed like a photograph, the chrome is a panel of stock rather
than a pane of glass, and the marks are cut in half by a waterline rather
than printed twice.

The mark language was the hard part, and for the same reason it was for
Citron: the house had already spent the obvious devices. Aurora is pure
stroke, Ember is mitred drafting, Cobalt uses solid silhouettes, Basalt
takes its machine parts apart, Meridian lays a faint fill under a firm
outline, Glacier draws a line with its echo beside it, Cardinal keeps a
sleeve around the filament, Verdant is a trace that ends in a pad, and
Citron prints two misregistered plates. What was left was to *divide* a
mark rather than to duplicate one.

The cut is the answer. One shape, in one place, drawn once and printed
twice — the upper half in the lead ink, the lower half in the water's
colour. The halves are the same geometry in the same position, so the
mark reads as one drawing that is half dry and half wet. This is
distinct from every device above: a shadow falls away from the mark, an
echo sits beside it, a misregistered plate sits off it, and a sleeve
wraps it. A cut divides it.

The mechanics are worth writing down, because they are reusable and they
are the first use of a clip path in this house's sprites. The geometry is
authored once, in `<defs>`, as a `<g id="tm-geom-<name>">`; two
`<clipPath>`s cut the 24-unit box at its middle, one for the dry half
and one for the wet half; and each `<symbol id="tm-<name>">` draws the
geometry with two `<use>` elements, one carrying each clip:

    <use href="#tm-geom-home" stroke-width="2" clip-path="url(#tm-dry)"/>
    <use href="#tm-geom-home" stroke-width="2" stroke="var(--tm-wet, currentColor)" clip-path="url(#tm-wet)"/>

The dry half takes the mark's own ink — `currentColor`, which the sheet
points at the lead — and the wet half takes `--tm-wet`, which the sheet
declares for the ground the reader is in. A custom property set on the
instance reaches inside a `<use>`'s shadow tree, so the same sprite
prints foam-and-aqua on the deep water and ink-and-aqua on the paper
without the sprite knowing anything about the scheme. The filled marks —
the star and the GitHub mark — carry `fill="var(--tm-wet, currentColor)"`
on the wet half instead, because a filled mark cannot be recoloured by
its stroke.

The palette was chosen to be a hue family nobody else owns. Teal is the
one major hue the other eleven skins leave alone — Meridian's seafoam is
only a gradient stop and Cardinal's oxblood is a red — so tide-water teal
for the ground, bone paper for the light scheme, a sea-foam mint lead and
an aqua that prints below the waterline. The category tier is brass, rust,
slate, aqua and kelp. There is no violet anywhere in it, and the contract
test now audits the sheet for one, which is the right way to keep it that
way: a rule that is checked is a rule that survives.

Two things the house's own contracts caught, both worth knowing. The
first is that the grid on the ground is carried by a token, `--tm-grid`,
rather than written into the rule. The rule then holds
`background-image: ... var(--tm-grid) ...`, and the contract test that
resolves every `var()` the sheet references resolves it correctly; a
literal `linear-gradient` in the rule would have been found by the test's
gradient audit and rejected. The second is that the column seams use
`var(--glass-edge)`, because the house bans a coloured one-sided
`border-left` unless the rule is part of a complete frame — and a
seam between two panes is not a frame.

The wet ink is a plate colour and is designed to be one. It measures
4.79:1 on the dark ground and 4.21:1 on the dark panel, and 3.16:1 on
the light paper and 3.41:1 on the light panel — below the floor for a
word, above the floor for a mark, because it paints the lower half of a
glyph and never a letter. A state badge *is* read as a word, so the state
tier takes its own colours rather than the wet ink, exactly as Citron's
did. The category tier is built to avoid the wet ink's hue for the same
reason, even though Tidemark's filter chips do not wear the category's
colour the way Citron's did — the chip's mark is the category's own
*shape*, printed in the skin's two inks, and the category's colour is the
chip's focus ring and nothing more.

Measured rather than estimated, on the rendered page: the lowest contrast
any text reached on the home page and the projects page, in either ground,
was 4.89:1 in the dark and 5.14:1 in the light. The four state badges
measure 6.59:1, 6.69:1, 5.00:1 and 8.06:1 on the dark panel and 6.08:1,
6.10:1, 6.49:1 and 6.93:1 on the light one. The ink on the gradient
clears 5.40:1 at the gradient's worst stop in the dark and 11.22:1 in
the light.

The skin was verified in the browser before it was committed: the ground
in both schemes, the chart grid, the tide line under the top bar, the
tide gauge at the head of the panels, the waterline cut in the filter
row and in the tree navigator, and the contrast of every ink that is read
as a word on both grounds.

## The Bindery skin (2026-12-11)

The fifteenth skin, and the one that binds a book. Bindery broke the
house's grammar in three places at once: the ground is a near-black board
that none of the other skins owns, the chrome is a board laid on the cover
rather than a pane of glass, and the marks were cut from paper rather than
drawn, duplicated or divided. The marks are no longer cut from paper: the
skin now wears the Tidemark chart mark, cut by a tide line, so that two
skins in the house share one mark language. That is a change of house
grammar, and it is written down here rather than left to be found in a
diff.

The skin was re-inked the same day it went out, and the reason is worth
keeping. It first went out warm — a saddle-leather board, a verdigris lead,
vermilion and brass — and it read as a brown book with orange and yellow
fittings. Brown was the one major ground hue the house had left: teal, navy,
pine, oxblood, indigo, petrol, abyss and espresso are all spoken for,
Ember's ground is an espresso so near black that it reads as black, and
Citron's is a warm ink-black. But a brown ground with brass and vermilion
alongside it is a pairing the house does not want, and the verdict was that
the book should be cool instead. The cover is now a cold morocco, `#0B0C10`;
the ink on it is an azure, `#4FA8F5`; the seal is the coral of a wax stamp,
`#F0637A`; and the fittings are silver, `#C6D1E0`. What no other skin has
is a cold black board with an azure ink on it: Basalt's ground is a cold
carbon too, but under a green ink.

The tooling stays a blind tooling — a diaper of two diagonal rules — but it
is now ruled in a slight grey rather than in an ink: `#8B95A8` at six
percent on the dark cover and `#6B7688` at six percent on the paper, so the
lattice reads as the grain of the board rather than as a pattern drawn on
top of it. Blind tooling carries no metal by definition, so a silver fitting
and a grey lattice turn out to be one idea, which the warm palette never was.

The palette is a category tier of seven distinct hues and a status tier of
four — cyan, coral, periwinkle, jade, pale steel, teal and azure for the
categories, jade, azure, coral and cyan for the states — and none of them
is violet, which `tests/test_css_contracts.py` audits for.

The mark language was the hard part, for the same reason it was for Citron
and Tidemark: the house had already spent the obvious devices. Aurora is
pure stroke, Ember is mitred drafting, Cobalt uses solid silhouettes,
Basalt takes its machine parts apart, Meridian lays a faint fill under a
firm outline, Glacier draws a line with its echo beside it, Cardinal keeps
a sleeve around the filament, Verdant is a trace that ends in a pad, Citron
prints two misregistered plates and Tidemark cuts one shape in half.

What was left at the time was to *assemble* a mark rather than to draw one
or to divide one. A cut-paper mark is two to four flat pieces laid squarely
over one another, with hard edges and no stroke at all, and exactly one
small piece among them carries the seal ink. It read as a shape made of
paper tabs, which was the book's own vocabulary, and it was the one
grammar none of the fourteen used.

That is no longer the grammar. The skin wears the Tidemark chart mark
instead: one drawing, written once in the sprite's `defs` block and printed
twice, the half above the line in the ink of the text and the half below it
in the lead ink. The geometry is the Tidemark skin's own, copied into the
Bindery's namespace — `#bd-geom-*` for the drawings, `#bd-dry` and
`#bd-wet` for the two clips — so the two sprites are the same drawing and
cannot drift apart silently. The house has no other pair of skins that
share a mark language.

The mechanics are worth writing down, because they are reusable. The
geometry is stroke, and every symbol prints it twice: once with the
`#bd-dry` clip and no colour of its own, so it inherits `currentColor` and
takes the ink of the text around it, and once with the `#bd-wet` clip and
`stroke="var(--bd-wet, currentColor)"`, so that the half below the line is
printed in the second ink. The second ink is declared by the sheet and not
by the sprite, so the same sprite prints silver and azure on the cover and
slate and azure on the paper, and `--bd-wet` resolves to the lead ink in
both grounds. The custom property carries a fallback, so a mark stays
legible on a ground that has not declared it. No hex literal appears in
the sprite, and the contract test says so.

The tooling on the ground is carried by a token, `--bd-tooling`, rather
than written into the rule, because a literal `linear-gradient` in the
rule would have been found by the contract test's gradient audit and
rejected; the rule holds `background-image: ... var(--bd-tooling) ...` and
the test resolves it. The column seams use `var(--glass-edge)`, because
the house bans a coloured one-sided `border-left` unless the rule is part
of a complete frame — and a seam between two panes is not a frame.

The one defect worth recording is the brand mark. It is a plate with the
letter "DB" cut into it, and the plate is a different ink in the two
schemes: on the dark board it is the bright silver `#C6D1E0` and the letter
is cut in the deep ink of the cover, but on the paper the plate has to be a
readable deep slate, and a near-black letter cut into that slate measured
3.25:1 — below the floor, and the one thing on the page that a reader of the
light scheme could not read.

The fix is a pair of tokens that turn over together: `--bd-plate` and
`--bd-plate-ink`. On the dark board the plate is the bright silver and the
letter is the deep ink; on the paper the plate is the deep slate and the
letter is the paper's own colour, `#E8EDF4`. The letter now measures
13.04:1 on the dark plate and 5.68:1 on the light one, and the contract test
holds the pair to the text floor in both grounds so it cannot drift back.

The lesson is worth keeping: a skin that reuses one of its own inks as a
*surface* has to own the ink that sits on it as well. The silver is an ink
in one scheme and a plate in the other, and the same word cannot be both.

A second, smaller thing came out of the re-ink, and it is the reason a
re-ink is worth doing rather than a fresh sheet. The dim ink of the light
scheme was `#54637A`, which measured 4.78:1 on the tooled paper — below the
floor, had any word been set on the bare ground of that scheme. It is now
`#4E5D74`, and the dimmest role measures 5.01:1 even on the brightest wash
of the ground.

Measured rather than estimated, on the rendered page: swept across every
text element on the home page and on the projects page, in either ground,
the lowest contrast any text reached was 5.79:1 in the dark and 5.25:1 in
the light, and nothing on either page fell below the 4.5:1 floor. The four
state badges measure 5.79:1, 6.26:1, 6.26:1 and 9.80:1 on the dark boards
and 5.94:1, 5.66:1, 5.72:1 and 5.70:1 on the light ones. The dimmest text
role measures 7.28:1 on the dark board and 6.22:1 on the light one, and on
the brightest wash of the ground it still measures 6.44:1 and 5.01:1.

The skin was verified in the browser before it was committed: the ground in
both schemes, the blind tooling, the headband under the top bar, the silver
tack at the head of the panels, the tide-line marks in the toolbar chips
and in the tree navigator, and the contrast of every ink that is read as a
word on both grounds.

---

## The GitHub stars are a switch, and the switch is off (2026-12-11)

A project carries the number of stars its repository has on GitHub. That
number was drawn in five places: the chip on the project's row in the
projects table, the badge on the card in the "Selected work" shortlist, the
"Stars" fact on the project's own page, the "N stars" line under the
repository link, and the "Stars" order on the projects table. The shell's
properties panel carried a sixth.

The counts are read from GitHub when the projects are synced, so they drift:
a project that was busy last month still wears last month's number. A
number that is out of date is better left off the page than shown, so the
counts are now a switch and the switch is off.

`SiteSettings.show_github_stars` carries the choice. The column is a
boolean rather than a removed column, so the counts stay in the database
and one switch brings them all back. The migration
`add_github_stars_setting_to_sitesettings` adds it with a server default of
false, so an existing site keeps its counts hidden without an operator
action.

**Every place that shows a count asks the same question.** The card, the
chip, the fact, the repository line and the sort button are all behind
`{% if show_github_stars %}`, and the switch is read once per request by
`app/context_processors.py:get_site_settings()`, which exposes it to every
template as `show_github_stars`. The row's `data-portfolio-stars` key is
behind the same switch, because a key that sorts by a number the visitor
cannot see is a puzzle.

**The shell fails closed.** `app/services/shell.py:_stars_are_shown()` reads
the settings itself, because the properties panel is built by a service
rather than by a template. A site whose settings cannot be read shows no
counts. A broken read must not put back a number the owner has turned off.

**The stars order is part of the switch.** The "Stars" chip on the projects
table is offered only while the counts are shown. Sorting by a number that
is not on the page is a mystery, and the script
(`app/static/js/public/shell.js`) keeps the three orders it always had —
the button that chooses between them is what comes and goes.

## The tag chip is a label, and the column keeps its gutter (2026-12-12)

**A tag is a name, and a name is not a target.** The chip carried the
house's 44px minimum, which is a rule about a finger. On a desktop it was
being paid on every chip of every card: the tag block on a card was 96px of
a 300px body, and the row of chips became the loudest thing on the card
while the title they sat under stopped being the first thing read. The chip
is 26px on the desktop now and grows back to 44px where the pointer is
coarse.

**The chip keeps its own line box.** It was inheriting the body's 1.6,
which is for running text, so even the 26px floor did not bind — the chip
came out at 31px. `.tag` now carries `line-height: 1.2`, and the chip's
height is the 26px it says it is.

**The target belongs to the pointer, not to the width.** The rule is
`@media (pointer: coarse)`, not a width breakpoint: a phone gets the big
target whichever way it is held, and a narrow window on a desk does not get
a target it has no finger for. This is the same treatment the Lucid skin
had already given its own chips (`app/static/css/lucid.css`), and the base
rule now says what the skin said.

**The column's gutter is 32px.** At 22px the words on a project page sat
22px from the glass panel beside them and read as part of it. The gutter
is `--shell-gutter`, and the article's margin inside the tile is now that
same token rather than a second number, so every page of the shell keeps
one distance from the panels.

## The suite keeps its media, and the variants land beside the original (2026-12-12)

**The suite was deleting the site's cover art.** The session's application
was built without an upload folder of its own, so `create_app()` resolved
it to `app/static/uploads` — the folder the published posts' cover art
lives in. The suite's database is a fresh temporary one and knows nothing
about that art, so `apply_orphaned_media_cleanup()` found every file in
the folder an orphan and deleted it. A run of the suite emptied
`app/static/uploads/`; the four covers of the published posts went with it
and had to be put back from the originals above the repository.

**The fix is in the environment.** `tests/conftest.py` hands the
session a temporary upload folder and exports it as `UPLOAD_FOLDER` and
`DEVLOG_UPLOADS_DIR`, so every application the suite builds resolves its
media there — including the ones a test builds for itself, which is where
the deletion came from: `tests/test_cli.py` builds an application and
runs the command that cleans up orphaned images, and that application
resolved the folder in the source tree. The configuration file wins over
the environment when it names an uploads folder, so both variables are
exported: the plain one for `app/storage.py`, which falls back to it
outside an application context, and the prefixed one for the loader, which
the environment outranks.

The browser suite is the exception: when it browses a container, the image
it writes has to land in the folder that container serves from, so
`tests/e2e/conftest.py` keeps the application's own folder in that case
and takes a temporary one otherwise.

`tests/conftest.py:cleanup_uploads` cleans the session's folder rather
than the one in the source tree, and it does not ask for the `app`
fixture: several test modules define an `app` of their own with a
function scope, and a session fixture that asked for it would fail with a
scope mismatch.

The storage backend is a process-wide singleton bound to the first
application the process builds, so one binding decides where every test's
media goes. The browser suite binds it to the application it browses and
the unit suite to the one it builds, and the binding the browser suite
leaves behind would send the unit suite's media to the browser suite's
folder — a file written there is not the file the application serves, and
the images of the rendered pages come back as 404s.
`tests/conftest.py:_the_storage_follows_the_application` puts the binding
right before every test, and `app/storage.py:rebind_storage()` is the call
it makes.

**The variants are written beside the original.** `app/tasks.py` read the
folder from the `UPLOAD_FOLDER` environment variable and fell back to the
folder in the source tree, while the application served the images from
its own configured folder. A deployment that keeps its media in a data
directory had its variants written somewhere the site never looked, and the
image that was served was never the one that was resized. The task now
uses the storage backend's own folder.

**The cleanup keeps the variants.** The variants are named after the
image they were made from — `400_photo.jpg` and `400_photo.webp` for
`photo.jpg` — and nothing in the database points at them, so the cleanup
found every variant of every published post an orphan and deleted it. A
variant is kept for as long as the image it was made from is still live,
whether the post names that image as its cover or the body mentions it.

**The invariants are asserted.** `TestTheSuiteKeepsItsOwnMedia` in
`tests/services/test_operations_media.py` says that the session's upload
folder is not the site's, that the storage backend points at the session's
folder, and that an application built inside a test keeps the suite's
media. `TestTheVariantsBelongToTheirImage` says that the variants of a
live image are kept and that the variants of an orphaned image go with it.

## See Also

- [Architecture overview](../../architecture/overview.md) — the authoritative
  system design index
- [App factory and configuration](../../architecture/core/app-factory.md)
- [Data models](../../architecture/core/models.md)
- [API routes](../../architecture/routes/api-routes.md)
- [Operations services](../../architecture/services/operations.md)
- [Operator CLI](../../architecture/deployment/cli.md)

