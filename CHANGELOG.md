# Changelog

All notable changes to DevLog will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Release status

**DevLog has no tagged releases yet.** The package version in `pyproject.toml`
is `1.0.0`, but no `vX.Y.Z` tag has been pushed, so there is no published
release history to record.

Everything below therefore sits under **[Unreleased]** and describes the work
accumulated for the current version. When the first release is tagged, move the
`[Unreleased]` section under a `[X.Y.Z]` heading with its date, as described in
[RELEASE.md](RELEASE.md).

## [Unreleased]

### Added

**Self-hosted comment captcha**
- Commenting can require a proof of work, and the widget, the challenge
  (`GET /captcha/challenge`) and the verification all run on this host, so no
  reader reaches a third party and no cookie is set
- Off by default. `COMMENT_CAPTCHA_PROVIDER=altcha` together with a
  `COMMENT_CAPTCHA_SECRET` turns it on; `scripts/deploy.sh --captcha` does
  both and generates the secret
- A verified solution is claimed once, so it cannot be posted twice

**One-command deployment**
- `scripts/deploy.sh` deploys the current checkout onto a server. `--docker`
  builds and starts the Compose stack, `--native` installs a virtualenv, the
  service account, the configuration and the systemd units. Both paths
  generate the secrets that are missing, wait for `/health` to answer and
  print the public URL, the admin URL and where the credentials live
- `--domain NAME` adds Caddy with automatic TLS in the Compose path, and
  installs the rendered Caddyfile on the host in the native path
- `--dry-run` prints the plan and changes nothing

**Caddy in the Compose stack**
- A `caddy` service terminates TLS with automatic certificates for
  `CADDY_DOMAIN` and proxies to the blog. It sits in the `reverse-proxy`
  profile; the `nginx` service, which needs hand-staged certificates, moved
  to its own `nginx` profile so the two never claim port 80 together

**Threaded replies**
- Comments already carried a `parent_id` and the post page already drew the
  thread, but nothing on the page let a reader answer a comment. A comment now
  carries a Reply link that opens the form inside the comment being answered,
  at `/post/<slug>?reply_to=<id>#comment-<id>`
- The form is one per page rather than one under every comment: a
  fifty-comment thread carries the three fields the reader is using and
  nothing else, the link needs no script, and the URL can be kept or shared
- A thread stops at three levels (`MAX_COMMENT_DEPTH`). The deepest comment
  carries no Reply link, and a reply posted at that depth is attached to the
  nearest ancestor that still has room instead of being refused, so the limit
  never costs a reader what they typed. `Comment.depth` walks the chain with
  a bound and a seen set, so a hand-edited row that points at itself reports a
  depth instead of hanging the page
- A reply attaches only to an approved comment on the same post. A comment
  awaiting moderation is not a target, so a guessed `?reply_to=` cannot
  confirm that a held comment exists, and a reply aimed at one starts its own
  thread
- After a reply the reader lands on `#comment-<parent>` rather than the top
  of the post
- 15 tests for the reader-facing half, covering the target on the page and on
  the submit path, the depth clamp, the two forms' field ids, the closed
  comments case and the anchor, plus two for the bounded depth walk
- Two browser tests measure the reply form at 390px, the width of a phone.
  The page does not scroll sideways, the panel stays inside the screen at
  325px with 291px fields, the deepest comment offers no Reply link at that
  width, and a reply tapped on the phone lands under its parent

**Comment moderation rules**
- A rule is a regular expression with one of three actions: hold the comment
  in the queue with a reason, mark it as spam, or drop it silently, the same
  way the honeypot does. Rules are managed at `/admin/comments/rules`, which
  also carries a test box that runs every rule against sample text
- Patterns match the comment body, case-insensitively. A pattern is capped at
  200 characters and the body is scanned up to the configured comment maximum
  (5000 characters by default). Matching runs
  in a separate interpreter that is stopped after 250ms, so a pattern that
  backtracks, such as `(a|aa)+`, delays one submission by that limit and
  cannot hold a worker. A group that repeats while it already contains an
  unbounded repeat is refused when it is saved, which keeps the obvious
  mistake out of the table
- The rules page takes a pasted list, one pattern per line with one action for
  the list. Lines that are refused or that already have a rule are counted in
  the message and the rest are still added
- Rules can be selected and deleted together, beside the per-row enable and
  delete controls
- Evaluation fails open. A rule that cannot compile, or a table that cannot be
  read, leaves the comment to the existing heuristic and the queue
- `Comment.moderation_reason` records why a comment was held, and the queue
  shows the reason beside the spam score
- The migration `add_comment_rules_and_reasons` adds the rules table and the
  reason column, so an existing site starts with no rules and unchanged
  comments
- The queue is now linked from the admin navigation; before this it was
  reachable only by typing the URL. Every moderation action is written to the
  admin audit log
- The queue gained reject, mark-as-spam and bulk approve, reject, spam and
  delete. Reject sends an approved comment back to the queue without deleting
  it, which the queue could not do before
- Deleting a comment now deletes its replies. The replies were previously
  promoted to top-level comments and stayed visible on the public page

**GitHub stars on projects**
- A switch in the admin's Site section, "Show GitHub stars on projects", that
  puts each project's star count back on the page. It is off by default:
  the counts are read from GitHub, so they drift, and a count that is out of
  date is better left off the page than shown
- With the switch off, no visitor sees a star count anywhere: the chip on
  the project's row in the projects table, the badge on the card in the
  "Selected work" shortlist, the "Stars" fact on the project's own page,
  the "N stars" line under the repository link, the "Stars" row in the
  shell's properties panel, and the "Stars" order on the projects table.
  The counts stay in the database, so the switch brings them all back
- `SiteSettings.show_github_stars` carries the choice, and the migration
  `add_github_stars_setting_to_sitesettings` adds the column with a server
  default of false, so an existing site keeps its counts hidden
- The shell reads the switch from the site settings on every request and
  fails closed: a site whose settings cannot be read shows no counts, so a
  broken read cannot put back a number the owner has turned off

**The Bindery skin**
- A fifteenth shell skin, `bindery`, that dresses the same engineering-shell
  layout as a bound working book: a near-black morocco ground blind-tooled
  with a grey lattice, cool laid paper for the light scheme, opaque boards
  instead of panes of glass, and every mark cut by a tide line so that one
  drawing is printed twice, the half below the line in the lead ink. The Glass
  default, the two pixel choices, Lucid, Aurora, Ember, Cobalt, Basalt,
  Meridian, Glacier, Cardinal, Verdant, Citron, Tidemark and the classic
  layout are all unchanged
- `app/static/css/bindery.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.bindery-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is a pairing no other skin owns: a cold black cover with an
  azure lead ink, a coral seal and silver fittings, a category tier of
  cyan, coral, periwinkle, jade, pale steel, teal and azure, and a blind
  tooling ruled in a slight grey rather than in an ink. There is no violet
  in it, and `tests/test_css_contracts.py` audits the sheet for one
- The skin carries **both** of its schemes in the sheet — the cover and the
  laid paper one — so it follows the site's colour-scheme toggle rather than
  fighting it
- An icon sprite of its own at
  `app/templates/shell/_bindery_icons.html`: twenty-five glyphs, each one
  drawing written once in the sprite's `defs` block and printed twice, cut
  by a tide line so that the half above the line takes the ink of the text
  and the half below it is printed in the lead ink. This is the Tidemark
  skin's mark language, so two skins in the house now share one
- The chrome is a board, not glass: the skin gives the house's glass tokens
  hard values — `--glass-surface` is the board and `--glass-blur` is
  `none` — and leaves the rules that consume them alone. The one ornament
  is a headband of silver and azure painted into the lower border of the
  top bar and run out to nothing as it crosses the page, with a silver tack
  at the head of the navigator and the properties panel
- The brand mark is a silver plate with the letter cut into it, and the plate
  and the letter swap inks between the schemes so that the letter reads in
  both: 13.04:1 on the dark plate and 5.68:1 on the light one
- The skin is registered additively: `SITE_SKIN_BINDERY` joins
  `SITE_SKINS`, the context processor grows an `is_bindery_skin` flag,
  and the admin settings offer it beside the site layout

**The Tidemark skin**
- A fourteenth shell skin, `tidemark`, that dresses the same
  engineering-shell layout as a marine survey sheet: a tide-water teal
  ground with a chart grid ruled over it, bone paper for the light scheme,
  matte panels instead of panes of glass, and every mark cut at the
  waterline so that one shape prints in two inks. The Glass default, the
  two pixel choices, Lucid, Aurora, Ember, Cobalt, Basalt, Meridian,
  Glacier, Cardinal, Verdant, Citron and the classic layout are all
  unchanged
- `app/static/css/tidemark.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.tidemark-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is a hue family no other skin owns: tide-water teal and
  bone paper with a sea-foam mint lead ink, an aqua that prints below the
  waterline, and brass, rust, slate and kelp for the category tier. There
  is no violet in it, and `tests/test_css_contracts.py` audits the sheet
  for one
- The skin carries **both** of its schemes in the sheet — the deep water
  and the bone paper one — so it follows the site's colour-scheme toggle
  rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_tidemark_icons.html`: twenty-five glyphs whose
  geometry is authored once in `<defs>` and drawn twice, the upper half
  in the lead ink and the lower half in the water's colour, each half
  clipped by its own `<clipPath>`. One shape in one place in two inks,
  which is neither a shadow, nor an echo, nor a misregistered plate
- The chrome is a panel, not glass: the skin gives the house's glass
  tokens hard values — `--glass-surface` is the panel and `--glass-blur` is
  `none` — and leaves the rules that consume them alone. The one ornament
  is a tide line painted into the lower border of the top bar
- The categories take Tidemark's own hues rather than the site's GitHub
  colours, the second ink is a plate colour that never paints a word, and
  the house's square in front of every filter chip is switched off — a
  bullet beside an icon says the same thing twice
- The skin is registered additively: `SITE_SKIN_TIDEMARK` joins
  `SITE_SKINS`, the context processor grows an `is_tidemark_skin` flag,
  and the admin settings offer it beside the site layout

**The Citron skin**
- A thirteenth shell skin, `citron`, that dresses the same engineering-shell
  layout as a two-colour letterpress: a warm ink-black ground under a
  wash of citron and a second ink of vermilion, chrome printed as an
  opaque card rather than a pane of glass, and marks printed twice by two
  plates that do not line up. The Glass default, the two pixel choices,
  Lucid, Aurora, Ember, Cobalt, Basalt, Meridian, Glacier, Cardinal, Verdant
  and the classic layout are all unchanged
- `app/static/css/citron.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.citron-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is neither a recolouring of another skin nor a second green:
  citron and vermilion over warm ink-black, with bronze, gold, paper,
  steel and clay around them. The gradient runs *inside* the lead ink —
  bright citron through citron to gold — because a fill that spans two inks
  cannot carry one readable text colour at both ends, and it is used four
  times: the brand mark, the primary button, the chosen chip and the
  subscribe button. It is never a fill behind a paragraph of text
- The skin carries **both** of its schemes in the sheet — the warm ink-black
  ground and the citron-tinted paper one — so it follows the site's
  colour-scheme toggle rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_citron_icons.html`: twenty-five glyphs whose geometry
  is authored once and printed twice, the second plate offset 2.1 units down
  and to the right in the second ink. The second plate is a different hue
  rather than a darker one, so the mark reads as misregistration rather than
  as a drop shadow
- The chrome is printed card, not glass: the skin gives the house's glass
  tokens hard values — `--glass-surface` is the card and `--glass-blur` is
  `none` — and leaves the rules that consume them alone
- The categories take Citron's own hues rather than the site's GitHub
  colours, the tier in each scheme is built to avoid the second ink's hue,
  and the house's square in front of every filter chip is switched off — a
  bullet beside an icon says the same thing twice
- The skin is registered additively: `SITE_SKIN_CITRON` joins `SITE_SKINS`,
  the context processor grows an `is_citron_skin` flag, and the admin
  settings offer it beside the site layout

**The Verdant skin**
- A twelfth shell skin, `verdant`, that dresses the same engineering-shell
  layout as a greenhouse at night: a deep pine ground with one living wash
  of green behind it, glass panes that carry that light on, a green seam
  along their top edge, and marks drawn as a single trace on a board that
  ends in a pad. The Glass default, the two pixel choices, Lucid, Aurora,
  Ember, Cobalt, Basalt, Meridian, Glacier, Cardinal and the classic
  layout are all unchanged
- `app/static/css/verdant.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.verdant-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is neither a recolouring of another skin nor Basalt's machine
  green: a living green over a deep pine ground, with moss, lime, aqua,
  gold, clay, slate and bone around them. The gradient runs from a young
  bright leaf through the green to the deep shade at the root — a plant
  doing something — and it is used four times: the brand mark, the primary
  button, the chosen chip and the subscribe button. It is never a fill
  behind a paragraph of text
- The skin carries **both** of its schemes in the sheet — the pine ground
  and the pale paper one — so it follows the site's colour-scheme toggle
  rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_verdant_icons.html`: twenty-five glyphs whose
  geometry is authored once, drawn in one weight in straight runs joined at
  right angles, and terminated in a solid pad — the way a copper trace ends
  in a land pad
- The categories take Verdant's own hues rather than the site's GitHub
  colours, and the house's square in front of every filter chip is
  switched off — a bullet beside an icon says the same thing twice
- The skin is registered additively: `SITE_SKIN_VERDANT` joins
  `SITE_SKINS`, the context processor grows an `is_verdant_skin` flag, and
  the admin settings offer it beside the site layout

**The Cardinal skin**
- An eleventh shell skin, `cardinal`, that dresses the same
  engineering-shell layout as a piece of red hardware: a blackened oxblood
  ground with one hot wash of cardinal red behind it, glass panes that
  carry that light on, a hot seam along their top edge, and marks drawn
  twice in the same place — a sleeve at a fraction of its strength with the
  bright filament running inside it. The Glass default, the two pixel
  choices, Lucid, Aurora, Ember, Cobalt, Basalt, Meridian, Glacier and the
  classic layout are all unchanged
- `app/static/css/cardinal.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.cardinal-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is neither purple nor a recolouring of another skin: a hot
  cardinal red over blackened oxblood, with ember, amber, jade, steel, bone
  and taupe around them. The gradient runs from the brightest red through
  the signal to the deep scarlet — a current doing something — and it is
  used four times: the brand mark, the primary button, the chosen chip and
  the subscribe button. It is never a fill behind a paragraph of text
- The skin carries **both** of its schemes in the sheet — the oxblood ground
  and the pale paper one — so it follows the site's colour-scheme toggle
  rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_cardinal_icons.html`: twenty-five glyphs whose
  geometry is authored once and drawn twice in the same place — the sleeve
  and the filament inside it
- The categories take Cardinal's own hues rather than the site's GitHub
  colours, and the house's square in front of every filter chip is
  switched off — a bullet beside an icon says the same thing twice
- The skin is registered additively: `SITE_SKIN_CARDINAL` joins
  `SITE_SKINS`, the context processor grows an `is_cardinal_skin` flag, and
  the admin settings offer it beside the site layout

**The Glacier skin**
- A tenth shell skin, `glacier`, that dresses the same engineering-shell
  layout as a pane of blue ice: an abyss-blue ground with the light coming
  through it, glass panes that carry that light on, a cold seam along
  their top edge, and marks drawn twice — once hard and once as the echo
  of themselves. The Glass default, the two pixel choices, Lucid, Aurora,
  Ember, Cobalt, Basalt, Meridian and the classic layout are all unchanged
- `app/static/css/glacier.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.glacier-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is neither purple nor a recolouring of another skin: frost,
  ice and melt on an abyss-blue ground, with mint, amber, indigo, coral
  and slate around them. The gradient runs frost to ice to melt — light
  through a block of ice — and it is used four times: the brand mark, the
  primary button, the chosen chip and the subscribe button. It is never a
  fill behind a paragraph of text
- The skin carries **both** of its schemes in the sheet — the abyss-blue
  ground and the pale paper one — so it follows the site's colour-scheme
  toggle rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_glacier_icons.html`: twenty-five glyphs whose
  geometry is authored once and drawn twice — the mark and its echo
- The categories take Glacier's own hues rather than the site's GitHub
  colours, and the house's square in front of every filter chip is
  switched off — a bullet beside an icon says the same thing twice
- The skin is registered additively: `SITE_SKIN_GLACIER` joins
  `SITE_SKINS`, the context processor grows an `is_glacier_skin` flag, and
  the admin settings offer it beside the site layout

**The Meridian skin**
- A ninth shell skin, `meridian`, that dresses the same engineering-shell
  layout as a piece of hardware with a light on it: a deep petrol ground
  with one warm wash of gold in the corner of the room and cold water
  everywhere else, glass panes with a warm seam along their top edge, and
  marks drawn twice over — a faint fill of their own colour under a firm
  outline. The Glass default, the two pixel choices, Lucid, Aurora, Ember,
  Cobalt, Basalt and the classic layout are all unchanged
- `app/static/css/meridian.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.meridian-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The palette is neither purple nor a recolouring of another skin: petrol
  and aqua, with gold, seafoam, coral, lagoon and sky around them. The
  gradient runs gold to aqua to seafoam — a sunrise over water — and it is
  used four times: the brand mark, the primary button, the chosen chip and
  the subscribe button. It is never a fill behind a paragraph of text
- The skin carries **both** of its schemes in the sheet — the deep petrol
  ground and the pale paper one — so it follows the site's colour-scheme
  toggle rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_meridian_icons.html`: twenty-three glyphs on a
  twenty-four pixel grid, every closed shape drawn twice over
- The categories take Meridian's own hues rather than the site's GitHub
  colours, and the house's square in front of every filter chip is
  switched off — a bullet beside an icon says the same thing twice
- The skin is registered additively: `SITE_SKIN_MERIDIAN` joins
  `SITE_SKINS`, the context processor grows an `is_meridian_skin` flag, and
  the admin settings offer it beside the site layout

**The skin preview**
- The admin's skin picker carries a **preview toggle** for the Meridian skin:
  a switch that wears the skin on the public site without saving it, so an
  operator can look at a skin — in both its grounds — before committing to
  it. The saved `site_skin` is never touched by a preview
- The toggle mints a **signed, expiring link** (an HMAC over the skin and the
  expiry under the application's secret key, the same shape as the post
  preview links). The link is absolute, so it can be handed to somebody else
  as it is — a preview only the operator can see is not a demo. Opening it
  wears the skin for that session alone, for two hours
- The public chrome **says when a preview is on**: the status bar carries a
  `PREVIEW: MERIDIAN` chip with a **Stop** button, because a reader who is
  being shown a preview should know it and should be able to leave it
- `app/services/skin_preview.py` owns the signature and the session state,
  `app/routes/public/skin_preview.py` owns the public side, and the admin
  endpoints live beside the other settings routes. Twenty new tests cover
  the flow, including that the classic layout is never dressed by a preview

**The Basalt skin**
- An eighth shell skin, `basalt`, that dresses the same engineering-shell
  layout as a piece of basalt: a machine-green signal on a carbon-black ground
  under a woven twill, chrome of smoked graphite laid over it, and marks
  drawn as machine parts taken apart. The Glass default, the two pixel
  choices, Lucid, Aurora, Ember, Cobalt and the classic layout are all
  unchanged
- `app/static/css/basalt.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.basalt-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The chrome is **smoked**: `--glass-surface` is the graphite plate colour
  held back to eighty per cent and `--glass-blur` saturates *below* one
  hundred per cent, so every pane built out of the glass tokens becomes
  carbon seen through smoke. This is the site's fifth pane material, after
  glass, Aurora's glass, Cobalt's tinted laminate and Ember's matte plate
- The skin carries **both** of its schemes in the sheet — the carbon-black
  ground and the pale concrete one — so it is a complete design system in
  two grounds rather than a recolouring of the active theme, and it follows
  the site's colour scheme rather than replacing it
- The ground is a **twill woven in CSS** out of two crossing diagonal
  repeats, cut like a carbon panel, with a green bloom above it and a steel
  bloom below. It is the first skin whose ground is a material rather than
  a light
- The chrome speaks in **one voice**: IBM Plex Mono, set as a machine
  stencil, for every label, heading and value in the properties panel. It is
  the one face no other skin wears, and the reading column deliberately
  keeps the house's own face
- The sprite in `app/templates/shell/_basalt_icons.html` is drawn as
  **exploded assemblies** — a machine part taken apart into two to five
  solid straight-edged pieces, with air between them. No strokes, no
  curves and no primitives beyond paths. The GitHub mark is the shared
  brand silhouette the other skins already draw
- The skin is registered additively: `SITE_SKIN_BASALT` joins
  `SITE_SKINS`, the context processor grows an `is_basalt_skin` flag, and
  the admin settings offer it beside the site layout

**The Cobalt skin**
- A seventh shell skin, `cobalt`, that dresses the same engineering-shell
  layout as a drafting table: azure and cobalt blue on a midnight-navy
  ground, panes of tinted laminate laid over that ground, a fine blueprint
  grid ruled under the whole window, and three voices of type — Atkinson
  Hyperlegible for the interface, Cascadia Code for the display headings,
  Fira Code for the code. The Glass default, the two pixel choices, Lucid,
  Aurora, Ember and the classic layout are all unchanged
- `app/static/css/cobalt.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.cobalt-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The chrome is **tinted**: `--glass-surface` is the panel colour held
  back to seventy-eight per cent and `--glass-blur` saturates as well as
  blurs, so every pane built out of the glass tokens becomes a laminate of
  the site's own azure. This is the site's fourth pane material, after
  glass, Aurora's glass and Ember's matte plate
- The skin carries **both** of its schemes in the sheet — the midnight-navy
  ground and a pale blue paper — so it follows the site's colour-scheme
  toggle rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_cobalt_icons.html`: twenty-five glyphs on a
  twenty-four pixel grid, drawn as solid filled silhouettes with no
  strokes and no primitives beyond paths
- The categories take Cobalt's own hues rather than the site's GitHub
  colours, and the ground is ruled rather than washed — a fine blueprint
  grid under the whole window, with an azure wash above it and a teal
  counter-glow below

**The Ember skin**
- A sixth shell skin, `ember`, that dresses the same engineering-shell
  layout as a warm instrument panel: a deep espresso ground lit by one
  copper glow, matte plates cut against that ground rather than laid over
  it, corners machined to four pixels and less, and three voices of type —
  IBM Plex Sans for the interface, Spline Sans Mono for the display
  headings, JetBrains Mono for the code. The Glass default, the two pixel
  choices, Lucid, Aurora and the classic layout are all unchanged
- `app/static/css/ember.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.ember-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The chrome is **matte**: `--glass-surface` is the plate colour and
  `--glass-blur` is `none`, so every pane built out of the glass tokens
  becomes an opaque plate without a rule of its own. This is the site's
  third pane material, after glass and Aurora's glass
- The skin carries **both** of its schemes in the sheet — the espresso
  ground and a warm bone paper — so it follows the site's colour-scheme
  toggle rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_ember_icons.html`: twenty-five glyphs on a
  twenty-four pixel grid, with butt caps and mitred joins — the squared
  end of the site's skins, where Aurora's are round and the pixel set's
  are whole blocks
- The categories take Ember's own hues rather than the site's GitHub
  colours, and the accent is a flat fill: the one gradient in the sheet is
  the scrim that fades a post's cover photograph into the ground

**The Aurora skin**
- A fifth shell skin, `aurora`, that dresses the same engineering-shell
  layout as a piece of modern software: a deep indigo ground lit by three
  washes of light, glass panes that carry that light through them, soft
  corners held to the site's scale, and three voices of type — Inter for
  the interface, Space Grotesk for the display headings, JetBrains Mono for
  the code. The Glass default, the two pixel choices, Lucid and the classic
  layout are all unchanged
- `app/static/css/aurora.css` is the skin's sheet. It is render-blocking
  and last in the document, and every rule in it is scoped under
  `.public-shell.aurora-skin`, so the classic layout — the blog's own
  chrome — is not the skin's business
- The skin carries **both** of its schemes in the sheet: a deep indigo
  ground for the dark scheme and a paper ground for the light one, each
  with the same three washes thinned to suit. It follows the site's
  colour-scheme toggle rather than fighting it
- A hand-drawn icon sprite of its own at
  `app/templates/shell/_aurora_icons.html`: twenty-five glyphs on a
  twenty-four pixel grid, with round caps and round joins — the soft end of
  the site's skins, where Lucid's are square and the pixel set's are whole
  blocks
- The categories take Aurora's own hues rather than the site's GitHub
  colours, and the gradient — violet to rose — is a mark, a button and a
  rule, never a fill behind a paragraph of text

**Pixel Horizon**
- A third opt-in shell skin, `pixel-horizon`, that reuses the pixel skin's
  hard-edged chrome and sprite icons and adds an original twilight pixel-art
  background. The existing Glass default and classic layout remain unchanged
- `app/static/css/pixel-horizon.css` is render-blocking and scoped to the
  Pixel Horizon shell; the illustration is bundled at
  `app/static/img/pixel-horizon-background.jpg`

**The pixel skin**
- A second skin for the shell: `SiteSettings.site_skin`, chosen in the admin
  beside the site layout. `glass` is the chrome the site has worn since the
  shell was built and remains the default; `pixel` is the other one — hard
  edges instead of soft ones, opaque panes instead of blurred ones, block
  shadows instead of hazes, sprite icons instead of stroked ones, and motion
  that steps instead of motion that eases. The column carries the choice
  rather than a boolean, so a third skin can be added without another
  migration
- `app/static/css/pixel.css` — the skin's sheet. It is loaded render-blocking
  and last in the document: every other public sheet is deferred, and a
  deferred sheet is not in force at the first paint, so the reader would see
  the glass chrome and then the chrome would change under them. Every rule in
  it is scoped under `.public-shell.pixel-skin`, so the classic layout — the
  blog's own chrome — is not the skin's business
- **Pixelify Sans** and **Silkscreen**, bundled self-hosted under the SIL Open
  Font License. Pixelify Sans is the display face: the brand, the panel's
  heading, the page's headline, the post's title. Silkscreen is the bitmap
  face: the shell's small chrome labels, at its own sixteen-pixel step. They
  are declared in the skin's own sheet and not in `base.css`, so a reader who
  does not wear the skin never fetches them, and they are not offered in the
  font registry — they are part of the skin, not a choice about body text
- A hand-drawn icon sprite — thirteen glyphs on a sixteen-by-sixteen grid,
  whole pixels and integer coordinates — at
  `app/templates/shell/_pixel_icons.html`. The GitHub mark and the RSS mark
  are brand marks and keep their own shapes
- **Pixel Noir** and **Pixel Paper**, two palettes authored for DevLog and
  drawn for a chrome that has no blur and no rounded corner: a limited set of
  colours with hard borders, in the same way "Engineering Shell" and
  "Engineering Shell Light" were authored for DevLog
- **Pixel Dither**, a bundled backdrop: an ordered dither of two squares in
  every sixteen, on the diagonal
- A pixel mark for the favicon, at `app/static/img/pixel/favicon.svg`

**Project repository facts**
- `projects.category`, `projects.language`, `projects.github_stars`,
  `projects.topics`, `projects.license` and `projects.archived` — the facts
  about a repository that are worth stating plainly, kept out of the Markdown
  body because they are facts about the repository and not prose about it.
  `category` is the semantic grouping the portfolio page presents the work by,
  separate from the landing layout, which is a presentation choice
- `app.services.portfolio` groups the portfolio by category, draws each
  project card in its category's colour, and counts stars and languages

**Project maturity and version**
- `projects.status` — how finished the work is, on a four-word vocabulary:
  `stable`, `beta`, `alpha` and `experimental`. It is a field the author sets,
  not a value derived from the repository, because "how finished is this" is a
  judgement and the repository cannot make it. The vocabulary and its labels
  live in `app.services.portfolio` (`STATUSES`, `STATUS_KEYS`, `STATUS_LABELS`,
  `STATUS_COLORS`) and the admin editor offers exactly these four
- `projects.version` — the release the project is on, up to 32 characters. It is
  optional: a project with no release states no version rather than an empty
  one. The admin editor has a field for it, and `scripts/dev_seed_projects.py`
  fills it from the latest GitHub release tag where the repository has one
- `projects.featured` — whether the project is in the shortlist. It is a flag
  rather than a list, so the shortlist is read from the projects themselves and
  there is no second copy of it to keep in step
- The **contact inbox** — a `contact_messages` table, the messages the contact
  form has received. A message is stored before it is notified, so the
  administrator can read it whether or not the mail server is working
- `eggstack/eggpass` — a local, OpenAI-compatible proxy for Grok and ChatGPT,
  signed in over OAuth with your own subscription. Its prose is written from
  its README, and its facts — stars, language, licence, topics — are read
  live from the GitHub API like every other project
- The status is drawn as a badge — a small uppercase mono label on a 12% tint
  of its own colour — in the portfolio table and in the project's properties
  panel, using the new `--status-*` palette in `base.css`

**Project layouts**
- `shell` project landing layout — an identity bar, a metadata toolbar, the
  body column, a properties rail and a status bar, painted entirely from theme
  tokens so it follows whichever theme the site — or the project — uses

**Site chrome**
- `shell` site layout — the navbar becomes the topbar, and a toolbar, a tree
  navigator, a properties panel and a status bar frame the public pages the
  way an engineering workspace does. Chosen per site in Settings, painted
  entirely from theme tokens

**Homepage**
- `portfolio` homepage kind — the root address renders the portfolio landing
  page: every published project with the counts and the categories that
  describe them. The project directory keeps its own address in every
  configuration

**Themes**
- `Engineering Shell` and `Engineering Shell Light` bundled themes, the
  palette the `shell` layout was drawn against; the catalogue now holds 52
  themes


**Blog and content**
- Posts, pages, tags, post series, comments, media library and short URLs
  (`/s/<base62>`) with permanent per-post codes
- SQLite with WAL journalling and FTS5 full-text search — prefix matching
  (2–4 characters), did-you-mean suggestions and highlighted snippets
- Feeds: RSS 2.0 (`/rss`), Atom 1.0 (`/atom`), JSON Feed 1.1 (`/json`), plus
  per-tag and per-series variants, all with ETag conditional GET
- Newsletter with double opt-in confirmation, scheduled daily digest, retry
  handling and one-click unsubscribe
- Analytics: page views, share events, traffic-source categorisation
  (Direct / Search / Social / Other), a dashboard and `/admin/analytics`
- Multi-admin support with admin session tracking, IP binding, per-role
  access (admin and author) and a full audit log
- TOTP two-factor authentication with single-use backup codes
- Public site identity: visitor login and account pages, author pages, a
  pages index, per-page navigation entries, footer column toggles, a profile
  editor and a post author selector
- Syntax highlighting for fenced code blocks, with a copy button and token
  colours taken from the active theme
- A capped reading measure: the prose column is 34 em wide and centred, so a
  line of text is 65–75 characters long instead of 85–94, at every viewport
- A themed placeholder for posts with no cover image — a line-art mark that
  takes its colour from the active theme instead of hard-coding one
- A two-column post list: the index shows two cards per row from 1024px, with
  a tighter card and a summary clamped to two lines
- A capped tag row on post cards: a card shows at most four tags and names the
  number it hides, and the post page lists the whole set
- One shared voice for the structural elements — the table-of-contents title,
  the share label and the sidebar headings

**Halloy theme system**
- 56 bundled Halloy `.toml` themes, with the root `themes/` directory acting
  as the authoring catalogue
- Typed theme model (`BlogTheme`) of 52 colour tokens — 43 `RGB` and 9
  `RGBA` — emitting 52 CSS custom properties and 40 backwards-compatible
  aliases
- Theme registry with caching, external override directory, accessibility
  diagnostics with severity classification, and a visitor colour-scheme
  switcher (system / dark / light)
- Appearance layer for font families and page backdrops
- Two derived text roles — `--text-caption` for small-but-readable text and
  `--accent-text` for accent-coloured text — each guaranteed to clear the
  WCAG AA 4.5:1 floor on every surface it can land on

**Operations**
- Typed configuration package (`app/config/`) with 22 section dataclasses plus
  the top-level `DevLogConfig`, resolved as environment variables >
  `config.toml` > built-in defaults
- Standalone `devlog` operator CLI: `config`, `admin`, `db`, `themes`,
  `backup`, `data`, `media`, `onboard`, `paths`, `deploy`, `doctor`, and the
  `start` / `stop` / `restart` / `status` / `logs` lifecycle commands
- `devlog doctor` diagnostics: 78 checks across 20 categories, with parallel
  execution, category filtering and safe fixes
- Filesystem layout system with install modes, legacy discovery and a
  migration planner/executor
- First-run and reconfiguration onboarding (`devlog onboard detect|plan|run|resume`)
- Deployment rendering for systemd, Compose, reverse proxy and logrotate, with
  drift detection (`devlog deploy render|install|check`)
- One-shot installer with versioned layout, atomic symlink, SHA-256 checksum
  verification and release artifacts
- Docker Compose deployment with explicit `production`, `reverse-proxy` and
  `backup` profiles, a multi-stage image and a non-root user
- Celery and Redis for newsletter delivery, webhook delivery, image variants
  and backups
- Webhooks with per-target SSRF protection, HMAC signing, retries and
  encrypted secrets at rest
- Backups with optional gzip compression, AES-256-GCM encryption, PBKDF2 key
  derivation and integrity verification
- Pluggable media storage: local filesystem by default, or S3-compatible
  object storage with `STORAGE_BACKEND=s3`
- Health endpoints: unauthenticated basic `/health` and secret-gated
  detailed mode, plus an opt-in Prometheus `/metrics` endpoint


### Changed

**Deployment moved to one script**
- The Compose stack is the canonical deployment and the native install stays
  available for small hosts without Docker, but both are driven by
  `scripts/deploy.sh` instead of by hand-written `.env` edits
- `docker compose up -d` without a profile used to start nothing and exit 0.
  The deploy script writes `COMPOSE_PROFILES` into `.env`, so the stack
  starts with a plain `docker compose up -d`
- The proxy services no longer declare `depends_on` for the blog service.
  The dependency crossed a profile boundary and made `--profile`
  `reverse-proxy` fail with `service nginx depends on undefined service`
- **One owner loads the env file.** `run.py` called a bare `load_dotenv()`,
  which looked for a `.env` by walking up from the source tree and ignored
  `DEVLOG_ENV_FILE`, while `app/config_legacy.py` loaded the file the resolver
  had selected. Two entry points could therefore read two different files.
  `app/config/paths.py` now owns the loading as well as the resolution:
  `load_env_file_into_environment()` resolves the env file and puts it into the
  process environment, and both `run.py` and `app/config_legacy.py` go through
  it. A variable already exported in the environment still wins over the file
- **Malformed integer configuration could abort startup.** Invalid values for
  `database_pool_size`, `database_max_overflow`, `database_pool_recycle` and
  `proxy_count` now log a warning and use their dataclass defaults instead of
  raising an uncaught `ValueError`.
- **The upload-size error handler repeated the redirect guard's section check.**
  `handle_large_request()` now passes `/admin` directly to `safe_redirect_url()`,
  which already falls back to the public index when the referrer is outside the
  admin section.
- **An interrupted followed command could leave its child unreaped.** After
  `follow_command()` kills a child that outlives the termination grace period,
  it now waits for that process to exit.
- **Site-data import re-synced posts it had skipped.** `import_site_data()` now
  synchronizes FTS only for posts it creates; `db.rebuild_fts` remains the
  explicit doctor safe-fix for a drifted index.
- The **legacy configuration module now resolves `.env` the same way the typed
  loader does.** `app/config_legacy.py` used to call `load_dotenv()` with no
  path, which found a `.env` by walking up from the source tree rather than
  from the working directory, and ignored `DEVLOG_ENV_FILE` entirely. It now
  resolves the env file through `resolve_env_file_path()` in
  `app/config/paths.py` — the `--env-file` argument, then `DEVLOG_ENV_FILE`,
  then the system, XDG and home paths, then the working-directory `.env` —
  so the legacy globals, the typed loader and the operator CLI all read the
  same file. A deployment that exports `DEVLOG_ENV_FILE` is unaffected; a
  checkout that relied on a `.env` above the source tree no longer finds one

- The **tag chip stopped being a button.** A tag is a name, and a name is
  not a target: the 44px minimum belongs to a finger, and it was being paid
  on every chip of every card, where the row of them became the loudest
  thing on the page. The chip is 26px on the desktop now, which takes a
  card's tag block from 96px to 60px, the card body from 300px to 264px and
  the card itself from 483px to 441px at 1280x900, and the 44px target comes
  back where the pointer is coarse. The chip keeps its own line box — the
  body's 1.6 is for running text and a chip is a label — so the 26px floor
  is the chip's real height rather than a number the rule states and the
  chip ignores

- The **shell's column kept a 32px gutter.** At 22px the document sat close
  enough to the glass panels to read as part of them. The gutter is 32px
  now, and the article's margin inside the tile is that same gutter rather
  than a number of its own, so the projects, the pages, the post list and
  the article all keep one distance from the panels

- The **Verdant and Cardinal grounds went the rest of the way to black.**
  The contrast pass stopped at a dark ground; this one takes it to the
  floor. Verdant's pine is now a green-black of a luminance of 0.0007 and
  Cardinal's oxblood a red-black of 0.0004 — the colour left in each is the
  tint the wash is laid over, and nothing else. The washes were lifted to
  match, so the light in the room survives the black; the seams went to
  forty-two and forty-four per cent; the borders and the glass came further
  out of the ground. The signal keeps its hue and gets louder in practice:
  Verdant's green, Cardinal's red, each the only bright thing on the page.
  The light ground does not move at all — the paper is still paper — and
  every ink was measured again against its ground and against the stops of
  the gradient: on the near-black grounds the tightest is 6.35:1, and
  nothing in that set falls under 4.8:1

- The **Verdant and Cardinal skins went darker, with louder colour.** Both
  skins were raised for contrast. The dark grounds went down — Verdant's pine
  to a pine black, Cardinal's oxblood to a blackened oxblood near black — and
  the ink on them went up to a near-white, so the text on the dark ground now
  clears the contrast floor by a wide margin rather than a narrow one. The
  seams got hotter (the green one to thirty-six per cent, the hot one to
  thirty-eight), the borders and the glass came further out of the ground, and
  the coloured highlights — the chosen row, the held filter, the hovered card
  — carry more of their own colour than they did. The light ground stays a
  light ground: what changed there is the ink, the border and the category
  tier, which are deeper, and the seams, which are louder. Nothing else on the
  site was touched, and every pair that changed was measured against the AA
  floor — the tightest of the twenty-four is 4.92:1

- The **filter row carries one mark, not two.** The house paints a small
  square in front of every filter chip on the shell's toolbar, which is how a
  skin that carries no glyph of its own says which category a chip stands
  for. Aurora, Ember, Cobalt and Basalt draw the category's own glyph in
  front of the label, and the square beside it said the same thing twice and
  made the row busy. Those four sheets now switch the house's square off, so
  a chip leads with its icon alone. Pixel Horizon and Lucid already did;
  Glass and the plain Pixel skin have no glyph and keep the square, which is
  their only mark. The house rule in `shell.css` is unchanged
- The **arrival is the shell's, and it is on every page**. The arrival used to
  be content-driven: a template asked for it by marking a block, and a panel
  that held no marked block never moved. The navigator never moved at all, the
  properties panel moved only on the home page, and the pages whose content
  had not asked for it — the about page, the log-in page, a project — arrived
  in full and said nothing. Now the navigator's entries come in one after
  another, the properties panel's blocks come in in the order they are read,
  and the page's own block arrives with them, on every page. The settled
  rendering is unchanged: every screenshot is pixel-identical
- The **arrival begins from a visible state**. The arrival faded an element
  in from nothing, and an element at zero opacity is not painted at all — so
  the browser had no candidate for the page's largest content until the fade
  was nearly finished. The home page's headline was reported as its largest
  contentful paint half a second after it had already arrived, and the paint
  it was waiting for was the one it had been given at the first frame. The
  arrival now begins from an opacity the reader can see, and the same fade
  is still there: the home page's largest contentful paint is now its first
  paint, and every public page's is
- The **public page asks for five files of javascript, not eighteen**.
  `import.meta.glob` gives every module a chunk of its own, and a public
  page was asking for eighteen of them — eighteen requests for thirty
  kilobytes. The modules are now grouped by who asks for them: the ones the
  public pages share, and the ones a public page shares with the admin. The
  admin pages do not carry the public site's modules with them
- The **classic mobile menu is the classic layout's**. The shell has its own
  way into the navigator — a drawer, with its own scrim — and does not draw
  the classic menu's button, so building it left a hidden button and a
  full-viewport scrim in the document and two document-level listeners
  answering for a menu that can never be opened. The classic layout keeps
  its menu
- The **site is sized for a thumb**. The chrome is a desktop's idea of a
  window — small type, tight controls — and a mouse does not care how small a
  thing is, but a finger lands on a target rather than on a pixel. Below
  900px the topbar's icon buttons grow from 26px to 32px, the filter chips
  and the toolbar's button grow their type past 11px, and the Atom mark in
  the status bar stops being a 12px speck. The addresses on the contact page,
  the way back from a post and the breadcrumb links all get a target a
  finger can find, and the smallest type on the page — the repository line in
  the portfolio, the labels on the form — is raised to a size that can be read
  on a screen held at arm's length. The house measures a target at 44px, and
  `base.css` already held `.btn` and `.theme-toggle` to it; none of the
  shell chrome had been held to it before
- The **contact form fills its column**. The window already has two side
  panels, and the form was stopping 680px short of the edge of its own
  column — a box that did not fill
- The **article runs to the edges of its column in the shell**. The window
  already has two side panels and the article does not take a third share: a
  gutter inside a gutter is space the reader never sees. The classic layout
  is untouched — there the column is the page, and the blog's own reading
  measure still holds. Below 900px the column is the whole window with no
  panel beside it, and the article keeps its own margin
- The **corners are cut**. The site holds the reference's scale — 3px for a
  small mark, 4px for a panel, 6px for the larger ones — and nothing is
  allowed above it. A rounded corner on a rectangle of chrome reads as soft
  where the rest of the frame reads as machined
- **Nothing is marked by a coloured edge down one side.** The TL;DR, the
  blockquote, the admin logo and the admin stat cards all lose their coloured
  left border, and the featured cards lose the coloured spine they wore down
  their left edge. A left border that is the only thing carrying a colour is
  the way a callout says "look at me", and a page that says it everywhere
  says it nowhere. Where a card has to show which group it belongs to, the
  mark now sits beside the thing it belongs to
- The **contact page's details live in the properties panel**. The shell
  frames the page with a navigator down the left and a panel down the right,
  and the panel is what the details are for: the column carries the lead and
  the form and nothing else. The classic chrome has no panel, so the details
  sit under the form there. Either way the markup is one partial, and the
  facts are said once — the column carries a second copy that the stylesheet
  swaps in only when the panel is not on the page, so a reader on a phone can
  still find the address they are about to write to
- The **closing line is centred and names the site alone**. It sits in the
  middle of the status bar by three tracks, rather than in the middle of
  whatever the left and right happen to leave, and it no longer says
  "Built with Flask"
- The **site is one pairing of typefaces**: IBM Plex Sans with IBM Plex Mono.
  The shell's chrome speaks in the mono and the document speaks in the sans,
  and a matched superfamily makes that a system rather than an accident — a
  sans from one family beside a mono from another reads as two sites side by
  side. The pairing is stored in the site settings and can be changed from
  the admin panel
- The **readable text in the shell takes the caption role**. The chrome is a
  pane of glass, and the dim role does not clear the AA floor against it: the
  status bar's own text measured 3.6:1 — the one line that is always on
  screen. Labels, keys and metadata take the caption role; the icons beside
  them keep the dim role, because an icon is decoration
- The **status bar is a row of the shell's frame**, not a lid laid over it.
  The document column now ends where the bar begins, so nothing slides
  underneath it: a line of text half under a bar of glass reads as a mistake
  rather than as depth. The reference gives its status bar a row of its own
- The **shell is glass**. The chrome — the top bar, the toolbar, the navigator,
  the properties panel and the status bar — is a pane set over the ground
  rather than a slab of colour beside it: it keeps most of its own colour and
  lets the light behind it through, with the blur and saturation of the
  surface behind it. The ground now runs the whole width of the window, so
  the panels glide over the gradient instead of standing next to a copy of it
- The **ground is one gradient held in one token**. `base.css` declares
  `--ground` and the shell builds its two washes on top of it, rather than
  each stylesheet carrying a copy of the same gradient. The washes are
  stronger than the reference's own — at the reference's strength they were
  invisible under an opaque panel and barely there under a translucent one,
  and a pane of glass is only glass if there is a depth behind it
- The shell **switches the theme's backdrop pattern off** in its own layout.
  The blueprint grid was hidden there before by an opaque column; now that the
  column is bare, the layer itself has to step aside. The classic layout keeps
  the backdrop it has always worn
- The **contact page works**. It is the reference's contact page: a lead, a
  form — name, address, topic, message, and a box to say you are a human — and
  the author's own details beside it. A submission is **kept before it is
  notified**, so a mail server that is down cannot swallow a message somebody
  took the trouble to write; the table is the inbox and the email is the
  notification. The administrator reads the messages at `/admin/contact`. A
  submission that is refused keeps what the reader typed, so a mistyped
  address does not cost them the message
- The **projects page arrives** the way the posts page does: the lead, then
  the shortlist, then the rows, each a little after the last. The cards lift,
  because they are the reference's cards and the reference's cards lift; the
  rows only fade, because a row is a line in a table and a line that slides
  leaves its border behind
- The arrival's **fill mode is `backwards`, not `both`**. An arrival ends: the
  element is left as the stylesheet describes it. `both` kept the animation's
  last keyframe alive for good, and an animated value outranks a plain one —
  so a post card that lifts on hover never lifted again. The hover lift works
  again, on the post cards and on the ones the projects page now has
- The **status bar no longer counts the work**. The projects, the stars and
  the languages are gone from the bottom left; the bar says the site is online
  and where you are. The counts live on the page — in the table, in the tree
  and along the bottom of the navigator — and a status bar that repeated them
  was a second, older copy of the page
- The **focus areas moved to the toolbar**, on the line that names the section.
  They are filters rather than pages, and a filter belongs beside the thing it
  narrows — not down in a panel on the other side of the document. Each one
  carries the colour of its category, the way the reference draws its filter
  chips
- The toolbar's **chips that linked to individual projects are gone**. The
  navigator down the left already lists every project; a toolbar that held
  eight of them held a second index of the site — the same projects, in the
  same order, in the wrong place
- The right panel now carries the **shortlist** — the *Selected work* the
  reference draws on its home page, with at most four projects in it. The
  reference puts it under the hero; here it takes the panel that the focus
  areas vacated. The classic layout has no panel, so it keeps the shortlist in
  the page, in the reference's own arrangement
- An administrator signing in on a project page is offered a **Feature**
  button, with a star. Pressing it puts the project in the shortlist and
  pressing it again takes it out; the flag is stored on the project
- The shell's column now wears the **reference's ground**: a cool wash from the
  upper right and a warm one from the upper left, both so faint they read as
  a light in the room. It replaces the blueprint grid, which was a pattern
  laid over the page rather than a light in it. The classic layout keeps the
  backdrop it has always worn
- Every band of a project document now takes the **full width of the column**.
  The lede and the body were capped at 46rem — 736px — while the title block,
  the repository band, the feature tiles and the pager were 832px, so the page
  had a ragged edge down its middle: some things went part-way, to whatever
  width the lede was. Both caps are gone. The reference's own `.prose` sets no
  measure either
- The project's **title block is one strip** rather than a 2×3 grid: the name
  sits in a cell beside a four-column facts grid, and the rules between the
  facts are drawn by the cells themselves — right and top, with the first row
  and the last column left open — so a short row leaves no stray empty cell.
  It mirrors the `.titleblock` of the reference project page
- The portfolio's state column now states the project's **maturity** —
  `STABLE`, `BETA`, `ALPHA` or `EXPERIMENTAL` — as a coloured badge, instead of
  the word "published". A published project is one fact about every project on
  the page; how finished it is is the fact worth reading
- The **version** is stated beside the repository in the portfolio table and in
  the project's properties panel, and in the title block. A project with no
  release states no version
- **Archived projects are not listed.** They are gone from the portfolio table,
  from the navigator's tree and from the site's counts. Their own address still
  answers, and the properties panel says plainly that the repository is
  archived
- The portfolio table gained **sort buttons** — `Recent`, `Stars` and `Name` —
  drawn like the reference's chips, next to the count. The order is read off
  each row's own data attributes, so sorting and filtering compose
- The shell's navigation **highlights instead of underlining**. The top bar's
  links, the navigator's entries, the toolbar's chips, the buttons, the
  properties panel's links and the status bar's links are exempt from the
  global `a:hover { text-decoration: underline }` rule. The exemption is
  scoped to `.public-shell`, because `a:where(...):hover` computes to
  specificity (0,1,1) and a bare selector would lose
- The shell adopted the **reference's own treatment** of the scrollbar, the
  background, the colour scheme and the buttons: a thin scrollbar with a
  transparent track and a content-box thumb, `::selection` in the accent, font
  smoothing, and the reference's chip and tool-button shapes for the toolbar
- The feed link in the bottom-right of the status bar is **the glyph alone** —
  the word "RSS" is gone, and the link carries an accessible name instead
- The transitions were tightened — the group runs at 200ms, the old and new
  content at 90ms and 200ms — and the shell's frame moved into
  `critical.css`, so a shell page paints its chrome before the deferred
  stylesheet arrives instead of flashing unstyled
- The portfolio's card grid became an **inventory**: a table of rows carrying
  the project, its code, its year, its tags and its state, the way the
  reference portfolio reads. A project name is no longer underlined on hover —
  a row is not a page of prose, and the pointer is answered with the row's
  background and the accent colour instead
- The projects are now filed under **tags**: the category, then the language,
  then any topics the repository carries. The tags are filters rather than
  pages — choosing a focus area narrows the table to the rows that carry it
- The shell layout's footer was broken up, because a four-column footer breaks
  the view when it arrives at the end of a scroll. The shell now has **no
  footer at all**: the chrome is fixed, the columns scroll inside it, and the
  document itself never scrolls, so there is no bottom of the outer page to
  reach. The thin bar along the bottom is the footer — Subscribe sits in it,
  to the right of the owner and the `Ctrl K` hint; the feed is its
  bottom-right corner; and the closing line is its middle. The "Latest from
  the blog" and "Browse by tag" columns moved into the properties panel on the
  right of `/posts`, and the page's own tag cloud and feed card are no longer
  rendered inside the frame, where they duplicated the panel. The classic
  layout keeps the footer it always had
- Posts and projects take the full width of the column between the two shell
  panels. The shell is a technical surface, and the column is the window; the
  blog's reading measure still holds in the classic layout, where the column is
  the page
- A project page in the shell is now a **document**: `projects/_layout_document.html`
  renders every project the same way — a title block that names it and carries its
  code, year, state, language, licence and reading time beside it; the lede; a
  repository band with the facts and the way into the documentation and the
  releases; the body; the feature tiles; and a pager that walks the projects
  either side without going back to the index. The landing styles are drawn for a
  viewport of their own, and at 800px of prose their scale reads as a poster, so
  the shell no longer uses them. The classic site renders the landing style the
  project chose, exactly as before
- The feature tiles on a project page are given room: two across on the width the
  column has, each padded well inside its border, so a title never runs up
  against the edge of its card
- **Pages are places, not a group.** The shell's tree navigator carries each
  published page by name — About, Contact — beside Home, Posts and Projects,
  rather than behind a "Pages" heading that had to be opened before it could be
  reached. The `/pages` index is no longer linked from the shell's chrome
- The shell's **top bar** was brought in line with the reference it was drawn
  from: the places the site holds sit on the left, the controls on the right, and
  the space between them is the space between the two groups. The palette is now
  the search — a magnifier, "Search" and `Ctrl K` — so the bar no longer carries
  a second search field beside it, and the projects entry is a plain link rather
  than a disclosure of thirty-five entries the navigator already holds. The
  classic layout keeps its field and its disclosure
- On a narrow viewport the shell's navigator comes out over the page as a
  **drawer**, opened and closed by the button at the head of the bar, by the
  scrim behind it, or by `Escape`. It opens below the bar so the button that
  opened it stays reachable
- Moving between two pages is a **movement**, not a blink: the site asks the
  browser for a cross-document transition, the shell's content column travels
  under its own name while the chrome around it stays where it is, and a browser
  without the API fades the content in on its own. A reader who has asked the
  system for less motion gets neither
- The index page was carrying the same facts twice. The strip of counts under
  the headline came out — the counts are on the status bar along the bottom —
  and the **focus areas moved into the properties panel** on the right, in the
  category's colour, where they are the filter for the table in the middle.
  The middle column now holds the eyebrow, the headline, the lede and the
  projects, and the heading above the table reads "Projects" rather than
  "Inventory". They have since moved again, to the toolbar — see the entries
  above
- The navigator no longer carries a **Tags group**. It drew the same seven
  categories the page already drew, and choosing one there did the same thing
  as choosing one in the panel. The categories are drawn once, in the toolbar
  now
- Every entry in the navigator is drawn with a **glyph**, the way a workspace
  draws a file tree — a house for Home, a document for Posts, a repository for
  the projects, a person for About and an envelope for Contact. The model
  names the glyph and the template holds the path
- The navigator has **one filter**, and it sits directly above the projects it
  narrows rather than at the top of the panel. It narrows the tree and the
  table at the same time, and the group that holds it is never hidden while
  it is in use, so the filter is always reachable to be undone
- The posts index dropped the site title and role — the topbar already
  carries them — and the portfolio page dropped the terminal beside the
  counts, which was a second thing to read on a page that already carries a
  headline, four statistics and seven focus areas
- The portfolio's category colours come from a new categorical palette
  (`--cat-*` in `base.css`) rather than the theme's own tokens. `--yellow`
  and `--purple` are the warning and info *text* foregrounds, which the theme
  derives as a readable colour on the warning background — black on a light
  surface — so two of the seven categories were drawn as black squares. The
  palette is declared for a dark and a light surface, and a category keeps its
  colour across themes and colour schemes
- The `shell` site chrome was brought in line with the design it was drawn
  from: the topbar carries a brand mark and the author's role, the tree
  navigator lists each project as `PRJ-NN · YEAR`, the properties panel reads
  as a name, a description and a table of facts with the buttons that act on
  it, and the status bar carries the live counts. The navigator can be
  filtered, and either side panel can be collapsed — both preferences persist
- Login rate limiting moved from the application to the reverse proxy; the
  per-account lockout remains in the application
- **The application no longer polices reading.** A `429` on an application
  server is the wrong shape: rate limiting is the edge's job, and a limit in
  the app costs a storage round trip on every request for a threshold that
  ordinary browsing can reach. The global default and every public read route
  now use `PUBLIC_READ_LIMIT` — `1200 per minute` — and `/static/` is exempt
  from the limiter outright through a request filter. The write routes keep
  their tight limits: the newsletter, comments and the admin surfaces are still
  capped where the cap means something
- `app/config.py` was replaced by `app/config_legacy.py` plus the typed
  `app/config/` package; the legacy flat names are still re-exported
- The legacy `THEME_PRESETS` list and the `theme_preset` column were removed
  in favour of the Halloy registry
- The default theme is `Catppuccin Mocha`
- Operational logic was extracted from the Flask CLI into
  `app/services/operations/`; the Flask commands remain as compatibility
  wrappers over the same services
- The SQLite database resolves to `data/devlog.sqlite3` by default
  (override with `DEVLOG_DATABASE_PATH`, `SQLALCHEMY_DATABASE_URI` or
  `DATABASE_URL`)
- Editorial tooling expanded: undo/redo in the editor, a markdown toolbar, a
  stacked live preview pane, and numbered code blocks
- The `syntax_theme` setting and the six vendored Prism palettes were removed.
  Prism's token classes are remapped onto the active theme's own colours, and
  Prism itself is now a built npm dependency rather than a hand-assembled
  grammar bundle
- Markdown renderer supports strikethrough
- The share panel moved below the article body, so the article's first
  paragraph starts higher on the page
- Documentation reorganised: `DEPLOY.md` is the operator reference,
  `USAGE.md` the administration guide

### Removed

- The sidebar's duplicate "Recent posts" list, and the query behind it
- The legacy `ADMIN_RATE_LIMITS` constant was removed from
  `app/config_legacy.py`.
- The admin rate-limiting API (`AdminRateLimiter`, `get_rate_limit_key()`,
  `get_admin_id()` and `admin_rate_limiter`) was removed from
  `app/middleware/rate_limit.py`, which now exposes only `PUBLIC_READ_LIMIT`.
- `ApiToken.has_scope()` was removed; API authorization now uses
  `scope_allows()` in `app/routes/api/auth.py`.
- `init_webhooks()` was removed from `app/webhooks.py`.
- `CliContext.from_env()` was removed from `devlog_cli/context.py`.
- `_safe_redirect_url()` was removed from `app/routes/public/posts.py`; callers
  now use `safe_redirect_url()` in `app/routes/safe_redirect.py`.


### Fixed

**The native deployment could not start the service**
- Onboarding wrote `/etc/devlog/config.toml` as `root:root 0600`, but the unit
  runs as the `devlog` account, so its `config check` preflight failed with
  "Path '/etc/devlog/config.toml' is not readable" and `devlog-web.service`
  restarted in a loop without ever serving a request. The deployment now
  gives the service account group-read access to the configuration and to
  the env file
- A second run of the deployment failed on the second administrator, because
  onboarding treated the existing account as an error. An account that is
  already there is now a skip, which is what the onboarding documentation
  promises for a repeated run
- The installers created the virtualenv in a temporary directory and moved it
  into place afterwards. Moving a virtualenv invalidates the shebang of every
  script inside it, so the installed `devlog` launcher could not run. The
  virtualenv is now created where it stays

**A configuration advisory stopped the service from starting**
- The systemd unit runs `devlog config check` before the service starts, and
  the check reports warnings as a degraded exit code. A configuration that
  carried an advisory — a missing administrator email, a base URL that still
  points at localhost — therefore kept the unit from ever serving a request,
  and it retried in a loop. `config check --allow-warnings` reports the
  findings and exits successfully when there are no errors, and the unit uses
  it. The default exit code is unchanged, so a pipeline that wants a warning to
  fail the step still gets that

**The command line could not find the env file of a system install**
- `resolve_env_file_path()` looked for `devlog.env` in the XDG, home and system
  locations, while the layout, the systemd units, the Compose stack and both
  installers write `<config_dir>/.env`. On a server the CLI therefore ignored
  `/etc/devlog/.env` unless `DEVLOG_ENV_FILE` was exported. The resolver uses
  the `.env` spelling in every scope now, and the onboarding state lookup
  delegates to it
- The onboarding plan reported `.env` as the env file it was about to write
  even in a system-scope run, where the file is `/etc/devlog/.env`
- The command line resolved the configuration and the env file through the
  working directory, the XDG and the home locations, but never through
  `/etc/devlog`. On a server `devlog config check` and `devlog doctor` looked
  for a configuration that was not there, and the operator had to name every
  path. The command line now resolves in system scope when the host carries a
  system installation

**The Celery worker never reached Redis**
- The published `.env.example` set `REDIS_URL=redis://localhost:6379/0`, so
  Compose interpolated the host-local address into the containers instead
  of the `redis` service. The worker retried `Connection refused` for ever
  and the blog cached and rate-limited against a Redis that was not there.
  The example file now leaves the value to Compose
- The Celery service inherited the image's HTTP health check, so it was
  reported unhealthy for the whole life of the container. The Compose files
  now give the worker its own `celery inspect ping` probe

**The systemd units asked for a directive systemd does not have**
- The renderer wrote `Umask=0027`. Systemd spells it `UMask=`, and the
  misspelling was ignored without a word, so the file mode mask was never
  applied. The repository's own `systemd-analyze` test ignored the warning
  instead of fixing it
- A user-scope unit ran `devlog serve` with a bare command name. The user
  manager searches its own PATH, which does not contain `~/.local/bin`, so
  the unit could not start. The unit now carries an explicit PATH and
  resolves the launcher through it
- **The shipped nginx configuration did not parse.** The attachment location
  used an unquoted regular expression with a `{32}` quantifier, and nginx reads
  the `{` as the start of a block, so it compiled the pattern as
  `^/static/uploads/([0-9a-f]` and refused the whole file with
  `pcre2_compile() failed`. The compose service mounts `nginx/nginx.conf` and
  `nginx/conf.d/blog.conf` into the container, so the proxy could not start.
  The regex is quoted now, `validate_nginx_config()` reports an unquoted
  location regex, and a test runs `nginx -t` over the two mounted files
- **A migration plan called a file a conflict when it was the same file.**
  `plan_migration()` marked a step `CONFLICT` whenever the target path
  already existed, so a step whose source and target were the same path was
  reported as "One or more target paths already exist; manual resolution
  required" and `devlog paths migrate` exited `DEGRADED` (8) instead of
  `SUCCESS`. Pinning `DEVLOG_ENV_FILE` to one file makes every installation
  mode resolve to that file, which is how this surfaced. A source and target
  that name the same path or the same directory are now a `SKIP`; a `CONFLICT`
  still means a different file already sits at the target
- **The daily newsletter left a database cursor open.** `send_daily_newsletter()`
  handed `send_newsletter()` a lazy `ScalarResult` rather than a list. When the
  recipient loop did not consume it — an early return, an exception, or a
  caller that never iterates — the cursor stayed open on the session's
  connection, and SQLite then refused the next statement that changed the
  schema with "database table is locked". The query is materialised with
  `.all()` now, matching the surrounding queries and `send_newsletter()`'s
  documented "Generator or list" contract. The test fixture now closes its
  connection in a `finally` block, so a single locked moment no longer leaks a
  pooled connection and cascades into every later test
- **The doctor applied its safe fixes and never said so.** `_apply_safe_fixes()`
  returned the outcome of every fix and `run_doctor()` dropped it, so
  `devlog doctor --fix-safe` printed "Safe fixes applied." whether or not
  anything ran and whether or not it worked. `DoctorResult.applied_fixes`
  now carries each fix's result, `to_dict()` emits it, and the command prints
  what actually happened
- **`devlog doctor --fix-safe` could not be previewed.** A dry run had no way
  in from the command line. `--dry-run` now reaches `run_doctor()` and prints
  the plan without applying it
- **The doctor called a database with pending migrations healthy.**
  `db.migration_head` returned PASS whenever the Alembic state could be read
  at all, so an unapplied revision chain passed and the "Run `devlog db
  migrate`" remediation could never be reached. The check fails when there
  are pending revisions and reports how many
- **The operations package imported the deploy names twice.**
  `app/services/operations/__init__.py` carried the eight-name `deploy`
  import block twice, so `__all__` listed each of them twice. The duplicate
  block is gone
- **`app.config_legacy` could not be imported on its own.** Importing it
  first raised `ImportError: cannot import name '_env'`, because
  `app/config/__init__.py` read the legacy globals while the legacy module
  was still initialising. The package resolves them lazily now, and
  `SchedulerConfig` — which `__all__` listed but never imported — is
  actually exported
- **The wheel check expected 52 themes in a catalogue of 56.**
  `scripts/verify_theme_package.py` hardcoded the old count, so every built
  wheel failed its own verification. It now takes the expected count from the
  catalogue manifest inside the wheel
- **The accessibility manifest no longer described the themes it covered.**
  Three themes carried a contrast failure the manifest did not record, which
  is what left the theme policy gate failing; 48 recorded pairs described
  combinations the contrast checks no longer measure; and the per-theme
  tiers disagreed with the tier the classifier computes. The manifest now
  holds every measured finding with its ratio and rationale, and a test
  compares it against live measurement so it cannot drift again
- **Moderation rules stopped scanning at 4000 characters while comments could
  be 5000.** A keyword placed after the 4000th character was stored without
  being checked by any rule. Rules now scan up to the configured comment
  maximum (`scan_limit()`), and the rules test box accepts the same length
- **A hand-edited or imported reply chain deeper than three levels could still
  500 the post page.** `render_comments()` now stops descending at
  `max_reply_depth`, so a chain of any length renders its first three levels
  instead of exhausting Python's recursion limit
- **Moderation could report a reply approved while the post page kept it
  hidden.** Approving a reply now waits for every comment above it to be
  approved; the queue marks such comments Hidden, hides their Approve control,
  skips them in bulk approval with a count, and confirms before rejecting or
  spamming a comment that has approved replies beneath it
- **Single-row moderation actions lost the queue filter and page.** The
  per-row approve, reject, spam and delete forms now carry `approved`, `spam`
  and `page` like the bulk form, so the redirect returns to the list the
  moderator was working in
- **Bulk deletion under-counted the replies it removed.** The flash and audit
  entry now count the selected comments plus every reply removed by cascade
  and list a bounded set of affected comment ids; bulk comment and rule audits
  also name the row ids they touched
- **A validation error on a reply closed the reply form.** A failed name,
  email or length check now returns to
  `/post/<slug>?reply_to=<parent>#comment-<parent>`, reopening the reply form
  in its thread instead of dropping the reader at the top of the post
- The **test suite deleted the published posts' cover art.** The suite's
  application was built without an upload folder of its own, so it resolved
  the folder in the source tree — the folder the site's own media lives in.
  The suite's database is a fresh temporary one and knows nothing about
  that media, so the orphaned-media cleanup found every file in the folder
  an orphan and deleted it: a run of the suite emptied
  `app/static/uploads/`, and the cover art of the published posts went with
  it. The suite now exports a temporary upload folder to the environment
  before it builds anything, so every application the suite builds keeps
  its media in that folder — including the ones a test builds for itself,
  such as the one the command line test cleans up orphaned images with,
  which is the run that emptied the folder. The storage backend follows
  the application under test, so one part of the suite no longer writes
  its media into another part's folder
- The **image variants were written to the wrong folder.** The task that
  makes the 400, 800 and 1200 pixel variants read the folder from the
  `UPLOAD_FOLDER` environment variable and fell back to the folder in the
  source tree, while the application served the images from its own
  configured folder. A deployment that keeps its media in a data directory
  had its variants written somewhere the site never looked, and the image
  that was served was never the one that was resized. The task now writes
  beside the original, in the folder the application itself uses
- The **cleanup of orphaned images deleted the responsive variants.** The
  variants are named after the image they were made from — `400_photo.jpg`
  and `400_photo.webp` for `photo.jpg` — and nothing in the database points
  at them, so the cleanup found every variant of every published post an
  orphan and deleted it, and the post lost its smaller images. A variant is
  kept for as long as the image it was made from is still live
- The **GitHub mark and the star printed flat while the sheet promised a
  tide line**. Both were written as solid shapes whose geometry named its
  own fill, and a `use` element cannot change what the group it draws says
  it is filled with, so the lower half of each mark kept the ink of the
  upper one and the cut never reached them: the cat and the star were the
  only two marks in twenty-five that were not divided. They are drawn in
  the house's line now, like the rest, and the tide line crosses their
  strokes instead of slicing a body - in the top bar at sixteen pixels the
  cat carries 588 pixels of the second ink below the line on the cover and
  586 on the paper, with 455 and 454 above it. A new contract reads the
  sheet rather than the attributes, and a mark that paints itself fails it
- The **navigator drawer came out over the top bar instead of under
  it**. The drawer is a fixed box with a top and a bottom, but it kept
  the height of the column rule it wears on a wide screen, where the tree
  fills the frame: taller than the space between its own top and its
  bottom, the box was over-constrained and the browser dropped the top,
  so the drawer began at the top of the window and its head covered the
  button that had opened it. The bar's height was declared on the shell,
  which is the body, and so shadowed the value `shell.js` measures onto
  the root element - the drawer never knew that the bar had grown. The
  height belongs to the root now, and the drawer sets its own: it opens
  below the bar at every width from 320 pixels up, with the button that
  opened it still under the reader's thumb. A test asks the drawer where
  it opens at a 390-pixel viewport, and a second asks the button to close
  the drawer it opened
- The **`config explain` blamed the wrong file for the AI key**. The
  application never reads the key from `config.toml` — the loader skips
  it there, and the validator calls it an error — and under the
  `opencode_go` provider it takes `OPENCODE_GO_API_KEY` rather than
  `AI_API_KEY`. The command reported `config_file` for a key that could
  only have come from the environment, and named the wrong variable for
  the one that did. The source is resolved the way the loader resolves it
  now: the variable that holds the key is named, the layer it came from is
  said, and the key itself is never printed
- The **`config explain` blamed the configuration file for everything
  else**. A field still at its default was reported as coming from the
  file, and a field set in the environment file was reported as coming
  from the file too. The sources are now the four the loader uses —
  `default`, `config_file`, `env`, and the environment file — and the
  command says which environment layer supplied a value
- The **command and the loader could disagree about an empty value**. A
  variable that is set to an empty value is still set: the loader takes
  `AI_PROVIDER=` as the provider, and the command took it as unset and
  fell back to the file, naming a key the loader would never use. The
  source is resolved the way the loader resolves it now, and the
  environment file is read with the loader's own parser rather than a
  copy of it, so the two cannot drift apart on the awkward lines. A test
  asks both the loader and the command, over ten ways of setting the
  key, and requires them to name the same variable
- The **CLI's registry had drifted from the loader's**. It named
  `ADMIN_USERNAME` with the loader's own path, so `config explain
  admin.username` could not say which variable overrides it; it did not
  know `AI_RATE_LIMIT_PER_USER` at all, though the loader reads it; and
  it claimed `FLASK_DEBUG` wrote `server.debug`, which the loader has
  never read. The registry and the loader are compared in the suite now,
  so a variable one side knows and the other does not fails a test
- The **`config explain` did not know the AI settings**. The CLI's registry
  had never been given the model's `ai` section, so
  `devlog config explain ai.provider` answered "Unknown config field" for
  settings the application reads. The section and its variables are in the
  registry now, and the key it carries is named as a secret: the command
  says where the key came from and never prints it
- The **`config explain` did not know where the installation keeps its
  files**. The CLI keeps its own snapshot of the configuration sections
  rather than reading the model, and the snapshot had never been given
  the `[paths]` section — so `devlog config explain paths.data_dir`
  answered "Unknown config field" for a setting the application reads and
  the documentation lists. The section and the `DEVLOG_*` variables that
  override it are in the registry now
- The **configuration check called the application's own settings
  unknown**. The validator's schema had not kept up with the loader: it
  knew no `[paths]` section and no `session_cookie_secure`, so a
  configuration that set where the installation keeps its files or how
  its cookies are sent — both documented, both read by the application —
  was reported as unrecognised and failed the check. The schema now knows
  the section and the keys the loader reads beside the sections, and a
  misspelt path is still an error
- The **media cleanup was reading a folder it did not own**. The uploads
  directory belongs to the whole session: the browser tests leave their
  fixtures in it, and a session that was interrupted left them there for
  the next one. The cleanup scanned that folder against its own database
  and found the leftovers of other tests, so `test_service_apply_cleanup`
  passed or failed depending on the order the suite ran in. The media
  assertions now run against a store of their own, the browser tests remove
  their fixtures when they finish, and the cleanup still follows the
  folder the application was pointed at — a planted orphan is found and
  deleted, and another test's file is left alone
- The **storage backend was bound to whichever application the process
  built first**. It is a process-wide singleton, so an application created
  later inherited the first one's upload folder and wrote its media into
  it. Each test application now binds the backend to its own folder
- The **configuration check ignored the configuration it was given**.
  `devlog --config PATH config check` validated whatever the working
  directory happened to hold, because the command's own `--config` option
  shadowed the group's. The group's value now applies when the command's
  is not given, the way `config migrate` already read it
- The **suite read the machine's own configuration**. The application
  factory looks for `config.toml` and `.env` and that search ends at the
  current directory, so the tests took the developer's settings: a debug
  flag in them silenced the HSTS header and stopped the log file being
  written. The tests that depend on the configuration now point it at an
  empty one of their own
- The **colour-scheme test asserted a walk the button no longer makes**.
  The toggle moves between the two appearances rather than walking the
  three stored preferences, so a click never stores `system`. The test
  now states the contract that is in force
- The **Pixel Noir code surface was one step short**. Its code background
  had been recoloured to `#160B0F`, seven steps from the surface behind
  it where the contract asks for eight, so the bundled themes failed the
  gate they are meant to clear. It is now `#150A0E`, eight steps away and
  in the same red-black family
- The **arrival arrived twice on a slow connection**. `.animate-in` was
  declared in `base.css`, which every page loads deferred, so the page was
  painted in full first and then the sheet arrived and the animation began —
  the page jumped back to the first keyframe and faded in a second time. The
  arrival is now declared in `critical.css`, the sheet the browser waits for,
  so it is in force before anything is painted
- The **AI assist test was a coin flip**. It wrote the saved draft onto the
  editor's own page, so whether the editor had started before the draft was
  written decided which of two prompts the test's one-shot handler answered —
  and the window was a couple of milliseconds wide. The draft is now written
  on a page with no editor on it, so the editor asks exactly once, when it is
  next opened
- The **font was downloaded twice**. The preload named the font with a
  content hash and the stylesheet named it with a plain path, and those are
  two different resources to the browser: the font was fetched once for the
  preload and once for the `@font-face`, under two cache keys, and the copy
  the preload fetched was never the one that was painted. The preload now
  names the path the stylesheet names — fifty kilobytes and two requests
  saved on every cold load
- The **markdown parser was loaded on every page**. The editor's preview
  posts to `/admin/preview-markdown` and is answered there, so the parser
  in the browser has nothing to do — but it was loaded on every public page
  anyway, thirteen kilobytes and a script the reader's page had no use for
- The **static files were not compressed for a client that asked for
  gzip**. Every static file is served as a stream, and gzip cannot stream a
  file whose length is not yet known, so flask-compress leaves it out of the
  streaming algorithms by default. A client offering only gzip — Safari
  before 16.4, curl, some proxies — was handed the whole stylesheet
  uncompressed, while a client offering brotli got an eighth of it
- The **status bar was below the fold on a phone**. The shell is a window
  that does not scroll as a page — the chrome is fixed and the columns scroll
  inside it — and it was sized in `100vh`, which counts the space the
  browser's own bars take. On a phone the bar along the bottom therefore sat
  below the fold, where a page that cannot scroll could never bring it. It
  is now sized in `dvh`, the height that is actually on screen, with `vh`
  beneath it as the fallback
- The **properties toggle did nothing below 1180px**. The properties panel
  is not drawn at that width, so the button that opens it changed nothing at
  all — and on a phone it was the button that pushed the topbar onto a second
  row. The button now goes where the panel goes
- The **contact form zoomed the page when a field was touched**. Its fields
  were 14px, and a phone zooms the page the moment a field smaller than
  16px is focused. The contact form now keeps the same rule the subscribe
  form already kept
- The **heading anchor was invisible on a phone**. The `#` that copies a
  section's link is drawn on hover, and a phone has no hover — so it was an
  invisible target in the middle of a paragraph. It now carries a permanent,
  faint mark
- The **feature button broke the page it was pressed on**. The toast's styles
  lived in `admin.css`, which the public pages do not load, and
  `app/static/js/shared/toast.js` draws a toast on every page. A flash message
  on a public page — the "is now featured" notice, for one — arrived as an
  unstyled block: a full-width row at the bottom of the document carrying an
  icon with no size, which filled the viewport with a white shape over the
  page. The toast is a shared component, so its styles now live in `base.css`,
  which every page loads
- The contact check script left its test message in the inbox it was checking.
  `scripts/dev_check_contact.py` now removes the message it sends, so running
  the check no longer puts a fake letter in front of a real one
- An edited stylesheet kept the `?v=` hash it was first served with. The hash
  was cached by filename for the life of the process, so the browser — which is
  told to cache `/static/` forever — never saw the change. The cache is keyed
  on the file's mtime as well as its hash, so an edited asset gets a new URL
- A fresh install now runs migrations successfully end to end
- The test suite no longer overwrites the developer's local configuration
- Corrected backdrop shape, font selection, profile picture rendering, editor
  preview layout and heading anchor navigation
- Heading anchors are applied consistently across rendered posts
- Small text — the table of contents, the share label, the post metadata, the
  footer links and the navigation links — now clears the WCAG AA 4.5:1 floor
  in every bundled theme, and the eight themes whose code surface was
  indistinguishable from their own card surface were repaired
- The post placeholder no longer renders as an opaque black band in the light
  scheme, and the card image band no longer crops a quarter off the height of
  a 16:9 screenshot

### Security

- CSRF validation on every browser POST request, with API-key requests exempt
  and protected by token secrecy, scopes, rate limits and audit logging
- Security headers on every response: CSP with nonces, HSTS,
  X-Frame-Options, X-Content-Type-Options, Referrer-Policy and
  Permissions-Policy
- Password hashing via `werkzeug.security` (pbkdf2:sha256), with complexity
  rules enforced on the user creation, password change and password reset
  routes
- Login failure delay and per-account lockout on both the admin and public
  login routes
- Constant-time comparison for API keys, CSRF tokens and health-check secrets
- HTML sanitisation via `nh3` and CSS sanitisation via `tinycss2`
- Webhook and backup secrets encrypted at rest with AES-256-GCM
- **A redirect could leave the site.** The subscribe and skin-preview flows
  redirected to the `Referer` header whenever it looked local, but the check
  did not limit the scheme, so a `javascript:` or `data:` target was passed
  through, and a backslash — which a browser turns into a separator — made
  `/\example.com` look like a local path. `safe_redirect_url()` now accepts
  only a relative reference or an `http`/`https` URL on the site's configured
  authority, refuses any target containing a backslash, matches a section
  prefix on a path-segment boundary so `/admin` no longer covers
  `/administrator`, and caps how long a target may be. Absolute referrers are
  compared with `site.base_url` by normalized origin — scheme, lower-cased
  hostname and effective port — so host case and explicit default ports still
  match. Percent-decoded paths starting with `//` or containing a backslash are
  rejected, and the `MAX_REFERRER_LENGTH` limit remains 2048 characters.
