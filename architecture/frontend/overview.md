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
| The navigator's filter | `app/static/js/public/shell.js` | One input, above the projects; it narrows the tree and the inventory together, and the group that holds it is never hidden while it is in use |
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

The same page is available as the homepage: `homepage_kind` accepts
`portfolio`, which renders the portfolio at the root address without
redirecting. The project directory keeps its own address in every
configuration.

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
repository itself carries. `portfolio.project_tags()` builds them, and the
tags column of the table shows them.

Tags are **filters, not pages**. The categories are the filters, and they sit
on the **toolbar** — on the line that names the section, beside the thing they
narrow. Choosing one narrows the inventory to the rows that carry it and sets
the filter box in the navigator to the same value. The same box narrows the
tree navigator when something is typed into it.

Each focus chip carries the colour of its category, the way the reference
draws its filter chips, and the active one takes a tint of that colour.

The navigator does not carry a second list of the categories, and neither does
the toolbar carry a chip for each individual project: the navigator already
lists every project, and a toolbar that held eight of them held a second index
of the site.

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
go, and the projects.

Every entry is drawn with a glyph, the way a workspace draws a file tree. The
names of the glyphs live on the model — `ShellNode.icon` — and the paths
themselves live in the template, in one macro, so a new glyph is added in one
place.

Above the project list sits the filter, and it is the only filter in the
panel. It narrows the project list and the table in the middle of the page at
the same time, because they are the same list seen twice. The group that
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

**The closing line is centred, and it is only the closing line.** The bar is
three grid tracks — `1fr auto 1fr` — so the line sits in the middle of the
window rather than in the middle of whatever the left and right happen to
leave. A footer that is only nearly centred reads as a mistake. The line
names the site and the year and nothing else: the framework that serves the
site is not part of what the site says about itself.

## The Shell Full Width

Between the two panels there is room for the whole document, and the shell
takes it. `.public-shell .prose`, `.public-shell .project-page` and
`.public-shell .post-full` drop their own measures and fill the column.

The reading measure itself lives in `base.css` and only there — the `.prose`
rule keeps its `em` max-width and its `margin-inline: auto`. The classic
layout, where the column *is* the page, is unchanged.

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
| The projects entry | A link with a disclosure of every project | A plain link. The navigator holds the whole list and the toolbar holds the ones in play |
| The theme toggle | Its own control at the end of the bar | One of the icon buttons on the right |
| The panels | — | The two icon buttons at the end of the bar |

The classic layout keeps its disclosure menu; the shell does not, because the
navigator already lists every project with its code and its year.

On a narrow viewport the navigator is a column of the frame no more: it comes
out over the page as a drawer, and the button at the head of the bar brings it
back. The drawer opens below the bar so that the button which opened it stays
reachable, and the bar's height is measured rather than assumed.

The drawer is the shell's only menu on a narrow viewport, so the classic
navbar's own menu button is not drawn there — it would land on a second row
of the bar. The navigator carries the places as well as the projects, and it
carries the way in for a reader who is not signed in.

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
  middle of the page at the same time. A group with nothing left in it is
  hidden with them — except the group that holds the filter, which has to
  stay reachable to be undone. The Navigate group is never narrowed away:
  Home, Posts and Projects are the way back out of a filtered tree.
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
the toolbar's chips share the shape.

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

The shell offers three skins, chosen by the `site_skin` column on
`SiteSettings` and set in the admin beside the site layout.

| Skin | Shape |
|---|---|
| `glass` | frosted panes, hairline edges, rounded corners, soft shadows, stroked icons, eased motion |
| `pixel` | opaque panes, two-pixel edges, cut corners, block shadows, sprite icons, stepped motion |
| `pixel-horizon` | the pixel chrome plus an illustrated twilight game-world backdrop |

`glass` remains the default and is the chrome the site has worn since the
shell was built. Both pixel choices are opt-in; Pixel Horizon reuses the pixel
skin's sprite and adds `pixel-horizon.css` only for that choice.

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
`media="screen"`, so neither style flashes in after the page paints.

**The skin sheets follow the shell in the cascade.** A stylesheet's place
in the cascade is its place in the document, not the order it happens to
arrive in. The shared `pixel.css` follows `shell.css`; Pixel Horizon's
optional background sheet is linked immediately after `pixel.css`.

**Every rule is scoped to the shell skin it dresses.** The shared sheet is
scoped under `.public-shell.pixel-skin`; Pixel Horizon's extra background
rule is scoped under `.public-shell.pixel-skin.pixel-horizon-skin`. The
classic layout is the blog's own chrome and is not the skin's business.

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
