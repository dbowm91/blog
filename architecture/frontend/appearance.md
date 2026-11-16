# Appearance Layer (`app/appearance/`)

Typefaces and the page backdrop. The theme system owns colour; the appearance
layer owns everything the theme does not decide.

## Why It Is Separate From The Theme

The theme registry answers "which palette?". The appearance registry answers
"which typeface?" and "which graphic sits behind the page?". They follow the
same shape so there is one mechanism to learn, not two:

| Layer | Registry | Service | Settings | Runtime |
|---|---|---|---|---|
| Theme | `app/themes/registry.py` | `app/themes/service.py` | `theme_dark_name`, `theme_light_name` | `theme_dark_vars`, `theme_light_vars` |
| Appearance | `app/appearance/fonts.py`, `app/appearance/backdrops.py` | `app/appearance/service.py` | `font_sans`, `font_mono`, `backdrop` | `--font-sans`, `--font-mono`, `--backdrop-tint`, `--backdrop-image` |

## Components

| File | Purpose |
|---|---|
| `app/appearance/model.py` | `FontFamily` and `BackdropDescriptor` records |
| `app/appearance/fonts.py` | `FontRegistry` — bundled families plus operator uploads |
| `app/appearance/backdrops.py` | `BackdropRegistry` — bundled graphics plus operator uploads |
| `app/appearance/service.py` | `AppearanceService` — resolves the choice and emits the CSS |
| `app/appearance/svg.py` | `sanitize_svg()` — makes an uploaded backdrop inert |
| `app/appearance/uploads.py` | Validates and stores uploaded fonts and backdrops |
| `app/services/appearance_settings.py` | Form parsing and key resolution for the admin form |

The service is per-process, registered as `app.extensions["appearance_service"]`
by `init_appearance_service()` in the app factory, and cached for 300 seconds
exactly like the theme service. `invalidate_settings_cache()` clears both.
The app factory also drops that cache at the start of every request, so a
font or backdrop change reaches every worker with the next request.

## The Font Catalog

Ten families ship with the site, all served from `app/static/fonts/`:

| Key | Family | Slot | Files |
|---|---|---|---|
| `inter` | Inter | sans | `inter-300…700-latin.woff2` |
| `ibm-plex-sans` | IBM Plex Sans | sans | `ibm-plex-sans-latin.woff2` (variable) |
| `space-grotesk` | Space Grotesk | sans | `space-grotesk-latin.woff2` (variable) |
| `atkinson-hyperlegible` | Atkinson Hyperlegible | sans | `atkinson-hyperlegible-400/700-latin.woff2` |
| `jetbrains-mono` | JetBrains Mono | mono | `jetbrains-mono-400/500-latin.woff2` |
| `ibm-plex-mono` | IBM Plex Mono | mono | `ibm-plex-mono-400/600-latin.woff2` |
| `fira-code` | Fira Code | mono | `fira-code-latin.woff2` (variable) |
| `cascadia-code` | Cascadia Code | mono | `cascadia-code-latin.woff2` (variable) |
| `spline-sans-mono` | Spline Sans Mono | mono | `spline-sans-mono-latin.woff2` (variable) |
| `meslo-nerd-font` | Meslo Nerd Font | mono | `meslo-nerd-font-latin.woff2` |

Nothing is fetched from a third party. The `@font-face` rules live in
`app/static/css/base.css`; the service only emits the `--font-sans` and
`--font-mono` stacks that name the chosen family.

A bundled family is preloaded, and the preload names the file the
stylesheet names: `../fonts/ibm-plex-sans-latin.woff2`, resolved against
`/static/css/base.css`. The preload used to carry a content hash instead,
which made it a different resource to the browser — the font was downloaded
once for the preload and once for the `@font-face`, under two cache keys,
and the copy the preload fetched was never the one that was painted. A
custom family is declared at runtime at the same URL its preload names.

Variable families are stored once rather than once per weight. `app/static/fonts/LICENSES.md`
records the SIL Open Font License 1.1 terms and the upstream sources.

### The Pairing

The site runs **IBM Plex Sans** with **IBM Plex Mono**. The shell's chrome
speaks in the mono and the document speaks in the sans, so the two sit side
by side on every screen, and a matched pair makes that a system rather than
an accident. IBM Plex Sans and IBM Plex Mono are one superfamily: the same
proportions, the same x-height, the same weights. A sans from one family
paired with a mono from another reads as two sites side by side — which is
exactly what the shell's panels looked like against the content column.

The mono is also the site's *role* font: the labels, keys and metadata in the
shell's chrome take `--font-mono`, and the readable text takes
`--font-caption`. That is the shell's structural voice, and it is the same
idea as the reference's own — labels are set in the mono face so they read as
labels rather than as content.

Both choices are stored in `site_settings` (`font_sans`, `font_mono`) and can
be changed from the admin panel. The choice is site-wide: the classic layout
wears the same pair as the shell.

### The Nerd Font

`meslo-nerd-font` is a real Nerd Font: the Latin range plus the Private Use
Area blocks that carry the powerline and devicons glyphs
(`U+E0A0-E0A3`, `U+E0B0-E0C8`, `U+E0CA`, `U+E0CC-E0D2`, `U+E0D4`,
`U+E0D6-E0D7`, `U+E5FA-E6BB`). Its `unicode-range` names those blocks, so a
devicon in a code block is drawn by the font rather than by the last-resort
fallback. The other families are ordinary text faces — they are shipped for
their shape, not for glyph coverage.

### A Choice That No Longer Exists

A stored custom font or backdrop whose file has been removed from storage is
reported as missing by the registries, and the service falls back to a bundled
family. Without that check the runtime would emit a stack whose first entry
never loads, and the page would silently fall back to the default face while
the settings still claimed otherwise.

### Custom Fonts

An operator can upload a `.woff2` or `.woff` file per slot. The file is
checked by magic bytes (`wOF2` / `wOFF`), capped at 5 MB, written through the
storage backend as `custom-font-<slug>-<hash>.woff2` and served from
`/static/uploads/`. Because it is a custom family, the service emits an
`@font-face` rule for it at runtime.

The stored key *is* the family key, so `SiteSettings.font_sans` holds either
`inter` or `custom-font-<slug>-<hash>.woff2`. No second column is needed.

## The Backdrop

A backdrop is a large, single-colour graphic behind the page. Eight ship with
the site in `app/static/img/backdrops/`: `grid` (blueprint grid), `neural-mesh`
(a network graph around a solid core), `circuit-bloom` (a chip die with pins
and traces), `circuit-tree` (a tree drawn with circuit traces), `nexus` (a
network hub), `hex-core` (a hexagon in corner brackets), `quantum-orb` (a
solid sphere with orbit rings), `lattice` (a diamond mesh) and `signal` (an
equaliser waveform).

The blueprint grid is the default: `DEFAULT_BACKDROP` in
`app/appearance/service.py` names it, `SiteSettings.backdrop` defaults to it,
and the migration `default_blueprint_grid_backdrop` moves a stored value from
one of the retired keys onto it.

The graphic supplies only a shape. The colour comes from the theme at runtime:

```
body::before   fixed layer, the page gradient
body::after    fixed layer, the backdrop shape, masked by --backdrop-image
```

`mask-image` means the SVG's own fill is irrelevant — only its alpha is used.
That is what lets an operator upload an SVG of any colour and have it still
match the theme. The service derives the tint from the theme's `bg` and
`accent` for each scheme, so the backdrop is a shade off the background rather
than a fixed colour.

The page background is therefore three layers: the theme's `bg` on the canvas,
a subtle gradient mixed from `bg` and `bg-surface`, and the backdrop shape on
top of it.

A backdrop is drawn with `mask-size: cover`, so the shape has to survive being
cropped. The bundled graphics keep their forms inside the central 1600×1000
viewBox and away from the edges.

The tint is deliberately faint — the accent mixed into the background at a low
alpha — so a graphic drawn with hairline strokes disappears. A bundled
backdrop therefore uses heavy strokes and large filled forms: it has to read
as a shape at the tint the theme produces, not only when the SVG is opened on
its own.

### Custom Backdrops

An uploaded SVG is sanitised by `sanitize_svg()` before it is stored. The
sanitiser parses the document and removes scripting elements, event handler
attributes, `javascript:` links, external references, embedded styles and
doctype declarations. The stored file is the sanitised one, so serving it
cannot execute anything.

The file is capped at 1 MB and must be a `.svg`.

## The Cut Corner

The corners are cut, not moulded. The site holds the reference's scale, and
nothing is allowed above it:

| Token | Value | For |
|---|---|---|
| `--radius-sm` | `3px` | small marks: chips, tags, inline code |
| `--radius` | `4px` | panels, cards, inputs — the base radius |
| `--radius-lg` | `6px` | the larger panels: the command palette, the contact form |

`base.css` declares the three. `critical.css` mirrors `--radius`, because it
paints the first frame and a panel that changes its corner after the first
paint is a panel that jumps.

The scale is held by a contract (`TestTheCutCorners`): no stylesheet may
declare a `border-radius` above `6px`. A circle — `50%` — is a circle rather
than a softened corner, and is exempt.

## Nothing Is Marked By A Coloured Edge

No element on this site is marked by a coloured border down one side. The
rule applies to borders and to pseudo-elements alike: a spine drawn with
`::before` is a left border all the same.

A left border that is the only thing carrying a colour is the way a callout
says "look at me", and a page that says it everywhere says it nowhere. It is
also the shape a template says it in, and a template that says it on the
TL;DR, on the blockquote, on the admin logo and on every card has stopped
saying anything at all.

The neutral seam down a panel's edge is not a mark — it is a seam.
`1px solid var(--border)` and `1px solid var(--glass-edge)` are the only
left edges the site has.

Where a card has to show which group it belongs to, the mark goes **beside**
the thing it belongs to: a small dot next to the code chip on a featured
card, a dot next to the label on an admin stat card. The mark is then
attached to the thing it describes, rather than to the edge of the container
it happens to sit in.

`TestTheLeftEdge` enforces all of this.

## A Thumb Is Not a Mouse

The chrome is a desktop's idea of a window: small type, tight controls. A
mouse does not care how small a thing is; a finger lands on a target rather
than on a pixel. Below 900px the shell's chrome is drawn for the second
case:

- the topbar's icon buttons grow from 26px to 32px, and the Atom mark in the
  status bar stops being a 12px speck;
- the smallest type in the chrome — the filter chips, the toolbar's button —
  grows past 11px, and the portfolio's repository line and the contact form's
  labels are raised to a size that can be read on a screen held at arm's
  length;
- the addresses on the contact page, the way back from a post and the
  breadcrumb links all get a target a finger can find.

The house measures a target at 44px, and `base.css` already holds `.btn` and
`.theme-toggle` to it. None of the shell chrome had been held to it before,
because a mouse never asks.

Two further rules belong to the thumb rather than to the picture:

- **A text field is 16px.** A phone zooms the page the moment a field
  smaller than 16px is focused. The subscribe form already kept this; the
  contact form and the newsletter in the status bar did not.
- **The heading anchor is drawn on hover, and a phone has no hover.** The `#`
  that copies a section's link would otherwise be an invisible target in the
  middle of a paragraph, so on a phone it carries a permanent, faint mark.

The shell is sized in `dvh` — the height actually on screen — rather than
`vh`, which counts the space the browser's own bars take. The shell does not
scroll as a page, so a status bar pushed below the fold could never be
brought back.

`TestTheThumb` holds all of this.

## Panels Are Translucent

Card and panel surfaces use:

```css
background: var(--bg-surface);
background: color-mix(in srgb, var(--bg-surface) 94%, transparent);
```

The first declaration is the fallback for engines without `color-mix()`, the
second is what modern engines use. Only surfaces that hold content are
translucent: cards, admin panels, sidebars and the footer. Form inputs, code
blocks and dropdowns stay opaque because they carry text.

## Admin Surface

`/admin/settings` has a **Typography & Background** section that posts to
`admin.settings_appearance` (`POST /admin/settings/appearance`). The form is
multipart so it can carry an upload. Choosing `Custom` reveals the file input;
the rest of the form is unchanged.

A **Preview** block under the three choices renders a sample of the selected
sans and monospace faces and follows the selects as they change, so the
operator can see the difference before saving. The specimen applies the family
name from `font_family_map`, which the route builds from the registry, so it
always names the same family the runtime will use.

`app/services/appearance_settings.py` owns the parsing and the resolution, so
the route never interprets a raw form value on its own.

## See Also
- [Static Assets](static-assets.md) - Fonts, backdrops and the CSS cascade
- [Theme System](../core/themes.md) - The theme system that owns colour
