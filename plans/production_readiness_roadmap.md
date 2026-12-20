# Production Readiness Fixes — 2026-12-19 Review

> **Plan status: PHASES 01–05 COMPLETE locally.** All five phases are implemented and verified locally; operator runtime checks remain unrun. PR-09 to PR-12 remain proposed in the older pre-launch Phase 03 plan. The Completion section at the end records **Status:** Complete locally. See Historical Plans in [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-19
**Origin:** production-readiness review of the current worktree, source tree, deployment files, documentation, and isolated configuration/backup probes.
**Scope:** defects that can stop a production deployment from booting, serving assets, preserving configuration, backing up and restoring data, recovering accounts, enforcing login protections, or managing the service. No new product features, no backend switch, no bundled-theme changes, and no changes to the working database or uploads.

## Relationship to Pre-launch Phase 03

[`prelaunch_review_phase_03_production_hosting.md`](prelaunch_review_phase_03_production_hosting.md) remains open and owns PR-09 (S3 CSP), PR-10 (boto3 dependency handling), PR-11 (source Compose environment parity), and PR-12 (operator staging verification). This series does not duplicate or supersede those items.

- PDR-03 in Phase 02 overlaps PR-11: PR-11 adds missing pass-through variables, while PDR-03 changes blank environment values so they do not overwrite `config.toml`. Land them in the same pass, or land PDR-03 first; shipping PR-11 alone leaves blank defaults clobbering config-file values.
- PDR-01 in Phase 01 also edits the Compose nginx service. Coordinate those edits with PR-11 so both Compose files keep one environment and mount contract.
- The operator checks added by all five phases extend the PR-12 staging record. Do not mark production ready until the combined record exists.

## Evidence base

- Review target: the current uncommitted worktree of `/Users/davidbowman/projects/personalblog/blog` on `main`.
- Source and documentation inspection across the app factory, configuration loader, storage, backup services, auth/admin routes, tasks, scheduler, deployment package, Docker/Compose files, nginx, packaging, and architecture docs.
- Isolated probes in temporary directories, without touching working data, confirmed: blank Compose-style env values override `config.toml`; `DEVLOG_CONFIG_FILE` is ignored; a combined `.db.gz.gpg` backup fails integrity verification, passes the operation-level verifier as valid, and is skipped by `verify_backup_set`.
- Docker CLI is absent on this host, so no image build, Compose run, nginx TLS run, or container log/rate-limit check was executed. Real SMTP, Redis/Celery, S3, and HTTPS staging checks remain operator-run.
- The working database and uploads were not modified in this pass. The working database byte hash changed during an earlier appearance-review pass after snapshot checkpointing; only logical equivalence was verified there (working hash `d475312fa3aff070cbc06097425024bce3b306377f82ede07d5fa61d70ab4d9d`, snapshot hash `d2c33265bc41e0de000dc1113d2993d1095c8160f357a2ebe24d37ff09c78c5b`).

## Findings

Severity: P1 is a launch blocker for the affected deployment; P2 should be fixed before a production claim; P3 is hygiene.

| Ref | Severity | Finding | Evidence | Phase |
|---|---|---|---|---|
| PDR-01 | P1 for `reverse-proxy` profile | Container nginx cannot serve `/static/` and has no mounted TLS certificates | `nginx/conf.d/blog.conf` aliases `/home/blog/app/static/`, which is absent in `nginx:alpine`; Compose mounts only configs, `/data`, and logs; certificate paths have no mount | 01 |
| PDR-02 | P2 | `/openapi.yaml` and Swagger UI spec fetch fail in Docker and wheel installs | `app/__init__.py` serves `../docs/openapi.yaml`; `.dockerignore` excludes `docs/`; `MANIFEST.in` and `pyproject.toml` do not package it | 01 |
| PDR-03 | P1 | Empty Compose environment defaults overwrite `config.toml` values | `loader._apply_env_overrides` copies present empty strings; isolated test with `BASE_URL= CDN_URL= SMTP_HOST=` erased nonempty config values | 02 |
| PDR-04 | P1 | `DEVLOG_CONFIG_FILE` is ignored and the mounted `config.toml` route does not load in Docker | `Dockerfile` sets `DEVLOG_CONFIG_FILE`; `app/config/paths.py` reads only `DEVLOG_CONFIG`; isolated test fell back to defaults | 02 |
| PDR-05 | P1 | Production rate limiting is per-worker in-memory by default | `redis.rate_limit_url` has no Redis fallback; both Compose files pass empty default; Granian runs 4 workers | 02 |
| PDR-06 | P2 | Multiple Granian workers share an unsafe `RotatingFileHandler` | `configure_logging()` attaches rotating `/var/log/devlog/blog.log` in every worker | 02 |
| PDR-07 | P1 | Backup verification gives false positives and encrypted/compressed formats fail verify/restore/list | `verify_backup` returns `valid=True` for non-SQLite files; `.db.gz.gpg` fails `verify_backup_integrity` (`Invalid SQLite header`), passes operation verify, and `verify_backup_set` reports `total: 0`; admin restore decrypts gzip bytes as a `.db`; existing test asserts false positive | 03 |
| PDR-08 | P1 | Scheduled/automatic backups stay plaintext despite a configured encryption key | `run_daily_backup`, `run_backup_task` (`encrypt=False`), and Compose `backup` entrypoint all omit encryption | 03 |
| PDR-09 | P2 | One-shot Compose `backup` service has `restart: unless-stopped` in source Compose | `docker-compose.yml` restarts the backup container continuously if started; template Compose omits restart | 03 |
| PDR-10 | P1 | Admin email is never provisioned; forgot-password and comment notifications silently fail for normal installs | Bootstrap/admin/CLI user creation and UI omit `User.email`; forgot-password queries username only despite flash; notification task skips admins without email | 04 |
| PDR-11 | P1 | Admin password change/reset does not revoke the target account's `AdminSession` rows | `change_password` route, `reset_admin_password` service, and `create_admin(update_existing=True)` only set the password; token-reset flow does revoke | 04 |
| PDR-12 | P1 | Failed 2FA attempts do not increment lockout and a locked account can continue a pending 2FA login | `/admin/login-2fa` checks neither `is_locked()` nor records failed attempts for TOTP or backup codes | 04 |
| PDR-13 | P1 | Native systemd and `devlog serve` do not hand effective config/paths to Granian workers | Units set `EnvironmentFile` with secrets only; `ExecStart` has no `DEVLOG_CONFIG`; `CliContext` ignores `--config`; `serve` spawns Granian without forwarding config/env | 05 |
| PDR-14 | P2 | Generated Compose names a nonexistent command, references an unproduced env file, and diverges from repository Compose | Renderer header says `devlog deploy compose`; generated services use `web`/profiles absent; `render_compose_env` writes `docker-compose.env` while generated file uses `.env` | 05 |
| PDR-15 | P2 | Managed manifest is never written and drift check reports false unmanaged failures | `save_managed_manifest()` is never called by install; `check_drift()` flags `config.toml`, `.env`, and the manifest itself | 05 |
| PDR-16 | P2 | Lifecycle backend always resolves to foreground; unit and service naming disagree | `_lifecycle_ctx` reads nonexistent `config.server.mode`; user units are `devlog-web@.service` while lifecycle uses `devlog-web.service`; Docker lifecycle uses `web` while repository Compose uses `blog` | 05 |
| PDR-17 | P2 | Deployment validators are never called and secret env file permissions are applied after rename | Validators exist but render/install/check never invoke them; `_atomic_write` calls `os.replace` before `chmod` | 05 |
| PDR-18 | P2 | Generated nginx declares the `admin` rate-limit zone but never applies it | `render_nginx_config` defines `zone=admin`; only login locations use `limit_req` | 05 |
| PDR-19 | P3 | Minor managed-deployment contract drift | `DriftStatus.STALE` unused; compose renderers not re-exported; `InstallPlan.dry_run` always false; logrotate rendering tied to debug level | 05 |

## Phases

| Phase | File | Scope | Status |
|---|---|---|---|
| 01 | [Container, proxy and packaging](production_readiness_phase_01_container_and_proxy_packaging.md) | PDR-01 to PDR-02: nginx reverse-proxy profile static/TLS, OpenAPI packaging | **Complete locally** |
| 02 | [Configuration and runtime operations](production_readiness_phase_02_configuration_and_runtime_operations.md) | PDR-03 to PDR-06: blank env precedence, config path, Redis rate limiting, multi-worker logging | **Complete locally** |
| 03 | [Backup and restore integrity](production_readiness_phase_03_backup_and_restore.md) | PDR-07 to PDR-09: format verification/restore, automatic encryption, Compose backup one-shot | **Complete locally** |
| 04 | [Account recovery and authentication](production_readiness_phase_04_account_recovery_and_authentication.md) | PDR-10 to PDR-12: admin email and reset lookup, session revocation, 2FA lockout | **Complete locally** |
| 05 | [Managed deployment](production_readiness_phase_05_managed_deployment.md) | PDR-13 to PDR-19: systemd/CLI config handoff, generated Compose, manifest/drift, lifecycle, validation, nginx admin zone | **Complete locally** |

## Order and merge

Run 01 → 02 → 03 → 04 → 05. Phases 03 and 04 are independent of 01/02 and may be built in parallel; Phase 05 depends on Phase 02's canonical config/env contract and logging destination decision. Phase 02 and existing PR-11 both edit Compose environment lists and must merge together or in the order PDR-03 then PR-11; do not ship PR-11 alone while blank env values still clobber config-file values.

No Alembic migration is required: `User.email` already exists. Do not modify `config.toml`, `data/devlog.sqlite3`, or `data/uploads`; test with scratch snapshots or temporary directories. Preserve single-owner contracts: theme runtime owns colours, `app/services/shell.py` owns shell models, stylesheets own their rules, and `app/__init__.py` remains the CSP owner. PR-06 and PR-08 decisions remain in force; bundled Halloy TOML files remain unchanged.

## Single-owner contracts

| Value | Owner |
|---|---|
| Container and Compose environment contract | `docker-compose.yml`, `templates/docker/compose.yaml`, `.env.example`, `templates/docker/.env.example`; resolved values are produced by `app/config/loader.py` |
| Config file and env-file path resolution | `app/config/paths.py` and `app/config/loader.py`; runtime consumers receive selected paths; canonical env vars are `DEVLOG_CONFIG` and `DEVLOG_ENV_FILE` |
| Packaged OpenAPI document | `app/openapi.yaml` served by `app/__init__.py`; packaging metadata includes it once; no duplicate copy under `docs/` |
| Effective rate-limit storage | `app/config/loader.py` computes `redis.rate_limit_url`; `app/__init__.py` consumes it; Compose supplies the Redis URI |
| Log destination and formatting | `configure_logging()` in `app/__init__.py`; Docker/systemd capture stdout/stderr; optional file logging uses an external-rotation-safe handler |
| Backup format, verification, encryption policy and restore preparation | `app/services/backup.py` (with `app/backup_integrity.py` delegating to it); routes, CLI, tasks, scheduler, and backup script call the shared path |
| Account email and password/session mutations | `User.email`; `app/services/operations/admin.py` and auth routes share the validation and session-revocation service |
| Managed deployment artifacts | `app/deployment/*` renderers, installer, manifest/drift, lifecycle; `devlog` CLI wraps them; repository Compose remains the container contract |

## Verification

When the phases are implemented, run focused tests for config loader, backup services/routes, auth/admin/2FA, deployment package, Compose/env contracts, packaging, and runtime directories; update `tests/services/test_operations_backup.py` where it currently asserts the false positive. Run `ruff check` and `mypy` on touched files. Build the wheel and inspect its contents; validate both Compose files and nginx with Docker on a host where Docker is available. Do not claim those checks were run locally when Docker is absent.

### Operator verification (extends PR-12 staging record)

- [ ] Build the image and wheel; confirm `/openapi.yaml`, `/api/docs`, and `/static/` assets return 200 in Docker and wheel installs; run the reverse-proxy profile with mounted certificates and verify HTTPS plus asset/upload responses.
- [ ] With a mounted `config.toml` and blank optional Compose env values, verify config-file values reach the app and a nonblank env value overrides them.
- [ ] Under 4 Granian workers, verify shared rate-limit counters across workers and clean, non-corrupted logs through rotation; verify Docker logs and systemd journal capture.
- [ ] Create plain, gzip, encrypted, and compressed+encrypted backups; verify and restore each database format into scratch storage; verify scheduled backups are encrypted when the key is set and fail closed when it is invalid; confirm the Compose backup service runs once and exits without restarting.
- [ ] Configure an admin email, request password reset by username and by email, deliver the mail through real SMTP, confirm old admin sessions are rejected after admin password change/reset, and confirm repeated bad 2FA codes lock the account.
- [ ] Install a native systemd service and a user service; confirm Granian reads the installed `config.toml` and writes to the resolved data/log/runtime paths; verify `devlog render/install/check/status/start/stop/restart/logs` for each backend.
- [ ] Confirm the generated nginx config applies both login and admin rate limits and passes `nginx -t`; validate generated Compose with `docker compose config`.

## Completion

**Status:** Complete locally — all five phases implemented and verified; operator runtime checks remain unrun.

### What changed

Phases 01–05 closed PDR-01 to PDR-19:

- **Phase 01:** nginx reverse-proxy profile serves static assets through Flask with a mounted, overridable certificate directory; the OpenAPI spec moved to packaged `app/openapi.yaml` and is served from the package root.
- **Phase 02:** blank env values fall through to `config.toml`; `DEVLOG_CONFIG_FILE` is a supported alias; `create_app(config_path=..., env_file=...)` forwards selected paths; production rate limiting resolves to Redis and Compose supplies a dedicated Redis database; `logging.file_enabled` / `LOG_FILE_ENABLED` uses console plus external-rotation-safe `WatchedFileHandler`.
- **Phase 03:** backup verification/restore/list use one format matrix for plain, gzip, encrypted and combined database/uploads files; automatic backup paths compress and encrypt when a key is configured with fail-closed cleanup; Compose backup service is one-shot.
- **Phase 04:** admin email provisioning (config, bootstrap, UI, CLI, onboarding) with validation/audit; forgot-password accepts username or email with a generic response and recipient guard; administrative password changes/resets revoke tracked sessions through one shared service; failed TOTP and backup-code attempts count toward lockout and locked accounts cannot finish pending 2FA. A missing `admin.email` schema allowlist entry found during packaging verification was fixed with a regression test.
- **Phase 05:** systemd units and CLI subprocesses receive config/path environment; generated Compose matches the repository contract; install validation fails closed and atomic writes set permissions before replace; install writes/merges the manifest, drift reports stale/unmanaged entries correctly, lifecycle resolves mode/backend/names, and generated nginx applies the admin rate-limit zone.

Detailed changes, per-phase verification and operator checks are recorded in each phase file's `## Completion`; current behaviour is documented in `architecture/` (see Historical Plans in `plans/AGENTS.override.md`). PR-09 to PR-12 remain open in `prelaunch_review_phase_03_production_hosting.md`.

### Verification

- Final broad non-E2E suite: **6,882 passed, 22 skipped, 7 deselected** in 272.83s. The seven deselected tests assert clean default filesystem paths and were run separately without `DEVLOG_ENV_FILE`: **126 passed** across `tests/filesystem/test_layout.py` and `tests/cli/test_paths_commands.py`. The local checkout has a real `.env`, so broad config checks used an empty temporary `DEVLOG_ENV_FILE` to avoid local `.env` pollution; the broad run was otherwise the default non-E2E suite.
- Packaging: `tests/packaging/test_wheel_contents.py` — **51 passed** (wheel and sdist builds, content checks, isolated wheel installation, isolated `config init` + `config check`).
- Phase-focused verification: Phase 04 auth/admin/2FA set **694 passed, 32 warnings**; Phase 05 deployment/CLI set **376 passed, 21 skipped, 2 warnings** plus **42 passed** regression tests; other phase-focused suites passed.
- Type check: `venv/bin/mypy app/ devlog_cli/` — **Success: no issues found in 204 source files**. Dependency consistency: `venv/bin/python scripts/check_dependency_manifest_consistency.py` — **OK**.
- Lint/format: `ruff check` and `ruff format --check` passed on touched files. Full-repo `ruff check .` still reports one pre-existing E741 in unmodified `tests/e2e/test_lucid_skin.py:347`; full-repo `ruff format --check .` still reports **13** unrelated files that would be reformatted (pre-existing worktree drift). These are outside the production-readiness changes.

### Not verified locally

Docker CLI is absent on this host, so no image build, Compose `config`/up run, nginx `-t`/TLS check or container curl was executed. Also unrun: live Redis rate limiting across Granian workers, multi-worker log rotation, real SMTP delivery, real systemd/user service install and lifecycle, staging backup/restore and one-shot Compose backup, S3, and browser session/2FA checks. The combined PR-12 and PDR staging record is still required before any production-ready claim; PR-09 to PR-12 remain open in the pre-launch Phase 03 plan.
