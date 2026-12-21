# Deployment Guide

Comprehensive guide for deploying DevLog in production.

## Contents

- [Prerequisites](#1-prerequisites)
- [Quick Start](#2-quick-start)
- [Environment Variables](#3-environment-variables)
- [Configuration](#4-configuration)
- [Granian ASGI Server](#5-granian-asgi-server)
- [Docker Deployment](#6-docker-deployment)
- [Backup and Restore](#7-backup-and-restore)
- [PostgreSQL Migration](#8-postgresql-migration-experimental)
- [Reverse Proxy Setup](#9-reverse-proxy-setup)
- [Rate Limiting](#10-rate-limiting)
- [Systemd Service](#11-systemd-service)
- [Monitoring](#12-monitoring)
- [Maintenance](#13-maintenance)
- [Security Checklist](#14-security-checklist)
- [Dependencies](#15-dependencies)
- [Vite for Admins](#16-vite-for-admins)
- [Operator CLI](#17-operator-cli)

---

## 1. Prerequisites

### Docker Production (Recommended)

- [Docker](https://docs.docker.com/get-docker/) 20.10+
- [Docker Compose](https://docs.docker.com/compose/install/) 2.0+
- A reverse proxy (nginx, Caddy, Traefik) for TLS termination and public access

### Local / Non-Docker

- Python 3.12 or later (tested with 3.12 and 3.13)
- pip
- Node.js 20+ — **only** when deploying from a source checkout. A release install
  uses the published wheel, which already contains the built frontend assets, so
  Node.js is not needed. The Docker image compiles the frontend in the container.
- SQLite built with FTS5 support (search falls back to `LIKE` without it; `scripts/install.sh` feature-detects FTS5 and warns)
- A reverse proxy (nginx, Caddy recommended)
- A domain with SSL certificate

---

## 2. Quick Start

### Docker Production (Recommended)

Install Docker and Docker Compose, point your domain at the VPS, then deploy the checkout:

```bash
git clone https://github.com/dbowm91/blog.git /opt/devlog-src
cd /opt/devlog-src
./scripts/deploy.sh --docker --domain blog.example.com
```

The script is the current deployment entry point. It prepares `.env`, generates missing `SECRET_KEY` and `ADMIN_PASSWORD` values without printing them, sets `BASE_URL`, `COMPOSE_PROFILES` and `CADDY_DOMAIN`, starts the stack, and waits for `http://127.0.0.1:5000/health`. It prints the public URL, admin URL and credentials file location. Existing secrets are kept.

For a deployment without the included TLS proxy, run `./scripts/deploy.sh --docker --no-tls`. The app is then available on the local host at `http://127.0.0.1:5000`; use a separate proxy if you need public access.

There are no published GitHub releases or tags, and `ghcr.io/dbowm91/blog:latest` does not exist. The release-based `scripts/install.sh` cannot resolve a latest release and is not a working deployment path yet. Use the checkout-based `scripts/deploy.sh`.

The script prints the admin panel URL after deployment.

**First-admin bootstrap:** `ADMIN_PASSWORD` and optional `ADMIN_EMAIL` are used when creating the initial administrator. Changing either later does not overwrite an existing password or email. Existing accounts are not automatically backfilled; add a recovery address in the admin user profile editor, or use `devlog admin create USERNAME --email ADDRESS --password-file FILE --update-existing` when resetting/promoting an existing account. The admin create form and profile editor also support email provisioning. Forgot-password accepts the admin username or registered email; the response stays generic when no deliverable email exists. Run `devlog doctor --check admin.email` to check that at least one administrator has a recovery email.

> **Local HTTP testing:** Set `SESSION_COOKIE_SECURE=false` in your `.env` when testing at `http://localhost:5000`, otherwise admin login cookies will not persist. Never use `SESSION_COOKIE_SECURE=false` in production behind HTTPS.

### Native Deployment

The native path is for small hosts that do not need Docker, such as a Raspberry Pi. It deploys the current checkout into a versioned virtual environment, installs systemd units and starts the web service:

```bash
./scripts/deploy.sh --native --domain blog.example.com
```

The defaults are prefix `/opt/devlog` and service account `devlog`. The script creates `<prefix>/releases/<version>/venv`, points `<prefix>/current` at that release, installs `/usr/local/bin/devlog`, creates the service account if needed, and runs system-scope onboarding. Onboarding writes `/etc/devlog/config.toml` and `/etc/devlog/.env`. The script installs and starts `devlog-web.service`, then waits for the health endpoint.

The unit runs as the service account, which reads its configuration and its secrets, so both files are handed to it as `root:devlog` with mode 0640. On the server the `devlog` command finds the installed configuration and env file on its own, so `devlog config check` and `devlog doctor` need no paths. A configuration warning is reported but does not stop the service; a configuration error does.

With `--domain`, the script installs `/etc/caddy/Caddyfile` and reloads Caddy when it is installed on the host. It does not install Caddy. Use `--prefix PATH` and `--service-user NAME` to override the native defaults. Run as root or with passwordless sudo.

For Docker, `--skip-build` reuses existing images. `--dry-run` prints the plan without changing anything. Run `./scripts/deploy.sh --help` for all options.

### Local Development (NOT for production)

```bash
git clone https://github.com/dbowm91/blog.git /opt/devlog-src
cd /opt/devlog-src

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export ADMIN_PASSWORD="your-strong-password-here"
export FLASK_APP=run:app
flask db upgrade

python run.py
```

The app listens on `0.0.0.0:5000` by default.

---

## Support Matrix

| Feature | Status | Notes |
|---------|--------|-------|
| SQLite with WAL | Supported | Default single-server database for v1 |
| PostgreSQL | Experimental | Not recommended for v1 production; health checks report unsupported for SQLite-specific features, and there is no PostgreSQL search provider |
| Local filesystem media | Supported | Default media backend |
| S3-compatible media | Experimental | Requires boto3; not CI-tested |
| Redis (cache/rate limiting) | Supported | Used in Docker production profile |
| Celery + Redis (async tasks) | Supported | Webhooks, image variants, transactional email, comment notifications; included in production compose profile |
| External TLS reverse proxy | Supported/recommended | Caddy/nginx/Traefik/cloud proxy to localhost app |
| Included Caddy profile | Optional | `reverse-proxy` profile; automatic TLS uses `CADDY_DOMAIN` |
| Included nginx profile | Optional alternative | `nginx` profile; certificates staged in `./nginx/certs` |
| Metrics endpoint | Supported when enabled | Disabled by default; secret required in production |
| Detailed health | Supported when protected | Basic health remains public; detailed health requires secret in production |

---

## 3. Environment Variables

Nonblank process environment values override env-file values, which override `config.toml` and built-in defaults. Blank optional values in either environment source are treated as unset; to clear a configured value, edit `config.toml` or use an explicit CLI override. Blank `SECRET_KEY` and `ADMIN_PASSWORD` remain missing and fail startup. **Required** variables must be set at runtime.

### Required Variables

| Variable | Description |
|---|---|
| `SECRET_KEY` | Flask session signing key. Generate: `python3 -c 'import secrets; print(secrets.token_hex(32))'` |
| `ADMIN_PASSWORD` | Password for the admin user |

### Runtime and Production Variables

The app refuses `SESSION_COOKIE_SECURE=false` outside debug/testing mode. Production behind HTTPS must set it to `true`.

| Variable | Default | Description |
|---|---|---|
| `BASE_URL` | `http://localhost:5000` | Set the public HTTPS origin before launch; absolute links, sitemap, RSS/Atom/JSON feeds, and email links use it |
| `FLASK_ENV` | — | Set to `production` for production deployments |
| `DEBUG` | `false` | Keep disabled in production |
| `ADMIN_USERNAME` | `admin` | Admin username |
| `ADMIN_EMAIL` | — | Initial administrator recovery email; existing accounts are not overwritten or backfilled |
| `SMTP_HOST` | — | SMTP server hostname; required for email delivery and scheduled newsletters |
| `SMTP_PORT` | `587` | SMTP server port |
| `SMTP_USER` | — | SMTP authentication username |
| `SMTP_PASSWORD` | — | SMTP authentication password |
| `FROM_ADDRESS` | `blog@example.com` | Sender address (supported environment name for `email.from_address`) |
| `SMTP_TIMEOUT` | `30` | SMTP connection timeout in seconds |
| `SESSION_COOKIE_SECURE` | `true` | Require HTTPS for session cookies. Set `false` only for local HTTP development |
| `PROXY_COUNT` | `1` | Number of reverse proxies in front of the app. Set `0` to disable `ProxyFix` |
| `API_KEY` | — | REST API authentication key. Generate: `python3 -c 'import secrets; print(secrets.token_hex(32))'` |
| `DATABASE_URL` | — | PostgreSQL connection string (fallback for `SQLALCHEMY_DATABASE_URI` — see Section 8) |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Celery broker URL (fallback: `REDIS_URL`) |
| `RATE_LIMIT_STORAGE_URI` | `redis://redis:6379/1` in Compose | Shared Flask-Limiter storage; production falls back to cache Redis then `REDIS_URL` |
| `LOG_FILE_ENABLED` | `false` | Also write to `/var/log/devlog/blog.log`; only enable with external rotation |
| `ENABLE_SCHEDULER` | `false` | Enable APScheduler (set `true` on exactly ONE container) |
| `HEALTH_CHECK_SECRET` | — | Secret for detailed `/health?detailed=true` endpoint. When set, detailed health requires the secret, supplied as the `X-Health-Secret` header, an `Authorization: Bearer <secret>` header, or a `?secret=` parameter |
| `METRICS_SECRET` | — | Secret for `/metrics` endpoint. Required in production when `ENABLE_METRICS=true` (no fallback) |
| `ENABLE_METRICS` | `false` | Enable `/metrics` endpoint. Must be `true` with `METRICS_SECRET` in production |

### Storage Variables

| Variable | Default | Description |
|---|---|---|
| `STORAGE_BACKEND` | `local` | Storage type: `local` or `s3` |
| `S3_BUCKET` | — | S3 bucket name (required for S3 backend) |
| `S3_REGION` | `us-east-1` | S3 region |
| `S3_ACCESS_KEY` | — | S3 access key |
| `S3_SECRET_KEY` | — | S3 secret key |
| `S3_ENDPOINT` | — | S3 endpoint URL (for S3-compatible services) |
| `S3_PUBLIC_URL` | — | Public CDN URL for S3 assets |

### Page View Buffer Variables

| Variable | Default | Description |
|---|---|---|
| `PAGE_VIEW_BUFFER_SIZE` | `0` | Buffer size (0 = disabled) |
| `PAGE_VIEW_FLUSH_INTERVAL` | `5` | Flush interval in seconds |

### Backup Encryption Variables

| Variable | Description |
|---|---|
| `BACKUP_ENCRYPTION_KEY` | AES-256-GCM encryption passphrase (min 12 chars) |

### Example Production Environment File

Create `/etc/devlog/.env` (chmod 600):

```bash
SECRET_KEY=your-64-char-hex-key-here
ADMIN_PASSWORD=your-strong-password
ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@example.com
BASE_URL=https://blog.example.com
FLASK_ENV=production
DEBUG=false
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=your-email@example.com
SMTP_PASSWORD=your-smtp-password
FROM_ADDRESS=blog@example.com
SMTP_TIMEOUT=30
SESSION_COOKIE_SECURE=true
PROXY_COUNT=1
API_KEY=your-api-key-hex
PAGE_VIEW_BUFFER_SIZE=100
PAGE_VIEW_FLUSH_INTERVAL=10
BACKUP_ENCRYPTION_KEY=your-encryption-passphrase
ENABLE_SCHEDULER=true
HEALTH_CHECK_SECRET=your-health-check-secret
ENABLE_METRICS=true
METRICS_SECRET=your-metrics-secret
```

Load with `EnvironmentFile=/etc/devlog/.env` in the systemd unit.

---

## 4. Configuration

### config.toml

Edit `config.toml` in the project root. Key sections:

```toml
[app]
title = "DevLog"
description = "A place for thoughts on code"
posts_per_page = 10
session_lifetime_hours = 24

[admin]
username = "admin"
email = "admin@example.com"  # Optional recovery address; do not put credentials here

[server]
host = "0.0.0.0"
port = 5000
debug = false  # MUST be false in production

[site]
base_url = "https://blog.example.com"  # Public URL (no trailing slash)

[email]
smtp_host = "smtp.gmail.com"
smtp_port = 587
smtp_user = ""         # Override with SMTP_USER env var
smtp_password = ""     # Override with SMTP_PASSWORD env var
from_address = "blog@example.com"
smtp_timeout = 30

[newsletter]
send_time = "08:00"               # HH:MM (24h)
confirmation_expiry_hours = 1
max_retry_attempts = 5
```

Configuration validation is a separate step, not a startup gate: the app factory
does not validate `config.toml`, so an invalid value is not rejected at boot.
Run the validator explicitly with `devlog config check` (or `devlog doctor`,
which includes a `config.validate` check). The one startup `RuntimeError` the
app does raise is the production metrics gate — `ENABLE_METRICS=true` with no
`METRICS_SECRET` in production.

Every configuration field is documented by the standalone CLI:

```bash
devlog config explain app.session_lifetime_hours
devlog config check
```

Configuration is resolved from three layers, highest precedence first: environment variables, then `config.toml`, then the built-in defaults. The typed schema lives in `app/config/model.py` (one frozen dataclass per section); `app/config_legacy.py` re-exports the historical flat names for backwards compatibility.

---

## 5. Granian ASGI Server

Granian is a Rust-based ASGI server with superior performance to Python alternatives.

### Installation

```bash
pip install granian
```

### Running

```bash
granian --interface asgi --workers 4 --host 127.0.0.1 --port 5000 app.asgi:asgi_app
```

### Worker Tuning

| Workers | CPU Cores | RAM |
|---|---|---|
| 2 | 1-2 | 512 MB+ |
| 4 | 2-4 | 1 GB+ |
| 8 | 4+ | 2 GB+ |

Start with `--workers 4` and adjust based on traffic.

### Timeout Configuration

Granian's default request timeout is 60 seconds, which is what the packaged
units use. granian 1.x exposes it as `--timeout`; granian 2.x replaced the
option with per-worker timeouts and rejects `--timeout` outright, so the
packaged command line does not pass it.

**Recommended timeouts:**
- 30 seconds for normal page requests
- 60 seconds for file uploads and newsletter sends
- 120 seconds for backup/restore operations

### Newsletter Scheduler Limitation

The app uses in-process APScheduler with file locking (`fcntl`) to prevent duplicate newsletter sends. The scheduler is gated by the `ENABLE_SCHEDULER` environment variable (default: `false`). Set `ENABLE_SCHEDULER=true` on exactly ONE container to run scheduled jobs.

**Single-server (recommended):**
- Multiple workers work fine—only one wins the file lock
- Use `--workers 1` for absolute simplicity

**Multi-server (not recommended):**
- `fcntl` file locking doesn't work across machines
- Options:
  1. Single worker per server
  2. External scheduler (Celery, cron)
  3. Distributed lock (Redis, etcd)

### Graceful Shutdown

Granian handles graceful shutdown automatically—waiting for in-flight requests to complete.

---

## 6. Docker Deployment

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) 20.10+
- [Docker Compose](https://docs.docker.com/compose/install/) 2.0+

### Quick Start

Deploy the current checkout with the canonical script:

```bash
git clone https://github.com/dbowm91/blog.git /opt/devlog-src
cd /opt/devlog-src
./scripts/deploy.sh --docker --domain blog.example.com
```

The script prepares `.env`, generates missing `SECRET_KEY` and `ADMIN_PASSWORD` values without printing them, writes `BASE_URL`, `COMPOSE_PROFILES` and `CADDY_DOMAIN`, builds and starts the stack, and waits for `http://127.0.0.1:5000/health`. The summary prints the public URL, admin URL and credentials file location. The Docker build creates the frontend assets inside the image; no local Node.js installation is required.

The `blog` service binds to `127.0.0.1:5000`. For a deployment without the included proxy, run `./scripts/deploy.sh --docker --no-tls` and use a separate reverse proxy if public access is needed. `--skip-build` reuses existing images.

### Compose Profiles

| Profile | Services | Use Case |
|---|---|---|
| `production` | `blog`, `celery`, `redis` | Core production stack; `blog` binds to `127.0.0.1:5000` |
| `reverse-proxy` | `caddy` | Caddy reverse proxy with automatic TLS from `CADDY_DOMAIN` |
| `nginx` | `nginx` | Alternative reverse proxy; certificates must be staged in `./nginx/certs` |
| `backup` | `backup` | Manual one-shot runner (`backup.py`), writing to `./backups`; Compose does not schedule it |

After `scripts/deploy.sh` writes `COMPOSE_PROFILES` to `.env`, plain `docker compose up -d` starts the selected stack. For manual operation, enable profiles explicitly. Use exactly one of `caddy` or `nginx`: both publish ports 80 and 443.

```bash
# Canonical public deployment: Caddy profile, automatic TLS
./scripts/deploy.sh --docker --domain blog.example.com

# Core stack without the included TLS proxy
docker compose --profile production up -d --build

# One-shot backup run (schedule this command externally if desired)
docker compose --profile backup run --rm backup
```

For the nginx alternative, stage `fullchain.pem` and `privkey.pem` in `./nginx/certs`, set `COMPOSE_PROFILES=production,nginx` in `.env`, and do not enable `reverse-proxy`.

The `backup` service runs `python3 backup.py --dir /backups` and mounts
`blog_data` at `/data`, so it backs up `/data/devlog.sqlite3` — the database
name the app actually uses — and writes the result to the `./backups` host
directory. `backup.py` resolves the database from the effective configuration
when `--db` is not given, and the container sets `DEVLOG_DATA_DIR=/data`, so no
path override is needed. It compresses by default and encrypts when
`BACKUP_ENCRYPTION_KEY` is set; an invalid configured key fails closed. This
Compose service is a one-shot runner, not a scheduler. For automatic backups,
either enable APScheduler on exactly one app container or schedule
`docker compose --profile backup run --rm backup` with a host timer, but not both.

The APScheduler job, Celery `run_backup_task`, and root `backup.py` default use
the automatic compression/encryption policy. The admin UI and `devlog backup
create` keep their explicit checkbox/flag choices.

### Environment Variables in Docker

Copy `.env.example` and fill in your values:

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Yes | Flask session signing key |
| `ADMIN_PASSWORD` | Yes | Admin login password |
| `ADMIN_USERNAME` | No | Admin username (default: `admin`) |
| `ADMIN_EMAIL` | No | Initial administrator recovery email; set it before first startup or provision existing accounts in the UI/CLI |
| `BASE_URL` | Production | Public HTTPS origin used by absolute links, sitemap, feeds, and email links |
| `FLASK_ENV` | No | Set to `production` |
| `DEBUG` | No | Keep `false` in production |
| `SMTP_HOST` | No | SMTP server hostname |
| `SMTP_PORT` | No | SMTP port (default: `587`) |
| `SMTP_USER` | No | SMTP username |
| `SMTP_PASSWORD` | No | SMTP password |
| `FROM_ADDRESS` | No | Sender address (`email.from_address`) |
| `SMTP_TIMEOUT` | No | SMTP timeout in seconds (default: `30`) |
| `SESSION_COOKIE_SECURE` | No | Must be `true` in production; false is refused outside debug/testing mode |
| `PROXY_COUNT` | No | Number of trusted reverse proxies |
| `API_KEY` | No | REST API authentication key |
| `STORAGE_BACKEND` | No | `local` or `s3` |
| `CDN_URL`, `S3_*` | No | Optional site CDN and S3-compatible storage configuration |
| `UPLOAD_FOLDER` | No | Optional upload-directory override; Docker defaults to `/data/uploads` |
| `ENABLE_SCHEDULER` | No | Enable APScheduler (default: `false`, set on ONE app container) |
| `HEALTH_CHECK_SECRET` | No | Secret for detailed `/health?detailed=true` endpoint |
| `METRICS_SECRET` | No | Secret for `/metrics` endpoint (required in production when `ENABLE_METRICS=true`) |
| `ENABLE_METRICS` | No | Enable `/metrics` endpoint (default: `false`) |
| `BACKUP_ENCRYPTION_KEY` | No | Key for encrypted backups; store a protected offline copy |

### Data Persistence

Docker Compose uses named volumes:

| Volume | Mount point | Contents |
|---|---|---|
| `blog_data` | `/data` | Runtime data directory (`DEVLOG_DATA_DIR`): the SQLite database and the filesystem-layout subdirectories |
| `blog_config` | `/etc/devlog` | `config.toml` and `.env` (`DEVLOG_CONFIG`, `DEVLOG_ENV_FILE`; `DEVLOG_CONFIG_FILE` is an alias) |
| `blog_logs` | `/var/log/devlog` | Log directory (`DEVLOG_LOG_DIR`) |

These persist across container restarts and upgrades.

The database lives at `/data/devlog.sqlite3` in the container. The application
resolves that path from `DEVLOG_DATA_DIR`; outside Docker the same default
resolves to `data/devlog.sqlite3` relative to the working directory. Override
it with `DEVLOG_DATABASE_PATH`, `SQLALCHEMY_DATABASE_URI`, or `DATABASE_URL`.

The image sets `DEVLOG_DATA_DIR=/data`, and the local media layout derives
uploads at `/data/uploads` inside the `blog_data` volume. The blog and Celery
services share that volume; nginx mounts it read-only, matching the
`/data/uploads/` aliases in `nginx/conf.d/blog.conf`. The generic `/static/`
location proxies asset requests to Flask; the upload aliases and attachment
regex are the explicit local-file exceptions. Other application media routes
are proxied to Flask. A separate uploads volume or `UPLOAD_FOLDER` override is
not needed for the default local-storage path. For S3, objects are outside this
volume and must be protected separately.

By default the app writes structured logs to stdout/stderr, which Docker captures
with its default logging driver (`docker compose logs`). Set `LOG_FILE_ENABLED=true`
to additionally append to `/var/log/devlog/blog.log` on the `blog_logs` volume. This
uses a watched file handler for external rotation; configure logrotate or another
external rotator rather than relying on in-process rotation.

### Updating the Container

```bash
# Pull latest code
git pull

# Rebuild and restart (includes frontend asset build)
docker compose --profile production up -d --build

# View logs
docker compose --profile production logs -f
```

### Health Check

The `/health` endpoint is split into two modes:

**Basic (no auth required)** — fast, for Docker healthchecks and uptime monitoring:
```bash
curl -f http://localhost:5000/health
```

Response:
```json
{
  "status": "ok",
  "checks": {
    "database": "ok",
    "scheduler": "running"
  },
  "timestamp": "2026-04-29T12:00:00+00:00"
}
```

**Detailed (requires secret)** — all 8 checks with details:
```bash
curl -H "X-Health-Secret: YOUR_HEALTH_CHECK_SECRET" "http://localhost:5000/health?detailed=true"
```

The secret may also be sent as a `Bearer` token or as `?secret=`. If
`HEALTH_CHECK_SECRET` is unset and the app runs in production mode, detailed
health returns `403`; a wrong secret returns `401`.

Response includes: database, scheduler, search, disk_space, db_integrity, redis, celery, backup_freshness — with status and detail for each. Only critical checks (database, scheduler, search, disk_space, db_integrity) affect overall status.

The container health check uses the basic endpoint:
```bash
docker inspect --format='{{.State.Health.Status}}' blog
```

### Pre-launch and staging verification

Run this checklist against HTTPS staging before launch. These are operator checks; this guide does not claim they have been executed.

- [ ] **Production environment:** set the real public HTTPS `BASE_URL`, strong `SECRET_KEY`, initial `ADMIN_PASSWORD`, `FLASK_ENV=production`, `DEBUG=false`, and `SESSION_COOKIE_SECURE=true`. The app refuses insecure session cookies outside debug/testing mode.
- [ ] Configure SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `FROM_ADDRESS`, `SMTP_TIMEOUT`), Redis/Celery, `HEALTH_CHECK_SECRET`, and `METRICS_SECRET` with `ENABLE_METRICS=true` if metrics are used. Set `PROXY_COUNT` to the actual trusted proxy count and keep `BACKUP_ENCRYPTION_KEY` in a separate secure location for restore.
- [ ] Set `ENABLE_SCHEDULER=true` on exactly one app container; leave it false on every other app container.
- [ ] Fetch `/sitemap.xml`, `/rss`, `/atom`, `/json`, and `/robots.txt`; confirm absolute URLs and the robots sitemap directive use the deployed `BASE_URL`, not localhost or the example hostname.
- [ ] Exercise real SMTP flows: newsletter subscribe confirmation and unsubscribe, contact notification, admin forgot-password/reset, and pending-comment notification when enabled (`COMMENT_NOTIFY_PENDING=true`).
- [ ] Check Redis is healthy, the Celery worker responds to `inspect ping`, queues drain after a test job, and the detailed health/metrics endpoints behave as configured.
- [ ] Create a backup, restore it into a scratch data directory/volume, and verify both the database and uploaded files resolve. Copy a verified backup offline and retain the encryption key separately. If S3 is used, verify/copy bucket objects independently; the local data-volume backup does not contain remote objects.
- [ ] Download a large media file and attachment while observing memory use; verify it does not grow in proportion to the full file size. Test video and audio playback, seeking, and chunked/range requests in a browser.
- [ ] If using S3, test upload, public/CDN URL generation, reads, media downloads, and video/audio playback against the actual bucket and endpoint.

**Generated image-based Compose template (`templates/docker/compose.yaml`):** it references `ghcr.io/dbowm91/blog:latest`, which is not published. Do not use that template to start a deployment until an image is published. The working checkout path uses the repository-root `docker-compose.yml` and `./scripts/deploy.sh`. In the template, Caddy is the `reverse-proxy` profile; the nginx alternative is in the `nginx` profile and needs `fullchain.pem` and `privkey.pem` staged under `./nginx/certs` (or the path set by `NGINX_CERT_DIR`). Both proxies publish ports 80 and 443, so enable only one.

### Production Scaling Caveats

1. **SQLite is single-writer**: Only one process can write at a time. Do not scale the blog service horizontally without migrating to PostgreSQL first.
2. **APScheduler uses file locking**: The in-process scheduler (`fcntl` lock) only coordinates workers on a single machine. In multi-container deployments, each container runs its own scheduler. Use Celery Beat or an external cron if you need single-scheduled-execution across replicas. Set `ENABLE_SCHEDULER=true` on exactly ONE container.
3. **Async jobs need Redis/Celery**: The `celery` service handles webhook delivery, image variant generation, confirmation and password-reset email, and pending-comment notifications. Without Redis, these jobs block the web process. The daily newsletter and the daily backup are not Celery tasks — APScheduler runs them in-process.
4. **The core production profile does not terminate TLS**: For public access, use Caddy in the `reverse-proxy` profile; it obtains certificates automatically for `CADDY_DOMAIN`. The `nginx` profile is the alternative and requires certificates staged in `./nginx/certs`. Both profiles publish ports 80 and 443, so enable exactly one. A host-level Caddy, nginx, Traefik or cloud proxy can also forward to `http://127.0.0.1:5000`.

### Production Docker Considerations

1. **Use a reverse proxy** (Caddy, nginx, Traefik) with HTTPS in front of Docker
2. **Set `BASE_URL`** to your public HTTPS origin (scheme and host)
3. **Configure rate limiting** at the proxy level (see Section 10)
4. **Back up the named volumes** regularly

**Backup volumes:**
```bash
docker run --rm -v blog_data:/data -v $(pwd):/backup alpine \
  tar czf /backup/blog_data_backup.tar.gz -C /data .
```

### Docker Network

The blog container publishes port 5000 bound to `127.0.0.1` (localhost only):

```yaml
services:
  blog:
    ports:
      - "127.0.0.1:5000:5000"  # Only bind to localhost
```

This is the default in `docker-compose.yml`. It prevents direct external access — only the reverse proxy (or local processes) can reach it.

### Environment File

Create `.env` from `.env.example`:

```bash
cp .env.example .env
# Edit with your values
```

Never commit `.env` to version control.

---

## 7. Backup and Restore

### Built-in Backup (Admin UI)

1. Go to `/admin/backup`
2. Click **Create Backup**
3. Optionally enable:
   - **Compression** — gzip reduces file size
   - **Encryption** — AES-256-GCM encryption (requires `BACKUP_ENCRYPTION_KEY`)
4. Backups appear in the list below

**Restore:**
1. Find your backup in the list
2. Click **Restore**
3. Confirm the action

**Warning:** Restoring overwrites all current data.

**Backup location:** `<data_dir>/backups` — `/var/lib/devlog/backups` for a
system install, `~/.local/share/devlog/backups` for a user install.

**Backup database path:** every backup path resolves the database from the
configured URI (`data/devlog.sqlite3` by default) — the **Create Backup**
button, scheduled jobs, and CLI use the same file. Automatic backups compress
by default and encrypt when `BACKUP_ENCRYPTION_KEY` is configured. Without a
key, production logs a warning and the backup is compressed but unencrypted;
an invalid configured key fails closed. Admin UI and `devlog backup create`
choices remain explicit. The admin restore path validates `.db`, `.db.gz`,
`.db.gpg`, and `.db.gz.gpg` content before replacing the database.

### Built-in Backup (CLI)

Backups are created via the admin UI (`/admin/backup`), the standalone
`devlog backup create` command, or the scheduled daily job. The following
Flask CLI commands are available for maintenance:

```bash
flask rebuild-search          # Rebuild full-text search index
flask cleanup-orphaned-images # Remove orphaned uploaded images
flask create-admin            # Create a new admin user (prompts for username)
flask promote-admin USERNAME  # Promote a user to admin
flask check-integrity         # Verify database integrity
flask export-data out.json    # Export data to JSON
flask import-data backup.json # Import data from JSON
flask seed                    # Seed database with sample content
```

See [Section 17: Operator CLI](#17-operator-cli) for the equivalent
`devlog` commands.

### Manual SQLite Backup

The SQLite database lives at `data/devlog.sqlite3` by default (override with
`DEVLOG_DATABASE_PATH`, `SQLALCHEMY_DATABASE_URI`, or `DATABASE_URL`).

```bash
# Live backup (safe during writes with WAL mode)
sqlite3 /var/lib/devlog/devlog.sqlite3 ".backup '/var/backups/blog/backup-$(date +%Y%m%d).db'"

# Portable SQL dump
sqlite3 /var/lib/devlog/devlog.sqlite3 ".dump" | gzip > /var/backups/blog/backup-$(date +%Y%m%d).sql.gz
```

### Off-site Backup Sync

The `scripts/sync_backups.sh` script syncs backups to remote storage.

It reads two environment variables:

| Variable | Default | Description |
|---|---|---|
| `BACKUP_DIR` | `<project>/backups` | Local backup directory to sync |
| `RCLONE_REMOTE` | — | rclone remote, e.g. `s3-backup:my-blog-backups` |

The application writes its own backups to `<data_dir>/backups`, so point
`BACKUP_DIR` at that directory unless you also copy the backups elsewhere.

**Install rclone:**
```bash
curl https://rclone.org/install.sh | sudo bash
```

**Configure rclone:**
```bash
rclone config  # Create remote (e.g., "s3-backup")
```

**Sync backups:**
```bash
# Sync to S3
RCLONE_REMOTE="s3-backup:my-blog-backups" ./scripts/sync_backups.sh

# Dry run
./scripts/sync_backups.sh --dry-run

# Verify
./scripts/sync_backups.sh --verify

# Cleanup local backups older than 14 days
./scripts/sync_backups.sh --cleanup 14
```

**Crontab for daily sync:**
```bash
0 4 * * * /opt/devlog-src/scripts/sync_backups.sh --verify --cleanup 7 >> /var/log/devlog/backup_sync.log 2>&1
```

### Backup Verification

The `app/backup_integrity.py` module verifies backup integrity:

```python
from app.backup_integrity import verify_backup_integrity, verify_backup_set

# Verify single backup
is_valid, message = verify_backup_integrity('/path/to/backup.db')

# Verify all backups in directory
results = verify_backup_set('/path/to/backups/')
```

**Verification checks:**
- File exists and is readable
- SQLite header is valid
- Required tables exist
- `PRAGMA integrity_check` passes

### Backup Retention

Recommended retention:
- Local: 7 days (with `--cleanup 7`)
- Off-site: 30 days

Adjust based on storage costs and compliance requirements.

### What to Back Up

Include in your backup strategy:

1. **Database:** `data/devlog.sqlite3` (plus its `-wal` / `-shm` sidecars) and `<data_dir>/backups`
2. **Uploads:** `/data/uploads` in the Docker data volume (or the object store, when using S3)
3. **Configuration:** `config.toml` (not secrets)
4. **Environment variables** (document separately)

### Restore Procedures

**From built-in backup:**
1. Go to `/admin/backup`
2. Click **Restore** on the backup
3. Confirm

The admin Restore action restores the SQLite database only; restore the paired uploads archive with the CLI below.

**From manual backup:**
```bash
# Stop the app
sudo systemctl stop blog

# Restore database
cp /var/backups/blog/backup-20260429.db /var/lib/devlog/devlog.sqlite3

# Restart
sudo systemctl start blog
```

**From encrypted backup:**
```bash
# Decrypt first (input: encrypted file path, output: decrypted file path)
python -c "from app.services.backup import decrypt_backup_file; decrypt_backup_file('backup.db.gpg', 'backup.db')"

# Then restore via admin panel: POST /admin/backup/restore/backup.db
# Or copy backup.db to <data_dir>/backups/ and use the admin UI
```

**Restoring uploads archive:**
Each `create_backup()` set pairs `blog_<timestamp>.db*` with `blog_<timestamp>_uploads.tar*` using the same `.gz`/`.gpg` suffix. Verify and restore it into the uploads directory:

```bash
devlog backup verify-uploads /var/backups/blog/blog_20260429_030000_uploads.tar
devlog backup list-uploads /var/backups/blog/blog_20260429_030000_uploads.tar
devlog backup restore-uploads /var/backups/blog/blog_20260429_030000_uploads.tar \
  --uploads-dir /var/lib/devlog/uploads --apply
```

`restore-uploads` refuses to run without `--apply` and refuses unsafe archive members, root targets, or symlink targets. Copy both members of a verified backup set off-site and keep `BACKUP_ENCRYPTION_KEY` separately. When `STORAGE_BACKEND=s3`, the uploads archive contains only the local uploads directory; back up bucket objects independently.

**Cross-version restore:**
If restoring from a different version:
1. Restore to empty database
2. Import data: `flask import-data backup.json`

---

## 8. PostgreSQL Migration (Experimental)

> **Warning:** PostgreSQL support is **experimental** and not recommended for v1 production. SQLite WAL is the supported production database for single-server deployments. PostgreSQL is not fully tested in CI, and SQLite-specific features (FTS5 search, PRAGMA integrity checks) report as `unsupported` in health checks when running on PostgreSQL.
>
> This section is provided for operators evaluating future migration paths. Do not use PostgreSQL in production without thorough testing of search, health, backup/restore, and migration behavior.

For single-server deployments, SQLite with WAL mode is sufficient and recommended. PostgreSQL support is planned for a future release when backend-specific search, health checks, and backup/restore are fully implemented.

### Prerequisites

- **PostgreSQL 13+**
- **psycopg2-binary** package

### Step 1: Install and Configure PostgreSQL

```bash
# Install PostgreSQL
sudo apt install postgresql postgresql-contrib

# Start PostgreSQL
sudo systemctl enable postgresql
sudo systemctl start postgresql

# Create database and user
sudo -u postgres psql
CREATE DATABASE blog;
CREATE USER blog_user WITH PASSWORD 'your_secure_password';
GRANT ALL PRIVILEGES ON DATABASE blog TO blog_user;

# Grant schema permissions
\c blog blog_user
GRANT ALL ON SCHEMA public TO blog_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO blog_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO blog_user;

\q
```

### Step 2: Install Python Dependencies

```bash
pip install psycopg2-binary
```

### Step 3: Configure Database URL

```bash
export DATABASE_URL="postgresql://blog_user:your_secure_password@localhost/blog"
```

Or add to `config.toml`:
```toml
[database]
uri = "postgresql://blog_user:your_secure_password@localhost/blog"
```

### Step 4: Export SQLite Data

```bash
# Backup SQLite
cp data/devlog.sqlite3 data/devlog.sqlite3.sq3-backup

# Export to CSV
mkdir -p migration_temp
sqlite3 data/devlog.sqlite3 << 'EOF'
.mode csv
.headers on
.output migration_temp/users.csv
SELECT * FROM users;
.output migration_temp/posts.csv
SELECT * FROM posts;
-- (export all tables)
EOF
```

### Step 5: Run Migrations

```bash
export SECRET_KEY="your-secret"
export ADMIN_PASSWORD="your-admin"
export DATABASE_URL="postgresql://blog_user:your_secure_password@localhost/blog"
flask db upgrade
```

### Step 6: Import Data

Prefer the built-in export/import tooling over hand-written SQL, because it
carries the column mapping with it:

```bash
# Export from SQLite before the cut-over
flask export-data migration_temp/export.json

# Import into PostgreSQL after the cut-over
flask import-data migration_temp/export.json
```

The standalone CLI offers the same two operations (`devlog data export`,
`devlog data import`); `devlog data import --dry-run` validates a file without
writing to the database.

### Step 7: Search Is Not Available on PostgreSQL

There is no PostgreSQL search backend. `app/services/search/` ships two
providers: `sqlite.py` (the working one) and `postgresql.py` (a stub). The
stub implements the `SearchProvider` interface, but every method raises
`ConfigurationError` — it is not an implementation, and the code base contains
no `tsvector` columns and no `pg_trgm` usage.

Search therefore stays on SQLite FTS5 only. `get_search_provider()` returns
the stub whenever `SEARCH_PROVIDER` is `postgresql`, and every one of its
methods then raises `ConfigurationError` at request time. In `config.toml`,
`[search] provider` is validated against `sqlite`, `meilisearch` and
`typesense`, so `provider = "postgresql"` is rejected as an invalid enum
value. The detailed health check reports `search` as `unsupported` on a
PostgreSQL database.

Running PostgreSQL means running without full-text search. Adding one would
mean writing the provider: port the `SearchProvider` interface in
`app/services/search/` to `tsvector` queries, add the index columns and a
migration, and register the provider so the configuration validator accepts
it. That work has not been done.

### Step 8: Verify Migration

Test:
- [ ] View posts on homepage
- [ ] Search functionality — expected to be unavailable on PostgreSQL
- [ ] Admin login
- [ ] Create/edit a post
- [ ] Analytics
- [ ] Newsletter send
- [ ] Backup/restore

### PostgreSQL vs SQLite

| Feature | SQLite | PostgreSQL |
|---|---|---|
| Connection | File-based | TCP socket |
| Writes | Serialized | True concurrent |
| Full-text search | FTS5 | Not implemented — the `SearchProvider` stub raises `ConfigurationError` |
| Backup | Copy file | pg_dump |
| Connection pooling | Not needed | Use pgbouncer |

---

## 9. Reverse Proxy Setup

### Caddy (Docker Compose and native)

For Docker deployments, the `caddy` service uses `caddy:2-alpine` in the `reverse-proxy` profile. It publishes ports 80 and 443 and runs `caddy reverse-proxy --from https://${CADDY_DOMAIN:-localhost} --to blog:5000`. Set `CADDY_DOMAIN` to the public hostname; Caddy obtains and renews TLS certificates automatically. `./scripts/deploy.sh --docker --domain blog.example.com` writes the domain to `.env` and enables `production,reverse-proxy`.

For native deployment, `./scripts/deploy.sh --native --domain blog.example.com` renders and installs the host Caddyfile at `/etc/caddy/Caddyfile`, then reloads Caddy if it is installed. The script does not install host Caddy.

### nginx (alternative)

The included nginx service is in the `nginx` profile, not `reverse-proxy`. Stage `fullchain.pem` and `privkey.pem` in `./nginx/certs` before enabling it; `${NGINX_CERT_DIR:-./nginx/certs}` is mounted read-only at `/etc/nginx/certs` inside the container. Caddy and nginx both publish ports 80 and 443, so enable exactly one. The configuration below shows a host-level nginx proxy; set certificate file paths to the files available on that host.

```nginx
server {
    listen 443 ssl http2;
    server_name blog.example.com;

    ssl_certificate     /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;

    # Flask owns the static asset paths and serves upload/media routes.
    location /static/ {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        expires 1y;
        add_header Cache-Control "public, immutable";
        access_log off;
    }

    # Proxy to app
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }

    client_max_body_size 16M;
}

# HTTP to HTTPS redirect
server {
    listen 80;
    server_name blog.example.com;
    return 301 https://$host$request_uri;
}
```

### nginx with Rate Limiting

```nginx
http {
    limit_req_zone $binary_remote_addr zone=login:10m rate=5r/m;
    limit_req_zone $binary_remote_addr zone=admin:10m rate=20r/m;

    server {
        location = /login {
            limit_req zone=login burst=5 nodelay;
            limit_req_status 429;
            proxy_pass http://127.0.0.1:5000;
        }

        location = /admin/login {
            limit_req zone=login burst=5 nodelay;
            limit_req_status 429;
            proxy_pass http://127.0.0.1:5000;
        }

        location /admin/ {
            limit_req zone=admin burst=10 nodelay;
            limit_req_status 429;
            proxy_pass http://127.0.0.1:5000;
        }
    }
}
```

### Caddy rate limiting

Caddy has no built-in rate limiting. It needs a plugin (for example
`caddy-ratelimit`) or a WAF in front of it.

```caddy
blog.example.com {
    reverse_proxy 127.0.0.1:5000

    # Rate limiting
    @login path /login /admin/login
    handle @login {
        rate_limit 5 1m
        reverse_proxy 127.0.0.1:5000
    }
}
```

---

## 10. Rate Limiting

Login-route rate limiting is configured at the reverse proxy level. The application
deliberately does **not** rate limit the login routes, so the proxy is the
only thing standing between a brute-force attempt and the login handler. Other
Flask-Limiter rules use shared storage in production: Compose defaults
`RATE_LIMIT_STORAGE_URI` to `redis://redis:6379/1`; outside Compose the config falls
back to `[redis].cache_url`, then `[redis].url`. Development defaults to in-memory
storage unless a URI is explicitly set. The app warns if production still resolves to
in-memory storage. The application also keeps per-account lockout
(`MAX_FAILED_ATTEMPTS`, `LOCKOUT_DURATION_MINUTES`).

### Recommended Limits

| Endpoint | Limit |
|---|---|
| `/login` | 5 req/min |
| `/admin/login` | 5 req/min |
| `/admin/*` | 20 req/min |
| `/api/*` | 20 req/min |
| Public read routes | 1200 req/min (application `PUBLIC_READ_LIMIT`) |

### Cloudflare WAF

For Cloudflare deployments, use custom rules:

1. **Login protection:** Rate limit `/login` and `/admin/login` at 5 req/min
2. **Admin protection:** Rate limit `/admin/*` at 20 req/min

### Troubleshooting Rate Limiting
- **429 Too Many Requests**: Check if your IP is hitting rate limits, especially for admin routes. Adjust limits in nginx/Caddy config if needed.
- **Rate limits not applying**: Verify `limit_req_zone` is correctly configured for the right keys (e.g., `$binary_remote_addr` for per-IP limits).
- **Cloudflare conflicts**: If using Cloudflare WAF rate limiting, ensure limits align with reverse proxy limits to avoid double-limiting.
- **Behind no proxy at all**: there is no application-layer limit on the login routes, so a bare deployment must put a proxy or WAF in front of it.

---

## 11. Systemd Service

### Service account and directories (system installs only)

The rendered units run as the unprivileged `devlog` account. The current
checkout-based native deploy script creates that account if it is missing. For
a manual system install, create it before onboarding so onboarding can hand
the data and log directories to it:

```bash
sudo useradd --system --home-dir /var/lib/devlog --shell /usr/sbin/nologin devlog
```

Onboarding creates `/var/lib/devlog` (data), `/var/lib/devlog/backups` and
`/var/log/devlog` (logs), and gives them to the service account when it runs
as root. `/run/devlog` needs no setup: the unit declares `RuntimeDirectory=devlog`,
so systemd creates it on every start and removes it on stop.

If you skipped the account, onboarding warns and the service cannot start:

```bash
devlog doctor --check fs.service_account
```

### Rendering and installing the units

The packaged renderer produces the units for you. Render them, review them,
and install them:

```bash
devlog deploy render --mode system --json --print   # print the rendered units to stdout
devlog deploy render --mode system --output /tmp/units   # write the units to a directory
devlog deploy install --mode system           # write them to their system directories
devlog deploy check --mode system             # report drift
```

`devlog deploy install --mode system` writes `devlog-web.service`,
`devlog-worker.service` and `devlog-scheduler.service`. The worker unit is only
rendered when a Celery broker is configured and the scheduler unit only when
the scheduler is enabled, so a default install writes just `devlog-web.service`.
Render, install and check validate the deployment context and every rendered
artifact before writing; install records actually installed files in
`/etc/devlog/.devlog-manifest.json` (or `<base-dir>/.devlog-manifest.json`),
and check compares installed files against that manifest. A missing or corrupt
manifest is an explicit failure, stale entries are reported, and unmanaged files
are informational warnings. Existing targets are skipped unless `--force`; use
`--force` to apply changes to managed files.

The web unit looks like this:

```ini
[Unit]
Description=DevLog Blog CMS (version 1.0.0)
After=network.target
Documentation=https://github.com/dbowm91/blog

[Service]
Type=simple
User=devlog
Group=devlog
EnvironmentFile=/etc/devlog/.env
Environment=DEVLOG_CONFIG=/etc/devlog/config.toml
Environment=DEVLOG_ENV_FILE=/etc/devlog/.env
Environment=DEVLOG_DATA_DIR=/var/lib/devlog
Environment=DEVLOG_LOG_DIR=/var/log/devlog
Environment=DEVLOG_RUNTIME_DIR=/run/devlog
ExecStartPre=/opt/devlog/current/venv/bin/devlog config check --config /etc/devlog/config.toml --allow-warnings
ExecStartPre=/usr/bin/test -d /run/devlog
ExecStartPre=/usr/bin/test -d /var/lib/devlog
ExecStartPre=/usr/bin/test -d /var/log/devlog
ExecStart=/opt/devlog/current/venv/bin/python -m granian --interface asgi --workers 4 --host 127.0.0.1 --port 5000 app.asgi:asgi_app
WorkingDirectory=/opt/devlog/current
StandardOutput=journal
StandardError=journal
Restart=on-failure
RestartSec=5
TimeoutStartSec=30
UMask=0027
RuntimeDirectory=devlog

# Security hardening
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/run/devlog /var/lib/devlog /var/log/devlog

[Install]
WantedBy=multi-user.target
```

Notes on the paths:

- `/opt/devlog/current` is the installer's `current` symlink — it points at
  the versioned release directory `/opt/devlog/releases/<version>`.
- `--host` and `--port` must be given explicitly. granian's own defaults are
  `127.0.0.1:8000`, which is not where the reverse proxy is listening. The
  renderer takes both values from `config.toml` `[server] host` and `port`.
- `WorkingDirectory` must be the release directory. `app.asgi:asgi_app` is
  imported from the installed package, and `migrations/` ships inside it.
- `RuntimeDirectory=devlog` makes systemd create `/run/devlog` on every start.
  `/run` is a tmpfs, so the directory does not survive a reboot and cannot be
  created once and forgotten.
- The five `Environment=` lines hand the resolved config, env-file, data, log
  and runtime paths to Granian; secrets remain only in `EnvironmentFile`.
- The `ExecStartPre=/usr/bin/test -d …` lines are deliberate: the unit refuses
  to start rather than running with a missing data, log or runtime directory.

**Enable and start:**
```bash
sudo systemctl daemon-reload
sudo systemctl enable devlog-web
sudo systemctl start devlog-web
sudo journalctl -u devlog-web -f
```

If you would rather write the unit by hand, keep the same paths — the
rendered unit is the reference the installer and the runtime both expect.

---

## 12. Monitoring

### Health Check

```bash
# Basic health (fast, no auth — use for uptime monitoring)
curl http://127.0.0.1:5000/health

# Detailed health (requires the secret when HEALTH_CHECK_SECRET is set)
curl -H "X-Health-Secret: YOUR_HEALTH_CHECK_SECRET" "http://127.0.0.1:5000/health?detailed=true"

# The same secret also works as a bearer token or a query parameter
curl -H "Authorization: Bearer YOUR_HEALTH_CHECK_SECRET" "http://127.0.0.1:5000/health?detailed=true"
curl "http://127.0.0.1:5000/health?detailed=true&secret=YOUR_HEALTH_CHECK_SECRET"
```

`_provided_secret()` in `app/routes/public/meta.py` accepts the `Authorization:
Bearer <secret>` header, then the `X-Health-Secret` header, then the `?secret=`
query parameter. With no `HEALTH_CHECK_SECRET` configured, detailed mode is
open in development and returns 403 in production.

Basic response:
```json
{
  "status": "ok",
  "checks": {
    "database": "ok",
    "scheduler": "running"
  },
  "timestamp": "2026-04-29T12:00:00+00:00"
}
```

Detailed response includes all checks: database, scheduler, search, disk_space, db_integrity, redis, celery, backup_freshness.

### Metrics

```bash
# Requires METRICS_SECRET in production when ENABLE_METRICS=true
curl -H "X-Metrics-Secret: YOUR_METRICS_SECRET" http://127.0.0.1:5000/metrics
```

When `ENABLE_METRICS=false` (default), `/metrics` returns 404. Set
`ENABLE_METRICS=true` to enable it; in production `METRICS_SECRET` is then
required, and the app refuses to start without it. In development the endpoint
is served without a secret when none is configured.

### Application Logs

Systemd units write stdout/stderr to the journal, and Docker captures the same
stream through its logging driver. Set `LOG_FILE_ENABLED=true` to additionally
write `<DEVLOG_LOG_DIR>/blog.log` through a watched file handler designed for
external rotation; configure logrotate or another external rotator rather than
in-process rotation. `devlog deploy render` emits a logrotate policy when
`logging.file_enabled` is true.

```bash
tail -f /var/log/devlog/blog.log
```

Or via journalctl:
```bash
journalctl -u devlog-web -f
```

### Uptime Monitoring

Use `/health` endpoint with:
- [Uptime Robot](https://uptimerobot.com/) — use the basic `/health` endpoint (no auth)
- [Healthchecks.io](https://healthchecks.io/) — use the basic `/health` endpoint
- [Pingdom](https://pingdom.com/) — use the basic `/health` endpoint

---

## 13. Maintenance

### Cron Jobs

```bash
# Weekly integrity check (Sunday 2 AM)
0 2 * * 0 cd /opt/devlog-src && flask check-integrity >> logs/integrity.log 2>&1

# Weekly search rebuild (Sunday 3 AM)
0 3 * * 0 cd /opt/devlog-src && flask rebuild-search >> logs/search.log 2>&1

# Monthly cleanup (1st of month 4 AM)
0 4 1 * * cd /opt/devlog-src && flask cleanup-orphaned-images >> logs/cleanup.log 2>&1
```

### Newsletter Scheduler

The scheduler runs in-process via APScheduler — no external cron needed. It is gated by the `ENABLE_SCHEDULER` environment variable (default: `false`); set it on exactly ONE container in multi-container deployments.

When enabled it runs four jobs:

| Job | Schedule | Notes |
|---|---|---|
| Scheduled post publishing | Every 5 minutes | Publishes posts whose `scheduled_publish_at` has passed |
| Subscriber cleanup | Every 5 minutes | Deletes unconfirmed subscribers past their confirmation window |
| Daily newsletter | `08:00` (`[newsletter] send_time`) | Only scheduled when `SMTP_HOST` is set |
| Daily backup | `02:00` | Writes to `<data_dir>/backups/` |

Each job takes a file lock first, so multiple workers on one host do not
duplicate work.

The scheduled backup resolves the database from the configured URI and the
backup directory from `[backup] data_backup_dir`, resolved against the data
directory — the same rules the admin panel and `devlog backup create` use. See
[Section 7: Backup and Restore](#7-backup-and-restore).

### Background Jobs: Celery vs APScheduler

DevLog uses two complementary systems for background work:

| System | What it does | Where it runs |
|--------|-------------|---------------|
| **APScheduler** | Runs scheduled jobs in-process (daily newsletter send, post publishing, daily backup, subscriber cleanup) | In-process, gated by `ENABLE_SCHEDULER=true` on one container |
| **Celery** | Executes async jobs (webhook delivery, image variants, confirmation and password-reset email, pending-comment notifications) | Dedicated `celery` service in the production compose profile |

**How they interact:** they do not. APScheduler calls its jobs directly — the
newsletter job calls `send_newsletter(...)` inline and the backup job calls
`app.services.backup.run_daily_backup` — and never enqueues into Celery. The
Celery tasks `send_newsletter_task` and `run_backup_task` in `app/tasks.py`
have no call sites. The production compose profile includes both: APScheduler
on the blog container, Celery as a separate worker for the tasks listed above.

---

## 14. Security Checklist

- [ ] `SECRET_KEY` is random 64-character hex string
- [ ] `ADMIN_PASSWORD` is strong (12+ chars, mixed case, numbers, symbols)
- [ ] `config.toml` is NOT tracked in git (only `config.toml.example` is committed)
- [ ] `FLASK_ENV=production` and `DEBUG=false`
- [ ] `BASE_URL` uses the public `https://` origin
- [ ] HTTPS enforced at reverse proxy (redirect from HTTP, HSTS header)
- [ ] `SESSION_COOKIE_SECURE=true` (the app refuses false outside debug/testing mode)
- [ ] `PROXY_COUNT` set correctly for proxy setup (affects rate limiting and session IP binding via `ProxyFix`)
- [ ] `HEALTH_CHECK_SECRET` set to gate detailed health endpoint
- [ ] `METRICS_SECRET` set and `ENABLE_METRICS=true` to gate `/metrics` endpoint
- [ ] Generic `/static/` assets are proxied to Flask; upload and media routes resolve through the configured proxy
- [ ] Rate limiting configured for `/login` and `/admin/login` (5 req/min) and `/admin/` (20 req/min, `burst=10 nodelay`) at the reverse proxy — the application does not rate limit the login routes; `/health` stays exempt
- [ ] `data/devlog.sqlite3` not in a web-accessible directory
- [ ] `/data/uploads/` permissions restricted (or S3 bucket access restricted)
- [ ] SMTP credentials via environment variables
- [ ] Regular backups configured

---

## 15. Dependencies

| Package | Purpose |
|---|---|
| Flask | Web framework |
| SQLAlchemy | ORM |
| Flask-Login | Session management |
| Flask-Migrate | Database migrations |
| Werkzeug | Password hashing, WSGI/ASGI |
| asgiref | ASGI adapter |
| markdown | Markdown rendering |
| nh3 | HTML sanitization |
| APScheduler | Scheduled jobs (newsletter, post publishing, subscriber cleanup, daily backup) |
| granian | ASGI server |

For Python version requirements, see `pyproject.toml`.

---

## 16. Vite for Admins

Vite is used for frontend asset bundling with content hashing for cache busting.

### How Vite Works
- **Development**: `npm run dev` starts Vite dev server with HMR (Hot Module Replacement)
- **Production**: `npm run build` generates content-hashed assets in `app/static/dist/`
- Flask's `vite_asset()` helper maps unhashed paths to hashed filenames via `manifest.json`

### Docker Builds

Docker builds frontend assets automatically via a multi-stage Dockerfile. The Node builder stage runs `npm ci` and `npm run build`, and the runtime image includes the compiled assets. No manual build step is needed for Docker deployments.

### Manual Builds (Non-Docker)

**A release install needs no build step.** The published wheel already contains
the built frontend assets (`app/static/dist/`), so `scripts/install.sh` and the
installer pull in a ready-to-serve release.

Build assets by hand only when you deploy from a **source checkout** (a git
clone rather than a release):

```bash
npm ci
npm run build
```

Verify the build produced the manifest:

```bash
test -f app/static/dist/.vite/manifest.json && echo "Build OK"
```

Onboarding checks for the same file and refuses to finish without it, so a
missing build is reported at install time rather than as 404s on every page.

### Admin Tasks
- **Rebuild assets**: After changing JS/CSS files, run `npm run build` and restart the app
- **Check manifest**: Verify `app/static/dist/.vite/manifest.json` exists after build
- **Troubleshooting**: If assets return 404, ensure `vite_asset()` is used in templates instead of `url_for('static', ...)`
- **Content hashing**: Hashed filenames (e.g., `main-BVtPp-ke.js`) allow aggressive caching (`Cache-Control: max-age=31536000, immutable`)

---

## 17. Operator CLI

`devlog` is the standalone operator CLI. It is installed with the package
(`pip install -e .` in a checkout, or from a wheel) and is the primary
interface for inspecting and repairing a deployment. The Flask CLI commands
(`flask ...`) remain available as compatibility wrappers over the same
underlying services, and still cover a few things `devlog` does not expose
(`flask seed`, `flask shell`, `flask create-admin`).

```bash
devlog --help
devlog --config /etc/devlog/config.toml --env-file /etc/devlog/.env <command>
```

Global flags: `--config`, `--env-file`, `--json`, `--quiet`, `--verbose`,
`--no-color`.

On a host that carries a system installation the command line resolves the
configuration and the env file of that installation, so `devlog config check`
and `devlog doctor` work without naming any path. Naming a path still wins,
which is how another installation is inspected.

### Command Groups

| Group | Commands | Purpose |
|---|---|---|
| `config` | `check`, `show`, `explain`, `paths`, `init`, `migrate` | Inspect, validate and scaffold `config.toml` |
| `admin` | `create`, `promote`, `reset-password`, `list` | Manage admin accounts |
| `db` | `check`, `rebuild-search`, `status`, `migrate` | Database integrity, FTS rebuild, migrations |
| `themes` | `list`, `validate`, `inspect`, `refresh`, `paths`, `accessibility` | Manage the Halloy theme catalogue |
| `backup` | `create`, `verify`, `inspect` | Create and verify backups |
| `data` | `export`, `import` | Export/import posts, subscribers, tags and pages |
| `media` | `scan`, `cleanup` | Find and remove orphaned uploads |
| `onboard` | `detect`, `plan`, `run`, `resume` | First-run and reconfiguration onboarding |
| `paths` | `status`, `discover-legacy`, `migrate`, `check` | Inspect and migrate the filesystem layout |
| `deploy` | `render`, `install`, `check` | Render and install systemd/compose/proxy units |
| `doctor` | — | Run 76 diagnostic checks across 20 categories (a top-level command, not a group) |
| — | `start`, `stop`, `restart`, `status`, `logs` | Manage the service (top-level commands, not a `lifecycle` group) |
| — | `serve`, `worker`, `scheduler` | Run the ASGI server, Celery worker or scheduler in the foreground |

### Common Operations

```bash
# Validate the effective configuration
devlog config check --production

# Explain a single field, with its source
devlog config explain app.session_lifetime_hours

# Show resolved values and where each came from
devlog config show --effective

# Run every diagnostic check
devlog doctor

# Manage admin recovery email (profile editor can update existing accounts)
devlog admin create backup-admin --email admin@example.com --password-file /secure/admin-password.txt
devlog doctor --check admin.email

# Run one check, or one category, and apply safe fixes
devlog doctor --check db.sqlite_integrity
devlog doctor --category security
devlog doctor --fix-safe

# Create, verify and inspect backups
devlog backup verify /var/lib/devlog/backups/blog_20260429_030000.db
devlog backup inspect /var/lib/devlog/backups/blog_20260429_030000.db

# Inspect the filesystem layout
devlog paths status
devlog paths check

# Theme catalogue
devlog themes list --warnings
devlog themes validate "themes/Catppuccin Mocha.toml"
devlog themes accessibility --strict
```

`devlog doctor --list-checks` prints the full check registry. Checks are
grouped into 20 categories (`installation`, `configuration`, `secrets`,
`filesystem`, `database`, `search`, `assets`, `themes`, `storage`, `email`,
`redis`, `celery`, `scheduler`, `backup`, `deployment`, `service`, `proxy`,
`health`, `capacity`, `security`).

---

## 18. GitHub Repository Settings

These settings must be configured via the GitHub web UI (not files):

### Repository Topics
Add topics in **Settings > General > Topics**: `flask`, `blog`, `cms`, `sqlite`, `newsletter`, `python`

### Security
- Enable **Security advisories** (Settings > Security)
- Add `SECURITY.md` for vulnerability reporting (if not already present)

### Branch Protection Rules
For the `main` branch, configure in **Settings > Branches > Branch protection rules**:
- Require pull request reviews before merging
- Require status checks to pass (CI workflows)
- Require branches to be up to date before merging
- Optionally require signed commits

### About Section
Set in **Settings > General > About**:
- Description: "Flask-based blog CMS with newsletter, FTS5 search, and 2FA"
- Website: Your deployment URL
- Topics: `flask`, `blog`, `cms`, `python`
