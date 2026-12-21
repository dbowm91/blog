# Managed Deployment (`app/deployment/`)

The layer that renders host-level configuration for native and Docker installations, validates and installs it atomically, tracks the installed files in a managed manifest, detects drift, and drives the service lifecycle. It is reached through `devlog deploy render|install|check`, the top-level `devlog start|stop|restart|status|logs` commands, and the foreground `devlog serve|worker|scheduler` runners. The generated Compose target follows the repository container contract, but the container bundle itself is still owned by `docker-compose.yml`, `nginx/` and the `Dockerfile` (see [Docker](docker.md)).

Everything here is a pure function over a `DeploymentContext` until the install step: renderers turn a context into text, validators inspect that text, the installer writes it to disk, and the drift checker compares installed files against the managed manifest. Renderers never touch the host; only `app/deployment/install.py`, `app/deployment/drift.py` when saving a manifest, and the lifecycle command wrapper touch the host.

## Module Layout

| File | Purpose |
|---|---|
| `app/deployment/__init__.py` | Public re-exports of renderers, validators, error-free compose helpers, install helpers, drift inspection and lifecycle resolvers |
| `app/deployment/model.py` | `DeploymentContext`, `RenderResult`, `validate_deployment_context()` |
| `app/deployment/systemd.py` | `render_web_unit()`, `render_worker_unit()`, `render_scheduler_unit()`, `validate_unit()` |
| `app/deployment/compose.py` | `render_compose()`, `render_compose_env()`, `validate_compose()`, `validate_compose_env()`, `GENERATED_ENV_FILENAME` |
| `app/deployment/proxy.py` | `render_caddyfile()`, `render_nginx_config()`, `validate_caddyfile()`, `validate_nginx_config()` |
| `app/deployment/logrotate.py` | `render_logrotate()` |
| `app/deployment/install.py` | `ManagedFile`, `InstallPlan`, `InstallResult`, `resolve_target_path()`, `plan_installation()`, `execute_installation()`, `atomic_write()`, `backup_file()`, `restore_backups()` |
| `app/deployment/drift.py` | `DriftStatus`, `DriftItem`, `DriftReport`, `ManifestInspection`, `MANIFEST_FILENAME`, `IGNORED_UNMANAGED_NAMES`, `compute_content_hash()`, `check_drift()`, `inspect_managed_manifest()`, `load_managed_manifest()`, `save_managed_manifest()` |
| `app/deployment/lifecycle.py` | `ServiceBackend`, `ServiceStatus`, `LifecycleStatus`, `detect_backend()`, `resolve_install_mode()`, `resolve_installation_metadata()`, `resolve_compose_dir()`, `get_service_status()`, `start_service()`, `stop_service()`, `restart_service()`, `get_logs()`, `run_command()` |

The service wrapper the CLI calls is `app/services/operations/deploy.py`; it owns the `OperationResult` shaping, the validation pipeline, manifest writes and the `deploy_render()` / `deploy_install()` / `deploy_check()` / `lifecycle_*()` entry points. The operator surface is `devlog_cli/commands/deploy.py`, `devlog_cli/commands/lifecycle.py` and `devlog_cli/commands/serve.py`.

## The Deployment Context

`DeploymentContext` is a frozen dataclass in `app/deployment/model.py`. Every renderer takes one and reads nothing else.

| Field | Type | Where it comes from |
|---|---|---|
| `mode` | `InstallMode` | `from_config()` argument; defaults to `InstallMode.DEVELOPMENT` |
| `config` | `DevLogConfig` | `current_app.config["DEVLOG_CONFIG"]`, supplied by the deploy service |
| `paths` | `RuntimePaths` | `RuntimePaths.for_mode(mode)` — see [Filesystem Layout](../core/filesystem.md) |
| `metadata` | `InstallationMetadata \| None` | `InstallationMetadata.load(paths.installation_metadata.path)` when that file exists |
| `version` | `str` | `importlib.metadata.version("devlog")`, falling back to `"0.0.0"` |

Derived properties are the renderers' vocabulary for what kind of install this is:

| Property | Derivation |
|---|---|
| `is_system` / `is_user` / `is_docker` / `is_development` | Comparison against `mode` |
| `service_user` / `service_group` | `"devlog"` in system mode, otherwise the current user (`getpass.getuser()`, falling back to `"devlog"`) |
| `bind_address` / `bind_port` | `config.server.host` / `config.server.port` |
| `public_url` | `config.site.base_url` |
| `has_redis` / `has_celery` / `has_scheduler` / `has_smtp` | `config.redis.url`, `config.celery.broker_url`, `config.scheduler.enabled`, `config.email.smtp_host` |
| `is_production` | `config.is_production()` — `flask_env == "production"` |
| `log_to_file` | `config.logging.file_enabled` — the logging destination decision, not the log level |

`validate_deployment_context(ctx)` returns a list of error strings:

- Scheduler enabled but `config.celery.broker_url` is empty — scheduled jobs will not execute without a broker.
- Scheduler enabled in `InstallMode.DEVELOPMENT` — the scheduler unit is not generated for a foreground deployment.

All three deploy operations call it before rendering or writing. A non-empty list fails the operation with `deploy.<operation>.invalid_context`; no files are returned, installed or checked.

## Validation and Operation Pipeline

`deploy_render()`, `deploy_install()` and `deploy_check()` all run the same fail-closed pipeline:

1. Build the `DeploymentContext` from the active app configuration and the requested mode. A bad mode or configuration access error returns `deploy.<operation>.context_error`.
2. Call `validate_deployment_context(ctx)`.
3. Resolve the requested targets — `all` expands to `systemd`, `compose`, `caddy`, `nginx`, `logrotate` — and render each one.
4. Validate every rendered artifact with its target validator. Import errors, renderer exceptions and validation errors are collected as errors.
5. If any error exists, fail with `deploy.<operation>.validation_failed`; render returns no files, install writes nothing, and check does not evaluate drift.

| Target | Validator | Checks |
|---|---|---|
| systemd | `validate_unit()` | Required `[Unit]`, `[Service]`, `[Install]` sections; NUL/CR rejection; shell interpolation in `ExecStart=`; unescaped `%` in `Environment=` |
| compose | `validate_compose()` / `validate_compose_env()` | Required services, volumes, profiles, `docker-compose.env` env-file reference, required secret interpolation; env-file key syntax, duplicates, CR/NUL and secret-key exclusion |
| caddy | `validate_caddyfile()` | Brace balance and at least one block |
| nginx | `validate_nginx_config()` | Declared vs referenced `limit_req` zones, brace balance, semicolons on `listen`/`server_name`, opening braces on `server`/`upstream` |
| logrotate | inline in the service | Non-empty content containing a policy block |

Only targets that pass validation are returned by `deploy_render()`; any failure suppresses the entire result for that operation. This means a malformed unit, proxy file or Compose file cannot reach disk through `deploy_install()`.

## Renderers

Every renderer returns a `RenderResult`: `content`, `filename`, `managed`, `warnings`, `permissions` (default `0o644`), `description` and `target`. `filename` is a bare name, not a path — the installer and target validators decide where it lands.

### systemd Units

Three entry points in `app/deployment/systemd.py`, all taking `user_unit: bool = False`. Both system and user scopes use the same canonical non-template filename:

| Entry point | Emitted filename | Returns `None` when |
|---|---|---|
| `render_web_unit(ctx, *, user_unit=False)` | `devlog-web.service` | never |
| `render_worker_unit(ctx, *, user_unit=False)` | `devlog-worker.service` | `not ctx.has_celery` |
| `render_scheduler_unit(ctx, *, user_unit=False)` | `devlog-scheduler.service` | `not ctx.has_scheduler` |

All units emit `Type=simple`, `EnvironmentFile=<env_file>`, the five explicit path environment assignments, `WorkingDirectory`, `StandardOutput=journal`, `StandardError=journal`, `Restart=on-failure`, `RestartSec=5`, `TimeoutStartSec=30`, `UMask=0027`, and the hardening block `NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=true`, `ReadWritePaths=<sorted data/log/runtime directories>`. Systemd is case-sensitive; the earlier `Umask` spelling was ignored. `RuntimeDirectory=devlog` is emitted when the runtime directory is directly under `/run` or under `XDG_RUNTIME_DIR`. System mode adds `User=devlog`/`Group=devlog` and `WantedBy=multi-user.target`; user mode omits the user and group and uses `WantedBy=default.target`. User-scope units also emit `Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin`; the web unit runs `env devlog serve ...` because the user manager does not load a login shell profile.

The explicit path environment is shared by web, worker and scheduler units in both scopes:

| Variable | Value |
|---|---|
| `DEVLOG_CONFIG` | `ctx.paths.config_file.path` |
| `DEVLOG_ENV_FILE` | `ctx.paths.env_file.path` |
| `DEVLOG_DATA_DIR` | `ctx.paths.data_dir.path` |
| `DEVLOG_LOG_DIR` | `ctx.paths.log_dir.path` |
| `DEVLOG_RUNTIME_DIR` | `ctx.paths.runtime_dir.path` |

These are paths only. Secrets stay in `EnvironmentFile` and are never embedded in `Environment=`. A value matching `[A-Za-z0-9_./:@,+-]+` is emitted unquoted; other values are double-quoted with backslashes and double quotes escaped. The renderer rejects values containing newlines, carriage returns, NUL bytes or an odd run of `%` characters (systemd would interpret it as an unescaped specifier).

The web unit additionally emits `ExecStartPre=<release_venv>/devlog config check --config <config_file> --allow-warnings` when a release virtualenv exists, plus one `ExecStartPre=/usr/bin/test -d <path>` per read/write path. Worker and scheduler units receive the environment and hardening block but no pre-start checks.

The preflight runs with `--allow-warnings` because the check reports advisories as a degraded exit code. Without the flag a configuration that carries a warning — a missing administrator email, a base URL that still points at localhost — would keep the unit from starting, and the unit would retry in a loop. A configuration error still stops the start.

The `ExecStart` differs by scope:

| Unit | System mode | User mode |
|---|---|---|
| web | `<release_dir>/venv/bin/python -m granian --interface asgi --workers 4 --host <bind> --port <port> app.asgi:asgi_app`; falls back to `devlog serve ...` when no release directory is known | `env devlog serve --host <bind> --port <port>` |
| worker | `<release_dir>/venv/bin/celery -A app.celery_app worker --loglevel=info --concurrency=1`; falls back to `celery ...` | `devlog worker` |
| scheduler | `<release_dir>/venv/bin/flask scheduler-start`; falls back to `flask scheduler-start` | `devlog scheduler` |

`WorkingDirectory` is the release directory when `ctx.paths.release_dir` exists, otherwise the data directory. Every system-mode path comes from `ctx.paths.release_dir`, so units follow the resolved release instead of a hardcoded prefix. Worker and scheduler units declare `After=network.target devlog-web.service`; the web unit declares `After=network.target`.

`validate_unit(content)` returns a list of errors for missing sections, NUL/CR bytes, shell interpolation (`$VAR` or `${VAR}`) in an `ExecStart=` line inside `[Service]`, and an unescaped `%` in `Environment=` inside `[Service]`. Doubled `%%` and the user-manager `%h` specifier are accepted.

### Compose File and Compose Env

`render_compose(ctx)` emits `docker-compose.yml` (mode `0o644`). It generates the repository-compatible stack rather than a separate `web`/`scheduler` topology:

| Service | Image / command | Profile | Notes |
|---|---|---|---|
| `blog` | `ghcr.io/dbowm91/blog:latest` | `production` | Port exposed and published only on `127.0.0.1:<port>:<port>`; `env_file: docker-compose.env`; secret interpolation; `DEVLOG_CONFIG=/etc/devlog/config.toml`; `DEVLOG_ENV_FILE=/etc/devlog/.env`; mounts `blog_data:/data`, `blog_config:/etc/devlog`, `blog_logs:/var/log/devlog`; `curl -f http://localhost:<port>/health` healthcheck; 512M limit / 256M reservation; depends on healthy `redis` |
| `celery` | Same image; `celery -A app.celery_app worker --loglevel=info --concurrency=1` | `production` | `env_file: docker-compose.env`; secret interpolation; config/env paths; `PYTHONPATH=/home/blog`; same three volumes; `celery -A app.celery_app inspect ping --timeout 5` healthcheck; 256M limit; depends on healthy `redis` and `blog` |
| `redis` | `redis:7-alpine`; `redis-server --maxmemory 128mb --maxmemory-policy allkeys-lru` | `production` | `redis-cli ping` healthcheck; 128M limit |
| `caddy` | `caddy:2-alpine`; `caddy reverse-proxy --from https://${CADDY_DOMAIN:-localhost} --to blog:5000` | `reverse-proxy` | Publishes 80/443 for automatic TLS; no `depends_on` |
| `nginx` | `nginx:alpine` | `nginx` | Publishes 80/443; mounts `./nginx/nginx.conf`, `./nginx/conf.d`, `${NGINX_CERT_DIR:-./nginx/certs}`, `${BLOG_DATA_VOLUME:-blog_data}:/data:ro`, `./logs/nginx`; no `depends_on` |
| `backup` | Same image; entrypoint `python3 backup.py --dir /backups` | `backup` | `restart: "no"`; `env_file: docker-compose.env`; `SECRET_KEY`, `BACKUP_ENCRYPTION_KEY`, `DEVLOG_DATA_DIR=/data`, `PYTHONPATH=/home/blog`; mounts data and `./backups` |

Volumes are `blog_data`, `blog_config` and `blog_logs`, each named explicitly. The stack declares one bridge network named `internal`; `blog`, `celery`, `redis`, `caddy` and `nginx` attach to it, while the one-shot `backup` service stays on Compose's default network. APScheduler is embedded in `blog` through `ENABLE_SCHEDULER` instead of a separate Compose service. `caddy` and `nginx` both publish ports 80 and 443, so only one can be enabled. The generated stack references `ghcr.io/dbowm91/blog:latest`, which is not published; the repository root `docker-compose.yml` builds the current checkout locally with `build: .`. The checkout deploy script writes `COMPOSE_PROFILES` into `.env`, so plain `docker compose up -d` starts the selected services after deployment.

Required and secret values are interpolated from the Compose project `.env` file or the process environment: `SECRET_KEY` and `ADMIN_PASSWORD` are required (`${VAR:?...}`), and `SMTP_USER`, `SMTP_PASSWORD`, `HEALTH_CHECK_SECRET`, `METRICS_SECRET`, `API_KEY`, `WEBHOOK_ENCRYPTION_KEY`, `BACKUP_ENCRYPTION_KEY`, `S3_ACCESS_KEY` and `S3_SECRET_KEY` use `${VAR:-}`. The models are loaded through `env_file: docker-compose.env` on `blog`, `celery` and `backup`.

Warnings are attached when Redis or Celery is not configured; the services are still emitted with container defaults so the generated topology does not silently change shape.

The header of both generated files names the real command `devlog deploy render --mode <mode> --target compose`. The Compose header explains that non-secret settings live in `docker-compose.env` and secrets live in the Compose project `.env` or process environment.

`render_compose_env(ctx)` emits `docker-compose.env` (mode `0o600`). It contains non-secret variables only, always emitted for stable key parity (blank values are `KEY=`): `FLASK_APP`, `FLASK_ENV`, `DEBUG`, `SERVER_HOST`, `SERVER_PORT`, `SESSION_COOKIE_SECURE`, `PROXY_COUNT`, `ADMIN_USERNAME`, `ADMIN_EMAIL`, `SQLALCHEMY_DATABASE_URI`, `BASE_URL`, `CDN_URL`, `REDIS_URL`, `CACHE_REDIS_URL`, `CELERY_BROKER_URL`, `RATE_LIMIT_STORAGE_URI`, `LOG_FILE_ENABLED`, `ENABLE_SCHEDULER`, `ENABLE_METRICS`, `SMTP_HOST`, `SMTP_PORT`, `FROM_ADDRESS`, `SMTP_TIMEOUT`, `STORAGE_BACKEND`, `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT` and `S3_PUBLIC_URL`. Redis defaults fall back to `redis://redis:6379/0` (cache at database 0, rate limiting at database 1); `CELERY_BROKER_URL` falls back to Redis. Values containing newlines, carriage returns or NUL bytes are rejected.

`validate_compose(content)` is a structural validator, not a YAML parser: it rejects empty/NUL/tab-indented content, requires `services` and `volumes` sections, all six services (`blog`, `celery`, `redis`, `caddy`, `nginx`, `backup`), the three volumes, all four profiles (`production`, `reverse-proxy`, `nginx`, `backup`), an `env_file` reference to `docker-compose.env`, a `networks` section declaring `internal` with an `internal` attachment on each networked service (`blog`, `celery`, `redis`, `caddy`, `nginx`), and required `SECRET_KEY`/`ADMIN_PASSWORD` interpolation. `validate_compose_env(content)` rejects empty/NUL/CR content, malformed assignments, invalid variable names, duplicate keys, and any key in `SECRET_ENV_KEYS`. These validators do not check full Compose semantics; run `docker compose config` with real secrets and the emitted env file on the target host before starting the stack.

### Reverse Proxy Configuration

`app/deployment/proxy.py` renders both proxies from the same `ctx.public_url` and `ctx.bind_address` / `ctx.bind_port`.

`render_caddyfile(ctx)` emits `Caddyfile` (mode `0o644`):

| Block | Content |
|---|---|
| site address | `<hostname>:<listen>` — `:80` for plain HTTP on 80 or no explicit port, the public port otherwise, `:443` for HTTPS |
| `tls { }` | Emitted only when the public URL scheme is `https` |
| `request_body` | `max_size <n>MB`, where `n` is `config.app.max_upload_size` converted to whole MiB (minimum 1) |
| `@health` | Matches `/health`; the access log for that matcher is discarded |
| `header` | `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Forwarded-Host`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: strict-origin-when-cross-origin`, and `-Server` |
| `encode` | `gzip zstd` |
| `proxy *` | `to http://<bind>:<port>` with `header_up` for the three forwarded headers |
| `@attachment` | Matches `^/(static/)?uploads/[0-9a-f]{32}-[^/]+\.attachment$`; sets `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store` |
| `@static` / `@legacy_uploads` | Serve `ctx.paths.uploads_dir.path` with `file_server`, stripping `/static/uploads` or `/uploads` |

Caddy warnings cover a localhost public URL with a `0.0.0.0` bind address, an HTTPS public URL with a `0.0.0.0` bind address, and the unconditional note that Caddy has no built-in rate limiting while the application deliberately does not rate-limit login routes, so a rate-limiting plugin or WAF is required.

`render_nginx_config(ctx)` emits `devlog.conf` (mode `0o644`). The file header states that it must be included from the **http** context, because `limit_req_zone` is only valid there.

| Directive | Value |
|---|---|
| `limit_req_zone` | `zone=login:10m rate=5r/m` for login, `zone=admin:10m rate=20r/m` for admin, keyed on `$binary_remote_addr` |
| `upstream devlog_backend` | `server <bind>:<port>; keepalive 32;` |
| `server` | `listen <port>` (`<public port> ssl http2` for HTTPS), `server_name <hostname>`, `client_max_body_size <n>M`, read/connect/send timeouts, `proxy_set_header` for `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Forwarded-Host`, gzip settings, and security headers with `always` |
| TLS | `ssl_certificate /etc/ssl/devlog/cert.pem`, `ssl_certificate_key /etc/ssl/devlog/key.pem`, `ssl_protocols TLSv1.2 TLSv1.3`, `ssl_ciphers HIGH:!aNULL:!MD5`, `ssl_prefer_server_ciphers on` — emitted only for HTTPS |
| attachment regex location | `location ~ "^/(static/)?uploads/([0-9a-f]{32}-[^/]+\.attachment)$"` aliases the uploads directory, forces `application/octet-stream`, `Content-Disposition: attachment`, `nosniff` and `private, no-store` |
| `location /static/uploads/`, `location /uploads/` | `alias <uploads_dir>/;` with 30-day expiry and immutable cache headers |
| `location /health` | `access_log off`; proxied to `devlog_backend`; no `limit_req` |
| `location = /login`, `location = /admin/login` | `limit_req zone=login burst=5 nodelay; limit_req_status 429;` and the proxy headers |
| `location /admin/` | `limit_req zone=admin burst=10 nodelay; limit_req_status 429;` and the proxy headers; placed after the exact login locations and before the catch-all |
| `location /` | Catch-all proxy to `devlog_backend` |

Both HTTP and HTTPS renderings include the admin location. Exact `location = /login` and `location = /admin/login` blocks take precedence over the prefix `/admin/` location, so login attempts use the login zone while other admin routes use the admin zone; `/health` remains exempt.

Validators:

| Validator | Checks |
|---|---|
| `validate_caddyfile(content)` | Brace balance across non-comment lines; at least one block (a line ending in `{`) |
| `validate_nginx_config(content)` | Every `limit_req zone=<name>` references a declared `zone=<name>:`; brace balance; `listen`/`server_name` end in `;`; `server` and `upstream` directives open a block; `server` directives nested inside an `upstream` block are not mistaken for block starts |

### Logrotate Policy

`render_logrotate(ctx)` emits a file named `devlog` (mode `0o644`) covering `<log_dir>/*.log`: `daily`, `rotate 14`, `compress`, `delaycompress`, `missingok`, `notifempty`, `create 0640 <service_user> <service_group>`, `sharedscripts`, and a `postrotate` hook that runs `systemctl reload devlog-web > /dev/null 2>&1 || true`.

It returns `None` when `ctx.log_to_file` is false — that is, when `config.logging.file_enabled` is false. It is no longer coupled to the logging level or to whether the log directory already exists; enabling file logging enables the policy.

## Config and Environment Handoff

The CLI and rendered systemd units use one config-path contract:

- `CliContext.ensure_app_context()` calls `create_app(config_path=self.config_path, env_file=self.env_file)`, so global `--config` and `--env-file` flags reach the Flask app and every service command built on it.
- `CliContext.selected_paths()` resolves the selected config and env files through `resolve_config_path()` / `resolve_env_file_path()` — the same resolution `create_app()` uses — and returns `(config_path, env_file)` or `None` for each.
- `CliContext.child_env()` copies the inherited environment and exports `DEVLOG_CONFIG` and `DEVLOG_ENV_FILE` when the parent selected files. It never adds secrets.
- `devlog serve` passes `child_env()` to the Granian subprocess; `devlog worker` passes it to the Celery subprocess. `devlog scheduler` runs in the parent process and inherits the already-resolved configuration.
- Every rendered web, worker and scheduler unit in system and user scopes exports the five path variables listed under [systemd Units](#systemd-units) and keeps `EnvironmentFile` for secrets, so native services and `devlog serve`/`worker` read the same files that pre-start and CLI validation checked.

## Installation, Atomicity and Rollback

`app/deployment/install.py` owns the write path. Three types describe the work:

| Type | Fields |
|---|---|
| `ManagedFile` | `path`, `content`, `permissions`, `backup_path` |
| `InstallPlan` | `files`, `warnings`, `dry_run` |
| `InstallResult` | `ok`, `installed_files`, `backed_up_files`, `errors`, `warnings` |

`DEFAULT_TARGET_DIRS` maps each target to its consumer's directory: `systemd` → `/etc/systemd/system`, `compose` → `/etc/devlog`, `caddy` → `/etc/caddy`, `nginx` → `/etc/nginx/conf.d`, `logrotate` → `/etc/logrotate.d`. `resolve_target_path(rendered, base_dir=None)` returns an absolute `filename` unchanged, joins a relative name onto `base_dir` when one is given, and otherwise uses the target's default directory (falling back to `/etc/devlog` for an unknown target).

`plan_installation(rendered_files, *, force=False, base_dir=None, dry_run=False)` resolves each rendered file and decides what to write:

- Existing target with `force=False`: dropped from the plan with the warning `File already exists, skipping: <path>`. Existing files are never silently overwritten.
- Existing target with `force=True`: included with the warning `Overwriting existing file: <path>` and a backup to `<path>.bak` created through `_backup_file()` (`shutil.copy2`, preserving content and mode). When `dry_run=True`, no backup is created and `backup_path` stays `None`.
- `InstallPlan.dry_run` records the planning `dry_run` flag so `execute_installation(plan)` honors it without a second argument.

`execute_installation(plan, *, dry_run=False)` treats `dry_run or plan.dry_run` as a dry run: it returns `ok=True`, the planned paths and the warning `Dry run; no files were written`, and writes neither files nor backups. Otherwise it writes each `ManagedFile` atomically, tracks each backup pair and each newly created path, and stops on the first `OSError`:

- Every backup taken during this run is restored with `restore_backups()` (`shutil.copy2`) and every file created during this run is unlinked. The result is `ok=False` with the original error and, if restoration failed, `Rollback did not fully restore all files.`
- On success the result lists installed paths and backup paths and `ok=True`. Backups are left in place as `<path>.bak` after a successful forced install.

Atomic writes use `atomic_write()` (also exported as `_atomic_write`):

1. Ensure the parent directory exists.
2. Create a unique temporary file in the destination directory with `os.open(..., O_CREAT | O_EXCL | O_WRONLY, mode)`.
3. Apply the exact final mode with `os.fchmod(fd, mode)` before writing any content.
4. Write UTF-8 bytes, flush and `os.fsync()` the file descriptor, close it.
5. `os.replace()` the temporary file over the target and `fsync` the destination directory. Any failure unlinks the temporary file and re-raises.

There is no post-replace `chmod`, so a secret file such as `docker-compose.env` (declared `0o600`) never exists briefly under the process umask. `backup_file()` and `restore_backups()` remain available as standalone helpers; a missing source or backup returns `None` / `False`.

## Managed Manifest and Drift Detection

`app/deployment/drift.py` defines drift types, manifest inspection and hashing.

| Type | Values / fields |
|---|---|
| `DriftStatus` | `MISSING`, `MODIFIED`, `UNMANAGED`, `STALE` |
| `DriftItem` | `path`, `status`, `expected_hash`, `actual_hash`, `description` |
| `DriftReport` | `items`, `clean`, `managed_count`, `drift_count`, `unmanaged_count`, `stale_count` |
| `ManifestInspection` | `files`, `exists`, `error` |

`compute_content_hash(content)` is a SHA-256 hex digest of the UTF-8 encoded content.

`check_drift(managed_files, scan_dir, *, active_files=None)` compares expected installed hashes with disk:

- A manifest path not present in `active_files` (when supplied) yields `STALE` with the description `Managed file is no longer rendered by the current deployment configuration: <path>` and increments `stale_count`; this takes precedence over missing/modified checks.
- An active expected path that does not exist yields `MISSING` (`Expected file missing: <path>`).
- An active expected path that cannot be read (`OSError` or `UnicodeDecodeError`) yields `MODIFIED` (`Cannot read file: <path>`).
- An active expected path whose recomputed hash differs yields `MODIFIED` (`Content mismatch: <path>`).
- Every regular file directly in `scan_dir` that is not in `managed_files` yields `UNMANAGED` and increments `unmanaged_count`. Files ending in `.bak` or `.tmp` are skipped; subdirectories are ignored; names in `IGNORED_UNMANAGED_NAMES` are skipped — `config.toml`, `.env`, `devlog.env`, `.devlog-manifest.json` and `.devlog-installation.json`.

`DriftReport.clean` is `drift_count == 0 and stale_count == 0`. Unmanaged files are informational and do not make the report unclean.

### Manifest Contract and Lifecycle

The managed manifest is a JSON object mapping absolute installed paths to SHA-256 hashes, written sorted with two-space indentation and a trailing newline. `MANIFEST_FILENAME` is `.devlog-manifest.json`; the default location is `/etc/devlog/.devlog-manifest.json`, and `--base-dir` places it in that base directory. The manifest is written with mode `0o644` through `atomic_write()`.

`inspect_managed_manifest(path)` is strict and returns:

- `ManifestInspection(exists=False, error="Managed manifest not found: ...")` when absent.
- A `corrupt` error when JSON parsing fails, the root is not an object, or an entry key/value is not a non-empty string.
- An `empty` error when the JSON object has no entries.
- `files` populated with `Path -> hash` on success.

`load_managed_manifest(path)` keeps the lenient legacy contract: it returns `{}` for any inspection error (missing, corrupt, unreadable or empty). `save_managed_manifest(path, files)` serializes sorted entries and writes atomically with mode `0o644`.

`deploy_install()` updates the manifest only after a successful non-dry-run install: it loads any existing valid manifest, preserving previously recorded entries, updates entries for files actually installed in this run, and writes the merged manifest if it is non-empty. Existing targets skipped without `--force` are not overwritten and keep their prior manifest entries; a first install that skipped pre-existing files without any valid manifest writes no manifest and adds an explanatory warning. Failed installs and dry runs never write or alter the manifest. Config files, secret env files, onboarding state and unrelated files are never recorded. If saving the manifest fails, the service returns `deploy.install.manifest_failed` with the installed paths listed and remediation to fix directory permissions.

`deploy_check()` validates the context and all rendered targets, then inspects the manifest strictly. A missing manifest returns `deploy.check.manifest_missing`; a corrupt or empty manifest returns `deploy.check.manifest_corrupt`; neither falls back to fresh-render hashes. With a valid manifest it computes the set of active paths for all targets using `resolve_target_path()` (applying `--base-dir` when provided, default directories otherwise) and calls `check_drift(manifest_files, base_dir, active_files=active_files)`. It returns `ok=report.clean`, `clean`, `drift_count`, `stale_count`, `unmanaged_count`, and item details. Unmanaged files add a warning (`N unmanaged file(s) found; unmanaged files are informational.`) while `clean` stays true; because the CLI maps warnings to a degraded result, `devlog deploy check` reports exit code 8 for a clean check with informational unmanaged files.

The manifest records the state at install time. `deploy_check()` verifies that each tracked installed file still exists and matches its recorded hash, and marks entries no longer produced by the current render as stale; it does not compare manifest hashes with newly rendered content. Changed configuration or templates become effective only when they are installed (use `--force` to overwrite existing managed targets), after which the manifest records the newly installed content.

## Lifecycle

`app/deployment/lifecycle.py` wraps `systemctl`, `journalctl` and `docker compose` through one command runner.

`run_command(cmd, *, timeout=30)` runs with list arguments and `shell=False`, returning `(returncode, stdout, stderr)`. A missing binary returns `(-1, "", "Command not found: <cmd>")`; a timeout returns `(-2, "", "Command timed out after <n>s")`.

`ServiceBackend` members: `SYSTEMD`, `SYSTEMD_USER`, `DOCKER`, `FOREGROUND`, `UNKNOWN`.

`detect_backend(metadata, mode=None)` uses an explicit mode when supplied; when the mode is omitted it uses `metadata.mode` if metadata is present; if neither is available it returns `UNKNOWN`. `SYSTEM → SYSTEMD`, `USER → SYSTEMD_USER`, `DOCKER → DOCKER`, `DEVELOPMENT → FOREGROUND`.

`resolve_install_mode(explicit=None)` chooses the lifecycle mode in this order:

1. Explicit `--mode` / `InstallMode` argument.
2. `DEVLOG_MODE` environment variable (invalid values raise `ValueError`).
3. Installation metadata found at the system, user or Docker metadata paths (in that order).
4. `detect_mode().detected_mode` as the final fallback.

`resolve_installation_metadata(mode)` loads metadata from the resolved mode's `RuntimePaths.installation_metadata.path`. `resolve_compose_dir(mode, metadata=None)` returns `None` for non-Docker modes; for Docker it checks `DEVLOG_COMPOSE_DIR`, then metadata `install_root`, `env_file.parent`, `config_file.parent`, then `/etc/devlog` when it contains a Compose file, then the current directory when it contains a Compose file, and otherwise returns `None`.

Canonical names are defined once for rendering and lifecycle:

| Component | systemd unit | Docker service |
|---|---|---|
| `web` / `blog` | `devlog-web.service` | `blog` |
| `worker` / `celery` | `devlog-worker.service` | `celery` |
| `scheduler` | `devlog-scheduler.service` | unsupported (APScheduler runs in `blog`) |

System and user units both use these non-template names. User-scope commands pass `--user` to both `systemctl` and `journalctl`. Docker commands pass `--project-directory <dir>` when a Compose directory is known, plus `-f <compose file>` when a recognized Compose file exists there (`docker-compose.yml`, `docker-compose.yaml`, `compose.yml`, `compose.yaml`).

`ServiceStatus` members are `INSTALLED`, `RUNNING`, `DEGRADED`, `FAILED`, `UNMANAGED`. `LifecycleStatus` carries `backend`, `status`, `version`, `pid`, `uptime`, `health` and `details`.

`get_service_status(backend, *, user_unit=False, compose_dir=None, component="web")`:

- **systemd / systemd user** — `systemctl [--user] is-active <unit>`. `active` → `RUNNING`, `activating`/`reloading` → `DEGRADED`, `failed` → `FAILED`, `inactive` → `INSTALLED`, anything else → `UNMANAGED`. When running, PID comes from `systemctl show <unit> --property=MainPID --value` and uptime from `ps -o etime= -p <pid>`. Details include `active_state`, `unit` and `stderr`.
- **docker** — `docker compose [--project-directory <dir>] [-f <file>] ps --format json`, parsed as JSON-per-line. The mapped service (`blog` by default) is read from `Service` (falling back to `Name`). `running` → `RUNNING`, `restarting`/`starting` → `DEGRADED`, `exited`/`dead` → `FAILED`, `created` → `INSTALLED`, anything else → `UNMANAGED`; non-zero command status returns `UNMANAGED` with `details["error"]`. Details include `service` and `containers`.
- **foreground** — `UNMANAGED` with a hint to run `python run.py` directly; **unknown** returns `UNMANAGED` with a hint.
- **unsupported component** — returns `UNMANAGED` with `details["error"]` (`Unsupported component '<component>' for <backend> backend.`) without running any command.

Mutating operations act on the resolved component (default `web`):

| Function | systemd / systemd user | docker | foreground / unknown |
|---|---|---|---|
| `start_service()` | `systemctl [--user] start <unit>` | `docker compose ... up -d <service>` | `False`, controls not available for foreground; unknown backend message |
| `stop_service()` | `systemctl [--user] stop <unit>` | `docker compose ... stop <service>` | `False`, same shape |
| `restart_service()` | `systemctl [--user] restart <unit>` | `docker compose ... restart <service>` | `False`, same shape |

Unsupported components return `False` with `Unsupported component '<component>' for <backend> backend.` before invoking a command.

`get_logs(backend, *, follow=False, tail=50, component="web", user_unit=False, compose_dir=None)` runs `journalctl [--user] -u <unit> --no-pager -n <tail> [-f]` for systemd, and `docker compose ... logs --tail=<n> <service> [--follow]` for Docker. The timeout is 10 seconds when following and 30 seconds otherwise. Foreground and unknown backends return `False` with a message; unsupported components return `False` with the unsupported-component message.

## Operator CLI

`devlog deploy` is a group with three subcommands registered by `register_deploy_commands()` in `devlog_cli/commands/deploy.py`. `--mode` accepts `system`, `user`, `docker` or `development` and is required on all three; `--user` forces `user` mode; `--json` switches the output format.

| Command | Options | Service call | Backing modules |
|---|---|---|---|
| `devlog deploy render` | `--mode` (required), `--target` (repeatable; `systemd`, `compose`, `caddy`, `nginx`, `logrotate`, `all`, default `all`), `--print`, `--output DIR`, `--user`, `--json` | `deploy_render(mode, targets=...)` | `systemd.py`, `compose.py`, `proxy.py`, `logrotate.py` |
| `devlog deploy install` | `--mode` (required), `--target` (repeatable, default all), `--force`, `--dry-run`, `--base-dir DIR`, `--user`, `--json` | `deploy_install(mode, targets=..., force=..., dry_run=..., base_dir=...)` | `install.py` |
| `devlog deploy check` | `--mode` (required), `--base-dir DIR`, `--user`, `--json` | `deploy_check(mode, base_dir=...)` | `drift.py` |

`render` returns file metadata in the result details; `--print` embeds each file's content in the result. `--output DIR` writes rendered files into `DIR`, named `{target}-{basename}` (for example `systemd-devlog-web.service` or `compose-docker-compose.env`); writing is skipped when `--print` is given. Files written by `--output` are review copies written with `Path.write_text`; they do not use the atomic installer, do not carry the declared modes, and do not create a manifest. Use `deploy install` for a managed installation.

Lifecycle commands are registered at the top level of the CLI by `register_lifecycle_commands()` in `devlog_cli/commands/lifecycle.py`:

| Command | Options | Service call |
|---|---|---|
| `devlog start` | `--mode` | `lifecycle_start(mode=...)` |
| `devlog stop` | `--mode` | `lifecycle_stop(mode=...)` |
| `devlog restart` | `--mode` | `lifecycle_restart(mode=...)` |
| `devlog status` | `--mode`, `--json` | `lifecycle_status(mode=...)` |
| `devlog logs` | `--mode`, `--follow`/`-f`, `--tail`, `--component`/`-c`, `--json` | `lifecycle_logs(mode=..., follow=..., tail=..., component=...)` |

Lifecycle `--mode` is optional; when omitted, the service resolves it with `resolve_install_mode()` (explicit mode, then `DEVLOG_MODE`, then installation metadata, then `detect_mode()`). `_lifecycle_ctx()` loads metadata for the resolved mode, selects the backend with `detect_backend(metadata, mode)`, sets `user_unit=True` for `systemd_user`, and resolves `compose_dir` for Docker. The CLI exposes component selection on `logs`; `start`, `stop` and `restart` call the service with its default `web` component, and unsupported components are rejected by the service with a clear failure rather than querying a nonexistent unit or service.

Exit codes follow the shared CLI result model: a clean result is `Result.success` (exit `0`), a result carrying warnings is `Result.degraded` (status `degraded`, exit `8`), and a failure is `Result.failure` (exit `1` for the deploy group, `ExitCode.SERVICE_ERROR` for lifecycle commands).

## Notes and Gotchas

- **Check compares against the manifest, not fresh render output.** `deploy_check()` validates the current render and uses it only to determine which manifest entries are stale; it does not rewrite expected hashes from current render. Apply configuration or template changes with `deploy install --force` and check again.
- **The default manifest directory is `/etc/devlog`.** Individual targets install to `/etc/systemd/system`, `/etc/nginx/conf.d`, `/etc/caddy`, `/etc/logrotate.d` and `/etc/devlog`, but a no-`--base-dir` install always writes `/etc/devlog/.devlog-manifest.json`. Use `--base-dir` to keep all files and the manifest under one directory.
- **Unmanaged files are informational in the service, degraded in the CLI.** They are counted in `unmanaged_count` and reported as a warning without making `DriftReport.clean` false; `devlog deploy check` converts that warning into `Result.degraded` (exit `8`).
- **The Compose validators are structural.** They catch missing services/volumes/profiles, bad env references and leaked secret keys without requiring PyYAML. They do not validate full YAML/Compose semantics; run `docker compose config` with real secrets on the target host.
- **Generated Compose references the unpublished `ghcr.io/dbowm91/blog:latest` image; root Compose uses `build: .`.** Both expose the same services, profiles, volumes and container env contract. The generated stack's relative nginx, cert, backup and log mounts resolve from the Compose project directory (`/etc/devlog` when installed there), so operators using the generated copy must make those paths available there or run it from a prepared project directory.
- **`--user` forces user mode on the deploy commands only.** Lifecycle commands take `--mode`; they do not define `--user`.
- **`render --output` is for review.** Only `deploy install` applies atomic writes, `0o600` for `docker-compose.env`, backups and the managed manifest.
- **Rendered nginx is an include file.** It declares `limit_req_zone` and `upstream` at file scope and must be included from nginx's `http` context, not from a `server` block.
- **Caddy has no login rate limiter.** The renderer always warns; add a rate-limiting plugin or a WAF in front of Caddy.
- **No live systemd, Docker, nginx or Caddy runtime validation happens here.** Tests exercise renderers, validators, service wrappers and mocked lifecycle commands; install the units and rendered config on the target host, run `systemctl daemon-reload`, `nginx -t` (or Caddy validation), and `docker compose config` before relying on them.

## See Also

- [Deployment Overview](overview.md) — The deployment documentation map
- [Installation](installation.md) — Installer/onboarding boundary, install prefixes, path resolution
- [Docker](docker.md) — The container path and repository Compose stack
- [CI/CD](cicd.md) — Build and release pipelines
- [Security](security.md) — Proxy rate limiting, headers, TLS, encryption
- [Operator CLI](cli.md) — Global flags, command contracts and output model
- [Filesystem Layout](../core/filesystem.md) — `RuntimePaths`, `InstallMode`, `InstallationMetadata`
- [Configuration](../core/configuration.md) — The typed config model behind `DevLogConfig`
- [App Factory](../core/app-factory.md) — Where the app factory installs its configuration, including `DEVLOG_CONFIG`
- [Operations Services](../services/operations.md) — The service layer pattern this module follows
- [Services Overview](../services/overview.md) — The service inventory
- [Scheduler Tasks](../tasks/scheduler.md) — What the scheduler unit is meant to run
- [`app/deployment/`](../../app/deployment/) — The module itself
- [`app/services/operations/deploy.py`](../../app/services/operations/deploy.py) — The service wrapper the CLI calls
- [`devlog_cli/context.py`](../../devlog_cli/context.py) — Selected config/env resolution and child environment
