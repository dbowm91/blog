"""End-to-end coverage for the Cobalt skin.

The skin is a design system rather than a repaint, so what has to hold in
a real browser is the ground, the laminate over it, the glyphs the chrome
draws itself, and the two grounds the system carries.
"""

import re

import pytest

from app.extensions import db
from app.models import SiteSettings

pytestmark = pytest.mark.e2e


def _alpha(value):
    """The opacity a computed colour carries.

    A browser reports a translucent colour in whichever form it likes:
    `rgba(30, 22, 17, 0.58)` in the old syntax and
    `color(srgb 30 22 17 / 0.58)` in the new one, and a sheet that is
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
def cobalt(app, app_server, page):
    """The site in the shell, wearing the Cobalt skin."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "cobalt"
        db.session.commit()

    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.cobalt-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def test_the_ground_is_ruled_and_washed(cobalt):
    """The colour is in the room: the ground behind the chrome carries an
    azure wash over a ruled navy, rather than one flat colour.
    """
    ground = cobalt.evaluate(
        """() => {
      const style = getComputedStyle(document.querySelector('.public-shell'), '::before');
      return {
        image: style.backgroundImage,
        colour: style.backgroundColor,
      };
    }"""
    )

    assert ground["image"].count("radial-gradient") >= 2, (
        f"the ground is not washed: {ground['image']}"
    )
    assert ground["image"].count("linear-gradient") >= 2, (
        f"the ground is not ruled: {ground['image']}"
    )
    assert "rgba(0, 0, 0, 0)" != ground["colour"], "the ground has no colour of its own"


def test_the_panes_are_laminate(cobalt):
    """Cobalt's pane is a tinted film: it carries the blue of the skin
    and it lets the wash behind it through.
    """
    panes = cobalt.evaluate(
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
        assert alpha > 0.5, f"the {name} is a film so thin it loses its ink: {pane}"
        assert "blur" in pane["filter"], f"the {name} does not blur: {pane}"

    assert _alpha(panes["column"]["background"]) == 0, (
        f"the column paints over the ground: {panes['column']}"
    )


def test_the_chrome_draws_the_skin_s_own_glyphs(cobalt):
    """The navigator's marks are Cobalt's, and they are the filled ones."""
    marks = cobalt.evaluate(
        """() => {
      const uses = Array.from(document.querySelectorAll('.shell-tree-icon use'))
        .map((use) => use.getAttribute('href'));
      const sprite = document.querySelector('.cb-sprite');
      const symbol = sprite ? sprite.querySelector('symbol') : null;
      return {
        uses,
        fill: symbol ? symbol.getAttribute('fill') : null,
        strokeWidth: symbol ? symbol.getAttribute('stroke-width') : null,
        sprite: Boolean(sprite),
      };
    }"""
    )

    assert marks["sprite"], "the Cobalt sprite is not on the page"
    assert marks["uses"], "the navigator draws no sprite glyphs"
    assert all(href.startswith("#cb-") for href in marks["uses"]), marks["uses"]
    assert marks["fill"] == "currentColor", "the glyphs are not filled"
    assert marks["strokeWidth"] is None, "the glyphs are stroked rather than filled"


def test_the_two_grounds_are_two_grounds(cobalt):
    """The skin carries both schemes, so the light ground is Cobalt's
    paper and not the theme's.
    """

    def read():
        return cobalt.evaluate(
            """() => {
        const style = getComputedStyle(document.querySelector('.public-shell'));
        return {
          scheme: document.documentElement.getAttribute('data-color-scheme'),
          text: style.getPropertyValue('--text').trim(),
          accent: style.getPropertyValue('--accent-text').trim(),
        };
      }"""
        )

    def set_scheme(scheme):
        cobalt.evaluate(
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
