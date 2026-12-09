"""End-to-end coverage for the Ember skin.

The skin is a design system rather than a repaint, so what has to hold in
a real browser is the ground, the plate over it, the glyphs the chrome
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
def ember(app, app_server, page):
    """The site in the shell, wearing the Ember skin."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "ember"
        db.session.commit()

    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.ember-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


def test_the_ground_is_washed(ember):
    """The colour is in the room: the ground behind the chrome carries an
    ember glow rather than one flat colour.
    """
    ground = ember.evaluate(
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
    assert "rgba(0, 0, 0, 0)" != ground["colour"], "the ground has no colour of its own"


def test_the_panes_are_matte(ember):
    """A plate is a plate: the chrome is solid, and it does not blur what
    is behind it.
    """
    panes = ember.evaluate(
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
        assert _alpha(pane["background"]) is None, (
            f"the {name} is translucent rather than a plate: {pane}"
        )
        assert pane["filter"] in ("none", ""), f"the {name} blurs: {pane}"

    assert _alpha(panes["column"]["background"]) == 0, (
        f"the column paints over the ground: {panes['column']}"
    )


def test_the_chrome_draws_the_skin_s_own_glyphs(ember):
    """The navigator's marks are Ember's, and they are the straight ones.
    """
    marks = ember.evaluate(
        """() => {
      const uses = Array.from(document.querySelectorAll('.shell-tree-icon use'))
        .map((use) => use.getAttribute('href'));
      const sprite = document.querySelector('.em-sprite');
      const cap = sprite
        ? sprite.querySelector('symbol').getAttribute('stroke-linecap')
        : null;
      return { uses, cap, sprite: Boolean(sprite) };
    }"""
    )

    assert marks["sprite"], "the Ember sprite is not on the page"
    assert marks["uses"], "the navigator draws no sprite glyphs"
    assert all(href.startswith("#em-") for href in marks["uses"]), marks["uses"]
    assert marks["cap"] == "butt", "the glyphs are not Ember's own"


def test_the_two_grounds_are_two_grounds(ember):
    """The skin carries both schemes, so the light ground is Ember's
    paper and not the theme's.
    """
    def read():
        return ember.evaluate(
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
        ember.evaluate(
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
