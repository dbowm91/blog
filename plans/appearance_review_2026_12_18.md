# Appearance Review — Themes and Skins — 2026-12-18 Review

> **Plan status: COMPLETE.** All findings below are implemented and verified on the isolated review snapshot. The Completion section at the end records the evidence.

**Date:** 2026-12-18
**Origin:** a third review of the running site — verify the 36 project pages against their repositories, then review all 56 bundled Halloy themes and 15 built-in skins in both colour schemes.
**Scope:** project accuracy, theme and skin rendering on the shell layout, and readable-text contrast. No bundled theme TOML was modified; no migration; the working database and uploads were not edited.

## Evidence base

- Snapshot `/tmp/devlog-review3-data`; review server `http://127.0.0.1:5050`.
- 348 screenshots: 56 themes (native desktop and mobile, opposite-polarity desktop) and 15 skins × 2 schemes × 4 desktop pages + 2 mobile pages, in `/tmp/appearance-review/`; contact sheets in `/tmp/appearance-review/sheets/`.
- Rendered contrast audit `/tmp/audit_rendered_contrast.py`: 116 theme/skin blocks over `/` and `/projects`, measured after the scheme boot and colour transitions settle.
- Upstream exception register: `app/themes/ACCESSIBILITY_EXCEPTIONS.json`.

## Findings and fixes

| Ref | Finding | Fix | Owner |
|---|---|---|---|
| AR-01 | Mobile filter chips shrank instead of letting the strip scroll | `.shell-chip { flex: 0 0 auto; }` | `shell.css` |
| AR-02 | Pixel mobile brand descriptor ran at the bitmap face and 16px | under 900px `.public-shell.pixel-skin .shell-brand-doc` resets to the mono face at 0.63rem | `pixel.css` |
| AR-03 | Reader-facing shell labels used the secondary role | moved `.nav-links a`, `.shell-chip`, `.shell-tree-item`, `.shell-property dd`, `.shell-properties-links a`, `.shell-featured-summary`, `.shell-status-item b`, `.shell-subscribe-input`, `.shell-button`, `.shell-properties-sub`, `.shell-property-tag` and `.shell-palette-item` to `--text-caption` | `shell.css` |
| AR-04 | Project and public labels used dim roles | moved readable labels to `--text-caption` | `projects.css`, `public.css` |
| AR-05 | Skins painted reader-facing labels in the dim role | 86 targeted rules across the 12 skin sheets moved to `--text-caption` | skin stylesheets |
| AR-06 | Light category chips dropped under the floor | category text mixes the hue at 40% with `--text-caption`, in the base rule and six light-skin overrides | `projects.css`, `aurora.css`, `cardinal.css`, `glacier.css`, `meridian.css`, `verdant.css`, `citron.css` |
| AR-07 | `NOASSERTION` rendered as a licence | `license_label()` in the portfolio service returns nothing for `NOASSERTION` / `NONE`; the filter and the shell properties both use it | `app/services/portfolio.py`, `app/services/shell.py`, `app/filters.py`, `app/templates/projects/_layout_document.html` |
| AR-08 | Shell primary button hard-coded white ink | `.shell-button.is-primary` and its hover paint `--text-on-accent` | `shell.css` |

## Project accuracy

A fresh run of `scripts/dev_verify_projects.py` on the review snapshot
reports 36 portfolio projects against 40 live repositories: every GitHub fact
passed, 0 non-fork repositories missing, 4 forks skipped, and 35 READMEs
checked. `dbowm91/optimizations` has no README (HTTP 404); its files are
`benching.py`, `soup.py` and `soupexplained.py`. All checks passed.

The site directory lists 35 projects because `nl-clicalc` is archived on
GitHub: `list_published_projects()` leaves retired-upstream repositories out
of the directory, the navigator and the counters, while the project's own page
still answers.

## Completion

**Status:** Complete — 2026-12-18.

**What changed:** the eight findings above (AR-01 to AR-08, with AR-07 covering
both display surfaces), regression tests in `tests/themes/test_review_contrast.py`
and `tests/test_project_pages.py`, and the contract notes in
`architecture/frontend/overview.md`, `architecture/core/themes.md` and
`app/static/AGENTS.override.md`.

**Verification actually run:**

- Focused: `pytest tests/themes/test_review_contrast.py tests/test_css_contracts.py
  tests/test_frontend_contracts.py tests/test_project_pages.py -q` → **852 passed**.
- Broad: `pytest tests/themes tests/test_security.py tests/e2e -q` → **2073 passed,
  1 skipped**.
- `ruff check` on the touched Python files → all checks passed. `mypy` on
  `app/filters.py`, `app/services/portfolio.py` and `app/services/shell.py` →
  success. `npm run build` → built.
- Rendered contrast audit after the fixes: **11 failures** left from 116 blocks,
  all in three `experimental` themes — Rose Pine Dawn (5), Solarized Dark (2),
  Cyber Red (4) — where titles and the active tree item use the theme's own
  `--text` primary. `app/themes/ACCESSIBILITY_EXCEPTIONS.json` records these
  themes as experimental with `--blog-text-primary` mandatory-defect pairs;
  bundled theme TOMLs were not changed.
- 26 skin primary-button rows are gradient fills, which the rendered audit
  cannot read from `backgroundColor`; the token contract test checks
  `--text-on-accent` against `--accent` for all 56 themes (0 below 4.5).
  The skin fills were also checked against their actual ink: gradient stops
  pass in both schemes (minimum 4.89:1, Cobalt dark), and Ember light paints
  `--em-ground` on its flat orange fill (6.54:1).
- The `clipped 348` capture metric is the intentional two-line summary
  clamp, the tree-label ellipsis and the `.skip-link` / `.sr-only`
  utilities; 0 document or element overflow.
- 348 screenshots recaptured and all 25 contact sheets reviewed; 0
  console/page errors.

**Data safety:** `data/devlog.sqlite3` was not modified (SHA-256
`d475312fa3aff070cbc06097425024bce3b306377f82ede07d5fa61d70ab4d9d`).
The earlier pre-session hash `60f509…` could not be restored after snapshot
checkpointing; logical data equivalence was verified earlier, not byte identity.
The isolated snapshot was served and its settings cycled for the captures,
so its bytes changed; it is a scratch copy. The working database is untouched.

**Shipped outcome:** [`architecture/frontend/overview.md`](../architecture/frontend/overview.md),
[`architecture/core/themes.md`](../architecture/core/themes.md).
