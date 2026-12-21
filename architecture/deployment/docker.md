# Docker

Multi-container Docker setup for production deployment.

## Services

| Service | Image | Purpose |
|---------|-------|---------|
| `blog` | Custom | Main Flask app (Granian ASGI) |
| `celery` | Custom | Celery worker |
| `redis` | `redis:7-alpine` | Cache and message broker |
| `caddy` | `caddy:2-alpine` | Reverse proxy with automatic TLS (`reverse-proxy` profile) |
| `nginx` | `nginx:alpine` | Alternative reverse proxy; requires hand-staged certificates (`nginx` profile) |
| `backup` | Custom | One-shot database backup runner (scheduled externally or via APScheduler, not both) |

## Installation

`scripts/deploy.sh` is the canonical entry point for deploying the current checkout. Docker is the canonical path; `--native` deploys to a virtualenv and systemd for small hosts without Docker.

```bash
./scripts/deploy.sh --docker --domain blog.example.com
./scripts/deploy.sh --native --domain blog.example.com
```

The release-based `scripts/install.sh` does not deploy a checkout. There are no published GitHub releases or tags, so its latest-release lookup finds no release. The `ghcr.io/dbowm91/blog:latest` image referenced by generated Compose output is not published either. Use `scripts/deploy.sh` for deployment that works today; see [installation.md](installation.md) for the release-installer boundary.

## Docker Compose Profiles

| Profile | Services | Purpose |
|---------|----------|---------|
| `production` | `blog`, `celery`, `redis` | Core production stack (app on `127.0.0.1:5000`) |
| `reverse-proxy` | `caddy` | Caddy reverse proxy with automatic TLS from `CADDY_DOMAIN` |
| `nginx` | `nginx` | Alternative reverse proxy with certificates staged in `./nginx/certs` |
| `backup` | `backup` | Manual one-shot backup run; Compose does not schedule it |

The `caddy` and `nginx` services both publish ports 80 and 443. Enable exactly one of them.

## Generated Compose Output

`devlog deploy render --mode docker --target compose` renders a
repository-compatible `docker-compose.yml` plus its non-secret
`docker-compose.env` (mode `0600`). The generated stack has six services
(`blog`, `celery`, `redis`, `caddy`, `nginx`, `backup`) and four profiles
(`production`, `reverse-proxy`, `nginx`, `backup`). It uses the same named
volumes (`blog_data`, `blog_config`, `blog_logs`) as
`templates/docker/compose.yaml`. The generated `blog`, `celery` and `backup` services
reference `ghcr.io/dbowm91/blog:latest`, which is not currently published.
The repository root `docker-compose.yml` builds the current checkout locally
with `build: .`; `scripts/deploy.sh` uses this checkout-based stack.

Both Compose files declare the `internal` bridge network. `blog`, `celery`,
`redis`, `caddy` and `nginx` attach to it; the one-shot `backup` service stays
on Compose's default network. The `caddy` service (`caddy:2-alpine`) runs
`caddy reverse-proxy --from https://${CADDY_DOMAIN:-localhost} --to blog:5000`,
publishes ports 80 and 443, and does not declare `depends_on`. The `nginx`
service is in its own `nginx` profile, mounts certificates from
`${NGINX_CERT_DIR:-./nginx/certs}`, and also does not declare `depends_on`.
These two proxy services both claim ports 80 and 443, so enable only one.

APScheduler is embedded in `blog` through `ENABLE_SCHEDULER`; there is no
separate scheduler service. `blog`, `celery` and `backup` load
`docker-compose.env` for non-secret settings, while secrets stay in the Compose
project `.env` or process environment. `blog` and `celery` receive
`DEVLOG_CONFIG=/etc/devlog/config.toml` and
`DEVLOG_ENV_FILE=/etc/devlog/.env` and mount `blog_config` at `/etc/devlog`.
The `celery` service has its own `celery -A app.celery_app inspect ping
--timeout 5` health check; it does not inherit the web server's HTTP health
check. The generated headers point at
`devlog deploy render --mode <mode> --target compose`.

Relative host mounts in the generated stack (`./nginx/...`, `./nginx/certs`,
`./backups`, `./logs/nginx`) resolve from the Compose project directory. When
the file is installed at `/etc/devlog/docker-compose.yml`, prepare those paths
there or run Compose from a prepared project directory. The validator requires
the six service names, four profile names, volumes, network attachments,
`docker-compose.env` reference and required secret interpolations. These are
structural checks; run `docker compose config` with real secrets and the
emitted env file before starting the stack.
`devlog deploy install --mode docker --target compose` uses the atomic
installer and managed manifest; lifecycle commands map `web` to `blog` and
`worker` to `celery` (scheduler is unsupported in Docker because APScheduler
runs inside `blog`). `resolve_compose_dir()` finds the project directory from
`DEVLOG_COMPOSE_DIR`, installation metadata, `/etc/devlog` or the current
directory, and lifecycle passes `--project-directory` plus `-f` when a Compose
file is present.

## Dockerfile

Three-stage build:
1. **Frontend builder stage** (`node:20-alpine`): Runs `npm ci` + `npm run build` to produce Vite-bundled assets in `app/static/dist/`
2. **Python builder stage** (`python:3.12-slim`): Installs Python dependencies into a virtualenv
3. **Runtime stage** (`python:3.12-slim`): Copies the virtualenv from the Python builder and built frontend assets from the frontend builder; sets up non-root user and Granian CMD

The frontend assets are copied into the runtime image via:
```dockerfile
COPY --from=frontend-builder /home/blog/app/static/dist /home/blog/app/static/dist
```

This means `npm ci && npm run build` does **not** need to run separately for Docker builds — it happens automatically in the first stage. The CI `docker-build` job verifies this by checking that `app/static/dist/.vite/manifest.json` exists in the built image.

### Key Features
- Non-root user (`blog`)
- Three-stage build for minimal image size (no Node.js in runtime image)
- Health checks
- Schema applied on start (`flask db upgrade` before the Granian `CMD`)

Resource limits (memory, CPU) are configured in `docker-compose.yml` under each service's `deploy.resources` section, not in the Dockerfile itself.

## Backup Service

The `backup` service in `docker-compose.yml` runs the repository's `backup.py` as the
container entrypoint:

```yaml
backup:
  build: .
  restart: "no"
  working_dir: /home/blog
  entrypoint: ["python3", "backup.py", "--dir", "/backups"]
  volumes:
    - blog_data:/data
    - ./backups:/backups
  environment:
    - PYTHONPATH=/home/blog
    - SECRET_KEY=${SECRET_KEY:?SECRET_KEY is required}
    - BACKUP_ENCRYPTION_KEY=${BACKUP_ENCRYPTION_KEY:-}
```

It mounts `blog_data:/data` **read-write**. SQLite needs to read the `-wal` and `-shm`
sidecar files next to the database to take a consistent snapshot of a WAL database, so a
read-only mount would produce an incomplete backup. The `./backups` host mount receives
the output. There is no `BACKUP_DIR` environment variable — the destination comes from the
`--dir` argument on the entrypoint. This is a one-shot command, not a Compose
scheduler: enable APScheduler on exactly one app container OR schedule
`docker compose --profile backup run --rm backup` with an external timer, but
not both.

`backup.py` resolves the database from the effective configuration
(`load_effective_config().database.uri`), so in the container it is the file the app
itself uses rather than a hardcoded path. It creates a database backup plus a paired
uploads archive by default, with the uploads directory resolved through the effective
configuration (`/data/uploads` in the container); pass `--no-uploads` for a
database-only backup. The deployment template `templates/docker/compose.yaml` mirrors
the main stack with the `/data` volume, a read-only nginx data mount, environment
passthrough (including `BASE_URL`, SMTP, storage, proxy, and backup settings), and the
same backup service.


## Nginx Configuration

Located in `nginx/` subdirectory:
- `nginx/nginx.conf` - Main configuration
- `nginx/conf.d/blog.conf` - Blog-specific settings (vhost, routes, etc.)
- Gzip compression (optionally Brotli with custom nginx image)
- Rate limiting (login: 5r/m applied to `/login` and `/admin/login`; admin: 20r/m applied to `/admin/` with `burst=10 nodelay`; `/health` exempt)
- Generic `/static/` proxying to Flask with immutable caching; local `/static/uploads/` files are aliased from the read-only `/data/uploads` volume, and `.attachment` files retain forced-download headers
- SSL termination using externally provisioned certificates
- Health check endpoint proxy to `/health`

The nginx service is **optional** and part of its own `nginx` profile. The `caddy` service is the `reverse-proxy` profile and is the automatic-TLS path; do not enable both because each publishes ports 80 and 443. The core production profile keeps the app on `127.0.0.1:5000`. The generic static location proxies to `blog:5000`; Flask owns static paths and application media routes. nginx uses the longest `/static/uploads/` prefix for uploaded files, while the attachment regex remains eligible because the prefix is not marked `^~`. Compose mounts `${NGINX_CERT_DIR:-./nginx/certs}` read-only at `/etc/nginx/certs`, with `fullchain.pem` and `privkey.pem` required in the staged cert directory. For public deployment without an included proxy, use an external reverse proxy proxying to `http://127.0.0.1:5000`.

### Brotli Configuration

Brotli compression is commented out in `nginx/nginx.conf`:
- Requires custom nginx image with `--with-http_brotli_module`
- Standard `nginx:alpine` does not include Brotli support

## Database Schema

The `migrations/` directory is **not** excluded by `.dockerignore`, so the Alembic
migrations are part of the image. The container `CMD` runs `flask db upgrade` before
starting Granian, so a fresh container has the schema applied — there is no manual
`flask db upgrade` step and no manual database creation.

The `celery` service depends on `blog` reaching the `healthy` state
(`depends_on: blog: condition: service_healthy`), so workers do not start before
the web container has applied the schema. Celery has its own health check,
`celery -A app.celery_app inspect ping --timeout 5`; it no longer inherits the
web image's HTTP health check, which a worker cannot pass.

## Writable Directories

The image copies the source tree into `/home/blog` and runs the application as the
unprivileged `blog` user (UID 1000). `WORKDIR /home/blog` is created by the builder
as root, so the application cannot create anything *inside* the installation
directory. Every path the application writes to therefore comes from the typed
configuration:

| Path | Environment variable | Image location |
|------|----------------------|----------------|
| Database, uploads, themes, backups, exports | `DEVLOG_DATA_DIR` | `/data` (volume `blog_data`) |
| Optional file logs | `DEVLOG_LOG_DIR` | `/var/log/devlog` (volume `blog_logs`, used when `LOG_FILE_ENABLED=true`) |
| Instance path — scheduler lock files | `DEVLOG_RUNTIME_DIR` | `/run/devlog` |
| Configuration | `DEVLOG_CONFIG` (`DEVLOG_CONFIG_FILE` alias), `DEVLOG_ENV_FILE` | `/etc/devlog` (volume `blog_config`) |

`create_app()` derives the Flask instance path, the upload folder and the log
directory from those values. Without them the application falls back to the
locations inside the source tree (`instance/`, `app/static/uploads/`, `logs/`),
which is correct for a development checkout and wrong for a container. The
contract is covered by `tests/test_runtime_directories.py`.

The `blog_data` volume is mounted through the `BLOG_DATA_VOLUME` variable
(`${BLOG_DATA_VOLUME:-blog_data}:/data`), which defaults to the named volume.
A test job sets it to a host directory so the container and the test process
share one SQLite file; the container runs as UID 1000 and the test process as
another user, so that directory and its database file must be writable by
both.

## Celery Task Queues

For production deployments with Celery:
- **images**: Image processing
- **newsletter**: Newsletter delivery
- **webhooks**: Webhook delivery
- **email**: Transactional emails
- **backup**: Database backups

### Celery Configuration

Configured in `app/celery_app.py` (`celery_app.conf.update(...)`):

| Setting | Value | Purpose |
|---------|-------|---------|
| `task_time_limit` | 300s | Hard time limit per task (kills worker) |
| `task_soft_time_limit` | 240s | Soft time limit (raises `SoftTimeLimitExceeded`) |
| `worker_prefetch_multiplier` | 1 | Worker fetches one task at a time |
| `worker_max_tasks_per_child` | 100 | Recycle worker after 100 tasks (prevents memory leaks) |

Additional config when Flask app context is available (the `init_celery()` branch in
`app/celery_app.py`):
- `task_acks_late=True` — Acknowledge tasks after execution (not before)
- `task_reject_on_worker_lost=True` — Re-queue task if worker crashes

**Important**: The Celery worker runs with `--concurrency=1` (see `docker-compose.yml:96`). This single-concurrency setting ensures:
- Newsletter emails are sent in order without duplication
- Webhook delivery is serialized

Workers can be scaled independently:
```bash
docker-compose up -d --scale celery=3
```

**Warning:** The `--concurrency=1` setting is per-container, not total. Scaling to 3 containers (`--scale celery=3`) results in 3x parallelism (3 concurrent workers). This can cause duplicate newsletter sends or webhook deliveries unless task routing or queue partitioning is implemented.

## Multi-Worker Deployment Considerations

**APScheduler Limitation:** APScheduler jobs run in-process and use FileLock for concurrency control. FileLock only works on a single machine, meaning:
- In multi-container deployments, each container runs its own APScheduler
- Without external coordination (Redis, etcd), jobs may run on all replicas simultaneously
- This is acceptable for read-heavy jobs but may cause duplicate newsletter sends or backups

For coordinated multi-worker deployments, consider:
1. Using Celery Beat instead of APScheduler for scheduled tasks
2. Adding Redis-based distributed locking
3. Running APScheduler only on a single designated container

## APScheduler Multi-Container Limitations

APScheduler uses `filelock.FileLock` with `timeout=0` (see `send_daily_newsletter()` and `cleanup_expired_subscribers()` in `app/scheduler.py`). This lock mechanism only works on a single machine and does not provide cross-machine coordination.

**Problem:** When running multiple container replicas:
- Each container runs its own APScheduler instance
- FileLock cannot coordinate across container boundaries
- Scheduled jobs (newsletter, backups, post publishing) execute on all replicas simultaneously
- This causes duplicate newsletter sends, duplicate backups, and duplicate post publishes

**Impact:**
| Job | Consequence |
|-----|-------------|
| `send_daily_newsletter` | Duplicate emails to subscribers |
| `run_daily_backup` | Multiple concurrent backup processes |
| `publish_scheduled_posts` | Duplicate published posts |
| `cleanup_expired_subscribers` | No data corruption, but wasted cycles |

**Mitigation Options:**
1. **Run APScheduler on single container only** - Use container labels/constraints to ensure only one replica runs scheduler jobs
2. **Use Celery Beat** - Replace APScheduler with Celery Beat for distributed job scheduling
3. **External distributed lock** - Implement Redis or etcd-based locking (future enhancement)

### Detection and Alerting

To detect APScheduler race conditions in multi-container deployments:

**Log-based detection:** Monitor logs for multiple instances of the same job firing simultaneously:
```
grep "Starting job" app.log | grep "send_daily_newsletter" | wc -l
```
If more than 1 instance starts within a short window, a race condition occurred.

**FileLock skip detection:** When FileLock fails to acquire (lock held by another container), the job logs a warning:
```
WARNING - Job "send_daily_newsletter" was not executed because the lock file ... is already acquired
```
Multiple skip warnings across different containers indicate no actual job execution is happening.

**Newsletter count anomaly:** Track `newsletter_sent_at` timestamps on posts. If posts show multiple newsletter send events with very close timestamps (within seconds), this indicates duplicate sends.

**Alerting configuration:**
1. Set up log aggregation (e.g., ELK, Loki, CloudWatch) to detect concurrent job execution
2. Alert when `send_daily_newsletter` runs more than once per scheduled interval
3. Alert when `run_daily_backup` creates multiple backups within a short window
4. Monitor `publish_scheduled_posts` for duplicate execution within 5-minute window

**Scaling warning:** Running more than 1 `blog` container with APScheduler enabled will cause duplicate job execution. FileLock with `timeout=0` cannot coordinate across containers. Always ensure only 1 replica has the scheduler active, or disable APScheduler on additional replicas via environment variables or deployment constraints.

The `celery` service in `docker-compose.yml` runs with `--concurrency=1` and does not run APScheduler. APScheduler runs within the `blog` service (via `app/__init__.py` initialization).

## Logging and Rate-Limit Storage

The application emits structured logs to stdout/stderr by default; Docker captures them
through its default logging driver and `docker compose logs`. `LOG_FILE_ENABLED=true`
adds an append-only, externally rotated file at `/var/log/devlog/blog.log`; `blog_logs`
remains mounted for this optional mode. Production rate limiting uses the configured
shared Redis URL, and the Compose default is `redis://redis:6379/1` (separate from cache
and broker database 0). Development retains in-memory rate limiting unless configured.

## Environment Variables

| Variable | Description |
|----------|-------------|
| `FLASK_ENV` | `development` or `production` (affects Redis caching) |
| `SECRET_KEY` | Flask secret key |
| `ADMIN_PASSWORD` | Admin password |
| `ADMIN_USERNAME` | Admin username (optional, defaults to `admin`) |
| `SQLALCHEMY_DATABASE_URI` | SQLAlchemy connection string (optional, defaults to SQLite `devlog.sqlite3`) |
| `API_KEY` | API key for REST API authentication |
| `SESSION_COOKIE_SECURE` | Set to `true` for HTTPS-only cookies (default: `true`) |
| `DATABASE_URL` | PostgreSQL connection string (optional, defaults to SQLite `devlog.sqlite3`) |
| `REDIS_URL` | Redis connection |
| `RATE_LIMIT_STORAGE_URI` | Shared limiter state; Compose defaults to Redis database 1 |
| `LOG_FILE_ENABLED` | Enable optional externally rotated file logging (default: false) |
| `SMTP_HOST` | SMTP server for newsletter/email (optional) |
| `SMTP_USER` | SMTP username |
| `SMTP_PASSWORD` | SMTP password |
| `CACHE_REDIS_URL` | Redis URL for Flask-Caching (optional, defaults to REDIS_URL) |
| `CELERY_BROKER_URL` | Celery broker URL (optional, defaults to REDIS_URL) |
| `HEALTH_CHECK_SECRET` | Secret for detailed health check access |
| `METRICS_SECRET` | Secret for `/metrics` endpoint (required with `ENABLE_METRICS=true`) |
| `ENABLE_METRICS` | Enable `/metrics` endpoint (default: `false`; requires `METRICS_SECRET` in production) |
| `PROXY_COUNT` | Number of proxies for ProxyFix middleware (default: 1) |
| `PYTHONPATH` | Python path for Celery/backup services (set to `/home/blog`) |

## Health Check Endpoint

The `/health` endpoint provides JSON status for all components:

| Aspect | Details |
|--------|---------|
| Authentication | Optional HMAC authentication when `HEALTH_CHECK_SECRET` is configured |
| Rate Limiting | 60 requests/minute via Flask-Limiter |
| Status Response | Returns 200 even if optional services are degraded |

### Docker Health Check Configuration

The `blog` service uses a Docker health check with `start_period: 10s`:

```yaml
healthcheck:
  test: ["CMD", "curl", "-f", "http://localhost:5000/health"]
  interval: 30s
  timeout: 10s
  retries: 3
  start_period: 10s
```

| Parameter | Value | Purpose |
|-----------|-------|---------|
| `start_period` | 10s | Grace period before first health check evaluation; container reports `starting` status during this time |
| `interval` | 30s | Time between checks |
| `timeout` | 10s | Max time for check to complete |
| `retries` | 3 | Consecutive failures before unhealthy |

**Note:** The Dockerfile `HEALTHCHECK` instruction uses `--timeout=3s` while docker-compose overrides it to `timeout: 10s`. The docker-compose value takes precedence at runtime. The shorter Dockerfile timeout is a fallback for non-compose builds.

**Note:** During the 10-second `start_period`, the container is in `starting` state and will not be marked unhealthy even if the health check fails. The container is only evaluated as healthy or unhealthy after `start_period` elapses.

### Critical Checks

Only these checks affect the overall health status:

- `database` - Database connectivity
- `scheduler` - APScheduler status
- `search` - Search provider status
- `disk_space` - Available disk space
- `db_integrity` - Database integrity

### Optional Checks

These checks are included in detailed output but do not affect the overall health status:

- `backup_freshness` - Backup recency (when backup directory exists)
- `email` - SMTP connectivity
- `redis` - Redis connectivity
- `celery` - Celery worker availability

### Authenticated Detailed Health Check

When `HEALTH_CHECK_SECRET` is configured, detailed health information is available via query parameters:
- `?secret=<value>&detailed=true` - Returns full component status

## Encryption Key Requirements

| Key | Minimum Length | Generation |
|-----|---------------|------------|
| `BACKUP_ENCRYPTION_KEY` | 12 characters | `python -c "import secrets; print(secrets.token_urlsafe(12))"` |
| `WEBHOOK_ENCRYPTION_KEY` | 32 bytes / 64 hex chars | `python -c "import secrets; print(secrets.token_hex(32))"` |

## Resource Limits

Memory limits configured in `docker-compose.yml` under `deploy.resources`:

| Service | Limit | Reservation |
|---------|-------|-------------|
| `blog` | 512M | 256M |
| `celery` | 256M | - |
| `redis` | 128M | - |

## Scripts Directory

Operational scripts in `scripts/` for development and deployment tasks:

| Script | Language | Purpose |
|--------|----------|---------|
| `build_assets.py` | Python | Basic CSS/JS minification (removes whitespace and comments). Creates `.orig` backups of modified files. |
| `dev.sh` | Bash | Local development setup: checks Python ≥ 3.12, creates venv, installs deps, runs migrations, prints env var instructions. |
| `update-assets.sh` | Bash | Downloads the latest CDN build of marked.js into `app/static/js/lib/`. |
| `sync_backups.sh` | Bash | Syncs local backups to off-site storage via rclone or native AWS S3 CLI. Supports `--dry-run`, `--verify`, and `--cleanup` flags. |

### `build_assets.py`

Minifies CSS and JS files in `app/static/css/` and `app/static/js/`. Use `--dry-run` to preview, `--force` to overwrite. Not intended for production use (see Vite bundler for production builds).

### `dev.sh`

Full local development bootstrap. Verifies Python ≥ 3.12, creates virtualenv, installs requirements, runs `flask db upgrade`, and prints startup instructions including required environment variables (`SECRET_KEY`, `ADMIN_PASSWORD`).

### `update-assets.sh`

Fetches marked.js from the jsDelivr CDN into `app/static/js/lib/`. Run after dependency updates to refresh the vendored library. Prism is not vendored — it is an npm dependency built through Vite as `app/static/js/prism.js`, so `npm install && npm run build` refreshes it.

### `sync_backups.sh`

Off-site backup synchronization. Requires `REMOTE_TYPE` (`s3` or `rclone`) and corresponding credentials. Options: `--dry-run` (preview), `--verify` (post-sync check), `--cleanup DAYS` (prune old local backups). Default retention: 7 days.

## Granian Configuration

The blog service runs via Granian ASGI server. The Dockerfile `CMD` applies the schema
first and then hands over to Granian:

```
sh -c "flask db upgrade && exec granian --interface asgi --workers 4 --host 0.0.0.0 --port 5000 app.asgi:asgi_app"
```

| Parameter | Value | Purpose |
|-----------|-------|---------|
| `--workers` | 4 | Worker processes (matches typical CPU core count) |
| `--interface` | asgi | ASGI interface (Flask via `app.asgi:asgi_app`) |
| `--host` | 0.0.0.0 | Listen on all interfaces |
| `--port` | 5000 | Application port |

**Note:** Celery runs with `--concurrency=1` (single worker) to prevent duplicate newsletter sends and webhook deliveries. The Granian worker count (4) is independent of Celery concurrency.

## Nginx Proxy Networking

The nginx configuration uses `proxy_pass http://blog:5000` to reach the blog service. In Docker Compose, containers on the same user-defined network share a network namespace for inter-container communication. The `blog` service exposes port 5000 via the `expose` directive, and nginx resolves `blog` to the blog service through the shared Docker network.

The nginx `client_max_body_size` is set to `16M` to accommodate file uploads proxied to the Flask app.

### Nginx Security Headers

The nginx configuration (`nginx/conf.d/blog.conf:25-32`) sets security headers including `X-XSS-Protection "1; mode=block"`. These headers are only present when traffic is proxied through nginx — Flask does not set them. Direct access to the Flask app (port 5000) will not include these headers.

## Backup Service Encryption Key Loading

The backup container runs `backup.py` with `PYTHONPATH=/home/blog` so it can import `app.services.backup`. `BACKUP_ENCRYPTION_KEY` is passed through the Compose environment (typically from `.env`) and is resolved dynamically by the backup-encryption module; keep a protected offline copy of the same key for restores.

The backup service mounts:
- `blog_data:/data` — read-write, so SQLite can read the `-wal`/`-shm` sidecars
- `./backups:/backups` — writeable backup output directory

The `BACKUP_ENCRYPTION_KEY` can be provided via:
- Environment variable `BACKUP_ENCRYPTION_KEY` (set in the host environment or `.env` file)

Automatic APScheduler, Celery, and root-script backups compress by default and encrypt when this key is configured. Manual UI/CLI selections remain explicit. With no key, production logs a warning and keeps a compressed unencrypted backup; a configured invalid key fails closed.

**Failure behavior:** if `BACKUP_ENCRYPTION_KEY` is set but cannot be loaded — the
`cryptography` library is missing or the key is invalid — `_encrypt_backup_file()` returns
`False`, `create_backup()` **deletes the unencrypted file** and returns `None`, and the
backup fails with an `ERROR: Backup encryption failed, discarding unencrypted backup`.
No unencrypted backup is ever left on disk.

## Production Checklist

Before deploying to production, verify all items:

### Secrets & Credentials
- [ ] `SECRET_KEY` set to a random 64-character hex string (`python3 -c 'import secrets; print(secrets.token_hex(32))'`)
- [ ] `ADMIN_PASSWORD` set to a strong password (12+ chars, mixed case, numbers, symbols)
- [ ] `BACKUP_ENCRYPTION_KEY` set (via environment or `config.toml [backup] encryption_key`) if using encrypted backups (12+ characters)
- [ ] `WEBHOOK_ENCRYPTION_KEY` set if using encrypted webhooks (64-char hex string)
- [ ] `HEALTH_CHECK_SECRET` set for authenticated health check endpoint
- [ ] All secrets stored in `.env` file or environment, **not** in `config.toml` or source code

### Application Configuration
- [ ] `config.toml [server] debug = false`
- [ ] `config.toml [site] base_url` set to `https://` URL
- [ ] `SESSION_COOKIE_SECURE = true` (enforced automatically in production)
- [ ] `PROXY_COUNT` set correctly for reverse proxy setup (default: 1)
- [ ] `FLASK_ENV=production` set to enable Redis caching

### SMTP / Newsletter
- [ ] `SMTP_USER` and `SMTP_PASSWORD` configured for newsletter delivery
- [ ] `config.toml [email] smtp_host` set (e.g., `smtp.gmail.com`)
- [ ] `config.toml [email] from_address` set to valid sender address
- [ ] Test email delivery before enabling newsletter scheduler

### Database & Backups
- [ ] Database schema applied (`flask db upgrade` — the image does this on start)
- [ ] `/data/devlog.sqlite3` not in a web-accessible directory
- [ ] One-shot backup service tested (`docker compose --profile backup run --rm backup`)
- [ ] Off-site backup sync configured (see `scripts/sync_backups.sh`)

### Networking & TLS
- [ ] HTTPS enforced at reverse proxy (HTTP-to-HTTPS redirect)
- [ ] HSTS header configured at reverse proxy
- [ ] Generic `/static/` assets are proxied to Flask; upload and media paths resolve through the configured proxy
- [ ] `client_max_body_size` set in nginx for file uploads

### Security
- [ ] Rate limiting configured for `/login` and `/admin/login` (5 req/min)
- [ ] `CSRF_ENABLED` not disabled in production
- [ ] Admin dashboard not exposed on public interfaces without authentication
- [ ] Redis not exposed to untrusted networks

### Monitoring
- [ ] Health check endpoint accessible (`/health`)
- [ ] `HEALTH_CHECK_SECRET` set for detailed health status
- [ ] Log monitoring configured for error tracking
- [ ] Disk space monitoring for database and backups

## See Also
- [CI/CD](cicd.md) - Docker in CI pipeline
- [Security](security.md) - Security configuration
