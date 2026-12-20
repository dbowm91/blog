# Pre-launch Review Phase 03 — Production Hosting and Staging

> **Plan status: PROPOSED — not started.** Nothing in this plan has been approved or implemented. The Completion section at the end records **Status:** Not started. See the Active Plans section of [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-18
**Roadmap:** [Pre-launch Review](prelaunch_review_roadmap.md)
**Review items:** PR-09 (P1 for S3), PR-10, PR-11, PR-12 (P2)
**Scope:** S3/CSP correctness, the S3 dependency path, Compose environment parity and the operator staging verification. Local mixed media is already working; this phase covers the production paths and the evidence record.

## PR-09 — S3-hosted images are blocked by CSP img-src (P1 for S3 deployments)

**Evidence.** app/__init__.py:434-463 builds cdn_src and media_src. img-src is "self data:{cdn_src}" while media-src is "self{cdn_src}{media_src}". S3 URLs come from app/storage.py:340-343 (public_url or the bucket.s3.region.amazonaws.com URL). A production test_client with STORAGE_BACKEND=s3 and S3_PUBLIC_URL=https://media.example.invalid produced img-src 'self' data: and media-src 'self' https://media.example.invalid. S3 images and video posters are therefore blocked unless CDN_URL happens to name the same origin. S3 is documented as experimental and not CI-tested.

**Fix specification.**

- Add media_src to img-src as well as media-src and cdn_src. Cover both an explicit S3_PUBLIC_URL and the default bucket.s3.region.amazonaws.com origin, and keep the origin in the renderer's allowed media origins. Do not widen to wildcard hosts.
- Keep the same scheme/host validation used for the public media allowlist; do not include a URL with credentials or a path outside the configured origin.
- Add CSP assertions in tests/test_security.py for S3_PUBLIC_URL set and unset, with and without CDN_URL. Assert img-src contains the S3 origin, media-src contains it, and no unsafe wildcard is added.
- Add a browser check with an S3-configured test client that an uploaded image and a video poster load under the enforced CSP.

**Acceptance.**

- [ ] With STORAGE_BACKEND=s3 and S3_PUBLIC_URL set, img-src and media-src both contain the S3 origin; the default bucket origin behaves the same.
- [ ] An S3-hosted image and poster load in the browser under the enforced CSP.
- [ ] The public media allowlist and CSP accept the same origins; no wildcard is introduced.

## PR-10 — S3 path logs a raw boto3 ImportError (P2)

**Evidence.** pyproject.toml:67-69 already declares an optional s3 extra containing boto3. The local venv does not install that extra, and startup with STORAGE_BACKEND=s3 logged ModuleNotFoundError: boto3 from app/storage.py:239 (list_objects_v2). The app still returned 200, but the traceback is a poor operator experience and S3 has no CI coverage.

**Fix specification.**

- Fail fast with a clear configuration error when STORAGE_BACKEND=s3 and boto3 is missing, naming the install extra; or guard the media scan/health path so it reports storage unavailable with an actionable warning while basic health remains available. Choose and document one behavior.
- Document the install command for the optional extra in DEPLOY.md and the deployment guide; keep S3 marked experimental and do not claim it is CI-tested.
- Add a test for the missing-dependency path and an operator S3 acceptance step: configure the real bucket, upload an image and audio/video, verify image/poster CSP loading, range playback, media library listing, download and the documented backup caveat (local uploads backup does not include remote S3 objects).
- Do not enable S3 for launch until that acceptance passes; if launch is local-storage only, record that S3 remains deferred.

**Acceptance.**

- [ ] With STORAGE_BACKEND=s3 and no boto3, the app either refuses to start with a clear message or boots with a clear storage-unavailable warning; no raw traceback.
- [ ] DEPLOY.md states how to install the s3 extra and that S3 needs the operator acceptance.
- [ ] The S3 acceptance record exists before any S3 launch use.

## PR-11 — Source Compose drops production env settings (P2)

**Evidence.** The source docker-compose.yml:12-62 passes SECRET_KEY, ADMIN_PASSWORD, SMTP, Redis, Celery, scheduler, backup, health, metrics, API_KEY, PROXY_COUNT and BASE_URL, but not CDN_URL, STORAGE_BACKEND, S3_BUCKET, S3_REGION, S3_ACCESS_KEY, S3_SECRET_KEY, S3_ENDPOINT, S3_PUBLIC_URL, WEBHOOK_ENCRYPTION_KEY or RATE_LIMIT_STORAGE_URI. templates/docker/compose.yaml:10-45 passes them. .env.example documents most of them but not BLOG_DATA_VOLUME; both Compose files use BLOG_DATA_VOLUME. Dockerfile:57 sets DEVLOG_CONFIG_FILE=/etc/devlog/config.toml and Compose mounts blog_config:/etc/devlog, so config.toml remains a valid route, but .env settings do not reach a source-Compose container.

**Fix specification.**

- Add the missing pass-throughs to both the blog and celery services in docker-compose.yml (or the services that consume them), with the same defaults as templates/docker/compose.yaml. Keep secrets optional where they are optional; do not bake values into the image.
- Add BLOG_DATA_VOLUME to .env.example with a note that it is a test/bind-mount override; keep its default in both Compose files.
- Verify the rate limiter uses Redis in production when RATE_LIMIT_STORAGE_URI is set; if it is unset, document the in-memory fallback and its multi-worker limitation. Do not change the limiter default silently.
- Add a contract test that compares environment references in both Compose files and .env.example, with an explicit allowlist for test-only or optional entries. Keep the config.toml route documented for operators who prefer it.
- Validate docker compose config and a build/up on a Docker host; do not claim Compose was validated locally if Docker is absent.

**Acceptance.**

- [ ] The source Compose and template expose the same production setting names, with no missing CDN/S3/storage/webhook/rate-limit entries.
- [ ] .env values for those settings reach the container; secrets are supplied at runtime, not stored in the image.
- [ ] BLOG_DATA_VOLUME is documented; the config.toml route remains documented and works.
- [ ] Rate-limit storage is explicit and production behavior is documented.

## PR-12 — Staging verification is still operator-run (P2)

**Evidence.** DEPLOY.md:538-550 lists pre-launch/staging checks that this review could not execute: real SMTP newsletter confirm/unsubscribe, contact notification, admin forgot-password/reset and pending-comment notification; Redis health and Celery inspect ping/queue drain; real TLS/HSTS and router headers; backup create/verify/restore into a scratch directory including uploads; large-file download memory; and S3 if used. Locally verified: production cookie guard, metrics/health guards, security headers, image EXIF/rejection, real audio/video range playback, chunked upload/abort, Markdown allowlists, forced attachment and the cleanup CLI dry run. Docker CLI was not available, so the Compose build/config was not run.

**Fix specification.**

- Execute the checklist against HTTPS staging with FLASK_ENV=production, DEBUG=false, SESSION_COOKIE_SECURE=true, a real BASE_URL and strong SECRET_KEY/ADMIN_PASSWORD. Record the date, environment, operator and result in this phase's Completion section; do not mark launch-ready before that record exists.
- Run devlog data cleanup-launch as a dry run on a production snapshot, review the seed list, then apply only after operator confirmation; never point the dry run at the working database.
- Create a backup, verify it, restore the database and uploads into a scratch directory, and confirm both resolve; retain the encryption key separately. If S3 is enabled, test bucket reads/range/media/CSP and record the remote-object backup caveat.
- Verify Redis and one Celery worker (inspect ping, test queue, drain), SMTP flows and real TLS/HSTS. Observe memory during a large media download and attachment download.
- Repeat the browser acceptance at desktop and mobile in both schemes for the pages touched by the earlier phases; record the measurements with the Completion entry.

**Acceptance.**

- [ ] The staging checklist has an evidence row for every item above, or an explicit deferred decision approved by the operator.
- [ ] Backup restore into scratch succeeds for database and uploads; S3 remote objects are handled or explicitly deferred.
- [ ] No launch claim is made while any production-only check is unexecuted.
- [ ] The working database and uploads remain untouched during this verification.

## Tests and verification

- Add/extend CSP coverage in tests/test_security.py for S3 and default-bucket origins; add a Compose environment contract test; run tests/test_launch_cleanup.py and the existing backup/config/security suites.
- Run tests/test_launch_public_shell.py and tests/e2e playback/chunked checks only if you change shared upload or CSP code; otherwise record the local evidence already collected in the roadmap.
- Run ruff and mypy on touched files. No migration is required.

## Completion

**Status:** Not started. PR-09 to PR-12 are not implemented; the staging checklist has no operator record yet.
