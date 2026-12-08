"""End-to-end coverage for the Lucid skin.

The skin is a design system rather than a repaint, so what has to hold in
a real browser is the geometry: the corners are cut, the frame is drawn
around the console, the selected state is inverted, and nothing in the
chrome is round.
"""

from uuid import uuid4

import pytest

from app.extensions import db
from app.models import Post, SiteSettings, Tag

pytestmark = pytest.mark.e2e


@pytest.fixture
def lucid(app, app_server, page):
    """The site in the shell, wearing the Lucid skin."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "lucid"
        db.session.commit()

    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.lucid-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def test_the_console_is_drawn_in_a_frame_with_a_cut_corner(lucid):
    """The frame is the loudest line on the page, and every corner of it is
    cut.

    The reference cuts all four: the measured builds show a forty-five
    degree chamfer at the top left, the top right, the bottom left and the
    bottom right. A frame with two square corners is a different shape.
    """
    frame = lucid.evaluate("""() => {
      const shell = document.querySelector('.public-shell');
      const style = getComputedStyle(shell, '::after');
      return {
        width: style.borderTopWidth,
        kind: style.borderTopStyle,
        clip: style.clipPath,
        chamfers: (style.backgroundImage.match(/linear-gradient/g) || []).length,
        positions: style.backgroundPosition,
        margin: getComputedStyle(shell).paddingTop,
      };
    }""")

    assert frame["width"] == "1px", f"the frame is not a hairline: {frame}"
    assert frame["kind"] == "solid", f"the frame is not drawn: {frame}"
    assert "polygon" in frame["clip"], f"the frame has no cut corner: {frame}"
    assert frame["chamfers"] == 4, f"the frame draws fewer than four cuts: {frame}"
    assert frame["positions"].count("100%") == 4, f"the cuts are not in the corners: {frame}"
    assert frame["margin"] != "0px", "the console fills the window; the frame has nothing to cut"


def test_the_panels_are_outlined(lucid):
    """A panel with no outline is not a panel.

    The reference draws its panels as boxes with square corners, outlined
    all the way round in the primary colour. A coloured edge is allowed
    there because a box that is outlined on every side is a frame rather
    than a mark.
    """
    edges = lucid.evaluate(
        """() => {
      const read = (selector) => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const style = getComputedStyle(el);
        return {
          top: style.borderTopWidth + ' ' + style.borderTopColor,
          right: style.borderRightWidth + ' ' + style.borderRightColor,
          bottom: style.borderBottomWidth + ' ' + style.borderBottomColor,
          left: style.borderLeftWidth + ' ' + style.borderLeftColor,
        };
      };
      return {
        tree: read('.shell-tree'),
        article: read('.shell-main'),
        properties: read('.shell-properties'),
      };
    }"""
    )

    for name in ("tree", "properties"):
        panel = edges[name]
        assert panel, f"the {name} is not on the page"
        for side, value in panel.items():
            assert value.startswith("1px"), f"the {name} is not outlined: {side} {value}"
            red, green, blue = _rgb(value.split(" ", 1)[1])
            assert red > green * 2 and red > blue * 2, (
                f"the {name} is not outlined in red: {side} {value}"
            )

    article = edges["article"]
    assert article, "the article column is not on the page"
    for side in ("left", "right"):
        assert article[side].startswith("0px"), (
            f"the article column carries a {side} edge: {article[side]}"
        )


def test_the_selected_state_is_inverted_and_cut(lucid):
    """Black on the role colour, and the corner cut out of it."""
    active = lucid.locator(".shell-tree-item.is-active").first
    active.wait_for()

    state = active.evaluate("""(el) => {
      const style = getComputedStyle(el);
      return { colour: style.color, background: style.backgroundColor, clip: style.clipPath };
    }""")

    assert "polygon" in state["clip"], f"the selected row is not cut: {state}"

    tokens = lucid.evaluate(
        """() => {
          const shell = document.querySelector('.public-shell');
          // A fresh probe for every token: the skin transitions every
          // property, so a probe that is read twice reports the value it
          // was on the way to the new one.
          const read = (token) => {
            const probe = document.createElement('span');
            shell.appendChild(probe);
            probe.style.color = 'var(' + token + ')';
            const colour = getComputedStyle(probe).color;
            probe.remove();
            return colour;
          };
          return { fill: read('--lucid-p-fill'), ink: read('--cybr-no0') };
        }"""
    )

    assert state["background"] == tokens["fill"], (
        f"the selected row is not the role colour: {state} vs {tokens['fill']}"
    )
    assert state["colour"] == tokens["ink"], (
        f"the selected row does not carry the ground's ink: {state} vs {tokens['ink']}"
    )


def test_nothing_in_the_chrome_is_round(lucid):
    """Every corner in this system is cut."""
    rounded = lucid.evaluate(
        """() => {
          const chrome = document.querySelectorAll(
            '.navbar *, .shell-toolbar *, .shell-tree *, .shell-properties *, .shell-statusbar *'
          );
          const found = [];
          for (const el of chrome) {
            if (el.offsetParent === null && el.tagName !== 'BODY') continue;
            const radius = getComputedStyle(el).borderRadius;
            if (radius && radius !== '0px' && !/^0px 0px 0px 0px$/.test(radius)) {
              found.push(el.tagName + '.' + (el.className || '(none)') + ':' + radius);
            }
          }
          return found.slice(0, 12);
        }"""
    )

    assert rounded == [], f"the chrome rounds something: {rounded}"


def test_the_page_is_set_in_one_typeface(lucid):
    """The system has no second voice."""
    families = lucid.evaluate(
        """() => {
          const shell = document.querySelector('.public-shell');
          const style = getComputedStyle(shell);
          return {
            sans: style.getPropertyValue('--font-sans').trim(),
            mono: style.getPropertyValue('--font-mono').trim(),
            body: getComputedStyle(document.body).fontFamily,
          };
        }"""
    )

    assert families["sans"] == families["mono"], f"the skin has two voices: {families}"
    assert "JetBrains Mono" in families["body"], f"the skin is not wearing its face: {families}"


def test_the_headings_cycle_the_triad(app, app_server, page):
    """Red, then cyan, then green."""
    from app.utils import utc_now

    slug = f"lucid-headings-{uuid4().hex[:10]}"
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "lucid"
        db.session.add(
            Post(
                title="Lucid Headings",
                slug=slug,
                body="# One\n\nText.\n\n## Two\n\nText.\n\n### Three\n",
                published=True,
                published_at=utc_now(),
            )
        )
        db.session.commit()

    try:
        page.goto(f"{app_server}/post/{slug}")
        page.wait_for_selector("body.lucid-skin")
        colours = page.evaluate(
            """() => {
              const read = (selector) => {
                const el = document.querySelector(selector);
                return el ? getComputedStyle(el).color : null;
              };
              return {
                h1: read('.shell-main h1'),
                h2: read('.shell-main h2'),
                h3: read('.shell-main h3'),
              };
            }"""
        )

        assert colours["h1"], f"the article has no heading to read: {colours}"
        assert len({colours["h1"], colours["h2"], colours["h3"]}) == 3, (
            f"the triad is not cycling: {colours}"
        )
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def test_the_article_opens_with_its_name(app, app_server, page):
    """The panel opens with the name, and the facts sit at the end of the
    same line.

    The reference draws each of its entries as a box with a header row: the
    identity on the left, the metadata at the end of it. A post with no
    picture has no picture band either — the placeholder mark is a
    decoration, and the reference's entries carry none of it.
    """
    from app.utils import utc_now

    slug = f"lucid-panel-{uuid4().hex[:10]}"
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "lucid"
        post = Post(
            title="Lucid Panel",
            slug=slug,
            body="A paragraph of the article.\n",
            summary="The summary of the article.",
            published=True,
            published_at=utc_now(),
        )
        post.tags.append(Tag(name="Lucid Panel", slug=f"lucid-panel-{uuid4().hex[:8]}"))
        db.session.add(post)
        db.session.commit()

    try:
        page.goto(f"{app_server}/post/{slug}")
        page.wait_for_selector("body.lucid-skin")

        panel = page.evaluate(
            """() => {
          const read = (selector) => {
            const el = document.querySelector(selector);
            if (!el) return null;
            const r = el.getBoundingClientRect();
            const style = getComputedStyle(el);
            return {
              x: Math.round(r.x),
              y: Math.round(r.y),
              width: Math.round(r.width),
              height: Math.round(r.height),
              background: style.backgroundColor,
              display: style.display,
              colour: style.color,
            };
          };
          return {
            hero: read('.post-hero'),
            title: read('.post-hero-title'),
            meta: read('.post-meta'),
            panel: read('.post-full'),
            placeholder: read('.post-hero-img.img-placeholder'),
            tag: read('.post-tags a.tag'),
            share: read('.share-btn'),
          };
        }"""
        )

        assert panel["panel"]["background"] == "rgba(0, 0, 0, 0)", (
            f"the panel is filled rather than open: {panel['panel']}"
        )
        assert panel["placeholder"] is None or panel["placeholder"]["display"] == "none", (
            f"the placeholder is still drawn: {panel['placeholder']}"
        )
        assert panel["hero"]["height"] < 120, f"the post still has a picture band: {panel['hero']}"
        assert abs(panel["title"]["y"] - panel["meta"]["y"]) < panel["title"]["height"], (
            f"the name and the facts are not on one line: {panel}"
        )
        for name in ("tag", "share"):
            chip = panel[name]
            assert chip, f"the {name} chip is not on the page"
            assert chip["background"] == "rgb(41, 190, 204)", (
                f"the {name} chip is not a filled block: {chip}"
            )
            assert chip["colour"] == "rgb(3, 4, 8)", (
                f"the {name} chip does not carry the ground's ink: {chip}"
            )
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def _oklab_to_rgb(lab: tuple[float, float, float]) -> tuple[int, int, int]:
    """The sRGB channels of an oklab colour.

    A browser answers in whichever notation the colour was written in, and
    the system writes some of its colours in oklab.
    """
    lightness, a, b = lab
    l_ = lightness + 0.3963377774 * a + 0.2158037573 * b
    m_ = lightness - 0.1055613458 * a - 0.0638541728 * b
    s_ = lightness - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_**3, m_**3, s_**3
    red = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    green = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    blue = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s

    def gamma(channel: float) -> float:
        channel = max(0.0, min(1.0, channel))
        if channel <= 0.0031308:
            return 12.92 * channel
        return 1.055 * (channel ** (1 / 2.4)) - 0.055

    return tuple(
        int(round(gamma(channel) * 255)) for channel in (red, green, blue)
    )


def _rgb(colour: str) -> tuple[int, int, int]:
    """The three channels of a computed colour, in any of the notations a
    browser answers in.
    """
    if colour.startswith("oklab("):
        body = colour[colour.index("(") + 1 : colour.rindex(")")].replace("/", " ")
        parts = [float(part) for part in body.split() if part != "oklab"]
        return _oklab_to_rgb(tuple(parts[:3]))
    body = colour[colour.index("(") + 1 : colour.rindex(")")]
    numbers = []
    for part in body.replace("/", " ").replace(",", " ").split():
        try:
            numbers.append(float(part))
        except ValueError:
            continue
    if not numbers:
        return (0, 0, 0)
    if max(numbers[:3]) <= 1.0:
        numbers = [number * 255 for number in numbers[:3]]
    return tuple(int(round(number)) for number in numbers[:3])


# The palette the skin draws in (https://github.com/cybrcore/cybrcolors).
# Eleven base colours, each published in three tiers: the base itself, the
# base at forty per cent over the black, and the base at twenty per cent
# over it.
_PALETTE_BASES = (
    "#F24848",  # re
    "#30F291",  # gr
    "#F2D230",  # ye
    "#3061F2",  # bl
    "#A130F2",  # vi
    "#29BECC",  # cy
    "#F26118",  # og
    "#F230B2",  # pi
    "#898D99",  # wh
    "#4D5A80",  # me
    "#030408",  # no
)

PUBLISHED = {
    "black": "#030408",
    "white": "#898D99",
    "metal": "#4D5A80",
    "red": "#F24848",
    "cyan": "#29BECC",
    "green": "#30F291",
    "blue": "#3061F2",
}


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))


def _mix(first, second, weight):
    """A colour laid over another, at a weight, the way the palette's own
    tiers are made."""
    return tuple(
        weight * a + (1 - weight) * b for a, b in zip(first, second)
    )


def _palette_values() -> set[tuple[float, ...]]:
    """Every colour the system allows: the published values themselves, and
    the documented mixes of them — a tier over the black, and the ladder
    between the white and the metal."""
    values: set[tuple[float, ...]] = set()
    black = _hex_rgb("#030408")
    for base in _PALETTE_BASES:
        rgb = _hex_rgb(base)
        values.add(rgb)
        for weight in (0.4, 0.2):
            values.add(tuple(round(channel, 3) for channel in _mix(rgb, black, weight)))

    white = _hex_rgb("#898D99")
    metal = _hex_rgb("#4D5A80")
    for weight in (0.7, 0.4):
        values.add(tuple(round(channel, 3) for channel in _mix(white, metal, weight)))
    return values


ON_PALETTE = _palette_values()


def _on_palette(colour: str) -> bool:
    """True when a painted colour is a published value, or a documented mix
    of published values."""
    rgb = _rgb(colour)
    return any(
        all(abs(a - b) <= 1.0 for a, b in zip(rgb, value)) for value in ON_PALETTE
    )


def _alpha(colour: str) -> float | None:
    """The opacity of a computed colour, in either of the two notations a
    browser answers in.
    """
    if "rgba(" in colour:
        parts = colour[colour.index("(") + 1 : colour.index(")")].split(",")
        return float(parts[3])
    if "color(" in colour:
        body = colour[colour.index("(") + 1 : colour.rindex(")")]
        if "/" in body:
            return float(body.rsplit("/", 1)[1].strip())
    return None


def test_the_chrome_is_a_film_over_the_ground(lucid):
    """A pane is a thin black film over the wallpaper, and the wallpaper is
    the wallpaper you see. This is what separates glass from paint.

    The film is a little under half of its own colour. Anything heavier is
    a sheet laid over the light rather than a film on it.
    """
    panes = lucid.evaluate(
        """() => {
      const read = (sel) => {
        const el = document.querySelector(sel);
        if (!el) return null;
        const s = getComputedStyle(el);
        return { colour: s.backgroundColor, blur: s.backdropFilter };
      };
      return { navbar: read('.navbar'), tree: read('.shell-tree') };
    }"""
    )

    for name, pane in panes.items():
        assert pane, f"the {name} is not on the page"
        alpha = _alpha(pane["colour"])
        assert alpha is not None, f"the {name} names no opacity: {pane['colour']}"
        assert alpha <= 0.5, f"the {name} is a slab, not a film: {pane['colour']}"
        assert "blur" in pane["blur"], f"the {name} carries no blur: {pane['blur']}"


def test_the_frame_is_the_primary_colour(lucid):
    """The reference draws the frame as one unbroken line of the primary
    colour. A frame held back is a frame the reader has to look for.

    The line is deepened on the light ground so that it reads on paper, so
    the assertion is against the skin's own frame colour rather than
    against one hard-coded value.
    """
    frame = lucid.evaluate(
        """() => {
      const shell = document.querySelector('.public-shell');
      const style = getComputedStyle(shell, '::after');
      const probe = document.createElement('span');
      probe.style.color = 'var(--lucid-frame)';
      shell.appendChild(probe);
      const token = getComputedStyle(probe).color;
      probe.remove();
      return { colour: style.borderTopColor, token: token };
    }"""
    )

    assert frame["colour"] == frame["token"], f"the frame is not the frame's own colour: {frame}"
    red, green, blue = _rgb(frame["colour"])
    assert red > green * 2 and red > blue * 2, f"the frame is not a red: {frame}"


def test_the_outline_of_a_control_is_the_primary_colour(lucid):
    """The outline of a control is the primary colour held back. It is not
    the neutral seam that divides one panel from another.
    """
    edges = lucid.evaluate(
        """() => {
      const shell = document.querySelector('.public-shell');
      const probe = document.createElement('span');
      shell.appendChild(probe);
      const read = (token) => {
        probe.style.color = 'var(' + token + ')';
        return getComputedStyle(probe).color;
      };
      const out = { edge: read('--lucid-edge'), seam: read('--glass-edge') };
      probe.remove();
      const field = document.querySelector('#shell-tree-filter');
      if (field) out.field = getComputedStyle(field).borderTopColor;
      return out;
    }"""
    )

    assert edges["edge"] != edges["seam"], f"the outline is the neutral seam: {edges}"
    red, green, blue = _rgb(edges["edge"])
    assert red > green * 2 and red > blue * 2, f"the outline is not a red: {edges}"
    if edges.get("field"):
        assert edges["field"] != edges["seam"], (
            f"the field wears the neutral seam: {edges['field']} vs {edges['seam']}"
        )


def test_the_scrollbar_is_the_primary_colour(lucid):
    """Thin, coloured to the primary, and out of the way when it is not
    being used.
    """
    bar = lucid.evaluate(
        """() => {
      const el = document.querySelector('.shell-main');
      const shell = document.querySelector('.public-shell');
      const probe = document.createElement('span');
      shell.appendChild(probe);
      probe.style.color = 'var(--lucid-p0)';
      const role = getComputedStyle(probe).color;
      probe.remove();
      return { bar: getComputedStyle(el).scrollbarColor, role: role };
    }"""
    )

    assert bar["bar"].startswith(bar["role"]), (
        f"the scrollbar is not the primary: {bar['bar']} vs {bar['role']}"
    )


def test_the_chrome_is_inked_with_the_palette(lucid):
    """Every colour the reader sees is a published value of the system.

    The palette publishes eleven base colours in three tiers each, and it
    publishes no white at all: its white is #898D99, a mid grey, and its
    ink on paper is its own black. A skin that invents a fourth kind of
    colour — a lighter #D6DAE4, say — reads as a different system wearing
    this one's name.
    """
    # The skin transitions every property, and a colour read mid
    # transition is an interpolated one — the browser answers in oklab,
    # because that is where it interpolates. Freeze the chrome first, so
    # the colour read is the colour the reader ends up with.
    lucid.evaluate(
        """() => {
      const existing = document.querySelector('style[nonce]');
      const style = document.createElement('style');
      if (existing && existing.nonce) style.setAttribute('nonce', existing.nonce);
      style.textContent =
        '*, *::before, *::after { transition: none !important; animation: none !important; }';
      document.head.appendChild(style);
    }"""
    )

    ink = lucid.evaluate(
        """() => {
      const shell = document.querySelector('.public-shell');
      // A fresh probe for every token: a probe that is read twice reports
      // the value it was on the way to the new one.
      const token = (name) => {
        const probe = document.createElement('span');
        shell.appendChild(probe);
        probe.style.color = 'var(' + name + ')';
        const colour = getComputedStyle(probe).color;
        probe.remove();
        return colour;
      };
      const read = (selector) => {
        const el = document.querySelector(selector);
        return el ? getComputedStyle(el).color : null;
      };
      const out = {
        prose: read('.shell-main p'),
        white: token('--cybr-wh0'),
        metal: token('--cybr-me0'),
        red: token('--cybr-re0'),
        cyan: token('--cybr-cy0'),
        painted: {
          prose: read('.shell-main p'),
          heading: read('.shell-main h1, .shell-main h2, .shell-main h3'),
          brand: read('.shell-brand-name'),
          status: read('.shell-statusbar'),
          tree: read('.shell-tree-item'),
          chip: read('.shell-chip-icon'),
          filter: read('.shell-tree-filter-icon'),
        },
      };
      return out;
    }"""
    )

    assert ink["prose"], f"the article has no prose to read: {ink}"
    for name, value in (
        ("white", ink["white"]),
        ("metal", ink["metal"]),
        ("red", ink["red"]),
        ("cyan", ink["cyan"]),
    ):
        assert _rgb(value) == _hex_rgb(PUBLISHED[name]), (
            f"the palette's {name} has moved: {value}"
        )

    off_palette = []
    for name, value in ink["painted"].items():
        if value is None:
            continue
        if not _on_palette(value):
            off_palette.append(f"{name}: {value}")
    assert off_palette == [], f"the chrome paints a colour the palette does not name: {off_palette}"


def test_the_chrome_draws_the_skins_own_glyphs(lucid):
    """The marks in the chrome are the skin's own.

    The sprite is drawn to this system's geometry: square caps, mitred
    joins, no rounded corner. A mark borrowed from another skin brings
    another system's geometry with it, and the frame stops reading as one
    thing.
    """
    marks = lucid.evaluate(
        """() => {
      const chrome = document.querySelectorAll(
        '.navbar *, .shell-toolbar *, .shell-tree *, .shell-properties *, .shell-statusbar *'
      );
      const uses = [];
      for (const el of chrome) {
        for (const use of el.querySelectorAll('use')) {
          uses.push(use.getAttribute('href') || '');
        }
      }
      const symbols = Array.from(document.querySelectorAll('.lc-sprite symbol'))
        .map((symbol) => '#' + symbol.id);
      return { uses: uses.slice(0, 40), symbols: symbols };
    }"""
    )

    assert marks["uses"], "the chrome draws no marks at all"
    assert len(marks["symbols"]) >= 20, f"the sprite is thin: {len(marks['symbols'])}"
    for href in marks["uses"]:
        assert href.startswith("#lc-"), f"the chrome draws a foreign mark: {href}"
        assert href in marks["symbols"], f"the chrome names a mark the skin does not draw: {href}"


def test_the_chrome_clears_the_frames_cut_corners(lucid):
    """The frame cuts its corners, and the chrome inside it keeps clear.

    A brand mark that sits under the chamfer has its corner sliced off by
    the frame, which reads as a mistake rather than as depth. The chrome
    keeps the notch plus a hair's breadth of air.
    """
    geometry = lucid.evaluate(
        """() => {
      const shell = document.querySelector('.public-shell');
      const style = getComputedStyle(shell);
      const shellRect = shell.getBoundingClientRect();
      const mark = document.querySelector('.shell-brand-mark');
      const row = document.querySelector('.shell-toolbar');
      const field = document.querySelector('#shell-tree-filter');
      const markRect = mark ? mark.getBoundingClientRect() : null;
      const fieldStyle = field ? getComputedStyle(field) : null;
      return {
        inset: parseFloat(style.paddingLeft),
        notch: parseFloat(style.getPropertyValue('--lucid-notch-l')),
        markLeft: markRect ? markRect.left - shellRect.left : null,
        rowPad: row ? parseFloat(getComputedStyle(row).paddingLeft) : null,
        fieldPad: fieldStyle ? parseFloat(fieldStyle.paddingLeft) : null,
      };
    }"""
    )

    assert geometry["notch"] > 0, f"the frame has no cut to clear: {geometry}"
    assert geometry["markLeft"] is not None, "the page has no brand mark"
    assert geometry["markLeft"] >= geometry["inset"] + geometry["notch"], (
        f"the brand mark sits under the frame's cut: {geometry}"
    )
    assert geometry["rowPad"] >= geometry["notch"], (
        f"the toolbar does not clear the frame's cut: {geometry}"
    )
    if geometry["fieldPad"] is not None:
        assert geometry["fieldPad"] >= 4, (
            f"the filter field's text is flush against its border: {geometry}"
        )
