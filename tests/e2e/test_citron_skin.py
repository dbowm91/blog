"""End-to-end coverage for the Citron printed-card skin."""

import re

import pytest

from app.extensions import db
from app.models import Project, SiteSettings

pytestmark = pytest.mark.e2e


def _alpha(value):
    """Return a computed colour's alpha, treating omitted alpha as opaque."""
    if not value:
        return None
    match = re.search(r"/\s*([0-9.]+)\s*\)", value)
    if match:
        return float(match.group(1))
    if value.startswith("rgba("):
        match = re.search(r",\s*([0-9.]+)\s*\)$", value)
        return float(match.group(1)) if match else None
    if value == "transparent":
        return 0.0
    if value.startswith(("rgb(", "color(")):
        return 1.0
    return None


@pytest.fixture
def citron(app, app_server, page):
    """The e2e site in the shell, wearing Citron and carrying a project."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "citron"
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

    page.citron_base = app_server
    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.citron-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


class TestCitronSkin:
    def test_the_skin_is_applied(self, citron):
        state = citron.evaluate(
            """() => {
              const link = Array.from(document.querySelectorAll('link[rel="stylesheet"]'))
                .find((item) => item.href.includes('citron.css'));
              const shell = document.querySelector('.public-shell');
              return {
                body: document.body.classList.contains('citron-skin'),
                href: link ? link.href : null,
                media: link ? link.media : null,
                loaded: Boolean(link && link.sheet),
                stock: shell ? getComputedStyle(shell).getPropertyValue('--ct-stock').trim() : '',
              };
            }"""
        )
        assert state["body"], "the body is not wearing Citron"
        assert state["href"] and "citron.css" in state["href"], state
        assert state["media"] == "screen", state
        assert state["loaded"], "the Citron stylesheet did not load"
        assert state["stock"], "the Citron palette token is not applied"

    def test_the_ground_is_washed(self, citron):
        ground = citron.evaluate(
            """() => {
              const style = getComputedStyle(document.querySelector('.public-shell'), '::before');
              return { image: style.backgroundImage, colour: style.backgroundColor };
            }"""
        )
        assert ground["image"].count("radial-gradient") >= 3, (
            f"the ground has no three-wash composition: {ground['image']}"
        )
        assert ground["colour"] not in ("transparent", "rgba(0, 0, 0, 0)"), ground

    def test_the_panes_are_matte_and_opaque(self, citron):
        panes = citron.evaluate(
            """() => {
              const read = (selector) => {
                const el = document.querySelector(selector);
                if (!el) return null;
                const style = getComputedStyle(el);
                return { background: style.backgroundColor, filter: style.backdropFilter };
              };
              return { tree: read('.shell-tree'), properties: read('.shell-properties') };
            }"""
        )
        for name in ("tree", "properties"):
            pane = panes[name]
            assert pane, f"the {name} pane is missing"
            assert pane["filter"] == "none", f"the {name} pane still blurs: {pane}"
            assert _alpha(pane["background"]) == 1.0, (
                f"the {name} pane is not an opaque printed card: {pane}"
            )

    def test_the_chrome_draws_citron_glyphs(self, citron):
        marks = citron.evaluate(
            """() => Array.from(document.querySelectorAll('.shell-tree-icon use'))
              .map((use) => use.getAttribute('href'))"""
        )
        assert marks, "the navigator draws no glyphs"
        assert all(href and href.startswith("#ct-") for href in marks), marks

    def test_the_filter_row_has_one_category_glyph_per_chip(self, citron):
        citron.goto(f"{citron.citron_base}/projects")
        citron.wait_for_selector(".shell-chip.is-filter")
        chips = citron.evaluate(
            """() => Array.from(document.querySelectorAll('.shell-chip.is-filter'))
              .map((chip) => Array.from(chip.querySelectorAll('.shell-chip-icon use'))
                .map((use) => use.getAttribute('href')))"""
        )
        assert chips, "the filter row has no category chips"
        for index, marks in enumerate(chips):
            assert len(marks) == 1, f"filter chip {index} has {len(marks)} marks: {marks}"
            assert marks[0] and marks[0].startswith("#ct-cat-"), marks

    def test_the_two_grounds_have_distinct_background_and_accent_colours(self, citron):
        def read_scheme(scheme):
            citron.evaluate(
                "(scheme) => document.documentElement.setAttribute('data-color-scheme', scheme)",
                scheme,
            )
            return citron.evaluate(
                """() => {
                  const shell = document.querySelector('.public-shell');
                  const style = getComputedStyle(shell);
                  const ground = getComputedStyle(shell, '::before');
                  return {
                    scheme: document.documentElement.getAttribute('data-color-scheme'),
                    background: ground.backgroundColor,
                    accent: style.getPropertyValue('--accent-text').trim(),
                  };
                }"""
            )

        dark = read_scheme("dark")
        light = read_scheme("light")
        assert dark["scheme"] == "dark" and light["scheme"] == "light"
        assert dark["background"] != light["background"], (dark, light)
        assert dark["accent"] != light["accent"], (dark, light)
