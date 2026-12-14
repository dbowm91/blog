"""End-to-end coverage for the Bindery bound-book skin."""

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
def bindery(app, app_server, page):
    """The e2e site in the shell, wearing Bindery and carrying a project."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        previous_skin = settings.site_skin
        settings.site_layout = "shell"
        settings.site_skin = "bindery"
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

    page.bindery_base = app_server
    try:
        page.goto(f"{app_server}/")
        page.wait_for_selector("body.bindery-skin")
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            settings.site_skin = previous_skin
            db.session.commit()


class TestBinderySkin:
    def test_the_skin_is_applied(self, bindery):
        state = bindery.evaluate(
            """() => {
              const link = Array.from(document.querySelectorAll('link[rel="stylesheet"]'))
                .find((item) => item.href.includes('bindery.css'));
              const shell = document.querySelector('.public-shell');
              return {
                body: document.body.classList.contains('bindery-skin'),
                href: link ? link.href : null,
                media: link ? link.media : null,
                loaded: Boolean(link && link.sheet),
                stock: shell ? getComputedStyle(shell).getPropertyValue('--bd-stock').trim() : '',
              };
            }"""
        )
        assert state["body"], "the body is not wearing Bindery"
        assert state["href"] and "bindery.css" in state["href"], state
        assert state["media"] == "screen", state
        assert state["loaded"], "the Bindery stylesheet did not load"
        assert state["stock"], "the Bindery palette token is not applied"

    def test_the_ground_is_washed_and_tooled(self, bindery):
        ground = bindery.evaluate(
            """() => {
              const style = getComputedStyle(document.querySelector('.public-shell'), '::before');
              return { image: style.backgroundImage, colour: style.backgroundColor };
            }"""
        )
        assert ground["image"].count("radial-gradient") >= 3, (
            f"the ground has no three-wash composition: {ground['image']}"
        )
        assert "repeating-linear-gradient" in ground["image"], (
            f"the ground carries no blind tooling: {ground['image']}"
        )
        assert ground["colour"] not in ("transparent", "rgba(0, 0, 0, 0)"), ground

    def test_the_panes_are_matte_and_opaque(self, bindery):
        panes = bindery.evaluate(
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
                f"the {name} pane is not an opaque board: {pane}"
            )

    def test_the_chrome_draws_bindery_glyphs(self, bindery):
        marks = bindery.evaluate(
            """() => Array.from(document.querySelectorAll('.shell-tree-icon use'))
              .map((use) => use.getAttribute('href'))"""
        )
        assert marks, "the navigator draws no glyphs"
        assert all(href and href.startswith("#bd-") for href in marks), marks

    def test_every_mark_is_cut_by_the_tide_line(self, bindery):
        marks = bindery.evaluate(
            """() => {
              const symbol = document.querySelector('#bd-home');
              if (!symbol) return [];
              return Array.from(symbol.children).map((child) => ({
                tag: child.tagName.toLowerCase(),
                stroke: child.getAttribute('stroke') || '',
                clip: child.getAttribute('clip-path') || '',
              }));
            }"""
        )
        assert len(marks) == 2, f"the home mark is not drawn in two halves: {marks}"
        assert all(mark["tag"] == "use" for mark in marks), marks
        assert any("bd-dry" in mark["clip"] for mark in marks), marks
        assert any("bd-wet" in mark["clip"] for mark in marks), marks
        wet = [mark for mark in marks if "bd-wet" in mark["clip"]]
        assert "--bd-wet" in wet[0]["stroke"], wet

    def test_the_filter_row_has_one_category_glyph_per_chip(self, bindery):
        bindery.goto(f"{bindery.bindery_base}/projects")
        bindery.wait_for_selector(".shell-chip.is-filter")
        chips = bindery.evaluate(
            """() => Array.from(document.querySelectorAll('.shell-chip.is-filter'))
              .map((chip) => Array.from(chip.querySelectorAll('.shell-chip-icon use'))
                .map((use) => use.getAttribute('href')))"""
        )
        assert chips, "the filter row has no category chips"
        for index, marks in enumerate(chips):
            assert len(marks) == 1, f"filter chip {index} has {len(marks)} marks: {marks}"
            assert marks[0] and marks[0].startswith("#bd-cat-"), marks

    def test_the_house_square_is_switched_off_for_the_skin_glyphs(self, bindery):
        square = bindery.evaluate(
            """() => {
              const chip = document.querySelector('.shell-chip.is-filter');
              if (!chip) return null;
              return getComputedStyle(chip, '::before').display;
            }"""
        )
        assert square == "none", f"the house's square stands beside the skin's own mark: {square}"

    def test_the_two_grounds_have_distinct_background_and_accent_colours(self, bindery):
        def read_scheme(scheme):
            bindery.evaluate(
                "(scheme) => document.documentElement.setAttribute('data-color-scheme', scheme)",
                scheme,
            )
            return bindery.evaluate(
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

    def test_the_mobile_palette_keeps_its_result_labels(self, bindery):
        original = bindery.viewport_size
        bindery.set_viewport_size({"width": 390, "height": 844})
        try:
            bindery.goto(f"{bindery.bindery_base}/")
            bindery.wait_for_selector("body.bindery-skin")
            bindery.locator("#shell-palette-trigger").click()
            bindery.wait_for_selector(".shell-palette-item", timeout=10_000)
            state = bindery.evaluate(
                """() => {
                  const trigger = document.querySelector('.shell-palette-trigger .shell-palette-label');
                  const results = Array.from(document.querySelectorAll('.shell-palette-item .shell-palette-label'))
                    .map((el) => {
                      const style = getComputedStyle(el);
                      const rect = el.getBoundingClientRect();
                      return { text: el.textContent.trim(), display: style.display, width: rect.width };
                    });
                  return {
                    trigger: trigger ? getComputedStyle(trigger).display : null,
                    results,
                  };
                }"""
            )
            assert state["trigger"] == "none", state
            assert len(state["results"]) >= 2, state
            for item in state["results"]:
                assert item["display"] != "none" and item["width"] > 0, item
            assert {"Home", "Posts"} <= {item["text"] for item in state["results"]}, state
        finally:
            bindery.set_viewport_size(original)

    def test_the_posts_index_opens_with_a_ledger_title(self, bindery):
        bindery.goto(f"{bindery.bindery_base}/posts")
        bindery.wait_for_selector(".listing-title", timeout=10_000)
        assert bindery.locator("h1.listing-title").inner_text().strip() == "Posts"
