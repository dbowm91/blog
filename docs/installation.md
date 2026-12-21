# Installation

Complete installation guide for DevLog blog CMS.

## Quick Start (Recommended)

Deploy the current checkout with `scripts/deploy.sh`. Docker is the canonical path:

```bash
git clone https://github.com/dbowm91/blog.git /opt/devlog-src
cd /opt/devlog-src
./scripts/deploy.sh --docker --domain blog.example.com
```

The script creates or updates `.env`, generates missing `SECRET_KEY` and `ADMIN_PASSWORD` values without printing them, starts the Compose stack, and waits for `http://127.0.0.1:5000/health`. It prints the public URL, admin URL and credentials file location. Use `./scripts/deploy.sh --docker` when you do not need the included TLS proxy; `--no-tls` explicitly skips that proxy. The script supports `--dry-run`, `--skip-build` and `--help`.

There are no published GitHub releases or tags. `scripts/install.sh` resolves the latest release through the GitHub API and fails because no release exists. The `ghcr.io/dbowm91/blog:latest` image is also not published. Do not use the release installer as the current deployment path; use the checkout-based script.

For small hosts without Docker, including Raspberry Pi, use the native path:

```bash
./scripts/deploy.sh --native --domain blog.example.com
```

Native deployment uses `/opt/devlog` and service account `devlog` by default. `--prefix PATH` and `--service-user NAME` override those values. It installs the current checkout into a versioned virtualenv, writes `/etc/devlog/config.toml` and `/etc/devlog/.env`, installs and starts `devlog-web.service`, and waits for the health endpoint. With `--domain`, it installs `/etc/caddy/Caddyfile` and reloads Caddy if installed on the host; it does not install Caddy. Run as root or with passwordless sudo.

### Service account (manual system installs)

The native deployment script creates the unprivileged service account `devlog` if it is missing. For a manual system install outside that script, create the account before onboarding:

```bash
sudo useradd --system --home-dir /var/lib/devlog --shell /usr/sbin/nologin devlog
```

Onboarding creates `/var/lib/devlog`, `/var/lib/devlog/backups` and
`/var/log/devlog` and gives them to the service account when it runs as root.
`/run/devlog` is created by systemd itself at every start
(`RuntimeDirectory=devlog`). If the account is missing, onboarding warns and
the service cannot start — `devlog doctor --check fs.service_account` reports
it.

### Release installer options

`scripts/install.sh` is a release-based installer, not a checkout deployer. Its release options are only usable after a GitHub release is published. See `scripts/install.sh --help` for its current option list.

### Release installation layout

Native system install:

```
/opt/devlog/releases/X.Y.Z/venv/    # Versioned release with venv
/opt/devlog/current -> /opt/devlog/releases/X.Y.Z  # Symlink to active release
/usr/local/bin/devlog -> /opt/devlog/current/venv/bin/devlog  # Launcher
```

User install (`--user`):

```
~/.local/share/devlog/releases/X.Y.Z/venv/
~/.local/share/devlog/current -> ~/.local/share/devlog/releases/X.Y.Z
~/.local/bin/devlog -> ~/.local/share/devlog/current/venv/bin/devlog
```

The user-scope prefix is `${XDG_DATA_HOME:-~/.local/share}/devlog` and the launcher is
`${XDG_BIN_HOME:-~/.local}/bin/devlog`. In both scopes the `current` symlink sits at the
**prefix root**, not inside `releases/`.

### Supply Chain Safety

When a GitHub release is published, `scripts/install.sh` verifies SHA-256 checksums before installation and downloads artifacts over HTTPS from GitHub Releases. See `scripts/check_release_artifacts.py` for artifact verification.

No release or tag has been published, so these artifacts and their `checksums.txt` manifest are not currently available. The release workflow is configured to produce a wheel, an sdist, a Docker bundle and checksums when a release is published. The installer skips manifest entries for artifacts it did not download; a mismatch on a downloaded artifact aborts the install. Verification is skipped entirely only when `checksums.txt` itself is absent from a release.

## Prerequisites

- Python 3.12+
- Node.js 20 (for local development; Docker builds handle this automatically)
- SQLite (bundled with Python)
- Git

## Docker Production

### Checkout deployment

Use the current checkout with the deployment script. This is the working deployment path until a GitHub release and container image are published:

```bash
git clone https://github.com/dbowm91/blog.git /opt/blog
cd /opt/blog
./scripts/deploy.sh --docker --domain blog.example.com
```

The script prepares `.env`, generates missing `SECRET_KEY` and `ADMIN_PASSWORD` values without printing them, sets `BASE_URL`, `COMPOSE_PROFILES` and `CADDY_DOMAIN`, builds the stack, and waits for `http://127.0.0.1:5000/health`. It prints the public URL, admin URL and credential file location. Use `./scripts/deploy.sh --docker` without the included proxy, or add `--no-tls` to explicitly skip TLS proxy setup. Docker builds frontend assets inside the container; no local Node.js installation is required.

The `blog` service binds to `127.0.0.1:5000`. For public access, use the included Caddy service with automatic TLS, or configure an external reverse proxy.

> **Local HTTP testing:** Set `SESSION_COOKIE_SECURE=false` in your `.env` when testing at `http://localhost:5000`, otherwise admin login cookies will not persist. The app refuses to start with that setting unless debug mode is on, so run the local server with `DEBUG=true` as well — it enables the Werkzeug debugger, so keep it bound to `127.0.0.1`. Never use `SESSION_COOKIE_SECURE=false` in production behind HTTPS.

### Docker Compose Profiles

Every service belongs to a profile:

| Profile | Services | Port / behavior |
|---------|----------|-----------------|
| `production` | `blog`, `celery`, `redis` | `blog` binds to `127.0.0.1:5000` |
| `reverse-proxy` | `caddy` | Publishes 80/443; automatic TLS from `CADDY_DOMAIN` |
| `nginx` | `nginx` | Publishes 80/443; requires certificates staged in `./nginx/certs` |
| `backup` | `backup` | One-shot runner; Compose does not schedule it |

The deploy script writes `COMPOSE_PROFILES` to `.env`, so `docker compose up -d` starts the selected services after deployment. For manual operation, enable profiles explicitly. Caddy and nginx both claim ports 80 and 443; enable exactly one.

```bash
# Core stack without the included proxy
docker compose --profile production up -d --build

# Core stack with automatic TLS from Caddy
docker compose --profile production --profile reverse-proxy up -d --build

# One-shot backup run
docker compose --profile backup run --rm backup
```

For the nginx alternative, stage `fullchain.pem` and `privkey.pem` in `./nginx/certs`, set `COMPOSE_PROFILES=production,nginx` in `.env`, and leave out `reverse-proxy`.

## Local Development

```bash
git clone https://github.com/dbowm91/blog.git /opt/blog
cd /opt/blog
./scripts/setup-dev.sh
venv/bin/python run.py
```

This creates a virtual environment, generates secure credentials, and loads the `.env` file.

## CLI Installation

DevLog provides a standalone `devlog` CLI for operator tasks. The installer creates a launcher automatically. For manual installation:

```bash
pip install .
devlog --help
devlog --version
```

For development (editable install with dev dependencies):

```bash
pip install -e '.[dev]'
```

Global options:

```bash
devlog --json version       # JSON output
devlog --verbose config --help  # Verbose help
devlog --quiet db status    # Minimal output
```

Command groups: `config`, `admin`, `db`, `data`, `media`, `themes`, `backup`,
`onboard`, `paths`, `deploy`.

Top-level commands: `version`, `doctor`, `start`, `stop`, `restart`, `status`,
`logs`.

See [the CLI reference](../architecture/deployment/cli.md) for every command and
option.

## Onboarding System

The `devlog onboard` command provides first-run and reconfiguration onboarding:

### Interactive Onboarding

```bash
devlog onboard run
```

This guides you through:
1. Mode selection (native or Docker)
2. Deployment profile (development, native-production, docker-production, minimal, full)
3. Site configuration (title, description, base URL)
4. Admin user creation
5. Newsletter and scheduler settings
6. Redis and storage configuration
7. Theme selection

### Non-Interactive Onboarding

For automated deployments (CI, Docker, scripts):

```bash
devlog onboard run \
  --non-interactive \
  --mode native \
  --profile native-production \
  --admin-password-file /path/to/password.txt \
  --site-url https://blog.example.com \
  --admin-username admin
```

Password must be provided via `--admin-password-file` in non-interactive mode. Never pass passwords as CLI arguments.

### Dry Run

Preview what onboarding would do without making changes:

```bash
devlog onboard run --dry-run
devlog onboard run --dry-run --json
```

### Plan

Show the onboarding plan without applying:

```bash
devlog onboard plan --mode native --profile development
devlog onboard plan --mode docker --profile docker-production --json
```

### Detect Installation State

Check if an installation already exists:

```bash
devlog onboard detect
devlog --json onboard detect
```

### Resume Interrupted Onboarding

If onboarding was interrupted (e.g., power failure, Ctrl+C), resume from where it left off:

```bash
devlog onboard resume
devlog onboard resume --data-path /path/to/data
```

The resume command reads metadata from the data directory to determine the last completed step and continues from there.

### What Onboarding Writes

Onboarding is not additive. Two behaviours matter when re-running it against an
existing installation:

- **The `.env` file is rewritten from a fixed key set.** `write_env_file()` emits
  `SECRET_KEY`, `ADMIN_PASSWORD`, `HEALTH_CHECK_SECRET`, `METRICS_SECRET` and,
  when applicable, `SMTP_PASSWORD`, `BACKUP_ENCRYPTION_KEY`, `S3_ACCESS_KEY` and
  `S3_SECRET_KEY`. A key you added by hand is not in that set and is dropped on the
  next run. Keep extra settings in `config.toml`, or re-add them afterwards.
- **Progress is recorded in `onboarding-metadata.json`** in the data directory. This
  is a different file from the `.devlog-installation.json` that the filesystem
  layout uses to describe an installed instance.

## Configuration

### Typed Configuration System

DevLog uses a typed configuration system at `app/config/` with 24 frozen dataclasses
(`DevLogConfig` plus 23 section classes):

```bash
devlog config check                    # Validate configuration
devlog config show --effective         # Show resolved values with sources
devlog config explain email.smtp_host  # Explain one field (section.field)
devlog config paths                    # Show config file locations
devlog config init                     # Generate config.toml from defaults
devlog config migrate                  # Migrate config to latest version
```

### Configuration Precedence

1. Environment variables (highest priority)
2. `config.toml`
3. Defaults (lowest priority)

Secret fields never carry their value in `config.toml`. Section-level secrets
(`smtp_password`, `smtp_user`, the check secrets, the encryption keys, the S3 keys) are
written as empty strings, and the top-level `secret_key` and `admin_password` are left out
of the file entirely. They must be supplied by the environment or the env file.

### Environment Variables

Key environment variables:

| Variable | Purpose | Default |
|----------|---------|---------|
| `SECRET_KEY` | Flask session signing | — (required) |
| `ADMIN_PASSWORD` | Admin user password | — (required) |
| `DATABASE_URL` | Database URI | `sqlite:///<cwd>/data/devlog.sqlite3` |
| `REDIS_URL` | Redis connection | `redis://localhost:6379/0` |
| `SERVER_PORT` | HTTP listen port | `5000` |
| `SESSION_COOKIE_SECURE` | Secure cookies | `true` |
| `ENABLE_SCHEDULER` | APScheduler jobs | `false` |
| `ENABLE_METRICS` | Metrics endpoint | `false` |

`DATABASE_URL` is only the fallback: `SQLALCHEMY_DATABASE_URI` takes precedence over
it, and `DEVLOG_DATABASE_PATH` selects a SQLite file directly. `DEVLOG_DATABASE_PATH`
outranks `DEVLOG_DATA_DIR`, but not `SQLALCHEMY_DATABASE_URI` or `DATABASE_URL`.

### config.toml

The `config.toml` file provides typed configuration:

```toml
version = 1

[app]
title = "My Blog"
description = "A place for thoughts on code"

[site]
base_url = "https://blog.example.com"

[server]
host = "127.0.0.1"
port = 5000

[email]
smtp_host = "smtp.example.com"
smtp_port = 587
```

See `config.toml.example` for all available options.

## Database

### Migrations

```bash
flask db upgrade          # Apply pending migrations
flask db downgrade       # Rollback last migration
flask db history         # Show migration history
flask db current         # Show current revision
```

Or via CLI:

```bash
devlog db status         # Migration status
devlog db check          # Database integrity check
devlog db migrate        # Run pending migrations
devlog db rebuild-search # Rebuild FTS5 search index
```

### Backup and Restore

```bash
devlog backup create           # Create backup
devlog backup verify BACKUP   # Verify backup integrity
devlog backup inspect BACKUP  # Show backup details
```

Encrypted backups require `BACKUP_ENCRYPTION_KEY` in `.env`.

## Frontend Build

Production releases include pre-built frontend assets in the wheel. Native production installation does not require Node.js.

For local development, build frontend assets:

```bash
npm install
npm run dev        # Development with hot reload
npm run build      # Production build
```

Docker builds handle this automatically via the multi-stage `Dockerfile`.

## Themes

DevLog ships with 50 Halloy-compatible themes:

```bash
devlog themes list                          # List available themes
devlog themes validate "Catppuccin Mocha"   # Validate a theme file or name
devlog themes inspect "Catppuccin Mocha"    # Show theme details
```

Themes are selected in the admin dashboard at `/admin/settings`.

## Troubleshooting

### Admin Login Cookies Not Persisting

Set `SESSION_COOKIE_SECURE=false` in `.env` when testing at `http://localhost:5000`. The server also needs `DEBUG=true` to start with that setting — without it, startup fails with `RuntimeError: SESSION_COOKIE_SECURE must be True in production`.

### Search Not Working

FTS5 initialization fails silently. Check database integrity:

```bash
devlog db check
```

### Scheduler Not Running

Set `ENABLE_SCHEDULER=true` in `.env`. Only one container should run the scheduler:

```bash
docker compose --profile production up -d  # Set ENABLE_SCHEDULER=true on one container only
```

### Port Already in Use

Change the port in `config.toml` under `[server]`, or via the `SERVER_PORT`
environment variable:

```bash
SERVER_PORT=8080 python run.py
```

## See Also

- [Filesystem layout](filesystem-layout.md) — where each mode keeps its state
- [Migration from a repository-local layout](migration-from-checkout.md) — moving a
  checkout to a production layout
- [Operator CLI reference](../architecture/deployment/cli.md) — every `devlog` command
- [Installation architecture](../architecture/deployment/installation.md) — how the
  installer and onboarding fit together

