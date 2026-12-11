"""End-to-end coverage for the Tidemark survey-sheet skin."""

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
def tidemark(app, app_server, page):
    """The e2e site in the shell, wearing Tidemark and carrying a project."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "tidemark"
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

    page.tidemark_base = app_server
    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.tidemark-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


class TestTidemarkSkin:
    def test_the_skin_is_applied(self, tidemark):
        state = tidemark.evaluate(
            """() => {
              const link = Array.from(document.querySelectorAll('link[rel="stylesheet"]'))
                .find((item) => item.href.includes('tidemark.css'));
              const shell = document.querySelector('.public-shell');
              return {
                body: document.body.classList.contains('tidemark-skin'),
                href: link ? link.href : null,
                media: link ? link.media : null,
                loaded: Boolean(link && link.sheet),
                stock: shell ? getComputedStyle(shell).getPropertyValue('--tm-stock').trim() : '',
              };
            }"""
        )
        assert state["body"], "the body is not wearing Tidemark"
        assert state["href"] and "tidemark.css" in state["href"], state
        assert state["media"] == "screen", state
        assert state["loaded"], "the Tidemark stylesheet did not load"
        assert state["stock"], "the Tidemark palette token is not applied"

    def test_the_ground_is_washed_and_ruled(self, tidemark):
        ground = tidemark.evaluate(
            """() => {
              const style = getComputedStyle(document.querySelector('.public-shell'), '::before');
              return { image: style.backgroundImage, colour: style.backgroundColor };
            }"""
        )
        assert ground["image"].count("radial-gradient") >= 3, (
            f"the ground has no three-wash composition: {ground['image']}"
        )
        assert "linear-gradient" in ground["image"], (
            f"the ground is not ruled with a survey grid: {ground['image']}"
        )
        assert ground["colour"] not in ("transparent", "rgba(0, 0, 0, 0)"), ground

    def test_the_panes_are_matte_and_opaque(self, tidemark):
        panes = tidemark.evaluate(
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
                f"the {name} pane is not an opaque sheet of chart paper: {pane}"
            )

    def test_the_chrome_draws_tidemark_glyphs(self, tidemark):
        marks = tidemark.evaluate(
            """() => Array.from(document.querySelectorAll('.shell-tree-icon use'))
              .map((use) => use.getAttribute('href'))"""
        )
        assert marks, "the navigator draws no glyphs"
        assert all(href and href.startswith("#tm-") for href in marks), marks

    def test_every_mark_is_cut_by_the_waterline(self, tidemark):
        halves = tidemark.evaluate(
            """() => {
              const symbol = document.querySelector('#tm-home');
              if (!symbol) return [];
              return Array.from(symbol.querySelectorAll('use'))
                .map((use) => ({
                  clip: use.getAttribute('clip-path') || '',
                  stroke: use.getAttribute('stroke') || use.getAttribute('fill') || '',
                }));
            }"""
        )
        assert len(halves) == 2, f"the home mark is not drawn in two halves: {halves}"
        assert any("tm-dry" in half["clip"] for half in halves), halves
        assert any("tm-wet" in half["clip"] for half in halves), halves
        wet = [half for half in halves if "tm-wet" in half["clip"]]
        assert "--tm-wet" in wet[0]["stroke"], wet

    def test_the_filter_row_has_one_category_glyph_per_chip(self, tidemark):
        tidemark.goto(f"{tidemark.tidemark_base}/projects")
        tidemark.wait_for_selector(".shell-chip.is-filter")
        chips = tidemark.evaluate(
            """() => Array.from(document.querySelectorAll('.shell-chip.is-filter'))
              .map((chip) => Array.from(chip.querySelectorAll('.shell-chip-icon use'))
                .map((use) => use.getAttribute('href')))"""
        )
        assert chips, "the filter row has no category chips"
        for index, marks in enumerate(chips):
            assert len(marks) == 1, f"filter chip {index} has {len(marks)} marks: {marks}"
            assert marks[0] and marks[0].startswith("#tm-cat-"), marks

    def test_the_house_square_is_switched_off_for_the_skin_glyphs(self, tidemark):
        square = tidemark.evaluate(
            """() => {
              const chip = document.querySelector('.shell-chip.is-filter');
              if (!chip) return null;
              return getComputedStyle(chip, '::before').display;
            }"""
        )
        assert square == "none", f"the house's square stands beside the skin's own mark: {square}"

    def test_the_two_grounds_have_distinct_background_and_accent_colours(self, tidemark):
        def read_scheme(scheme):
            tidemark.evaluate(
                "(scheme) => document.documentElement.setAttribute('data-color-scheme', scheme)",
                scheme,
            )
            return tidemark.evaluate(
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
