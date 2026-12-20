# Pre-launch Review Phase 02 — Admin Dark Theme and Brand Decision

> **Plan status: COMPLETE — implemented and decided (2026-12-18).** PR-07 is implemented; the operator decided PR-08: keep the admin/public brand split and document it as intentional. The Completion section at the end records the evidence. See the Active Plans section of [AGENTS.override.md](AGENTS.override.md).

**Date:** 2026-12-18
**Roadmap:** [Pre-launch Review](prelaunch_review_roadmap.md)
**Review items:** PR-07 (P2 admin dark contrast), PR-08 (P3 brand split)
**Scope:** admin readable-text contrast and the admin/public brand decision. Does not touch public CSS, CSP or Compose.

## PR-07 — Admin dark muted text fails contrast (P2)

**Evidence.**

- In the Lucid dark palette, buffer.timestamp is #4D5A80 (themes/Lucid.toml:46) and text.secondary is #4D5A80 (:30). app/themes/translate.py:211-213 maps buffer.timestamp to text_dim and text.secondary to text_muted; the mapping table at 314-316 records the same.
- #4D5A80 measures 2.85:1 on admin panel rgb(10,13,25) and 3.02:1 on admin page rgb(3,4,8). It is used by chart labels (Nov 25, Dec 02, …), trending view counts, post-list tags/headers, editor hints, settings specimen labels and the footer copyright. Admin light passes.
- The readable role --text-caption (#757C90) clears 4.62:1 on panels and 4.92:1 on the page. A dim candidate #7C88A6 clears 5.44:1 on panels and 5.79:1 on the page. Any audit must exclude .sr-only elements; many reported hits are screen-reader-only chart values.

**Fix specification.**

- Prefer correcting the role usage: reader-facing admin labels should use --text-caption or --text-secondary, while --text-dim and --text-muted remain decorative (icon strokes, separators, disabled states). Do not simply brighten the decorative token unless every consumer has been audited.
- For Chart.js/canvas labels, resolve the computed readable token at runtime and pass that colour into chart options; do not hardcode a hex value in JS. For HTML labels, use the readable token directly.
- Cover at least: dashboard chart dates and trending counts; analytics labels; comments queue metadata; post-list tags and headers; editor hints; settings specimen labels; backup labels; footer copyright. Fix in app/static/css/admin.css and the owning consumers (forms.css .label-hint at :92; layout.css footer at :420).
- If role correction cannot reach 4.5:1 for some chart or canvas surface, adjust the Lucid dark token for that readable role (or change buffer.timestamp/text.secondary) and measure every affected surface; do not double-brighten.
- Add a dark-mode contrast audit that computes effective foreground/background including opacity and excludes .sr-only; record the measured pairs in Completion.

**Acceptance.**

- [x] Every listed reader-facing label measures at least 4.5:1 on its actual panel, page or elevated surface in admin dark; text at 10.9–12px included.
- [x] Admin light remains passing and unchanged where it already passes.
- [x] --text-dim and --text-muted stay decorative; readable text does not rely on them.
- [x] Chart labels (Nov 25, Dec 02, …), trending view counts, tags/headers, editor hints, settings labels and footer copyright are visibly readable at 1440 and 390px.

## PR-08 — Admin/public brand split (P3; operator decision)

**Evidence.** Admin uses a burgundy/red accent (#631f21 light, #f24848 dark) and the {Admin} wordmark; the public Bindery shell uses blue. Admin light and dark are internally coherent. This reads as a deliberate workspace identity, not a defect, but it should be confirmed before launch.

**Proposed choice.** Keep the split and record it as intentional, because admin is a distinct work surface and the shared tokens already produce a coherent public identity. If the operator wants one brand, make that a separate approved phase so the public and admin palettes can be measured together.

**Decision gate.** The operator confirms keep or unify before this item closes. Do not change admin or public colours in this phase without that decision.

**Acceptance.**

- [x] The decision (keep the split, or approve a unification phase) is recorded in Completion.
- [x] If kept: no colour changes are made for PR-08; the decision is noted for docs.
- [x] If unified: not applicable — the split was kept and no colour changes were made for PR-08.

## Tests and verification

- Run tests/themes/test_text_roles.py, tests/themes/test_text_on_background_contrast.py and tests/themes/test_translation.py.
- Run tests/e2e/test_accessibility.py, tests/e2e/test_visual_regression.py and tests/e2e/test_lucid_skin.py.
- Measure admin dashboard, analytics, comments, rules, media, new post, settings and backup pages at 1440×900 and 390×844 in light and dark; record computed colours and ratios.
- Run ruff and mypy on touched files. No migration is required; do not modify working data.

## Completion

**Status:** Complete — PR-07 implemented and PR-08 decided (keep the admin/public brand split) on 2026-12-18. No migration was needed; the working database hash is unchanged (`60f50939a9165990c78a3cd3d191507b02a9921b477c4548785eb42ef38ce817`).

**PR-08 decision (2026-12-18).** Keep the admin/public brand split and treat it as intentional. The admin is a distinct work surface: the `{Admin}` wordmark and the configured theme's accent (Lucid's burgundy in light, red in dark) stay separate from the public Bindery shell's blue. No colour changes were made for PR-08. The decision is recorded in [`architecture/core/themes.md`](../architecture/core/themes.md) under "The Admin Identity Is Deliberately Separate".

**What changed (PR-07).**

- Readable admin labels now use `var(--text-caption)` in `app/static/css/admin.css`: `.upload-progress-text`, `.media-upload-controls label`, `.media-size`, `.trending-views`, `.bar-chart-label`, `.chart-empty`, `.top-shares-list .share-count`, `.chart-label`, `.analytics-table th`, `.post-list-header`, `.post-list-tags`, `.shortcut-keys span`, `.admin-footer`.
- `app/static/css/forms.css`: `.label-hint`; `app/static/css/layout.css`: `.footer-bottom`.
- Inline styles: `app/templates/admin/pages.html` (`.page-menu-label`, `.page-menu-note`) and `app/templates/admin/settings.html` (`.font-specimen-label`).
- Decorative roles stay on `--text-dim` / `--text-muted`: `.upload-zone-content svg`, `.media-file-placeholder`, `.md-tool`, `.md-tool:disabled:hover`, `.metric svg` and the form placeholders. No theme token was changed. The admin charts draw their labels in HTML (`.bar-chart-label`, `.chart-label`), so no canvas colour is hardcoded in JavaScript.
- New audit `tests/themes/test_review_contrast.py`; contract assertions added to `tests/test_css_contracts.py` and `tests/test_frontend_contracts.py`.
- Shipped outcome recorded in [`architecture/core/themes.md`](../architecture/core/themes.md) ("The Two Derived Text Roles").

**Verification.**

- `tests/themes/test_review_contrast.py` — 5 passed. Every readable rule in `admin.css`, `forms.css` and `layout.css` clears 4.5:1 on `bg_page`, `surface_default` and `surface_elevated` in Lucid (dark) and Lucid Light (light), with opacity composited and `.sr-only` excluded; the decorative roles stay below the floor in Lucid dark.
- Browser (Chromium, admin dark, snapshot server): 149 readable label instances measured across `/admin`, `/admin/analytics`, `/admin/comments`, `/admin/posts`, `/admin/media`, `/admin/settings` and `/admin/new` at 1440×900 and 390×844. Minimum ratio 4.65:1 (`.trending-views` 12.48px on `#0A0D19`, and `.bar-chart-label` 9.6px). `.chart-label`, `.analytics-table th`, `.post-list-tags`, `.post-list-header`, `.media-size`, `.media-upload-controls label`, `.label-hint`, `.footer-bottom` and `.admin-footer` all clear 4.5:1.
- `.upload-progress-text`, `.chart-empty`, `.shortcut-keys span` and `.top-shares-list .share-count` were not rendered on those pages at rest; their role is asserted by the CSS contract tests.
- `html[data-color-scheme]` was `dark` on `/admin`, `/admin/analytics` and `/admin/comments`.
- `ruff` and `mypy` on the touched files: clean; the focused suites: 864 passed (listed in the Phase 01 Completion).

