# Configuration

Configuration is centralized in `config.toml` with environment variable overrides.

## Typed Configuration System

The codebase has a typed configuration system at `app/config/` that provides
structured, validated configuration management. There is no `app/config.py` —
the legacy globals live in `app/config_legacy.py` and are re-exported via
`app/config/__init__.py` for backward compatibility.

Legacy names are resolved through the package-level `__getattr__` and cached in
`app.config`'s module globals; patching `app.config_legacy` after a name's first
read does not change what `app.config` exposes.

### Package Structure

| Module | Purpose |
|--------|---------|
| `app/config/model.py` | 24 frozen dataclasses (`DevLogConfig` + 23 section classes) — the canonical source of truth for every field and its default |
| `app/config/loader.py` | `load_effective_config()` with precedence chain |
| `app/config/paths.py` | Path resolution with source tracking |
| `app/config/validation.py` | Multi-layer validation (schema, security, filesystem, dependencies, compatibility) |
| `app/config/provenance.py` | Source tracking for config values |
| `app/config/secrets.py` | Secret field identification and redaction |
| `app/config/profiles.py` | Deployment profiles (development, native-production, docker-production, minimal, full) |
| `app/config/serialization.py` | TOML/JSON output with redaction |
| `app/config/migration.py` | Config version migration support |

### CLI Commands

The `devlog` CLI provides config management commands:
- `devlog config check` — Validate configuration with multi-layer checks
- `devlog config show` — Display current config (secrets redacted)
- `devlog config explain <field>` — Explain a specific config field
- `devlog config paths` — Show config file resolution paths
- `devlog config init --profile <name>` — Generate config from deployment profile
- `devlog config migrate` — Migrate config to current version

### Configuration Priority

| Priority | Source | Example |
|----------|--------|---------|
| 1 (highest) | Explicit CLI override | `--set site.base_url=...` |
| 2 | Nonblank process environment | `BASE_URL=https://blog.example.com` |
| 3 | Nonblank env-file value | `BASE_URL=https://blog.example.com` |
| 4 | `config.toml` | `posts_per_page = 10` |
| 5 | Default value | `SESSION_LIFETIME_HOURS = 24` |

## Configuration File: `config.toml`

### Structure

```toml
[app]
title = "DevLog"
description = "A developer's blog"
posts_per_page = 10
max_viewed_posts = 100
session_lifetime_hours = 24
session_ip_binding = "warn"
max_upload_size = 10485760  # 10MB
chunked_upload_max_size = 1073741824  # 1GB
...

[admin]
username = "admin"
email = ""  # optional recovery address; existing accounts are not backfilled

[server]
host = "0.0.0.0"
port = 5000
debug = false

[author]
name = "Author Name"
role = "Developer"

[site]
base_url = "http://localhost:5000"
related_posts_count = 3

[email]
smtp_host = "smtp.example.com"
smtp_port = 587
from_address = "noreply@example.com"

[newsletter]
send_time = "08:00"
confirmation_expiry_hours = 1

[search]
provider = "sqlite"  # or "postgresql"
config = {}

[ai]
provider = "openai_compatible"
base_url = "http://127.0.0.1:1234/v1"
model = "" # AI stays unavailable until an operator explicitly sets a model ID.
timeout_seconds = 180
rate_limit_per_user = "" # Unlimited by default; optional Flask-Limiter syntax for a deployment-specific need.
api_key = "" # Must remain blank; use AI_API_KEY in the server environment/.env if needed.
# OpenCode Go: provider = "opencode_go"; use OPENCODE_GO_API_KEY in the server environment/.env.
```

The optional `[ai]` section controls editor-only TL;DR and tag suggestions. A blank model disables AI by default; setting a model explicitly opts in. OpenAI-compatible local endpoints do not require an API key; the key is not accepted from TOML, config validation rejects a nonempty value, effective loading ignores it, and redacted serializers keep environment-provided credentials secret. See [AI authoring](../services/overview.md#optional-ai-authoring) for data-transfer, provider, and rate-limit decisions.

## Configuration Priority

| Priority | Source | Example |
|----------|--------|---------|
| 1 (highest) | Explicit CLI override | `--set site.base_url=...` |
| 2 | Nonblank process environment | `BASE_URL=https://blog.example.com` |
| 3 | Nonblank env-file value | `BASE_URL=https://blog.example.com` |
| 4 | `config.toml` | `posts_per_page = 10` |
| 5 | Default value | `SESSION_LIFETIME_HOURS = 24` |

The precedence is implemented in `_build_section()` in `app/config/loader.py`: for a field
of a named section it prefers the **section-prefixed** key (`APP_TITLE`, `BASE_URL`,
`SMTP_HOST`, `ENABLE_METRICS`, …) over the bare key, and only falls back to the bare key
when the prefixed one is absent. The prefixed keys are what the environment-variable
overrides and the CLI write, so an environment variable or an explicit override really
does beat the value in `config.toml`. Blank process-environment and env-file values are
not overrides: they fall through before type coercion. Required blank secrets remain unset
and still fail the app factory checks. To clear a configured value, edit `config.toml` or
use an explicit CLI override rather than relying on an empty environment value.

Malformed integer values for `database_pool_size`, `database_max_overflow`,
`database_pool_recycle` and `proxy_count` log a warning and fall back to their
dataclass defaults instead of aborting startup.

`DEVLOG_CONFIG` is the canonical config-file path variable; `DEVLOG_CONFIG_FILE` remains
a compatibility alias. An explicit `create_app(config_path=..., env_file=...)` call takes
precedence over discovered paths.

### Secrets in `config.toml`

`config_to_toml()` in `app/config/serialization.py` writes **every** section of the model
— `database`, `redis`, `celery`, `scheduler`, `storage`, `health`, `metrics`, `logging`
and `paths` included — so the file round-trips through `load_effective_config()`.

Secrets never carry their value in the file:

- A **section-level** secret (`email.smtp_password`, `email.smtp_user`,
  `health.check_secret`, `metrics.secret`, `backup.encryption_key`,
  `webhook.encryption_key`, `storage.s3_access_key`, `storage.s3_secret_key`) is written
  as an **empty string**.
- The **top-level** `secret_key` and `admin_password` are **omitted from the file
  entirely** — only `config_version`, `session_cookie_secure`, `proxy_count` and
  `flask_env` are written as top-level scalars.

Every secret is supplied by the environment or the env file.

### _env_str Helper

`app/config_legacy.py:_env_str(key, default="")` reads environment variables and treats empty strings as unset (returns default). Used for env vars where an empty value should fall through to the next option.

### Env Var Fallback Chains

Some settings support multiple env var names with fallback logic:

| Setting | Primary Env Var | Fallback Env Var | Default |
|---------|----------------|------------------|---------|
| Database URI | `SQLALCHEMY_DATABASE_URI` | `DATABASE_URL` | SQLite (`<cwd>/data/devlog.sqlite3`) |
| Cache Redis | `CACHE_REDIS_URL` | `REDIS_URL` | `redis://localhost:6379/0` |
| Celery broker | `CELERY_BROKER_URL` | `REDIS_URL` | `redis://localhost:6379/0` |

This allows standard env var names (`DATABASE_URL`, `CELERY_BROKER_URL`) from platforms like Heroku/Railway to work without additional configuration.

The database URI has a longer chain, resolved by `_resolve_database_uri()` in
`app/config/loader.py`:

1. `database_uri` in `config.toml` (the `[database]` section's `uri`)
2. `SQLALCHEMY_DATABASE_URI`
3. `DATABASE_URL`
4. `DEVLOG_DATABASE_PATH` — a SQLite file path
5. `DEVLOG_DATA_DIR` — a directory; the file is `<data_dir>/devlog.sqlite3`
6. `<cwd>/data/devlog.sqlite3`

`DEVLOG_DATABASE_PATH` therefore outranks `DEVLOG_DATA_DIR`, but **not**
`SQLALCHEMY_DATABASE_URI` or `DATABASE_URL`.

## Key Settings

### Application Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `SECRET_KEY` | `SECRET_KEY` | **required** | Flask session key (min 32 chars) |
| `ADMIN_PASSWORD` | `ADMIN_PASSWORD` | **required** | Admin login password |
| `ADMIN_USERNAME` | `ADMIN_USERNAME` | `admin` | Admin username |
| `ADMIN_EMAIL` | `ADMIN_EMAIL` | (empty) | Admin recovery email; provisioned on bootstrap without overwriting an existing email |
| `POSTS_PER_PAGE` | - | `10` | Posts per page (1-100) |
| `SESSION_LIFETIME_HOURS` | - | `24` | Session timeout |
| `SESSION_IP_BINDING` | - | `warn` | IP binding mode: `off`, `warn`, `enforce` |
| `MAX_UPLOAD_SIZE` | - | `10485760` | Max upload size in bytes |
| `CHUNKED_UPLOAD_MAX_SIZE` | - | `1073741824` | Max total size of a chunked upload in bytes |
| `MAX_VIEWED_POSTS` | - | `100` | Number of recent posts to track for "You've read" feature |
| `TAG_CACHE_TTL_SECONDS` | - | `60` | Cache TTL for tag counts |
| `DASHBOARD_PER_PAGE` | - | `20` | Posts per page in admin dashboard |
| `SUBSCRIBERS_PER_PAGE` | - | `50` | Subscribers per page in admin |
| `MEDIA_PER_PAGE` | - | `50` | Media items per page |
| `MEDIA_MAX_FILES` | - | `1000` | Maximum files in media library |
| `EXPORT_BATCH_SIZE` | - | `500` | Batch size for subscriber exports |
| `FTS_RESULT_LIMIT` | - | `100` | Maximum full-text search results |
| `PREVIEW_TOKEN_EXPIRY_DAYS` | - | `7` | Days until preview token expires |
| `HEALTH_CHECK_SECRET` | `HEALTH_CHECK_SECRET` | (empty) | Secret for health check endpoint |
| `DATA_BACKUP_DIR` | - | `backups` | Directory for backup files |
| `WEBHOOK_TIMEOUT` | - | `10` | Webhook delivery timeout (seconds) |
| `WEBHOOK_ENCRYPTION_KEY` | `WEBHOOK_ENCRYPTION_KEY` | (empty) | Key for webhook secret encryption |
| `COMPRESS_ALGORITHM` | - | `["zstd", "br", "gzip"]` | Supported compression algorithms |
| `SMTP_TIMEOUT` | - | `30` | SMTP connection timeout (seconds) |
| `SEARCH_PROVIDER` | - | `sqlite` | Search provider: `sqlite` or `postgresql` |
| `SEARCH_CONFIG` | - | `{}` | Search provider configuration |

### SESSION_IP_BINDING Modes

| Mode | Behavior |
|------|----------|
| `off` | No IP binding check. Sessions work from any IP address. |
| `warn` | Log a warning if IP address changes, but allow the request. |
| `enforce` | Invalidate the session and redirect to login if IP address changes. |

### Email Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `SMTP_HOST` | - | (from config) | SMTP server |
| `SMTP_PORT` | - | `587` | SMTP port |
| `SMTP_USER` | `SMTP_USER` | (empty) | SMTP username |
| `SMTP_PASSWORD` | `SMTP_PASSWORD` | (empty) | SMTP password |
| `FROM_ADDRESS` | - | (from config) | From email address |

### Newsletter Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `NEWSLETTER_SEND_TIME` | - | `08:00` | Daily send time (HH:MM) |
| `CONFIRMATION_EXPIRY_HOURS` | - | `1` | Subscriber confirmation deadline |
| `NEWSLETTER_MAX_RETRY_ATTEMPTS` | - | `5` | Max send retries |

### Storage Settings

The `[storage]` section of `config.toml` maps onto `StorageConfig` in
`app/config/model.py`. `app/storage.py` resolves the backend through
`_storage_settings()`, which prefers that typed configuration and falls back to
the environment, so `backend = "s3"` in `config.toml` is no longer inert.

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `STORAGE_BACKEND` | `STORAGE_BACKEND` | `local` | `local` or `s3` |
| `S3_BUCKET` | `S3_BUCKET` | - | S3 bucket name |
| `S3_REGION` | `S3_REGION` | `us-east-1` | AWS region |
| `S3_ENDPOINT` | `S3_ENDPOINT` | - | S3-compatible endpoint |
| `S3_ACCESS_KEY` | `S3_ACCESS_KEY` | - | AWS access key |
| `S3_SECRET_KEY` | `S3_SECRET_KEY` | - | AWS secret key |
| `S3_PUBLIC_URL` | `S3_PUBLIC_URL` | - | Custom CDN URL |

### Redis/Cache Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `REDIS_URL` | `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `RATE_LIMIT_STORAGE_URI` | `RATE_LIMIT_STORAGE_URI` | `memory://` (dev) | Rate limit storage |
| `CACHE_REDIS_URL` | `CACHE_REDIS_URL` (falls back to `REDIS_URL`) | `redis://localhost:6379/0` | Cache storage |
| `CELERY_BROKER_URL` | `CELERY_BROKER_URL` (falls back to `REDIS_URL`) | `redis://localhost:6379/0` | Celery broker/backend |

Production rate limiting uses `RATE_LIMIT_STORAGE_URI` when set; otherwise it falls
back to `[redis].cache_url`, then `[redis].url`. Development keeps Flask-Limiter's
in-memory default unless a storage URI is explicitly configured. Compose assigns rate
limiting to Redis database 1 by default.

`[logging].file_enabled` defaults to `false`, so structured logs go to the console. Set
`LOG_FILE_ENABLED=true` or the TOML field to add a `WatchedFileHandler`; configure an
external rotator because the application does not rotate files itself.

### Database Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `SQLALCHEMY_DATABASE_URI` | `SQLALCHEMY_DATABASE_URI` (or `DATABASE_URL`) | `sqlite:///<cwd>/data/devlog.sqlite3` | Database connection URI |

### Security Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `MAX_FAILED_ATTEMPTS` | - | `5` | Login attempts before lockout |
| `LOCKOUT_DURATION_MINUTES` | - | `15` | Account lockout duration |
| `LOGIN_FAILURE_DELAY` | `LOGIN_FAILURE_DELAY` | `0.05` | Delay on failed login (seconds; `app/config_legacy.py` enforces a 0.1s minimum via `max(LOGIN_FAILURE_DELAY, 0.1)`) |
| `TOKEN_ENUMERATION_DELAY` | - | `0.1` | Delay to prevent token enumeration |

### Rate Limits

Rate limits are applied with Flask-Limiter. Public read routes use
`PUBLIC_READ_LIMIT` from `app/middleware/rate_limit.py`; API route modules
define `DEFAULT_LIMIT` and `WRITE_LIMIT` locally (for example,
`app/routes/api/posts.py`). Login routes have no application request limit;
deployments rely on reverse-proxy or WAF limits, while per-account lockout
remains controlled by `MAX_FAILED_ATTEMPTS` and `LOCKOUT_DURATION_MINUTES`.

### Comment Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `COMMENT_MIN_LENGTH` | - | `3` | Minimum comment length |
| `COMMENT_MAX_LENGTH` | - | `5000` | Maximum comment length |
| `COMMENT_RATE_LIMIT_PER_IP` | - | `5 per minute` | Rate limit per IP address |
| `COMMENT_RATE_LIMIT_PER_POST` | - | `3 per minute` | Rate limit per post |
| `COMMENT_NOTIFY_PENDING` | - | `false` | Notify admin of pending comments |
| `COMMENT_SPAM_WORDS` | - | (empty) | Comma-separated spam trigger words |
| `COMMENT_CAPTCHA_PROVIDER` | `COMMENT_CAPTCHA_PROVIDER` | `none` | `none` takes every comment; `altcha` asks the browser for a proof of work |
| `COMMENT_CAPTCHA_SECRET` | `COMMENT_CAPTCHA_SECRET` | (empty) | Signing secret for the challenge; the environment only, never `config.toml` |
| `COMMENT_CAPTCHA_ALGORITHM` | `COMMENT_CAPTCHA_ALGORITHM` | `PBKDF2/SHA-256` | Key derivation the challenge is built on |
| `COMMENT_CAPTCHA_COST` | `COMMENT_CAPTCHA_COST` | `50000` | Rounds of the key derivation that one attempt costs |
| `COMMENT_CAPTCHA_EXPIRY_SECONDS` | `COMMENT_CAPTCHA_EXPIRY_SECONDS` | `600` | How long a challenge stays solvable |

The captcha is off unless a provider is named, and an unknown provider counts
as off. When it is on, the widget, the challenge and the verification all run
on this host: the widget is a vendored file, the challenge is minted by
`GET /captcha/challenge`, and the solution is judged in
`app/services/captcha.py`. The signing secret comes from the environment;
`config.toml` may carry the provider and the difficulty but never the secret
(`security.captcha_secret_in_config_file`).

### Analytics Settings

| Variable | Env Var | Default | Description |
|----------|---------|---------|-------------|
| `ANALYTICS_DAYS_MIN` | - | `7` | Minimum days for analytics range |
| `ANALYTICS_DAYS_MAX` | - | `365` | Maximum days for analytics range |
| `PAGE_VIEW_BUFFER_SIZE` | `PAGE_VIEW_BUFFER_SIZE` | `0` | Buffer size for page view writes |

## Validation

The typed config system provides multi-layer validation via `app/config/validation.py`:
- Schema validation (type checking, required fields, unknown-key policy)
- Security validation (secret strength, production checks)
- Filesystem validation (directory existence, permissions)
- Dependency validation (cross-field requirements)
- Compatibility validation (deprecated settings, migration paths)

In production, a blank `[admin] email` / `ADMIN_EMAIL` produces the
`security.admin_email_missing` warning because password reset and pending
comment notifications need a deliverable administrator address. Bootstrap
provisioning applies the configured email to the first administrator without
overwriting an existing email; existing accounts can be repaired through the
admin user editor or `devlog admin create <username> --update-existing --email
<address>`. The doctor's `admin.email` check warns when no administrator has a
nonblank email.

### Unknown-Key Policy

Unknown keys in `config.toml` are handled with version-aware severity:

| Config Version | Severity | Behavior |
|----------------|----------|----------|
| Unversioned (no `config_version`) | WARNING | Unknown keys produce warnings; config loads successfully |
| `config_version = 1` | ERROR | Unknown keys fail validation |
| `--production` mode | ERROR | Unknown keys always fail regardless of version |

Finding codes:
- `schema.unknown_section` — unrecognized `[section]`
- `schema.unknown_field` — unrecognized field in a known section
- `schema.unknown_top_level_key` — unrecognized top-level key

The schema knows every section the loader reads, and the keys it reads beside them. A `[paths]`
section, and the top-level `secret_key`, `admin_password`, `session_cookie_secure`,
`proxy_count`, `flask_env` and `testing`, are configuration rather than typos; a field the
application has no name for is still an error.

This policy is enforced by `validate_schema(raw_toml, strict=...)` in `app/config/validation.py`. The `strict=True` parameter forces ERROR severity for all unknown keys. Production mode (`validate_all(..., production=True)`) passes `strict=True` automatically.

Unknown keys never silently influence defaults — they are always reported and never consumed by the loader.

## See Also
- [App Factory](app-factory.md) - How config is used
- [Email Infrastructure](../infrastructure/email.md) - Email configuration
- [Storage Infrastructure](../infrastructure/storage.md) - Storage backends
- `tests/config/` - 235 tests for the typed config system

## PathsConfig (Phase F)

The `PathsConfig` section in `app/config/model.py` allows overriding derived filesystem paths via `config.toml` or `DEVLOG_*` env vars. This integrates with the filesystem layout system (`app/filesystem/`) to provide centralized path resolution for all deployment modes.

| Path | Config Key | Env Var | Description |
|------|-----------|---------|-------------|
| Data dir | `paths.data_dir` | `DEVLOG_DATA_DIR` | Base directory for data files |
| Log dir | `paths.log_dir` | `DEVLOG_LOG_DIR` | Log file directory |
| Runtime dir | `paths.runtime_dir` | `DEVLOG_RUNTIME_DIR` | Runtime files (sockets, PID files) |
| Database | `paths.database_path` | `DEVLOG_DATABASE_PATH` | SQLite database file |
| Uploads | `paths.uploads_dir` | `DEVLOG_UPLOADS_DIR` | Uploaded media directory |
| Themes | `paths.themes_dir` | `DEVLOG_THEMES_DIR` | External theme directory |
| Backups | `paths.backups_dir` | `DEVLOG_BACKUPS_DIR` | Backup output directory |
| Exports | `paths.exports_dir` | `DEVLOG_EXPORTS_DIR` | Export output directory |

There is no `paths.data_root` and no `paths.config_dir`; the config file and env file
locations are resolved by `app/config/paths.py`, not by the `[paths]` section. That module
owns both env-file resolution via `resolve_env_file_path()` and loading into the process
environment via `load_env_file_into_environment()`. `run.py` and `app/config_legacy.py`
both use this shared loader, so every entry point starts from the same environment; a
variable already exported in the process environment takes precedence over the file.

See `app/filesystem/layout.py` for the `RuntimePaths` dataclass and `InstallMode` enum. CLI commands: `devlog paths status`, `devlog paths discover-legacy`, `devlog paths migrate`, `devlog paths check`.
