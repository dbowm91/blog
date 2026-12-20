# Production Readiness Phase 05 — Managed Deployment

> **Plan status: COMPLETE — implemented and verified locally.** The outcome is documented in [architecture/deployment/managed-deployment.md](../architecture/deployment/managed-deployment.md), [architecture/deployment/cli.md](../architecture/deployment/cli.md), [architecture/deployment/docker.md](../architecture/deployment/docker.md), and [architecture/services/operations.md](../architecture/services/operations.md); this file is the historical record. Operator runtime checks remain unrun as recorded under Completion. See Historical Plans in [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-19
**Roadmap:** [Production Readiness Fixes](production_readiness_roadmap.md)
**Review items:** PDR-13 (P1), PDR-14 to PDR-18 (P2), PDR-19 (P3)
**Dependencies:** consumes the canonical `DEVLOG_CONFIG`/`DEVLOG_ENV_FILE` contract and `create_app(config_path=..., env_file=...)` support from Phase 02 (PDR-04 and PDR-06). Coordinates generated Compose with the repository Compose contract and PR-11; does not duplicate PR-09/10/12.

The defects below are in `app/deployment/` and the `devlog deploy`/lifecycle surface. Several are already recorded in `architecture/deployment/managed-deployment.md` under Notes and Gotchas as verified but unfixed; this phase turns them into an implementation plan. Native systemd, Docker, and host-service runtime checks are operator-run because this host has no Docker CLI and no live systemd target.

## PDR-13 — Native systemd and `devlog serve` lose config/path handoff (P1)

**Evidence.** `app/deployment/systemd.py::render_web_unit()` emits `EnvironmentFile=<env_file>` and `ExecStartPre=<release>/venv/bin/devlog config check --config <config_file>` for system release mode, but `ExecStart` runs `<release>/venv/bin/python -m granian ... app.asgi:asgi_app` without setting `DEVLOG_CONFIG`/`DEVLOG_ENV_FILE` or path variables. Onboarding's `write_env_file()` writes secrets only (`SECRET_KEY`, `ADMIN_PASSWORD`, health/metrics/SMTP/backup/S3 keys); it does not write config paths or `DEVLOG_DATA_DIR`/log/runtime paths. `create_app()` therefore resolves `/etc/devlog/config.toml` only if `DEVLOG_CONFIG` is exported or a default candidate happens to match; in the system unit's release `WorkingDirectory` it does not. The same unit files for worker and scheduler also lack config/path env, so Celery and APScheduler can run against defaults while the pre-start check validated the intended config.

`devlog_cli/context.py::CliContext.ensure_app_context()` calls `create_app()` and ignores `CliContext.config_path`/`env_file`, even though the top-level CLI accepts `--config` and `--env-file`. `devlog_cli/commands/serve.py` reads host/port from the parent app and then calls `subprocess.run()` for Granian without constructing an environment that forwards the selected config/env files; `devlog worker` likewise spawns Celery as a child process. With explicit flags or a non-default config path, workers can start against different effective configuration than the parent checked. This is the root cause behind the native config gap and must be fixed with PDR-04.

**Fix specification.**

- Emit explicit `Environment=` entries in every rendered web, worker, and scheduler unit (system and user variants) for the paths owned by `DeploymentContext`: `DEVLOG_CONFIG=<config_file>`, `DEVLOG_ENV_FILE=<env_file>`, `DEVLOG_DATA_DIR=<data_dir>`, `DEVLOG_LOG_DIR=<log_dir>`, and `DEVLOG_RUNTIME_DIR=<runtime_dir>`. Use systemd-safe escaping/quoting and reject values containing newlines or unescaped `%` in the renderer/validator. Keep `EnvironmentFile` for secrets and keep `ExecStartPre` config check aligned with the same file. Do not embed secrets in `Environment=`.
- In `CliContext.ensure_app_context()`, pass `config_path=self.config_path` and `env_file=self.env_file` to `create_app()` once PDR-04 adds those parameters. In `devlog serve` and `devlog worker`, ensure the spawned child receives the effective selected paths through env (`DEVLOG_CONFIG`, `DEVLOG_ENV_FILE`) when CLI flags were used or when parent resolution selected a file; preserve all other inherited env and avoid logging secrets. `devlog scheduler` already runs in the parent process, but the system unit's `flask scheduler-start` path must still inherit the unit env from the renderer fix.
- Add a small shared resolution helper or reuse `resolve_config_path`/`resolve_env_file_path` so the parent and child cannot disagree; if the parent auto-discovered a file without env vars, children with the same cwd/HOME can also discover it, but explicit paths must be exported.
- Tests: render all unit variants and assert the five env lines plus working directory; test CLI `--config`/`--env-file` flows through `CliContext`; mock `subprocess.run` in `serve`/`worker` tests and assert the child env contains the selected paths and not secrets; keep existing unit validators passing. Operator checks: install a system unit and a user unit on a real host, verify Granian uses the installed `config.toml` (for example a distinctive site title/base URL and configured data path), verify data/log/runtime writes stay inside `ReadWritePaths`, and run `devlog --config <file> serve` in the foreground.

**Acceptance.**

- [ ] Rendered web, worker, and scheduler units in system and user modes export the config, env-file, data, log, and runtime paths; no secrets are placed in unit `Environment=` lines.
- [ ] Systemd services and `devlog serve`/`devlog worker` children read the same effective config and paths as the pre-start/CLI validation.
- [ ] Unit/CLI tests cover env handoff and child env; live systemd/user-service verification is recorded operator evidence.

## PDR-14 — Generated Compose names a nonexistent command and diverges from the repository stack (P2)

**Evidence.** `app/deployment/compose.py::render_compose()` and `render_compose_env()` emit the header `regenerate with: devlog deploy compose`, but `devlog deploy` registers only `render`, `install`, and `check`. The generated `docker-compose.yml` uses service names `web`, `redis`, `celery`, and `scheduler` with `build: .` and no Compose profiles, while the repository `docker-compose.yml` and template use `blog`, `celery`, `redis`, optional `nginx`/`backup`, explicit profiles (`production`, `reverse-proxy`, `backup`), and a different volume/env layout. Every generated service has `env_file: - .env`, but `render_compose_env()` writes `docker-compose.env` (and the header tells operators secrets live in `.env`), so the generated env file is not the one Compose loads; `.env` is not produced by the deployment module and onboarding owns a different env path/layout. The generated stack also lacks the PDR-04 config-path wiring and backup/nginx services.

**Fix specification.**

- Pick one canonical container contract for generated deployment output and make it match the repository Compose contract rather than maintaining a second unrelated stack. Prefer rendering the repository-compatible service names/topology and profiles (or, if the managed Compose target is retained as a separate mode, state that explicitly in the artifact and docs and make its service names agree with lifecycle). Remove the nonexistent `devlog deploy compose` instruction: use the real command `devlog deploy render --mode <mode> --target compose` (or add a documented alias if chosen) in all generated headers and docs.
- Make env-file ownership explicit and self-consistent: generated Compose must reference the non-secret env file that `render_compose_env()` actually emits (`docker-compose.env`) plus the existing secrets source used by onboarding (for example Compose `.env` interpolation for required secrets), or the renderer must emit the file name it references. Do not tell the operator to use a `.env` that is neither produced nor documented. Wire `DEVLOG_CONFIG`/`DEVLOG_ENV_FILE` and the `/etc/devlog` mount consistently with PDR-04 and PDR-13, and keep required secret interpolation like `${SECRET_KEY:?}` aligned with both repository Compose files.
- Remove or reconcile service-definition drift (service names, profiles, volumes, `build`/`image`, scheduler placement) so operators can move between repository Compose and generated Compose without silent topology changes; keep the PR-11 environment-name parity in both files. Add a contract test that parses/generated compares required service names, env-file references, and env variable names against the repository template and asserts the header command is registered by the CLI. Update `architecture/deployment/managed-deployment.md` and `architecture/deployment/docker.md`.
- Operator check: render Compose into a scratch directory, run `docker compose --profile production config` with test secrets and the emitted env file, then bring it up and verify health, config loading, volumes, and logs.

**Acceptance.**

- [ ] Every generated Compose/comment command exists and resolves to the intended `devlog deploy render` action.
- [ ] Generated Compose references only env files that exist/are emitted or documented, passes `docker compose config`, and matches the repository service/env/profile contract accepted for the managed target.
- [ ] Contract tests cover header command, env-file references, service names, and PR-11 env parity; operator Compose validation is recorded.

## PDR-15 — Managed manifest is never written and drift reports false failures (P2)

**Evidence.** `app/deployment/drift.py` provides `save_managed_manifest()` and tests, but nothing in `deploy_install()` writes `<base_dir>/.devlog-manifest.json`. `deploy_check()` therefore always falls back to re-rendering every target and computing expected hashes from current output rather than installed state. `check_drift()` scans the whole base directory and marks every file not in its managed map as `UNMANAGED`, including `config.toml`, `.env`, and `.devlog-manifest.json` in `/etc/devlog`, so `DriftReport.clean` is false even when every managed artifact matches. `DriftStatus.STALE` has no producer.

**Fix specification.**

- After a successful non-dry-run install, write the managed manifest atomically to `<base_dir>/.devlog-manifest.json` with hashes for the files actually installed/managed by that operation (do not include `config.toml`, secret env files, onboarding state, or unrelated files). If installation fails or is dry-run, do not write a partial manifest. Ensure the manifest itself is excluded from Unmanaged scanning and permissions are appropriate.
- Make `deploy_check()` use the installed manifest as the baseline when present; if absent, return an explicit warning/failure or clearly documented fallback rather than silently claiming equivalence to current render output. Mark a report clean when all managed files exist and match; report modified/missing managed files as drift. Report unmanaged files separately without making `clean` false for known config/secret files (or remove the whole-directory unmanaged scan from the clean criterion; retain an informational count). Define whether `STALE` is produced for manifest entries no longer rendered or remove the dead enum member; update consumers/tests.
- Tests: install into a temp base dir containing `config.toml`, `.env`, and manifest; assert manifest contents and modes; assert `deploy check` is clean when managed files match and ignores config/secret files; modify/remove a managed file and assert drift; test missing-manifest behavior, dry-run no-write, and failed install no-manifest. Update architecture docs.

**Acceptance.**

- [ ] A successful install writes an atomic managed manifest; dry-run and failed installs do not.
- [ ] Drift check uses installed hashes and does not fail on `config.toml`, secret env files, or the manifest itself.
- [ ] Managed-file modification/removal is detected; missing-manifest behavior and `STALE` handling are explicit and tested.

## PDR-16 — Lifecycle commands always resolve to foreground and use mismatched service names (P2)

**Evidence.** `app/services/operations/deploy.py::_lifecycle_ctx()` reads `config.server.mode if hasattr(config.server, "mode") else "development"`; `ServerConfig` has only `host`, `port`, and `debug`, so lifecycle mode is always `development` → `InstallMode.DEVELOPMENT` → `ServiceBackend.FOREGROUND`. `devlog status` always reports `unmanaged` with the development hint; `devlog start/stop/restart/logs` cannot manage a real service. In `app/deployment/lifecycle.py`, the metadata fallback in `detect_backend()` is unreachable because all `InstallMode` values return before it is inspected. Service naming also disagrees: `render_web_unit(user_unit=True)` names the user unit `devlog-web@.service`, while lifecycle starts/queries `devlog-web.service` and log queries ignore `--user` and construct `devlog-<component>.service`; Docker lifecycle uses service `web` while the repository Compose service is `blog`; `compose_dir` is always `None`.

**Fix specification.**

- Resolve the lifecycle mode from explicit operator input and installation metadata, not a nonexistent config field. Add a `--mode` option (or documented env override) to lifecycle commands and auto-detect from installation metadata/known paths when omitted; call `RuntimePaths.for_mode()` for the resolved mode. Make `detect_backend()` use metadata when the provided mode is unknown/ambiguous (or remove the dead fallback after defining explicit detection).
- Align renderer and lifecycle names in one place: use the same canonical unit names for system and user scopes (prefer non-template `devlog-web.service`/worker/scheduler names for both scopes, or explicitly instantiate `@` templates), pass `--user` to both `systemctl` and `journalctl` for user units, and use the canonical Compose service name (`blog`, or the chosen generated-contract name from PDR-14) for Docker start/status/logs. Resolve `compose_dir` to the directory containing the installed/composed file so lifecycle commands do not depend on the caller's cwd.
- Keep the documented scope: manage at least the web component consistently; if worker/scheduler lifecycle remains out of scope, return a clear unsupported-component result rather than querying a nonexistent unit/name. Handle missing service managers/commands with the existing failure result shape.
- Tests: mock `run_command`/`subprocess.run` for systemd, systemd_user, docker, and foreground modes; assert correct unit/service names, `--user` flags, `journalctl` arguments, compose directory, status mapping, and clear failures. Operator check on a real systemd host and a Docker host for start/status/logs/restart/stop.

**Acceptance.**

- [ ] `devlog status/start/stop/restart/logs` resolve the actual install mode from metadata/explicit mode and target the right systemd/user unit or Compose service.
- [ ] Renderer filenames and lifecycle names agree for system, user, and Docker backends; `--user` and `compose_dir` are handled correctly.
- [ ] Lifecycle tests cover all backends and unsupported components; live host checks are recorded operator evidence.

## PDR-17 — Deployment validators are never invoked and secret env file mode is applied after replace (P2)

**Evidence.** `validate_deployment_context()`, `validate_unit()`, `validate_caddyfile()`, and `validate_nginx_config()` are exported and tested, but `deploy_render()`, `deploy_install()`, and `deploy_check()` never call them; malformed artifacts can be written to disk. In `app/deployment/install.py::_atomic_write()`, the temp file is written and `os.replace()`d into place before `os.chmod()` applies the declared mode, so `docker-compose.env` (declared `0o600`) can exist briefly or terminally with the process umask (for example `0o644`). `InstallPlan.dry_run` is never set by `plan_installation()`.

**Fix specification.**

- Call `validate_deployment_context(ctx)` during render/install/check and reject contexts with errors before writing. Validate every rendered artifact with its target validator (`validate_unit` for systemd units, `validate_nginx_config`/`validate_caddyfile` for proxies, plus a basic Compose/env structure check) and surface validation failures as failed operation results rather than warnings with `ok=True`. Do not install any file if any selected target fails validation.
- Make `_atomic_write()` create the temporary file in the destination directory with the final permissions from creation (for example `os.open(..., O_CREAT | O_EXCL | O_WRONLY, mode)` plus `os.fchmod` before close), write and fsync as appropriate, then `os.replace()`; never widen permissions of an existing target before replacement. Ensure backup/rollback preserves the previous file and mode. Set `InstallPlan.dry_run` consistently from the planning API or remove the unused field and update tests.
- Add tests that malformed unit/proxy/compose output causes render and install to fail without writing, that valid output still installs, that `docker-compose.env` is `0600` both during atomic creation and after install, and that rollback restores old files. Update `architecture/deployment/managed-deployment.md` after implementation.

**Acceptance.**

- [ ] Render/install/check invoke the validators and fail closed on malformed context or artifacts; no invalid file is written.
- [ ] Secret env files are created with `0600` before rename; no post-replace permission window exists.
- [ ] Validation, atomic-mode, dry-run, and rollback tests pass; docs match the new behavior.

## PDR-18 — Generated nginx declares the admin rate-limit zone but never applies it (P2)

**Evidence.** `app/deployment/proxy.py::render_nginx_config()` defines `limit_req_zone $binary_remote_addr zone=login:10m rate=5r/m;` and `zone=admin:10m rate=20r/m;`, and applies the `login` zone only to `/login` and `/admin/login`. There is no `location /admin/` block using `zone=admin`; the container `nginx/conf.d/blog.conf` does apply the admin zone. The generated config therefore leaves non-login admin routes without the intended proxy limit.

**Fix specification.**

- Add an `location /admin/` block using `limit_req zone=admin burst=10 nodelay;` (and `limit_req_status 429;`) with the same proxy headers/target as the catch-all, placed after the exact `/login` and `/admin/login` locations and before `/` so exact login still uses the login zone. Keep `/health` exempt and preserve request-body size, timeouts, and upload routes. Ensure both HTTPS and HTTP renderings include the block.
- Extend proxy tests to assert `/admin/` uses the admin zone, `/admin/login` uses login, and the generated config passes `validate_nginx_config`; update `architecture/deployment/security.md` and `managed-deployment.md` to remove the “declared but never applied” caveat. Operator check `nginx -t` and a brief request burst against `/admin/` on staging.

**Acceptance.**

- [ ] Generated nginx applies `zone=admin` to `/admin/` and keeps login routes on `zone=login`; `/health` remains exempt.
- [ ] Validator and unit tests cover both locations and existing route behavior; docs no longer describe the zone as unused.

## PDR-19 — Minor managed-deployment cleanup (P3)

**Evidence.** Recorded in `architecture/deployment/managed-deployment.md`: `DriftStatus.STALE` is defined but never produced; `render_compose()`/`render_compose_env()` are not re-exported from `app/deployment/__init__.py`; `InstallPlan.dry_run` is always false; `render_logrotate()` returns `None` when logging level is DEBUG and the log directory does not exist; `detect_backend()`'s metadata branch is unreachable (covered in PDR-16).

**Fix specification.**

- While touching these modules, either produce `STALE` for manifest entries no longer rendered or remove the unused enum member and update tests/consumers; re-export the compose renderers if they remain part of the public module; set `InstallPlan.dry_run` from the planning parameter or remove it; decouple logrotate eligibility from debug-level file logging so the policy matches the PDR-06 logging destination decision. These are not launch gates by themselves, but record any deliberate deferral in the Completion section rather than leaving contradictory docs.

**Acceptance.**

- [ ] Each cleanup item is fixed or explicitly deferred with a recorded reason; architecture docs and tests agree with the chosen behavior.

## Tests and verification

- Focused tests: `tests/deployment/test_systemd.py`, `test_compose.py`, `test_proxy.py`, `test_install.py`, `test_drift.py`, `test_lifecycle.py`, `test_deployment_surface.py`, `test_e2e.py`, plus CLI deploy/lifecycle/config tests and runtime path tests. Run `ruff check` and `mypy` on touched files.
- Operator checks (not run here): render/install/check/lifecycle against systemd and Docker hosts; systemd unit config/path verification; generated Compose `docker compose config`/up; `nginx -t` with admin-zone smoke test. Record evidence in the PR-12 staging record. Do not claim Docker/systemd validation locally.
- Coordinate with Phase 02 for config/logging contracts and with PR-11/Phase 01 for Compose edits. No Alembic migration is required. Do not modify `config.toml`, working data, uploads, or bundled theme files.

## Completion

**Status:** Complete locally — operator runtime checks remain unrun.

### What changed

- **PDR-13:** `app/deployment/systemd.py` renders canonical `devlog-web.service`, `devlog-worker.service` and `devlog-scheduler.service` units for system and user scopes with five path `Environment=` lines (`DEVLOG_CONFIG`, `DEVLOG_ENV_FILE`, `DEVLOG_DATA_DIR`, `DEVLOG_LOG_DIR`, `DEVLOG_RUNTIME_DIR`), `EnvironmentFile=` for secrets, `StandardOutput=journal`/`StandardError=journal`, hardening/`ReadWritePaths`, safe quoting and rejection of newlines/NUL/odd `%`; only the web unit runs pre-start checks. `CliContext.ensure_app_context()` now forwards selected `config_path`/`env_file` to `create_app()`, and `devlog serve`/worker subprocesses receive `CliContext.child_env()` with selected paths, not secrets.
- **PDR-14:** `app/deployment/compose.py` generates a repository-compatible stack (`blog`, `celery`, `redis`, optional `nginx` and one-shot `backup`, profiles `production`/`reverse-proxy`/`backup`, volumes and `ghcr.io/dbowm91/blog:latest`), references `docker-compose.env` for non-secret keys, interpolates required secrets explicitly, sets `DEVLOG_CONFIG=/etc/devlog/config.toml` and `DEVLOG_ENV_FILE=/etc/devlog/.env`, keeps scheduler in `blog`, and uses the real header command `devlog deploy render --mode <mode> --target compose`. `render_compose_env()` emits non-secret keys only; structural Compose/env validators were added.
- **PDR-15:** `app/services/operations/deploy.py` writes the managed manifest only after a successful non-dry-run install, merges entries while preserving skipped files, and never writes on dry-run/failure. `app/deployment/drift.py` reports manifest entries no longer rendered as `STALE`, ignores unmanaged config/secret/manifest and `.bak`/`.tmp` names, strict-loads the manifest for checks, and saves atomically at `0644`. `deploy_check` uses the recorded install manifest as its baseline, resolves active paths against the current render, and reports stale/unmanaged counts separately.
- **PDR-16:** `app/deployment/lifecycle.py` resolves install mode from explicit `--mode`, `DEVLOG_MODE`, metadata or `detect_mode()`, maps canonical system/user unit names and Docker (`web`/`blog` -> `blog`, `worker`/`celery` -> `celery`, scheduler unsupported), uses `--user` for user-scope `systemctl`/`journalctl`, passes the Compose project directory and file, and returns clear unsupported-component errors. Lifecycle CLI commands accept optional `--mode`; deploy commands keep required `--mode` and `--user`.
- **PDR-17:** Render, install and check run context and per-artifact validators (systemd unit, nginx/Caddy proxy, Compose/env structure) and fail closed before any write. `InstallPlan.dry_run` is set by `plan_installation()`. Atomic writes use a unique destination-directory temp file opened with final mode (`O_CREAT|O_EXCL`, `fchmod`), fsync, `os.replace()` and directory fsync with no post-replace chmod window; dry-run creates no files/backups; failures restore backups and remove new files.
- **PDR-18:** Generated nginx adds `location /admin/` with `limit_req zone=admin burst=10 nodelay; limit_req_status 429;` after exact `/login` and `/admin/login` and before `/`, in HTTP and HTTPS configs, with `/health` exempt. The validator rejects unknown zones and no longer mistakes `server` lines inside `upstream` blocks for top-level servers; architecture security docs updated.
- **PDR-19:** `DriftStatus.STALE` is produced, Compose renderers/validators are re-exported from `app/deployment/__init__.py`, `InstallPlan.dry_run` is set, `detect_backend()` uses metadata when mode is omitted, and logrotate eligibility follows `LoggingConfig.file_enabled` rather than debug level.
- Docs: `architecture/deployment/managed-deployment.md`, `deployment.md`, `security.md`, `docker.md`, `cli.md`, `architecture/services/operations.md`, `docs/internals/agent-maintainer-notes.md` and `DEPLOY.md` updated.

### Verification

- Focused Phase 05 suites (`tests/deployment`, deploy/lifecycle/config context/serve/launch-template CLI tests): **376 passed, 21 skipped, 2 warnings**; deploy regression suites (`tests/deployment/test_service_deploy.py`, `tests/deployment/test_install.py`): **42 passed**.
- Packaging suite (`tests/packaging/test_wheel_contents.py`): **51 passed** (wheel/sdist builds, content checks, isolated install).
- Final broad non-E2E suite: **6,882 passed, 22 skipped, 7 deselected** in 272.83s; the seven env-sensitive layout/path tests passed separately without `DEVLOG_ENV_FILE` (**126 passed** across the two test files).
- `mypy app/ devlog_cli/`: **Success: no issues found in 204 source files**. Touched-file `ruff check` and `ruff format --check` passed; full-repo ruff still has one pre-existing E741 in unmodified `tests/e2e/test_lucid_skin.py` and pre-existing format drift in unrelated files. `scripts/check_dependency_manifest_consistency.py` passed.
- **Deliberate limits recorded in docs:** Compose validation is structural (no Docker CLI on this host), and `deploy check` compares installed files to the recorded install-time manifest while using the current render only for active/stale membership.
- **Not run locally:** live systemd and user-scope service install/lifecycle, Docker image/Compose generated stack `docker compose config`/up, nginx `nginx -t` and admin-zone burst, multi-worker Redis/Celery/scheduler runtime, live SMTP/TLS/S3 checks, and browser 2FA/session checks. The combined PR-12 staging record remains required.
