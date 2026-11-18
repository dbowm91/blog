# Pixel Skin Phase 01 — The Pixel Skin

> **Plan status: SHIPPED — 2026-11-16.** The outcome is documented in
> [`architecture/frontend/overview.md`](../architecture/frontend/overview.md#the-pixel-skin)
> and [`architecture/frontend/static-assets.md`](../architecture/frontend/static-assets.md).
> The reasoning, the acceptance criteria and the verification evidence stay in
> this file.

**Roadmap:** none — this is the first plan in the pixel series
**Date:** 2026-11-16
**Status:** Shipped — 2026-11-16
**Severity:** Medium — a visual change to the shell, opt-in, with the current
look untouched by default

## Objective

Give the site a second skin, in the vocabulary of pixel art, without touching
the look it wears today.

Pixel art is not a colour scheme. It is a set of decisions about *edges*:
that a corner is cut rather than rounded, that a shadow is a hard block
rather than a blur, that a fade moves in steps rather than in a ramp, that a
picture is drawn on a grid of whole pixels rather than described by a curve.
The site already has a palette system, a backdrop system and a font system,
and none of the three can express those decisions: a theme changes what
colour the chrome is, not what shape it has.

So the pixel look needs its own layer — a **skin** — that takes the shell's
existing tokens and re-draws the chrome with them.

## Findings

### PX-1 — The site has no pixel vocabulary at all (medium)

Every edge on the public site is soft:

| Element | Today | A pixel look wants |
|---|---|---|
| Panel corner | `border-radius: 4px` / `6px` / `3px` | `0` — a cut corner, stepped |
| Panel edge | `1px` hairline, `9%` white | `2px` hard line, full strength |
| Panel depth | `backdrop-filter: blur(18px) saturate(140%)` | no blur at all |
| Panel ground | 58% of the surface, translucent | opaque |
| Shadow | `0 1px 3px var(--shadow-color)` | `2px 2px 0` — a block, not a haze |
| Icon | 24-unit stroked path, 1.9 wide | a 16×16 sprite on the pixel grid |
| Hover | `transition: background 0.13s ease` | `steps(3, end)` — the state snaps |
| Arrival | `fadeInUp` — 0.5 s, eased, a 20px lift | a stepped fade, no lift |

Nothing in the stylesheets can produce a hard edge: every radius token
(`--radius`, `--radius-lg`, `--radius-sm`) is non-zero, the glass tokens are
built from `color-mix(… transparent)`, and the only easing used anywhere is
`ease` / `ease-out`.

### PX-2 — The build already carries three of the four levers (info)

The work is smaller than it looks, because three of the four levers exist:

1. **Palettes** — `app/themes/bundled/*.toml`, 52 Halloy-format themes, parsed
   by `app/themes/halloy.py` and emitted as `--blog-*` tokens.
2. **Backdrops** — `app/static/img/backdrops/*.svg` plus
   `app/appearance/backdrops.py::BUNDLED_BACKDROPS`; the graphic is a mask
   and the colour comes from the theme.
3. **Fonts** — `app/static/fonts/*.woff2`, all OFL, latin-subset, self-hosted,
   declared in `base.css` and registered in `app/appearance/fonts.py`.

The fourth lever — the shape of the chrome — does not exist. That is the
skin.

### PX-3 — A pixel look cannot be a theme (high)

A theme is a palette. It cannot turn a 4px radius into a 0px one, cannot
remove a blur filter, cannot swap a stroked icon for a sprite, and cannot
change an easing function. Adding a "pixel" theme to the catalogue would
produce a cyan-and-magenta site that is still soft: a rounded, blurred,
smoothly animated site in pixel colours. That is a colour scheme wearing a
costume.

The shape has to be its own layer, and it has to be switchable, because the
glass look is the look the site has been built towards over several rounds
and it must remain the default.

### PX-4 — A skin that is not in force at the first paint is a flash (high)

Every public stylesheet except `critical.css` is loaded deferred
(`media="print" onload="this.media='all'"`). A skin in a deferred sheet is
therefore not in force when the page paints: the reader sees the glass
chrome, and then the chrome changes under them. This is the same failure the
arrival had, and the reason the arrival now lives in `critical.css`.

The skin's sheet must therefore be **render-blocking** (`media="screen"`) and
must be **last in the document**, because a stylesheet's place in the
cascade is its place in the document, not the order it happens to arrive in.
`pixel.css` therefore sits after `shell.css` in `base.html`, and every rule
in it is scoped `.public-shell.pixel-skin …` so that it out-ranks the shell's
own rules on specificity rather than on order alone.

### PX-5 — The classic layout must not be touched (constraint)

The classic layout (navbar, content column, footer) is the blog's own
chrome and it is out of scope for this plan. The skin is a **shell skin**:
it dresses the shell and nothing else. The shell's layout is the one the
site runs in; the classic layout keeps the look it has.

Two consequences follow, and both are deliberate:

- The skin's scope selector is `.public-shell.pixel-skin`, never a bare
  `.pixel-skin`. A rule that could reach the classic layout would be a rule
  that could break it.
- The skin does not restyle `.prose`. The prose typography is owned by
  `base.css` alone (`tests/test_css_contracts.py::TestProseOwnership`), and
  a body text set in an 8-pixel bitmap font is unreadable besides. The
  skin dresses the chrome; the writing stays readable.

### PX-6 — The icons are the one thing that has to be *drawn* (info)

Every other decision in this plan is a token override or a rule. The icons
are new art: 13 glyphs, each drawn by hand on a 16×16 grid, on integer
coordinates, with `shape-rendering="crispEdges"`.

They are delivered as an inline `<symbol>` sprite in a partial, not as a
sprite file: the shell's tree draws 41 of them on one page, and an inline
sprite costs one definition and no second request.

## The decision

### Scope

Three scopes were considered.

| Scope | What it is | Verdict |
|---|---|---|
| **Pixel accents** | Pixel icons, a dithered backdrop and a pixel display font; the glass panels and the smooth motion stay | **Rejected** — it decorates a soft site rather than making a hard one, and it is the least interesting of the three |
| **Pixel skin, opt-in** | A second skin for the shell: hard edges, opaque panes, block shadows, stepped motion, sprite icons. The glass look stays the default | **Chosen** |
| **Pixel everywhere, by default** | The pixel look becomes the site's appearance, across both layouts | **Rejected** — it replaces several rounds of work on the reference-derived look, and the classic layout would have to be redrawn too |

**Confirmed by the site owner, 2026-11-18:** the pixel look stays a separate
style of its own, and glass remains the default. The decision above was
recorded as a recommendation before the round closed; this is the answer.

### Why a skin and not a theme

A theme answers "what colour is the chrome". A skin answers "what shape is
the chrome". The site already has an excellent answer to the first question
— 52 palettes, a light and a dark half, a live preview in the admin — and
adding a fifty-third palette that pretends to be pixel art would weaken it.

The skin is chosen in the same place the layout is chosen, because it is the
same kind of decision: *which chrome does this site wear*.

### The switch

`SiteSettings.site_skin` — a column, not a boolean, for the same reason
`site_layout` is a column: a third skin can be added without another
migration.

| Value | Meaning |
|---|---|
| `glass` | The current look. The default. |
| `pixel` | The shell wears the pixel skin. |

`site_skin` is a **shell** skin: it dresses the shell, so it only has an
effect while `site_layout` is `shell`. In the classic layout the site wears
its own chrome and the setting is inert. The admin control says so.

## Fix specification

### 1. The switch — `SiteSettings.site_skin`

Exactly the shape of `site_layout`:

- `app/models.py` — `site_skin = db.Column(db.String(16), default="glass", nullable=False)`
- `migrations/versions/add_site_skin_to_sitesettings.py` — one column, server
  default `glass`, `down_revision = "add_contact_messages"` (the single head)
- `app/services/site_settings.py` — `SITE_SKINS = ("glass", "pixel")`,
  `DEFAULT_SITE_SKIN = "glass"`, a payload field, and validation that
  rejects anything else with the same message shape the layout uses
- `app/routes/admin/settings.py` — read and write the field
- `app/context_processors.py` — expose `site_skin` with a `"glass"` default
- `app/templates/admin/settings.html` — a `<select>` beside "Site Layout"

### 2. The skin sheet — `app/static/css/pixel.css`

A new sheet, loaded only when the skin is on, and loaded **render-blocking**:

```html
<link rel="stylesheet" href="{{ vite_asset('css/pixel.css') }}" media="screen">
```

It is last in the document, so it wins the cascade against `shell.css` at
equal specificity; and it is scoped `.public-shell.pixel-skin …`, so it wins
on specificity as well. Both, deliberately: the cascade should not depend on
a sheet's position to be correct.

### 3. The ground

The glass tokens are replaced by opaque ones, and the two radial washes are
replaced by a dither:

```css
.public-shell.pixel-skin {
    --glass-fill: 100%;
    --glass-surface: var(--bg-surface);
    --glass-blur: none;
    --glass-edge: var(--border);
    --glass-lip: transparent;
    --glass-tile: var(--bg-elevated);
    --radius: 0px;
    --radius-lg: 0px;
    --radius-sm: 0px;
    --glow-cool: transparent;
    --glow-warm: transparent;
    --pixel-dither: repeating-conic-gradient(
        color-mix(in srgb, var(--text) 5%, transparent) 0% 25%,
        transparent 0% 50%
    ) 0 0 / 4px 4px;
}
```

The dither is a checkerboard of the text colour at 5%. It is the pixel
equivalent of a gradient: a way of saying "there is a pattern here" without
smoothing.

### 4. The edges

- Panel separators become `2px solid var(--border)`.
- Every radius in the chrome becomes `0`.
- The tree's spine (`.shell-tree-children`'s `border-left`) becomes `2px`, and
  because a 2px line is not centred on the odd offsets it used, it is
  re-aligned to the pixel grid.

### 5. The depth

The shadow tokens become blocks:

```css
--pixel-shadow: 2px 2px 0 var(--shadow-color);
```

The active tree item, the buttons and the shortlist cards wear it. Nothing
is blurred, because a blur is the one thing a pixel screen cannot do.

### 6. The type

Two new faces, both SIL OFL, both latin-subset, both self-hosted beside the
fonts already in `app/static/fonts/`:

| Face | Size | Role |
|---|---|---|
| **Pixelify Sans** (variable, 400–700) | 12 KB | The display face: brand, headings, section titles, buttons |
| **Silkscreen** (400, 700) | 3.5 KB + 3.2 KB | The bitmap face: the shell's small chrome labels, at its own 16px grid |

They are declared in `pixel.css`, not in `base.css`: a reader who does not
wear the skin never fetches them. They are *not* added to the font
registry, because they are not an operator choice — they are part of the
skin, and offering them as a general font would let a reader set a bitmap
face as their body text.

The prose keeps its own face. A blog whose body is an 8-pixel bitmap is a
screenshot of a blog.

### 7. The icons

Thirteen glyphs on a 16×16 grid, drawn as inline `<symbol>`s in
`app/templates/shell/_pixel_icons.html`:

`home`, `posts`, `repo`, `user`, `mail`, `folder`, `compass`, `search`,
`menu`, `panel-left`, `panel-right`, `chevron`, `external`.

Two are **not** redrawn: the GitHub mark and the RSS mark are brand marks,
and a brand mark is not the site's to redraw. The GitHub glyph keeps its
stroked path; the RSS glyph keeps its own.

Every symbol is drawn with integer coordinates and `shape-rendering:
crispEdges`, so a glyph is a grid of squares and not a picture of one.

The sprite is included only when the skin is on, and the templates that draw
the icons branch on the skin:

```jinja
{% if site_skin == 'pixel' and is_shell_layout %}
    <svg class="px-icon" width="16" height="16" aria-hidden="true"><use href="#px-home"/></svg>
{% else %}
    …the existing stroked svg…
{% endif %}
```

### 8. The motion

A pixel screen changes state in frames, not in ramps.

- The arrival becomes a **stepped fade with no lift**:
  `animation-name: pixel-in; animation-duration: 0.36s; animation-timing-function: steps(4, end)`.
  The lift goes, because a sliding element is a smooth element.
- Every transition in the chrome becomes `steps(3, end)`.
- The tree's stagger is **kept**: the delays are set with `animation-delay`
  longhands in `shell.css`, and the skin overrides the name, the duration and
  the timing function, so the order the entries arrive in is unchanged.
- `prefers-reduced-motion: reduce` still wins: `critical.css` overrides
  `.animate-in` with `animation: none !important`, and `!important` outranks
  the skin.

The skin's arrival lives in `pixel.css`, which is render-blocking, so it is
in force before the first paint — the same rule the arrival itself obeys.

### 9. The palettes

Two new bundled themes, authored for DevLog and attributed as such in
`catalog_manifest.json`, in the same way "Engineering Shell" is:

| Theme | Half | Ground | Accent |
|---|---|---|---|
| **Pixel Noir** | dark | `#0f0f1a` ink | `#5ce1e6` cyan |
| **Pixel Paper** | light | `#f4f1e8` warm paper | `#0a7c85` deep teal |

Both are written in the Halloy TOML format, are copied into `blog/themes/`
byte-for-byte, and carry a limited palette — four greens of ink, a cyan, a
magenta, an amber — rather than a full spectrum.

### 10. The backdrop

A new bundled backdrop, `pixel-dither.svg`, registered in
`BUNDLED_BACKDROPS`. The classic layout's blueprint grid is the site's only
remaining soft-edged graphic; the dither is its replacement, and the mask
mechanism means it takes the theme's colour for free.

## New assets

| File | What it is |
|---|---|
| `app/static/fonts/pixelify-sans-latin.woff2` | The display face (12 KB, OFL, variable) |
| `app/static/fonts/silkscreen-400-latin.woff2` | The bitmap face, regular (3.5 KB, OFL) |
| `app/static/fonts/silkscreen-700-latin.woff2` | The bitmap face, bold (3.2 KB, OFL) |
| `app/static/img/backdrops/pixel-dither.svg` | The dithered backdrop |
| `app/static/img/pixel/favicon.svg` | A 16×16 pixel mark |
| `app/templates/shell/_pixel_icons.html` | The inline icon sprite |
| `app/themes/bundled/Pixel Noir.toml` + `blog/themes/Pixel Noir.toml` | The dark palette |
| `app/themes/bundled/Pixel Paper.toml` + `blog/themes/Pixel Paper.toml` | The light palette |
| `app/static/css/pixel.css` | The skin sheet |

## Tests

New contracts, each of which fails when its rule is broken:

| Contract | File | Asserts |
|---|---|---|
| The skin is a choice | `tests/test_project_pages.py` | `site_skin` round-trips through the settings form and rejects an unknown value |
| The default is the current look | `tests/test_frontend_contracts.py` | With no setting, the body carries no `pixel-skin` class and `pixel.css` is not requested |
| The skin's sheet is render-blocking | `tests/test_css_contracts.py` | Every sheet that declares a skin arrival is loaded with `media="screen"` |
| The skin is scoped to the shell | `tests/test_css_contracts.py` | Every rule in `pixel.css` is scoped under `.public-shell.pixel-skin` |
| The skin speaks in tokens | `tests/test_css_contracts.py` | `pixel.css` contains no raw colour literal |
| The sprite is drawn on the grid | `tests/test_frontend_contracts.py` | Every symbol's coordinates are integers and the sprite declares `crispEdges` |
| The classic layout is untouched | `tests/test_frontend_contracts.py` | With `site_layout=classic`, the rendered page contains no `pixel.css` and no `pixel-skin` class |

The existing contracts must still hold: the arrival is declared once, in
`critical.css`; `.prose` typography has one owner; no `var(--x)` is
unresolved; exactly one stylesheet owns `.nav-links` per breakpoint; the
runtime emits no dead token.

## Expected files

**New**
`app/static/css/pixel.css`, `app/static/fonts/pixelify-sans-latin.woff2`,
`app/static/fonts/silkscreen-400-latin.woff2`,
`app/static/fonts/silkscreen-700-latin.woff2`,
`app/static/img/backdrops/pixel-dither.svg`, `app/static/img/pixel/favicon.svg`,
`app/templates/shell/_pixel_icons.html`,
`app/themes/bundled/Pixel Noir.toml`, `app/themes/bundled/Pixel Paper.toml`,
`themes/Pixel Noir.toml`, `themes/Pixel Paper.toml`,
`migrations/versions/add_site_skin_to_sitesettings.py`

**Changed**
`app/models.py`, `app/services/site_settings.py`, `app/routes/admin/settings.py`,
`app/context_processors.py`, `app/templates/base.html`,
`app/templates/admin/settings.html`, `app/templates/shell/_tree_nav.html`,
`app/templates/shell/_statusbar.html`, `app/appearance/backdrops.py`,
`app/themes/bundled/catalog_manifest.json`, `app/themes/bundled/ATTRIBUTION.md`,
`app/static/fonts/LICENSES.md`,
`tests/test_css_contracts.py`, `tests/test_frontend_contracts.py`,
`tests/test_project_pages.py`, `tests/test_appearance.py`

**Docs**
`CHANGELOG.md`, `AGENTS.md`, `app/static/AGENTS.override.md`,
`architecture/frontend/overview.md`, `architecture/frontend/static-assets.md`,
`docs/internals/agent-maintainer-notes.md`, `plans/AGENTS.override.md`

## Acceptance criteria

1. With `site_skin = 'glass'` — the default — the rendered shell is
   **pixel-identical** to the shell before this round. Twenty screenshots,
   dark and light, at three widths, diff to zero changed pixels.
2. With `site_skin = 'pixel'`, the shell has no rounded corner, no blurred
   pane, no soft shadow and no smooth transition; every icon is drawn on the
   pixel grid.
3. The pixel skin's sheet is in force at the first paint: no frame shows the
   glass chrome.
4. `prefers-reduced-motion: reduce` disables every motion the skin adds.
5. The classic layout renders exactly as it did before this round, with the
   skin on and with it off.
6. The whole suite passes; the four pre-existing configuration failures are
   unchanged.

## Dependencies

- Nothing outside this repository. The two faces are SIL OFL and are fetched
  once, at authoring time, and bundled.
- The migration sits on the single Alembic head (`add_contact_messages`).

## Completion

**Status:** Shipped 2026-11-16.

### What was built

| Piece | Where |
|---|---|
| The switch | `SiteSettings.site_skin`, migration `add_site_skin_to_sitesettings`, the service, the admin route, the admin select, the context processor |
| The sheet | `app/static/css/pixel.css` — render-blocking, last in the document, every rule scoped under `.public-shell.pixel-skin` |
| The glyphs | `app/templates/shell/_pixel_icons.html` — thirteen symbols on a sixteen-by-sixteen grid |
| The faces | `pixelify-sans-latin.woff2`, `silkscreen-400-latin.woff2`, `silkscreen-700-latin.woff2` |
| The palettes | `Pixel Noir`, `Pixel Paper` — in `themes/` and `app/themes/bundled/`, in the catalogue manifest |
| The backdrop | `pixel-dither.svg`, registered in `BUNDLED_BACKDROPS` |
| The mark | `app/static/img/pixel/favicon.svg` |

### What the acceptance criteria measured

**1. The default is the chrome the site has always worn.** Twenty
screenshots — five pages, dark and light, at 1440, 768 and 390 — were
pixel-diffed against the previous round's baseline. **0 changed pixels
across all twenty.**

**2. The skin has no soft edges.** A computed-style audit of every element
in the shell, on all five public pages, counted the elements with a
non-zero radius, a blur, a soft shadow or an eased transition. The first
run found twenty-five radii, one blur, two soft shadows and ten eased
transitions — the radii the stylesheets declare with a literal `4px` and
`50%` are not reachable through the radius tokens. After the blanket
rules: **0, 0, 0 and 0 on every page.**

**3. The skin is in force at the first paint.** The first contentful paint
was measured against the moment the sheet finished loading, with the
sheet's response delayed by half a second. With `media="screen"` the
paint came **39 ms after** the sheet arrived. With the sheet deferred —
the same page with `media="print"`, the contract broken — the paint came
**457 ms before** it arrived, and the reader would have been shown the
glass chrome. The contract can fail, and this is what it fails like.

**4. Reduced motion is honoured.** Under
`prefers-reduced-motion: reduce`, **0 elements are animating** in the
shell.

**5. The classic layout is untouched.** With `site_layout = 'classic'` and
the skin on, the rendered page carries no `pixel-skin` class, links no
`pixel.css`, and renders the ordinary chrome.

**6. The suite.** `ruff check` and `ruff format --check` clean. The full
suite, the e2e suite, the five dev checks, the theme and appearance
suites — all green, with the four pre-existing configuration failures
unchanged.

### What the round changed about the plan

The plan proposed the bitmap face at the shell's existing label size
(about ten and a half pixels). Rendered, it was soft: a bitmap face is
drawn on a grid, and at a size that is not a whole multiple of its grid
the stems land between the pixels — the one thing a pixel screen cannot
be. The face is now set at its own sixteen-pixel step, and the bar's
labels go back to the site's mono face below 900 pixels, where the
sixteen-pixel face is wider than the room the bar has.

The plan also proposed the display face on `.shell-properties-title`.
Rendered, the paragraph that describes the page inherited it, because a
face set on a wrapper reaches everything inside the wrapper. The face is
set on the heading itself now.

