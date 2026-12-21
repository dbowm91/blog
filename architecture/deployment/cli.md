# Operator CLI (`devlog_cli/`)

The `devlog` command is the standalone operator interface to a DevLog deployment. It is a
Click application that shares no code path with the Flask app: it builds a `CliContext`, calls a
service function, renders a `Result`, and exits with a stable exit code. The console script is
registered in `pyproject.toml` under `[project.scripts]` as `devlog = "devlog_cli.main:main"`, and
the package ships as `devlog_cli*` in the wheel. It is the primary surface for installing,
configuring, diagnosing and operating a running instance — the Flask CLI in `app/cli.py` is a
compatibility wrapper over the same services, not the primary interface.

## Module Files

| File | Owns |
|------|------|
| `devlog_cli/__init__.py` | Package version, read from installed distribution metadata via `importlib.metadata.version("devlog")`, falling back to `"0.0.0-dev"` when the distribution is not installed |
| `devlog_cli/main.py` | Root Click group `main`, global flags, and registration of every sub-group and top-level command |
| `devlog_cli/context.py` | `CliContext` dataclass and `ensure_app_context()` — the bridge to the Flask app |
| `devlog_cli/result.py` | `Result` dataclass, its `success` / `failure` / `degraded` factories, and JSON serialization |
| `devlog_cli/output.py` | `render_human()`, `render_json()` and the `render()` dispatcher |
| `devlog_cli/errors.py` | Domain exception hierarchy with per-class exit codes and stable error codes |
| `devlog_cli/exit_codes.py` | `ExitCode` IntEnum — the stable process exit status set |
| `devlog_cli/commands/__init__.py` | Empty package marker |
| `devlog_cli/commands/config.py` | `config` group — reads and writes configuration through `app/config/` |
| `devlog_cli/commands/admin.py` | `admin` group — admin user management |
| `devlog_cli/commands/db.py` | `db` group — integrity check, FTS rebuild, migrations |
| `devlog_cli/commands/themes.py` | `themes` group — catalog inspection and validation |
| `devlog_cli/commands/backup.py` | `backup` group — backup create / verify / inspect |
| `devlog_cli/commands/data.py` | `data` group — site data export / import |
| `devlog_cli/commands/media.py` | `media` group — orphaned media scan / cleanup |
| `devlog_cli/commands/onboard.py` | `onboard` group — first-run detection, planning and execution |
| `devlog_cli/commands/paths.py` | `paths` group — filesystem layout reporting and migration planning |
| `devlog_cli/commands/deploy.py` | `deploy` group — rendering and installing host-level configuration |
| `devlog_cli/commands/doctor.py` | `doctor` command — diagnostic check runner |
| `devlog_cli/commands/lifecycle.py` | `start`, `stop`, `restart`, `status`, `logs` — service lifecycle control |
| `devlog_cli/commands/serve.py` | `serve`, `worker`, `scheduler` — foreground runners and child-environment handoff |

## Invocation Contract

### Root group

`devlog_cli.main:main` is a Click group declared with `invoke_without_command=True`. Invoking
`devlog` with no subcommand renders the same result as `devlog version`. `--version` is Click's
`version_option` and prints `devlog, version <x>` before the group callback runs, so no
application is constructed for `--help` or `--version`.

### Global flags

| Flag | Context field | Effect |
|------|---------------|--------|
| `--version` | — | Print the version and exit |
| `--config PATH` | `config_path` | Path to the config file (must exist) |
| `--env-file PATH` | `env_file` | Path to the `.env` file (must exist) |
| `--json` | `json_mode` | Emit the JSON result envelope instead of human output |
| `-q`, `--quiet` | `quiet` | Suppress successful human-rendered result output; errors and JSON output remain visible |
| `-v`, `--verbose` | `verbose` | Include warnings, remediation hints and details in human output |
| `--no-color` | `no_color` | Disable Click colour output by setting `ctx.color` to `False` |

Because these are options of the root group, they must appear **before** the subcommand:
`devlog --json admin list`, not `devlog admin list --json`. Most groups additionally define their
own `--json` option, which is OR-ed with the global one — see [Notes and Gotchas](#notes-and-gotchas).

A command that defines its own `--config` or `--env-file` uses its own value when one is given and
falls back to the global one otherwise. `config check` follows this rule, as `config migrate`
already did, so `devlog --config PATH config check` checks `PATH` rather than falling back on
whatever configuration the working directory holds.

The command line resolves the configuration and the env file in system scope when the host carries
a system installation, so `/etc/devlog/config.toml` and `/etc/devlog/.env` are found without the
operator naming them. The detection uses `detect_mode()` from `app/filesystem/layout.py`; a host
without a system installation resolves exactly as before.

### Top-level surface

| Command | Kind | Purpose |
|---------|------|---------|
| `admin` | group | Manage admin users |
| `backup` | group | Backup and restore |
| `config` | group | Manage DevLog configuration |
| `data` | group | Import and export site data |
| `db` | group | Database operations |
| `deploy` | group | Deployment operations |
| `doctor` | command | Run diagnostic checks to assess installation health |
| `logs` | command | Show DevLog service logs |
| `media` | group | Media management |
| `onboard` | group | First-run and reconfiguration onboarding |
| `paths` | group | Manage filesystem paths and layout |
| `restart` | command | Restart the DevLog service |
| `scheduler` | command | Run the APScheduler jobs in the foreground |
| `serve` | command | Run the ASGI server in the foreground |
| `start` | command | Start the DevLog service |
| `status` | command | Show DevLog service status |
| `stop` | command | Stop the DevLog service |
| `themes` | group | Theme management |
| `version` | command | Show DevLog version information |
| `worker` | command | Run the Celery worker in the foreground |

The `lifecycle` commands are registered directly on the root group, so they are
`devlog start` rather than `devlog lifecycle start`.

`serve`, `worker` and `scheduler` are the foreground runners. The user-scope
systemd units call them, because a user installation has no single system-wide
release prefix; `serve` runs granian against `app.asgi:asgi_app`, `worker` runs
`celery -A app.celery_app worker`, and `scheduler` starts APScheduler in-process
and blocks until `SIGINT` or `SIGTERM`. `serve` and `worker` spawn their child
process with `CliContext.child_env()`, which exports the resolved
`DEVLOG_CONFIG` and `DEVLOG_ENV_FILE` paths while preserving inherited
environment; `scheduler` runs in the already-configured parent process.

## `CliContext`

`CliContext` is the object stored in `ctx.obj` by the root group callback and read by every
command via `ctx.obj`.

| Field | Type | Default | Meaning |
|-------|------|---------|---------|
| `config_path` | `Optional[Path]` | `None` | Config file path from `--config` |
| `env_file` | `Optional[Path]` | `None` | Env file path from `--env-file` |
| `json_mode` | `bool` | `False` | JSON output requested |
| `quiet` | `bool` | `False` | Quiet mode requested |
| `verbose` | `bool` | `False` | Verbose output requested |
| `no_color` | `bool` | `False` | Colour suppression requested |

The global Click callback builds `CliContext` from parsed options. The context
provides `selected_paths()`, `child_env()` and `ensure_app_context()`; `main()`
applies `no_color` directly to Click's context.

`ensure_app_context()` imports `create_app` from `app` lazily — the deferred import keeps
`--help` and `--version` from building an application — and returns the app object. Callers push
the context themselves:

```python
app = cli_ctx.ensure_app_context()
with app.app_context():
    result = some_service_function()
```

`ensure_app_context()` calls `create_app(config_path=self.config_path, env_file=self.env_file)`, so the
global `--config` and `--env-file` flags reach the Flask app and every service command built on it.
`selected_paths()` resolves the effective config and env files with `resolve_config_path()` and
`resolve_env_file_path()` (the same resolution `create_app()` uses) and returns either path or
`None`. `child_env()` copies `os.environ` and exports `DEVLOG_CONFIG` / `DEVLOG_ENV_FILE` for the
selected paths; it adds no secrets.

## The `Result` Model

### Fields

| Field | Type | Meaning |
|-------|------|---------|
| `ok` | `bool` | Whether the operation succeeded |
| `status` | `str` | `"success"`, `"failure"` or `"degraded"` |
| `code` | `str` | Stable dotted operation code |
| `summary` | `str` | One-line human summary |
| `details` | `dict[str, Any]` | Structured payload |
| `warnings` | `list[str]` | Non-fatal warnings |
| `remediation` | `list[str]` | Suggested operator actions |
| `exit_code` | `ExitCode` | Process exit status to use |

### Factories

| Factory | `ok` | `status` | `exit_code` |
|---------|-----|----------|-------------|
| `Result.success(code, summary, **kwargs)` | `True` | `"success"` | `ExitCode.SUCCESS` |
| `Result.failure(code, summary, exit_code=ExitCode.GENERAL_FAILURE, **kwargs)` | `False` | `"failure"` | Caller-supplied |
| `Result.degraded(code, summary, **kwargs)` | `False` | `"degraded"` | `ExitCode.DEGRADED` |

`degraded` deliberately sets `ok=False`, so a degraded run is not reported as a success even
though the operation completed.

### Serialization

`to_dict()` produces `{"ok", "status", "code", "summary", "warnings", "details"}`, adding
`"remediation"` only when the list is non-empty. `to_json(indent=None)` serializes it with
`ensure_ascii=False`.

This envelope is the CLI's own contract. It is not the same shape as the service-layer
`OperationResult` in `app/services/operations/results.py`, which has no `status` field — see
[Operations Services](../services/operations.md).

### Rendering

`devlog_cli/output.py` provides three functions.

| Function | Default stream | Output |
|----------|----------------|--------|
| `render_human(result, *, verbose=False, file=None)` | `sys.stderr` | `result.summary`, prefixed with `Error: ` when `ok` is `False`. With `verbose=True` it also prints each warning as `  Warning: ...`, each remediation entry as `  Hint: ...`, and details as `  Details: {json}` |
| `render_json(result, *, file=None)` | `sys.stdout` | `result.to_json(indent=2)` |
| `render(result, *, json_mode=False, verbose=False, file=None)` | — | Dispatches to `render_json` when `json_mode` is set, otherwise to `render_human` |

Human output goes to stderr and JSON output to stdout, so the two modes are not
interchangeable in a pipeline.

## Exit Codes

`devlog_cli/exit_codes.py` defines `ExitCode`, an `IntEnum` with stable numeric values.

| Member | Value | Meaning |
|--------|-------|---------|
| `SUCCESS` | 0 | Operation completed successfully |
| `GENERAL_FAILURE` | 1 | Unclassified failure |
| `INVALID_USAGE` | 2 | Invalid arguments, or input rejected by the operator |
| `INVALID_CONFIG` | 3 | Configuration failed validation |
| `MISSING_DEPENDENCY` | 4 | An optional dependency required by the operation is unavailable |
| `DATABASE_ERROR` | 5 | Database unreachable, corrupt, or missing a required table |
| `SERVICE_ERROR` | 6 | A managed service (systemd unit, container) failed to start, stop or act |
| `BACKUP_ERROR` | 7 | Backup creation, verification or inspection failed |
| `DEGRADED` | 8 | Operation completed but with a degraded status |

### Mapping a service result onto an exit code

A command renders its `Result` and then raises `SystemExit(result.exit_code)`. The mapping is
per-command, not centralised:

| Command | Condition | Exit code |
|---------|-----------|-----------|
| `config check` | Validation produced errors | `INVALID_CONFIG` (3) |
| `config check` | Validation produced warnings or infos only | `DEGRADED` (8) |
| `config check --allow-warnings` | Validation produced warnings or infos only | `SUCCESS` (0) |
| `backup create` | `backup.create.db_not_found` | `DATABASE_ERROR` (5) |
| `backup create` | `backup.create.encryption_unavailable` | `MISSING_DEPENDENCY` (4) |
| `backup create` | Any other failure | `BACKUP_ERROR` (7) |
| `admin create` | `ValueError` from the password policy | `INVALID_USAGE` (2) |
| `admin create` | `ConflictError` | `GENERAL_FAILURE` (1) |
| `admin promote` | `ValueError` or `ConflictError` | `GENERAL_FAILURE` (1) |
| `admin reset-password` | `ValueError` | `INVALID_USAGE` (2) |
| `data import` | Neither `--dry-run` nor `--apply` supplied | `INVALID_USAGE` (2) |
| `media scan`, `media cleanup` | Service failure | `SERVICE_ERROR` (6) |
| `doctor` | Service status `"failure"` | `GENERAL_FAILURE` (1) |
| `doctor` | Service status `"degraded"` | `DEGRADED` (8) |
| `doctor` | Any other status | `SUCCESS` (0) |

`config check --allow-warnings` reports the same findings but exits `0` when the
configuration has warnings and no errors. The systemd unit uses it for its
pre-start check: a configuration advisory is not a reason to refuse to start,
while a configuration error still is. Without the flag the degraded exit code
is the default, so a pipeline that wants a warning to fail the step keeps it.

`doctor` is the one command that maps a service status directly onto an exit code without
building a `Result`.

Click's own usage errors — unknown command, unknown option, or a `click.Path(exists=True)`
argument that does not exist — exit with Click's code `2`, which coincides with
`ExitCode.INVALID_USAGE`.

## Error Model

`devlog_cli/errors.py` defines a domain exception hierarchy. Each class carries the exit code
and the stable error code it maps onto.

| Exception | Base | `exit_code` | `code` |
|-----------|------|-------------|--------|
| `DevlogError` | `Exception` | `ExitCode.GENERAL_FAILURE` (1) | `error.general` |
| `ConfigError` | `DevlogError` | `ExitCode.INVALID_CONFIG` (3) | `error.config` |
| `DatabaseError` | `DevlogError` | `ExitCode.DATABASE_ERROR` (5) | `error.database` |
| `ServiceError` | `DevlogError` | `ExitCode.SERVICE_ERROR` (6) | `error.service` |
| `BackupError` | `DevlogError` | `ExitCode.BACKUP_ERROR` (7) | `error.backup` |
| `MissingDependencyError` | `DevlogError` | `ExitCode.MISSING_DEPENDENCY` (4) | `error.missing_dependency` |

`DevlogError.__init__(message, *, remediation=None)` stores the optional remediation hint on the
exception.

The hierarchy is **not** wired into the command layer. No command module imports
`devlog_cli.errors`; commands catch raw `Exception`, `ValueError`, `ConflictError` and
`FileExistsError` and hand-build a `Result.failure(...)` with an explicit exit code. The classes
are exercised only by `tests/cli/test_result.py`.

## Command Reference

### `devlog config`

This group does not use the operations service layer — it calls `app/config/` directly.

| Command | Purpose | Calls |
|---------|---------|-------|
| `check` | Validate the effective configuration; report schema, security, filesystem, dependency and compatibility findings | `app.config.loader.load_effective_config()`, `app.config.paths.resolve_config_path()`, `app.config.validation.validate_all()` |
| `show` | Print the effective configuration, optionally with source provenance per field | `load_effective_config()`, `app.config.serialization.config_to_dict()` |
| `explain` | Explain one field: type, default, effective value, source, env var, secret flag, production note | `load_effective_config()`, `config_to_dict()` |
| `paths` | Show where the config file and env file are resolved from | `app.config.paths.resolve_config_path()`, `app.config.paths.resolve_env_file_path()` |
| `init` | Write a `config.toml` from a named profile (`--profile`), with `--output` and `--force` | `app.config.profiles.get_profile()` |
| `migrate` | Migrate a config file to the current version; `--dry-run` previews | `app.config.migration.needs_migration()`, `dry_run_migration()`, `apply_migration()`, `backup_config()` |

### `devlog admin`

| Command | Purpose | Calls |
|---------|---------|-------|
| `create` | Create an admin user; enforces the password complexity policy; `--password-file` reads the password from a file, `--update-existing` promotes on conflict | `app.services.operations.admin.create_admin()` |
| `promote` | Grant admin rights to an existing user | `app.services.operations.admin.promote_admin()` |
| `reset-password` | Reset an admin user's password | `app.services.operations.admin.reset_admin_password()` |
| `list` | List admin users | `app.services.operations.admin.list_admins()` |

### `devlog db`

| Command | Purpose | Calls |
|---------|---------|-------|
| `check` | Run the SQLite integrity check | `app.services.operations.database.check_database_integrity()` |
| `rebuild-search` | Rebuild the FTS5 search index | `app.services.operations.database.rebuild_search_index()` |
| `status` | Report Alembic migration status | `app.services.operations.database.get_migration_status()` |
| `migrate` | Apply pending Alembic migrations | `app.services.operations.database.run_migrations()` |

### `devlog themes`

| Command | Purpose | Calls |
|---------|---------|-------|
| `list` | List available themes; `--source` filters by `all`/`bundled`/`external`, `--warnings` includes diagnostics, `--verbose` adds absolute paths | `app.services.operations.themes.list_theme_descriptors()` |
| `validate` | Validate a Halloy TOML theme file or a registered theme name | `app.services.operations.themes.validate_theme()` |
| `inspect` | Inspect a theme's full details; `--css` emits the generated CSS variables instead of the envelope | `app.services.operations.themes.inspect_theme()` |
| `refresh` | Rebuild the theme registry | `app.services.operations.themes.refresh_theme_registry()` |
| `paths` | Show theme resource paths and configuration | `app.services.operations.themes.get_theme_paths()` |
| `accessibility` | Run WCAG contrast checks across the catalog; `--strict` rejects external themes with mandatory failures | `app.services.operations.themes.run_accessibility_check()` |

### `devlog backup`

| Command | Purpose | Calls |
|---------|---------|-------|
| `create` | Create a backup; `--compress`, `--encrypt` and `--keep` control the archive form and retention | `app.services.operations.backup.create_backup_operation()` |
| `verify` | Verify a backup archive | `app.services.operations.backup.verify_backup()` |
| `inspect` | Inspect a backup archive's contents | `app.services.operations.backup.inspect_backup()` |

### `devlog data`

| Command | Purpose | Calls |
|---------|---------|-------|
| `export` | Export site data to a JSON archive; `--force` overwrites an existing destination | `app.services.operations.transfer.export_site_data()` |
| `import` | Validate and apply an import archive; `--dry-run` validates only, `--apply` executes, `--skip-confirmed`/`--include-confirmed` controls subscriber handling | `app.services.operations.transfer.validate_import()`, `import_site_data()` |

### `devlog media`

| Command | Purpose | Calls |
|---------|---------|-------|
| `scan` | Scan for orphaned media files; read-only | `app.services.operations.media.scan_orphaned_media()` |
| `cleanup` | Delete orphaned media; destructive, requires `--apply` | `app.services.operations.media.apply_orphaned_media_cleanup()` |

### `devlog onboard`

| Command | Purpose | Calls |
|---------|---------|-------|
| `detect` | Detect an existing installation | `app.services.operations.onboard.detect_installation()` |
| `plan` | Produce a first-run plan; `--scope` selects `system` or `user`, `--mode` and `--profile` narrow the plan | `app.services.operations.onboard.generate_plan()` |
| `run` | Execute the plan; `--dry-run` previews, `--non-interactive` refuses prompts, `--accept-defaults` takes every default, `--admin-username` / `--admin-password-file` / `--site-url` supply answers | `app.services.operations.onboard.apply_onboarding()` |
| `resume` | Resume an interrupted onboarding from `--data-path` | `app.services.operations.onboard.resume_onboarding()` |

### `devlog paths`

This group calls `app/filesystem/` directly rather than the operations service layer.

| Command | Purpose | Calls |
|---------|---------|-------|
| `status` | Report all resolved paths with provenance, existence and permissions; `--mode` selects the install mode (default `development`) | `app.filesystem.layout.InstallMode`, `app.filesystem.layout.RuntimePaths.for_mode()` |
| `discover-legacy` | Search for a legacy layout; read-only, `--search-root` bounds the search | `app.filesystem.discovery.discover_legacy_layout()` |
| `migrate` | Plan a layout migration from `--from-mode` to `--to-mode` | `app.filesystem.migration.plan_migration()` |
| `check` | Health-check the resolved filesystem paths; `--mode` selects the install mode (default `development`) | `app.filesystem.verification.verify_migration()` |

### `devlog deploy`

`--mode` (`system`, `user`, `docker`, `development`) is required on all three
subcommands; `--user` forces `user` mode; `--json` switches output. Render,
install and check validate the deployment context and every rendered artifact
before returning or writing.

| Command | Purpose | Calls |
|---------|---------|-------|
| `render` | Render systemd, Compose, Caddy, nginx and logrotate files; `--target` (`systemd`, `compose`, `caddy`, `nginx`, `logrotate`, `all`) is repeatable and defaults to `all`; `--output DIR` writes review copies, `--print` embeds content in the result | `app.services.operations.deploy.deploy_render()` |
| `install` | Install rendered files; `--target` selects components (default all), `--dry-run` previews without writing or backups, `--force` overwrites with `.bak` backups, `--base-dir` overrides the target root and manifest directory | `app.services.operations.deploy.deploy_install()` |
| `check` | Check installed files against the managed manifest; missing/corrupt manifests fail explicitly, stale entries are reported, unmanaged files are informational warnings | `app.services.operations.deploy.deploy_check()` |

### `devlog doctor`

| Command | Purpose | Calls |
|---------|---------|-------|
| `doctor` | Run the diagnostic check registry; `--production` applies production-mode checks, `--check` runs one check, `--category` filters by category, `--fix-safe` applies registered safe fixes (with `--dry-run` it previews the plan instead), `--list-checks` enumerates the registry, `--deep` enables slow checks, `--no-parallel` runs serially | `app.services.operations.doctor.run_doctor()`, `get_registry()`, `get_safe_fix_plan()` |

See [Doctor Service](../services/doctor.md) for the check registry and severity model.

### Lifecycle commands

These are registered directly on the root group.

All five accept optional `--mode`; omitted resolves through `DEVLOG_MODE`,
installation metadata and `detect_mode()`. `start`/`stop`/`restart` manage the
web component; `logs` accepts `--component` (`web`, `worker`/`celery`, or
`scheduler` where supported).

| Command | Purpose | Calls |
|---------|---------|-------|
| `devlog start` | Start the DevLog service (`--mode`) | `app.services.operations.deploy.lifecycle_start()` |
| `devlog stop` | Stop the DevLog service (`--mode`) | `app.services.operations.deploy.lifecycle_stop()` |
| `devlog restart` | Restart the DevLog service (`--mode`) | `app.services.operations.deploy.lifecycle_restart()` |
| `devlog status` | Show the DevLog service status (`--mode`, `--json`) | `app.services.operations.deploy.lifecycle_status()` |
| `devlog logs` | Show service logs (`--mode`, `--follow`/`-f`, `--tail`, `--component`/`-c`, `--json`) | `app.services.operations.deploy.lifecycle_logs()` |

### `devlog version`

| Command | Purpose | Calls |
|---------|---------|-------|
| `version` | Show version information | None — reads `devlog_cli.__version__` |

## Relationship to `app/cli.py`

`app/cli.py` registers Flask CLI commands that call the same operations services. It exists for
compatibility with `flask ...` invocations inside an activated application environment.

| Flask command | Equivalent `devlog` command |
|---------------|----------------------------|
| `flask rebuild-search` | `devlog db rebuild-search` |
| `flask cleanup-orphaned-images` | `devlog media cleanup --apply` |
| `flask create-admin` | `devlog admin create` |
| `flask promote-admin` | `devlog admin promote` |
| `flask check-integrity` | `devlog db check` |
| `flask export-data` | `devlog data export` |
| `flask import-data` | `devlog data import` |
| `flask themes list` | `devlog themes list` |
| `flask themes validate` | `devlog themes validate` |
| `flask themes inspect` | `devlog themes inspect` |
| `flask themes accessibility` | `devlog themes accessibility` |
| `flask seed` | No equivalent |

Which to use:

| Concern | `devlog ...` | `flask ...` |
|---------|--------------|-------------|
| Environment | Standalone; builds the app itself via `ensure_app_context()` | Requires `FLASK_APP=run:app` and an importable app environment |
| Output contract | `Result` envelope with stable operation codes | Ad-hoc `click.echo` text, no envelope |
| Exit status | Stable `ExitCode` values | `SystemExit(1)` on failure, `0` otherwise |
| JSON support | `--json` on most commands | `--json` only on the `themes` subcommands |

`flask seed` is the one command with no operations-service backing: it writes tags, users, posts,
subscribers and pages inline in `app/cli.py`, and it has no `devlog` equivalent.

## Notes and Gotchas

1. **`--quiet` and `--no-color` are active global options.** `render()` resolves the quiet
   setting through `_resolve_quiet()` and suppresses successful human-rendered results; the
   root callback sets `ctx.color = False` when `no_color` is selected.

2. **`devlog_cli/errors.py` is dead code.** No command raises or catches `DevlogError` or a
   subclass; commands catch raw exception types instead. Adding a new error class will not change
   any behaviour.

3. **`config explain` and `config show --effective` report the loader's own sources.** The
   provenance is built in the loader's order — the configuration file, then the environment file,
   then the process environment — so a field still at its default is reported as `default`, one
   set in the environment file as `env` with `env_source` `env_file`, and one set in the
   process environment as `env` with `env_source` `process`. Where several variables write the
   same field (`database.uri` by `SQLALCHEMY_DATABASE_URI` and `DATABASE_URL`), the one the
   loader would use is the one named. The AI key follows the exception the loader itself makes: it
   is never read from the configuration file, and under the `opencode_go` provider it comes from
   `OPENCODE_GO_API_KEY` rather than `AI_API_KEY`. A variable that is set wins over one that is
   not, empty or not: `AI_PROVIDER=` is the provider the loader takes. The environment file is
   read with the loader's own parser, so the two cannot drift apart on the awkward lines.

4. **`devlog_cli/commands/config.py` duplicates the configuration defaults.** It keeps its own
   `_SECTION_DEFAULTS` snapshot instead of reading `app/config/model.py`, which AGENTS.md names as
   the canonical source of truth. The snapshot covers all 23 sections of the model and is in sync
   with it, but the top-level scalars (`secret_key`, `admin_password`, `session_cookie_secure`,
   `proxy_count`, `flask_env`, `testing`) are outside it — and out of reach of `config explain` in
   any case, since it reads a field as `section.name` and they have no section.
   `OPENCODE_GO_API_KEY` is in the registry under the name the loader gives it rather than as a
   field of its own: the loader folds it into `ai.api_key` when the provider is `opencode_go`, so
   the effective key is reported under `ai.api_key` and its own name is not a field.
   The registry keeps its own map from an environment variable to the field it writes as well,
   and the suite compares that map, the snapshot and the secret fields against the loader's
   (`TestTheRegistryMatchesTheLoader`), so a variable one side knows and the other does not fails
   a test rather than reaching a user.

5. **`config show --effective` gives the top-level scalars no source.** `secret_key`,
   `admin_password`, `session_cookie_secure`, `proxy_count`, `flask_env` and `testing` have
   no section, so they are listed with their value but without the provenance the sectioned fields
   get, and `config explain` cannot reach them at all — it reads a field as `section.name`.

6. **`ensure_app_context()` propagates the selected config and env files.**
   `CliContext.ensure_app_context()` passes `config_path` and `env_file` to
   `create_app()`, and `serve`/`worker` pass `child_env()` to their subprocesses so
   children inherit `DEVLOG_CONFIG` / `DEVLOG_ENV_FILE`. The `config` group still reads
   its own command options and falls back to the global paths.

7. **Two groups bypass the operations service layer.** `config` calls `app/config/` directly and
   `paths` calls `app/filesystem/` directly. Everything else goes through
   `app/services/operations/`.

8. **`devlog paths migrate` only plans.** It calls `plan_migration()`; `execute_migration()` in
   `app/filesystem/migration.py` is not reachable from the CLI, so the CLI never moves files.

9. **Human output goes to stderr, JSON output to stdout.** `render_human()` defaults to
    `sys.stderr` and `render_json()` to `sys.stdout`, so `devlog admin list > out.txt` captures
    nothing in human mode.

10. **Several commands bypass the `Result` envelope.**
    - `themes list` in human mode prints a table with `click.echo` and never renders a `Result`.
    - `themes inspect --css` echoes raw CSS and returns.
    - `devlog doctor --json` prints `doctor_result.to_dict()` — the **service-level**
      `OperationResult` dict — rather than the CLI envelope, so its key set differs: it has no
      `status` key and always carries `remediation`.
    - `devlog doctor --list-checks --json` prints a bare JSON array of check descriptors.
    `tests/cli/test_command_parity.py` asserts the envelope shape only for the commands that use
    it.

11. **`--json` placement is inconsistent between groups.** The global flag must precede the
    subcommand. Per-command `--json` options exist on `config check`, `config show`,
    `config paths`; all `db` commands; `themes list`, `themes validate`, `themes inspect`,
    `themes accessibility`; `backup inspect`; `media scan`, `media cleanup`; `onboard plan`,
    `onboard run`, `onboard resume`; all `paths` commands; all `deploy` commands; `doctor`;
    `status`; `logs`. The remaining commands honour only the global flag: `admin *`,
    `data export`, `data import`, `backup create`, `backup verify`, `onboard detect`,
    `config explain`, `config init`, `config migrate`, `themes refresh`, `themes paths`, `start`,
    `stop`, `restart`.

12. **`devlog data import` resolves `--dry-run` and `--apply` by precedence, not validation.**
    Passing both runs the dry run, because the dry-run branch is tested first. Passing neither
    fails with exit code 2.

13. **`devlog media cleanup` without `--apply` is a dry run** that still exits 0 and prefixes its
    summary with `"Dry run: "`.

14. **`deploy render --print` and `--output` are mutually exclusive in effect.** `--output`
    writes files named `{target}-{basename}` into the directory only when `--print` is absent;
    `--print` embeds the file contents in the result's `details` instead of writing to stdout.
    `deploy install` with no `--target` installs all components.

15. **`--user` overrides `--mode` on the deploy commands.** Supplying `--user` forces the
    effective mode to `user` regardless of `--mode` on `render`/`install`/`check`. The
    lifecycle commands take `--mode` but define no `--user` option.

16. **Five groups are defined twice.** `devlog_cli/commands/config.py`, `db.py`, `backup.py`,
    `data.py` and `media.py` each declare a module-level `click.group()` with the same name as the
    group in `devlog_cli/main.py`. The commands are attached to the `main.py` group by
    `register_*_commands(group)`; the module-level group objects are unreachable but retain the
    same `Command` instances.

17. **`--config` path validation is inconsistent.** The root group's `--config` and
    `config migrate --config` use `click.Path(exists=True)` and fail with a Click usage error on
    a missing file, while `config check --config` uses a plain `click.Path` and passes the
    nonexistent path on to `load_effective_config()` and `resolve_config_path()` instead of
    rejecting it.

18. **The version falls back to `0.0.0-dev`.** `devlog_cli/__init__.py` reads the version from
    installed distribution metadata, so running from a source checkout that was never installed
    reports `0.0.0-dev`.

## Backup and Launch Cleanup Commands (2026-12-17)

`devlog backup create` creates a paired database and uploads backup set
(`blog_<timestamp>.db` plus `blog_<timestamp>_uploads.tar`, honoring
`--compress`, `--encrypt`, and `--keep`). Results include `uploads_archive_path`;
when S3 storage is active, a warning notes that the archive covers only the local
uploads directory.

| Command | Behavior |
|---|---|
| `devlog backup verify-uploads <archive>` | Decrypts when needed, validates archive members and layouts, and reads every member |
| `devlog backup list-uploads <archive>` | Lists safe member paths in the archive |
| `devlog backup restore-uploads <archive> [--uploads-dir DIR] --apply` | Restores into `DIR` (default: configured uploads directory); refuses to run without `--apply`, and refuses unsafe members, root targets, or symlink targets |

`devlog data cleanup-launch` previews removal of launch seed data (dry run by
default) and only changes the database with `--apply`. It selects sample posts whose
title and slug both match `Sample Post N: Testing the Blog` / `sample-post-N`
(with matching N), seeded non-admin users `author1`–`author3` only when they have no
referenced content (skipped users are reported), and subscribers matching
`subscriberN@example.com`. Orphaned tags are deleted after a re-check. Page views
attached to removed posts are removed with them; `--clear-analytics` additionally
clears all `PageView` rows (not `ShareEvent`). `--apply` runs transactionally,
removes FTS entries for deleted posts, and rolls back if FTS removal fails.

## See Also

- [Managed Deployment](managed-deployment.md) — systemd units, compose and proxy rendering, drift and lifecycle
- [Installation](installation.md) — installation modes, responsibility boundaries and path resolution
- [Deployment & Operations](deployment.md) — deployment context, renderers and drift detection
- [Docker](docker.md) — container orchestration
- [Security](security.md) — authentication, CSRF and security headers
- [Operations Services](../services/operations.md) — the service layer the CLI calls into
- [Doctor Service](../services/doctor.md) — diagnostic check registry and severity model
- [Filesystem Layout](../core/filesystem.md) — `RuntimePaths`, install modes and legacy migration
- [Configuration](../core/configuration.md) — the typed configuration system and its precedence chain
- [Onboarding](../core/onboarding.md) — the onboarding package behind `devlog onboard`
- [Themes](../core/themes.md) — the theme system behind `devlog themes`
