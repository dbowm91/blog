# Production Readiness Phase 04 — Account Recovery and Authentication

> **Plan status: COMPLETE — implemented and verified locally.** The outcome is documented in [architecture/core/configuration.md](../architecture/core/configuration.md) and [architecture/routes/admin-routes.md](../architecture/routes/admin-routes.md); this file is the historical record. Operator runtime checks remain unrun as recorded under Completion. See Historical Plans in [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-19
**Roadmap:** [Production Readiness Fixes](production_readiness_roadmap.md)
**Review items:** PDR-10 (P1), PDR-11 (P1), PDR-12 (P1)
**Scope:** administrator email provisioning and password-reset lookup, admin username/email notifications, admin session revocation on password changes, and lockout for failed 2FA attempts. Does not redesign Flask-Login public sessions or add a new authentication factor.

## PDR-10 — Admin email is never provisioned; forgot-password and pending-comment notifications silently fail (P1)

**Evidence.** `User.email` exists in `app/models.py` as a nullable unique column, and `app/email.py::send_password_reset()` sends to `user.email`, while `app/tasks.py::notify_pending_comment_task()` only sends to admins where `admin.email` is set. No normal creation path sets it: initial admin creation in `app/__init__.py` creates `User(username=cfg.admin.username, is_admin=True)` without email; `app/routes/admin/users.py::create_user()` creates `User(username=username, is_admin=is_admin)` without email; `app/services/operations/admin.py::create_admin()` does the same and the CLI `devlog admin create` has no email option. The admin user creation form/profile editor templates have no email input, and `AdminConfig` has only `username` (no `ADMIN_EMAIL` env mapping). Thus normal installations have no admin email, `send_password_reset()` has no recipient, and pending-comment notifications are skipped for every admin. Separately, `/admin/forgot-password` in `app/routes/admin/auth.py` queries `User.username` only, even though its flash says “username or email address”; `app/templates/admin/forgot-password.html` asks only for a username, while public login already accepts username or email. The reset response is generic, but when the matched account has no email the mail task cannot deliver and only logs a warning, so an operator following the documented reset route cannot recover access.

**Fix specification.**

- Add an admin email configuration and provisioning path: add `email` to the typed admin config (`[admin] email`, `AdminConfig` default empty), map an `ADMIN_EMAIL` environment variable (including `config` CLI serialization/redaction as appropriate), and set it on bootstrap admin creation when present without overwriting an existing admin's email. Include the field in onboarding's admin prompt/metadata for production/native/Docker profiles and in generated config docs. No Alembic migration is needed because the `users.email` column already exists.
- Add application-level email management for admins and ordinary users: an email input with shared validation (trim, valid address, uniqueness handled with a clear conflict message) on the admin create-user form and an editable email field on the existing user profile editor (or a dedicated edit endpoint) with an audit log entry; teach `app/services/operations/admin.py::create_admin()` to accept an optional email (including update-existing when an email is supplied) and add `--email` to `devlog admin create` (and list already exposes email). Existing accounts can be repaired through the UI or CLI; document that no automatic backfill occurs.
- Make forgot-password lookup support username or email as advertised: query username first, then email (normalize/compare email consistently with storage and handle unique collisions safely), update the template label/subtitle and autocomplete hint to “Username or email”, and keep the generic success response with timing/enumeration resistance. If the matched account has no deliverable email, log a warning without queuing a retrying Celery task and still return the generic response; if it does, queue the reset mail. `send_password_reset()`/task should guard a missing recipient instead of constructing a mail with `To: None`, and failures should remain operator-visible in logs.
- Add a production/doctor warning when no administrator has an email address, because password recovery and pending-comment notifications depend on it. Keep comment notification behavior graceful (skip admins without email, send to those with email) and add a test that an admin with email receives the notification while one without is skipped without an exception.
- Tests: bootstrap admin email; admin UI/CLI create and update email including duplicate rejection and audit; forgot-password by username and by email; generic response for missing accounts and missing email; `send_password_reset` recipient guard; pending-comment notification with mixed admin emails; doctor/config warning. Operator check through real SMTP in staging: request reset by username and email, receive and use the link.

**Acceptance.**

- [ ] A production install can configure an admin email at bootstrap, create/edit admin emails in the UI or CLI, and existing accounts can be given an email without manual SQL.
- [ ] Forgot-password accepts username or email exactly as the UI states, sends only to a real registered email, and keeps a non-enumerating response when no email exists.
- [ ] Pending-comment notification reaches admins with email and does not fail for admins without; a doctor/production warning flags missing admin email.
- [ ] Focused auth/admin/email/task tests pass; real SMTP delivery is recorded in staging evidence.

## PDR-11 — Administrative password changes do not revoke existing admin sessions (P1)

**Evidence.** `app/routes/admin/users.py::change_password()` sets the target user's password and commits, but does not delete the target's `AdminSession` rows. `app/services/operations/admin.py::reset_admin_password()` and `create_admin(update_existing=True)` likewise set a password without session cleanup. In contrast, `app/routes/admin/auth.py::reset_password()` deletes every `AdminSession` for the user before committing. Because `admin_required` validates the admin session row (not just the signed Flask-Login cookie), a stolen or previously issued admin session remains usable after an administrator changes the target's password, and the CLI reset path has the same gap.

**Fix specification.**

- Centralize password mutation and session revocation in one service path used by the admin UI route, CLI `devlog admin reset-password`, `create_admin(update_existing=True)`, and the reset-token flow: update the password hash, clear `reset_token`/`reset_token_expires_at`, and delete all `AdminSession` rows for the target user in the same transaction. Revoke sessions even when the password value happens to be unchanged; do not leave stale sessions on error (roll back cleanly). Write an audit log entry for the administrative change.
- If an administrator changes their own password through this path, revoke sessions (or preserve only the current session by issuing a fresh `AdminSession` and clearing the old rows) and force re-authentication; after the request, the old session cookie must no longer pass `admin_required`. For another user, revoke only that user's sessions.
- Keep the token-reset route behavior intact but route its session cleanup through the same service so there is one owner of session invalidation. Do not add a new database column unless a public-session revocation requirement is separately approved; this item covers tracked `AdminSession` rows.
- Tests: create an admin session, change the target password via UI and via CLI/service/service update-existing, assert the old session cookie is rejected on an admin route and the target can log in with the new password; assert another user's session remains valid; test self-change logout; update any existing admin route tests.

**Acceptance.**

- [ ] Every administrative password-change/reset path deletes the target's existing `AdminSession` rows and clears reset tokens in the same commit.
- [ ] An old admin session cookie no longer authenticates after the change; the target can establish a new session with the new password.
- [ ] Self-change forces re-authentication; other accounts' sessions and the token-reset flow remain correct; tests cover both UI and CLI paths.

## PDR-12 — Failed 2FA attempts bypass account lockout (P1)

**Evidence.** In `app/routes/admin/auth.py`, `/admin/login` checks `user.is_locked()` before accepting a password and records failed password attempts, then stores `pending_2fa_user_id` in the session. `/admin/login-2fa` fetches that pending user but never checks `user.is_locked()` and, on an invalid TOTP code or invalid backup code, only flashes “Invalid code” and sleeps for `LOGIN_FAILURE_DELAY`. It never calls `record_failed_login()` or commits an incremented counter. An attacker who knows the password therefore gets unlimited TOTP/backup-code guesses, and a pending 2FA session can still complete after the account has been locked by another request.

**Fix specification.**

- At the start of `/admin/login-2fa` GET/POST and immediately before accepting a code, check `user.is_locked()`; if locked, clear `pending_2fa_user_id`, flash the locked-account message, and redirect to `/admin/login` without accepting a code. Keep the existing pending-session requirement and rejection when 2FA is disabled/missing.
- On every invalid TOTP or backup-code attempt, call `record_failed_login(MAX_FAILED_ATTEMPTS, LOCKOUT_DURATION_MINUTES)`, commit the counter/lock timestamp, and preserve timing delay. When the attempt reaches the threshold, clear the pending 2FA session and redirect to login with the lockout message so further guesses are rejected at both endpoints. A successful TOTP or backup-code login continues to call `reset_failed_login()` and clear the pending state. Do not weaken backup-code single-use behavior or TOTP verification.
- Add tests in `tests/test_2fa.py` (and public auth tests if shared helpers change): repeated bad TOTP codes increment and lock at the configured threshold; a valid code is rejected once locked; an existing pending session cannot bypass a lock set elsewhere; successful TOTP and backup-code logins reset the counter; invalid backup code counts toward lockout. Check CSRF/session behavior remains unchanged.

**Acceptance.**

- [ ] Invalid TOTP and backup-code attempts increment the account failure counter and trigger the configured lockout.
- [ ] A locked account cannot finish a pending 2FA flow; a successful fresh login remains possible after lockout expiry (test with a controlled clock).
- [ ] Successful 2FA resets the failure counter; existing 2FA setup/disable/backup-code flows continue to pass.

## Tests and verification

- Focused tests: `tests/test_admin.py`, `tests/test_public_auth.py`, `tests/test_2fa.py`, `tests/test_email.py`, `tests/test_tasks.py`, admin CLI/service tests, config/onboarding tests. Run `ruff check` and `mypy` on touched files.
- Operator checks (not run here): configure real SMTP, verify forgot-password by username/email, verify admin password change/reset invalidates an existing browser session, verify repeated bad TOTP codes lock the account. Extend PR-12 staging evidence.
- No Alembic migration is required (`User.email` and lockout/session tables already exist). Do not change bundled themes or modify working data/config; use test databases or snapshots.

## Completion

**Status:** Complete locally — operator runtime checks remain unrun.

### What changed

- **PDR-10:** Added `AdminConfig.email`, `[admin] email`, `ADMIN_EMAIL` loader/profile/onboarding support, and production validation/doctor warnings when no administrator email is configured. Bootstrap admin creation applies the configured email without overwriting an existing one. The admin create form, profile editor, `create_admin(..., email=...)` and `devlog admin create --email` normalize/validate email and enforce case-insensitive uniqueness with audit entries. Forgot-password accepts username or case-insensitive email, keeps the same generic response, logs missing-recipient cases without queuing a task, and sends only to deliverable accounts. Pending-comment notifications deliver to admins with email and skip those without.
- **PDR-11:** Added `change_user_password()` in `app/services/operations/admin.py` as the shared password mutation path: updates the hash, clears reset tokens, deletes tracked `AdminSession` rows and writes an audit entry in one commit. Admin UI password changes, CLI reset, `create_admin(update_existing=True)` and the token-reset flow use it; self-change logs the administrator out, while another user's sessions are revoked only for the target.
- **PDR-12:** `/admin/login-2fa` checks `is_locked()` on GET/POST and before accepting a code. Invalid TOTP and backup-code attempts call `record_failed_login()` and commit the counter; reaching the threshold clears the pending 2FA session, and successful TOTP/backup-code login resets the failure counter. A locked account cannot complete a pending 2FA flow.
- **Regression fixed during final verification:** `SECTION_FIELD_TYPES` in `app/config/validation.py` now includes `admin.email`, so configs generated by `devlog config init` pass `config check`; `tests/config/test_config_roundtrip.py` gained a schema-drift regression test.
- Documentation updated in `architecture/core/configuration.md`, `architecture/routes/admin-routes.md`, `DEPLOY.md`, and onboarding/config docs.

### Verification

- Focused auth, admin, 2FA, email/task, operations, config and CLI tests passed earlier: **694 passed, 32 warnings**. Final packaging suite passed **51** tests including isolated `config init` then `config check`; the broad suite included the config validation tests.
- Final broad non-E2E suite: **6,882 passed, 22 skipped, 7 deselected** in 272.83s; the seven env-sensitive layout/path tests passed separately without `DEVLOG_ENV_FILE` (**126 passed** across the two test files).
- `mypy app/ devlog_cli/`: **Success: no issues found in 204 source files**. `ruff check` and `ruff format --check` passed on touched files; full-repo ruff still has pre-existing findings in unrelated files.
- **Not run locally:** real SMTP delivery for forgot-password by username and email, browser session invalidation after password change/reset, and repeated bad TOTP/backup-code lockout on staging. Pre-existing 2FA-disable duplicate-flash and legacy invalid backup-code hash cases were left untouched.
