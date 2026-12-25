# Templates Agent Override

Specialized handling for Jinja2 templates and filters.

## Template Structure

```
app/templates/
├── base.html              # Base template with nav, footer, meta tags
├── _sidebar.html           # Sidebar partial
├── _post_content.html      # Post content with share buttons
├── _error.html             # Error page partial
├── 404.html                # Not found page
├── 500.html                # Internal error page
├── archive.html            # Full archive
├── index.html              # Homepage
├── post.html               # Post view with related posts
├── page.html               # Static page view
├── search.html             # Search results
├── series.html             # Series view
├── tag.html                # Tag archive
├── 429.html                # Rate limit exceeded
├── public_preview.html     # Preview for published posts
├── macros.html             # Jinja macros
├── admin/                  # Admin templates
│   ├── base.html           # Admin base with sidebar layout
│   ├── login.html          # Admin login
│   ├── login_base.html     # Login page base
│   ├── login_2fa.html      # 2FA verification page
│   ├── 2fa_setup.html      # 2FA setup page
│   ├── 2fa_verify.html     # 2FA verification page
│   ├── disable_2fa.html    # Disable 2FA page
│   ├── backup_codes.html   # Backup codes display
│   ├── dashboard.html      # Dashboard widgets
│   ├── posts.html          # Post management list
│   ├── editor.html         # Post editor (NOT post_edit.html)
│   ├── page_editor.html    # Page editor
│   ├── revisions.html      # Post revision history
│   ├── revision_diff.html  # Revision diff viewer
│   ├── preview.html        # Post preview
│   ├── subscribers.html    # Subscriber management
│   ├── users.html          # User management
│   ├── sessions.html       # Session management
│   ├── media.html          # Media library
│   ├── backup.html         # Backup/restore
│   ├── settings.html       # Theme/settings
│   ├── pages.html          # Static pages management
│   ├── series.html         # Series management
│   ├── series_editor.html  # Series editor
│   ├── series_posts.html   # Series-post relationship editor
│   ├── tags.html           # Tag management
│   ├── comments.html       # Comment moderation
│   ├── analytics.html      # Analytics dashboard
│   ├── audit.html          # Audit log viewer
│   ├── forgot-password.html # Password reset request
│   ├── reset-password.html  # Password reset form
│   ├── _breadcrumbs.html   # Breadcrumb partial
├── public/                 # Public-facing includes
│   └── comments.html       # Comment form partial
└── email/                  # Email templates
    ├── base_email.html     # Email base template
    ├── newsletter.html     # Newsletter email
    ├── confirm.html        # Subscription confirmation
    └── password_reset.html # Password reset email
```

## Template Filters

Defined in `app/filters.py` (lines 11-85):
- `markdown_safe` - Render markdown to HTML with nh3 sanitization
- `reading_time` - Calculate reading time from text content
- `sanitize_css` - Sanitize custom CSS input
- `post_image_url` - Get post image URL with request-level caching
- `post_image_srcset` - Generate srcset for responsive images
- `post_image_avif_url_stub` - Returns None until AVIF encoding is enabled

Note: Jinja2 built-in filters like `truncate`, `format`, `length` are also available.
Note: `custom_css` is a context variable (from `inject_theme()`), not a filter.

## Template Value Caching

To avoid redundant computations, cache filter results in template loops:
```jinja2
{% set rt = post.body | reading_time %}
{% set img = post|post_image_url %}
{% set truncated_desc = post.body | truncate(160) %}
{% set tc = tag_counts.get(tag.id, 0) %}
```
This is especially important for filters with file I/O or string processing.

## Request-Level Image Caching

The `post_image_url` filter uses Flask `g` object for request-level caching:
```python
if not hasattr(g, "_post_image_cache"):
    g._post_image_cache = {}
post_id = id(post)
if post_id in g._post_image_cache:
    return g._post_image_cache[post_id]
path = os.path.join(app.config["UPLOAD_FOLDER"], post.image)
result = post.image if os.path.isfile(path) else None
g._post_image_cache[post_id] = result
return result
```

## Nested Forms

Bulk form uses `form="bulk-form"` attribute on checkboxes to associate without nesting. Never nest `<form>` elements.

## Open Graph Blocks

Override in templates via `{% block og_image %}` and `{% block twitter_image %}`.

## Context Processors

`app/context_processors.py` provides:
- `inject_csrf()` - Injects `csrf_token` and `csp_nonce`
- `inject_config()` - Site config variables (site_title, site_description, author_name, author_role, author_avatar, base_url, current_year, canonical_url)
- `inject_theme()` - Theme settings and `custom_css` variable
- `inject_footer_data()` - Footer links and data
- `inject_show_footer_posts()` - Injects `show_footer_posts` boolean

Note: `site_title` and `site_description` are the correct variable names (NOT `site_name` or `site_tagline`).

`inject_footer_data()` injects `recent_posts_footer`, `footer_tags` and
`footer_tag_counts`. There is no `recent_posts_sidebar` key — the sidebar's
"Recent posts" section and the query behind it were removed, and the key is
gone from every branch of the processor.

The footer columns are the classic layout's. The shell layout has no footer
at all: the document never scrolls, so the status bar along the bottom is the
footer — it carries the newsletter, the feed in its bottom-right corner, and
the closing line in its middle. The blog's own columns — "Latest from the
blog" and "Browse by tag" — live in the properties panel
(`shell/_properties.html`), on `/posts` only, and only when they have
something in them.

The page's own sidebar (`_sidebar.html`) is not rendered in the shell either.
The panel on the right already carries the tags and the feed, so a second copy
inside the frame duplicates the chrome that is already on screen.

## The Shell's Top Bar and Navigator

The shell's bar is two groups: the places the site holds on the left, the
controls on the right. The palette button is the search — a magnifier,
"Search" and `Ctrl K` — so `base.html` hides the navbar's own search field in
the shell above 768px; the field stays inside the collapsed menu on a narrow
viewport. The projects entry is a plain link in the shell rather than a
disclosure of every project, because the navigator already holds the whole
list. The classic layout keeps both.

The shell's navigator carries each published page by name — About, Contact —
beside Home, Posts and Projects. There is no "Pages" group: a page is a place
the reader can go, so it is listed as one. The `/pages` index is not linked
from the shell's chrome.

Every entry in the navigator is drawn with a glyph, the way a workspace draws
a file tree. The glyph's *name* lives on the model — `ShellNode.icon` — and
the path lives in the `shell_icon` macro at the top of
`shell/_tree_nav.html`. A template that reaches for a raw SVG instead of the
macro is a second producer of the icon set.

The navigator carries no list of the categories. It used to carry a Tags
group, drawing the same seven categories the page already drew; the
categories are drawn once, in the properties panel (`shell/_properties.html`),
and they are the filter for the table in the middle of the page.

The navigator lists the projects only where they are the point: on the
index and on a project's own page. On any other page it shows them only when
the reader holds a focus area, and that choice survives the page, so the
projects it named come with it. The page says which of the two it is with
`data-shell-projects` on the list's section, and
`app/static/js/public/shell.js` reads it. Putting the filter away brings the
whole list back for as long as the page is open; a page loaded with no focus
area chosen shows none of them.

The list has no heading of its own — the filter line names it. The filter box
sits directly above the project list, not at the top of the panel: it
narrows the projects, and the projects are what it names. It is the only
filter in the panel. The section that holds it is never hidden while the
filter is in use, so the filter stays reachable to be undone.

On a narrow viewport the navigator is a drawer: `shell/_tree_nav.html` is
positioned over the page, and `#shell-nav-toggle` in `base.html` opens and
closes it. The drawer opens below the bar, whose height `shell.js` measures
into `--shell-topbar-h`.

## The Skins

The shell's chrome can be worn fourteen ways beyond the glass it was built
with: `pixel`, `pixel-horizon`, `lucid`, `aurora`, `ember`, `cobalt`,
`basalt`, `meridian`, `glacier`, `cardinal`, `verdant`, `citron`, `tidemark` and
`bindery`. The skin
is a site setting (`site_skin`), and it reaches the templates as
`is_pixel_skin`, `is_pixel_horizon_skin`, `is_lucid_skin`,
`is_aurora_skin`, `is_ember_skin`, `is_cobalt_skin`, `is_basalt_skin`,
`is_meridian_skin`, `is_glacier_skin`, `is_cardinal_skin`,
`is_verdant_skin`, `is_citron_skin`, `is_tidemark_skin` and `is_bindery_skin` from
`app/context_processors.py`.

Two things in the markup are skin-conditional. The navigator's glyphs are a
sprite when the site wears one of the pixel skins and the stroked set
otherwise; Lucid, Aurora, Ember, Cobalt, Basalt, Meridian, Glacier,
Cardinal, Verdant, Citron, Tidemark and Bindery each draw a sprite of their own and use
that, so
their marks carry their geometry. The favicon follows the pixel skins,
whose sprite has a mark of its own.

A skin never reaches the classic layout. The context processor returns the
skin flags as false whenever `site_layout` is not `shell`, and each sheet
is linked only when its skin is on, so a reader who never wears the skin
never fetches it.

A preview wears a skin the site is not saved with. The admin's skin picker
carries a selector for any site skin and the toggle that mints the link, and
the status bar carries the chip
that says a preview is on and the way out of it. Both reach the templates
through `app/context_processors.py`: `skin_preview_skin` and
`skin_preview_expires`. The chip is drawn only when a preview is running,
so a site that is not being previewed says nothing about it.

Lucid is the cybrcore design system and it brings its own palette rather
than reading colours from the theme. Seven of its decisions are worth
knowing before a template is touched:

- **Its colours are published.** Every colour it uses is a value from
  [cybrcolors](https://github.com/cybrcore/cybrcolors) — eleven base
  colours, each in three tiers — or a documented mix of two of them. The
  palette publishes no white at all: its white is `#898D99`, a mid grey,
  and that is the colour prose is drawn in. Its ink is a ladder between
  that white and its metal `#4D5A80`, and the quiet end is the metal
  itself. A colour the palette does not name does not go in the sheet.
- **Its tiers are translucent.** A tier is the colour at forty or twenty per
  cent alpha, not a darker colour, so anything built from a tier lets the
  wallpaper through it. On paper the same tier has to be the published
  value instead — a translucent red on paper is a pink, and the palette's
  red is not a pink — so the sheet carries an opaque tier beside each one.
- **Its chrome is a thin film, not a slab.** A pane of the shell is a black
  film of a little under half its own colour over the lit ground. Anything
  heavier hides the light it is supposed to be showing.
- **Its lines are of three kinds.** The frame is the primary at full
  strength, an element's edge is the primary held back, and a rule inside a
  panel is quiet. A neutral seam — the edge of one panel against its
  neighbour — stays `var(--border)`. No left edge carries a colour *on its
  own*: a coloured edge that is one side of a complete outline is a frame,
  and a frame is not a callout. The panels are therefore drawn all the way
  round, and the article column beside them carries nothing but the two
  rules that close the frame.
- **Its pages are boxes.** A post and a project are outlined in the primary
  colour with the ground showing through them, and the head of the box is a
  row: the name on the left, the metadata at the end of it. A post with no
  picture has no picture band.
- **Its notch follows the scale of the thing being cut.** Medium for the
  buttons, the tabs and the nav items; small for the rows and the icon-only
  controls; extra small for the tags; large for the frame and the overlays.
  A content element is cut at the top-left and the bottom-right; the frame
  is cut on all four corners, and the cut is drawn as a line.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_lucid_icons.html` — square caps, mitred joins, no rounded
  corner — and the chrome takes its marks from that sprite. A mark
  borrowed from another skin brings another system's geometry with it,
  and the frame stops reading as one thing.
- **Its chrome keeps clear of the frame's cut.** The frame is drawn on the
  shell itself and cuts its corners, so the rows inside it start beyond
  the cut: `--lucid-clearance` is the notch plus eight pixels, and the
  brand block, the toolbar and the status bar all begin there. A mark
  that sits under the chamfer has its corner sliced off by the frame.

Aurora is the modern one, and it brings a ground rather than a picture.
Three decisions are worth knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own,
  and both schemes are in the sheet, so the skin is a complete design
  system rather than a recolouring of the active theme. Its categories
  take Aurora's hues, not the site's GitHub colours.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_aurora_icons.html` — round caps, round joins — and the chrome
  takes its marks from that sprite.
- **A post with no picture has a head, not a band.** The placeholder is
  hidden and the hero becomes a row of the name and the facts, so a
  missing cover is said with type rather than with a grey shape.

Ember is the warm one, and it brings a ground of its own and a
material of its own. Three decisions are worth knowing before a template
is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the espresso ground, the copper accent, the brass and gold around it —
  and both schemes are in the sheet, so the skin is a complete design
  system rather than a recolouring of the active theme. Its categories
  take Ember's hues, not the site's GitHub colours.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_ember_icons.html` — butt caps, mitred joins, no rounded corner
  anywhere — and the chrome takes its marks from that sprite.
- **Its panes are opaque.** `--glass-surface` is the plate colour and
  `--glass-blur` is `none`, so a panel built out of the glass tokens comes
  out matte without a rule of its own. The seam between two plates is a
  hairline of bronze rather than a frozen one.

Cobalt is the blue one, and it brings a ground of its own and a material
of its own. Three decisions are worth knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the midnight ground, the azure accent, the teal counter-glow and its own
  category hues — and both schemes are in the sheet, so the skin is a
  complete design system rather than a recolouring of the active theme. Its
  categories take Cobalt's hues, not the site's GitHub colours.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_cobalt_icons.html` — solid filled silhouettes on a twenty-four
  pixel grid, no strokes and no primitives beyond paths — and the chrome
  takes its marks from that sprite.
- **Its panes are tinted, not neutral.** `--glass-surface` is the panel
  colour held back to seventy-eight per cent and `--glass-blur` saturates
  as well as blurs, so a panel built out of the glass tokens comes out as a
  laminate of the site's own azure. The seam between two panes is a
  hairline of azure rather than a frozen one.

Basalt is the carbon one, and it brings a ground of its own, a material of
its own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the carbon ground, the machine-green signal and its own category hues — and
  both schemes are in the sheet, so the skin is a complete design system
  rather than a recolouring of the active theme.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_basalt_icons.html` — machine parts taken apart into two to five
  solid straight-edged pieces, with air between them — and the chrome takes
  its marks from that sprite.
- **Its panes are smoked, not tinted.** `--glass-surface` is the graphite
  plate colour held back to eighty per cent and `--glass-blur` saturates
  *below* one hundred per cent, so a panel built out of the glass tokens
  comes out as smoke over the carbon rather than as a tinted laminate.

Meridian is the ninth, and it brings a ground of its own, a seam of its
own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the petrol ground, the aqua that leads, the gold that warms and its own
  category hues — and both schemes are in the sheet, so the skin is a
  complete design system rather than a recolouring of the active theme.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_meridian_icons.html` — every closed shape drawn twice over, a
  faint fill of its own colour under a firm outline, and an open line only
  ever a line — and the chrome takes its marks from that sprite.
- **Its seam is warm, and only at the top.** The top edge of a pane
  carries a gold hairline; the house's `--glass-lip` stays neutral,
  because the navigator and the properties panel use it as a shadow down
  a side.

Glacier is the tenth, and it brings a ground of its own, a seam of its
own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the abyss ground, the ice that leads, the melt that cools and its own
  category hues — and both schemes are in the sheet, so the skin is a
  complete design system rather than a recolouring of the active theme.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_glacier_icons.html` — every mark drawn twice, once hard and once
  as its own echo a pixel away — and the chrome takes its marks from that
  sprite.
- **Its seam is cold, and only at the top.** The top edge of a pane
  carries a frost hairline; the house's `--glass-lip` stays neutral,
  because the navigator and the properties panel use it as a shadow down
  a side.

Cardinal is the eleventh, and it brings a ground of its own, a seam of its
own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the oxblood ground, the red that leads, the scarlet that deepens and
  its own category hues — and both schemes are in the sheet, so the skin is
  a complete design system rather than a recolouring of the active theme.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_cardinal_icons.html` — every mark drawn twice in the same place,
  a sleeve at a fraction of its strength with the bright filament running
  inside it — and the chrome takes its marks from that sprite.
- **Its seam is hot, and only at the top.** The top edge of a pane
  carries a red hairline; the house's `--glass-lip` stays neutral,
  because the navigator and the properties panel use it as a shadow down
  a side.

Verdant is the twelfth, and it brings a ground of its own, a seam of its
own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the pine ground, the green that leads, the moss that deepens and its own
  category hues — and both schemes are in the sheet, so the skin is a
  complete design system rather than a recolouring of the active theme.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_verdant_icons.html` — every mark a single trace drawn in one
  weight, in straight runs joined at right angles, terminating in a solid
  pad — and the chrome takes its marks from that sprite.
- **Its seam is green, and only at the top.** The top edge of a pane
  carries a green hairline; the house's `--glass-lip` stays neutral,
  because the navigator and the properties panel use it as a shadow down
  a side.

Citron is the thirteenth, and it brings a ground of its own, a material of
its own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the warm ink-black ground, the citron that leads, the vermilion
  that prints second and its own category hues — and both schemes are in
  the sheet, so the skin is a complete design system rather than a
  recolouring of the active theme.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_citron_icons.html` — every mark one geometry printed twice, the
  second plate offset down and to the right in the second ink — and the
  chrome takes its marks from that sprite.
- **Its chrome is card, not glass.** The skin gives the house's glass
  tokens hard values — `--glass-surface` is the card and `--glass-blur` is
  `none` — and leaves the rules that consume them alone, so the panes are
  opaque sheets of stock.

Tidemark is the fourteenth, and it brings a ground of its own, a material of
its own and a vocabulary of marks of its own. Three decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the tide-water teal ground, the sea-foam mint that leads, the aqua that
  prints below the waterline and its own category hues — and both schemes
  are in the sheet, so the skin is a complete design system rather than a
  recolouring of the active theme. There is no violet in it at all, and
  the contract test says so.
- **Its marks are its own.** The skin draws a sprite in
  `shell/_tidemark_icons.html` — every mark one geometry drawn twice, the
  upper half in the lead ink and the lower half in the water's colour, cut
  by two `<clipPath>`s in the sprite — and the chrome takes its marks from
  that sprite.
- **Its chrome is a panel, not glass.** The skin gives the house's glass
  tokens hard values — `--glass-surface` is the panel and `--glass-blur` is
  `none` — and leaves the rules that consume them alone, so the panes are
  opaque panels of stock.

Bindery is the fifteenth, and it brings a ground of its own, a material of
its own and a vocabulary of marks of its own. Four decisions are worth
knowing before a template is touched:

- **Its palette is its own.** Every colour it paints is one of its own —
  the near-black cover ground, the azure that leads, the coral seal,
  the silver fittings and its own category hues — and both schemes are in
  the sheet, so the skin is a complete design system rather than a
  recolouring of the active theme. There is no violet in it at all, and
  the contract test says so.
- **Its marks are the Tidemark chart mark.** The skin draws a sprite in
  `shell/_bindery_icons.html` — every mark one drawing written once in the
  sprite's `defs` block and printed twice, cut by a tide line so that the
  half below the line is printed in the lead ink — and the chrome takes
  its marks from that sprite. It is the one grammar the house now shares
  between two skins.
- **Its chrome is a board, not glass.** The skin gives the house's glass
  tokens hard values — `--glass-surface` is the board and `--glass-blur` is
  `none` — and leaves the rules that consume them alone, so the panes are
  opaque boards of stock.
- **Its brand plate turns over with the ground.** The brand mark is a silver
  plate with the letter cut into it, so the plate and the letter swap inks
  between the schemes: a bright plate with a dark letter on the board, a
  deep plate with a light letter on the paper. The pair is a pair of
  tokens — `--bd-plate` and `--bd-plate-ink` — and the contract test holds
  them to the text floor in both.

## The Shell's Project Pages

In the shell, `projects/landing.html` renders
`projects/_layout_document.html` for every project and ignores the project's
`landing_style`. The landing styles are drawn for a page that is the whole
viewport; between the two panels of the shell the column is already the
window, so a project is read as a document — a title block, a lede, a
repository band, the body, the feature tiles and a pager.

The classic layout still renders the landing style the project chose. A
change to a landing style therefore shows up in the classic layout only, and
`landing_style` stays a presentation choice rather than a site-wide one.

## The Portfolio Landing Page

`projects/portfolio.html` is shared by the two layouts, so anything it renders
appears in both. It carries the eyebrow, the headline, the lede and the table
of projects, and it does not carry a strip of counts.

The **focus areas** are the one thing that differs. The shell draws them on its
toolbar — `shell/_toolbar.html`, from `shell_model.toolbar_chips` — and the
portfolio template draws them only when it is **not** the shell layout, because
the classic layout has no toolbar to put them on. The classic block uses the
`.portfolio-focus*` styles in `app/static/css/public.css`; the shell's chips
use `.shell-chip.is-filter` in `app/static/css/shell.css`.

A template that renders the focus areas a second time is a second copy of a
list the page already carries.

## The Contact Page

`contact.html` is the only public page with a template of its own, because it
carries a form that has to work. Every other page is `page.html`. The
dispatch lives in `render_page()` in `app/routes/public/pages.py`: a page
whose slug is `contact` is rendered by `contact.html`, and every other page
is rendered by `page.html`.

The **lead is the page's Markdown body**, so the author writes it in the
admin panel like any other copy. The form and the details beside it come
from `app/services/contact.py` — the topics, the author's address, and the
GitHub accounts, which are read from the published projects rather than
written down.

The form posts to `public.contact`. A submission that is refused re-renders
the page with `form_values`, so the reader keeps the message they wrote.

## Sidebar Contents

`app/templates/_sidebar.html` holds three sections, in this order:

1. **Series navigation** — only when the post belongs to a series; the
   partial is `_series_nav.html`.
2. **Tags** — the tag cloud, built from `tags` and `tag_counts`.
3. **RSS Feed** — a link to the Atom feed.

The sidebar used to carry a fourth section, "Recent posts", backed by the
`recent_posts_sidebar` context key. That key no longer exists and the query
behind it is gone from `app/context_processors.py`. The index list is now the
only list of posts on a page; the footer's own three-post list is a separate
thing, carried by `recent_posts_footer`.

## Card Tag Row

`app/templates/macros.html` holds `post_tag_row(post, max_tags=4)`, the single
owner of a post card's tag row. It renders at most four tag links and, when
the post carries more, a `+N` label whose `aria-label` says how many tags were
hidden, how many the post has in total, and that the full list is on the post
page.

`index.html`, `search.html` and `tag.html` all call the macro. A template that
loops over `post.tags` itself is a second producer of the cap — call the
macro instead.

The cap is the card's, not the post's: `_post_content.html` renders the post's
full tag list in its footer, so a card never holds the only copy of a tag.

## Article Furniture

`_post_content.html` owns the article's furniture. The `.share-bar` follows
`.post-body` and precedes the author card; the TL;DR stays above the article
body. The bar's markup, its data attributes, its six network links and its
copy button are unchanged, so `app/static/js/public/share.js` is unaffected by
the move.

The post's own tag list is rendered in the `.post-footer` as
`.post-footer-tags.post-tags`.

## Critical CSS

The `critical.css` file at `app/static/css/critical.css` is loaded in `base.html:22` for above-the-fold content styling.