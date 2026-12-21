# CI/CD (`.github/workflows/`)

GitHub Actions workflows for testing and deployment.

## Workflows

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `ci.yml` | push to `main`, pull_request, weekly schedule (Mondays 08:00 UTC) | Full test suite and release gates |
| `release.yml` | push of a `v*` tag | Builds and publishes the wheel, sdist, Docker bundle and `checksums.txt` |
| `installer-smoke.yml` | push to `main`, pull_request | Builds release artifacts and exercises `scripts/install.sh` (native install, Docker bundle extraction, dry run) and runs ShellCheck on the installer |
| `test.yml` | push, pull_request | A minimal pytest run without the coverage gate |

## ci.yml Jobs

`ci.yml` defines eleven jobs.

### 1. lint-and-type
- **Tool**: `ruff` (linting and format check), `mypy` (type checking)
- **Python**: 3.12

### 2. test
- **Tool**: `pytest` with coverage
- **Coverage**: Minimum 80%
- **Python**: 3.12 (single-version matrix)
- **Database**: SQLite
- **Dependencies**: `requirements-dev.txt` and `pip install --no-deps -e .` — the project itself must be installed, not only its dependencies. `importlib.metadata.version("devlog")` raises `PackageNotFoundError` otherwise, the `doctor` package-version check reports a warning, and the command exits `8` (degraded) instead of `0`

### 3. theme-policy
- **Tool**: `python scripts/theme_accessibility_report.py --strict`
- **Purpose**: Every bundled theme translates and has no unexpected mandatory accessibility failure

### 4. migration-chain
- **Tool**: `python -m pytest tests/test_migration_chain.py tests/test_migration_drop_theme_preset.py -v`
- **Purpose**: The Halloy migration revisions apply, downgrade and re-apply cleanly
- **Dependencies**: `requirements-dev.txt` and `pip install --no-deps -e .` — the job runs pytest, so it needs the test toolchain, not just the runtime dependencies
- **Depends on**: `test`

### 5. theme-package-verification
- **Tool**: `python -m build` then `python scripts/verify_theme_package.py dist/*.whl`
- **Purpose**: The built wheel carries the packaged theme resources

### 6. frontend-build
- **Tool**: Node.js 20, `npm ci` + `npm run build`
- **Purpose**: Build frontend assets

### 7. security-audit
- **Tool**: `pip-audit`
- **Purpose**: Vulnerability scanning
- **Mode**: `-S` (strict dependency collection) — `pip-audit` already exits non-zero when it finds a vulnerability, and `-S` additionally fails the job when a dependency cannot be resolved
- **Pinned version**: `pip-audit>=2.10.1,<3.0` — the flag set is only stable inside a major version

### 8. docker-build
- **Tool**: `docker build .`
- **Purpose**: Verify the Dockerfile builds successfully and the resulting image contains the frontend assets
- **Steps**:
  1. Builds the image with tag `devlog:ci`
  2. Verifies `/home/blog/app/static/dist/.vite/manifest.json` exists in the image (confirms the frontend builder stage produced assets)

The path is rooted at the image's `WORKDIR` (`/home/blog`), not at `/app`.

This job validates the multi-stage build pipeline: Node.js frontend build → Python dependency install → runtime image assembly.

### 9. e2e-tests
- **Tool**: Playwright
- **Environment**: Docker-based with `--profile production`
- **Browser**: Chromium
- **Compose file**: `docker-compose.yml` with `--profile production`. The blog service publishes `127.0.0.1:5000:5000` and nginx belongs to the `reverse-proxy` profile, so the suite reaches the application directly at `http://127.0.0.1:5000`
- **No CI overlay**: there is deliberately no `docker-compose.ci.yml`. Compose merges port lists instead of replacing them, so an overlay that re-declared the blog's port would bind the host port twice and the container would refuse to start with `address already in use`
- **Base URL**: Configured via `E2E_BASE_URL` env var (default: `http://127.0.0.1:5010`; CI sets `http://127.0.0.1:5000`)
- **Shared database**: the suite browses the container, so both must read and write the same data. `BLOG_DATA_VOLUME` bind-mounts a host directory as the container's `/data`, the container migrates that file on start, and the suite points `E2E_DATABASE_URI` at the same path. The database file is created world-writable before the container starts, because the container runs as uid 1000 and the test process runs as the runner; SQLite gives the `-wal` and `-shm` sidecars the same permissions as the database file. `DEVLOG_DATA_DIR` points the suite at the same directory, so an uploaded image is served by the container
- **Dependencies**: `requirements-dev.txt` and `pip install --no-deps -e .` — the job builds its own application fixture, so the project must be importable and installed
- **Depends on**: `test`, `docker-build`
- **Failure diagnostics**: Dumps logs for blog, redis, celery services

### 10. dependency-consistency
- **Tool**: `python scripts/check_dependency_manifest_consistency.py`
- **Purpose**: `requirements.txt`, `pyproject.toml` and the lock/manifest files agree

### 11. release1-package-smoke
- **Tool**: `npm ci` + `npm run build`, then `python -m build --wheel`, installed into an isolated virtualenv
- **Purpose**: Smoke-tests the published wheel — the `devlog` CLI and an app-context operation
- **Frontend build**: required, because the wheel must carry `app/static/dist/` for the Vite assets to resolve at runtime
- **Install**: `pip install dist/*.whl` — the wheel's own dependencies are resolved from PyPI, so `--no-index` cannot be used
- **Required environment**: `SECRET_KEY`, `ADMIN_PASSWORD` and `DEVLOG_DATA_DIR` are exported for the smoke steps. The CLI validates the configuration, so without the secrets `config check` reports them as errors (exit 3) and `themes list` refuses to start
- **Config file**: `config init --profile development --output PATH`. The `--config` option does not exist on `config init`; `--output` names the file to write
- **Exit codes**: `config check` exits `8` (degraded) when it reports warnings only, `3` when it reports errors and `0` when it is clean. The smoke step accepts `0` and `8` and fails on anything else
- **Working directory**: the steps run from `/tmp`, outside the source checkout, so the wheel has to resolve the migrations it ships rather than a `migrations/` folder next to the caller

### Job Dependency Chain

```
lint-and-type ──> test ──> migration-chain
                      └──> e2e-tests <── docker-build
theme-policy
theme-package-verification
frontend-build
security-audit
dependency-consistency
release1-package-smoke
```

- `lint-and-type` must pass before `test` runs
- `test` must pass before `migration-chain` and `e2e-tests` run
- `docker-build` must pass before `e2e-tests` runs (E2E needs the Docker image)
- The remaining jobs run in parallel with each other

### Schedule

The CI workflow runs on a weekly schedule (Monday 08:00 UTC) in addition to push/PR triggers.

## installer-smoke.yml Jobs

`installer-smoke.yml` builds the release artifacts once and then exercises the installer against them.

### native-install
- **Purpose**: Installs the built wheel into a release directory and runs the `devlog` CLI from it
- **Layout**: `releases/<version>/venv`, a `current` symlink and a `bin/devlog` symlink. The `bin` directory must exist before the symlink is created
- **Required environment**: `SECRET_KEY` and `ADMIN_PASSWORD`. The CLI validates the configuration, so without the secrets `config check` reports them as errors (exit 3) and `themes list` refuses to start
- **Config file**: `config init --profile development --output PATH` — `--config` is not an option of `config init`
- **Exit codes**: `config check` accepts `0` and `8` (degraded, warnings only) and fails on anything else

## Pinned Toolchain

The lint, format and type gates are pinned so that a tool release cannot turn the build red without a code change.

| Tool | Pin | Why |
|------|-----|-----|
| `ruff` | `>=0.15.2,<0.16` | The formatter output changes between ruff minor releases; the repository is formatted for 0.15.x |
| `mypy` | `>=2.4.0,<2.5` | New mypy minor versions add checks that fail on code this repository has not changed |
| `pytest` | `>=9.0.2,<10.0` | A pytest major release changes collection and fixture semantics |
| `pip-audit` | `>=2.10.1,<3.0` | The CLI flag set is only stable inside a major version |

The ruff rule selection is declared explicitly in `pyproject.toml`:

```toml
[tool.ruff.lint]
select = ["E4", "E7", "E9", "F"]
```

Ruff changed its default rule set in 0.17 — a release that added roughly 1,200 findings to files this repository has never touched. Declaring the selection keeps `ruff check .` deterministic regardless of the installed ruff version; the version pin keeps `ruff format --check .` deterministic.

The development toolchain lives in `requirements-dev.txt` and in the `dev` extra of `pyproject.toml`. Both must list the same tools. `scripts/check_dependency_manifest_consistency.py` compares only the *runtime* dependencies (`pyproject.toml` against `requirements.txt`).

## Dependency Vulnerability Policy
`security-audit` fails on any known vulnerability in the runtime dependency set, so a bound in `requirements.txt` and `pyproject.toml` is raised whenever an advisory lands. The current set was raised for:

| Package | From | To | Advisories |
|---------|------|----|------------|
| `pillow` | `>=12.2.0,<13.0` | `>=13.0.0,<14.0` | 41, all fixed in 13.0.0 |
| `filelock` | `>=3.0.0,<4.0` | `>=4.2.1,<5.0` | 14, all fixed in 4.2.1 |
| `cryptography` | `>=42.0.0,<43.0` | `>=50.0.0,<51.0` | 9, all fixed in 50.0.0 |

`cryptography` 46.0.4 is the first release without a macOS `x86_64` wheel, so Intel Mac installs need a source build from that point on. The deployment targets are Linux, through Docker or a native systemd unit.

## Test Configuration

From `pyproject.toml`:
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--cov=app --cov-report=term-missing"
markers = [
    "e2e: end-to-end browser tests",
]
```

The test configuration lives in one file: `pyproject.toml` owns the paths, the
default coverage options, and the marker registry.

Minimum coverage: 80%, enforced by the CI gate (`--cov-fail-under=80` on the
full-suite steps) rather than by the coverage configuration, so that a
partial-suite run is not failed by a threshold it cannot reach.

The gate was briefly lowered to 75% while the CI gates were repaired, because the
80% floor had never passed. It is back at 80%: the suite now reaches 84.6%
(21 041 of 24 869 statements and branches covered), the extra headroom coming
from focused tests for the feed and series API, the posts API, the project
document admin, the doctor checks, storage, the Celery tasks, onboarding and
the CLI commands.

### Running Tests Locally

```bash
ADMIN_PASSWORD=test-password-123 SECRET_KEY=test-secret-key-test-secret-key-1234 .venv/bin/python3 -m pytest tests/ --ignore=tests/e2e -v --cov=app --cov-fail-under=80
```

Required environment variables:
- `ADMIN_PASSWORD` - Set to any value for admin tests
- `SECRET_KEY` - Set to any value for session/CSRF tests

## See Also
- [Docker](docker.md) - Docker setup
- [Testing](../testing/test-suite.md) - Test infrastructure
- [Release Validation Skill](../../.skills/release_validation/skill.md) - The local equivalent of the CI gate, and how to diagnose a failing stage
