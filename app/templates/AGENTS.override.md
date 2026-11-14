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

The filter box sits directly above the project list, not at the top of the
panel: it narrows the projects, and the projects are what it names. It is the
only filter in the panel. The group that holds it is never hidden while the
filter is in use, so the filter stays reachable to be undone.

On a narrow viewport the navigator is a drawer: `shell/_tree_nav.html` is
positioned over the page, and `#shell-nav-toggle` in `base.html` opens and
closes it. The drawer opens below the bar, whose height `shell.js` measures
into `--shell-topbar-h`.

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