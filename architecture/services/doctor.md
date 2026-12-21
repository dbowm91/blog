# Doctor — Diagnostic Framework

The `devlog doctor` command provides a single-command assessment of DevLog installation health. It identifies configuration, filesystem, database, service, dependency, and deployment failures before operators resort to manual debugging.

## Architecture

### Components

- **CheckRegistry** (`app/services/operations/doctor.py`) — Central registry of typed diagnostic checks. Each check has a stable ID, category, severity, timeout, and optional safe-fix capability.
- **DoctorContext** — Pre-loads config, paths, mode, and version once per doctor run. Shared across all checks via thread-local storage.
- **Execution Engine** — Runs checks sequentially with per-check timeouts (via threading) and a total timeout. Continues after individual failures. Enforces production-required check failures as nonzero exit.
- **Safe Fix System** — Allowlisted, idempotent corrections (e.g., create missing directories, remove stale PID files, rebuild FTS index).
- **Output Contract** — Human-readable (grouped by category, failures first) and JSON (structured envelope with checks, warnings, remediation).

### CLI Command

```
devlog doctor [OPTIONS]
  --production        Enforce production-required checks as failures
  --check CHECK_ID    Run a specific check by ID
  --category CAT      Filter checks by category
  --fix-safe          Apply safe fixes after checks
  --dry-run           With --fix-safe, print the plan without applying it
  --deep              Include expensive checks (SQLite integrity, WAL checkpoint)
  --no-parallel       Disable parallel check execution
  --list-checks       List all available checks and exit
  --json              Output in JSON format
```

## Check Categories

The registry holds **78 checks across 20 categories**. The counts below are the
measured values from `app/services/operations/doctor.py`.

| Category | Checks | Description |
|----------|--------|-------------|
| installation | 5 | Package version, installation metadata, stale metadata, release symlink, config and env-file path selection |
| configuration | 3 | Config load, config validation, unknown or deprecated keys |
| secrets | 3 | SECRET_KEY validity, ADMIN_PASSWORD presence, secret-file permissions |
| filesystem | 9 | Required directories, writability, ownership, symlink safety, filesystem type, Docker UID/GID mapping, service account, stale files, legacy remnants |
| database | 8 | Connectivity, migration head, orphaned migration state, path match, ownership, backend features, SQLite integrity, WAL checkpoint |
| search | 2 | FTS5 index presence, FTS schema and index health |
| assets | 3 | Frontend manifest, referenced static assets, upload and static serving |
| themes | 5 | Bundled catalog, selected theme resolution, accessibility, attribution, external theme directory |
| redis | 3 | Connectivity, authentication, selected database |
| celery | 4 | Broker configured, broker accessible, queue routing consistency, version compatibility |
| scheduler | 4 | Running state, lock staleness, next and last run status, single-owner verification |
| email | 3 | SMTP configuration, SMTP reachability, administrator recovery email |
| storage | 3 | Backend configured, writability, non-destructive S3 probe |
| deployment | 8 | Mode detection, drift, managed files, systemd and Compose syntax, bind address, stale PID files, process version match, image match |
| service | 2 | Service enabled and running, restart-loop detection |
| backup | 6 | Directory readiness, manifest parseable, encryption dependency, retention policy, verification state, path nesting risk |
| security | 3 | Session configuration, secret validation, cookie security |
| health | 1 | Health endpoint reachable |
| capacity | 2 | Disk space, inodes |
| proxy | 1 | Reverse proxy configuration |

## Result States

| State | Meaning |
|-------|---------|
| PASS | Check passed |
| WARN | Non-critical issue detected |
| FAIL | Required check failed |
| SKIP | Check not applicable (e.g., not SQLite) |
| ERROR | Check raised an internal error |

## Severity Levels

| Level | Exit Behavior |
|-------|---------------|
| REQUIRED | Failure causes nonzero exit |
| RECOMMENDED | Failure causes degraded exit (8) |
| OPTIONAL | Failure causes degraded exit (8) |

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | All required checks pass (warnings allowed) |
| 1 | Required check failed |
| 8 | Only optional/recommended checks warn/fail |

## Safe Fixes

| Fix ID | Description | Triggering check |
|--------|-------------|------------------|
| create_missing_dirs | Create missing runtime directories | `fs.required_dirs` |
| cleanup_stale_pid | Remove PID files for dead processes | `deploy.pid` |
| rebuild_fts | Rebuild FTS search index | `db.fts5` |
| correct_permissions | Set .env file to mode 600 | No check emits this fix |

Every safe fix:
- Is idempotent
- Avoids changing user-authored configuration
- Reports its outcome — `ok` and a detail string — in `applied_fixes`

`run_doctor(fix_safe=True, dry_run=True)` returns the applicable plan in
`safe_fix_plan` and applies nothing. Without `dry_run` the fixes run and their
outcomes come back in `applied_fixes`. `devlog doctor --fix-safe --dry-run`
previews the plan; `devlog doctor --fix-safe` applies it.

## Deep Checks

Deep checks are expensive (e.g., SQLite integrity scan, WAL checkpoint) and excluded by default. Use `--deep` to include them.

## JSON Output

```json
{
  "ok": false,
  "status": "failure",
  "code": "doctor.failed",
  "summary": "3 required check(s) failed",
  "details": {
    "mode": "system",
    "version": "1.0.0",
    "duration_ms": 1234.56,
    "paths": {
      "data_dir": "/var/lib/devlog",
      "database": "/var/lib/devlog/devlog.sqlite3",
      "config_file": "/etc/devlog/config.toml"
    },
    "checks": [
      {
        "check_id": "db.connectivity",
        "category": "database",
        "status": "pass",
        "severity": "required",
        "summary": "Database connected (1.2ms)",
        "duration_ms": 1.2,
        "details": {},
        "remediation": [],
        "safe_fix_id": null
      }
    ]
  },
  "warnings": ["..."],
  "remediation": ["..."],
  "safe_fix_plan": [],
  "applied_fixes": []
}
```

`safe_fix_plan` holds the plan when the run was a dry run. `applied_fixes`
holds one entry per fix that actually ran, each with `fix_id`, `check_id`, `ok`
and `detail`.

## Secret Redaction

All check details are redacted before output. Keys containing "secret", "password", "token", "key", or "credential" have values masked (first 2 chars + asterisks + last 2 chars).

## Engine Details

- **Topological dependency ordering**: Checks declare optional dependencies. The engine resolves execution order so that prerequisites run before dependents, preventing redundant work and ensuring consistent state.
- **Parallel execution**: Checks are grouped into batches by dependency level. Checks within a batch run concurrently via threads. Between batches, the engine waits for all checks in the current batch to complete before starting the next. Controlled by `parallel=True` parameter (default: True). Use `--no-parallel` CLI flag to disable.
- **Automatic secret redaction**: The engine redacts values in check details before output. Keys containing "secret", "password", "token", "key", or "credential" have values masked (first 2 chars + asterisks + last 2 chars).
- **Dry-run mode**: Safe fixes support dry-run execution. The engine reports what would change without applying mutations, allowing operators to review before committing.
- **Paths in output**: The envelope's `details.paths` carries the resolved runtime paths (`data_dir`, `database`, `config_file`). Individual check results do not carry source locations.
- **Operational error handling**: Checks that raise unexpected exceptions return an ERROR result with the traceback captured. The engine continues executing remaining checks and reports the error in the output without halting the run.
- **Config loading**: Loaded once via `DoctorContext.config` (lazy, cached)
- **Path resolution**: Loaded once via `DoctorContext.paths` (lazy, cached)
- **Per-check timeout**: Each check runs in a daemon thread with `thread.join(timeout)`. If the thread is alive after timeout, an ERROR result is returned.
- **Total timeout**: Remaining checks are skipped if total elapsed time exceeds `total_timeout` (default 120s).
- **Flask app context**: Pushed into worker threads via `app.app_context()` for checks that need database access.
