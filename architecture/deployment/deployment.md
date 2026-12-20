# Deployment Architecture

The deployment layer renders host-level artifacts from typed configuration, validates them, installs them atomically, tracks them in a managed manifest, detects drift and drives service lifecycle commands. The detailed contract for renderers, validators, manifest behavior, lifecycle backends and CLI options is in [Managed Deployment](managed-deployment.md). This page is the module overview.

## Module Structure

```
app/deployment/
  __init__.py   — public re-exports for renderers, validators, install, drift and lifecycle helpers
  model.py      — DeploymentContext, RenderResult and context validation
  systemd.py    — systemd unit renderers (web, worker, scheduler) and validate_unit()
  compose.py    — repository-compatible Compose and non-secret env renderers, structural validators
  proxy.py      — Caddy and nginx renderers plus validators
  logrotate.py  — logrotate policy renderer
  install.py    — target resolution, plan/execute, atomic writes, backup/rollback
  drift.py      — managed manifest, strict inspection and drift detection
  lifecycle.py  — backend detection, mode and Compose-directory resolution, service operations
```

The service wrapper is `app/services/operations/deploy.py`; the CLI surface is `devlog_cli/commands/deploy.py` and `devlog_cli/commands/lifecycle.py`.

## Deployment Context

`DeploymentContext` aggregates the typed `DevLogConfig`, the mode-specific `RuntimePaths`, optional `InstallationMetadata` and package version. Renderers are pure functions over it. `validate_deployment_context()` rejects a scheduler with no Celery broker and a scheduler enabled in development mode; all deploy operations call it before rendering or writing.

## Renderers

All renderers return `RenderResult` values carrying content, filename, target, warnings, description and declared permissions. Renderers never write to the host.

### Systemd

System and user units use the same canonical filenames — `devlog-web.service`, `devlog-worker.service`, `devlog-scheduler.service` — with worker and scheduler only emitted when Celery/scheduler are configured. Every unit exports the five path variables (`DEVLOG_CONFIG`, `DEVLOG_ENV_FILE`, `DEVLOG_DATA_DIR`, `DEVLOG_LOG_DIR`, `DEVLOG_RUNTIME_DIR`), keeps `EnvironmentFile` for secrets, writes stdout/stderr to the journal, and includes hardening plus `ReadWritePaths` for data, log and runtime directories. The web unit adds config-check and directory pre-start checks. `validate_unit()` rejects missing sections, NUL/CR bytes, shell interpolation in `ExecStart=` and unescaped `%` specifiers in `Environment=`.

### Docker Compose

`render_compose()` generates the repository-compatible stack: services `blog`, `celery`, `redis`, `nginx` and `backup`, profiles `production`, `reverse-proxy` and `backup`, volumes `blog_data`, `blog_config` and `blog_logs`, and the published `ghcr.io/dbowm91/blog:latest` image. APScheduler is embedded in `blog` through `ENABLE_SCHEDULER`; there is no separate scheduler service. `blog`, `celery` and `backup` load `docker-compose.env`; secret values come from Compose `.env`/process interpolation with required `SECRET_KEY` and `ADMIN_PASSWORD` references, and `blog`/`celery` receive `DEVLOG_CONFIG` and `DEVLOG_ENV_FILE`. The rendered header points at `devlog deploy render --mode <mode> --target compose`.

`render_compose_env()` emits the non-secret `docker-compose.env` with mode `0o600`; `validate_compose_env()` rejects secret keys, duplicates and malformed lines. `validate_compose()` checks the required services, volumes, profiles, env-file reference and secret interpolation structurally; final YAML/Compose validation belongs to `docker compose config` on the target host.

### Reverse Proxies

Both proxy renderers derive the site address, upstream and upload limit from the context. The nginx renderer declares `login` and `admin` rate-limit zones, applies `login` to exact `/login` and `/admin/login` locations, applies `admin` to `location /admin/` after the login blocks and before the catch-all, and leaves `/health` exempt. The Caddy renderer always warns that Caddy has no built-in login rate limiting. Validators check brace balance, blocks/directives and declared nginx zones.

### Logrotate

`render_logrotate()` emits a daily, compressed, 14-file rotation policy named `devlog` when `config.logging.file_enabled` is true. Eligibility follows the configured file-logging destination, independent of log level or existing log directory.

## Validation and Installation

`deploy_render()`, `deploy_install()` and `deploy_check()` validate the context and every rendered artifact before any write. Any validation error fails the operation and suppresses output; `deploy_install()` writes no file and no manifest on failure.

`plan_installation()` resolves targets to their consumer directories (or `--base-dir`), skips existing files unless `--force`, and records `.bak` backups only for non-dry-run forced installs. `execute_installation()` honors dry-run without touching the host, writes through `atomic_write()` — unique temp file in the destination directory, final mode applied with `fchmod` before content and `os.replace()`, fsync of file and directory — and rolls back written files on failure by restoring backups and removing newly created files.

## Managed Manifest and Drift

After a successful non-dry-run install, `deploy_install()` merges hashes for actually installed managed files into `<base_dir>/.devlog-manifest.json` (default `/etc/devlog`, mode `0644`, atomic write), preserving previously tracked entries and never recording config or secret files. `deploy_check()` requires a valid non-empty manifest (`manifest_missing` / `manifest_corrupt` otherwise), checks tracked files for missing, unreadable or modified content, and marks manifest entries no longer produced by the current render as `STALE`. Known config/secret files, the manifest itself, `.bak`/`.tmp` files and subdirectories are excluded from unmanaged scanning; remaining unmanaged files are informational and do not make `DriftReport.clean` false. Drift compares installed files to the recorded install-time manifest, not to fresh render output; apply changes with `deploy install --force`.

## Lifecycle and CLI

`devlog start|stop|restart|status|logs` resolve the mode from explicit `--mode`, `DEVLOG_MODE`, installation metadata or `detect_mode()`, then select systemd, systemd user, Docker or foreground guidance. Renderer and lifecycle names agree: `devlog-web.service` (and worker/scheduler units) with `--user` for user scope, Docker service `blog` (worker maps to `celery`, scheduler is unsupported), and Compose project/file resolution from metadata, environment or known directories. Unsupported components and foreground management return clear failures rather than invoking nonexistent commands. All lifecycle commands use list arguments with `shell=False`.

`CliContext.ensure_app_context()` passes selected `--config`/`--env-file` paths to `create_app()`, and `devlog serve`/`devlog worker` pass `child_env()` to their child processes with `DEVLOG_CONFIG`/`DEVLOG_ENV_FILE` exported for the resolved files. See [Operator CLI](cli.md) and [Managed Deployment](managed-deployment.md) for the full command contracts.

## See Also

- [Managed Deployment](managed-deployment.md) — Renderer, validator, install, manifest, drift and lifecycle reference
- [Operator CLI](cli.md) — Global flags, command contracts and result model
- [Docker](docker.md) — Container stack, profiles and runtime configuration
- [Security](security.md) — Proxy rate limiting, headers, TLS and encryption
- [Filesystem Layout](../core/filesystem.md) — `RuntimePaths`, `InstallMode` and metadata
- [Operations Services](../services/operations.md) — Service wrapper pattern
