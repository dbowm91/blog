# Frontend Agent Override

Specialized handling for JavaScript, CSS, and Vite build system.

## Directory Structure

```
app/static/
├── js/
│   ├── main.js           # Route-based dynamic imports loader
│   ├── prism.js          # Second Vite entry: Prism core + 18 grammars
│   ├── lib/              # Third-party JS libraries (marked.js for markdown preview)
│   ├── shared/           # Shared JS modules (utils, dark-mode, modal, mobile-menu, toast, etc.)
│   ├── public/           # Public-facing JS modules (share, lightbox, toc, search, etc.)
│   └── admin/            # Admin JS modules (editor, editor-history, markdown-toolbar, bulk, shortcuts)
├── css/
│   ├── critical.css       # Above-the-fold CSS for fast initial paint
│   ├── base.css          # CSS variables, reset, typography
│   ├── layout.css        # Grid layout, navbar, sidebar, footer
│   ├── forms.css         # Form elements, buttons, validation
│   ├── admin.css         # Admin-specific styles
│   ├── public.css        # Public-facing page styles
│   ├── utilities.css     # Helper classes
│   └── prism.css         # Prism token colours, mapped onto the theme tokens
├── fonts/                # Self-hosted fonts (Inter, IBM Plex Sans, Space Grotesk,
│                         # Atkinson Hyperlegible, JetBrains Mono, IBM Plex Mono,
│                         # Fira Code, Cascadia Code, Spline Sans Mono, Meslo Nerd Font)
├── img/                  # Static images
└── dist/                 # Vite build output
```

## Vite Build System

```bash
# Install dependencies
npm install --registry https://registry.npmjs.org/

# Development with HMR
npm run dev

# Build for production (with content hashing)
npm run build
```

Configuration: `vite.config.js`.

## Content Hashing

- Vite generates content-hashed filenames (e.g., `main-BVtPp-ke.js`)
- Manifest file generated at `app/static/dist/.vite/manifest.json`
- Flask helper `vite_asset()` in `app/vite.py`:
  - JS files: Looks up hashed filename from manifest
  - CSS/other: Appends MD5 content hash as query string (e.g., `base.css?v=3544ab62`)
- Templates use `{{ vite_asset('path/to/file') }}` instead of `{{ url_for('static', ...) }}`
- Enables aggressive caching with `Cache-Control: max-age=31536000, immutable`

## JS Module Initialization (CRITICAL)

All JavaScript modules must export a default function for initialization. When adding new modules to `shared/` or `public/`, you **must** add `export default initXxx;` where `initXxx` is the initialization function. The main.js loader calls `module.default()` to invoke the exported function. Modules without this export will not be called on page load.

**Dynamic Imports**: Vite requires static analysis for bundling. ALWAYS use `import.meta.glob(['./path/*.js'])` for dynamic route-based module loading in `main.js`. Never use variable-based `import(path)`.

## Route-Based Code Splitting

`app/static/js/main.js` uses route-based dynamic imports. Admin pages get utils, modal, shortcuts, bulk. Public pages get utils, dark-mode, mobile-menu, lazy-load, share, lightbox, toc.

## Mobile Menu Toggle

The mobile hamburger menu button is **created dynamically in JavaScript** (`shared/mobile-menu.jsx`), not in HTML templates.

The scrim that dims the page behind an open menu is a **body-level element**
created by the same module (`.mobile-menu-backdrop`), not a pseudo-element of
`.nav-links`. The menu panel sits inside the navbar's stacking context, so a
scrim declared on the panel would paint over the menu links, and a tap on it
would count as a click inside the menu, leaving the menu impossible to dismiss
by tapping away from it. The backdrop sits at z-index 99, under the navbar's
100, so it dims the page but leaves the panel and the toggle clickable.

## Admin Page Detection in JS

Use `document.body.classList.contains('admin-body')` to scope admin-only JS handlers.

## Lazy Image Progressive Enhancement

Images use `opacity: 0` by default and JS adds `.loaded` class. Pattern: add `document.documentElement.classList.add('js')` first, prefix CSS rules with `.js`.

See [Lazy Image Loading](#lazy-image-loading) under Cross-Layer Contracts for the
restoration-path rule that makes this safe.

## Responsive Images

Post images support responsive srcset via the `post_image_srcset` filter. Variants are generated at 400w, 800w, and 1200w widths on upload. Templates use `srcset` with `sizes` attribute.

The filter returns `None` when no variants exist, so the `srcset` attribute must be
guarded — see [Image URLs](#image-urls).

## GPU Acceleration for Blur Effects

For `backdrop-filter: blur()`, use `will-change: backdrop-filter` in CSS:
```css
.navbar, .nav-links, .modal-overlay {
    will-change: backdrop-filter;
}
```

## CSS Architecture

- Dark mode is default; light theme toggled via `data-color-scheme` attribute (migrated from `data-theme` in Phase 08)
- Self-hosted fonts (Inter, IBM Plex Sans, Space Grotesk, Atkinson Hyperlegible, JetBrains Mono, IBM Plex Mono, Fira Code, Cascadia Code, Spline Sans Mono, Meslo Nerd Font) via `@font-face`
- No external font CDNs
- The page background is three layers: the theme `bg` on the canvas, a gradient mixed from `bg` and `bg-surface` (`body::before`, using the `--ground` token), and the backdrop shape (`body::after`, masked by `--backdrop-image`)
- Panels are translucent via `color-mix(in srgb, var(--bg-surface) 94%, transparent)` with a plain `var(--bg-surface)` fallback first
- The Markdown prose rules live in `base.css`, not `public.css`: the admin shell does not load `public.css`, and the admin live preview renders `.prose` content
- The **toast** rules live in `base.css`, not `admin.css`: `app/static/js/shared/toast.js` builds a toast on every page, and the public pages do not load `admin.css`
- The **glass** tokens (`--glass-fill`, `--glass-surface`, `--glass-blur`, `--glass-edge`, `--glass-lip`, `--glass-tile`) live in `base.css` and are mirrored in `critical.css`, which paints the shell's chrome first. A pane of glass names no colour of its own — it takes the tokens, so it follows the theme and the colour scheme
- The shell's **status bar is a row of the frame**, not a fixed overlay, and `critical.css` copies the rule — it out-ranks `shell.css` on specificity
- The shell's **readable text takes the caption role** (`--text-caption`). The dim role does not clear the AA floor against a pane of glass. Icons keep the dim role
- The shell's **primary button takes the derived ink** (`--text-on-accent`, `.shell-button.is-primary`); a literal white fell below the floor on 42 of the 56 themes. The **filter chips never shrink** (`flex: 0 0 auto`) — the strip scrolls. The **light category chip** mixes its hue at 40% with `--text-caption`

## Syntax Highlighting

There is no syntax theme setting. `SiteSettings.syntax_theme` was retired and
the six vendored Prism palettes are gone; `prism.css` maps every Prism token
onto a theme token, so the syntax colours follow the selected theme.

Prism itself is an npm devDependency (`prismjs` 1.30.0), not a vendored file.
`app/static/js/prism.js` is a second Vite entry that imports the core, imports
18 grammars and calls `highlightCodeBlocks(Prism)`, so a syntax error in the
bundle fails `npm run build` rather than reaching the browser. `main.js`
injects that one module script only when the page contains
`pre[class*="language-"]`.

## Assets Policy

- **No external assets**—all fonts are self-hosted in `app/static/fonts/`
- **Prism.js** ships from the npm package and is bundled by Vite — no CDN
- Do not add external CDN links (Google Fonts, CDNs, etc.)

## Cross-Layer Contracts

These are the seams where a template, a stylesheet, a module, and the server each make
an assumption about the other. Every one of them has caused a defect before, so each
now has a single owner and a named rule. Do not reintroduce a second producer for any
of these values.

### Image URLs

`post_image_url` returns a **URL**, not a filename: `/static/uploads/<file>` for the
local backend and an absolute `https://…` URL for S3. Templates must use the filter
output directly.

```jinja
{# correct #}
<img src="{{ img }}"{% if srcset %} srcset="{{ srcset }}" sizes="…"{% endif %}>

{# wrong — produces /static/uploads//static/uploads/<file> #}
<img src="{{ url_for('static', filename='uploads/' + img) }}">
```

`app/templates/admin/media.html` is the one exception: it renders `f.name` from
`storage.list_files()`, which **is** a bare filename.

`post_image_srcset` returns `None` when no responsive variants exist. Jinja renders
`None` as the literal string `"None"`, and a `srcset` candidate list overrides `src`
entirely — so the attribute must be guarded, never emitted unguarded.

### Inline Media and Attachments

The server catalog/API owns media categories and the media `mime_type` field used by inline video markup. The admin media page and editor pickers must not infer file type from browser MIME values or filenames. Inline media uses storage URLs only for validated images/video; arbitrary files and any file selected from the Attachment picker use `public.download_media` so they are served as forced downloads. Keep the separate controls' output semantics explicit: image → Markdown image, video → controlled `<video>` markup using an allowlisted server `mime_type`, attachment → Markdown download link.

### Lazy Image Loading

`.js img[loading="lazy"] { opacity: 0 }` is only safe because a restoration path is
guaranteed. `shared/lazy-load.js` attaches the `load` **and** `error` handlers
*before* the native-support early return, so the `.loaded` class is applied on every
browser. The `error` listener is required: a broken image must not stay invisible.
Any new rule that hides an element must have a matching restoration selector.

### Lightbox Visibility

`hidden` is the source of truth for the dialog's visibility; `open` is the animation
state. `.lightbox.hidden { display: none !important }` and `.lightbox:not(.hidden)
{ display: flex }` therefore need no JavaScript to open the dialog — the JS only
removes and re-adds `hidden`. Restore `document.body.style.overflow` to the value it
had before opening, not to `''`.

### CSRF Header Name

The header name is defined **once**, in `app/csrf.py` as `CSRF_HEADER_NAME`
(`X-CSRF-Token`). It is published to the browser as `data-csrf-header` on the root
element and read by `csrfHeaders()` in `shared/utils.js`. No template or module may
hard-code the name — HTTP header names are case-insensitive but not hyphen-
insensitive, so `X-CSRFToken` does not match `X-CSRF-Token`.

### Route → Module Mapping

`getModulesForPath()` in `main.js` matches on a **path-segment boundary**
(`path === route || path.startsWith(route + '/')`), preferring the longest match,
with `/admin/` as the catch-all. Plain `startsWith` is not sufficient: `/admin/new`
is a literal prefix of `/admin/newsletter/preview`.

### Heading IDs

Exactly one module produces heading IDs: `shared/heading-slug.js`. `public/toc.js`
and `public/anchor-links.js` both import it. Do not add a second slugger.

### Heading Anchors

`public/anchor-links.js` appends the anchor to the heading itself — the heading
is its containing block, so the `#` sits in the left gutter and is revealed on
hover or focus. It must not be wrapped in a span: the wrapper made the anchor a
sibling of the wrapper rather than a descendant, the positioning rule stopped
matching, and the `#` was painted inline at the end of every title.

The anchor is transparent until the heading is hovered or the anchor is
focused, on every breakpoint.

### Markdown Prose

The `.prose` typography is owned by `base.css`. The admin live preview renders
`.prose` content and the admin shell does not load `public.css`, so prose rules
in `public.css` are missing in the preview. `tests/test_css_contracts.py`
enforces that `base.css` owns them and `public.css` does not.

The media rules follow the same rule: `.prose video` and `.prose iframe` live in
`base.css`, so an uploaded video and an embedded frame look the same in the
live preview and on the published page. Both are capped at the reading measure
so a wide element cannot break the column.

### Reading Measure

The prose column's measure is `max-width: 34em` on `.prose`, owned by `base.css`
for the same reason the prose typography is: the admin live preview renders
`.prose`. The cap is in `em` because the prose font size changes at the mobile
breakpoint; a pixel cap would change the character count with it.

`public.css` must not set a width or a max-width on `.post-body`. The measure
narrows the text, never the page: the hero image keeps the full width of the
tile and the table of contents stays full tile width.

### Project Landing Column

`projects.css` owns the project landing page and the project directory. A
landing page is one column: the breadcrumb, the header, the prose and the
gallery share that column's left edge, so the title and the body line up.

The one exception `projects.css` makes to the prose contract is
`.project-body`: it keeps the `34em` measure from `base.css` but sets
`margin-inline: 0`, because the centred measure is the post tile's
arrangement. A project page has no tile, and a centred column beside a
flush-left title reads as a stray inset. The product layouts centre the
measure again through `.project-body-centered`, because there the hero above
is a wide band.

The documentation layout reuses the `.project-docs-main` / `.project-docs-rail`
grid the documentation pages use. A landing template that introduces its own
sidebar class name leaves the body outside the grid's main column, and the
body lands in the narrow rail instead.

### The Project Document's Class Names

`projects.css` owns the document layout, and its class names are already
taken. `.project-feature` is a **feature tile** — one of the tiles under the
body — and `.project-feature-grid` is their grid. A form that wears
`.project-feature` is drawn as a tile: a bordered card with a background and a
radius around a single button.

The administrator's *Feature* button — the one that puts a project in the
shortlist — is therefore `.project-feature-form` and `.project-feature-btn`,
and must not be given the tile's name.

### The Arrival

`.animate-in` is the arrival: the element fades and lifts into place. It is
declared once, in `critical.css`, and its fill mode is **`backwards`**, not
`both`.

`critical.css` is the sheet that paints the first frame, and the arrival has
to be in force before anything is painted. It used to be declared in
`base.css`, which every page loads deferred (`media="print"`, switched to
`all` when the file arrives): a reader on a slow connection was shown the
finished page, and then the sheet arrived and the page jumped back to the
first keyframe and arrived a second time. An arrival that arrives twice is
not an arrival.

`both` keeps the animation's last keyframe alive for good, and an animated
value outranks a plain one — so `translateY(0)` from the keyframe holds the
transform and a card that lifts on hover never lifts again. `backwards` still
holds the first keyframe through the delay, which is what makes a staggered
arrival work, and lets go the moment the animation is over.

A `<tr>` that is transformed drags its border out of line while the animation
runs, so the portfolio's rows fade through their own `portfolio-row-in`
keyframe. Only the cards lift. The navigator's entries fade for the same
reason: each entry carries a spine drawn against its neighbour, and a lifted
entry would draw its spine out of line with the entries around it.

**The arrival's first keyframe does not set `opacity: 0`.** An element at zero
opacity is not painted at all, so the browser has no candidate for the page's
largest content until the fade is nearly finished — the home page's headline
was reported as its largest contentful paint half a second after it had
already arrived, and the paint it was waiting for was the one it had been
given at the first frame. The arrival begins from an opacity the reader can
see, so the first frame counts. The fade is still there; it simply does not
begin from nothing.

The stagger itself belongs to the sheet that owns the element: the rows in
`projects.css`, the shell's shortlist cards and the navigator's entries in
`shell.css`.

**Every panel arrives, on every page.** The arrival is the shell's, not the
template's: a template that marks nothing leaves the page silent, and the
navigator and the properties panel are not marked by any template at all. The
navigator's entries come in one after another, the properties panel's blocks
come in in the order they are read, and the page's own block arrives with
them. A block belongs to one panel and arrives once — a section that arrived
and a card that arrived inside it would be two arrivals laid over one
another, and the reader would see the page fade twice.

### The Pixel Skin

The shell offers fifteen skins. `glass` is the default chrome: panes of frosted
glass over a lit ground, hairline edges, rounded corners, soft shadows,
stroked icons and motion that eases. `pixel` uses hard edges, opaque panes,
block shadows, cut corners, sprite icons and stepped motion. `pixel-horizon`
shares that chrome and adds a full-colour illustrated backdrop. `lucid` is the
cybrcore design system — one monospaced face, cut corners, hairline frames,
a lit ground. `aurora` is the modern one: a deep indigo ground lit by three
washes, glass panes, soft corners and three voices of type. `ember` is the
warm one: a deep espresso ground lit by a copper glow, matte plates, tight
corners, drafting marks and three voices of type. `cobalt` is the blue one: an
azure ground on midnight navy, tinted laminate panes, a blueprint grid ruled
under the window and three voices of type. `basalt` is the carbon one: an
machine-green signal on a carbon-black ground under a woven twill, smoked
graphite panes, one machine-stencil voice and marks drawn as machine parts
taken apart.

The skin is a **sheet**, not a theme. A theme is a palette; it cannot turn a
4px radius into a 0px one, cannot remove a blur filter, cannot swap a stroked
icon for a sprite, and cannot change an easing function. The shape has to be
its own layer, and it has to be switchable, because the glass look is the
look the site has been built towards over several rounds.

`app/static/css/pixel.css` is the shared shape layer. Pixel Horizon adds a
single background override in `pixel-horizon.css`. Lucid, Aurora, Ember,
Cobalt, Basalt, Meridian, Glacier, Cardinal, Verdant, Citron, Tidemark and Bindery are
sheets in their own right — `lucid.css`, `aurora.css`, `ember.css`,
`cobalt.css`, `basalt.css`, `meridian.css`, `glacier.css`, `cardinal.css`,
`verdant.css`, `citron.css`, `tidemark.css` and `bindery.css` — and each brings its own
palette rather than reading its colours from the active theme.

**Every active skin sheet is render-blocking.** Every other public sheet is
loaded deferred (`media="print"`, switched to `all` when the file arrives),
and a deferred sheet is not in force at the first paint. The shared pixel
sheet, Pixel Horizon's background sheet, Lucid's sheet, Aurora's sheet,
Ember's sheet, Cobalt's sheet, Basalt's sheet, Meridian's sheet,
Glacier's sheet, Cardinal's sheet, Verdant's sheet, Citron's sheet and
Tidemark's sheet and Bindery's sheet all use `media="screen"` when active.

**The sheets follow the shell in the cascade.** `pixel.css` follows
`shell.css`; the Pixel Horizon override is linked immediately after it;
`lucid.css`, `aurora.css`, `ember.css`, `cobalt.css`, `basalt.css`,
`meridian.css`, `glacier.css`, `cardinal.css`, `verdant.css`,
`citron.css`, `tidemark.css` and `bindery.css` follow `shell.css` in their own right.

**Every rule is scoped to the chrome it dresses.** Rules in `pixel.css` use
`.public-shell.pixel-skin`; the background override uses
`.public-shell.pixel-skin.pixel-horizon-skin`; Lucid's sheet uses
`.public-shell.lucid-skin`, Aurora's `.public-shell.aurora-skin`, Ember's
`.public-shell.ember-skin`, Cobalt's `.public-shell.cobalt-skin`, Basalt's
`.public-shell.basalt-skin`, Meridian's `.public-shell.meridian-skin` and
Glacier's `.public-shell.glacier-skin`, Cardinal's
`.public-shell.cardinal-skin`, Verdant's `.public-shell.verdant-skin`,
Citron's `.public-shell.citron-skin`, Tidemark's
`.public-shell.tidemark-skin` and Bindery's `.public-shell.bindery-skin`.
The classic layout is the blog's own chrome and stays outside every sheet.

**A skin that draws its own mark does not also wear the house's.** The house
paints a small square in front of every filter chip — for the skins that
carry no glyph of their own. A skin whose toolbar draws the category's own
glyph switches that square off (`.shell-chip.is-filter::before`), because a
bullet beside an icon says the same thing twice. Pixel Horizon and Lucid
already did; Aurora, Ember, Cobalt, Basalt, Meridian, Glacier, Cardinal,
Verdant, Citron, Tidemark and Bindery do the same.
`tests/test_css_contracts.py` holds the map of the skins that draw a glyph
against the toolbar template that draws them.

**The preview chip is house chrome, not the skin's.** A preview wears a
skin the site is not saved with, and the status bar says so: the chip and its
**Stop** button are drawn by `shell.css` in the house's own tokens, so
every skin inherits them without knowing about them. A skin sheet that
painted the chip itself would have to redraw it once per skin.

The skin changes the chrome's *materials*, not its rules, wherever it can:
the glass tokens (`--glass-surface`, `--glass-blur`, `--glass-edge`) and the
radius tokens (`--radius`, `--radius-lg`, `--radius-sm`) are given hard
values under the skin, and every panel built out of them becomes opaque,
unblurred and square without a rule of its own. What the tokens cannot
reach — the radii the stylesheets declare with a literal `4px`, the circles,
the glow rings, the palette's blur and the two soft shadows — is named
explicitly.

Nothing in the skin is round, and nothing in it eases. The two blanket rules
that say so are marked `!important` on purpose: in this skin the shape is
not a suggestion, and a future rule that rounds one corner by accident
should not be able to.

**The skin's faces are declared in the skin's sheet**, not in `base.css`: a
reader who does not wear the skin never fetches them. Pixelify Sans is the
display face (a pixel-styled sans that scales and reads at any size);
Silkscreen is the bitmap face (drawn on an eight-pixel grid, set at its own
sixteen-pixel step). They are not in the font registry either — they are
part of the skin, not a choice about the body text.

**Aurora's faces are the site's faces.** Where the pixel skin declares
Pixelify Sans and Silkscreen in its own sheet, so that a reader who does
not wear the skin never fetches them, Aurora uses Inter, Space Grotesk and
JetBrains Mono — all three already self-hosted in `app/static/fonts/` and
already declared in `base.css`. The skin costs no extra font request, and
it does not ask the site's font choice to be anything in particular.

**Aurora's gradient is a mark, not a fill.** The violet-to-rose gradient is
the brand mark, the primary button, the chosen chip and the rule under a
heading; it is never behind a paragraph of text, and the ink over it is the
plain ink of the ground.

**Ember's chrome is matte.** Glass frosts what is behind it, Pixel paints
a backdrop, Lucid hangs a photograph behind a frame, Aurora carries light
through a film. Ember has no film: `--glass-surface` is given the plate
colour and `--glass-blur` is `none`, so every pane built out of those
tokens becomes an opaque plate without a rule of its own. The seam between
two plates is a hairline of bronze rather than a frozen one.

**Ember's accent is a flat fill.** The copper accent is the brand mark, the
primary button and the chosen chip, and there is no gradient in the skin
but the scrim that fades a post's cover photograph into the ground.

**Ember's corners are machined.** Two pixels for a control, four for a
plate, two for a mark, and the brand mark is cut at a single corner with a
five-pixel chamfer.

**Ember's faces are the site's faces.** IBM Plex Sans for the interface,
Spline Sans Mono for the display headings and JetBrains Mono for the code
— all three already self-hosted in `app/static/fonts/` and already declared
in `base.css`, so the skin costs no extra font request.

**Cobalt's panes are tinted, not neutral.** `--glass-surface` is the panel
colour held back to seventy-eight per cent and `--glass-blur` saturates as
well as blurs, so a pane built out of the glass tokens comes out as a
laminate of the site's own azure rather than a neutral frost. The seam
between two panes is a hairline of azure rather than a frozen one.

**Cobalt's ground is ruled, not washed.** A fine blueprint grid runs under
the whole window with an azure wash above it and a teal counter-glow below.
The grid is light — never a picture, and never behind a paragraph of text.

**Cobalt's faces are the site's faces.** Atkinson Hyperlegible for the
interface, Cascadia Code for the display headings and Fira Code for the
code — all three already self-hosted in `app/static/fonts/` and already
declared in `base.css`, so the skin costs no extra font request.

**Cobalt's marks are filled.** The sprite is solid silhouettes on a
twenty-four pixel grid: no strokes, no round caps and no primitives beyond
paths.

**Basalt's panes are smoked, not tinted.** `--glass-surface` is the
graphite plate colour held back to eighty per cent and `--glass-blur`
*saturates below one hundred per cent*, so a pane built out of the glass
tokens comes out as smoke over the carbon rather than a neutral frost or a
tinted laminate. The seam between two panes is a hairline of steel.

**Basalt's ground is woven, not washed.** Two crossing diagonal repeats
cut a carbon twill under the whole window, with a green bloom above it and a
steel bloom below. The weave is a texture in the light — never a picture,
and never behind a paragraph of text.

**Basalt's chrome speaks in one voice.** IBM Plex Mono, set as a machine
stencil, for every label, heading and value — already self-hosted in
`app/static/fonts/` and already declared in `base.css`, so the skin costs no
extra font request. The reading column keeps the house's own face.

**Basalt's marks are exploded.** The sprite is a machine part taken apart
into two to five solid straight-edged pieces, with air between them: no
strokes, no curves and no primitives beyond paths.

**Meridian's panes carry a warm seam.** The house lights the top edge of a
sheet of glass with neutral white; Meridian lights it with gold, faintly,
because the light in this room comes from a sun in the corner and a pane
knows where the sun is. The `--glass-lip` stays neutral, because the
navigator and the properties panel use it as a shadow down a side.

**Meridian's ground is one warm sun and cold water.** A wash of gold in
the top-left corner, a wash of aqua across the top right, a third of
seafoam from below, and a fine grain over the whole thing so the ground
does not band on a wide screen. It is light on a petrol ground, never a
picture, and never behind a paragraph of text.

**Meridian's marks are drawn twice.** Every closed shape in the sprite
carries a faint fill of its own colour under a firm outline, and an open
line is only ever a line. Aurora's marks are pure stroke, Cobalt's are
solid silhouettes, Ember's are drafted and Basalt's are parts taken
apart, so the duotone grammar is the skin's own.

**Meridian's faces are the site's faces.** IBM Plex Sans for the
interface, Cascadia Code for the display headings and JetBrains Mono for
the code — all three already self-hosted in `app/static/fonts/` and
already declared in `base.css`, so the skin costs no extra font request.

**Glacier's panes carry a cold seam.** The house lights the top edge
of a sheet of glass with neutral white; Glacier lights it with frost,
faintly, because the light in this room comes through ice. The
`--glass-lip` stays neutral, because the navigator and the properties
panel use it as a shadow down a side.

**Glacier's ground is light through ice.** Three washes — frost, ice and
melt — over an abyss-blue ground, with a low band of light along the
bottom and a fine grain over the whole thing so the ground does not band
on a wide screen. The light ground mirrors it on pale paper.

**Glacier's marks are a line and its echo.** Every glyph in the sprite is
drawn twice: once hard, and once a pixel and a fraction away at a
fraction of the opacity, the way a prism splits a line into two. Aurora's
marks are pure stroke, Cobalt's are solid silhouettes, Ember's are
drafted, Basalt's are parts taken apart and Meridian's are duotone, so
the doubled-line grammar is the skin's own.

**Glacier's faces are the site's faces.** Space Grotesk for the
interface, Cascadia Code for the display headings and Fira Code for the
code — all three already self-hosted in `app/static/fonts/` and already
declared in `base.css`, so the skin costs no extra font request.

**Cardinal's panes carry a hot seam.** The house lights the top edge
of a sheet of glass with neutral white; Cardinal lights it with the red
of the ground's own light, faintly, because this room is lit from behind
and a pane knows it. The `--glass-lip` stays neutral, because the
navigator and the properties panel use it as a shadow down a side.

**Cardinal's ground is one hot wash over oxblood.** A wash of cardinal
red over a blackened oxblood ground, with a fine grain over the whole
thing so the ground does not band on a wide screen. The light ground
mirrors it on pale paper.

**Cardinal's ground is dark and its highlights are loud.** The dark
ground is a blackened oxblood very nearly black, and the ink on it is a
near-white, and the seam, the borders and the glass are held further out
of the ground than they were, so the red carries the page. The washes
were lifted to match the black, so the light in the room survives it. The light
ground stays paper — what changed there is the ink, the border and the
category tier, which are deeper.

**Cardinal's marks are a line inside a line.** Every glyph in the sprite
is drawn twice in the same place: once as a sleeve, a stroke of some
weight taken down to a fraction of its opacity, and once as the filament
inside it, a hairline at full strength. Aurora's marks are pure stroke,
Cobalt's are solid silhouettes, Ember's are drafted, Basalt's are parts
taken apart, Meridian's are a faint fill under a firm outline and
Glacier's are a line and its own echo, so the conduit grammar is the
skin's own.

**Cardinal's faces are the site's faces.** IBM Plex Sans for the
interface, Spline Sans Mono for the display headings and Fira Code for the
code — all three already self-hosted in `app/static/fonts/` and already
declared in `base.css`, so the skin costs no extra font request.

**Verdant's panes carry a green seam.** The house lights the top edge
of a sheet of glass with neutral white; Verdant lights it with the green
of the ground's own light, faintly, because this room is lit through leaves
and a pane knows it. The `--glass-lip` stays neutral, because the
navigator and the properties panel use it as a shadow down a side.

**Verdant's ground is one living wash over pine.** A wash of green over
a deep pine ground, with a fine grain over the whole thing so the ground
does not band on a wide screen. The light ground mirrors it on pale paper.

**Verdant's ground is dark and its highlights are loud.** The dark ground
is a pine black very nearly black, and the ink on it is a near-white, and
the seam, the borders and the glass are held further out of the ground
than they were, so the green carries the page. The washes were lifted to
match the black, so the light in the room survives it. The light ground stays paper — what changed
there is the ink, the border and the category tier, which are deeper.

**Verdant's marks are a trace that ends in a pad.** Every glyph in the
sprite is drawn in one weight, in straight runs joined at right angles, and
it terminates in a solid disc — the pad, the way a copper trace ends in a
land pad. Aurora's marks are pure stroke, Cobalt's are solid silhouettes,
Ember's are drafted, Basalt's are parts taken apart, Meridian's are a faint
fill under a firm outline, Glacier's are a line and its own echo and
Cardinal's are a sleeve with the filament inside it, so the trace-and-pad
grammar is the skin's own.

**Verdant's faces are the site's faces.** Space Grotesk for the
interface, Spline Sans Mono for the display headings and JetBrains Mono for
the code — all three already self-hosted in `app/static/fonts/` and already
declared in `base.css`, so the skin costs no extra font request.



**Citron's chrome is printed card, not glass.** The house lights the top
edge of a sheet of glass and blurs what is behind it; Citron presses the
chrome in instead. The skin gives the house's glass tokens hard values —
`--glass-surface` is the card and `--glass-blur` is `none` — and leaves
the rules that consume them alone, so the panes are opaque sheets of stock
and the top edge is the die's shadow rather than a lit rim.

**Citron's ground is two inks over warm ink-black.** A wash of citron
from one corner, a second ink of vermilion at the far side, a low
band of light under it, and a fine grain over the whole thing so the
ground does not band on a wide screen. The light ground is the same press
the other way up: citron-tinted bone paper, and the ink on it is deep.

**Citron's marks are two plates that do not line up.** Every glyph in the
sprite is the same geometry printed twice — the lead plate in the lead
ink, and a second plate offset down and to the right in the second ink.
The second plate is a different hue, not a darker one, so the mark reads
as misregistration rather than as a drop shadow; no other skin prints in
two inks. The geometry is authored once, in `<defs>`, and each symbol
draws it with two `<use>` elements.

**Citron's faces are the site's faces.** IBM Plex Sans for the interface,
Meslo for the display headings and JetBrains Mono for the code — all
three already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin costs no extra font request.

**Tidemark's chrome is a survey sheet, not glass.** The house lights the
top edge of a sheet of glass and blurs what is behind it; Tidemark draws a
chart instead. The skin gives the house's glass tokens hard values —
`--glass-surface` is the panel and `--glass-blur` is `none` — and leaves
the rules that consume them alone, so the panes are opaque panels of
stock with a hairline frame around them.

**Tidemark's ground is water with a chart ruled over it.** The dark ground
is a deep tide-water teal under three washes — foam in one corner, the
water's own colour at the far side, a deep wash under the page — and a
32-pixel grid ruled over all of it in two directions. The light ground is
the same chart on bone paper, the grid ruled in the ink itself. The grid
is carried by a token, so each scheme rules its own.

**Tidemark's marks are cut at the waterline.** Every glyph in the sprite is
one geometry drawn twice: the upper half in the lead ink and the lower half
in the water's colour, the second half clipped by a `<clipPath>` in the
sprite. The same shape, the same place, in two inks — so the mark reads as
one drawing half dry and half wet. No other skin cuts its marks.

**Tidemark's faces are the site's faces.** Atkinson Hyperlegible for the
interface, Space Grotesk for the display headings and IBM Plex Mono for
the code — all three already self-hosted in `app/static/fonts/` and already
declared in `base.css`, so the skin costs no extra font request.

**Bindery's chrome is a board, not a pane.** The house lights the top edge
of a sheet of glass and blurs what is behind it; Bindery lays a board on the
cover. The skin gives the house's glass tokens hard values —
`--glass-surface` is the board and `--glass-blur` is `none` — and leaves the
rules that consume them alone, so the panes are opaque boards of stock with a
cover edge around them.

**Bindery's ground is a near-black cover with a blind tooling over it.** The
dark ground is a cold morocco board under three washes — silver at one
corner, a cool bounce off the azure that leads at the far side, and a warm
one off the coral seal at the foot of the page — and a diaper of two
diagonal rules ruled over all of it in a slight grey, the pattern a binder
stamps into a cover with a heated tool. The light ground is the same board
by day: cool laid paper with the washes thinned onto it and the tooling
ruled in grey. The lattice is carried by a token, so each ground rules its
own.

**Bindery's marks are cut by a tide line.** Every glyph in the sprite is one
drawing, written once in the sprite's `defs` block and printed twice: the
half above the line takes the ink of the surrounding text, and the half
below it is printed in the lead ink. This is the Tidemark skin's mark
language, so the two skins share a grammar rather than each owning one.

**Bindery's faces are the site's faces.** IBM Plex Sans for the interface,
IBM Plex Mono for the display headings and Cascadia Code for the code — all
three already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin costs no extra font request.

**The prose is not the skin's.** The prose's typography is owned by one
sheet — `base.css`, so that the admin's live preview and the published page
are set the same way — and a skin is not the place to own it. The display
type is dressed: the page's headline, the post's title, the section headings,
the brand and the panel's heading. The running text is not.

**The glyphs are drawn on a sixteen-by-sixteen grid**, with integer
coordinates and `shape-rendering="crispEdges"`, and they are shown at
sixteen pixels and at no other size: a sprite scaled to a size that is not a
whole multiple of its grid lands its edges between pixels, and the edges are
the whole point of a pixel sprite. The sprite is inline
(`shell/_pixel_icons.html`) rather than a file, because the navigator draws
forty-one glyphs on one page and an inline sprite costs one definition and no
second request. The GitHub mark and the RSS mark are brand marks and keep
their own shapes.

### The Modules Are Grouped

`import.meta.glob` gives every module a chunk of its own, and a public page
was asking for eighteen of them — eighteen requests for thirty kilobytes.
`vite.config.js` groups the modules by who asks for them: `SITE` is the
public site's modules, `APP_SHARED` is the ones a public page shares with the
admin, and `SHARED_UTILS` is the helpers everything imports. A public page
now asks for five files.

The helpers keep a chunk to themselves on purpose. Everything imports them,
so a chunk that held them would have to be fetched before any other chunk
could run — and the admin's editor, which needs nothing else, would wait for
the whole group to arrive before it could start.

A module that is not in a group gets a chunk of its own, which is fine. A
module in the wrong group is fetched by pages that do not want it: the
admin's media page pulls in `public/media-copy.js`, so that one is kept out
of `SITE` and left on its own.

### The Classic Mobile Menu

`app/static/js/shared/mobile-menu.jsx` builds the classic layout's menu —
the button and the scrim behind it. The shell has its own way into the
navigator, a drawer with its own scrim, and does not draw the classic
button, so the module returns early when the body carries `public-shell`.
Without that, a shell page carried a hidden button, a full-viewport scrim
and two document-level listeners answering for a menu that can never open.

### Placeholder Image

`app/static/img/default-post.svg` is the mark shown where a post has no cover
image, and it has exactly one owner: the `.img-placeholder` rule in
`public.css`, which applies it as a CSS mask and paints the ink with
`var(--text-dim)`.

An SVG loaded through `<img>` cannot read the page's colour, so the placeholder
is a `<span role="img" aria-label="…">`, not an `<img>`. Do not load the mark as
an image: it would render in black on a dark theme. The social preview and the
newsletter cover use `app/static/img/default-post-social.png`, a separate
self-contained raster, because those renderers execute no CSS.

### Default Profile Image

The "no profile picture" portrait is one macro in
`app/templates/_default_avatar.html`. The account page, the author page, the
post footer and the admin profile page all use it. Do not draw a second
placeholder, and do not fall back to the first letter of the name.

### Flash Messages

The server renders flashes as `.flash-container > .flash > .flash-message`.
`shared/toast.js` converts them into toasts and removes the container on load, so
the final DOM may contain either representation. Tests must assert the
user-visible message, not one specific node.

### Theme Tokens

The theme runtime owns colour. Static CSS consumes theme tokens and must not use
literals for themed surfaces. Every `var(--x)` referenced by a stylesheet must be
either emitted by the theme runtime or defined in a stylesheet — this is enforced by
`tests/test_css_contracts.py`. Tokens that the runtime emits but no stylesheet
consumes are dead weight.

### Admin Theme Preview

The preview panel on `/admin/settings` is a seam between the template, the
inline script in that template, and the admin stylesheet (which owns none of
it). The section order — Theme Preview, Theme, Theme Registry — is a contract,
not an arrangement, and four invariants keep the panel working:

- The `.theme-preview-btn` triggers stay with the two theme `<select>`
  controls. `fetchPreview()` reads the current, possibly unsaved, select
  values and posts them to `admin.settings_theme_preview`; the buttons are
  `type="button"` and never submit the form.
- `.theme-preview-container` sets `min-height` equal to `max-height` (380px,
  300px under the 768px breakpoint), so replacing the placeholder with
  preview content cannot change the box height and cannot move the controls
  below it.
- "Clear Preview" restores the placeholder node; it must not hide the section.
- `applyPreviewCss()` scopes the injected stylesheet to
  `#theme-preview-container[data-color-scheme="…"]`, so previewing a theme
  never repaints the rest of the admin panel.

All preview CSS is inline in the template's `<style nonce="{{ csp_nonce }}">`
block. No preview rule belongs in `app/static/css/`.

### Code Block Line Numbers

Line numbers are produced by a CSS counter, and the markup has to carry the
structure a counter needs. `app/markdown_renderer.py` wraps every code line in
`<span class="code-line">`; `base.css` owns `counter-reset: code-line` on
`.prose pre`, `counter-increment: code-line` on `.code-line` and
`content: counter(code-line)` on its `::before`.

`base.css` owns those rules because the admin shell does not load
`public.css` — the admin live preview renders `.prose` code blocks too. No
stylesheet may own the numbering a second time, and no JavaScript may take
part in it.

Prism is the one thing that would break the contract: `highlightElement()`
replaces the `<code>` element's `innerHTML`, which removes the `code-line`
spans. `shared/prism-blocks.js` is the repair: it reads the existing line spans
from `code.children`, splits the highlighted markup into one fragment per line
(`splitHighlightedLines`), and rebalances the tags so a token that spans lines
keeps its colour on every line. It deliberately does not name the `code-line`
class — the renderer remains the only producer of those spans.

### Stylesheet Ownership

Exactly one stylesheet owns a given element's visibility at each breakpoint.
`layout.css` and `base.css` both setting `.nav-links { display }` is a cascade tie
resolved by document order, not by intent — scope the rule instead.

**A media query adds no specificity.** An `@media (max-width: 768px)` rule ties
with the unconditional rule for the same element in a later stylesheet and loses
on document order, so the breakpoint has no effect at all. The sheet that owns an
element's base rule therefore owns its breakpoint override too:

| Sheet | Owns |
|---|---|
| `base.css` | tokens, reset, `.prose`, `.btn`, `.theme-toggle`, `.back-to-top`, `.reading-progress`, `.mobile-menu-toggle`, the code block's layout and `.copy-code-btn` |
| `layout.css` | `.container`, `.content-layout`, `.sidebar`, `.sidebar-title`, the navbar and `.nav-links` |
| `public.css` | `.hero`, `.posts-list`, `.post-card`, `.post-full`, `.post-hero`, `.post-toc`, `.share-bar`, `.tldr`, `.tag`, `.tag-more`, `.post-footer-tags`, `.author-card`, `.related-*`, `.archive-*`, `.search-form` |
| `projects.css` | `.projects-*` directory and `.project-*` landing page structures |
| `forms.css` | the form controls, including their iOS-zoom font sizes |
| `admin.css` | the admin surfaces, including `.post-list-*` and `.editor-form` |
| `prism.css` | the Prism `.token.*` colours, and nothing else |

`base.css` loads before all of them, so it may only override a rule for an
element it owns outright.

`prism.css` is a theme-token stylesheet owned by itself: it carries only the
`.token.*` colour rules and no colour literal of any kind, so every Prism
token resolves to a theme token. It does not own the code block's appearance —
`base.css` owns that, including the `position: relative` on `.prose pre`, the
line-number counter and the `.copy-code-btn`.

### Text Roles

`--text-caption` and `--accent-text` are the two text roles the theme runtime
derives (`app/themes/translate.py`); no theme file declares them. Text a
reader must read uses `--text-caption`, and the accent used as text uses
`--accent-text`. The accent keeps its non-text uses — fills, focus rings,
borders.

Seven uses of `var(--text-muted)` are deliberately left in place, because that
text is decorative rather than read:

| Stylesheet | Selector |
|---|---|
| `admin.css` | `.md-tool` |
| `admin.css` | `.md-tool:disabled:hover` |
| `admin.css` | `.preset-card:hover` (a `border-color`) |
| `base.css` | `.theme-toggle` |
| `base.css` | `.back-to-top` |
| `base.css` | `.mobile-menu-toggle` |
| `public.css` | `.search-clear` |

Do not convert these to `--text-caption`, and do not add a new one without
deciding whether the text is read.

### The Cut Corner

The corners are cut, not moulded. The site holds the reference's scale, and
nothing is allowed above it:

| Token | Value | For |
|---|---|---|
| `--radius-sm` | `3px` | small marks: chips, tags, code, the code chip on a card |
| `--radius` | `4px` | panels, cards, inputs, the base radius |
| `--radius-lg` | `6px` | the larger panels: the command palette, the contact form |

`base.css` declares the three; `critical.css` mirrors `--radius` because it
paints the first frame and a panel that changes its corner after the first
paint is a panel that jumps.

The scale is a contract (`TestTheCutCorners`): no stylesheet may declare a
`border-radius` above `6px`. A circle — `50%` — is a circle, not a softened
corner, and is exempt.

### No Left Border Colour

Nothing on this site is marked by a coloured edge down one side. A left border
that is the only thing carrying a colour is the way a callout says "look at
me", and a page that says it everywhere says it nowhere. It is also the shape
a template says it in.

The neutral seam down a panel's edge is not a mark — it is a seam. `1px solid
var(--border)` and `1px solid var(--glass-edge)` are allowed; a coloured
`border-left` is not, whatever its width.

A spine drawn with a pseudo-element is a left border all the same, and the
contract catches it too. A spine is a narrow mark anchored to the left edge
that runs the full height of what it belongs to. A bar along the bottom is not
a spine — the admin flash message's progress line is a bar, and it stays.

Where a card has to show which group it belongs to, the mark goes **beside**
the thing it belongs to, not down the edge of the card: a small dot next to
the code chip on a featured card, a dot next to the label on an admin stat
card. The contract is `TestTheLeftEdge`.

### Post Tile

`.post-full` is the article tile: a translucent `--bg-surface` with a border and
a radius, with the hero image flush against its top edge and everything below
the image inside `.post-content`, which supplies the tile's inner gutter. The
panels inside the tile — the table of contents, the share bar, the TL;DR and the
author card — use `--bg-elevated`, not `--bg-surface`; on the tile's own surface
they would be the same colour as the tile and would read as nothing at all.

The `.post-toc-container` lives inside the article, directly under the hero
image, so the contents list shares the post's width and reads as part of the
post. It is rendered by `public/toc.js`.

### Post List Grid

`.posts-list` is a grid, not a column, and `public.css` owns it. One track on
a narrow viewport and two from 1024px:

```css
.posts-list {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-lg);
}

@media (min-width: 1024px) {
    .posts-list {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}
```

The tracks are `minmax(0, 1fr)` rather than `1fr` because a `1fr` track has an
automatic minimum: a card whose title is one long unbroken word sets that
minimum, and the grid grows wider than the container holding it. `minmax(0, 1fr)`
lets the title shrink its own column and wrap instead.

The breakpoint belongs to the same sheet as the base rule — a media query adds
no specificity, so a breakpoint override in another sheet ties with the base
rule and loses on document order.

### Card Tag Row

`app/templates/macros.html` holds `post_tag_row(post, max_tags=4)`, the single
owner of a post card's tag cap. It renders at most four tag links and, when
the post carries more, a `<span class="tag tag-more">` label whose `aria-label`
says how many tags were hidden, how many the post has in total, and that the
full list is on the post page.

The count chip is a **label, not a link**. The hover lift therefore belongs to
`a.tag:hover`, not to `.tag:hover` — a chip that rises under the pointer
implies a destination it does not have, and it is the only element in the row
that is not clickable. `public.css` owns `.tag-more`: a muted surface, the
caption role, and no lift.

The cap is the card's, not the post's. `_post_content.html` renders every tag
in the post's footer, so a card never holds the only copy of a tag.

### Structural Voice

Three labels share one voice — the mono face, an uppercase treatment, the
caption role:

```css
font-family: var(--font-mono);
font-size: 0.72rem;
letter-spacing: 0.08em;
text-transform: uppercase;
color: var(--text-caption);
```

They are not one shared class. Each label is declared in exactly one
stylesheet, and that stylesheet owns it:

| Label | Owner |
|---|---|
| `.post-toc-title` | `app/static/css/public.css` |
| `.share-label` | `app/static/css/public.css` |
| `.sidebar-title` | `app/static/css/layout.css` |

A structural label names the group beneath it — a list of contents, a row of
controls, a section of a page. It is not a heading in the page's hierarchy,
and it must not take the body face.

### First Paint

`app/static/css/critical.css` paints the same `.posts-list` grid, because
`base.html` loads that sheet with `media="screen"` and it is the first paint.
A column of cards that is visible for a moment and then becomes a grid is a
visible reflow. `critical.css` deliberately duplicates a small subset of the
layout; it is a documented exception, not a second owner — the full sheet
still owns the rule.

It also paints the **shell's frame**: the navbar, the toolbar, the three
columns of `.shell-frame`, the tree navigator, the properties panel and the
fixed status bar, plus the 900px collapse. `shell.css` is deferred, so
without this copy a shell page renders its chrome unstyled for a moment and
then jumps. The values are a deliberate copy of `shell.css` and the two must
be kept in step — a rule added to the shell without adding it here brings the
flash back.

### The Maturity Palette

A project's maturity is one of four values — `stable`, `beta`, `alpha`,
`experimental` — and each has a colour in the `--status-*` palette in
`base.css`, declared for a dark surface and a light one. It is a **static**
palette, like the categorical `--cat-*` palette beside it: a theme repaints
the surfaces, not the identity of the work.

The palette is declared in a stylesheet rather than emitted by the theme
runtime, because the vocabulary belongs to the portfolio and not to a theme.
`tests/test_css_contracts.py` requires that every token a stylesheet
references is either emitted by the runtime or defined in a stylesheet.

`--status` is the one token set **inline**, on the element that carries the
badge (`style="--status: var(--status-beta)"`). A token that only ever
appears inline fails the completeness rule, because nothing in a stylesheet
declares it — so `projects.css` declares a fallback for `--status` as well.
The same is true of `--cat` and `--focus`. A new inline token needs a
declared fallback in CSS in the same change.

The badge itself is a tinted label: the status colour at 12% behind the
uppercase mono label. `color-mix()` does the tint, so the badge follows the
palette without a second set of tokens.

### The Shell Frame

The shell's chrome is a workspace, and a workspace highlights rather than
underlines. `base.css` underlines a link on hover for prose; the shell's own
places — the top bar's links, the tree navigator's entries, the toolbar's
chips, the buttons, the properties panel's links and the status bar's links —
are exempt:

```css
.public-shell .navbar a,
.public-shell .breadcrumb a,
.public-shell .shell-tree-item,
.public-shell .shell-chip,
.public-shell .shell-button,
.public-shell .shell-properties a,
.public-shell .shell-statusbar a {
    text-decoration: none;
}
```

The `.public-shell` prefix is not decoration. The global rule is written as
`a:where(...):hover`, and `:where()` contributes zero specificity, so the
hover rule computes to (0,1,1). A bare `text-decoration: none` on the same
element would tie with it and lose on document order — which is exactly the
bug the scoped rule exists to prevent.

### A Thumb Is Not a Mouse

The chrome is a desktop's idea of a window: small type, tight controls. A
mouse does not care how small a thing is. A finger does — it lands on a
target rather than on a pixel.

Three things follow from that, and each is a contract
(`TestTheThumb`):

**The shell is one *visible* viewport tall.** `100vh` counts the space the
browser's own bars take, so on a phone the status bar along the bottom sat
below the fold — and the shell does not scroll as a page, so it could never
be brought up. `height: 100dvh` is the height actually on screen, with
`height: 100vh` beneath it as the fallback. Both `shell.css` and
`critical.css` say this: the critical sheet paints the first frame, and a
shell that is a different height after the first paint is a shell that jumps.

**The controls are big enough to land on.** Below 900px the topbar's icon
buttons grow from 26px to 32px, the filter chips and the toolbar's button
grow their type past 11px, and the Atom mark in the status bar stops being a
12px speck. The addresses on the contact page, the way back from a post and
the breadcrumb links get a target a finger can find. The house measures a
target at 44px, and `base.css` already holds `.btn` and `.theme-toggle` to
it; none of the shell chrome had been held to it before.

**A text field is 16px.** A phone zooms the page the moment a field smaller
than 16px is focused. The subscribe form already kept this rule; the contact
form did not, and neither did the newsletter in the status bar.

Two things go with a thumb as well:

- The **heading anchor** is a `#` that copies a section's link, and it is
  drawn on hover. A phone has no hover, so it was an invisible target in the
  middle of a paragraph. On a phone it carries a permanent, faint mark.
- The **properties toggle goes where the panel goes.** Below 1180px the
  properties panel is not drawn, so the button that opens it changed nothing
  at all — and on a phone it was the button that pushed the topbar onto a
  second row. The button is hidden at the same width as the panel.

The mobile rules live at the **end** of `shell.css`, in a section of their
own. A rule placed earlier in the sheet is overridden by the same selector
later on: the command palette's trigger is declared after the frame, and a
mobile override of it written before that section simply does not happen.

### The Article Runs To The Edge

In the shell, the article takes the whole width of its column. The window
already has two side panels, and the article does not take a third share: a
gutter inside a gutter is space the reader never sees.

```css
@media (min-width: 901px) {
    .public-shell .post-content {
        padding: 24px 0 32px;
    }
}
```

The classic layout is untouched — there the column is the page, and the
blog's own reading measure still holds. Below 900px the column is the whole
window with no panel beside it, and the article keeps its own margin: on a
narrow screen the text needs the margin more than it needs the width.

`.public-shell .post-full` also has to stop clipping. The heading anchors
sit in the column's gutter, outside the tile's edge, and a tile that clips
them cuts them in half. The hero image clips itself.

### Vite Build

`main.js` must **not** import a stylesheet. Flask links the stylesheets in
`app/templates/base.html` so that the dev server and production share one cascade
order. `shared/utils.js` is assigned to the `shared` chunk explicitly so a failure
inside an admin-only module cannot abort a shared module on a public page.

### Optional AI Post Authoring

The post editor template owns conditional AI controls and the server-provided `admin.ai_assist` URL; `app/static/js/admin/editor.js` owns click-only requests and explicit review/apply behavior. Never trigger inference during load, preview, focus, typing, or save. Treat every response as untrusted plain text; use `textContent` and form values only, never HTML insertion. Snapshot source and destination values at request start and refuse stale applies. Tags append only after author approval, preserving existing entries and deduplicating. Applied tags and summary dispatch bubbling `input` and `change` so ordinary draft autosave and dirty-state paths stay authoritative; normal Post Save remains the only persistence path. Never place keys, prompts, catalogs or AI responses in localStorage.