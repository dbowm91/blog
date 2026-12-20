# Production Readiness Phase 01 — Container, Proxy and Packaging

> **Plan status: COMPLETE — implemented and verified locally.** The outcome is documented in [architecture/deployment/docker.md](../architecture/deployment/docker.md), [architecture/deployment/security.md](../architecture/deployment/security.md), and [nginx/README.md](../nginx/README.md); this file is the historical record. Operator runtime checks remain unrun as recorded under Completion. See Historical Plans in [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-19
**Roadmap:** [Production Readiness Fixes](production_readiness_roadmap.md)
**Review items:** PDR-01 (P1 for the optional reverse-proxy profile), PDR-02 (P2)
**Scope:** the bundled nginx reverse-proxy profile and the packaged OpenAPI document. Does not change the pre-launch CSP/storage work in `prelaunch_review_phase_03_production_hosting.md` or the Compose environment list owned jointly with PR-11.

Docker CLI is absent on this host. Findings below are verified from the source and Compose/nginx files; the container acceptance steps are operator-run.

## PDR-01 — Reverse-proxy profile serves missing static files and has no certificate mount (P1 for `reverse-proxy`)

**Evidence.** `nginx/conf.d/blog.conf` maps `location /static/` to `alias /home/blog/app/static/;`, while `docker-compose.yml` and `templates/docker/compose.yaml` run `nginx:alpine` with only nginx configs, the `blog_data` volume at `/data:ro`, and nginx logs mounted. The nginx container has no `/home/blog/app/static` directory, so CSS, JavaScript, built assets, and other files under `/static/` return 404 in the optional reverse-proxy profile. `nginx/conf.d/blog.conf` also points TLS at `/etc/letsencrypt/live/blog.example.com/fullchain.pem` and `privkey.pem`, but neither Compose file mounts certificates; `nginx/README.md` tells the operator to mount them without a Compose mount contract, so starting the profile with TLS fails. `DEPLOY.md` Section 14 also says `Static files served by nginx, not proxied`, which conflicts with a proxy fix and must be updated.

**Fix specification.**

- Make `/static/` work in both the source and image/template Compose stacks without depending on host build output. Prefer proxying the generic `/static/` location to `http://blog:5000` and setting the existing immutable cache headers on that proxied location; Flask remains the single owner of static asset paths and the upload/media routes. Keep the more specific `/static/uploads/` and attachment handling locations if they still resolve from `/data/uploads`; verify their ordering so uploads do not fall into the proxy block.
- Stop hard-coding a domain-specific certificate path in `nginx/conf.d/blog.conf`. Use a stable pair under `/etc/nginx/certs/fullchain.pem` and `/etc/nginx/certs/privkey.pem` (or an explicitly documented equivalent) and mount a certificate directory read-only in both Compose nginx services, with a documented env override such as `NGINX_CERT_DIR` defaulting to a repository-local cert directory. Do not commit certificates; document the required files and `nginx -t` check in `nginx/README.md` and `DEPLOY.md`.
- Keep the reverse-proxy profile optional and keep the default `production` profile on `127.0.0.1:5000`. Update `DEPLOY.md` Section 14 to describe the actual serving path instead of requiring nginx to serve static files directly.
- Add a contract test that parses/asserts the nginx and Compose contracts: both Compose files mount the certificate directory, the nginx config does not reference `/home/blog/app/static/`, and the `/static/` and `/static/uploads/` locations are ordered as intended. Extend existing launch config tests rather than adding a second Compose parser if one already exists.
- Operator check: `docker compose --profile production --profile reverse-proxy config`, start with a test certificate, and `curl` `/static/css/base.css` (or the built asset named by the Vite manifest) and an uploaded file through HTTPS; both must return 200 with content type and the attachment route must preserve `Content-Disposition: attachment` and `nosniff`.

**Acceptance.**

- [ ] With the reverse-proxy profile enabled, `/static/` assets return 200 and are not 404 in the nginx container; upload and attachment routes still work.
- [ ] Both Compose files provide the nginx certificate mount contract and `nginx -t` passes when valid certificates are supplied; no certificate files are committed.
- [ ] `nginx/README.md`, `DEPLOY.md` Section 9/14, and the Compose contract tests describe the same static-serving and certificate behavior.
- [ ] The operator Docker check is recorded in the PR-12 staging evidence or explicitly deferred; no claim of local Docker verification is made.

## PDR-02 — OpenAPI spec is missing from Docker and wheel installs (P2)

**Evidence.** `app/__init__.py` registers Swagger UI at `/api/docs` with `API_URL = "/openapi.yaml"` and serves the spec with `send_from_directory(app.root_path, "../docs/openapi.yaml")`. `.dockerignore` excludes `docs/`, so the Docker build copies neither `docs/` nor the spec into `/home/blog`; the route resolves to a missing file and returns 404. `MANIFEST.in` and `[tool.setuptools.package-data]` in `pyproject.toml` include templates, static assets, migrations, and bundled themes but not `docs/openapi.yaml`; an installed wheel likewise has no spec. The source checkout works only because `docs/openapi.yaml` sits beside the package.

**Fix specification.**

- Give the spec one packaged home under the `app` package, for example `app/openapi.yaml` (or `app/static/openapi.yaml` if it must be reachable as a static asset); move the canonical file there rather than keeping two copies. Serve it with `send_from_directory(app.root_path, "openapi.yaml")` or the package-resource equivalent, and keep `/api/docs` pointing at `/openapi.yaml`.
- Add the file to `[tool.setuptools.package-data]` for `app` and to `MANIFEST.in`; update any documentation or tests that name `docs/openapi.yaml`. Confirm `.dockerignore` still excludes documentation directories without excluding the new packaged file.
- Add or update a packaging test in `tests/packaging/test_wheel_contents.py` asserting the spec exists inside the built wheel, and a Flask client test asserting `/openapi.yaml` returns 200 with YAML content and `/api/docs` renders the Swagger UI. Operator check: build the Docker image and curl both paths from the running container.
- Preserve Swagger UI and the existing public route; do not expose an unbundled repo-relative path or add a second spec copy in the image filesystem.

**Acceptance.**

- [ ] `/openapi.yaml` returns 200 with the packaged spec and `/api/docs` loads in a wheel install and in the Docker image.
- [ ] The spec has one canonical packaged source; packaging metadata and docs references agree.
- [ ] Packaging and app-route tests cover the wheel/package path; the Docker curl check is recorded operator evidence.

## Tests and verification

- Focused tests: `tests/packaging/test_wheel_contents.py`, existing Compose/launch config contract tests (`tests/test_launch_config_templates.py` and related deployment tests), and route/security tests covering `/openapi.yaml` and Swagger UI. Run `ruff check` and `mypy` on touched Python files.
- Operator checks (not run here): Docker image build and start, wheel installation into a clean virtualenv, reverse-proxy profile with mounted certificates, and the curl responses listed above. Extend the PR-12 staging record with the results.
- No database or Alembic migration is involved. Do not modify `config.toml`, `data/devlog.sqlite3`, or `data/uploads`.

## Completion

**Status:** Complete locally — operator runtime checks remain unrun.

### What changed

- **PDR-01:** `nginx/conf.d/blog.conf` proxies `/static/` to `http://blog:5000` with immutable cache headers, keeps `/static/uploads/` and attachment handling ordered ahead of the generic proxy, and uses `/etc/nginx/certs/fullchain.pem` and `/etc/nginx/certs/privkey.pem` for TLS. Both `docker-compose.yml` and `templates/docker/compose.yaml` mount `${NGINX_CERT_DIR:-./nginx/certs}:/etc/nginx/certs:ro`; no certificate files are committed. `nginx/README.md`, `DEPLOY.md`, `architecture/deployment/docker.md`, and `architecture/deployment/security.md` describe the static-proxy and certificate contract.
- **PDR-02:** The single packaged OpenAPI document is `app/openapi.yaml`; `app/__init__.py` serves it at `/openapi.yaml` from the package root while `/api/docs` keeps pointing at that route. `MANIFEST.in` and `pyproject.toml` package the file for wheels and sdists, the duplicate `docs/openapi.yaml` was removed, and packaging/route tests cover the packaged path.

### Verification

- Packaging suite (`tests/packaging/test_wheel_contents.py`): **51 passed**, including wheel and sdist builds, content checks, and isolated installation (`config init` then `config check`).
- Focused launch-config, nginx, OpenAPI, route and packaging tests passed.
- Final broad non-E2E suite: **6,882 passed, 22 skipped, 7 deselected** in 272.83s. The seven env-sensitive layout/path tests were verified separately without `DEVLOG_ENV_FILE` (two test files: **126 passed**).
- `mypy app/ devlog_cli/`: **Success: no issues found in 204 source files**. `ruff check` and `ruff format --check` passed on touched files; full-repo ruff still has pre-existing findings in unrelated files.
- **Not run locally:** Docker image build and start, reverse-proxy profile with mounted certificates, `nginx -t`, HTTPS checks for `/static/`, uploads and attachment headers, and container curls of `/openapi.yaml` and `/api/docs`. Docker CLI is absent on this host.
