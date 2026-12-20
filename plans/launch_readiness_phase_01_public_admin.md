# Launch Readiness Phase 01 — Public, Admin and Content Fixes

> **Plan status: HISTORICAL — shipped.** The outcome is documented in [architecture/routes/public-routes.md](../architecture/routes/public-routes.md), [architecture/routes/admin-routes.md](../architecture/routes/admin-routes.md), and [architecture/frontend/overview.md](../architecture/frontend/overview.md); this file is the historical record.

**Date:** 2026-12-17  
**Roadmap:** [Launch Readiness](launch_readiness_roadmap.md)  
**Review items:** P1 #1, #2, #3, #4, #5, #7, #8, #9, #12, #13; P2 admin preview, comments guidance, pending-count semantics, contact checkbox, privacy notice, comment line-break CSS, comment setting documentation, mypy errors.

## Workstreams

### LR-01A — Public shell and reading experience

- **Reading progress and scroll chrome:** compute progress from the actual scroll container (`.shell-main` when the shell layout is active, window otherwise); audit navbar shrink and back-to-top visibility under the shell layout so they respond to the same scroller. Back-to-top must be reachable in the shell layout.
- **Command palette search:** index published post titles in `app/services/shell.py:_build_palette`, update placeholder/labels, and provide a clear search-all action that navigates to `/search?q=…` (including Enter with no match). Typing a term found by `/search` must either show matching posts or offer the site-search route directly.
- **Reading measure:** remove the shell's `max-width: none` override for `.prose` (and any equivalent `.post-full` rule that defeats it) so the base stylesheet's 34em measure owns desktop line length; keep mobile unchanged.
- **Mobile subscribe:** add a subscribe form to the mobile navigator/drawer (unique field id, CSRF token, accessible label) so subscription is reachable at `≤640px` while the statusbar form remains hidden.
- **Project title wrapping:** prevent a long single-word project title (e.g. `/projects/optimizations`) from leaving a one-letter orphan line.
- **Project filter persistence:** scope `devlog.shell.tree-filter` persistence to project tree views (clear or ignore elsewhere) and expose an active-filter indicator/clear affordance.
- **Mobile chips and touch targets:** strengthen chip-strip scroll affordance and enlarge header icon-button hit areas to at least 44×44 CSS px on touch/mobile without breaking the header layout.

### LR-01B — Admin usability and dashboard

- **New-post thumbnail:** render the cover preview image only when `img` exists or toggle a class; no escaped inline style or broken `<img>`.
- **Dashboard and analytics charts:** fix date labels (no repeated "Nov"/"Dec"; readable `Nov 23` style and non-overlapping analytics axis labels), constrain chart widgets, and eliminate horizontal overflow at 390px.
- **Comments discoverability:** move or duplicate Comments into the primary admin nav with a pending badge, add a pending-comments card/link on the dashboard, surface pending counts on the comments page, and exclude spam-marked comments from the "awaiting review" count.
- **Forgot password:** add the `/admin/forgot-password` link to the admin login form/template.
- **Editor preview container:** make the live preview full-width/responsive in the editor layout and remove the small centered card/tall empty space; collapse or defer preview on the new-post view.
- **Admin comments typing:** fix the mypy errors in `app/routes/admin/comments.py`.

### LR-01C — Comments, contact, privacy and typing

- **Comment form guidance:** add helper text that comments are moderated before appearing and email is not published, add `maxlength` attributes matching server limits, and add a privacy note/link.
- **Comment line breaks:** move `white-space: pre-line` for `.comment-body` into shared comment CSS so every skin/layout preserves line breaks.
- **Pending count semantics:** ensure the shared pending count excludes `is_spam` rows; document what the Pending tab shows.
- **Comment settings documentation:** document the config-only `COMMENT_*` controls and where to set them (no migration required).
- **Contact checkbox:** add `required` and a short hint to the `human` checkbox so the browser validates before POST.
- **Privacy notice:** add a concise privacy page (or reachable privacy content) and link it from forms/footer covering comments, newsletter, contact, and analytics data use.
- **Typing:** fix mypy errors in `app/models.py`, `app/routes/public/contact.py`, and `app/routes/public/comments.py`.

## Acceptance criteria

- [ ] Reading progress advances in the shell scroller; back-to-top and navbar chrome follow the same scroll source.
- [ ] Palette finds published posts and always offers `/search?q=…` for a non-empty query; placeholder matches behavior.
- [ ] Post body measure on desktop is within the base 34em/approx 65–75 character target; mobile unchanged.
- [ ] Mobile users can reach a working subscribe form with CSRF protection.
- [ ] Long project titles wrap without orphan characters; tree filter does not leak across unrelated pages.
- [ ] Admin new-post page has no broken image; admin dashboard has no horizontal overflow at 390px; chart labels are distinct and readable.
- [ ] Admin nav shows Comments and a pending count (spam excluded); dashboard surfaces pending comments; spam double-count is gone.
- [ ] Admin login links to forgot password.
- [ ] New-post preview is usable/full-width and not a small centered empty card.
- [ ] Comment and contact forms carry guidance, limits, privacy link, and required checkbox semantics; comment line breaks survive outside bindery.
- [ ] `mypy app devlog_cli` reports no errors.
- [ ] Focused tests and the final `ruff`/`mypy`/`npm run build` checks pass; browser checks record the visible outcomes.

## Verification

Filled in under `## Completion` after implementation.

## Completion

**Status:** Complete — all listed review items addressed locally.

### What changed

- **LR-01A (public shell):** reading progress and navbar collapse/back-to-top follow `.shell-main` when the shell layout is active and `window` otherwise; the palette indexes published posts and always appends a `/search?q=…` action for non-empty queries; removed the shell's `max-width: none` overrides for `.prose`/`.post-full` so `base.css`'s 34em measure owns desktop line length; added the mobile drawer subscribe form (unique field id, CSRF, label); long project titles wrap (`overflow-wrap: anywhere`); `tree-filter` persistence is scoped to project views with an active-filter indicator and clear control; header icon buttons meet 44×44 at mobile and chips keep their scroll affordance.
- **LR-01B (admin):** new-post cover preview renders only when an image exists; dashboard and analytics charts compute labels from the point count with non-overlapping intervals/tail labels, dense gap classes, and mobile padding with `overflow-x: clip`; Comments is a primary nav entry with a pending badge, the dashboard shows pending comments, and spam is excluded from pending counts; login links `/admin/forgot-password`; editor preview is full-width and hidden on new posts; admin comments typing fixed.
- **LR-01C (content):** comment form carries moderation/email guidance, min/max lengths, and a privacy link; shared `.comment-body { white-space: pre-line }`; pending count excludes spam; contact `human` checkbox is required with a hint; `/privacy` page added and linked; `COMMENT_*` settings documented in `USAGE.md`; typing fixed in models and public contact/comments.

### Verification

- `venv/bin/mypy app devlog_cli`: `Success: no issues found in 204 source files`.
- `venv/bin/ruff check app devlog_cli` and all Python files modified in this series: passed. `ruff format --check` passed on modified files except pre-existing drift in `tests/test_frontend_contracts.py` (untouched pre-existing drift also remains in `app/services/comment_moderation.py` and `devlog_cli/commands/config.py`).
- `npm run build`: succeeded.
- Focused pytest reruns after integration fixes: 89 passed. Full non-e2e suite: 6703 passed, 22 skipped in 272.54s. Affected e2e browser suites (`test_prose_measure.py`, `test_project_pages.py`, `test_shell_drawer.py`, `test_admin_ui_fixes.py`): 33 passed after updating the preview contract to assert the full-width preview keeps the published type size.
- Browser probes against a snapshot copy of working data (desktop 1280×900 and mobile 390×844): reading progress reached 29.74% at scrollTop 450 and back-to-top returned to 0; desktop prose width measured 489.59px (34em) and centred; palette listed published posts plus the site-search action, and Enter navigated to `/search?q=zzzznotfound`; project filter persisted only on project views and cleared; `/privacy`, contact hint/required checkbox, and comment guidance/min/max lengths rendered; admin dashboard and analytics labels had no overlaps or page overflow at 390px, and the mobile chart labels stayed inside the chart; new-post preview started hidden and toggled full-width; the mobile drawer subscribe form rendered with CSRF and a unique input id; header targets measured 44×44.

