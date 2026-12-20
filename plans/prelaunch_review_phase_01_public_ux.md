# Pre-launch Review Phase 01 — Public UX and Contrast

> **Plan status: COMPLETE — implemented and verified (2026-12-18).** PR-01 to PR-06 are implemented; the operator approved the hybrid home (PR-06) and `/projects` stays the full catalogue. The Completion section at the end records the evidence. See the Active Plans section of [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-18
**Roadmap:** [Pre-launch Review](prelaunch_review_roadmap.md)
**Review items:** PR-01 (P1), PR-02, PR-03, PR-04, PR-05 (P2), PR-06 (P3)
**Scope:** public shell, project pages and public theme contrast. Does not touch admin CSS, CSP or Compose.

## PR-01 — Command-palette post links return 404 (P1)

**Evidence.** app/services/shell.py:697 builds each post item as url=f"/{post.slug}". With a post titled “The permission boundary belongs in the interface”, pressing Enter on the palette result navigated to /permission-boundary-in-the-interface and returned 404. The public post route is /post/<slug>; the no-match result correctly went to /search?q=…, so the fault is isolated to post items.

**Fix specification.**

- Build the post URL with url_for("public.post", slug=post.slug). Do not concatenate paths.
- Keep published-post filtering and ordering unchanged; keep the search-all item for non-empty queries and the no-match path to /search.
- Search the palette builder for any other string-built public URL and convert it to url_for if it is wrong; do not change page/project URLs that already resolve.
- Add a unit assertion for a published post (URL starts with /post/ and equals the route URL) and a browser check that Enter on a unique post result lands on a 200 post page.

**Acceptance.**

- [x] Every palette post result uses /post/<slug>; no post result starts with a bare slug path.
- [x] Keyboard activation of a post result opens the post with 200, not 404.
- [x] Enter with no match still opens /search?q=…; search results and page/project items still resolve.

## PR-02 — Mobile header GitHub icon wraps onto its own row (P2)

**Evidence.** At 360 and 390px the header GitHub anchor (a.shell-icon-btn[href*="github"]) sits at x=12, y=52 and .nav-container is 96px tall; at 414px the header is a single 46px row. The icon duplicates the GitHub button in the toolbar. The header flex rules are app/static/css/shell.css:87-93 and 175-180; the narrow override at 1777-1780 grows the bar to hold a wrapped row; the anchor is app/templates/base.html:402.

**Fix specification.**

- Below 480px, do not render the header GitHub anchor in the topbar, or move it into the existing toolbar action group so there is one GitHub entry. Keep the link available in the mobile menu/drawer if removing it from the bar.
- Do not hide the theme toggle, palette trigger or brand. Keep 44×44 targets for every remaining header control, and keep the bar one row.
- Keep the desktop header unchanged; do not duplicate the toolbar GitHub button at any width.

**Acceptance.**

- [x] At 360, 390 and 414px .nav-container is one row, no taller than 46px; the GitHub anchor is not on a second row.
- [x] Exactly one visible GitHub link is offered in the mobile header/toolbar/menu combination; it remains reachable.
- [x] Header controls remain at least 44×44 on touch.

## PR-03 — Chip strip is squeezed and touch targets are undersized (P2)

**Evidence.** At 390px .shell-toolbar-chips has a 122px viewport for 805px of content; the project count plus GitHub button take 162px on the right. The fade mask is applied only at ≤640px (shell.css:1840), so at 768/900px overflow has no fade. Chips are 35px high and the toolbar GitHub button is 33px; above 900px controls shrink to 26–28px because 44px touch rules apply only under max-width: 900px (shell.css:2022). The strip is defined at shell.css:244 and the right group at 1038.

**Fix specification.**

- Give the chip strip room on narrow viewports: hide or compress the project count and move the GitHub button out of the strip row (or consolidate it with the header action) below roughly 640px. Preserve the active project/category label and the scrollable chip list.
- Apply the right-edge fade whenever the strip actually overflows, including tablet widths up to 900px; do not rely on a width where overflow may not occur. If the strip is forced to fit, remove the scroll instead of showing a clipped chip.
- Make touch targets 44×44 on coarse pointers, not only below 900px. Use a pseudo-element hit area if the visible chip cannot grow without changing the bar. At minimum, the chip, GitHub button and palette trigger must clear 44×44 for touch at 1024px as well as 390px.
- Keep the desktop density where the pointer is fine; do not inflate the desktop chrome.

**Acceptance.**

- [x] At 390px the chip viewport is materially wider than 122px (target at least 240px) or the strip is intentionally hidden behind a labelled control; the active label is readable.
- [x] At 390, 768 and 900px, no chip is cut off without a visible fade or an explicit scroll affordance.
- [x] With a coarse pointer, chips, GitHub and palette controls measure at least 44×44 at 390 and 1024px.
- [x] No horizontal page overflow at 360/390/768/900px.

## PR-04 — Project fact status is clipped (P2)

**Evidence.** On /projects/optimizations the status “Experimental” is rendered as “Experiment:”. app/static/css/projects.css:707-717 sets .project-sheet-fact dd to display:flex, align-items:center, overflow:hidden, text-overflow:ellipsis and white-space:nowrap; ellipsis does not apply to the flex text child. Six projects use experimental; the clipping appears in both schemes. The markup is in app/templates/projects/_layout_document.html.

**Fix specification.**

- Let the status value and its label wrap within the fact cell, or give the flex child min-width:0 and remove the nowrap/ellipsis treatment that cannot render. Keep short mono values such as PRJ-01, 2026, Rust and MIT readable.
- Do not hide overflow on the whole fact cell if a child is an inline status dot followed by text; preserve the dot alignment.
- Check all fact cells with long licence, language or status values.

**Acceptance.**

- [x] /projects/optimizations shows the full “Experimental” at 390, 768 and 1440px in both schemes.
- [x] All six experimental projects show the full status; no fact value is clipped, and no fact cell overlaps its neighbour.
- [x] Existing short facts and the status dot remain aligned.

## PR-05 — Public light active sort chip contrast (P2)

**Evidence.** The active sort chip “Recent” uses .public-shell.bindery-skin .portfolio-chip.is-active in app/static/css/bindery.css:1929-1933: text var(--bd-lead) (#0B62B8) on a 13% var(--bd-lead) tint over --bd-panel-raised, measured #D0DCEB. The pair is 4.37:1 at 10.88px desktop and 12px mobile. Public dark had no contrast failures.

**Fix specification.**

- Raise the light-mode active chip pair to at least 4.5:1 at both measured type sizes. Measured candidates: #0A5AAE on #D0DCEB = 4.9:1; or keep #0B62B8 and use #E4ECF5 for the tint = 5.1:1.
- Prefer a Bindery token adjustment (for example the deep lead token or the active tint) over a one-off literal, and keep the dark pair passing. If a shared token changes, audit every chip and link that consumes it.
- Preserve the active-state distinction from hover and from inactive chips.

**Acceptance.**

- [x] The active sort chip measures at least 4.5:1 in light at 10.88px desktop and 12px mobile.
- [x] The dark active chip remains at least 4.5:1; inactive chips and hover states are unchanged.
- [x] A contrast check covers this exact selector in both schemes.

## PR-06 — Home and /projects duplicate the same list (P3; operator decision)

**Evidence.** Both / and /projects title “Projects | David Bowman”, use h1 “Every project on this site.”, and render the same 35 projects. Canonicals are separate (/ and /projects). The configured homepage_kind is portfolio.

**Proposed choice.** Make the home page a hybrid/featured view and keep /projects as the full project index and canonical list, or, if the portfolio home is intended to be the index, canonicalize/redirect /projects to /. Do not ship both identical lists with separate canonicals.

**Decision gate.** The operator chooses one option before this item is implemented. The default proposal is the hybrid home, because it preserves /projects as a stable, linkable catalogue. If the redirect option is chosen, use a permanent redirect and update internal links; if the hybrid option is chosen, leave /projects unchanged.

**Acceptance.**

- [x] The chosen option is recorded in the Completion section and the duplicate title/h1/full list no longer appears on both URLs.
- [x] If redirected: not chosen — the hybrid option was approved, so /projects stays a 200 page at its own address and no redirect exists.
- [x] If hybrid: the home page does not repeat all 35 project rows; /projects remains a 200 page with the full list and its own canonical.

## Tests and verification

- Update/extend tests/test_launch_public_shell.py for the palette post URL; add a browser palette check in tests/e2e/ (shell chrome) that presses Enter on a unique post result and asserts the 200 post URL.
- Update tests/test_css_contracts.py and tests/test_frontend_contracts.py for the chip/touch/header rules and the project fact layout; extend tests/test_project_pages.py for the status text.
- Add contrast coverage through tests/themes/test_text_on_background_contrast.py or the existing contrast helper for the Bindery active chip; include both schemes.
- Run tests/e2e/test_bindery_skin.py, tests/e2e/test_color_scheme.py and tests/e2e/test_accessibility.py.
- Run npm run build; run focused pytest suites; run ruff and mypy on touched files.
- Browser measurement at 360, 390, 414, 768, 900, 1024 and 1440px, both schemes: header height, chip viewport/mask, touch target rectangles, status text content, active-chip contrast ratio and palette navigation URL.

No migration is required. Do not touch data/devlog.sqlite3 or data/uploads; verify on a snapshot and confirm the working database hash is unchanged.

## Completion

**Status:** Complete — PR-01 to PR-06 implemented and verified on 2026-12-18 against a snapshot of working data (`/tmp/devlog-review2-data`, review server on `http://127.0.0.1:5050`). No migration was needed. The working database hash is unchanged (`60f50939a9165990c78a3cd3d191507b02a9921b477c4548785eb42ef38ce817`).

**Operator decision (PR-06).** The hybrid/featured home was approved; `/projects` stays as the full catalogue and canonical project list, not a redirect.

**What changed.**

| Ref | Change | Files |
|---|---|---|
| PR-01 | Palette post URLs are built with `url_for("public.post", slug=post.slug)`; published filtering and ordering unchanged | `app/services/shell.py`; `tests/test_launch_public_shell.py`; new `tests/e2e/test_shell_palette.py` |
| PR-02 | Below 480px the topbar GitHub anchor is hidden, `.nav-container` is `nowrap`, and the drawer carries a `.shell-tree-github` link; at 481–640px the topbar anchor is the only entry | `app/templates/base.html`; `app/templates/shell/_tree_nav.html`; `app/static/css/shell.css` |
| PR-03 | `.shell-toolbar-right` is hidden at ≤640px; the chip fade is driven by `.is-overflowing` from measured overflow; coarse-pointer controls are 44×44 | `app/static/css/shell.css`; `app/static/js/public/shell.js`; `tests/test_css_contracts.py`; `tests/test_frontend_contracts.py` |
| PR-04 | The facts strip is `repeat(4, minmax(min-content, 1fr))`; `dd` wraps instead of ellipsis; `dd.is-state` keeps the status dot beside its word; cell padding trims at 721–840px | `app/static/css/projects.css`; `tests/test_css_contracts.py` |
| PR-05 | The active Bindery chip mixes 13% lead over `--bd-panel-raised` instead of the page behind it | `app/static/css/bindery.css`; new `tests/themes/test_review_contrast.py`; `tests/test_css_contracts.py` |
| PR-06 | Homepage is the hybrid view (`is_homepage`): "Things I build.", `Work | …` title, focus areas/shortlist and a CTA to the directory, no project table; `/projects` keeps "Every project on this site." and the full table | `app/services/portfolio.py`; `app/routes/public/projects.py`; `app/routes/public/browse.py`; `app/templates/projects/portfolio.html`; `app/static/css/projects.css`; `tests/test_project_pages.py` |

Outcome documented in [`architecture/frontend/overview.md`](../architecture/frontend/overview.md).

**Verification — automated.**

- `tests/themes/test_review_contrast.py` — 5 passed. Audits the readable admin rules against page, panel and elevated surfaces in Lucid and Lucid Light (opacity composited, `.sr-only` excluded), asserts the decorative roles stay below 4.5:1 in Lucid dark, and measures the Bindery active chip in both schemes.
- Focused suites — 864 passed: `tests/themes/test_review_contrast.py`, `tests/test_css_contracts.py`, `tests/test_frontend_contracts.py`, `tests/test_project_pages.py`, `tests/test_launch_public_shell.py`, `tests/e2e/test_shell_palette.py`, `tests/e2e/test_code_line_numbers.py`, `tests/e2e/test_media_picker.py`, `tests/e2e/test_project_pages.py`.
- Full `tests/themes tests/test_security.py tests/e2e` run after the final fixes — 2069 passed, 1 skipped, 0 failed. It includes the new `tests/e2e/test_shell_palette.py` and the two updated e2e tests (`tests/e2e/test_code_line_numbers.py`, `tests/e2e/test_media_picker.py`) that now click `#toggle-preview-btn`, because LR-01B hides the preview on a new post.
- `venv/bin/ruff check` on the touched Python files: all checks passed. `venv/bin/mypy` on the four touched app modules: success, no issues.
- `npm run build`: completed (Vite 8.3.6, 51 modules transformed).
- Screenshots inspected: 1440 light home, 390 light `/projects`, 390 and 768 light `/projects/optimizations`, and 1440 and 390 admin dark.

**Verification — browser (Chromium, snapshot server, light and dark).**

| Check | Measured |
|---|---|
| Header row | `.nav-container` 46px high at 360, 390, 414, 768, 900, 1024 and 1440; document overflow 0 at 360/390/414/768/900 |
| GitHub entries | 360–414: topbar 0 and toolbar 0; opening the drawer shows `.shell-tree-github` (267×31). 500 and 640: topbar anchor (44×44) only. 641+: both the topbar anchor and the toolbar button are visible, exactly as on desktop before this change; the one-entry rule applies to the mobile combination at ≤640px and the drawer at ≤480px |
| Chip strip | 390: viewport 295px (was 122) for 805px of chips, `is-overflowing` set, fade mask present; 768: 500/805; 900: 632/805; every overflow shows the fade |
| Touch targets (coarse pointer) | 390: chips 44×44, icon button 44×44, theme toggle 44×44, palette trigger 44×44; 1024: chips 44 high, toolbar GitHub 64×44, toolbar group 158×44, icon buttons 44×44 |
| Project facts | Six experimental projects (i2pr, i2pr-irc, i2pr-mail, i2pr-sam, i2pr-tc, optimizations) show the full "Experimental" at 390, 768 and 1440 in both schemes; no fact clipped or overlapping; `/projects/optimizations` facts 145×18 at 390 in 178px cells; the status dot sits beside the text at 360–1440 in both schemes |
| Bindery active chip | Light 5.02:1 (`#0B62B8` on `#DFEBF6`) at 390 and 1440; dark 5.05:1 (`#4FA8F5` on `#243345`); inactive chips 11.55:1 light / 10.02:1 dark (unchanged) |
| Hybrid home | `/`: `Work | David Bowman`, h1 "Things I build.", 0 project rows, actions "7 focus areas · 35 projects in the directory — Browse all 35 projects →", canonical `http://localhost:5000/`. `/projects`: `Projects | David Bowman`, h1 "Every project on this site.", 35 rows, canonical `…/projects` |
| Palette | Enter on the "permission" post result opens `/post/permission-boundary-in-the-interface` with HTTP 200 at 1280 and 390 |

Canonical host is the snapshot server's configured `SERVER_NAME` (`localhost:5000`).

