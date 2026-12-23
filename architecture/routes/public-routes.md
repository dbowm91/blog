# Public Routes (`app/routes/public/`)

Public routes serve the blog's public-facing pages.

## Route Files

| File | Routes | Purpose |
|------|--------|---------|
| `browse.py` | `/`, `/posts`, `/tag/<slug>`, `/archive`, `/series/<slug>`, `/page/<slug>`, `/search` | Homepage dispatcher, post index, archive, tag pages, series, static pages |
| `projects.py` | `/projects`, `/projects/<slug>` | Published project directory and project landing pages |
| `project_docs.py` | `/projects/<slug>/docs`, `/projects/<slug>/docs/<path>` | Published local or active cached-snapshot documentation; no visitor-time GitHub calls |
| `project_releases.py` | `/projects/<slug>/releases`, `/projects/<slug>/releases/<release_id>`, `/projects/<slug>/releases/manifest.json` | Cached GitHub release catalog, details, and DevLog-native metadata manifest |
| `posts.py` | `/post/<slug>`, `/preview/<int:post_id>`, `/s/<code>`, `/api/track-share` | Individual post pages, short URLs, share tracking |
| `subscribe.py` | `/subscribe`, `/confirm/<token>`, `/unsubscribe/<token>` | Newsletter subscription |
| `contact.py` | `/contact` (POST) | The contact form's submission |
| `meta.py` | `/sitemap.xml`, `/robots.txt`, `/health`, `/metrics`, `/favicon.ico` | Sitemap, robots, health check, metrics |
| `comments.py` | `/post/<slug>/comment` (POST) | Comment submission |
| `captcha.py` | `/captcha/challenge` (GET) | Mints a proof-of-work challenge for the comment captcha |
| `media.py` | `/static/uploads/<path:filename>` | Serves uploaded media from the configured upload folder |

## Browse Routes (`browse.py`)

### Home Page
- **Route**: `GET /`
- **Purpose**: Display paginated list of published posts (pagination via `?page=N` query param)
- **Template**: `public/index.html`
- **Context**: Recent posts, tag cloud, page number

### Tag Pages
- **Route**: `GET /tag/<slug>`
- **Purpose**: Display posts filtered by tag (pagination via `?page=N` query param)
- **Template**: `public/tag.html`

### Search
- **Route**: `GET /search`
- **Query Params**: `q` (search query)
- **Purpose**: Full-text search using FTS5
- **Template**: `public/search.html`

### Archive
- **Route**: `GET /archive`
- **Purpose**: Browse posts by year/month with cursor-based pagination
- **Template**: `public/archive.html`
- **Query Params**: `cursor` (ISO datetime string for pagination), `direction` (`next` or `prev`, default: `next`), `year` (filter by year)
- **Pagination**: Returns up to 200 posts per page (`ARCHIVE_PER_PAGE`). Cursor is the `created_at` timestamp of the last/first post in the current page. `has_next`/`has_prev` booleans indicate available navigation.

### Series
- **Route**: `GET /series/<slug>`
- **Purpose**: Display posts in a series
- **Template**: `public/series.html`

### Static Page
- **Route**: `GET /page/<slug>`
- **Purpose**: Display static pages

The page with the slug `contact` is not an ordinary page: it has a template
of its own (`contact.html`) because it carries a form that has to work. Its
lead is the page's Markdown body, so the author writes it in the admin panel.

### Contact
- **Route**: `POST /contact`
- **Purpose**: Receive a message from the contact form (only POST exists)
- **Template**: `contact.html`, re-rendered with the reader's own words when a
  submission is refused, so a mistyped address does not cost them the message
- **Rate limit**: `5 per minute` (`CONTACT_LIMIT` in `app/routes/public/contact.py`)
- **CSRF**: Requires a valid `csrf_token` in the form data
- **Validation**: `parse_contact_form()` in `app/services/contact.py` requires
  a name, a well-formed address, a message, and the "I am a human" box. Each
  refusal says which field is wrong.
- **Delivery**: The message is **stored before it is notified**. A failure to
  send the notification is logged and does not undo the store, so a mail
  server that is down cannot swallow a message.

### Projects
- **Routes**: `GET /projects`, `GET /projects/<slug>`
- **Purpose**: List and display published project pages; drafts return 404 here
- **Draft preview**: `GET /admin/projects/preview/<id>` requires an authenticated admin

The root route dispatches to the configured blog, page, or project homepage. The
blog index remains available at `/posts`; the root is canonical for the selected
homepage target.

### Read Limits

The public read routes — browse, posts, pages, authors, projects and meta —
all carry `PUBLIC_READ_LIMIT` (`1200 per minute`, declared in
`app/middleware/rate_limit.py`). They do not carry a per-route ceiling of 30
or 60: a `429` on an application server is the wrong shape, and rate policing
belongs to the edge — the reverse proxy or the WAF in front of it. The
limiter's default limit is the same value, so a route that forgets to declare
its own inherits the ceiling rather than a tighter one. `/static/` is exempt
from the limiter entirely.

The write routes keep their own limits, because there the ceiling costs
nobody and means something: the newsletter, the comments and the CSP report
endpoint.

## Auth Routes (`auth.py`)

### Login
- **Route**: `GET/POST /login`
- **Endpoint**: `public.login`
- **Purpose**: Sign a visitor in with a username or an email address
- **Template**: `login.html`
- **Refuses admin accounts** — an administrator must sign in at `/admin/login`.
  `admin_required` checks `is_admin` before it checks the `AdminSession` row,
  so a public session could otherwise satisfy it on the first check
- **Controls**: per-account lockout, `LOGIN_FAILURE_DELAY`, TOTP or a backup
  code for a two-factor account, `session.clear()` before `login_user()`
- **Not rate limited by the application** — the reverse proxy or WAF does that

### Logout
- **Route**: `POST /logout`
- **Endpoint**: `public.logout`
- **Purpose**: End the session; also deletes the `AdminSession` row, so a
  public session cannot reach an admin route

### Account
- **Route**: `GET /account`
- **Endpoint**: `public.account`
- **Purpose**: Show the signed-in visitor's profile

### Account Profile
- **Route**: `GET/POST /account/profile`
- **Endpoint**: `public.account_profile`
- **Purpose**: Edit the signed-in visitor's own display name, short bio, full
  bio and avatar. No password field and no administrator controls.

## Author Routes (`authors.py`)

### Author Page
- **Route**: `GET /author/<username>`
- **Endpoint**: `public.author`
- **Purpose**: An author's public page, carrying their display name, short bio
  and full bio
- **Owner**: `app/services/authors.py` is the only producer of an author

## Page Routes (`pages.py`)

### Pages Index
- **Route**: `GET /pages`
- **Endpoint**: `public.pages_index`
- **Purpose**: List every published page, with a summary of the first
  paragraph of each

### Privacy Notice
- **Route**: `GET /privacy`
- **Endpoint**: `public.privacy`
- **Template**: `privacy.html`
- **Purpose**: Concise privacy notice covering comments, newsletter, contact
  messages, analytics, cookies, and retention; linked from the comment,
  subscribe, and contact forms and from the site shell

## Post Routes (`posts.py`)

### Published Post
- **Route**: `GET /post/<slug>`
- **Purpose**: Display single published post
- **Template**: `public/post.html`
- **Features**: Related posts, comments, share buttons

### Preview Post
- **Route**: `GET /preview/<int:post_id>?token=<hmac>&expires=<timestamp>`
- **Purpose**: Preview unpublished/scheduled posts via signed token
- **Auth**: HMAC token-based (token and expires query parameters)
- **Args**: `token` (HMAC signature), `expires` (Unix timestamp)

### Short URL Redirect
- **Route**: `GET /s/<code>`
- **Purpose**: Redirect base62-encoded post ID to canonical URL and track share event

### Share Tracking API
- **Route**: `POST /api/track-share`
- **Purpose**: Track social share events

## Comment Routes (`comments.py`)

### Submit Comment
- **Route**: `POST /post/<slug>/comment`
- **Purpose**: Submit a comment on a post
- **Fields**: author_name, author_email, content, parent_id (optional), csrf_token (hidden)
- **Moderation**: Comments require approval
- **Rate Limit**: Dual-key rate limiting — `COMMENT_RATE_LIMIT_PER_IP` (default: 5/min per IP) and `COMMENT_RATE_LIMIT_PER_POST` (default: 3/min per IP per post) from `app/config_legacy.py`
- **IP Resolution**: Both limiter key functions use `request.remote_addr`, which is normalized by `ProxyFix`. Proper `PROXY_COUNT` configuration is required for correct client IP detection behind proxies.
- **CSRF**: Requires valid `csrf_token` in form data
- **Spam Scoring**: `compute_spam_score()` (`app/routes/public/comments.py`) evaluates comments using heuristics:
  - Excessive links (>3 URLs: +0.15, >5: +0.3)
  - Repeated characters (5+ same char: +0.2)
  - Configured spam words (`COMMENT_SPAM_WORDS` config: +0.25)
  - Author name looks like email (+0.15)
  - Mostly uppercase content (>70% of alpha chars: +0.2)
  - Score capped at 1.0; threshold 0.7 triggers auto-quarantine (`is_spam=True`)
- **Honeypot**: Hidden `website_url` field — if filled, comment is silently accepted but not processed
- **Captcha**: When `COMMENT_CAPTCHA_PROVIDER` is `altcha`, the form carries an `altcha-widget` and the submission must carry a solved payload in the `altcha` field. `captcha.verify()` (`app/services/captcha.py`) judges it. The form's own errors are reported first, so a typo does not spend the reader's proof of work. A comment without a valid payload is refused with "Please complete the verification before posting your comment."
- **Form guidance**: The comment form states that comments are held for moderation and email is not published, links the privacy notice, and sets `minlength`/`maxlength` from `COMMENT_MIN_LENGTH`/`COMMENT_MAX_LENGTH`. Stored comment bodies render line breaks through shared `white-space: pre-line` styling in every layout.

## Captcha Route (`captcha.py`)

### Challenge
- **Route**: `GET /captcha/challenge`
- **Purpose**: Mint a signed proof-of-work challenge for the comment captcha
- **Rate Limit**: `CAPTCHA_CHALLENGE_LIMIT` (default: 30/min) from `app/middleware/rate_limit.py`
- **Answers**: `404` when the captcha is off, `503` when the provider is enabled but the signing secret is missing or the challenge cannot be minted, `200` with the signed challenge and `Cache-Control: no-store` otherwise
- **Owner**: `app/services/captcha.py` mints and judges; the route only hands the challenge out

## Subscribe Routes (`subscribe.py`)

### Subscribe
- **Route**: `POST /subscribe`
- **Purpose**: Handle new subscription (only POST exists; no GET handler)

### Confirm Subscription
- **Route**: `GET /confirm/<token>`
- **Purpose**: Confirm subscriber email
- **Token Enumeration Protection**: Uses `time.sleep(TOKEN_ENUMERATION_DELAY)` (`app/routes/public/subscribe.py` (`confirm()`)) to prevent timing-based token enumeration attacks. Invalid tokens return the same success response and delay as valid ones.

### Unsubscribe
- **Route**: `GET /unsubscribe/<token>`
- **Purpose**: Unsubscribe from newsletter
- **Token Enumeration Protection**: Uses `time.sleep(TOKEN_ENUMERATION_DELAY)` (`app/routes/public/subscribe.py` (`unsubscribe()`)) to prevent timing-based token enumeration attacks. Invalid tokens return the same success response and delay as valid ones.

## Meta Routes (`meta.py`)

### Sitemap
- **Route**: `GET /sitemap.xml`
- **Purpose**: XML sitemap for search engines

### Robots.txt
- **Route**: `GET /robots.txt`
- **Purpose**: robots.txt for search engines

### Health Check
- **Route**: `GET /health`
- **Purpose**: Health check endpoint with optional `?detailed=true` and `?secret=<HEALTH_CHECK_SECRET>` query parameters
- **Auth**: Optional HMAC authentication when `HEALTH_CHECK_SECRET` is configured

### Metrics
- **Route**: `GET /metrics`
- **Purpose**: Prometheus-compatible metrics endpoint

### CSP Violation Reports
- **Route**: `POST /csp-violation`
- **Purpose**: Receives browser-generated Content-Security-Policy violation reports and logs the violated directive, blocked URI, and document URI. Parses `application/csp-report` bodies that Flask would otherwise ignore, tolerates a malformed body, rejects payloads over 64 KiB, and answers `204`.
- **Auth**: None. The endpoint is CSRF-exempt (browsers cannot attach a session token to a report) and changes no state. It is rate limited to 30 requests per minute.

### Favicon
- **Route**: `GET /favicon.ico`
- **Purpose**: Redirects to SVG favicon

## Media Routes (`media.py`)

### Uploaded File
- **Route**: `GET /static/uploads/<path:filename>`
- **Purpose**: Serves an uploaded file from the configured upload folder

The local storage backend publishes uploads under `/static/uploads/`. Flask's
own static route answers that prefix from the installation directory, so a
deployment that keeps its uploads elsewhere - every container deployment,
where the upload folder is `/data/uploads` - answered those URLs with a 404.
This route serves the configured upload folder under the same prefix, so the
URL the storage backend publishes is the URL that resolves. The nginx
configuration maps the same prefix onto the same directory, so both entry
points serve identical bytes.

### Media Download
- **Route**: `GET /media/download/<path:filename>`
- **Purpose**: Safe public download for generated attachment keys and
  signature-verified image, video, or audio objects; arbitrary unknown storage
  keys are rejected
- **Headers**: `Content-Type: application/octet-stream`,
  `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, and
  `Cache-Control: private, no-store`
- **Streaming**: Local storage serves with `send_file(..., conditional=True)`
  (range-capable); S3 streams `open_stream()` in 64 KiB chunks and closes the
  body on completion or error, so memory use does not scale with file size

## Error Handlers (`app/routes/errors.py`)

Registered as `app_errorhandler` on the `errors` blueprint, so they apply globally to all 404, 500, and 413 responses.

| Code | Handler | Behavior |
|------|---------|----------|
| 404 | `not_found()` | Renders `404.html` with recent posts list; returns HTTP 404 |
| 500 | `internal_error()` | Logs exception with request path, renders `500.html` with recent posts; returns HTTP 500 |
| 413 | `handle_large_request()` | Flashes error message with `MAX_UPLOAD_SIZE` in MB, redirects to referrer or admin dashboard (POST only — flash/redirect) |

**Shared helper:** `_get_recent_posts(limit)` fetches up to `limit` published posts for error page display. Catches `OperationalError`/`IntegrityError` and returns an empty list if the database is unavailable, so error pages still render gracefully.

## See Also
- [RSS/Feeds](rss-feeds.md) - RSS, Atom, JSON feeds
- [Admin Routes](admin-routes.md) - Admin dashboard routes
- [API Routes](api-routes.md) - REST API endpoints
