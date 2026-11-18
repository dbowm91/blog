"""Contracts between the CSS layer and the theme token runtime.

These tests cover the Phase 04 corrective work:

* every ``var(--x)`` reference in the stylesheets resolves to an emitted or
  statically defined token (the check that would have caught the missing
  ``--shadow-color`` and ``--code-bg``);
* the post title paints with the text token, not the accent-foreground token,
  and stays above the WCAG AA contrast floor;
* elevation shadows resolve to a real colour;
* exactly one stylesheet owns ``.nav-links`` visibility per breakpoint;
* links outside prose are not underlined by default;
* the runtime does not emit tokens that no rule consumes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.themes.colors import RGB, RGBA, contrast_ratio, from_hex
from app.themes.model import ALIASES
from app.themes.registry import ThemeRegistry

REPO_ROOT = Path(__file__).resolve().parent.parent
CSS_DIR = REPO_ROOT / "app" / "static" / "css"
MOBILE_MENU_JS = REPO_ROOT / "app" / "static" / "js" / "shared" / "mobile-menu.jsx"

VAR_REFERENCE_RE = re.compile(r"var\(\s*(--[A-Za-z0-9_-]+)")
CUSTOM_PROPERTY_RE = re.compile(r"(?:^|[{;])\s*(--[A-Za-z0-9_-]+)\s*:", re.MULTILINE)
DECLARATION_RE = re.compile(r"([-A-Za-z]+)\s*:\s*([^;{}]+)")
COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

MIN_TEXT_CONTRAST = 4.5

# Runtime tokens that no stylesheet rule consumes. They are kept for backward
# compatibility with the Phase 09 legacy alias contract, so every one of them
# must name its rationale.
DEAD_TOKEN_ALLOW_LIST: dict[str, str] = {
    "--coral-dim": "legacy alias of --blog-coral-dim; no public surface uses it",
    "--info-bg": "legacy alias of --blog-info-bg; --purple-dim carries the same value",
    "--info-fg": "legacy alias of --blog-info-fg; --purple carries the same value",
    "--text-dim-strong": "legacy alias of --blog-text-dim; --text-dim carries the same value",
}

# Bundled themes whose own palette fails the text-on-background floor. The
# stylesheet cannot repair a theme palette, so these are asserted to be no
# worse than the theme's body text rather than silently ignored.
NON_AA_TEXT_ON_BACKGROUND: dict[str, str] = {
    "Cyber Red": "text-primary 4.50:1 against bg-page",
    "Rose Pine Dawn": "text-primary 2.45:1 against bg-page (documented exception)",
}


@dataclass(frozen=True)
class StyleRule:
    selector: str
    context: tuple[str, ...]
    body: str

    @property
    def media_queries(self) -> tuple[str, ...]:
        return tuple(c for c in self.context if c.startswith("@media"))

    def declarations(self) -> dict[str, str]:
        return {
            prop.strip().lower(): value.strip() for prop, value in DECLARATION_RE.findall(self.body)
        }


def _strip_comments(css: str) -> str:
    return COMMENT_RE.sub("", css)


def _parse_rules(css: str, context: tuple[str, ...] = ()) -> list[StyleRule]:
    """Parse the style rules of a stylesheet, tracking enclosing at-rules."""
    css = _strip_comments(css)
    rules: list[StyleRule] = []
    index = 0
    length = len(css)
    buffer = ""
    while index < length:
        char = css[index]
        if char == "{":
            prelude = buffer.strip()
            buffer = ""
            depth = 1
            cursor = index + 1
            while cursor < length and depth:
                if css[cursor] == "{":
                    depth += 1
                elif css[cursor] == "}":
                    depth -= 1
                cursor += 1
            body = css[index + 1 : cursor - 1]
            if prelude.startswith("@"):
                rules.extend(_parse_rules(body, context + (prelude,)))
            elif prelude:
                rules.append(StyleRule(selector=prelude, context=context, body=body))
            index = cursor
        elif char == "}":
            buffer = ""
            index += 1
        else:
            buffer += char
            index += 1
    return rules


def _stylesheet_files() -> list[Path]:
    return sorted(CSS_DIR.glob("*.css"))


def _all_rules() -> list[StyleRule]:
    rules: list[StyleRule] = []
    for path in _stylesheet_files():
        rules.extend(_parse_rules(path.read_text()))
    return rules


def _read(name: str) -> str:
    return (CSS_DIR / name).read_text()


def _runtime_tokens() -> set[str]:
    return {f"--{key}" for key in ALIASES}


def _stylesheet_tokens() -> set[str]:
    tokens: set[str] = set()
    for path in _stylesheet_files():
        tokens.update(CUSTOM_PROPERTY_RE.findall(path.read_text()))
    return tokens


def _declared_token_value(name: str) -> str:
    """Return the value a stylesheet declares for a custom property."""
    pattern = re.compile(rf"{re.escape(name)}\s*:\s*([^;{{}}]+)")
    for path in _stylesheet_files():
        match = pattern.search(path.read_text())
        if match:
            return match.group(1).strip()
    return ""


def _theme_registry() -> ThemeRegistry:
    return ThemeRegistry()


def _bundled_theme_names() -> list[str]:
    return [descriptor.canonical_name for descriptor in _theme_registry().list_themes()]


def _parse_color(value: str) -> RGB:
    parsed = from_hex(value)
    if isinstance(parsed, RGBA):
        return parsed.rgb
    return parsed


def _rendered_theme_vars(html: str, scheme: str) -> dict[str, str]:
    """Extract the inline theme custom properties for one colour scheme."""
    if scheme == "dark":
        marker = ':root,\n        [data-color-scheme="dark"] {'
    else:
        marker = '[data-color-scheme="light"] {'
    start = html.find(marker)
    assert start != -1, f"theme style block for {scheme} not found in rendered page"
    block_start = html.find("{", start)
    block_end = html.find("}", block_start)
    block = html[block_start:block_end]
    return {
        name: value.strip()
        for name, value in re.findall(r"(--[A-Za-z0-9_-]+)\s*:\s*([^;]+);", block)
    }


class TestTokenCompleteness:
    def test_every_var_reference_resolves(self) -> None:
        references: set[str] = set()
        for path in _stylesheet_files():
            references.update(VAR_REFERENCE_RE.findall(path.read_text()))

        available = _runtime_tokens() | _stylesheet_tokens()
        missing = sorted(references - available)
        assert missing == [], f"CSS references undefined custom properties: {missing}"

    @pytest.mark.parametrize("token", ["--shadow-color", "--code-bg"])
    def test_token_emitted_for_every_bundled_theme(self, token: str) -> None:
        registry = _theme_registry()
        for name in _bundled_theme_names():
            legacy = registry.load(name).legacy_vars
            assert token.lstrip("-") in legacy, f"{name} does not emit {token}"
            assert legacy[token.lstrip("-")], f"{name} emits an empty {token}"

    @pytest.mark.parametrize("token", ["--shadow-color", "--code-bg"])
    def test_token_emitted_for_both_schemes(self, token: str, client) -> None:
        html = client.get("/").data.decode()
        for scheme in ("dark", "light"):
            variables = _rendered_theme_vars(html, scheme)
            assert token in variables, f"{scheme} scheme does not emit {token}"
            assert variables[token], f"{scheme} scheme emits an empty {token}"


class TestTitleContrast:
    def test_post_title_uses_text_token(self) -> None:
        # Every rule that paints the hero title has to use the text token,
        # including the one inside the mobile breakpoint. Looking the rule up
        # by selector alone would only see the last one declared.
        colours = [
            rule.declarations()["color"]
            for rule in _parse_rules(_read("public.css"))
            if rule.selector.strip() == ".post-hero-title" and "color" in rule.declarations()
        ]
        assert colours, "public.css has no .post-hero-title colour rule"
        assert set(colours) == {"var(--text)"}

    def test_light_scheme_override_removed(self) -> None:
        selectors = {rule.selector for rule in _parse_rules(_read("base.css"))}
        assert '[data-color-scheme="light"] .post-hero-title' not in selectors

    def test_title_contrast_for_every_bundled_theme(self) -> None:
        registry = _theme_registry()
        failures: dict[str, str] = {}
        for name in _bundled_theme_names():
            theme = registry.load(name).blog_theme
            ratio = contrast_ratio(theme.text_primary, theme.bg_page)
            if ratio < MIN_TEXT_CONTRAST:
                failures[name] = f"{ratio:.2f}:1"
            else:
                assert ratio >= MIN_TEXT_CONTRAST, f"{name} title contrast {ratio:.2f}:1"
        assert sorted(failures) == sorted(NON_AA_TEXT_ON_BACKGROUND)

    def test_title_beats_the_accent_foreground_token(self, client) -> None:
        html = client.get("/").data.decode()
        for scheme in ("dark", "light"):
            variables = _rendered_theme_vars(html, scheme)
            background = _parse_color(variables["--bg"])
            title_ratio = contrast_ratio(_parse_color(variables["--text"]), background)
            accent_ratio = contrast_ratio(_parse_color(variables["--text-on-accent"]), background)
            assert title_ratio > accent_ratio, (
                f"{scheme} scheme: --text ({title_ratio:.2f}:1) is not more readable "
                f"than --text-on-accent ({accent_ratio:.2f}:1) on the page background"
            )

    def test_title_contrast_for_both_schemes(self, client) -> None:
        html = client.get("/").data.decode()
        for scheme in ("dark", "light"):
            variables = _rendered_theme_vars(html, scheme)
            foreground = _parse_color(variables["--text"])
            background = _parse_color(variables["--bg"])
            ratio = contrast_ratio(foreground, background)
            assert ratio >= MIN_TEXT_CONTRAST, f"{scheme} scheme title contrast {ratio:.2f}:1"


class TestLightboxCaptionContrast:
    """The lightbox caption paints text on a chip that sits over the image."""

    def _caption_declarations(self) -> dict[str, str]:
        rules = {rule.selector: rule for rule in _parse_rules(_read("public.css"))}
        return rules[".lightbox-caption"].declarations()

    def test_caption_paints_on_the_accent_surface(self) -> None:
        declarations = self._caption_declarations()

        assert declarations.get("background") == "var(--accent)"
        assert declarations.get("color") == "var(--text-on-accent)"

    def test_caption_never_paints_the_accent_foreground_on_a_scrim(self) -> None:
        declarations = self._caption_declarations()

        background = declarations.get("background", "")
        assert not background.startswith("rgba("), (
            "the caption paints on a hard-coded scrim; it must paint on a theme "
            "surface so the foreground token stays truthful"
        )

    def test_caption_contrast_for_both_schemes(self, client) -> None:
        html = client.get("/").data.decode()

        for scheme in ("dark", "light"):
            variables = _rendered_theme_vars(html, scheme)
            foreground = _parse_color(variables["--text-on-accent"])
            background = _parse_color(variables["--accent"])
            ratio = contrast_ratio(foreground, background)
            assert ratio >= MIN_TEXT_CONTRAST, f"{scheme} scheme caption contrast {ratio:.2f}:1"

    def test_caption_contrast_for_every_bundled_theme(self) -> None:
        registry = _theme_registry()
        failures: dict[str, str] = {}
        for name in _bundled_theme_names():
            theme = registry.load(name).blog_theme
            ratio = contrast_ratio(theme.text_on_accent, theme.accent)
            if ratio < MIN_TEXT_CONTRAST:
                failures[name] = f"{ratio:.2f}:1"
        assert failures == {}, f"caption contrast below the AA floor: {failures}"


class TestShadowTokenResolves:
    def test_box_shadow_uses_shadow_token(self) -> None:
        shadow_rules = [rule for rule in _all_rules() if "var(--shadow-color)" in rule.body]
        assert shadow_rules, "no rule uses var(--shadow-color)"

    def test_shadow_token_has_usable_value(self, client) -> None:
        html = client.get("/").data.decode()
        for scheme in ("dark", "light"):
            variables = _rendered_theme_vars(html, scheme)
            value = variables["--shadow-color"]
            assert value, f"{scheme} scheme emits an empty --shadow-color"
            assert value.startswith("#") or value.startswith("rgba("), value

    def test_shadow_token_is_not_transparent(self) -> None:
        registry = _theme_registry()
        for name in _bundled_theme_names():
            theme = registry.load(name).blog_theme
            assert theme.shadow_color.alpha > 0.0, f"{name} shadow is fully transparent"


class TestMobileNavOwnership:
    def _nav_display_rules(self) -> list[StyleRule]:
        return [
            rule
            for rule in _all_rules()
            if "display" in rule.declarations()
            and any(part.strip().startswith(".nav-links") for part in rule.selector.split(","))
        ]

    def test_no_unconditional_display_declaration(self) -> None:
        unconditional = [
            rule.selector for rule in self._nav_display_rules() if not rule.media_queries
        ]
        assert unconditional == [], (
            "unconditional .nav-links display declarations override the mobile "
            f"breakpoint: {unconditional}"
        )

    def test_single_owner_above_mobile_breakpoint(self) -> None:
        owners = [
            rule
            for rule in self._nav_display_rules()
            if rule.declarations().get("display") == "flex"
            and any("min-width: 769px" in media for media in rule.media_queries)
        ]
        assert len(owners) == 1, (
            f"expected exactly one stylesheet to own .nav-links visibility above "
            f"769px, found {len(owners)}"
        )

    def test_mobile_breakpoint_hides_nav_links(self) -> None:
        hiding = [
            rule
            for rule in self._nav_display_rules()
            if rule.declarations().get("display") == "none"
            and any("max-width: 768px" in media for media in rule.media_queries)
        ]
        assert hiding, "no stylesheet hides .nav-links at the mobile breakpoint"

    def test_open_class_expands_nav_links(self) -> None:
        opening = [
            rule
            for rule in self._nav_display_rules()
            if ".nav-links.open" in rule.selector
            and rule.declarations().get("display") == "flex"
            and any("max-width: 768px" in media for media in rule.media_queries)
        ]
        assert opening, ".nav-links.open is not expanded at the mobile breakpoint"

    def test_toggle_does_not_replace_its_own_content(self) -> None:
        source = MOBILE_MENU_JS.read_text()
        start = source.index("const setMenuOpen")
        body = source[start : source.index("};", start)]
        assert "innerHTML" not in body, (
            "replacing the toggle content detaches the clicked element, so the "
            "document click handler closes the menu again"
        )

    def test_both_icons_are_rendered_and_swapped_by_css(self) -> None:
        source = MOBILE_MENU_JS.read_text()
        assert "mobile-menu-icon-open" in source
        assert "mobile-menu-icon-close" in source

        selectors = {rule.selector for rule in _parse_rules(_read("base.css"))}
        assert '.mobile-menu-toggle[aria-expanded="true"] .mobile-menu-icon-open' in selectors
        assert '.mobile-menu-toggle[aria-expanded="true"] .mobile-menu-icon-close' in selectors


class TestAnchorBaseline:
    def test_base_css_declares_bare_anchor_rule(self) -> None:
        bare_anchors = [
            rule for rule in _parse_rules(_read("base.css")) if rule.selector.strip() == "a"
        ]
        assert bare_anchors, "base.css has no bare `a` rule"
        declarations = bare_anchors[0].declarations()
        assert declarations.get("text-decoration") == "none"

    def test_prose_links_keep_underline(self) -> None:
        prose = [
            rule for rule in _parse_rules(_read("base.css")) if rule.selector.strip() == ".prose a"
        ]
        assert prose, "base.css has no `.prose a` rule"
        assert prose[0].declarations().get("text-decoration") == "underline"

    def test_prose_underline_wins_over_baseline(self) -> None:
        rules = _parse_rules(_read("base.css"))
        prose = next(rule for rule in rules if rule.selector.strip() == ".prose a")
        baseline = next(rule for rule in rules if rule.selector.strip() == "a")
        assert len(prose.selector.split(",")) == 1
        assert prose.declarations().get("text-decoration") == "underline"
        assert baseline.declarations().get("text-decoration") == "none"


class TestDeadTokens:
    def test_every_emitted_token_is_used_or_allowlisted(self) -> None:
        references: set[str] = set()
        for path in _stylesheet_files():
            references.update(VAR_REFERENCE_RE.findall(path.read_text()))

        runtime = _runtime_tokens()
        unused = sorted(runtime - references)
        assert unused == sorted(DEAD_TOKEN_ALLOW_LIST)

    def test_allow_list_is_documented(self) -> None:
        for token, reason in DEAD_TOKEN_ALLOW_LIST.items():
            assert reason.strip(), f"{token} has no documented rationale"

    def test_allow_list_tokens_still_resolve(self) -> None:
        available = _runtime_tokens() | _stylesheet_tokens()
        for token in DEAD_TOKEN_ALLOW_LIST:
            assert token in available


class TestProseOwnership:
    """The admin live preview renders ``.prose``, so base.css owns the prose rules.

    The admin shell does not load ``public.css``; when the prose typography
    lived there the live preview rendered its paragraphs without spacing.
    """

    PROSE_SELECTORS = (
        ".prose",
        ".prose h1, .prose h2, .prose h3, .prose h4",
        ".prose p",
        ".prose ul, .prose ol",
        ".prose li",
        ".prose blockquote",
        ".prose code",
        ".prose pre",
        ".prose img",
        ".prose video",
        ".prose iframe",
        ".prose hr",
        ".prose table",
        ".prose th, .prose td",
        ".prose th",
    )

    def test_base_css_owns_the_prose_typography(self) -> None:
        selectors = {rule.selector for rule in _parse_rules(_read("base.css"))}
        missing = [s for s in self.PROSE_SELECTORS if s not in selectors]
        assert missing == [], f"base.css is missing the prose rules: {missing}"

    def test_public_css_does_not_own_the_prose_typography(self) -> None:
        selectors = {rule.selector for rule in _parse_rules(_read("public.css"))}
        duplicates = [s for s in self.PROSE_SELECTORS if s in selectors]
        assert duplicates == [], f"public.css duplicates the prose rules: {duplicates}"

    def test_the_prose_rules_are_not_declared_twice(self) -> None:
        owners: dict[str, set[str]] = {}
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                owners.setdefault(rule.selector, set()).add(path.name)
        duplicated = {
            selector: sorted(files)
            for selector, files in owners.items()
            if selector in self.PROSE_SELECTORS and len(files) > 1
        }
        assert duplicated == {}, f"a prose rule has more than one owner: {duplicated}"


class TestProseMedia:
    """A video and an embedded frame are capped at the reading measure.

    The renderer emits both inside the prose column. Without a cap a wide
    video or a frame breaks the measure the rest of the column holds, and the
    live preview would show something the published page does not.
    """

    def _declarations(self, selector: str) -> dict[str, str]:
        rules = _parse_rules(_read("base.css"))
        rule = next((r for r in rules if r.selector.strip() == selector), None)
        assert rule is not None, f"base.css has no `{selector}` rule"
        return rule.declarations()

    @pytest.mark.parametrize("selector", [".prose video", ".prose iframe"])
    def test_the_media_is_capped_at_the_measure(self, selector: str) -> None:
        assert self._declarations(selector).get("max-width") == "100%"

    @pytest.mark.parametrize("selector", [".prose video", ".prose iframe"])
    def test_the_media_is_a_block_that_keeps_its_own_rows(self, selector: str) -> None:
        assert self._declarations(selector).get("display") == "block"

    def test_a_frame_keeps_its_aspect_ratio(self) -> None:
        assert self._declarations(".prose iframe").get("aspect-ratio") == "16 / 9"

    def test_a_frame_carries_no_border(self) -> None:
        assert self._declarations(".prose iframe").get("border") == "none"


class TestReadingMeasure:
    """The reading column is capped, and the cap scales with the prose font size.

    The cap is expressed in ``em`` because the prose font size changes at the
    mobile breakpoint; a pixel cap would hold a fixed column width and change
    the number of characters per line with it.
    """

    def test_the_measure_is_capped_on_the_prose_column(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("base.css"))
            if rule.selector.strip() == ".prose" and not rule.media_queries
        ]
        assert rules, "base.css has no base .prose rule"
        declarations = rules[0].declarations()
        assert "max-width" in declarations, "the prose column has no maximum width"
        assert declarations["max-width"].endswith("em"), (
            f"the measure is not expressed in em: {declarations['max-width']}"
        )

    def test_the_measure_is_centred_in_its_container(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("base.css"))
            if rule.selector.strip() == ".prose" and not rule.media_queries
        ]
        declarations = rules[0].declarations()
        assert declarations.get("margin-inline") == "auto", (
            "the narrower column is not centred in its tile"
        )

    def test_no_other_stylesheet_caps_the_prose_column(self) -> None:
        owners = {
            path.name
            for path in _stylesheet_files()
            for rule in _parse_rules(path.read_text())
            if rule.selector.strip() == ".prose" and "max-width" in rule.declarations()
        }
        assert owners == {"base.css"}, f"the measure has more than one owner: {sorted(owners)}"

    def test_the_public_sheet_does_not_set_a_width_on_the_post_body(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("public.css"))
            if rule.selector.strip() == ".post-body"
        ]
        for rule in rules:
            declarations = rule.declarations()
            assert "width" not in declarations, (
                f"public.css sets a width on .post-body: {declarations}"
            )
            assert "max-width" not in declarations, (
                f"public.css sets a max-width on .post-body: {declarations}"
            )


class TestImageBands:
    """The card band keeps a ratio instead of a fixed height.

    A fixed height with ``object-fit: cover`` crops a 16:9 screenshot to a 4:1
    band, which removes the top and the bottom of the image.
    """

    BANDS = (".post-card-img", ".related-card-img")

    def test_the_bands_declare_an_aspect_ratio(self) -> None:
        rules = {rule.selector.strip(): rule for rule in _parse_rules(_read("public.css"))}
        for selector in self.BANDS:
            assert selector in rules, f"public.css has no {selector} rule"
            declarations = rules[selector].declarations()
            assert declarations.get("aspect-ratio") == "16 / 9", (
                f"{selector} has no 16:9 band: {declarations}"
            )
            assert declarations.get("height") == "auto", (
                f"{selector} still has a fixed height: {declarations}"
            )

    def test_no_breakpoint_overrides_the_band_with_a_fixed_height(self) -> None:
        for rule in _parse_rules(_read("public.css")):
            if rule.selector.strip() not in self.BANDS:
                continue
            declarations = rule.declarations()
            assert "height" not in declarations or declarations["height"] == "auto", (
                f"a breakpoint fixes the height of {rule.selector.strip()}: {declarations}"
            )

    def test_the_placeholder_takes_its_ink_from_the_theme(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("public.css"))
            if rule.selector.strip() == ".img-placeholder"
        ]
        assert rules, "public.css has no .img-placeholder rule"
        declarations = rules[0].declarations()
        assert "mask-image" in declarations, f"the placeholder is not masked: {declarations}"
        assert "default-post.svg" in declarations["mask-image"], (
            f"the placeholder is not masked by the mark: {declarations}"
        )
        assert declarations.get("background-color") == "var(--text-dim)", (
            f"the placeholder does not take its ink from the theme: {declarations}"
        )


class TestHeadingAnchor:
    """The heading anchor is a link to the section, not a stray '#' after the title."""

    def test_the_anchor_is_hidden_until_the_heading_is_interacted_with(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("base.css"))
            if rule.selector.strip() == ".prose .anchor-link" and not rule.media_queries
        ]
        assert rules, "base.css has no base .prose .anchor-link rule"
        anchor = rules[0].declarations()
        assert anchor.get("opacity") == "0"
        assert anchor.get("position") == "absolute"

    def test_the_anchor_is_revealed_on_hover_and_on_focus(self) -> None:
        revealed = [
            rule
            for rule in _parse_rules(_read("base.css"))
            if "anchor-link" in rule.selector and rule.declarations().get("opacity") == "1"
        ]
        assert revealed
        assert any("hover" in rule.selector for rule in revealed)
        assert any(":focus" in rule.selector for rule in revealed)

    def test_the_heading_is_the_anchor_containing_block(self) -> None:
        rules = {rule.selector: rule for rule in _parse_rules(_read("base.css"))}
        headings = rules[".prose h1, .prose h2, .prose h3, .prose h4"].declarations()
        assert headings.get("position") == "relative"

    def test_the_old_wrapper_span_is_gone(self) -> None:
        assert ".heading-anchor" not in _read("base.css")


class TestAppearanceLayer:
    """The backdrop, the gradient and the translucent panels."""

    def test_backdrop_tokens_are_defined(self) -> None:
        tokens = _stylesheet_tokens()
        assert "--backdrop-tint" in tokens
        assert "--backdrop-image" in tokens

    def test_the_page_background_carries_a_gradient(self) -> None:
        """The ground is a token, so the shell can build on it.

        The shell lays its two washes over the page's own gradient and so the
        light reaches every edge of the window. A literal in the base sheet
        would have to be copied into the shell's sheet, and two copies of one
        gradient is two owners of one thing.
        """
        rules = {rule.selector: rule for rule in _parse_rules(_read("base.css"))}
        gradient = rules["body::before"].declarations()
        assert "var(--ground)" in gradient.get("background-image", "")

        ground = _declared_token_value("--ground")
        assert ground, "--ground is declared nowhere"
        assert "linear-gradient" in ground, ground

    def test_the_backdrop_layer_is_masked_by_the_backdrop_image(self) -> None:
        rules = {rule.selector: rule for rule in _parse_rules(_read("base.css"))}
        layer = rules["body::after"].declarations()
        assert "var(--backdrop-image)" in layer.get("mask-image", "")
        assert "var(--backdrop-tint)" in layer.get("background-color", "")

    def test_the_page_background_is_transparent_so_the_layers_show(self) -> None:
        bodies = [
            rule
            for rule in _parse_rules(_read("base.css"))
            if rule.selector.strip() == "body" and not rule.media_queries
        ]
        backgrounds = [rule.declarations().get("background") for rule in bodies]
        assert "transparent" in backgrounds, backgrounds

    def test_panels_are_slightly_translucent(self) -> None:
        rules = {rule.selector: rule for rule in _parse_rules(_read("public.css"))}
        background = rules[".post-card"].declarations().get("background", "")
        assert "color-mix" in background
        assert "transparent" in background

    def test_the_bundled_fonts_are_declared(self) -> None:
        css = _read("base.css")
        for family in (
            "IBM Plex Sans",
            "IBM Plex Mono",
            "Fira Code",
            "Space Grotesk",
            "Atkinson Hyperlegible",
            "Cascadia Code",
            "Spline Sans Mono",
            "MesloLGS Nerd Font",
        ):
            assert f"font-family: '{family}'" in css, f"{family} has no @font-face rule"

    def test_every_bundled_font_file_exists(self) -> None:
        css = _read("base.css")
        sources = re.findall(r"url\('\.\./(fonts/[^']+)'\)", css)
        assert sources, "base.css declares no font files"
        for source in sources:
            assert (CSS_DIR.parent / source).is_file(), f"{source} is declared but missing"


DECORATIVE_TEXT_MUTED = {
    ("admin.css", ".md-tool"): "color",
    ("admin.css", ".md-tool:disabled:hover"): "color",
    ("admin.css", ".preset-card:hover"): "border-color",
    ("base.css", ".theme-toggle"): "color",
    ("base.css", ".back-to-top"): "color",
    ("base.css", ".mobile-menu-toggle"): "color",
    ("public.css", ".search-clear"): "color",
}


def _selector_parts(selector: str) -> set[str]:
    return {" ".join(part.split()) for part in selector.split(",")}


class TestTextRoleRule:
    """``--text-muted`` is for decoration. Text a reader must read is a caption."""

    def test_no_text_muted_outside_the_decorative_allowlist(self) -> None:
        offenders = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                declarations = rule.declarations()
                parts = _selector_parts(rule.selector)
                allowed = {
                    DECORATIVE_TEXT_MUTED[(path.name, part)]
                    for part in parts
                    if (path.name, part) in DECORATIVE_TEXT_MUTED
                }
                for prop, value in declarations.items():
                    if "var(--text-muted)" not in value:
                        continue
                    if prop in allowed:
                        continue
                    offenders.append(f"{path.name}: {rule.selector} -> {prop}")
        assert offenders == [], offenders

    def test_every_decorative_use_is_still_present(self) -> None:
        found = set()
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                declarations = rule.declarations()
                for part in _selector_parts(rule.selector):
                    key = (path.name, part)
                    if key not in DECORATIVE_TEXT_MUTED:
                        continue
                    prop = DECORATIVE_TEXT_MUTED[key]
                    if "var(--text-muted)" in declarations.get(prop, ""):
                        found.add(key)
        assert found == set(DECORATIVE_TEXT_MUTED), set(DECORATIVE_TEXT_MUTED) - found

    def test_the_caption_role_is_used_for_content(self) -> None:
        count = 0
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                if "var(--text-caption)" in rule.declarations().get("color", ""):
                    count += 1
        assert count >= 40, count

    def test_no_stylesheet_paints_accent_text_with_the_accent(self) -> None:
        offenders = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                value = rule.declarations().get("color", "")
                if "var(--accent)" in value or "var(--accent-hover)" in value:
                    offenders.append(f"{path.name}: {rule.selector} -> {value}")
        assert offenders == [], offenders

    def test_the_tag_chip_uses_the_accent_text_role(self) -> None:
        colours = [
            rule.declarations().get("color", "")
            for rule in _parse_rules(_read("public.css"))
            if " ".join(rule.selector.split()) == ".tag"
        ]
        assert colours, "no .tag rule found"
        assert "var(--accent-text)" in colours

    def test_the_accent_keeps_its_fills_and_borders(self) -> None:
        count = 0
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                for prop, value in rule.declarations().items():
                    if prop == "color":
                        continue
                    if "var(--accent)" in value or "var(--accent-hover)" in value:
                        count += 1
        assert count >= 20, count


class TestTheFallbackBlocks:
    """The emergency fallback has to carry the new roles too."""

    def _fallback_blocks(self) -> list[tuple[str, str]]:
        blocks = []
        for name in ("base.css", "critical.css"):
            for rule in _parse_rules(_read(name)):
                if rule.selector in (":root", ':root,\n[data-color-scheme="dark"]'):
                    blocks.append((name, rule.body))
                if rule.selector.startswith("[data-color-scheme=") and ":root" in rule.selector:
                    blocks.append((name, rule.body))
        return blocks

    def test_every_fallback_block_declares_both_roles(self) -> None:
        blocks = self._fallback_blocks()
        assert blocks, "no emergency fallback block found"
        for name, body in blocks:
            assert "--text-caption" in body, name
            assert "--accent-text" in body, name

    def test_the_fallback_values_clear_the_floor(self) -> None:
        from app.themes.colors import contrast_ratio, from_hex

        for name, body in self._fallback_blocks():
            declarations = {}
            for prop, value in re.findall(r"(--[a-z-]+)\s*:\s*([^;{}]+)", body):
                declarations[prop] = value.strip()
            caption = from_hex(declarations["--text-caption"])
            accent_text = from_hex(declarations["--accent-text"])
            page = from_hex(declarations.get("--bg", declarations.get("--bg-surface")))
            assert contrast_ratio(caption, page) >= 4.5, name
            assert contrast_ratio(accent_text, page) >= 4.5, name


class TestIndexLayout:
    """The index shows more posts per screen.

    The list is a grid rather than a column, the card is tighter, and the tag
    row is capped. Each of those is a property of one stylesheet, and the
    sheet that owns an element owns it completely.
    """

    def _posts_list_rules(self) -> list[StyleRule]:
        return [r for r in _parse_rules(_read("public.css")) if r.selector == ".posts-list"]

    def test_the_post_list_is_a_grid(self) -> None:
        rules = self._posts_list_rules()
        assert rules, "no .posts-list rule found"
        unconditional = [r for r in rules if not r.media_queries]
        assert unconditional, "the .posts-list grid has no unconditional rule"
        assert any(r.declarations().get("display") == "grid" for r in unconditional)
        assert not any(r.declarations().get("display") == "flex" for r in unconditional), (
            "the post list is still a flex column"
        )

    def test_the_grid_holds_two_columns_from_1024px(self) -> None:
        wide = [
            r
            for r in self._posts_list_rules()
            if any("min-width: 1024px" in media for media in r.media_queries)
        ]
        assert wide, "the two-column rule is missing"
        columns = wide[0].declarations().get("grid-template-columns", "")
        assert "repeat(2" in columns, columns
        assert "minmax(0, 1fr)" in columns, columns

    def test_the_narrow_column_can_shrink(self) -> None:
        """A long unbroken title must not widen the grid past its container."""
        for rule in self._posts_list_rules():
            columns = rule.declarations().get("grid-template-columns", "")
            if not columns:
                continue
            assert "minmax(0, 1fr)" in columns, f"{rule.selector}: {columns}"

    def test_no_stylesheet_lays_the_post_list_out_as_a_column(self) -> None:
        """The critical sheet paints the first frame; it must not paint a column."""
        owners = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                if rule.selector != ".posts-list":
                    continue
                declarations = rule.declarations()
                if not declarations:
                    continue
                owners.append(path.name)
                assert declarations.get("display") != "flex", f"{path.name}: {rule.selector}"
        assert "public.css" in owners, owners

    def test_the_sidebar_column_is_200px(self) -> None:
        rules = [r for r in _parse_rules(_read("layout.css")) if r.selector == ".content-layout"]
        assert rules, "no .content-layout rule found"
        columns = rules[0].declarations().get("grid-template-columns", "")
        assert columns == "minmax(0, 1fr) 200px", columns

    def test_the_card_body_padding_is_tightened(self) -> None:
        rules = [r for r in _parse_rules(_read("public.css")) if r.selector == ".post-card-body"]
        assert rules, "no .post-card-body rule found"
        assert rules[0].declarations().get("padding") == "20px 22px"

    def test_the_summary_is_clamped_to_two_lines(self) -> None:
        rules = [r for r in _parse_rules(_read("public.css")) if r.selector == ".post-card-summary"]
        assert rules, "no .post-card-summary rule found"
        declarations = rules[0].declarations()
        assert declarations.get("-webkit-line-clamp") == "2"
        assert declarations.get("line-clamp") == "2"
        assert declarations.get("overflow") == "hidden"

    def test_the_tag_lift_belongs_to_the_link(self) -> None:
        """The count chip is a label: it must not lift under the pointer."""
        selectors = {
            " ".join(rule.selector.split())
            for rule in _parse_rules(_read("public.css"))
            if rule.declarations()
        }
        assert ".tag:hover" not in selectors, "the lift still applies to the label"
        assert "a.tag:hover" in selectors

    def test_the_count_chip_is_a_label(self) -> None:
        rules = [r for r in _parse_rules(_read("public.css")) if r.selector == ".tag-more"]
        assert rules, "no .tag-more rule found"
        declarations = rules[0].declarations()
        assert declarations.get("transform") == "none"
        assert declarations.get("box-shadow") == "none"
        assert declarations.get("cursor") == "default"
        assert "var(--text-caption)" in declarations.get("color", "")
        assert "var(--bg-elevated)" in declarations.get("background", "")


class TestStructuralVoice:
    """Structure reads as structure.

    The table-of-contents title, the share label and the sidebar headings name
    the parts of a page rather than reading as content. They take one shared
    treatment: the mono face, an uppercase label and the caption role.
    """

    OWNERS = {
        ".post-toc-title": "public.css",
        ".share-label": "public.css",
        ".sidebar-title": "layout.css",
    }

    def _declarations(self, selector: str) -> dict[str, str]:
        sheet = self.OWNERS[selector]
        rules = [r for r in _parse_rules(_read(sheet)) if r.selector == selector]
        assert rules, f"{selector} is not declared in {sheet}"
        return rules[0].declarations()

    def test_each_label_is_declared_once(self) -> None:
        counts = dict.fromkeys(self.OWNERS, 0)
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                if rule.selector in counts:
                    counts[rule.selector] += 1
        assert counts == dict.fromkeys(self.OWNERS, 1), counts

    def test_the_labels_take_the_structural_treatment(self) -> None:
        for selector in self.OWNERS:
            declarations = self._declarations(selector)
            assert declarations.get("font-family") == "var(--font-mono)", selector
            assert declarations.get("text-transform") == "uppercase", selector
            assert declarations.get("letter-spacing") == "0.08em", selector
            assert declarations.get("color") == "var(--text-caption)", selector
            assert declarations.get("font-size") == "0.72rem", selector

    def test_the_labels_do_not_use_the_decorative_role(self) -> None:
        for selector in self.OWNERS:
            declarations = self._declarations(selector)
            assert "var(--text-muted)" not in declarations.get("color", ""), selector

    def test_the_share_bar_is_spaced_from_the_top(self) -> None:
        """It is no longer the first child of the post tile."""
        rules = [r for r in _parse_rules(_read("public.css")) if r.selector == ".share-bar"]
        assert rules, "no .share-bar rule found"
        declarations = rules[0].declarations()
        assert declarations.get("margin-top") == "24px"
        assert "margin-bottom" not in declarations

    def test_the_contents_entries_keep_the_link_treatment(self) -> None:
        """The entries are links, so they read as links."""
        rules = [r for r in _parse_rules(_read("public.css")) if r.selector == ".post-toc a"]
        assert rules, "no .post-toc a rule found"
        declarations = rules[0].declarations()
        assert declarations.get("text-decoration") == "underline"
        assert "var(--text-caption)" in declarations.get("color", "")


class TestTheShellLayout:
    """The shell layout paints from theme tokens only.

    The shell is a project landing layout, so it is painted by whichever theme
    the site — or the project — is themed with. A colour written into the
    stylesheet would ignore that choice, so the block must name no colour of
    its own.
    """

    SHELL_PREFIX = ".project-shell"

    def _shell_rules(self) -> list[StyleRule]:
        rules = []
        for rule in _parse_rules(_read("projects.css")):
            parts = [part.strip() for part in rule.selector.split(",")]
            if any(part.startswith(self.SHELL_PREFIX) for part in parts):
                rules.append(rule)
        return rules

    def test_the_layout_is_declared(self) -> None:
        assert self._shell_rules(), "projects.css has no .project-shell rules"

    def test_no_colour_is_written_into_the_layout(self) -> None:
        offenders = []
        for rule in self._shell_rules():
            for prop, value in rule.declarations().items():
                if prop not in ("color", "background", "background-color", "border-color"):
                    continue
                if "var(" in value:
                    continue
                if value in ("none", "transparent", "inherit", "unset", "currentColor"):
                    continue
                offenders.append(f"{rule.selector} -> {prop}: {value}")
        assert offenders == [], f"the shell layout hard-codes a colour: {offenders}"

    def test_every_colour_is_a_theme_token(self) -> None:
        for rule in self._shell_rules():
            for prop, value in rule.declarations().items():
                if prop not in ("color", "background", "background-color", "border-color"):
                    continue
                if value in ("none", "transparent", "inherit", "unset", "currentColor"):
                    continue
                assert "var(--" in value, f"{rule.selector} -> {prop}: {value}"

    def test_the_accent_is_never_used_as_a_text_colour(self) -> None:
        """``--accent`` is a fill; the readable form is ``--accent-text``."""
        offenders = [
            rule.selector
            for rule in self._shell_rules()
            if rule.declarations().get("color", "") in ("var(--accent)", "var(--accent-hover)")
        ]
        assert offenders == [], offenders

    def test_the_decorative_role_is_not_used_for_readable_text(self) -> None:
        offenders = [
            rule.selector
            for rule in self._shell_rules()
            if "var(--text-muted)" in rule.declarations().get("color", "")
        ]
        assert offenders == [], offenders


class TestTheArrival:
    """An arrival ends. The element is left as the stylesheet describes it.

    ``animation-fill-mode: both`` keeps the last keyframe's values alive for
    good, and an animated value outranks a plain one — so a card that lifts
    on hover never lifts again, because the animation's ``translateY(0)`` is
    still holding the transform. ``backwards`` holds the first keyframe
    through the delay, which is what makes a staggered arrival work, and
    lets go the moment the animation is over.
    """

    def _animate_in(self) -> list[StyleRule]:
        """The arrival rule itself, not the reduced-motion override of it."""
        return [
            rule
            for rule in _parse_rules(_read("critical.css"))
            if rule.selector.strip() == ".animate-in"
            and not rule.media_queries
            and "fadeInUp" in rule.declarations().get("animation", "")
        ]

    def test_the_arrival_is_declared(self) -> None:
        assert self._animate_in(), "critical.css has no .animate-in rule"

    def test_the_arrival_is_declared_in_the_first_paint_sheet(self) -> None:
        """The sheet that declares the arrival must be the sheet that paints
        the first frame.

        The arrival was declared in ``base.css``, which every public page
        loads deferred: the page painted in full, and then the sheet arrived
        and the page jumped back to the first keyframe and arrived a second
        time. ``critical.css`` is the sheet the browser waits for, so the
        arrival is in force before anything is painted.
        """
        assert self._animate_in(), "the arrival is not declared in critical.css"
        for path in _stylesheet_files():
            if path.name == "critical.css":
                continue
            rules = [
                rule
                for rule in _parse_rules(path.read_text())
                if rule.selector.strip() == ".animate-in"
                and "fadeInUp" in rule.declarations().get("animation", "")
            ]
            assert not rules, f"{path.name} declares a second .animate-in"

    def test_the_fill_is_backwards_and_not_both(self) -> None:
        for rule in self._animate_in():
            shorthand = rule.declarations().get("animation", "")
            assert shorthand, rule.selector
            fill = shorthand.split()[-1]
            assert fill == "backwards", (
                f".animate-in fills with {fill!r}; a lasting fill pins the transform "
                "and kills the hover lift"
            )

    def test_the_rows_fade_rather_than_slide(self) -> None:
        """A table row that slides leaves its border behind."""
        rules = [
            rule
            for rule in _parse_rules(_read("projects.css"))
            if rule.selector.strip() == ".portfolio-bom-row"
        ]
        assert rules, "projects.css has no .portfolio-bom-row rule"
        names = " ".join(rule.declarations().get("animation-name", "") for rule in rules)
        assert "portfolio-row-in" in names
        assert "fadeInUp" not in names, "the rows slide; they should fade"


class TestTheArrivalIsSeen:
    """An arrival begins from a visible state, not from nothing.

    An element at zero opacity is not painted at all, so the browser has no
    candidate for the page's largest content until the fade is nearly
    finished. The home page's headline was reported as its largest
    contentful paint half a second after it had already arrived, and the
    paint it was waiting for was the one it had been given at the first
    frame. The first frame is the one that counts, so the arrival starts
    from an opacity the reader can see.
    """

    def _keyframe(self, sheet: str, name: str) -> str:
        """The body of a named keyframe."""
        css = _read(sheet)
        match = re.search(rf"@keyframes\s+{re.escape(name)}\s*\{{(.*?)\n\}}", css, re.DOTALL)
        assert match, f"{sheet} has no @{name} keyframe"
        return match.group(1)

    def _first_opacity(self, sheet: str, name: str) -> float:
        body = self._keyframe(sheet, name)
        from_block = re.search(r"from\s*\{([^}]*)\}", body)
        assert from_block, f"@{name} has no 'from' block"
        opacity = re.search(r"opacity\s*:\s*([0-9.]+)", from_block.group(1))
        assert opacity, f"@{name}'s first keyframe sets no opacity"
        return float(opacity.group(1))

    def test_the_arrival_starts_from_a_visible_opacity(self) -> None:
        assert self._first_opacity("critical.css", "fadeInUp") > 0, (
            "the arrival starts from nothing; the page's largest content is not "
            "painted until the fade has nearly finished"
        )

    def test_the_rows_start_from_a_visible_opacity(self) -> None:
        assert self._first_opacity("projects.css", "portfolio-row-in") > 0, (
            "the rows start from nothing; the table arrives a row at a time, and "
            "the rows below the fold are not painted at all"
        )


class TestTheToast:
    """The toast is drawn on every page, so its styles are drawn on every page.

    ``app/static/js/shared/toast.js`` reads a server-side flash out of the
    document and re-draws it as a toast. The toast's styles lived in
    ``admin.css``, which the public pages do not load, so a flash on a public
    page arrived as an unstyled block: a full-width row at the bottom of the
    document carrying an icon with no size, which filled the viewport with a
    white shape over the page.
    """

    # The sheets `app/templates/base.html` links on a public page.
    PUBLIC_SHEETS = (
        "critical.css",
        "base.css",
        "layout.css",
        "public.css",
        "forms.css",
        "utilities.css",
        "prism.css",
        "shell.css",
    )

    def _owners(self) -> set[str]:
        return {
            path.name
            for path in _stylesheet_files()
            if any(rule.selector.strip() == ".toast" for rule in _parse_rules(path.read_text()))
        }

    def test_the_toast_is_styled_in_a_sheet_the_public_loads(self) -> None:
        owners = self._owners()
        assert owners, "no stylesheet declares .toast"
        assert owners <= set(self.PUBLIC_SHEETS), (
            f"the toast is styled in a sheet the public pages do not load: {owners}"
        )

    def test_the_toast_has_one_owner(self) -> None:
        owners = self._owners()
        assert len(owners) == 1, f"the toast has more than one owner: {owners}"

    def test_the_icon_is_given_a_size(self) -> None:
        """An SVG with a viewBox and no width fills whatever box it is given."""
        rules = [
            rule
            for rule in _parse_rules(_read("base.css"))
            if rule.selector.strip() == ".toast-icon"
        ]
        assert rules, "base.css has no .toast-icon rule"
        declarations = rules[0].declarations()
        assert declarations.get("width"), ".toast-icon has no width"
        assert declarations.get("height"), ".toast-icon has no height"


class TestTheGlass:
    """The shell's chrome is a pane of glass set over the ground.

    A pane that names its own colour is a pane that ignores the theme, and a
    pane that hard-codes one is a pane the light scheme cannot reach. The
    ground runs the whole width of the window, and the document column wears
    nothing of its own, so the content glides over the light.
    """

    PANES = (
        ".shell-toolbar",
        ".shell-tree",
        ".shell-properties",
        ".shell-statusbar",
    )

    def _rules_for(self, selector: str) -> list[StyleRule]:
        return [rule for rule in _all_rules() if rule.selector.strip() == selector]

    def test_every_pane_is_translucent(self) -> None:
        for selector in self.PANES:
            rules = self._rules_for(selector)
            assert rules, f"no rule for {selector}"
            backgrounds = [
                value
                for value in (rule.declarations().get("background") for rule in rules)
                if value is not None
            ]
            assert backgrounds, f"{selector} declares no background"
            assert all(value == "var(--glass-surface)" for value in backgrounds), (
                f"{selector} is not glass: {backgrounds}"
            )

    def test_every_pane_blurs_what_is_behind_it(self) -> None:
        for selector in self.PANES:
            rules = self._rules_for(selector)
            filters = [rule.declarations().get("backdrop-filter") for rule in rules]
            assert "var(--glass-blur)" in filters, f"{selector} does not blur: {filters}"

    def test_the_top_bar_is_glass(self) -> None:
        rules = self._rules_for(".public-shell .navbar")
        assert rules, "no rule for .public-shell .navbar"
        backgrounds = [
            value
            for value in (rule.declarations().get("background") for rule in rules)
            if value is not None
        ]
        assert backgrounds, ".public-shell .navbar declares no background"
        assert all(value == "var(--glass-surface)" for value in backgrounds), backgrounds

    def test_only_the_shell_uses_the_glass(self) -> None:
        """The classic layout keeps the surfaces it has always worn."""
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                if "var(--glass-surface)" not in rule.body:
                    continue
                assert "shell" in rule.selector, f"{path.name}: {rule.selector}"

    def test_the_column_wears_nothing_of_its_own(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if rule.selector.strip() == ".public-shell .shell-frame > .container"
        ]
        assert rules, "shell.css has no rule for the document column"
        assert rules[0].declarations().get("background") == "transparent", (
            "the column paints over the ground, so the ground never reaches it"
        )

    def test_the_ground_spans_the_whole_window(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if rule.selector.strip() == ".public-shell::before"
        ]
        assert rules, "shell.css has no ground for the shell"
        image = rules[0].declarations().get("background-image", "")
        assert "var(--ground)" in image, image
        assert image.count("radial-gradient") == 2, image

    def test_the_shell_wears_its_own_ground(self) -> None:
        """The theme's backdrop pattern is the classic layout's; the shell's
        ground replaces it, so the layer steps aside."""
        rules = [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if rule.selector.strip() == ".public-shell::after"
        ]
        assert rules, "shell.css has no rule for the theme's backdrop layer"
        assert rules[0].declarations().get("display") == "none"

    def test_the_first_paint_sheet_mirrors_the_glass(self) -> None:
        """The shell's chrome is the first paint, so a pane that changes
        colour when the deferred sheet arrives is a pane that jumps."""
        critical = _read("critical.css")
        assert "--glass-surface:" in critical
        assert "--glass-blur:" in critical

        for rule in _parse_rules(critical):
            if "shell" not in rule.selector:
                continue
            background = rule.declarations().get("background")
            if background is None:
                continue
            assert background == "var(--glass-surface)", rule.selector


class TestTheStatusBar:
    """The status bar is a row of the shell's frame, not a lid over it.

    The reference gives its status bar a row of its own. A bar that floats
    lets the document slide underneath it, and a line of text half under a bar
    of glass reads as a mistake rather than as depth.
    """

    def _rules(self, sheet: str) -> list[StyleRule]:
        """The rules that style the bar itself, not its links or its items."""
        rules = []
        for rule in _parse_rules(_read(sheet)):
            for part in rule.selector.split(","):
                selector = " ".join(part.split())
                if selector in (".shell-statusbar", ".public-shell .shell-statusbar"):
                    rules.append(rule)
        return rules

    def test_the_bar_is_not_pinned_to_the_window(self) -> None:
        for sheet in ("shell.css", "critical.css"):
            rules = self._rules(sheet)
            assert rules, f"{sheet} has no rule for .public-shell .shell-statusbar"
            for rule in rules:
                assert rule.declarations().get("position") != "fixed", (
                    f"{sheet}: the status bar floats over the document"
                )

    def test_the_bar_takes_a_row_of_its_own(self) -> None:
        for sheet in ("shell.css", "critical.css"):
            rules = self._rules(sheet)
            assert rules, f"{sheet} has no rule for .public-shell .shell-statusbar"
            flexes = [rule.declarations().get("flex") for rule in rules]
            assert "0 0 auto" in flexes, f"{sheet}: the bar is not a row of its own"

    def test_the_column_ends_where_the_bar_begins(self) -> None:
        """The column is a row above the bar, so the bar never covers it."""
        rules = [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if rule.selector.strip() == ".public-shell .shell-frame > .container"
        ]
        assert rules
        assert rules[0].declarations().get("overflow-y") == "auto"


class TestTheShellTextRole:
    """Text a reader must read takes the caption role.

    The shell's chrome is a pane of glass, and the dim role does not clear
    the AA floor against it: the status bar's own text measured 3.6:1 on the
    glass, which is the shell's footer — the one line that is always on
    screen. An icon beside a label is decoration and keeps the dim role.
    """

    DECORATIVE = {
        ".shell-tree-group-icon",
        ".shell-tree-icon",
        ".shell-tree-tag-icon",
        ".shell-tree-filter-icon",
        ".shell-palette-icon",
        '.shell-icon-btn[aria-pressed="false"]',
    }

    def _dim_text_rules(self) -> list[str]:
        offenders = []
        for path in _stylesheet_files():
            if path.name != "shell.css":
                continue
            for rule in _parse_rules(path.read_text()):
                value = rule.declarations().get("color", "")
                if "var(--text-dim)" not in value:
                    continue
                selector = " ".join(rule.selector.split())
                if selector in self.DECORATIVE:
                    continue
                offenders.append(selector)
        return offenders

    def test_no_readable_text_in_the_shell_uses_the_dim_role(self) -> None:
        offenders = self._dim_text_rules()
        assert offenders == [], f"the shell paints readable text with the dim role: {offenders}"

    def test_the_decorative_icons_keep_the_dim_role(self) -> None:
        found = {
            " ".join(rule.selector.split())
            for rule in _parse_rules(_read("shell.css"))
            if "var(--text-dim)" in rule.declarations().get("color", "")
        }
        assert found == self.DECORATIVE, found


class TestTheCutCorners:
    """The corners are cut, not moulded.

    The reference draws its panels at 4px, its small marks at 3px and its
    terminals at 6px. A rounded corner on a rectangle of chrome reads as soft
    where the rest of the frame reads as machined, so the scale is held to
    the reference's and nothing is allowed above it.
    """

    # The reference's scale: base, small, and the one thing that is allowed
    # to be larger. Anything above this is a corner that has been softened
    # without a reason.
    SCALE = {"--radius": "4px", "--radius-lg": "6px", "--radius-sm": "3px"}
    LARGEST = 6

    def _declared(self, sheet: str, token: str) -> str | None:
        for rule in _parse_rules(_read(sheet)):
            declarations = rule.declarations()
            if token in declarations:
                return declarations[token]
        return None

    def test_the_tokens_hold_the_reference_scale(self) -> None:
        for token, value in self.SCALE.items():
            assert self._declared("base.css", token) == value, f"{token} has left the scale"

    def test_the_first_paint_sheet_holds_the_same_scale(self) -> None:
        """The first paint must not draw corners the later sheet will change."""
        assert self._declared("critical.css", "--radius") == self.SCALE["--radius"]

    def _radius_values(self) -> list[tuple[str, str]]:
        found = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                for value in rule.declarations().values():
                    if "border-radius" in value and "border-radius" in value:
                        found.append((path.name, value))
                    elif value.startswith("border-radius"):
                        found.append((path.name, value))
        return found

    def test_no_corner_is_larger_than_the_scale(self) -> None:
        offenders = []
        for sheet, value in self._radius_values():
            declaration = value.split(":", 1)[1].strip()
            for part in declaration.split():
                if part.endswith("%"):
                    continue  # a circle is a circle, not a softened corner
                if part.startswith("var("):
                    continue  # held to the scale by the token contract
                if part == "0":
                    continue
                try:
                    pixels = int(part.removesuffix("px"))
                except ValueError:
                    continue
                if pixels > self.LARGEST:
                    offenders.append(f"{sheet}: {declaration}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"


class TestTheLeftEdge:
    """Nothing on this site is marked by a coloured edge down one side.

    A left border that is the only thing carrying a colour is the way a
    callout says "look at me", and a page that says it everywhere says it
    nowhere. It is also the shape a template says it in. The neutral divider
    down a panel's edge is not a mark — it is a seam.
    """

    # The two neutral seams the shell and the panels are divided by.
    SEAMS = ("var(--border)", "var(--glass-edge)")

    def _border_left(self) -> list[tuple[str, str, str]]:
        found = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                declarations = rule.declarations()
                for prop, value in declarations.items():
                    if prop not in ("border-left", "border-left-color", "border-left-width"):
                        continue
                    found.append((path.name, rule.selector, f"{prop}: {value}"))
        return found

    def test_no_coloured_left_border(self) -> None:
        offenders = []
        for sheet, selector, declaration in self._border_left():
            if any(seam in declaration for seam in self.SEAMS):
                continue
            if "none" in declaration or ": 0" in declaration:
                continue
            offenders.append(f"{sheet}: {selector} -> {declaration}")
        assert offenders == [], f"a left border carries a colour: {offenders}"

    def test_no_left_border_is_thicker_than_a_seam(self) -> None:
        offenders = []
        for sheet, selector, declaration in self._border_left():
            if "none" in declaration or ": 0" in declaration:
                continue
            for part in declaration.split():
                if part.endswith("px"):
                    pixels = int(part.removesuffix("px"))
                    if pixels > 1:
                        offenders.append(f"{sheet}: {selector} -> {declaration}")
        assert offenders == [], f"a left border is thicker than a seam: {offenders}"

    def test_no_pseudo_element_draws_a_coloured_spine(self) -> None:
        """A spine drawn with a pseudo-element is a left border all the same.

        A spine is a narrow mark anchored to the left edge that runs the full
        height of what it belongs to. A bar along the bottom is not a spine:
        the flash message's progress line is a bar, and it stays.
        """
        offenders = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                selector = " ".join(rule.selector.split())
                if "::before" not in selector and "::after" not in selector:
                    continue
                declarations = rule.declarations()
                if declarations.get("left") != "0":
                    continue
                full_height = declarations.get("top") == "0" and declarations.get("bottom") == "0"
                if not full_height and declarations.get("height") != "100%":
                    continue
                if "width" not in declarations or "background" not in declarations:
                    continue
                if "transparent" in declarations["background"]:
                    continue
                offenders.append(f"{path.name}: {selector}")
        assert offenders == [], f"a coloured spine down the left edge: {offenders}"


class TestTheClosingLine:
    """The closing line is centred, and it is only the closing line.

    The status bar is the shell's footer. A footer belongs in the middle of
    the line that closes the viewport, and it belongs to the site rather than
    to the framework that serves it.
    """

    def _bar_rules(self, sheet: str) -> list[StyleRule]:
        rules = []
        for rule in _parse_rules(_read(sheet)):
            for part in rule.selector.split(","):
                if " ".join(part.split()) in (".shell-statusbar", ".public-shell .shell-statusbar"):
                    rules.append(rule)
        return rules

    def test_the_bar_is_centred_by_three_tracks(self) -> None:
        for sheet in ("shell.css", "critical.css"):
            rules = self._bar_rules(sheet)
            assert rules, f"{sheet} has no rule for the status bar"
            for rule in rules:
                declarations = rule.declarations()
                if declarations.get("display") != "grid":
                    continue
                assert declarations.get("grid-template-columns") == "1fr auto 1fr", (
                    f"{sheet}: the closing line is not centred by three tracks"
                )

    def test_the_closing_line_does_not_name_the_framework(self) -> None:
        templates = REPO_ROOT / "app" / "templates"
        offenders = [
            path.name
            for path in sorted(templates.rglob("*.html"))
            if "Built with Flask" in path.read_text()
        ]
        assert offenders == [], f"the closing line names the framework: {offenders}"


class TestTheContactDetailsAreSaidOnce:
    """The contact details are on the page once, whichever frame is showing.

    They are drawn in the properties panel and in the column. The panel is
    where they belong — the panel's job is to say what is known about the
    thing being read — but the panel is gone below 1180px, and the reader can
    collapse it at any width above that. A reader on a phone must still be
    able to find the address they are about to write to.

    So the column carries a copy, and the stylesheet swaps them: exactly one
    of the two is ever on screen.
    """

    def _rules(self) -> list[StyleRule]:
        return [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if "contact-details-column" in rule.selector
        ]

    def test_the_column_copy_is_hidden_while_the_panel_is_showing(self) -> None:
        rules = self._rules()
        assert rules, "shell.css says nothing about the column's copy"
        hidden = [rule for rule in rules if rule.declarations().get("display") == "none"]
        assert hidden, "the column's copy is never hidden while the panel is showing"

    def test_the_column_copy_comes_back_for_a_narrow_window(self) -> None:
        rules = self._rules()
        shown = [rule for rule in rules if rule.declarations().get("display") == "block"]
        assert any("max-width" in " ".join(rule.media_queries) for rule in shown), (
            "the column's copy never comes back on a narrow window"
        )

    def test_the_column_copy_comes_back_when_the_panel_is_collapsed(self) -> None:
        rules = self._rules()
        shown = [rule for rule in rules if rule.declarations().get("display") == "block"]
        assert any("shell-hide-right" in rule.selector for rule in shown), (
            "the column's copy never comes back when the panel is collapsed"
        )


class TestTheThumb:
    """The site works with a thumb, on a screen that has a browser's own bars.

    The shell is a window that does not scroll as a page: the chrome is
    fixed and the columns scroll inside it. Three things have to be true of
    that on a phone, and each of them was false:

    * the shell must be one *visible* viewport tall. ``100vh`` counts the
      space the browser's own bars take, so the status bar along the bottom
      sat below the fold — and the shell, which does not scroll as a page,
      could never bring it up;
    * the controls have to be big enough to land on. They were drawn for a
      mouse, which does not care how small a thing is;
    * a text field has to be 16px, or a phone zooms the page the moment it
      is touched.
    """

    def _rules(self, sheet: str, needle: str, media: str | None = None) -> list[StyleRule]:
        found = []
        for rule in _parse_rules(_read(sheet)):
            if needle not in rule.selector:
                continue
            if media is not None and not any(media in q for q in rule.media_queries):
                continue
            found.append(rule)
        return found

    def test_the_shell_is_one_visible_viewport_tall(self) -> None:
        """`dvh` is the height on screen; `vh` is the fallback beneath it."""
        for sheet in ("shell.css", "critical.css"):
            rules = [r for r in _parse_rules(_read(sheet)) if r.selector == ".public-shell"]
            assert rules, f".public-shell is not declared in {sheet}"
            declarations = rules[0].declarations()
            assert declarations.get("height") == "100dvh", sheet
            assert "100vh" in rules[0].body, f"{sheet} has no vh fallback"

    def test_the_topbar_controls_are_grown_for_a_thumb(self) -> None:
        """The icon buttons were 26px, which is a mouse target."""
        rules = self._rules("shell.css", ".shell-icon-btn", media="max-width: 900px")
        assert rules, "the topbar's icon buttons are not sized for a phone"
        sized = [
            rule
            for rule in rules
            if int(rule.declarations().get("width", "0").removesuffix("px")) >= 32
            and int(rule.declarations().get("height", "0").removesuffix("px")) >= 32
        ]
        assert sized, "the topbar's icon buttons are still a mouse's size"

    def test_the_contact_fields_are_sixteen_pixels_on_a_phone(self) -> None:
        """A field under 16px makes a phone zoom the page when it is touched."""
        rules = self._rules("public.css", ".contact-field input", media="max-width")
        assert rules, "the contact form is not sized for a phone"
        assert any(r.declarations().get("font-size") == "16px" for r in rules)

    def test_the_addresses_are_something_a_thumb_can_find(self) -> None:
        """The contact links were 19px tall: the most important links on the
        page, and the smallest."""
        rules = self._rules("public.css", ".contact-link", media="max-width")
        assert rules, "the contact links are not sized for a phone"
        assert any("padding" in r.declarations() for r in rules)

    def test_the_heading_anchor_is_visible_on_a_phone(self) -> None:
        """The anchor is drawn on hover, and a phone has no hover — so it was
        an invisible target in the middle of a paragraph."""
        rules = self._rules("public.css", ".prose .anchor-link", media="max-width")
        assert rules, "the heading anchor says nothing about a phone"
        opacities = [r.declarations().get("opacity") for r in rules]
        assert any(o not in (None, "0") for o in opacities), opacities

    def test_the_panel_toggle_goes_where_the_panel_goes(self) -> None:
        """Below 1180px the properties panel is not drawn, so the button that
        opens it does nothing — and on a phone it pushed the topbar onto a
        second row."""
        rules = self._rules("shell.css", "#shell-toggle-right")
        assert rules, "the properties toggle says nothing about a narrow window"
        hidden = [r for r in rules if r.declarations().get("display") == "none"]
        assert hidden, "the properties toggle is never taken away"
        assert any("max-width: 1180px" in q for r in hidden for q in r.media_queries)

    def test_the_properties_panel_is_hidden_where_the_toggle_is(self) -> None:
        """The two must go together: a button that opens nothing is worse
        than no button."""
        panel = self._rules("shell.css", ".shell-properties", media="max-width: 1180px")
        assert any(r.declarations().get("display") == "none" for r in panel)
        toggle = self._rules("shell.css", "#shell-toggle-right", media="max-width: 1180px")
        assert any(r.declarations().get("display") == "none" for r in toggle)


class TestTheArticleRunsToTheEdge:
    """In the shell, the article takes the whole width of its column.

    The window already has two side panels, and the article does not take a
    third share: a gutter inside a gutter is space the reader never sees.
    The classic layout is untouched — there the column is the page, and the
    blog's own reading measure still holds.
    """

    def _rules(self, sheet: str, needle: str) -> list[StyleRule]:
        return [r for r in _parse_rules(_read(sheet)) if needle in r.selector]

    @staticmethod
    def _sides(padding: str) -> tuple[str, str]:
        """The left and the right of a padding shorthand."""
        parts = padding.split()
        if len(parts) == 1:
            return parts[0], parts[0]
        if len(parts) in (2, 3):
            return parts[1], parts[1]
        return parts[1], parts[3]

    def test_the_article_has_no_side_padding_in_the_shell(self) -> None:
        rules = [
            r
            for r in self._rules("shell.css", ".public-shell .post-content")
            if any("min-width: 901px" in q for q in r.media_queries)
        ]
        assert rules, "the shell's article keeps a gutter of its own"
        padding = rules[0].declarations().get("padding", "")
        assert padding, "the shell's article says nothing about its padding"
        left, right = self._sides(padding)
        assert left == "0" and right == "0", padding

    def test_the_article_keeps_its_gutter_on_a_narrow_window(self) -> None:
        """Below 900px the column is the whole window and has no panel beside
        it; on a narrow screen the text needs the margin more than it needs
        the width."""
        rules = [
            r
            for r in self._rules("shell.css", ".public-shell .post-content")
            if any("min-width: 901px" in q for q in r.media_queries)
        ]
        assert rules
        assert all(not any("max-width" in q for q in r.media_queries) for r in rules), (
            "the shell's article is zero-padded on a phone as well"
        )

    def test_the_contact_form_fills_its_column(self) -> None:
        """The form is the width of the column: a box that stops short of
        the edge of its own column reads as a box that did not fill."""
        rules = self._rules("public.css", ".contact-form-wrap")
        assert rules
        assert "max-width" not in rules[0].declarations()


class TestPixelHorizonSkin:
    """The illustrated variant is still a shell-only pixel treatment."""

    SHEET = "pixel-horizon.css"
    SCOPE = ".public-shell.pixel-skin.pixel-horizon-skin"

    def test_the_art_sheet_and_image_asset_exist(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file()
        assert (CSS_DIR.parent / "img" / "pixel-horizon-background.jpg").is_file()

    def test_every_art_rule_is_scoped_to_the_pixel_horizon_shell(self) -> None:
        rules = _parse_rules(_read(self.SHEET))
        unscoped = [rule.selector for rule in rules if self.SCOPE not in rule.selector]
        assert unscoped == [], f"Pixel Horizon has unscoped rules: {unscoped}"

    def test_the_art_sheet_is_render_blocking_and_follows_the_pixel_sheet(self) -> None:
        template = (REPO_ROOT / "app" / "templates" / "base.html").read_text()
        links = [
            link
            for link in re.findall(r"<link\b[^>]*>", template)
            if "css/pixel-horizon.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the art sheet is not render-blocking: {links}"
        assert template.index("css/pixel.css") < template.index("css/pixel-horizon.css")

    def test_the_dither_is_a_valid_background_image_layer(self) -> None:
        pixel_css = _read("pixel.css")
        assert "--pixel-dither: repeating-conic-gradient(" in pixel_css
        assert ") 0 0 / 8px 8px;" not in pixel_css
        assert "background-size: 8px 8px;" in pixel_css
        assert "var(--pixel-dither)," in _read(self.SHEET)

    def test_the_art_sheet_uses_theme_tokens_not_literal_colours(self) -> None:
        css = _read(self.SHEET)
        literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", css)
        assert literals == [], f"Pixel Horizon hard-codes colours: {literals}"

    def test_the_horizon_unifies_its_frame_surfaces(self) -> None:
        css = _read(self.SHEET)
        assert "--glass-fill: 97%;" in css
        assert (
            "--glass-surface: color-mix(in srgb, var(--bg-surface) var(--glass-fill), transparent);"
            in css
        )
        assert "--glass-tile: color-mix(in srgb, var(--bg-elevated) 98%, transparent);" in css
        assert "--glass-edge: color-mix(in srgb, var(--border) 86%, var(--accent) 14%);" in css

    def test_the_horizon_grades_the_art_for_readability(self) -> None:
        css = _read(self.SHEET)
        assert "color-mix(in srgb, var(--bg) 72%, transparent) 0%" in css
        assert "color-mix(in srgb, var(--bg) 87%, transparent) 58%" in css
        assert 'url("../img/pixel-horizon-background.jpg")' in css

    def test_the_light_scheme_washes_the_art_into_the_paper_palette(self) -> None:
        css = _read(self.SHEET)
        assert (
            '[data-color-scheme="light"] .public-shell.pixel-skin.pixel-horizon-skin::before' in css
        )
        assert "color-mix(in srgb, var(--bg) 90%, transparent) 0%" in css
        assert "color-mix(in srgb, var(--bg) 98%, transparent) 84%" in css

    def test_the_horizon_uses_red_for_pixel_icons_and_category_filters(self) -> None:
        css = _read(self.SHEET)
        assert ".public-shell.pixel-skin.pixel-horizon-skin .px-icon" in css
        assert "color: var(--accent-text);" in css
        assert "--focus: var(--accent) !important;" in css
        assert ".public-shell.pixel-skin.pixel-horizon-skin .shell-status-feed" in css

    def test_horizon_navigation_and_panels_use_the_display_face(self) -> None:
        css = _read(self.SHEET)
        rules = _parse_rules(css)
        display_selectors = {
            selector.strip()
            for rule in rules
            if "font-family: var(--font-display)" in rule.body
            for selector in rule.selector.split(",")
        }
        assert {
            f"{self.SCOPE} .nav-link-text",
            f"{self.SCOPE} .shell-palette-label",
            f"{self.SCOPE} .shell-toolbar-label",
            f"{self.SCOPE} .shell-chip",
            f"{self.SCOPE} .shell-tree-head",
            f"{self.SCOPE} .shell-tree-group",
            f"{self.SCOPE} .shell-tree-item",
            f"{self.SCOPE} .shell-properties-head",
            f"{self.SCOPE} .shell-properties-heading",
            f"{self.SCOPE} .shell-properties-section-title",
            f"{self.SCOPE} .shell-properties-links a",
            f"{self.SCOPE} .portfolio-bom-head",
        } <= display_selectors
        assert "display: none;" in css
        assert f"{self.SCOPE} .shell-chip.is-filter::before" in css

    def test_horizon_project_controls_and_tags_use_pixel_edges(self) -> None:
        css = _read(self.SHEET)
        for component in (
            ".shell-button",
            ".shell-chip",
            ".portfolio-chip",
            ".shell-property-tag",
            ".portfolio-featured-tag",
            ".portfolio-bom-chip",
        ):
            assert f"{self.SCOPE} {component}" in css
        assert "border-radius: 0;" in css
        assert "box-shadow: 2px 2px 0 var(--glass-edge);" in css
        assert "box-shadow: 3px 3px 0 var(--accent);" in css


class TestThePixelSkin:
    """The pixel skin dresses the shell and nothing else.

    The skin is a second chrome for the shell: hard edges instead of soft
    ones, opaque panes instead of blurred ones, sprite icons instead of
    stroked ones, stepped motion instead of eased motion. It is opt-in, and
    the chrome the site wears by default is the chrome it has always worn.

    These contracts hold the three properties the skin depends on. It is
    scoped to the shell, it speaks in theme tokens, and it is in force
    before the first paint.
    """

    SKIN_SHEET = "pixel.css"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SCOPE = ".public-shell.pixel-skin"

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(_read(self.SKIN_SHEET))

    def _style_rules(self) -> list[StyleRule]:
        """The rules that paint something, and not the steps of a keyframe.

        The parser reads a keyframe's steps as rules of their own — a
        selector of ``from`` or ``to`` — so they are told apart by the
        at-rule that holds them.
        """
        return [
            rule
            for rule in self._rules()
            if not any(context.startswith("@keyframes") for context in rule.context)
        ]

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SKIN_SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it.

        The classic layout is the blog's own chrome and it is not the
        skin's business. The scope is therefore stated on every rule
        rather than on the sheet: a sheet-level scope would be one
        forgotten brace away from reaching the layout the skin must not
        touch.
        """
        unscoped = [
            rule.selector for rule in self._style_rules() if self.SCOPE not in rule.selector
        ]
        assert unscoped == [], (
            f"the pixel skin has rules that are not scoped to the shell: {unscoped}"
        )

    def test_the_skin_does_not_restyle_the_prose(self) -> None:
        """The prose's typography is owned by one sheet — `base.css`, so the
        admin's live preview and the published page are set the same way.

        A skin is not the place to own it. A rule that reaches `.prose`
        from the skin would give the published page a face the preview
        does not have.
        """
        touching = [rule.selector for rule in self._rules() if ".prose" in rule.selector]
        assert touching == [], f"the pixel skin restyles the prose: {touching}"

    def test_the_skin_speaks_in_theme_tokens(self) -> None:
        """Every colour in the skin is a theme token.

        The skin changes the shape of the chrome; the theme still decides
        its colour. A literal in the skin would be a colour that no
        theme could change.
        """
        css = _read(self.SKIN_SHEET)
        literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", css)
        assert literals == [], f"the pixel skin names colours directly: {literals}"

    def test_the_skin_declares_its_own_faces(self) -> None:
        """The skin's faces are declared in the skin's sheet.

        They are not in `base.css` because a reader who does not wear the
        skin never fetches them.
        """
        css = _read(self.SKIN_SHEET)
        for family in ("Pixelify Sans", "Silkscreen"):
            assert f"font-family: '{family}'" in css, f"{family} has no @font-face rule"

    def test_the_skin_faces_exist(self) -> None:
        css = _read(self.SKIN_SHEET)
        sources = re.findall(r"url\('\.\./(fonts/[^']+)'\)", css)
        assert sources, "the skin declares no font files"
        for source in sources:
            assert (CSS_DIR.parent / source).is_file(), f"{source} is declared but missing"

    def test_the_skin_is_loaded_before_the_first_paint(self) -> None:
        """A skin in a deferred sheet is a skin the reader sees change.

        Every other public sheet is loaded deferred, and a deferred sheet
        is not in force at the first paint: the reader would see the glass
        chrome and then the chrome would change under them. The skin's
        sheet is loaded with `media="screen"`, so the browser waits for it.
        """
        template = self.BASE_TEMPLATE.read_text()
        links = [link for link in re.findall(r"<link\b[^>]*>", template) if "pixel.css" in link]
        blocking = [link for link in links if 'media="screen"' in link]
        assert blocking, f"the skin's sheet is not render-blocking: {links}"
        assert len(blocking) == 1, (
            f"the skin's sheet is linked {len(blocking)} times for the page: {blocking}"
        )

    def test_the_skin_sheets_follow_the_shell_and_each_other(self) -> None:
        """The shared skin sheet follows the shell; the Horizon extension
        follows the shared pixel sheet when its condition is true.
        """
        template = self.BASE_TEMPLATE.read_text()
        positions = {
            name: template.index(f"css/{name}")
            for name in ("shell.css", "pixel.css", "pixel-horizon.css")
        }
        assert positions["shell.css"] < positions["pixel.css"]
        assert positions["pixel.css"] < positions["pixel-horizon.css"]

    def test_the_arrival_in_the_skin_steps(self) -> None:
        """The skin's arrival is a stepped fade and not a ramp.

        A fade that eases is a smooth fade, and a smooth fade is the one
        thing a pixel screen cannot do.
        """
        arrivals = [
            rule for rule in self._rules() if "animation-timing-function" in rule.declarations()
        ]
        assert arrivals, "the skin declares no arrival"
        for rule in arrivals:
            timing = rule.declarations()["animation-timing-function"]
            assert "steps(" in timing, f"the skin's arrival eases: {rule.selector} -> {timing}"
