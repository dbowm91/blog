# Production Readiness Phase 02 — Configuration and Runtime Operations

> **Plan status: COMPLETE — implemented and verified locally.** The outcome is documented in [architecture/core/configuration.md](../architecture/core/configuration.md) and [architecture/deployment/docker.md](../architecture/deployment/docker.md); this file is the historical record. Operator runtime checks remain unrun as recorded under Completion. See Historical Plans in [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-19
**Roadmap:** [Production Readiness Fixes](production_readiness_roadmap.md)
**Review items:** PDR-03 (P1), PDR-04 (P1), PDR-05 (P1), PDR-06 (P2)
**Scope:** configuration path and env precedence, production rate-limit storage, and multi-worker logging. Coordinates with existing PR-11 (Compose env parity) and does not implement PR-09, PR-10, or PR-12.

## PDR-03 — Blank Compose environment values erase `config.toml` settings (P1)

**Evidence.** `_apply_env_overrides()` in `app/config/loader.py` copies every variable present in the env file or process environment, including an empty string. Both Compose files declare optional settings with `${VAR:-}` (for example `BASE_URL=${BASE_URL:-}`, `CDN_URL=${CDN_URL:-}`, `SMTP_HOST=${SMTP_HOST:-}`), which makes the variable present with an empty value inside the container. In an isolated temporary config with `[site] base_url = "https://config.example.com"`, `cdn_url = "https://cdn.example.com"`, and `[email] smtp_host = "smtp.config.example.com"`, running `load_effective_config(skip_env_file=True)` with `BASE_URL=`, `CDN_URL=`, and `SMTP_HOST=` produced empty strings for all three fields. The config file therefore cannot be used reliably through the documented Compose route, and empty values also coerce incorrectly for numeric/boolean fields. Existing PR-11 adds more `${VAR:-}` pass-throughs and will make this wider if it lands alone.

**Fix specification.**

- Define one precedence rule in `app/config/loader.py`: a blank value from an env file or the process environment means not provided and falls through to the next source (`config.toml`, then default). Apply it before type coercion so empty strings never become `False` or `0`. Required secrets (`SECRET_KEY`, `ADMIN_PASSWORD`) that are blank remain unset and still fail the app's required-value checks; explicit CLI overrides remain explicit and are not stripped.
- Document how an operator intentionally clears a config-file value: edit `config.toml` (or use a CLI override) rather than setting an empty environment variable. Keep nonblank environment values higher priority than `config.toml`, and keep config-file values higher priority than defaults.
- Update both Compose files and both env examples only as needed for consistency with PR-11; do not remove `${VAR:-}` defaults that protect required Compose interpolation. Add loader tests in `tests/config/test_loader.py` for strings, integers, booleans, env-file values, process-env values, and required-secret failure with a blank value.
- Operator check: start the container with a mounted `config.toml` and blank optional `.env` entries; confirm the config-file URL, SMTP host, and numeric values reach the app. Then set one nonblank env value and confirm it wins.

**Acceptance.**

- [ ] Blank env/env-file values do not overwrite a nonempty `config.toml` value; nonblank env values still override it.
- [ ] Blank values do not coerce to false/zero or bypass required-secret checks; CLI overrides retain their own semantics.
- [ ] Loader tests cover all value types and both env sources; docs explain the clearing rule.

## PDR-04 — `DEVLOG_CONFIG_FILE` is ignored; the mounted `config.toml` route does not load (P1)

**Evidence.** `Dockerfile` sets `DEVLOG_CONFIG_FILE=/etc/devlog/config.toml` and both Compose files mount the `blog_config` volume at `/etc/devlog`, so the documented Docker route expects that variable to select the file. `app/config/paths.py` builds config candidates only from a CLI path, `DEVLOG_CONFIG`, and the XDG/home/cwd defaults; it never reads `DEVLOG_CONFIG_FILE`. `create_app()` calls `load_effective_config()` without a path or `system_mode`, so `/etc/devlog/config.toml` is not a candidate either. In an isolated test with only `DEVLOG_CONFIG_FILE` pointing at a config file, `load_effective_config(skip_env_file=True)` ignored it and returned `http://localhost:5000` and an empty CDN URL. The config file is therefore silently ignored in Docker; the same default path problem affects `flask db upgrade` run by the container command. This is also the container half of the native config handoff fixed in Phase 05 PDR-13.

**Fix specification.**

- Make `DEVLOG_CONFIG` the canonical path variable and accept `DEVLOG_CONFIG_FILE` as a backward-compatible alias with documented precedence (CLI path > `DEVLOG_CONFIG` > `DEVLOG_CONFIG_FILE` > mode/local defaults). Update `Dockerfile` to set `DEVLOG_CONFIG=/etc/devlog/config.toml` (and keep `DEVLOG_ENV_FILE=/etc/devlog/.env`, which already matches `paths.py`). Keep the alias at least through this release so existing Compose files and operators do not break.
- Extend the app factory in `app/__init__.py` to accept optional `config_path` and `env_file` arguments and pass them to `load_effective_config()`. Keep the no-argument signature working for tests, `run.py`, `app.asgi`, and the Docker CMD. Do not hard-code `/etc/devlog/config.toml` in the factory; path resolution stays owned by `app/config/paths.py`.
- Add tests in `tests/config/` for both env names, alias precedence, missing/unreadable file fallback, and factory loading with an explicit path. Cover the Docker contract by asserting the image env name and the mounted path agree; operator check with a real container confirms a title/base URL/custom database path from the mounted file is used.
- Update the configuration architecture documentation and `architecture/deployment/docker.md` after implementation so they name the canonical variable and alias. Do not change the convention that secrets stay in the env file/environment rather than `config.toml`.

**Acceptance.**

- [ ] A mounted `/etc/devlog/config.toml` is loaded when `DEVLOG_CONFIG_FILE` or `DEVLOG_CONFIG` selects it; the app no longer silently falls back to defaults.
- [ ] `DEVLOG_CONFIG` is canonical, `DEVLOG_CONFIG_FILE` remains a working alias, and Dockerfile/Compose mount paths agree.
- [ ] `create_app(config_path=..., env_file=...)` works and no-argument startup remains backward compatible; tests cover both paths.

## PDR-05 — Production rate limiting falls back to per-worker memory (P1)

**Evidence.** `app/__init__.py` configures `limiter` with `RATELIMIT_STORAGE_URI = cfg.redis.rate_limit_url`; `_ENV_OVERRIDE_MAP` in `app/config/loader.py` maps only `RATE_LIMIT_STORAGE_URI` to `redis.rate_limit_url`, and `RedisConfig.rate_limit_url` defaults to an empty string. Neither Compose file supplies a default Redis URI for `RATE_LIMIT_STORAGE_URI` (both pass `${RATE_LIMIT_STORAGE_URI:-}`), and `REDIS_URL` is not used as a fallback. Flask-Limiter therefore uses its in-memory storage independently in each process. The Docker CMD and systemd web unit both start Granian with `--workers 4`, so limits are multiplied by four and are inconsistent across requests. The proxy also protects login routes, but application write/read limits still depend on this storage.

**Fix specification.**

- Resolve the effective rate-limit storage in one place in the config layer. Explicit `RATE_LIMIT_STORAGE_URI` (nonblank, or `[redis] rate_limit_url` from config) wins. When it is unset and the application is in production (`FLASK_ENV=production`/`config.is_production()`), fall back to `redis.cache_url` if set, otherwise `redis.url`, mirroring the existing production cache resolution. In development/testing, keep in-memory storage unless an explicit URI is set so unit tests do not require a running Redis.
- Set a dedicated Redis database default for Compose in both files and env examples, for example `RATE_LIMIT_STORAGE_URI=${RATE_LIMIT_STORAGE_URI:-redis://redis:6379/1}`, so limiter keys do not share the cache database. Keep the explicit env override. Add a production validation or startup/doctor warning if a production app still resolves to memory storage.
- Add config tests that inspect `DEVLOG_CONFIG.redis.rate_limit_url` and `app.config["RATELIMIT_STORAGE_URI"]` for explicit, production-fallback, and development cases, plus a Compose env contract assertion. Operator check on staging: send requests across multiple workers and confirm aggregate enforcement and consistent `429` behavior; verify Redis keys exist in the dedicated database.

**Acceptance.**

- [ ] Production Compose resolves Flask-Limiter storage to Redis, not per-worker memory; an explicit `RATE_LIMIT_STORAGE_URI` still wins.
- [ ] Development and test configurations without Redis retain in-memory storage and do not require Redis.
- [ ] Config/Compose tests cover the resolution; operator staging confirms shared limits across workers.

## PDR-06 — Multi-worker file logging uses an unsafe `RotatingFileHandler` (P2)

**Evidence.** `configure_logging()` in `app/__init__.py` creates `RotatingFileHandler(<log_dir>/blog.log, maxBytes=10240000, backupCount=10)` whenever the app is not debug/testing. `create_app()` runs in every Granian worker (4 by default in the Docker CMD and the rendered systemd web unit), so every worker holds an independent rotating handler against the same `/var/log/devlog/blog.log`. Python's `RotatingFileHandler` has no cross-process lock; one worker's rotation renames the file while others continue writing to the old inode, causing lost or split logs and rotation state corruption. The existing `logrotate` renderer and Docker `blog_logs` volume do not make the in-process rotation safe.

**Fix specification.**

- Make logging destination explicit and single-owner. Add a typed logging option (for example `logging.file_enabled` with an env mapping, default `False`) and configure a single console handler in `configure_logging()` so Docker captures stdout/stderr and systemd captures the journal. Do not attach duplicate handlers when `create_app()` is called more than once in one process/test.
- When file logging is explicitly enabled, use an external-rotation-safe handler (`WatchedFileHandler` in append mode) instead of `RotatingFileHandler`; external `logrotate` remains responsible for rotation, reopening is handled on the next write, and multiple worker processes can append without an in-process rename race. Keep the structured formatter and request-id filter on both destinations. Update `render_logrotate` coordination in Phase 05 if the file-logging option changes its condition.
- Add `StandardOutput=journal` and `StandardError=journal` (or equivalent documented capture) to rendered systemd units in Phase 05 and keep Docker logging on its default driver; do not require the `blog_logs` volume for default production operation. Keep it mount-compatible for operators who enable file logging.
- Tests: assert `configure_logging()` does not create `RotatingFileHandler`; file-enabled mode creates `WatchedFileHandler` and writes after the file is replaced/renamed; repeated `create_app()` does not duplicate handlers; console output is present when file logging is off. Operator check: generate requests under multiple workers, rotate the log file, and confirm Docker/journal logs remain complete.

**Acceptance.**

- [ ] No production worker uses a process-local `RotatingFileHandler` against a shared log path.
- [ ] Docker and systemd logs are captured without requiring file logging; optional file logging is multi-process-safe and externally rotated.
- [ ] Handler tests and the operator multi-worker/rotation check are recorded; docs describe the destination contract.

## Tests and verification

- Focused tests: `tests/config/test_loader.py`, `tests/config/test_validation.py`, `tests/test_security.py`, `tests/test_runtime_directories.py`, Compose/env contract tests, and new logging/config tests. Run `ruff check` and `mypy` on touched files.
- Operator checks (not run here): Docker build/start with mounted `config.toml` plus blank and nonblank env overrides; Redis limiter aggregate check across 4 workers; log rotation under multiple workers. Extend the PR-12 staging record with the results.
- Coordinate edits with PR-11 in `docker-compose.yml`, `templates/docker/compose.yaml`, and both env examples; do not duplicate the pass-through work. No Alembic migration is required. Do not modify working config, database, or uploads.

## Completion

**Status:** Complete locally — operator runtime checks remain unrun.

### What changed

- **PDR-03:** `app/config/loader.py` treats blank env-file and process-environment values as not provided before type coercion. Compose `${VAR:-}` defaults therefore fall through to `config.toml` and defaults, nonblank env values still win, and blank required secrets remain unset. `architecture/core/configuration.md`, both Compose files, and both env examples document the rule.
- **PDR-04:** `DEVLOG_CONFIG` is canonical and `DEVLOG_CONFIG_FILE` remains a working alias in `app/config/paths.py`; `create_app(config_path=..., env_file=...)` accepts the selected paths while no-argument startup stays compatible. The loader, Dockerfile and Compose mount paths agree on `DEVLOG_CONFIG`/`DEVLOG_ENV_FILE`.
- **PDR-05:** `app/config/loader.py` resolves production rate-limit storage from an explicit `RATE_LIMIT_STORAGE_URI`, otherwise from `redis.cache_url`/`redis.url`; development and tests keep in-memory storage unless explicitly configured. Both Compose files default `RATE_LIMIT_STORAGE_URI` to `redis://redis:6379/1`, and `create_app()` logs a production warning if memory storage is still in use.
- **PDR-06:** `LoggingConfig.file_enabled` / `LOG_FILE_ENABLED` defaults to false. `configure_logging()` keeps one console handler and adds a `WatchedFileHandler` only when file logging is enabled, replacing the multi-worker-unsafe `RotatingFileHandler`; repeated app creation does not duplicate handlers and `WatchedFileHandler` reopens after external rotation.

### Verification

- Focused config loader, validation, security/rate-limit, runtime-directory, logging, CLI and Compose contract tests passed.
- Final broad non-E2E suite: **6,882 passed, 22 skipped, 7 deselected** in 272.83s; the seven env-sensitive layout/path tests passed separately without `DEVLOG_ENV_FILE` (**126 passed** across the two test files).
- Packaging suite (`tests/packaging/test_wheel_contents.py`): **51 passed**. `mypy app/ devlog_cli/`: **Success: no issues found in 204 source files**. `ruff check` and `ruff format --check` passed on touched files; full-repo ruff still has pre-existing findings in unrelated files.
- **Not run locally:** Docker start with a mounted `config.toml` and blank/nonblank env values, shared rate-limit enforcement across four Granian workers with Redis, and multi-worker log rotation checks. Redis, Docker and multi-worker runtime verification remain operator-run.
