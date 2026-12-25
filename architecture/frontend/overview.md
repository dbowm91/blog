# Frontend

Frontend assets and templating.

## Overview

| Component | Location | Purpose |
|-----------|----------|---------|
| JavaScript | `app/static/js/` | Vanilla JS modules |
| CSS | `app/static/css/` | Stylesheets; `projects.css` owns the project directory and landing layouts |
| Fonts | `app/static/fonts/` | Self-hosted woff2 families |
| Images | `app/static/img/` | Favicon, the post placeholder mark and its social raster, page backdrops |
| Uploads | `app/static/uploads/` | User media, custom fonts and backdrops |
| Vite Build | `app/static/dist/` | Built assets |
| Templates | `app/templates/` | Jinja2 templates |
| Appearance | `app/appearance/` | Font and backdrop registries and service |
| Shell chrome | `app/static/css/shell.css` | The toolbar, tree navigator, properties panel and status bar |
| Shell chrome controls | `app/static/js/public/shell.js` | The navigator filter, the panel collapse and the navigator drawer |
| Focus areas | `app/static/css/shell.css` (`.shell-chip.is-filter`) | The categories, drawn once on the shell's toolbar, in the category's colour. The classic layout draws them in the page body as `.portfolio-focus*` in `public.css` |
| Project document | `app/templates/projects/_layout_document.html` | The layout the shell renders every project in |
| Page transitions | `app/static/css/base.css` | The cross-document transition, and the content fade where the browser has none |

## Theme CSS Cache Contract

Theme CSS generation uses an in-process cache (`app/themes/cache.py`) with source-state freshness validation. In multi-worker deployments, each worker maintains its own cache. The cache contract (`docs/themes/cache-contract.md`) defines freshness rules, the invalidation API, and deployment considerations for cache coherence across workers.

## Cross-Layer Contracts

The frontend is a set of layers that each look correct in isolation and disagree at
the seams. Those seams are where the defects live, so each has a named owner:

| Value | Owner | Consumers must |
|---|---|---|
| Public navigation data | `app/services/navigation.py` | Templates consume the unified projection; they do not select page/project links themselves |
| Project theme overrides | `app/services/projects.py` | Theme variables are scoped to the project container; global theme state is unchanged |
| Post image URL | `post_image_url` filter (`app/filters.py`) | Use the URL directly; never re-wrap it with `url_for('static', …)` |
| Responsive `srcset` | `post_image_srcset` filter | Guard the attribute — the filter returns `None` when no variants exist |
| Image visibility | `shared/lazy-load.js` | Any rule that hides an element must have a guaranteed restoration path |
| Lightbox visibility | the `hidden` class | `hidden` is visibility; `open` is animation state |
| CSRF header name | `app/csrf.py` (`CSRF_HEADER_NAME`) | Read it from `data-csrf-header` or `csrfHeaders()`; never hard-code it |
| Heading IDs | `shared/heading-slug.js` | One generator only |
| Heading anchor | `public/anchor-links.js` | The anchor is a child of the heading, never wrapped; it is transparent until the heading is hovered or the anchor focused |
| Markdown prose | `app/static/css/base.css` | The admin shell does not load `public.css` and the live preview renders `.prose`; `public.css` must not own the prose rules |
| Reading measure | `app/static/css/base.css` | `max-width: 34em` on `.prose`, in `em` so it scales with the prose font size; `public.css` sets no width on `.post-body` |
| Post placeholder mark | `app/static/css/public.css` | The `.img-placeholder` rule applies the SVG as a mask and takes the ink from `--text-dim`; the mark is never loaded as an image |
| Default profile image | `app/templates/_default_avatar.html` | One macro for every "no profile picture" surface; never fall back to the first letter of the name |
| Post list grid | `app/static/css/public.css` (`.posts-list`), mirrored in `critical.css` | Two tracks from 1024px; the tracks are `minmax(0, 1fr)` so a long title shrinks its own column; `critical.css` paints the same grid because it is the first paint |
| Card tag row | `post_tag_row` macro (`app/templates/macros.html`) | One owner for the cap: at most four tags, then a `+N` label with an accessible name; a card never holds the only copy of a tag — the post footer carries the full list |
| Structural voice | `app/static/css/public.css` (`.post-toc-title`, `.share-label`) and `app/static/css/layout.css` (`.sidebar-title`) | One shared treatment — mono face, uppercase, caption role; each label is declared in exactly one sheet, and the table-of-contents entries keep the body face and read as links |
| Share bar position | `app/templates/_post_content.html` | The bar follows `.post-body` and precedes `.author-card`; its markup and data attributes are unchanged, so the share JavaScript is unaffected |
| Navigator glyphs | `ShellNode.icon` + the `shell_icon` macro (`app/templates/shell/_tree_nav.html`) | The model names the glyph; the template holds the path. A new glyph is added in one place |
| Focus areas | `app/static/css/shell.css` (`.shell-chip.is-filter`) | Drawn once, on the shell's toolbar. The classic layout draws them in the page body instead, with the `.portfolio-focus*` rules in `public.css` |
| The navigator's filter | `app/static/js/public/shell.js` | One input, above the projects; it narrows the tree and the inventory together, and the section that holds it is never hidden while it is in use |
| Route → module set | `main.js` | Match on a path-segment boundary, longest match first |
| Theme colour | the theme runtime | Static CSS consumes tokens; every referenced token is emitted or defined |
| Typeface | the appearance runtime | `--font-sans` and `--font-mono` are emitted by `app/appearance/service.py`; stylesheets never name a family directly |
| Page backdrop | the appearance runtime | `--backdrop-image` and `--backdrop-tint` are emitted per scheme; the SVG supplies shape only, never colour |
| Admin theme preview | `admin/settings.html` (inline script) | Triggers stay with the selects; `min-height` equals `max-height`; clear restores the placeholder; preview CSS stays scoped to `#theme-preview-container` |
| AI post suggestions | `admin/editor.html` + `admin/editor.js` | Controls render only when server config has a usable key; only explicit clicks send current unsaved title/body. Show plain-text suggestions, require a separate Apply action, guard against stale source/destination edits, and persist only through normal Save |
| Markdown media safety | `app/markdown_renderer.py` + `app/markdown_config.py` | One sanitizer owns public, preview, and feed markup. Uploaded videos are limited to local/configured storage URLs; iframe embeds are restricted to the YouTube-nocookie embed path and Flask owns the single CSP policy. Attachment links use the forced-download route |
| Post editor drafts and dirty state | `admin/editor.js` | Title/body/summary/tags share local draft save/restore and unsaved-change detection; tag updates dispatch input/change like the other fields |
| Editor Media and Attachment pickers | `admin/media-picker.js` + `admin/editor.js` | Shared by post/page Markdown editors; use the author-protected categorized catalog/upload API and shared CSRF helper. Media inserts inline images or controlled video markup; Attachment always inserts a forced-download link. Insertions dispatch input and structural history events and preserve the editor selection/focus contract |
| Breakpoint visibility | one stylesheet per breakpoint | A media query adds no specificity: the sheet that owns an element's base rule owns its breakpoint override too |
| Stylesheet order | `app/templates/base.html` | `main.js` must not import a stylesheet, or dev and production diverge |
| Project landing column | `app/static/css/projects.css` | The landing page is one column; the breadcrumb, the header, the prose and the gallery share its left edge. `projects.css` overrides the centred prose measure for `.project-body` only, so the title and the body line up |

## Project Landing Layouts

`app/templates/projects/_layout_<style>.html` holds one layout each, and
`projects/landing.html` picks the one named by the project's `landing_style`.
The style is a layout identifier, never a theme identifier.

| Layout | Shape | Notes |
|---|---|---|
| `product` | Hero band, feature grid, centred prose, gallery, closing call to action | The product-page layout; the hero image renders in a window frame |
| `showcase` | Header, full-width framed hero, feature grid, centred prose, gallery, closing call to action | Leads with the visual |
| `documentation` | Header, body in the main column, resources in a sticky rail | The rail reuses the `.project-docs-main` / `.project-docs-rail` grid the documentation pages use, so the body never lands in the rail column |
| `minimal` | Header, prose, gallery | A document column; the prose is left-aligned with the title |
| `terminal` | Header, body inside a terminal window, gallery | The body fills the window rather than holding the prose measure |
| `shell` | Identity bar, metadata toolbar, body column, properties rail, status bar | The engineering-workspace layout; it is painted entirely from theme tokens, so it renders in whichever theme the site — or the project — is themed with |
| `document` | Title block, lede, repository band, body, feature tiles, pager | The layout the shell renders every project in. It is not chosen by a project's `landing_style` — the shell picks it, because the landing styles are drawn for a page that is the whole viewport |

Every layout renders the project's feature grid, and every layout renders a
configured hero image. A layout never drops a field the administrator set.

The `document` layout is the shell's own: `projects/landing.html` picks it
whenever the site is in the shell layout, whatever `landing_style` says. The
classic site renders the landing style the project chose.

`app/static/AGENTS.override.md` documents each contract with its rationale.
`tests/test_css_contracts.py` and `tests/test_frontend_contracts.py` enforce the
ones that are mechanically checkable.

## The Site Layouts

The public pages are framed by one of two chromes, chosen by the
`site_layout` column on `SiteSettings`.

| Layout | Shape | Notes |
|---|---|---|
| `classic` | Navbar, content column, footer | The blog's own chrome; the default for an existing installation |
| `shell` | Navbar as topbar, toolbar, tree navigator, properties panel, status bar | The engineering-workspace chrome; the panels are sticky and fill the viewport |

`app/templates/base.html` branches on `is_shell_layout`. The shell chrome is
additive: the `<main>` element and its `content` block are rendered once,
and the tree navigator and properties panel are its siblings. The panels
never render inside the admin or API blueprints.

`app/services/shell.py` builds the model the four regions render from — the
tree, the toolbar chips, the properties rows and the status items. It reads
the published projects and pages and the current request, and never writes.
A failure falls back to an empty model: a broken decoration must not take
the page down.

Like every other public surface, the shell is painted entirely from theme
tokens. It therefore renders in whichever theme the site is themed with,
including a theme scoped to a single project.

## The Portfolio Landing Page

`/projects` renders the portfolio landing page rather than a plain list. The
model lives in `app/services/portfolio.py`; the template is
`app/templates/projects/portfolio.html`. The page frames every published
project with the categories the projects are grouped by and a table of rows,
the way a bill of materials reads.

`homepage_kind = "portfolio"` makes the homepage a **hybrid view** of the
same work, not a second copy of the directory. `build_portfolio_model()`
takes `is_homepage`, and the home headline is "Things I build." where the
directory says "Every project on this site."; the home title is `Work | …`
and the directory's is `Projects | …`. The home keeps the focus areas (or
the shell's toolbar chips), the featured shortlist and a link to the
directory with the counts, and it draws no project table. `/projects` keeps
the full table, the "Every project on this site." headline and its own
canonical address; the home keeps its own canonical at `/`. Both are
rendered by `projects/portfolio.html`; the project directory keeps its own
address in every configuration.

The categories the work is grouped by are the `category` column on the
project — `agents`, `security`, `network`, `tooling`, `platform`, `web` and
`core` — and `app/services/portfolio.py` owns the canonical list, the label
each one is drawn with, and the colour it is drawn in. The order is fixed, so
a category keeps its place between requests rather than moving because one
more project was added to it.

### What the Page Carries

The middle column carries three things and then the projects: the eyebrow,
the headline and the lede. It does not carry a strip of counts, and it does
not carry the categories.

The counts live on the status bar along the bottom of the frame — projects,
stars, languages — which is where a workspace counts things. The categories
live on the toolbar, in their own colours. Both were removed from the middle
of the page because a page that says the same thing twice in two panels reads
as two pages.

The status bar no longer carries the counts either. The projects, the stars
and the languages are gone from its left-hand end; the bar says the site is
online and where you are, and nothing else. The counts live on the page — in
the table, in the navigator and along the bottom of the navigator — and a
status bar that repeated them was a second, older copy of the page.

### The Arrival

The page arrives the way the posts page does: the lead, then the shortlist,
then the rows, each a little after the last. The template marks the parts
with `animate-in`, and `critical.css` owns the animation itself.

The arrival is the shell's, and it is on every page. The navigator's entries
come in one after another, the properties panel's blocks come in in the order
they are read, and the page's own block arrives with them. It used to be
content-driven — a template asked for the arrival by marking a block, and a
panel that held no marked block never moved: the navigator never moved at all,
the properties panel moved only on the home page, and the pages whose content
had not asked for it — the about page, the log-in page, a project — arrived in
full and said nothing.

The arrival is declared in `critical.css`, the sheet the browser waits for.
It was in `base.css`, which every page loads deferred: a reader on a slow
connection was shown the finished page, and then the sheet arrived and the
page jumped back to the first keyframe and arrived a second time. An arrival
that arrives twice is not an arrival.

The cards lift, because they are the reference's cards and the reference's
cards lift. The rows only fade — a row is a line in a table, and a line that
slides leaves its border behind — so `projects.css` gives them their own
`portfolio-row-in` keyframe. The navigator's entries fade for the same reason:
each entry carries a spine drawn against its neighbour, and a lifted entry
would draw its spine out of line with the entries around it. The row step is
shorter than the post card's, because a table puts more rows on the screen
than a grid of cards does, and it stops once the rows a reader can see on
arrival have come in: nothing below the fold is held back waiting for its
turn. The tree's step stops the same way, once the entries a reader can see
have arrived.

The fill mode is `backwards`, not `both`. An arrival ends: the element is
left as the stylesheet describes it. `both` kept the animation's last
keyframe alive for good, and an animated value outranks a plain one — so a
card that lifts on hover never lifted again.

The arrival's first keyframe does not set `opacity: 0`. An element at zero
opacity is not painted at all, so the browser has no candidate for the
page's largest content until the fade is nearly finished: the home page's
headline was reported as its largest contentful paint half a second after it
had already arrived, and the paint it was waiting for was the one it had
been given at the first frame. The arrival begins from an opacity the reader
can see. The fade is still there — it simply does not begin from nothing.
Every public page's largest contentful paint is now its first paint.

### The Weight Of A Page

A public page asks the browser for seventeen things: a handful of
stylesheets, five files of javascript, the fonts, the ground, the page
itself. Getting there took some care, and three of the things were wrong
until they were measured.

**A font is fetched once.** The bundled families are declared in `base.css`
with a plain relative path, and the preload that used to precede them named
a different path — one with a content hash. Those are two different
resources to the browser: the font was downloaded once for the preload and
once for the `@font-face`, under two cache keys, and the copy the preload
fetched was never the one that was painted. The preload now names the path
the stylesheet names. A custom family is declared at runtime and the preload
has always named the same URL there.

**A page carries no parser it does not use.** The editor's live preview
posts to `/admin/preview-markdown` and is answered by the server, so the
markdown parser in the browser has nothing to do. It was still loaded on
every public page: thirteen kilobytes, and a script the reader's page had no
use for.

**The static files are compressed for everyone who asks.** Every static file
is served as a stream, and gzip cannot stream a file whose length is not yet
known — so `flask-compress` leaves gzip out of the streaming algorithms by
default. A client offering only gzip (Safari before 16.4, curl, some
proxies) was handed the whole stylesheet uncompressed while a client
offering brotli got an eighth of it.

**The modules are grouped by who asks for them.** `import.meta.glob` gives
every module a chunk of its own, and a public page was asking for fifteen of
them. `vite.config.js` groups them, so a public page asks for five files
and the admin pages do not carry the public site's modules with them.

**The classic mobile menu is the classic layout's.** The shell has a drawer
of its own and does not draw the classic menu's button, so the module that
builds that menu returns early when the body carries `public-shell`.

**`layout.css` is load-bearing in the shell.** It looks like the classic
layout's stylesheet, and twenty-seven of its thirty-nine classes are that
layout's alone — but the shell's top bar, its search field, the links in it
and the mobile menu's scrim are declared there, and dropping the sheet
changes the picture. It stays.

### The Projects

The projects are a `<table>`, not a grid of cards. Each row carries the
project's name and summary, its code (`PRJ-NN`), the year, its tags, its
maturity and its version. A name is not underlined on hover: a row is not a
page of prose, and the pointer is answered with the row's own background and
the accent colour instead.

The columns are laid out with `table-layout: auto`. The code, the year and the
maturity are sized to their content; the name takes the rest. A fixed layout
with `width: 1%` on those columns gives each of them one percent of the table
and paints over their text with the tags column.

The maturity is drawn as a badge, not as a word: a small uppercase mono label
on a 12% tint of its own colour, from the `--status-*` palette in `base.css`.
Its four values are `stable`, `beta`, `alpha` and `experimental`. The version
sits beside the repository name on the line under the summary, separated by a
middle dot, and a project with no release states no version at all.

An archived project is not in the table. `list_published_projects()` excludes
it, so it is absent from the table, from the navigator and from the counts.

### The Sort Buttons

Three buttons sit beside the count: `Recent`, `Stars` and `Name`. They are
drawn like the reference's chips — a bordered pill that takes the accent tint
when it is the active one — and they are the only control the table carries.

The order is read off each row's own data attributes (`data-portfolio-name`,
`data-portfolio-stars`, `data-portfolio-updated`), never from a second copy of
the ordering on the server. The buttons therefore compose with the filter:
narrowing the table by a tag and then sorting by stars sorts the rows that
survived the filter, because the sort re-appends the rows that are still
present. The active button carries `.is-active`; `app/static/js/public/shell.js`
owns the behaviour.

### The Tags

A project's tags are its category, then its language, then any topics the
repository itself carries. `portfolio.project_tags()` builds them. The tags
column of the table shows the category and the language as chips and the
topics as a count — "13 topics" — rather than laying the topics out. A
repository carries six to thirteen of them, and a table that showed all of
them was a wall of chips in which the project's own name stopped being the
first thing read. The count says the same thing in one chip; the topics are
still listed on the project's own page and the table's search still matches
them, so narrowing the inventory by a topic still works.

Tags are **filters, not pages**. The categories are the filters, and they sit
on the **toolbar** — on the line that names the section, beside the thing they
narrow. Choosing one narrows the inventory to the rows that carry it and sets
the filter box in the navigator to the same value. The same box narrows the
tree navigator when something is typed into it.

Each focus chip carries the colour of its category, the way the reference
draws its filter chips, and the active one takes a tint of that colour.

The chip is marked once. The house paints a small square in front of a filter
chip, which is how a skin that carries no glyph of its own still says which
category the chip stands for. A skin that draws the category's own glyph in
front of the label switches that square off: a bullet beside an icon says the
same thing twice, and the row reads as noise.

The navigator does not carry a second list of the categories, and neither does
the toolbar carry a chip for each individual project: the navigator lists the
projects on the pages about them, and a toolbar that held eight of them held
a second index of the site.

### The Shortlist

The right-hand panel carries the **shortlist** — the *Selected work* the
reference draws under its hero, with at most four projects in it. The
reference puts that section under the hero; here it takes the panel the focus
areas vacated.

The panel's card is the reference's card: a coloured spine down the left
edge, the code and the name across the top, the stars beside them, the
summary under them and the status along the bottom. The category's colour
comes from the same `--cat-*` palette the focus chips use, so a project wears
its category's colour everywhere it appears.

A project is in the shortlist because `Project.featured` says so — the flag
an administrator sets from the **Feature** button on the project page. The
shortlist is therefore read from the projects themselves, and there is no
second copy of it to keep in step.

The classic layout has no panel, so it draws the shortlist in the page
instead, in the reference's own arrangement: a grid of cards under the lead.

### The Categorical Palette

A category colour comes from the `--cat-*` tokens in `app/static/css/base.css`,
not from the theme's own tokens. `--yellow` and `--purple` are the warning and
info *text* foregrounds: the theme derives them as a readable colour on the
warning background, which is black on a light surface, so a category painted
with them shows a black square where a colour was asked for.

The palette is declared twice — once for a dark surface, once for a light one
— because a hue that reads on a dark panel disappears on a near-white one. A
category keeps its colour across themes and colour schemes: a theme repaints
the surfaces, not the identity of the work.

The portfolio and the shell chrome read the same repository facts: stars,
language, licence, topics and whether the repository is archived. The
properties panel states them for one project; the status bar counts them for
the site.

## The Navigator

The navigator down the left is the site structure: the places the reader can
go, and — where they belong — the projects.

Every entry is drawn with a glyph, the way a workspace draws a file tree. The
names of the glyphs live on the model — `ShellNode.icon` — and the paths
themselves live in the template, in one macro, so a new glyph is added in one
place.

**The projects are listed where they are the point.** They are the whole of
the pages about them — the index and a project's own page — so the navigator
lists all of them there. On any other page the list is noise, and it is shown
only when the reader has asked for it by holding a focus area: a choice that
survives the page brings the projects it named with it. The page publishes
which of the two it is — `data-shell-projects` on the list's section — and
`app/static/js/public/shell.js` reads it.

Putting the filter away brings the whole list back rather than an empty
panel. On the projects index and project pages the chosen filter is
remembered across reloads and shown with an active-filter indicator and a
clear control; elsewhere it lasts only for the current page, so a page that
loads with no focus area chosen shows none of the projects at all.

The list has no heading of its own. The filter line above it names it, and a
heading would say the same thing twice.

Above the project list sits the filter, and it is the only filter in the
panel. It narrows the project list and the table in the middle of the page at
the same time, because they are the same list seen twice. The section that
holds it is never hidden while the filter is in use: the filter is how the
list is narrowed, so it has to stay reachable to be undone.

## The Footer in the Two Layouts

The classic layout keeps the four-column footer: newsletter, latest posts,
tags and pages.

The shell layout has **no footer at all**. The shell is a workspace: the
chrome is fixed, the columns scroll inside it, and the document itself never
scrolls — so there is no bottom of the outer page to reach. The thin bar
along the bottom *is* the footer, and it is always on screen:

| Column | Classic | Shell |
|---|---|---|
| Subscribe | The footer's first column | The status bar, to the right of the owner and the `Ctrl K` hint, on one line |
| The feed | A card in the page's sidebar | The bottom-right corner of the status bar, right of the Subscribe button |
| The closing line | The footer's own last line | The middle of the status bar |
| Latest from the blog | The footer's second column | The properties panel on the right, on `/posts` |
| Browse by tag | The footer's third column | The properties panel on the right, on `/posts` |
| Pages | The footer's fourth column | The tree navigator |

The blog's own columns appear on `/posts` only, and only when they have
something in them: a heading over an empty list reads as a broken panel.

The page's own sidebar — the tag cloud and the feed card — is not rendered in
the shell either. The panel on the right already carries the tags, and a
second copy of them inside the frame is a duplicate of the chrome that is
already on screen.

**The bar is a row of the frame, not a lid over it.** The shell's status bar
is a flex item of the shell's column, so the document column ends where the
bar begins and nothing scrolls underneath it. The reference gives its status
bar a row of its own for the same reason: a floating bar lets the document
slide under it, and a line of text half under a bar of glass reads as a
mistake rather than as depth. The bar is still always on screen — the shell
is exactly one viewport tall and the columns scroll inside it.

**The readable text in the shell takes the caption role.** The chrome is a
pane of glass, and the dim role does not clear the AA floor against it: the
status bar's own text measured 3.6:1 on the glass, and it is the one line
that is always on screen. Labels, keys and metadata take `--text-caption`;
the icons beside them keep the dim role, because an icon is decoration.

**The filled controls take the derived ink.** The toolbar's GitHub link and the
All-projects button are `.shell-button.is-primary`: they fill with `--accent`
and paint `--text-on-accent`, the foreground the theme selected against the
accent, never a literal white. A literal white measured below the floor on 42
of the 56 bundled themes (Lucid dark 3.62:1, Matrix 1.31:1). The filter chips
keep their full label in the strip (`flex: 0 0 auto`) so the strip scrolls
instead of squeezing; the light category chip mixes its hue at 40% with
`--text-caption`, so the category keeps its identity without dropping the
label under the floor.

**The closing line is centred, and it is only the closing line.** The bar is
three grid tracks — `1fr auto 1fr` — so the line sits in the middle of the
window rather than in the middle of whatever the left and right happen to
leave. A footer that is only nearly centred reads as a mistake. The line
names the site and the year and nothing else: the framework that serves the
site is not part of what the site says about itself.

## The Shell Full Width

Between the two panels there is room for the whole document. The shell tile
(`.public-shell .post-full`) and project landing pages (`.public-shell
.project-page` and its shell wrappers) fill the column, but the prose does
not: the shell keeps the `base.css` rule rather than overriding it with
`max-width: none`. The reading measure lives in `base.css` and only there —
`.prose` keeps its `em` max-width and its `margin-inline: auto`, which at the
shell's smaller prose size is roughly 490px on desktop. The classic layout,
where the column *is* the page, shares the same base measure.

**The article takes the whole width of its column.** The window already has
two side panels, and the article does not take a third share: a gutter inside
a gutter is space the reader never sees. So in the shell
`.public-shell .post-content` has no side padding at all, and the tile stops
clipping — the heading anchors sit in the column's gutter, outside the tile's
edge, and a tile that clips them cuts them in half.

Below 900px the column is the whole window with no panel beside it, and the
article keeps its own margin: on a narrow screen the text needs the margin
more than it needs the width. The classic layout is untouched — there the
column is the page, and the blog's own reading measure still holds.

## The Shell as a Document

A project page in the shell is a document, not a landing page. The landing
styles are drawn for a page that is the whole viewport; between the two panels
the column is 800px of prose, and the landing scale reads as a poster at that
width. So the shell renders one layout for every project:
`app/templates/projects/_layout_document.html`, which `projects/landing.html`
picks whenever the site is in the shell layout. The classic site keeps the
landing styles; the shell does not use them.

The document reads the way the title block of a drawing sheet reads:

| Band | What it carries |
|---|---|
| The title block | The project's name, and beside it its number, year, maturity, version, language, licence, stars and reading time |
| The lede | The summary, at the width of the body below it |
| The repository band | The repository it lives in, its facts, and the way into the documentation and the releases |
| The body | The project's own Markdown |
| The feature tiles | The features, two across, padded well inside their border |
| The pager | The projects either side, so the set can be walked without going back to the index |

**Every band takes the full width of the column.** The lede and the body were
once capped at 46rem — 736px — while the title block, the repository band, the
feature tiles and the pager were 832px, so the page had a ragged edge down its
middle: some things went part-way, to whatever width the lede happened to be.
Both caps are gone, and the reference's own `.prose` sets no measure either.
A band that stops short of the column edge reads as a mistake, not as a
measure.

The title block is **one strip**, not a grid of separate cells: the name sits
in a cell of `1.05fr` beside a facts grid of `2.35fr`, and the facts grid
itself is four columns. The rules between the facts are drawn by the cells
rather than by the grid — each cell carries a right and a top border, the
first four lose the top border and every fourth loses the right one — so a
short row of facts leaves no stray empty cell beside it. It mirrors the
`.titleblock` of the reference project page.

The maturity is stated in the title block as a coloured dot beside the word,
and the version as the number beside it. The reference reads the same way: a
status dot, then the facts in a strip.

| | Classic | Shell |
|---|---|---|
| Project title | 2rem | `clamp(1.15rem, 1.6vw, 1.5rem)`, in the title block |
| Project summary | 1.1rem | 1.05rem, the lede |
| Body prose | 1.05rem / 1.75 | 0.98rem / 1.72 |
| Body headings | 1.5em (h2) | 1.15em (h2) |

The lede and the body share one width, and it is the width of the column. The
bands around them run the same width, because a band that stops short of the
edge reads as a mistake rather than as a measure.

The same holds for the list pages: the posts index drops the site title and
role — the topbar already carries them — and the portfolio page drops the
terminal beside the counts, which was a second thing to read on a page that
already carries a headline.

## The Shell Top Bar

The bar is two groups with the space between them: the places the site holds
on the left, the controls on the right.

| | Classic | Shell |
|---|---|---|
| The search field | A field and a button in the bar | The palette button — a magnifier, "Search" and `Ctrl K` — on the right. The field stays inside the menu on a narrow viewport |
| The projects entry | A link with a disclosure of every project | A plain link. The navigator holds the whole list on the pages about them, and the toolbar holds the ones in play |
| The theme toggle | Its own control at the end of the bar | One of the icon buttons on the right |
| The panels | — | The two icon buttons at the end of the bar |

The classic layout keeps its disclosure menu; the shell does not, because the
navigator lists the projects with their code and their year.

On a narrow viewport the navigator is a column of the frame no more: it comes
out over the page as a drawer, and the button at the head of the bar brings it
back. The drawer opens below the bar so that the button which opened it stays
reachable, and the bar's height is measured rather than assumed.

The drawer is the shell's only menu on a narrow viewport, so the classic
navbar's own menu button is not drawn there — it would land on a second row
of the bar. The navigator carries the places as well as the projects, and it
carries the way in for a reader who is not signed in. At 640px and below the
drawer also carries the newsletter subscribe form (unique field id, CSRF
token, accessible label) while the statusbar form is hidden.

The top bar stays one 46px row at 360, 390 and 414px: below 480px
`shell.css` keeps `.nav-container` on `nowrap` and hides the topbar's
GitHub anchor, and the drawer carries a GitHub link (`.shell-tree-github`)
instead. Between 481px and 640px the topbar anchor is the only GitHub
entry, because the toolbar's right-hand group — the project count and its
GitHub button — is hidden there so the chip strip keeps the row. The strip
scrolls on its own; `shell.js` measures `scrollWidth - clientWidth > 1` and
sets `is-overflowing`, and only then does the right-edge fade mask apply.
The fade therefore follows measured overflow rather than the viewport width,
so an overflowing tablet strip at 768 or 900px gets the fade too. On a
coarse pointer (`pointer: coarse`), the icon buttons, theme toggle, palette
trigger, chips and compact buttons are at least 44×44 at 390 and 1024px.

The shell palette indexes the site tree plus published post titles. Each
post item's URL is built with `url_for("public.post", slug=post.slug)`, so
Enter opens `/post/<slug>`. A non-empty query always ends with a "Search
the site for …" action that navigates to `/search?q=…`, including Enter
with no matching item.

## The Pages Are Places

A page is somewhere the reader can go, so it sits in the navigator beside the
other places rather than behind a "Pages" heading that has to be opened before
it can be reached. The tree carries Home, Posts, Projects, and then each
published page by name — About, Contact. The shell does not link the `/pages`
index from its chrome.

## The Contact Page

The contact page is the one public page that does something rather than only
showing something. It has a template of its own, `contact.html`, because it
carries a form that has to work; every other page is `page.html`.

The lead is the page's Markdown body, so the author writes it in the admin
panel like any other copy. The form and the details around it belong to
`app/services/contact.py`: the topics the form offers, the author's own
address, where they are, how quickly they answer, and the GitHub accounts —
which are read from the published projects rather than written down, so the
page names the accounts the site actually has.

The layout is one column. In the shell the page is framed by a navigator down
the left and a properties panel down the right, and the panel is what the
author's details are for: the column carries the lead and the form and nothing
else. A column that carried its own second column would be a third frame, and
the details would be said twice. The classic chrome has no panel, so the
details sit under the form there.

The form itself fills the column. It is the one thing on the page the reader
uses, and a box that stops short of the edge of its own column reads as a box
that did not fill.

Either way the markup is one partial, `contact/_details.html`, and the facts
are said once. The partial is drawn by the properties panel in the shell and by
the page itself in the classic chrome; the styles differ, the markup does not,
so the two frames cannot drift apart. The panel says the details rather than
the site's own facts on this page — the name, the role and the identifier are
not repeated alongside them.

**The panel is not always on the page.** It is gone below 1180px, and the
reader can collapse it at any width above that. So the column carries a copy
too, and the stylesheet swaps them: the column's copy is hidden whenever the
panel is showing, and comes back whenever the panel is not there — a narrow
window, or a panel the reader has closed. Exactly one of the two is ever on
screen, so the page never says the same thing twice, and a reader on a phone
can still find the address they are about to write to.

A submission is **kept before it is notified**. The table is the inbox and
the email is the notification, so a mail server that is down cannot swallow a
message a reader took the trouble to write. The administrator reads the
messages at `/admin/contact`. A submission that is refused keeps what the
reader typed, so a mistyped address does not cost them the message.

## The Page Transition

Moving between two pages is a movement, not a blink. `base.css` asks the
browser for a cross-document transition, and the shell's content column travels
under its own name while the chrome around it stays where it is.

Where the browser has no View Transition API, the content fades in on its own.
A reader who has asked the system for less motion gets neither.

## The Shell Chrome Controls

Five things the shell chrome can do that the server cannot, all in
`app/static/js/public/shell.js`:

- **Filtering the navigator.** The filter input above the projects narrows the
  entries to the ones whose name matches, and the table of projects in the
  middle of the page at the same time. An active-filter indicator with a clear
  control appears while a query is set; on project views the choice persists
  across reloads, elsewhere it is cleared. A section with nothing left in it is
  hidden with them — except the section that holds the filter, which has to
  stay reachable to be undone. The Navigate group is never narrowed away:
  Home, Posts and Projects are the way back out of a filtered tree.
- **Showing the projects.** The list of projects is shown on the pages about
  the projects, and on any other page only when a focus area is held. Putting
  the filter away brings the whole list back for as long as the page is
  open; a page loaded with no focus area chosen shows none of them.
- **Filtering the inventory.** The same box narrows the rows of the project
  inventory by name, by repository, or by tag.
- **Sorting the inventory.** The `Recent`, `Stars` and `Name` buttons reorder
  the rows that are on the page, reading the order off each row's own data
  attributes. The sort and the filter compose: sorting re-appends the rows
  that survived the filter rather than restoring a full list.
- **Collapsing a side panel.** Either panel can be collapsed from its button
  in the topbar. The choice is stored in `localStorage` under
  `devlog.shell.*` and restored on the next page.
- **Bringing the navigator out.** On a narrow viewport the navigator is a
  drawer. The button at the head of the bar opens and closes it, the scrim
  behind it closes it too, and `Escape` closes it.

All of it is decoration. The navigator, the inventory and the properties panel
are fully usable with none of it, and the controls are inert when the chrome
they act on is not on the page.

## The Reference Treatment

The shell was drawn against a reference portfolio, and it now wears that
reference's own treatment rather than an approximation of it.

**The scrollbar** is thin, with a transparent track and a thumb that is inset
by `background-clip: content-box`, so it reads as a hairline beside the
column rather than as a bar. `scrollbar-width: thin` carries the Firefox
half of it; the webkit rules carry the rest.

**The navigation highlights instead of underlining.** The global rule
underlines a link on hover, which is right for prose and wrong for a
workspace: the shell's top-bar links, navigator entries, toolbar chips,
buttons, properties-panel links and status-bar links are exempt. The
exemption is scoped to `.public-shell` on purpose — `a:where(...):hover`
computes to specificity (0,1,1), so a bare `text-decoration: none` would lose
to it and the underline would stay.

**The chips** are the reference's: a bordered pill that takes a faint tint of
the accent when it is active, and a visible focus ring. The sort buttons and
the toolbar's chips share the shape. The Lucid skin's filled tag chip is the
one chip with two sizes: 26px on a pointer and 44px on a finger. A row of
them on a desktop is read rather than tapped, and at the house target the row
of chips became the loudest thing on the page; on a phone the target is the
house target.

**`::selection`** is a tint of the accent over the text colour, and the body is
font-smoothed, so the text does not look heavier on one platform than another.

**The feed link** in the bottom-right corner of the status bar is the glyph
alone. The word beside it was redundant — the glyph is a link to an Atom
feed and the link carries an accessible name.

**The frame paints early.** The shell's frame — the navbar, the toolbar, the
three columns, the panels and the fixed status bar — is declared in
`critical.css` as well as in `shell.css`, so a shell page paints its chrome
before the deferred stylesheet arrives. The two copies must be kept in step.

**The column wears a light, not a pattern.** The shell wears the reference's
own ground — a cool wash from the upper right and a warm one from the upper
left, both so faint they read as a light in the room rather than as a
pattern:

```css
background:
    radial-gradient(1250px 780px at 88% -10%, var(--glow-cool), transparent 66%),
    radial-gradient(900px 700px at 2% 0%, var(--glow-warm), transparent 62%),
    var(--ground);
```

`--glow-cool` and `--glow-warm` are static tokens in `base.css`, declared for
a dark surface and a light one — a faint glow over near-white reads as nothing
at all. `--ground` is the page's own gradient, declared once in `base.css` and
used as the last layer of the shell's ground, so the two stylesheets do not
each carry a copy of the same gradient.

This replaces the blueprint grid the site used to wear: the grid was a
pattern laid over the page, and the shell's column is a document, not a
blueprint. The shell therefore switches the theme's backdrop layer off
(`.public-shell::after { display: none }`) — the grid was hidden there before
by an opaque column, and a bare column lets it through. The classic layout
keeps the backdrop it has always worn.

## The Pixel Skin

The shell offers fifteen skins, chosen by the `site_skin` column on
`SiteSettings` and set in the admin beside the site layout.

| Skin | Shape |
|---|---|
| `glass` | frosted panes, hairline edges, rounded corners, soft shadows, stroked icons, eased motion |
| `pixel` | opaque panes, two-pixel edges, cut corners, block shadows, sprite icons, stepped motion |
| `pixel-horizon` | the pixel chrome plus an illustrated twilight game-world backdrop |
| `lucid` | the cybrcore design system: one monospaced face, cut corners, hairline frames, a lit ground |
| `aurora` | a deep indigo ground lit by three washes, glass panes, soft corners, three voices |
| `ember` | a warm copper ground on deep espresso, matte plates, straight-edged drafting marks |
| `cobalt` | azure on midnight navy, tinted laminate panes, a blueprint grid ruled under the window |
| `basalt` | machine green on carbon, smoked graphite panes, a woven twill ground, exploded marks |
| `meridian` | a petrol ground with one warm gold wash, glass panes with a warm seam, marks drawn twice over |
| `glacier` | an abyss-blue ground under three cold washes, glass panes with a cold seam, marks drawn twice — once hard, once an echo |
| `cardinal` | a blackened oxblood ground under one hot red wash, glass panes with a hot seam, marks drawn as a sleeve with the filament inside it |
| `verdant` | a deep pine ground under one living green wash, glass panes with a green seam, marks drawn as a trace that ends in a pad |
| `citron` | a warm ink-black ground under a wash of citron and a second ink of vermilion, the chrome printed as opaque card, marks printed twice by two plates that do not line up |
| `tidemark` | a tide-water teal ground ruled with a chart grid, bone paper for the light scheme, matte panels, a tide line under the top bar, marks cut at the waterline into two inks |
| `bindery` | a near-black morocco ground blind-tooled with a grey lattice, cool laid paper for the light scheme, opaque boards, a headband of silver and azure under the top bar that runs out to nothing, marks cut by a tide line into two inks |

`glass` remains the default and is the chrome the site has worn since the
shell was built. The other fourteen are opt-in; Pixel Horizon reuses the pixel
skin's sprite and adds `pixel-horizon.css` only for that choice, and Lucid,
Aurora, Ember, Cobalt, Basalt, Meridian, Glacier, Cardinal, Verdant, Citron,
Tidemark and Bindery are systems of their own rather than variations on the pixel
chrome.

**A skin is a sheet, not a theme.** A theme is a palette: it can change what
colour the chrome is, and nothing else. The shape of the chrome — whether a
corner is cut or rounded, whether a pane is blurred or opaque, whether a
hover eases or switches — is a different question, and it needs a different
mechanism. `app/static/css/pixel.css` is that mechanism, and it is loaded
only when the site is wearing the skin.

Three properties hold the shared pixel sheet in place; Pixel Horizon's
additional background sheet follows the same first-paint rule.

**The sheets are render-blocking.** Every other public sheet is loaded deferred
(`media="print"`, switched to `all` when it arrives), and a deferred sheet
is not in force at the first paint. The pixel skin's sheet is loaded with
`media="screen"`; Pixel Horizon's extra background sheet is also loaded with
`media="screen"`, and Lucid's, Aurora's, Ember's, Cobalt's, Basalt's, Meridian's,
Glacier's, Cardinal's, Verdant's, Citron's, Tidemark's and Bindery's sheets are loaded
the same way, so no style flashes in after the
page paints.

**The skin sheets follow the shell in the cascade.** A stylesheet's place
in the cascade is its place in the document, not the order it happens to
arrive in. The shared `pixel.css` follows `shell.css`; Pixel Horizon's
optional background sheet is linked immediately after `pixel.css`, and
`lucid.css`, `aurora.css`, `ember.css`, `cobalt.css`, `basalt.css`,
`meridian.css`, `glacier.css`, `cardinal.css`, `verdant.css`,
`citron.css`, `tidemark.css` and `bindery.css` follow `shell.css` in their own right.

**Every rule is scoped to the shell skin it dresses.** The shared sheet is
scoped under `.public-shell.pixel-skin`; Pixel Horizon's extra background
rule is scoped under `.public-shell.pixel-skin.pixel-horizon-skin`; Lucid's
sheet is scoped under `.public-shell.lucid-skin`, Aurora's under
`.public-shell.aurora-skin`, Ember's under `.public-shell.ember-skin` and
Cobalt's under `.public-shell.cobalt-skin`, Basalt's under
`.public-shell.basalt-skin`, Meridian's under `.public-shell.meridian-skin`,
Glacier's under `.public-shell.glacier-skin`, Cardinal's under
`.public-shell.cardinal-skin`, Verdant's under `.public-shell.verdant-skin`
and Citron's under `.public-shell.citron-skin`, Tidemark's under
`.public-shell.tidemark-skin` and Bindery's under `.public-shell.bindery-skin`.
The classic layout is the blog's
own chrome and is not the skin's business.

The skin changes the chrome's materials rather than restyling it rule by
rule, wherever it can. The glass tokens and the radius tokens are given hard
values under the skin — an opaque pane, no blur, no radius — and every panel
built out of them follows without a rule of its own. What the tokens cannot
reach is named explicitly: the radii the stylesheets declare with a literal
`4px`, the circles, the glow rings, the command palette's blur and its two
soft shadows.

Two blanket rules state the skin's premises: nothing in it is round, and
nothing in it eases. Both are marked `!important`, because in this skin the
shape is not a suggestion.

The skin's faces — **Pixelify Sans** for the display type and **Silkscreen**
for the shell's small labels — are declared in the skin's sheet rather than
in `base.css`, so a reader who does not wear the skin never fetches them.
They are not in the font registry either: they are part of the skin, not a
choice about the body text. The prose keeps the site's own face, because the
prose's typography belongs to `base.css` alone and a body set in an
eight-pixel bitmap is unreadable.

The glyphs are drawn by hand on a sixteen-by-sixteen grid, with integer
coordinates and `shape-rendering="crispEdges"`, and they are shown at
sixteen pixels and at no other size. The sprite is inline
(`app/templates/shell/_pixel_icons.html`) rather than a file, because the
navigator draws forty-one glyphs on one page. The GitHub mark and the RSS
mark are brand marks and keep their own shapes.

Two palettes were drawn for the skin: **Pixel Noir** (dark) and **Pixel
Paper** (light), in `app/themes/bundled/`.

## The Lucid Skin

`lucid` dresses the shell in the cybrcore design system
(<https://github.com/cybrcore/cybrcore>): a near-black ground lit from
behind, one monospaced typeface, hairline frames instead of shadows, and
corners cut at forty-five degrees rather than rounded.

It is a different thing from the two pixel choices, and the difference is
worth stating. The pixel skin is a *rendering* of the shell's chrome in
whole pixels; Lucid is a *design system* the chrome wears. Where the pixel
skin speaks in theme tokens and lets the theme decide every colour, Lucid
brings its own palette — the cybrcore one — the way Pixel Horizon brings
its own twilight one. The **Lucid** and **Lucid Light** themes carry the
same palette for the pages the shell does not dress.

**The ground is a place.** The skin's ground is the Shinjuku wallpaper from
[cybrpapers](<https://github.com/cybrcore/cybrpapers/tree/main/wallpapers/shinjuku>):
a night city, nearly black, with a cold blue glow off the top left and a
red one low down on the right. The dark theme shows the city itself. The
light theme lays a sheet of paper over it and keeps the ghost, because a
night city read through paper is a ghost of one — and the paper is laid over
the wallpaper rather than the other way round, so the two grounds are the
same picture at two strengths. The chrome is a film over that, so the light
behind the panes is the light of the place.

Five things are the system's, and the sheet states each of them:

| | |
|---|---|
| The palette | eleven base colours, each with three tiers, on a ground that is nearly black but never pure black |
| The notch | corners are cut, never rounded; four sizes, chosen by the scale of the thing being cut |
| The frame | depth comes from a transparent stack over a lit ground, never from a shadow |
| The type | one typeface for everything; the site's font choice does not reach inside the skin |
| The motion | little, and never eased — a state changes, it does not perform |

**The palette is published.** Every colour the skin paints is a value from
[cybrcolors](https://github.com/cybrcore/cybrcolors) — eleven base
colours, each published in three tiers — or a documented mix of two of
them. The palette names no white at all: its white is `#898D99`, a mid
grey, and that is the colour prose is drawn in, with the ink ladder
running down from there to its metal `#4D5A80`. The categories take the
base tier of their own colour, because a category is a mark and a mark
carries the colour itself; where a category is read as text rather than
filled, the light scheme deepens it to the published middle tier. The one
exception is the paper the light theme is written on: the palette
publishes nothing lighter than a mid grey, and a reading surface has to be
paper, so the paper surfaces are named and documented as exceptions rather
than dressed up as palette values.

**The tiers are translucent.** This is the part that decides whether the
skin reads as glass or as paint. A tier is not a darker colour; it is the
colour laid over the light behind it — the middle tier the base colour at
forty per cent, the dark tier at twenty. The opaque hex values published in
[cybrcolors](https://github.com/cybrcore/cybrcolors) are the same colours
read against the ground, and that is exactly what these mixes land on when
they sit on it. Over the wallpaper they let it through, which is the whole
point of the transparency stack. The chrome's panes are a black film at
forty-two per cent over the lit ground — a little under half — so the bloom
behind the chrome is the bloom you see. A heavier film is a sheet laid over
the light rather than a film on it, and a pane drawn as a slab of colour is a
pane that has stopped being glass.

**The lines come in three kinds.** The frame is the primary colour at full
strength — in the reference builds it is one unbroken line of the primary,
and it is the loudest line on the page. The edge is the same line held back
to fifty-eight per cent: it is the outline of a control, and a row of them
has to stay legible without becoming a row of shouting. The rule is a seam
inside a panel, present and quiet. A neutral seam — the edge of one panel
against its neighbour — is none of these; it is `var(--border)`, and it
stays neutral.

The site's rule is that no left edge carries a colour *on its own*. It is a
rule about the one-sided edge and not about the colour: a coloured edge
that is one side of a **complete** outline is a card, a panel or a frame,
and a frame is not a callout. The accent therefore only ever draws the
whole outline of an element.

**The notch follows the scale of the thing it cuts.** Large for the frame
and the overlays, medium for the controls — the buttons, the tabs, the nav
items — small for the rows and the icon-only controls, extra small for the
tags. A content element is cut at the top-left and the bottom-right, and the
directional variants cut one side only, so that a row of elements carries
one continuous cut down its edge. The brand block in the top bar takes the
bottom-right cut, the way the reference gives the leftmost block of its own
top bar.

**The frame is cut on all four corners.** This is the one place the frame
breaks with the convention above, and it is the reference that breaks it:
the measured builds show a forty-five degree chamfer at the top left, the
top right, the bottom left and the bottom right, each of them thirteen or
fourteen pixels across. The cut is also *drawn* — the reference's frame
carries its chamfer as a line of the primary colour, so a corner that is
merely absent is a corner that has been dropped. The frame therefore draws
its four straight edges as a border and its four cuts as a gradient in each
corner, with the clip taking away the half of each gradient that falls
outside the frame.

**The panels are outlined.** The reference outlines its panels in the primary
colour, and a panel with no outline is not a panel — it is a region of the
page. Its inner panels are drawn **all the way round**, with square
corners: only the window frame around them is cut. Each panel is therefore
a box, and the line between a panel and the article is that panel's own
edge rather than a rule down the article's side. The article column closes
the frame at the top and the bottom and carries nothing else, so the
horizontal line runs the whole width of the window whether the panels
beside it are there or not.

**The pages are drawn after the reference.** A post and a project are boxes
in the primary colour, and their interiors are the ground rather than a
fill — a box filled with paint is a lid rather than a window. The head of a
box is a row: the name on the left in the primary colour, the metadata at
the end of it in the caption role, and the count in the secondary. A post
with no picture has no picture band either — the placeholder mark is a
decoration, and the reference's entries carry none of it — so the panel
opens with its name. A project's title block is a header rather than a
table: the reference draws a project's facts as one dim line, and a grid of
cells turns a title block into a spreadsheet.

**A name drawn over a picture needs a plate.** A post that has a cover
keeps its picture band, and the title is drawn over the picture. Text over
a photograph is text over whatever happens to be behind it, so the band
under the name is a scrim — the ground's own colour laid over the cover,
strong at the foot and gone by the top — and the name sits on the ground
itself within that scrim. The scrim follows the scheme, so it is dark on
the dark ground and light on paper. The name is also stated once: the
breadcrumb above the article does not repeat it, because the page says the
name of a post one time.

**The filter row is a row of labels.** Each filter is a bare label with a
small mark in front of it — the glyph of the category the filter stands
for, drawn in that category's colour — and a chosen filter inverts onto
its own colour. Seven outlined chips are seven little frames, and that is
nothing like the reference.

**The marks are drawn by the skin.** The chrome's glyphs come from a sprite
of the skin's own, `shell/_lucid_icons.html`, drawn on a twenty-four
pixel grid with square caps, mitred joins and no rounded corner anywhere.
The reference's marks are thin strokes, and a mark borrowed from another
skin brings another system's geometry with it, so the frame stops reading
as one thing. The navigator's groups, the toolbar's filters and the
chrome's own buttons all take their mark from that one sprite.

The roles carry meaning. Red asks for attention and is the only colour that
marks the active state; cyan is the second voice, green the third; blue is
held back for hover so that it never competes with the three. The selected
state is inverted everywhere — black on the role colour — and the headings
of an article cycle through the triad, red then cyan then green. The
scrollbar is thin and coloured to the primary, and it is the one rounded
thing the base sheet draws that the skin squares off.

The console stands on the ground rather than filling it. The shell carries a
ten-pixel margin on a wide viewport and the frame is drawn inside it, so the
light behind the chrome can be seen and the frame reads as a panel with a
corner cut out of it rather than as a hairline at the edge of the window.
Below the breakpoint the margin goes, because a console with a margin around
it would be a console that is half off the screen.

The chrome inside the frame keeps clear of the frame's own cut. The frame
is drawn on the shell itself and it chamfers its corners, so the rows that
sit inside it begin beyond the chamfer: `--lucid-clearance` is the notch
plus eight pixels, and the brand block, the toolbar and the status bar all
start there. A brand mark that sits under the cut has its corner sliced
off by the frame, which reads as a mistake rather than as depth.

The frame is one element drawn over the whole window rather than a border on
the chrome, and that has a consequence worth recording: the element that
carries it is the same element the page's backdrop is painted on, so the
skin clears the backdrop's tint and its mask and leaves only the frame.

## The Aurora Skin

`aurora` dresses the shell as modern software: a deep ground lit from
behind by an aurora, glass that carries the light through it, soft corners,
and three voices of type. It is the skin for a blog that wants to look like
a product.

It is the most restrained of the skins, and the restraint is the point.
Glass frosts a picture behind it, Pixel paints a backdrop, Lucid hangs a
photograph behind the chrome — Aurora paints no picture at all. It lays
three soft washes (violet, magenta, rose) over a deep indigo ground, and
the chrome is glass laid over that. The colour is in the room rather than
on the furniture, and it shifts across the window the way a real one does.

**The skin carries its own palette.** Every colour it paints is one of its
own — the deep indigo ground, the violet that leads, the magenta and the
rose of the washes, and a jade, an amber and an indigo for the categories
— and both schemes are in the sheet, so the skin is a complete design
system in two grounds rather than a recolouring of the active theme. The
categories take Aurora's own hues, not the site's GitHub colours, which
stay on the classic layout.

**One gradient, used sparingly.** The aurora gradient — violet to rose — is
the brand mark, the primary button, the chosen chip and the rule under a
heading. It is never a fill behind a paragraph of text, and the readable
ink is always the plain ink of the ground.

**Three voices.** The interface is set in Inter, the display headings in
Space Grotesk, and the code in JetBrains Mono. All three are already
self-hosted in `app/static/fonts/` and already declared in `base.css`, so
the skin costs no extra font request. Lucid has one typeface because its
system has one; a blog has a heading, a paragraph and a code block, and
each of those wants a different voice.

**Soft corners, on the site's scale.** Every radius is held to six pixels
or less — six for a panel, four for a control, three for a tag. Aurora
does not cut its corners and does not block them, and it never softens
them past the scale the site has always used.

**The marks are the skin's own.** `shell/_aurora_icons.html` holds a
sprite drawn by hand on a twenty-four pixel grid with round caps and round
joins — the soft end of the site's skins, where Lucid's are square and the
pixel set's are whole blocks. A circular lens, a circle-based user, a
globe for the web category, a hex nut for tooling.

**A missing cover is a fact about the post.** A post that has a picture
keeps a band, and the title sits on the page's own ground so that it reads
over the photograph in either scheme. A post with no picture is not given
an empty band with a grey placeholder standing in it: its head becomes a
panel of its own — the name, the facts, and a rule of light along the top.

## The Ember Skin

`ember` dresses the shell as an instrument: warm copper and brass on a deep
espresso ground, matte plates cut against that ground rather than laid over
it, and marks drawn the way a draughtsman draws them. It is the skin for a
tech blog that wants to look expensive, and for a product demo that wants to
look like the product.

It is the warmest of the skins, and the warmth is the point. Glass is blue
frost, Pixel is green phosphor, Lucid is cyan circuitry, Aurora is violet
light — Ember is a fire seen through a window. The ground is espresso, the
accent is copper, and the panes are opaque, so the chrome reads as a set of
milled plates on that ground rather than as glass laid over it.

**The skin carries its own palette.** Every colour it paints is one of its
own — the espresso ground, the ember that leads, the brass and gold of the
accents, a garnet, a rust, a verdigris and a steel for the categories — and
both schemes are in the sheet, so the skin is a complete design system in
two grounds rather than a recolouring of the active theme. The categories
take Ember's own hues, not the site's GitHub colours.

**Matte, not glass.** This is the sheet's largest departure from the site's
other skins: `--glass-surface` is given the plate colour and `--glass-blur`
is `none`, so every pane built out of those tokens becomes an opaque plate
without a rule of its own. The plates still have their edges and their
shadows — a hairline of bronze and a soft drop — but no light comes through
them.

**Flat, not gradient.** The accent is a flat fill, the plates are flat
fills, and the one gradient in the sheet is the scrim that fades a post's
cover photograph into the ground.

**Three voices.** The interface is set in IBM Plex Sans, the display
headings in Spline Sans Mono, and the code in JetBrains Mono. All three are
already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin costs no extra font request.

**Tight corners, on the site's scale.** Every radius is held to four pixels
or less — four for a plate, two for a control and two for a mark — and the
brand mark is cut at a single corner with a five-pixel chamfer, the way a
plate of metal is cut.

**The marks are the skin's own.** `shell/_ember_icons.html` holds a sprite
drawn by hand on a twenty-four pixel grid with butt caps and mitred joins —
the squared end of the site's skins, where Aurora's are round and the pixel
set's are whole blocks. A compass for the navigator's group heading, a
folder for a collection, a drafting chevron for the tree.

## The Cobalt Skin

`cobalt` dresses the shell as a drafting table: azure and cobalt blue on a
midnight-navy ground, panes of tinted laminate laid over that ground, and a
fine blueprint grid ruled under the whole window. It is the skin for a tech
blog that wants to read as instrumentation, and for a product demo that
wants to look like the product being measured.

It is the site's blue skin, and the blue is the point. Glass is blue frost,
Aurora is violet light, Ember is copper — Cobalt is the one that takes a
single hue and carries it through the whole chrome. The ground is midnight
navy, the accent is azure, and the panes are tinted rather than neutral, so
the chrome reads as one blue system rather than as glass laid over a
coloured page.

**The skin carries its own palette.** Every colour it paints is one of its
own — the midnight ground, the azure that leads, the teal counter-glow and
a set of category hues — and both schemes are in the sheet, so the skin is a
complete design system in two grounds rather than a recolouring of the
active theme. The categories take Cobalt's own hues, not the site's GitHub
colours.

**The grid is the signature.** The other skins paint their grounds with
light alone — washes, glows, grain, a wallpaper. Cobalt rules the navy
like a drafting table: a fine blueprint grid runs under the whole window,
with an azure wash above it and a teal counter-glow below. The grid is
light, never a picture, and never behind a paragraph of text.

**Tinted, not neutral.** This is the sheet's material. `--glass-surface` is
the panel colour held back to seventy-eight per cent, and `--glass-blur` is
a blur that also saturates, so the pane keeps a film of the site's own
azure rather than frosting whatever is behind it. The seam between two
panes is a hairline of azure rather than a frozen one. Glass and Aurora
carry light through a neutral film and Ember has no film at all; Cobalt's
film is tinted.

**Three voices.** The interface is set in Atkinson Hyperlegible, the display
headings in Cascadia Code, and the code in Fira Code. All three are
already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin costs no extra font request.

**Tight corners, on the site's scale.** Every radius is held to the site's
reference scale — three, four and six pixels, and one for a mark. The brand
mark is a flat plate of azure with the ground's ink on it, and it is the
only place in the chrome where the accent is at full strength.

**The marks are the skin's own.** `shell/_cobalt_icons.html` holds a
sprite drawn by hand on a twenty-four pixel grid as solid filled
silhouettes: no strokes, no round caps, no primitives beyond paths. A
compass for the navigator's group heading, a folder for a collection, a
chevron for the tree.

## The Basalt Skin

`basalt` dresses the shell as a piece of basalt: a carbon-black ground under
a woven twill, chrome of smoked graphite laid over it, and one machine-green
signal that the reader can act on. It is the skin for a tech blog that
wants to read as an instrument, and for a product demo that wants to look
like the product being built.

It is the site's darkest skin and the only one with a texture rather than a
light. Glass is frost, Aurora is violet light, Ember is copper, Cobalt is
blue — Basalt is the one whose ground is a *material*: two crossing diagonal
repeats cut into a carbon panel, with a green bloom above it and a steel
bloom below.

**The skin carries its own palette.** Every colour it paints is one of its
own — the carbon ground, the machine green that leads, the workshop-floor hues
its categories take — and both schemes are in the sheet, so the skin is a
complete design system in two grounds rather than a recolouring of the
active theme.

**The twill is the signature.** The other skins paint their grounds with
light alone — washes, glows, grain, a ruled grid, a wallpaper. Basalt
weaves the ground instead: a carbon twill built in CSS out of two crossing
diagonal repeats. The weave is a texture in the light rather than a picture,
and it is never behind a paragraph of text.

**Smoked, not tinted.** This is the sheet's material, and it is the one
the house did not have. Glass frosts what is behind it in a neutral grey;
Aurora carries violet and rose through a film; Cobalt's film saturates the
blue behind it; Ember has no film at all. Basalt's film is graphite smoked
over the weave and its blur *takes the colour out* — `--glass-blur` carries
a `saturate(86%)` — so the carbon behind a pane arrives greyed and cool.
The seam between two panes is a hairline of mill-finished steel rather than
a coloured one.

**One voice.** The whole chrome is a single monospaced face — IBM Plex
Mono, set as a machine stencil: small caps, widely tracked, on every label,
every heading and every value in the properties panel. The reading column
is left to the house, because a paragraph is the house's to set. No other
skin wears this face, so Basalt cannot be mistaken for a variation on one
that does.

**Tight corners, on the site's scale.** Every radius is held to the site's
reference scale — three, four and six pixels, and one for a mark. The brand
mark is a milled plate of the signal with the ground's ink on it: a hard
lower edge and no bloom, because a machine part does not glow.

**The marks are the skin's own.** `shell/_basalt_icons.html` holds a
sprite drawn by hand on a twenty-four pixel grid as **exploded
assemblies**: a machine part taken apart into two to five solid
straight-edged pieces, with air between them. No strokes, no round caps, no
curves and no primitives beyond paths — so the marks are a different
vocabulary from every sprite the house already has. The GitHub mark is the
one exception: a brand's logo is not a skin's to reinvent, so Basalt carries
the same filled Octocat the other skins draw.

## The Meridian Skin

`meridian` dresses the shell as a piece of hardware with a light on it: a
deep petrol ground, one warm sun in the corner of the room, cold water
everywhere else, and chrome made of glass that carries the light through
it. It is the skin for a tech blog that wants to look expensive without
looking loud, and for a product demo that should read as the product
being built.

It borrows Aurora's grammar and none of its colour. Aurora puts three
washes of violet over an indigo ground and lets the colour be the room;
Meridian puts one warm wash of gold against a cold sea of teal and lets
the *warmth* be the room. The gradient runs gold to aqua to seafoam — a
sunrise over water — where Aurora's runs violet to magenta to rose.

**The skin carries its own palette.** Every colour it paints is one of its
own — the petrol ground, the aqua that leads, the gold that warms, the
seven category hues — and both schemes are in the sheet, so it is a
complete design system in two grounds rather than a recolouring of the
active theme.

**A shape is a shape twice over.** Every mark in the sprite is drawn as a
faint fill of its own colour with a firm outline over it, and an open line
is only ever a line. Aurora's marks are pure stroke, Cobalt's are solid
silhouettes, Ember's are drafted and Basalt's are parts taken apart, so
the duotone grammar is the skin's own.

**The seam along the top of a pane is warm.** The house lights the top
edge of a sheet of glass with neutral white; here it is gold, faintly,
because the light in this room comes from a sun in the corner and a pane
knows where the sun is. The `--glass-lip` stays neutral, because the
navigator and the properties panel use that token as a shadow down a side.

**One gradient, used sparingly.** The Meridian gradient is the brand mark,
the primary button, the chosen chip and the subscribe button. It is never
a fill behind a paragraph of text, and the readable ink over it is always
the plain ink of the ground — dark on the bright sunrise of the dark
ground, white on the deep water of the light one.

**Three voices, all the site's own.** IBM Plex Sans for the interface,
Cascadia Code for the display headings and JetBrains Mono for the code,
all three already self-hosted in `app/static/fonts/` and already declared
in `base.css`, so the skin costs no extra font request.

## The Glacier Skin

`glacier` dresses the shell as a pane of blue ice: an abyss-blue ground
with the light coming through it from somewhere above and behind, glass
panes that carry that light on to the reader, a cold seam along their top
edge, and marks drawn as a line and its own echo. It is the skin for a
tech blog that wants to look cold and expensive rather than warm, and for
a product demo that should read as a piece of software on a dark desk.

It borrows Aurora's grammar and none of its colour. Aurora lays violet,
magenta and rose over an indigo ground and lets the colour be the room;
Glacier lays frost, ice and melt over an abyss-blue ground and lets the
cold be the room. The gradient runs frost to ice to melt — light coming
through a block of ice — where Aurora's runs violet to magenta to rose.

**The skin carries its own palette.** Every colour it paints is one of its
own — the abyss ground, the ice that leads, the melt that cools and the
seven category hues — and both schemes are in the sheet, so it is a
complete design system in two grounds rather than a recolouring of the
active theme.

**A mark is a line and its echo.** Every glyph in the sprite is drawn
twice: once hard, and once a pixel and a fraction away and fainter, the
way a prism splits a single line into two. Aurora's marks are pure
stroke, Cobalt's are solid silhouettes, Ember's are drafted, Basalt's are
parts taken apart and Meridian's are duotone, so the doubled-line
grammar is the skin's own.

**The seam along the top of a pane is cold.** The house lights the top
edge of a sheet of glass with neutral white; here it is frost, faintly,
because the light in this room comes through ice and a pane knows what is
on the other side of it. The `--glass-lip` stays neutral, because the
navigator and the properties panel use that token as a shadow down a side.

**One gradient, used sparingly.** The Glacier gradient is the brand mark,
the primary button, the chosen chip and the subscribe button. It is never
a fill behind a paragraph of text, and the readable ink over it is always
the plain ink of the ground — near-black on the bright ice of the dark
ground, white on the deep water of the light one. Each scheme keeps the
gradient inside one brightness band, so a single ink clears the contrast
floor on every stop of it.

**Three voices, all the site's own.** Space Grotesk for the interface,
Cascadia Code for the display headings and Fira Code for the code, all
three already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin costs no extra font request.

## The Cardinal Skin

`cardinal` dresses the shell as a piece of red hardware: a blackened
oxblood ground with a hot wash of cardinal red behind it, glass panes that
carry that light on to the reader, a hot seam along their top edge, and
marks drawn as a line inside a line. It is the skin for a tech blog that
wants to look warm and expensive rather than cold, and for a product demo
that should read as a piece of hardware with the lights on.

**The room is dark and the red is loud.** A contrast pass took the
ground down to a blackened oxblood that is very nearly black, and the ink
up to a near-white, and it brought the seam, the borders and the glass
further out of the ground, so the red is the only bright thing on the page.
The washes were lifted to match the black, so the light in the room
survives it. The light ground keeps its
paper — it is still paper — but its inks, its borders and its category
colours are deeper than they were, and the gradient there is a deep wine
rather than a wash.

It borrows Aurora's grammar and none of its colour. Aurora lays violet,
magenta and rose over an indigo ground and lets the colour be the room;
Cardinal lays one hot wash of cardinal red over an oxblood ground and lets
the heat be the room. The gradient runs from the brightest red through the
signal to the deep scarlet, which is a current doing something, where
Aurora's is a sky doing something.

**The skin carries its own palette.** Every colour it paints is one of its
own — the oxblood ground, the red that leads, the scarlet that deepens and
the seven category hues — and both schemes are in the sheet, so it is a
complete design system in two grounds rather than a recolouring of the
active theme.

**A mark is a line inside a line.** Every glyph in the sprite is drawn
twice in the same place: once as a sleeve, a stroke of some weight taken
down to a fraction of its opacity, and once as the filament inside it, a
hairline at full strength. The reader sees the casing and the current at
once, in one mark. Aurora's marks are pure stroke, Cobalt's are solid
silhouettes, Ember's are drafted, Basalt's are parts taken apart,
Meridian's are a faint fill under a firm outline and Glacier's are a line
and the echo of that line, so the conduit grammar is the skin's own.

**The seam along the top of a pane is hot.** The house lights the top edge
of a sheet of glass with neutral white; here it is the red of the ground's
own light, faintly, because this room is lit from behind and a pane knows
it. The `--glass-lip` stays neutral, because the navigator and the
properties panel use that token as a shadow down a side.

**One gradient, used sparingly.** The Cardinal gradient is the brand mark,
the primary button, the chosen chip and the subscribe button. It is never
a fill behind a paragraph of text, and the readable ink over it is always
the plain ink of the ground — near-black on the hot gradient of the dark
ground, white on the deepened gradient of the light one. Each scheme keeps
the gradient inside one brightness band, so a single ink clears the
contrast floor on every stop of it.

**Three voices, all the site's own.** IBM Plex Sans for the interface,
Spline Sans Mono for the display headings and Fira Code for the code, all
three already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin adds no extra font request.

## The Verdant Skin

`verdant` dresses the shell as a greenhouse at night: a deep pine ground with
one living wash of green behind it, glass panes that carry that light on to
the reader, a green seam along their top edge, and marks drawn as a trace
on a board that ends in a pad. It is the skin for a tech blog that wants to
look alive and modern rather than cold, and for a product demo that should
read as a board with the lights on.

**The room is dark and the green is loud.** A contrast pass took the
ground down to a pine black that is very nearly black, and the ink up to a
near-white, and it brought the seam, the borders and the glass further out
of the ground, so the green is the only bright thing on the page. The
washes were lifted to match the black, so the light in the room survives
it. The light ground keeps its paper — it
is still paper — but its inks, its borders and its category colours are
deeper than they were, and the gradient there is a deep green rather than a
wash.

It borrows Aurora's grammar and none of its colour. Aurora lays violet,
magenta and rose over an indigo ground and lets the colour be the room;
Verdant lays one living green over a pine ground and lets the growth be the
room. The gradient runs from a young bright leaf through the green to the
deep shade at the root, which is a plant doing something, where Aurora's is
a sky doing something.

**The skin carries its own palette.** Every colour it paints is one of its
own — the pine ground, the green that leads, the moss that deepens and the
seven category hues — and both schemes are in the sheet, so it is a complete
design system in two grounds rather than a recolouring of the active theme.

**A mark is a trace that ends in a pad.** Every glyph in the sprite is drawn
in one weight, in straight runs joined at right angles, and it terminates in
a solid disc — the pad, the way a copper trace ends in a land pad. Aurora's
marks are pure stroke, Cobalt's are solid silhouettes, Ember's are drafted,
Basalt's are parts taken apart, Meridian's are a faint fill under a firm
outline, Glacier's are a line and the echo of that line and Cardinal's are
a sleeve with the filament inside it, so the trace-and-pad grammar is the
skin's own.

**The seam along the top of a pane is green.** The house lights the top edge
of a sheet of glass with neutral white; here it is the green of the ground's
own light, faintly, because this room is lit through leaves and a pane knows
it. The `--glass-lip` stays neutral, because the navigator and the
properties panel use that token as a shadow down a side.

**One gradient, used sparingly.** The Verdant gradient is the brand mark, the
primary button, the chosen chip and the subscribe button. It is never a fill
behind a paragraph of text, and the readable ink over it is always the plain
ink of the ground — near-black on the bright gradient of the dark ground,
white on the deepened gradient of the light one. Each scheme keeps the
gradient inside one brightness band, so a single ink clears the contrast
floor on every stop of it.

**Three voices, all the site's own.** Space Grotesk for the interface,
Spline Sans Mono for the display headings and JetBrains Mono for the code,
all three already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin adds no extra font request.

## The Citron Skin

`citron` dresses the shell as a two-colour letterpress: a warm ink-black
ground washed with citron and with a second ink of vermilion, chrome
printed as an opaque card rather than a pane of glass, and every mark
printed twice by two plates that do not line up. It
is the skin for a blog that wants to look set in type rather than lit by
software.

**The room is dark and the ink is loud.** The dark ground is a warm
ink-black very nearly black, and the ink on it is a citron yellow:
12.24:1 on the ground and 11.04:1 on the card, measured rather than
estimated. The light ground is citron-tinted bone paper with the deep
ink as its lead ink and a deep vermilion as its second, and its accent
text measures 6.65:1 on the paper and 7.39:1 on the card.

**Two inks, and the second is a different colour.** A press has two inks
and the misregistration between them is the whole point. The lead ink is
whichever reads on the current ground; the second ink is the other. The
category tier in each scheme is built to avoid the second ink's hue,
because the filter chip's mark wears the category colour as its lead
plate and the second ink as its second plate, and a collision would read
as one blurred mark.

**A mark is two plates that do not line up.** Every glyph in the sprite is
the same geometry printed twice: the lead plate in the lead ink, and a
second plate offset 2.1 units down and to the right in the second ink. The
second plate is a different hue rather than a darker one, so the mark
reads as misregistration rather than as a drop shadow — a shadow is the
same colour and darker — and it is not Glacier's echo, which is the same
colour and paler. No other skin prints in two inks. The geometry is
authored once, in `<defs>`, and each symbol draws it with two `<use>`
elements.

**The chrome is printed card, not glass.** The skin gives the house's
glass tokens hard values — `--glass-surface` is the card and
`--glass-blur` is `none` — and leaves the rules that consume them alone,
so the panes are opaque sheets of stock and the top edge is the die's
pressed-in shadow rather than a lit rim.

**One gradient, inside the lead ink.** The gradient runs from the lead
ink's bright form through the lead to its deep form, and it is used four
times: the brand mark, the primary button, the chosen chip and the
subscribe button. It is never a fill behind a paragraph of text, and it
cannot span two inks, because a fill that does cannot carry one readable
text colour at both ends.

**Three voices, all the site's own.** IBM Plex Sans for the interface,
Meslo for the display headings and JetBrains Mono for the code, all three
already self-hosted in `app/static/fonts/` and already declared in
`base.css`, so the skin adds no extra font request.

## The Tidemark Skin

`tidemark` dresses the shell as a marine survey sheet: a tide-water teal
ground with a chart grid ruled over it, bone paper for the light scheme,
matte panels instead of panes of glass, and every mark cut at the
waterline so that one shape prints in two inks. It is the skin for a blog
that wants to look like it was surveyed rather than lit.

**The room is dark and the ink is foam.** The dark ground is a deep
tide-water teal, `#04191D`, and the ink on it is a sea-foam mint,
`#5FE3C4`, which measures 11.42:1 on the ground and 10.05:1 on the
panel. The light ground is bone paper, `#EDF3F1`, ruled in the deep ink
itself, and its readable accent is a deep aqua, `#0A5C68`, at 6.81:1 on
the paper and 7.34:1 on the panel.

**The chart is ruled, in both directions.** A 32-pixel grid lies over the
whole ground, drawn in two linear gradients and carried by the
`--tm-grid` token so that each scheme rules its own — faintly in the
lead on the deep water, faintly in the ink on the paper. Three radial
washes sit under the ruling: foam in one corner, the water's own colour
at the far side, and a deep wash under the page. There is no picture.

**A mark is cut at the waterline.** Every glyph in the sprite is one
geometry drawn twice: the upper half in the lead ink, the lower half in
the water's colour, each half clipped by its own `<clipPath>`. The same
shape in the same place in two inks, so the mark reads as one drawing
half dry and half wet — which is neither a shadow, nor an echo, nor a
misregistered plate, and no other skin cuts its marks. The geometry is
authored once, in `<defs>`, and each symbol draws it with two `<use>`
elements.

**The chrome is a panel, not glass.** The skin gives the house's glass
tokens hard values — `--glass-surface` is the panel and `--glass-blur` is
`none` — and leaves the rules that consume them alone, so the panes are
opaque panels of stock framed by a hairline. The one ornament is a tide
line painted into the lower border of the top bar, and a two-tone gauge
square at the head of the navigator and the properties panel.

**The second ink is a plate colour, and says so.** The wet ink measures
4.79:1 on the dark ground and 4.21:1 on the dark panel, and 3.16:1 on the
light paper and 3.41:1 on the light panel — below the floor for a word,
above the floor for a mark, because it paints the lower half of a glyph
and never a letter. A state badge is read as a word, so the state tier
takes its own colours rather than the wet ink.

**Measured on the rendered page, in both grounds.** The lowest contrast
any text reached on the home page and the projects page was 4.89:1 in
the dark and 5.14:1 in the light. The four state badges measure 6.59:1,
6.69:1, 5.00:1 and 8.06:1 on the dark panel and 6.08:1, 6.10:1, 6.49:1
and 6.93:1 on the light one. The gradient carries the ink on top of it at
its worst stop, 5.40:1 in the dark and 11.22:1 in the light.

**Three voices, all the site's own.** Atkinson Hyperlegible for the
interface, Space Grotesk for the display headings and IBM Plex Mono for
the code, all three already self-hosted in `app/static/fonts/` and already
declared in `base.css`, so the skin adds no extra font request.

## The Bindery Skin

`bindery` dresses the shell as a bound working book: a near-black morocco
ground blind-tooled with a grey lattice, cool laid paper for the light
scheme, opaque boards instead of panes of glass, and every mark cut by a
tide line so that one drawing is printed twice, the half below the line in
the lead ink. It is the skin for a blog that wants to look like it was
bound rather than lit.

**The room is dark and the ink is azure.** The dark ground is a cold
morocco, `#0B0C10`, and the ink on it is an azure, `#4FA8F5`, which
measures 7.68:1 on the ground and 7.05:1 on the board. The light ground is
cool laid paper, `#E8EDF4`, and its readable accent is a deep blue,
`#0B62B8`, at 5.17:1 on the paper and 5.66:1 on the board.

**The cover is tooled.** A diaper of two diagonal rules lies over the whole
ground, the pattern a binder stamps into a cover with a heated tool, drawn in
two `repeating-linear-gradient`s and carried by the `--bd-tooling` token so
that each ground rules its own — in a slight grey on the near-black cover,
`#8B95A8` at six percent, and in a deeper grey on the paper, `#6B7688` at
six percent. Three radial washes sit under the tooling: silver at one
corner, a cool bounce off the azure at the far side, and a warm one off the
coral seal at the foot of the page. There is no picture.

**A mark is cut by a tide line.** Every glyph in the sprite is one drawing,
written once in the sprite's `defs` block and printed twice: the half above
the line takes the ink of the surrounding text, and the half below it is
printed in the lead ink. The two halves are the same geometry in the same
place, so a mark is neither a shadow, nor an echo, nor a misregistered
plate. This is the Tidemark skin's mark language, worn here in the
Bindery's own inks, so two skins in the house now share one mark
language.

**The chrome is a board, not a pane.** The skin gives the house's glass
tokens hard values — `--glass-surface` is the board and `--glass-blur` is
`none` — and leaves the rules that consume them alone, so the panes are
opaque boards of stock framed by a cover edge. The one ornament is a
headband of silver and azure painted into the lower border of the top bar
and run out to nothing as it crosses the page, the way a headband loses
its colour along the spine, and a silver tack at the head of the navigator
and the properties panel.

**The brand plate turns over with the ground.** The brand mark is a silver
plate with the letter cut into it, so the plate and the letter swap inks
between the schemes: a bright plate with a dark letter on the board, a deep
plate with a light letter on the paper. The letter measures 13.04:1 on the
dark plate and 5.68:1 on the light one.

**Measured on the rendered page, in both grounds.** Swept across every text
element on the home page and on the projects page, the lowest contrast any
text reached was 5.79:1 in the dark and 5.25:1 in the light — the dark one
is the coral of an "Alpha" badge on the board, the light one the azure of a
section eyebrow on the paper — and nothing on either page fell below the
4.5:1 floor. The four state badges measure 5.79:1, 6.26:1, 6.26:1 and
9.80:1 on the dark boards — Alpha, Beta, Stable and Experimental — and
5.94:1, 5.66:1, 5.72:1 and 5.70:1 on the light ones. The dimmest text role,
`--text-dim`, measures 7.28:1 on the dark board and 6.22:1 on the light
one, and the body text measures 17.53:1 and 15.17:1 on the two grounds. On
the brightest wash of the ground the dimmest role still measures 6.44:1 in
the dark and 5.01:1 in the light.

## The Skin Preview

The skin picker in the admin carries a selector for any of the site's
fifteen skins and a toggle that wears the chosen skin without saving it. The
saved setting is not touched: the preview lives in the session of whoever
opened it, and the site itself is left exactly as it was.

The toggle asks the server for a **signed link** — an HMAC over the skin and
the expiry under the application's secret key, the same shape as the post
preview links. Opening the link wears the skin for that session until the
link expires or the reader stops it. The link can be handed to somebody
else, which is the point: a preview only the operator can see is not a demo.

The public chrome says when a preview is on. The status bar carries a chip
at its left — `PREVIEW: <SKIN>` with a **Stop** button — because a reader
who is being shown a preview should know that they are being shown one, and
should be able to leave it. On narrower screens the closing line steps out
of the bar and the secondary status items make room for the chip, so its
Stop button stays reachable; the chip's skin name ellipsizes if it must. The
stop ends the preview for that session; the link itself is good for two
hours, because a signed token is stateless and is not on a list to be
struck from.

Nothing about the preview reaches the classic layout: the skin dresses the
shell, and the classic chrome is the blog's own.

## The Glass

The shell's chrome is a pane of glass set over the ground rather than a slab
of colour beside it. The ground runs the whole width of the window, and the
panes — the top bar, the toolbar, the navigator, the properties panel and the
status bar — keep most of their own colour and let the light behind them
through, so the page reads as a document floating in a lit room rather than a
window pane beside a picture.

Four static tokens in `base.css` carry the treatment, and every pane takes
the same three of them:

| Token | What it is |
|---|---|
| `--glass-fill` | how much of the surface colour a pane keeps (58%) |
| `--glass-surface` | the pane's own colour, mixed with transparency |
| `--glass-blur` | the blur and saturation applied to what is behind the pane |
| `--glass-edge` | the hairline along a pane's edge |
| `--glass-lip` | the light along the top of a horizontal pane |
| `--glass-tile` | a card that sits *on* a pane and so keeps more colour |

A pane is `background: var(--glass-surface)` with
`backdrop-filter: var(--glass-blur)`. The blur is doing real work at the
status bar and at the navigator drawer, which stand over scrolling content;
over the smooth ground it is nearly invisible, and it is the translucency
that carries the effect.

The document column wears nothing of its own — `background: transparent` — so
the ground runs under the text and the content glides over it. The cards in
the properties panel are tiles on a pane and keep more of their own colour.

`critical.css` declares the same tokens and paints the same panes, because
the shell's chrome is the first paint and a pane that is a different colour
once the deferred sheet arrives is a pane that jumps.

## The Thumb

The shell is a window that does not scroll as a page: the chrome is fixed and
the columns scroll inside it. On a phone that has three consequences, and all
three were bugs before they were decided.

**The shell is one *visible* viewport tall.** `100vh` counts the space the
browser's own bars take, so the status bar along the bottom sat below the
fold — and a page that does not scroll can never bring it back. The shell is
sized in `dvh`, with `vh` beneath it as the fallback. `critical.css` says the
same thing, because it paints the first frame and a shell that is a different
height afterwards is a shell that jumps.

**The controls are drawn for a finger.** Below 900px the topbar's icon
buttons grow from 26px to 32px, the smallest type in the chrome grows past
11px, and the addresses on the contact page, the way back from a post and the
breadcrumb links all get a target a thumb can find. The house measures a
target at 44px; `base.css` already held `.btn` and `.theme-toggle` to it,
and none of the shell chrome had been held to it before.

**A text field is 16px.** A phone zooms the page the moment a field smaller
than 16px is focused. The subscribe form already kept this rule; the contact
form and the newsletter in the status bar did not.

Two things follow. The heading anchor — the `#` that copies a section's link
— is drawn on hover, and a phone has no hover, so it was an invisible target
in the middle of a paragraph; on a phone it carries a permanent, faint mark.
And the properties toggle goes where the properties panel goes: below 1180px
the panel is not drawn, so the button that opens it changed nothing at all —
and on a phone it was the button that pushed the topbar onto a second row.

The mobile rules live at the **end** of `shell.css`, in a section of their
own. A rule written earlier in the sheet is overridden by the same selector
later on, and the command palette's trigger is declared after the frame.

## See Also
- [Static Assets](static-assets.md) - JS/CSS assets
- [Templates](templates.md) - Jinja2 templates
- [Appearance Layer](appearance.md) - Fonts and page backdrops
- [Cache Contract](../../docs/themes/cache-contract.md) - Cache freshness model, invalidation API, multi-worker notes
