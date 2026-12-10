"""End-to-end coverage for the Cardinal skin.

The skin is a design system rather than a repaint, so what has to hold in
a real browser is the ground and the heat in it, the glass over it, the
marks the chrome draws itself, and the two grounds the system carries.
"""

import re

import pytest

from app.extensions import db
from app.models import Project, SiteSettings

pytestmark = pytest.mark.e2e


def _alpha(value):
    """The opacity a computed colour carries.

    A browser reports a translucent colour in whichever form it likes:
    `rgba(5, 22, 26, 0.58)` in the old syntax and
    `color(srgb 5 22 26 / 0.58)` in the new one, and a sheet that is
    read by a test has to accept both.
    """
    match = re.search(r"/\s*([0-9.]+)\s*\)", value)
    if match:
        return float(match.group(1))
    match = re.search(r"rgba\([^)]*?,\s*([0-9.]+)\s*\)", value)
    if match:
        return float(match.group(1))
    return None


@pytest.fixture
def cardinal(app, app_server, page):
    """The site in the shell, wearing the Cardinal skin."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "cardinal"
        db.session.commit()
        existing = db.session.execute(
            db.select(Project).filter(Project.slug == "devlog")
        ).scalar_one_or_none()
        if existing is None:
            db.session.add(
                Project(
                    title="DevLog",
                    slug="devlog",
                    body="Project body.",
                    category="agents",
                    published=True,
                    sort_order=0,
                )
            )
            db.session.commit()

    page.devlog_base = app_server

    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.cardinal-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def test_the_ground_is_washed(cardinal):
    """The heat is in the room: one wash of red from the corner, the
    ember at the far side, and a low band of light under it.
    """
    ground = cardinal.evaluate(
        """() => {
      const style = getComputedStyle(document.querySelector('.public-shell'), '::before');
      return {
        image: style.backgroundImage,
        colour: style.backgroundColor,
      };
    }"""
    )

    assert ground["image"].count("radial-gradient") >= 3, (
        f"the ground is not washed: {ground['image']}"
    )
    assert "rgba(0, 0, 0, 0)" != ground["colour"], "the ground has no colour of its own"


def test_the_panes_are_glass(cardinal):
    """A pane is a film over the light, and what is behind it is what you
    see through it.
    """
    panes = cardinal.evaluate(
        """() => {
      const read = (selector) => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const style = getComputedStyle(el);
        return { background: style.backgroundColor, filter: style.backdropFilter };
      };
      return {
        tree: read('.shell-tree'),
        properties: read('.shell-properties'),
        column: read('.public-shell .shell-frame > .container'),
      };
    }"""
    )

    for name in ("tree", "properties"):
        pane = panes[name]
        assert pane, f"the {name} is not on the page"
        alpha = _alpha(pane["background"])
        assert alpha is not None, f"the {name} is opaque rather than a film: {pane}"
        assert alpha < 1, f"the {name} is opaque rather than a film: {pane}"
        assert alpha > 0.4, f"the {name} is a film so thin it loses its ink: {pane}"
        assert "blur" in pane["filter"], f"the {name} does not blur: {pane}"

    assert _alpha(panes["column"]["background"]) == 0, (
        f"the column paints over the ground: {panes['column']}"
    )


def test_the_chrome_draws_the_skin_s_own_glyphs(cardinal):
    """The navigator's marks are Cardinal's, and each is a sleeve with a
    bright filament inside it, both drawn in the same place.
    """
    marks = cardinal.evaluate(
        """() => {
      const uses = Array.from(document.querySelectorAll('.shell-tree-icon use'))
        .map((use) => use.getAttribute('href'));
      const sprite = document.querySelector('.cd-sprite');
      const symbol = sprite ? sprite.querySelector('symbol') : null;
      const layers = symbol ? symbol.querySelectorAll('use') : [];
      const sleeve = layers.length > 0 ? layers[0] : null;
      const filament = layers.length > 1 ? layers[1] : null;
      return {
        uses,
        sprite: Boolean(sprite),
        layers: layers.length,
        transform: sleeve ? sleeve.getAttribute('transform') : null,
        opacity: sleeve ? sleeve.getAttribute('opacity') : null,
        filamentOpacity: filament ? filament.getAttribute('opacity') : null,
        widths: Array.from(layers).map((layer) => layer.getAttribute('stroke-width')),
      };
    }"""
    )

    assert marks["sprite"], "the Cardinal sprite is not on the page"
    assert marks["uses"], "the navigator draws no sprite glyphs"
    assert all(href.startswith("#cd-") for href in marks["uses"]), marks["uses"]
    assert marks["layers"] == 2, "a mark is not drawn twice"
    assert not marks["transform"], "the two copies are not in the same place"
    assert float(marks["opacity"]) < 0.5, "the sleeve is not taken down"
    assert marks["filamentOpacity"] is None, "the filament is not at full strength"


def test_the_filter_row_carries_one_mark(cardinal):
    """The house paints a small square in front of every filter chip. A
    skin that draws its own glyph switches that square off: a bullet
    beside an icon says the same thing twice.
    """
    cardinal.goto(f"{cardinal.devlog_base}/projects")
    cardinal.wait_for_selector(".shell-chip.is-filter")

    chips = cardinal.evaluate(
        """() => {
      const chip = document.querySelector('.shell-chip.is-filter');
      if (!chip) return null;
      const style = getComputedStyle(chip, '::before');
      const icon = chip.querySelector('.shell-chip-icon');
      const use = icon ? icon.querySelector('use') : null;
      return {
        display: style.display,
        content: style.content,
        icon: use ? use.getAttribute('href') : null,
        outer: chip.outerHTML,
      };
    }"""
    )

    assert chips, "the filter row is not on the page"
    assert chips["display"] == "none", (
        f"the house's square is still in front of the glyph: {chips['outer']}"
    )
    assert chips["icon"], f"the filter chip draws no glyph: {chips['outer']}"
    assert chips["icon"].startswith("#cd-cat-"), chips["icon"]


def test_the_two_grounds_are_two_grounds(cardinal):
    """The skin carries both schemes, so the light ground is Cardinal's
    own and not the theme's.
    """

    def read():
        return cardinal.evaluate(
            """() => {
        const style = getComputedStyle(document.querySelector('.public-shell'));
        return {
          scheme: document.documentElement.getAttribute('data-color-scheme'),
          text: style.getPropertyValue('--text').trim(),
          accent: style.getPropertyValue('--accent-text').trim(),
          ground: style.getPropertyValue('--bg').trim(),
        };
      }"""
        )

    def set_scheme(scheme):
        cardinal.evaluate(
            "(scheme) => document.documentElement.setAttribute('data-color-scheme', scheme)",
            scheme,
        )
        return read()

    dark = set_scheme("dark")
    light = set_scheme("light")

    assert dark["scheme"] == "dark", dark
    assert light["scheme"] == "light", light
    assert dark["text"] != light["text"], "the two grounds share one ink"
    assert dark["accent"] != light["accent"], "the two grounds share one accent"
    assert dark["ground"] != light["ground"], "the two grounds share one ground"
