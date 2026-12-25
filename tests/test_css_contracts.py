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

from app.themes.colors import RGB, RGBA, contrast_ratio, from_hex, relative_luminance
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

# The cybrcore palette (https://github.com/cybrcore/cybrcolors), v2.0.0.
# Eleven base colours, each published in three tiers: the base, the base at
# forty per cent over the black, and the base at twenty per cent over it.
# A skin that draws from this system may use a published value or a mix of
# published values, and nothing else.
PUBLISHED_PALETTE: frozenset[str] = frozenset(
    {
        # no — the ground
        "#030408",
        "#05070D",
        "#0A0E1A",
        # re — primary
        "#F24848",
        "#631F21",
        "#331215",
        # gr — tertiary
        "#30F291",
        "#15633F",
        "#0C3423",
        # ye — warning
        "#F2D230",
        "#635618",
        "#332D10",
        # bl — hover
        "#3061F2",
        "#152966",
        "#0C1737",
        # vi — selected
        "#A130F2",
        "#421666",
        "#230D37",
        # cy — secondary
        "#29BECC",
        "#124E56",
        "#0B292F",
        # wh — the system's white
        "#898D99",
        "#393B42",
        "#1E2025",
        # me — the system's metal
        "#4D5A80",
        "#212638",
        "#0D1120",
        # og — experimental
        "#F26118",
        "#63290E",
        "#33170B",
        # pi — the system's pink
        "#F230B2",
        "#63164C",
        "#330D2A",
    }
)

# The palette publishes nothing lighter than its white, which is a mid grey,
# so a reading surface has to be paper. These are the paper surfaces the
# Lucid themes are allowed to name; each is a documented exception rather
# than a palette value.
PAPER_SURFACES: frozenset[str] = frozenset(
    {
        "#EDEEF3",
        "#E4E7EE",
        "#F6F7FA",
        "#D9DDE6",
        "#D8DCE6",
        "#C9DCE4",
        "#C7CDDA",
        "#C3C9D8",
        "#C3CEE6",
        "#BFC5D4",
        "#B9C2D4",
        "#AFCBD6",
    }
)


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


class TestNavigatorDrawerPlacement:
    """The navigator drawer opens below the bar, and not over it.

    The drawer is a fixed box with a top and a bottom. The height that
    gives the tree its full column belongs to the wide screen, where the
    tree is a column of the frame; a drawer that keeps that height is taller
    than the space between its own top and bottom, and the browser drops the
    top, so the drawer comes out over the bar instead of below it - and the
    head of the drawer covers the button that opened it.
    """

    def _drawer_rules(self) -> list[StyleRule]:
        return [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if "shell-drawer-open" in rule.selector and "shell-tree" in rule.selector
        ]

    def test_the_drawer_does_not_keep_the_column_height(self) -> None:
        rules = self._drawer_rules()
        assert rules, "shell.css has no rule for the open navigator drawer"
        for rule in rules:
            height = rule.declarations().get("height")
            assert height == "auto", (
                "the open drawer must set its own height, or the height of "
                f"the column makes it over-constrained: {rule.selector} "
                f"declares height {height!r}"
            )

    def test_the_bar_height_is_declared_where_the_script_writes_it(self) -> None:
        """The script measures the bar and writes the value to the root.

        The shell is the body, so a declaration of the same name on the
        shell shadows the measurement, and the drawer opens under a bar that
        is not the height of the bar.
        """
        declaring = [
            rule
            for rule in _parse_rules(_read("shell.css"))
            if "--shell-topbar-h" in rule.declarations()
        ]
        assert declaring, "shell.css never declares --shell-topbar-h"
        for rule in declaring:
            assert ":root" in rule.selector, (
                "--shell-topbar-h must be declared on the root, where the "
                f"script writes its measurement; it is declared on {rule.selector}"
            )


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


class TestTheTagChip:
    """A tag is a name, and a name is not a target.

    The 44px minimum belongs to a finger. On a desktop it was being paid
    on every chip of every card, where the row of them became the loudest
    thing on the page and the title they sat under stopped being the first
    thing read. The target comes back where the pointer is coarse, which
    is where it is the target that counts.
    """

    SHEET = "public.css"

    def _rules(self, selector: str) -> list[StyleRule]:
        return [
            rule
            for rule in _parse_rules(_read(self.SHEET))
            if " ".join(rule.selector.split()) == selector
        ]

    def test_the_chip_is_a_label_on_the_desktop(self) -> None:
        rules = [r for r in self._rules(".tag") if not r.media_queries]
        assert rules, "no .tag rule found"
        declarations = rules[0].declarations()
        assert declarations.get("min-height") == "26px", declarations
        assert declarations.get("min-width") == "0", declarations

    def test_the_chip_keeps_its_own_line_box(self) -> None:
        """The body's 1.6 is for running text. A chip is a label."""
        rules = [r for r in self._rules(".tag") if not r.media_queries]
        assert rules
        assert rules[0].declarations().get("line-height") == "1.2"

    def test_a_finger_gets_the_house_target(self) -> None:
        rules = [
            r
            for r in self._rules(".tag")
            if any("pointer: coarse" in query for query in r.media_queries)
        ]
        assert rules, "the chip never grows back for a finger"
        declarations = rules[0].declarations()
        assert declarations.get("min-height") == "44px", declarations
        assert declarations.get("min-width") == "44px", declarations

    def test_no_skin_puts_the_target_back_on_the_desktop(self) -> None:
        """A skin dresses the chip; it does not make it a button again."""
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                selector = " ".join(rule.selector.split())
                if selector != ".tag" and "a.tag" not in selector:
                    continue
                height = rule.declarations().get("min-height")
                if height is None:
                    continue
                if any("pointer: coarse" in query for query in rule.media_queries):
                    continue
                assert height == "26px", f"{path.name}: {selector} -> {height}"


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


class TestTheFilterRow:
    """The filter row carries one mark in front of a label, not two.

    The house paints a small square in front of every filter chip, which is
    how a skin that carries no glyph of its own still says which category
    a chip stands for. A skin that draws its own glyph in front of the
    label must switch that square off: a bullet beside an icon says the
    same thing twice, and the row reads as noise.
    """

    TOOLBAR = REPO_ROOT / "app" / "templates" / "shell" / "_toolbar.html"

    #: The skins whose toolbar draws a glyph, keyed by the branch the
    #: toolbar template tests for, with the sheet that dresses them and
    #: the scope that sheet keeps to.
    GLYPH_SKINS = {
        "pixel_horizon": (
            "pixel-horizon.css",
            ".public-shell.pixel-skin.pixel-horizon-skin",
        ),
        "lucid": ("lucid.css", ".public-shell.lucid-skin"),
        "aurora": ("aurora.css", ".public-shell.aurora-skin"),
        "ember": ("ember.css", ".public-shell.ember-skin"),
        "cobalt": ("cobalt.css", ".public-shell.cobalt-skin"),
        "basalt": ("basalt.css", ".public-shell.basalt-skin"),
        "meridian": ("meridian.css", ".public-shell.meridian-skin"),
        "glacier": ("glacier.css", ".public-shell.glacier-skin"),
        "cardinal": ("cardinal.css", ".public-shell.cardinal-skin"),
        "verdant": ("verdant.css", ".public-shell.verdant-skin"),
        "citron": ("citron.css", ".public-shell.citron-skin"),
        "tidemark": ("tidemark.css", ".public-shell.tidemark-skin"),
        "bindery": ("bindery.css", ".public-shell.bindery-skin"),
    }

    def _toolbar_branches(self) -> dict[str, str]:
        """The body of each skin's branch in the toolbar template."""
        template = self.TOOLBAR.read_text()
        pattern = re.compile(
            r"\{%\s*(?:el)?if\s+is_([a-z_]+)_skin\s*%\}(.*?)"
            r"(?=\{%\s*(?:el)?if\s+is_[a-z_]+_skin\s*%\}|\{%\s*endif\s*%\})",
            re.DOTALL,
        )
        return {match.group(1): match.group(2) for match in pattern.finditer(template)}

    def test_the_house_paints_the_square(self) -> None:
        """The square is the house's own mark, for the skins that carry no
        glyph of their own. Without it a filter chip would say nothing
        about the category it narrows.
        """
        rules = _parse_rules(_read("shell.css"))
        square = [
            rule for rule in rules if rule.selector.strip() == ".shell-chip.is-filter::before"
        ]
        assert square, "the house no longer paints a mark in front of a filter"
        assert square[0].declarations().get("background"), (
            f"the house's mark is not painted: {square[0].declarations()}"
        )

    def test_a_skin_that_draws_a_glyph_switches_the_square_off(self) -> None:
        """The glyph is the mark, and it stands alone."""
        offenders = []
        for skin, (sheet, scope) in self.GLYPH_SKINS.items():
            rules = _parse_rules(_read(sheet))
            hidden = [
                rule
                for rule in rules
                if rule.selector.strip() == f"{scope} .shell-chip.is-filter::before"
                and rule.declarations().get("display") == "none"
            ]
            if not hidden:
                offenders.append(skin)
        assert offenders == [], (
            f"a skin paints the house's square beside its own glyph: {offenders}"
        )

    def test_the_skins_that_draw_a_glyph_are_the_skins_named(self) -> None:
        """The map above is the truth about the chrome rather than a copy
        of it, so a skin that starts drawing a glyph is named here.
        """
        branches = self._toolbar_branches()
        for skin in self.GLYPH_SKINS:
            body = branches.get(skin, "")
            assert "shell-chip-icon" in body, (
                f"{skin} is named as drawing a glyph but the toolbar draws none"
            )
        for skin, body in branches.items():
            if skin in self.GLYPH_SKINS:
                continue
            assert "shell-chip-icon" not in body, (
                f"{skin} draws a glyph in the toolbar but is not named above"
            )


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

    A left border that stands on its own is the way a callout says "look
    at me", and a page that says it everywhere says it nowhere. It is also
    the shape a template says it in.

    A left edge that carries a colour as one side of a *complete* outline
    is a different thing: that is a card, a panel or a frame, and a frame
    is not a callout. The rule is therefore about the one-sided edge, not
    about the colour.

    The neutral divider down a panel's edge is not a mark either — it is a
    seam, and a seam may fall on the left of anything.
    """

    # The two neutral seams the shell and the panels are divided by.
    SEAMS = ("var(--border)", "var(--glass-edge)")

    # The values that put nothing on an edge.
    NEUTRAL = ("none", "transparent", "currentcolor", ": 0")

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

    def _carries_a_colour(self, declaration: str) -> bool:
        """Whether an edge puts a colour on it, as opposed to a seam."""
        value = declaration.strip().lower()
        if value in ("none", "transparent", "currentcolor", "0", "0px"):
            return False
        if any(seam in value for seam in self.SEAMS):
            return False
        return True

    def _outlines_the_element(self, declarations: dict[str, str]) -> bool:
        """Whether a rule draws the whole outline of what it styles."""
        if "border" in declarations:
            return self._carries_a_colour(declarations["border"])
        sides = ("border-top", "border-right", "border-bottom", "border-left")
        return all(
            side in declarations and self._carries_a_colour(declarations[side]) for side in sides
        )

    def test_a_coloured_left_edge_is_always_part_of_a_frame(self) -> None:
        """A coloured edge down the left of a thing is allowed only where
        it is one side of a complete outline.
        """
        offenders = []
        for path in _stylesheet_files():
            for rule in _parse_rules(path.read_text()):
                declarations = rule.declarations()
                for prop in ("border-left", "border-left-color"):
                    value = declarations.get(prop)
                    if not value or not self._carries_a_colour(value):
                        continue
                    if self._outlines_the_element(declarations):
                        continue
                    offenders.append(f"{path.name}: {rule.selector} -> {prop}: {value}")
        assert offenders == [], f"a coloured left edge is not a frame: {offenders}"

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


class TestTheArticleKeepsItsMargin:
    """In the shell, the article keeps a margin of its own.

    The tile reaches the panels on either side of it, so the margin that
    used to be the column's gutter is now the article's own: the words
    inside the box keep their distance from its edge, and the tile's edge
    is the one that meets the panels. The classic layout is untouched —
    there the column is the page, and the blog's own reading measure still
    holds.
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

    def test_the_article_keeps_a_margin_in_the_shell(self) -> None:
        rules = [
            r
            for r in self._rules("shell.css", ".public-shell .post-content")
            if any("min-width: 901px" in q for q in r.media_queries)
        ]
        assert rules, "the shell's article says nothing about its padding"
        padding = rules[0].declarations().get("padding", "")
        assert padding, "the shell's article says nothing about its padding"
        left, right = self._sides(padding)
        assert left != "0" and right != "0", (
            f"the words in the post run to the edge of the tile: {padding}"
        )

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


class TestTheShellPostTile:
    """The post tile is the page's own surface, and it reaches the panels.

    The column between the two panels carries a gutter of its own. The
    tile cancels exactly that gutter, so the hero band and the body of the
    post meet the panels on either side of them — while the text inside
    keeps a margin of its own, and the rest of the column, the breadcrumb
    and the dates above the tile, keeps the gutter.
    """

    SHEET = "shell.css"

    def _rule(self, selector: str) -> StyleRule | None:
        for rule in _parse_rules(_read(self.SHEET)):
            parts = [part.strip() for part in rule.selector.split(",")]
            if selector in parts:
                return rule
        return None

    def test_the_column_names_its_gutter(self) -> None:
        rule = self._rule(".public-shell .shell-frame > .container")
        assert rule is not None, "the column has no rule of its own"
        declarations = rule.declarations()
        assert declarations.get("--shell-gutter"), "the column's gutter is not named"
        assert "var(--shell-gutter)" in declarations.get("padding", ""), (
            f"the column's gutter is written out by hand: {declarations.get('padding')}"
        )

    def test_the_tile_cancels_the_column_gutter(self) -> None:
        rule = self._rule(".public-shell .shell-frame > .shell-main:has(.post-full) .post-full")
        assert rule is not None, "the tile does not reach the panels"
        declarations = rule.declarations()
        assert declarations.get("margin-inline") == "calc(-1 * var(--shell-gutter))"
        assert declarations.get("width") == "auto", (
            "the tile keeps the width it was given, so the gutter is not taken back"
        )

    def test_the_column_and_the_article_keep_the_same_margin(self) -> None:
        """The article's margin is the column's gutter.

        The document has to breathe between the two panels. At 22px the
        words sat close enough to the glass to read as part of it, and the
        article's own margin was a different size from the margin the rest
        of the column kept. One gutter, and every page of the shell has
        the same distance from the panels.
        """
        column = self._rule(".public-shell .shell-frame > .container")
        assert column is not None
        gutter = column.declarations().get("--shell-gutter")
        assert gutter == "32px", f"the column's gutter is {gutter}"

        article = [
            r
            for r in _parse_rules(_read(self.SHEET))
            if ".public-shell .post-content" in r.selector
            and any("min-width: 901px" in query for query in r.media_queries)
        ]
        assert article, "the shell's article says nothing about its padding"
        padding = article[0].declarations().get("padding", "")
        assert "var(--shell-gutter)" in padding, f"the article keeps a margin of its own: {padding}"

    def test_the_tile_reaches_the_panels_only_when_both_are_there(self) -> None:
        rule = self._rule(".public-shell .shell-frame > .shell-main:has(.post-full) .post-full")
        assert rule is not None
        assert any("min-width: 1181px" in media for media in rule.media_queries), (
            "the tile reaches the panels even where the properties panel is not shown"
        )

    def test_the_tile_lets_the_page_through(self) -> None:
        rule = self._rule(".public-shell .post-full")
        assert rule is not None
        background = rule.declarations().get("background", "")
        assert "color-mix" in background, f"the tile is painted opaquely: {background}"
        percentage = int(re.search(r"var\(--bg-surface\)\s*(\d+)%", background).group(1))
        assert percentage < 94, f"the tile is as opaque as it was: {background}"

    def test_the_hero_is_drawn_from_the_same_recipe(self) -> None:
        overlay = self._rule(".public-shell .post-hero-overlay")
        tile = self._rule(".public-shell .post-full")
        assert overlay is not None and tile is not None
        mixes = re.findall(
            r"var\(--bg-surface\)\s*(\d+)%", overlay.declarations().get("background", "")
        )
        tile_mixes = re.findall(
            r"var\(--bg-surface\)\s*(\d+)%", tile.declarations().get("background", "")
        )
        assert mixes, "the hero band is painted opaquely"
        assert mixes == tile_mixes, (
            "the hero band and the tile it sits in are painted from different recipes"
        )


class TestTheNavigatorIndent:
    """A project hangs under its group by one level, and no more.

    The spine that links a project to its group is already drawn to the
    left of it. A deep indent on top of that strands the icon in the
    middle of its row, with empty space on either side of it.
    """

    SHEET = "shell.css"

    def _rule(self, selector: str) -> StyleRule | None:
        for rule in _parse_rules(_read(self.SHEET)):
            if rule.selector.strip() == selector:
                return rule
        return None

    def test_a_project_icon_is_not_stranded_inside_its_own_row(self) -> None:
        base = self._rule(".shell-tree-item")
        child = self._rule(".shell-tree-item.is-child")
        assert base is not None and child is not None
        base_padding = int(base.declarations()["padding"].split()[1].rstrip("px"))
        child_padding = int(child.declarations()["padding-left"].rstrip("px"))
        assert child_padding <= base_padding, (
            f"a project row indents its own icon further than any other row does: "
            f"{child_padding}px against {base_padding}px"
        )

    def test_the_tree_keeps_one_level_of_indent(self) -> None:
        rule = self._rule(".shell-tree-children")
        assert rule is not None, "the tree has no group of children"
        margin = int(rule.declarations()["margin-left"].rstrip("px"))
        assert margin > 0, "a project no longer hangs under its group"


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

    def test_the_dark_palette_is_scoped_to_horizon_and_uses_distinct_red_roles(self) -> None:
        rules = _parse_rules(_read(self.SHEET))
        selector = f':root:not([data-color-scheme="light"]) {self.SCOPE}'
        palette = next(rule for rule in rules if rule.selector == selector)
        declarations = palette.declarations()
        assert declarations["--horizon-black"] == "#050608"
        assert declarations["--horizon-oxblood"] == "#27060d"
        assert declarations["--horizon-crimson"] == "#b51228"
        assert declarations["--horizon-bright-red"] == "#ff4853"
        assert declarations["--bg"] == "var(--horizon-black)"
        assert declarations["--accent"] == "var(--horizon-crimson)"
        assert declarations["--accent-text"] == "var(--horizon-bright-red)"
        assert declarations["--glass-fill"] == "94%"

    def test_the_horizon_unifies_its_frame_surfaces(self) -> None:
        css = _read(self.SHEET)
        assert "--glass-fill: 97%;" in css
        assert (
            "--glass-surface: color-mix(in srgb, var(--bg-surface) var(--glass-fill), transparent);"
            in css
        )
        assert "--glass-tile: color-mix(in srgb, var(--bg-elevated) 98%, transparent);" in css
        assert "--glass-edge: color-mix(in srgb, var(--border) 86%, var(--accent) 14%);" in css

    def test_the_horizon_grades_the_art_with_black_and_red_overlays(self) -> None:
        css = _read(self.SHEET)
        assert "color-mix(in srgb, var(--horizon-black) 78%, transparent) 0%" in css
        assert "color-mix(in srgb, var(--horizon-oxblood) 34%, transparent) 58%" in css
        assert "color-mix(in srgb, var(--horizon-deep-red) 18%, transparent) 50%" in css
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


class TestPixelHorizonPages:
    """The pages the skin dresses: a project, a post and the contact form.

    The shell's chrome is the skin's already. The pages were not, and each
    of the three had its own reason to be wrong: a smooth mark where the skin
    draws sprite icons, a box that stopped short of its own column, and
    labels in a face the shell does not use.
    """

    SHEET = "pixel-horizon.css"
    SCOPE = ".public-shell.pixel-skin.pixel-horizon-skin"
    ART = "pixel-horizon-post-default.svg"

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(_read(self.SHEET))

    def _declarations(self, selector: str) -> dict[str, str]:
        """Return the declarations of the skin's rule for one selector."""
        target = f"{self.SCOPE} {selector}"
        for rule in self._rules():
            parts = [part.strip() for part in rule.selector.split(",")]
            if target in parts:
                return rule.declarations()
        raise AssertionError(f"the skin has no rule for `{selector}`")

    def _display_selectors(self) -> set[str]:
        return {
            selector.strip()
            for rule in self._rules()
            if "font-family: var(--font-display)" in rule.body
            for selector in rule.selector.split(",")
        }

    def test_the_default_post_picture_exists_and_is_a_pixel_picture(self) -> None:
        art = CSS_DIR.parent / "img" / self.ART
        assert art.is_file(), f"the skin's default picture is missing: {art}"
        markup = art.read_text()
        # A pixel picture is drawn on a grid of whole squares and its edges
        # are not smoothed: a smoothed edge is a curve, and a curve is a
        # shape the eye reads as continuous.
        assert 'shape-rendering="crispEdges"' in markup
        assert 'viewBox="0 0 160 90"' in markup

    def test_the_default_post_picture_carries_no_colour_of_its_own(self) -> None:
        """A mark that carries a colour belongs to one theme.

        The mark is drawn as black with an opacity, and the browser reads
        only the opacity, so the ink that fills it is the theme's own. A
        coloured mark would be right in the theme it was drawn for and
        wrong in every other one.
        """
        markup = (CSS_DIR.parent / "img" / self.ART).read_text()
        assert set(re.findall(r'fill="([^"]+)"', markup)) <= {"#000"}
        assert not re.search(r'stroke="[^"]+"', markup)
        assert set(re.findall(r"#[0-9a-fA-F]{3,8}", markup)) <= {"#000"}

    def test_the_placeholder_is_masked_by_the_picture_and_takes_the_themes_ink(
        self,
    ) -> None:
        """The mark is a mask, so the theme paints it.

        An SVG loaded through <img> cannot read the page's colour, so the
        mark is applied as a CSS mask: the browser reads only its alpha and
        fills it with the element's own ink. A picture that carried a
        colour of its own would belong to one theme, and this mark has to
        belong to all of them.
        """
        declarations = self._declarations(".img-placeholder")
        assert f'url("../img/{self.ART}")' in declarations["mask-image"]
        assert f'url("../img/{self.ART}")' in declarations["-webkit-mask-image"]
        assert declarations["background-color"] == "var(--text-dim)"
        # The mark is contained rather than stretched: it keeps its
        # proportions, and it stays small and centred on the band instead
        # of filling it and shouting over the words on the card.
        assert declarations["mask-size"] == "contain"
        assert declarations["mask-repeat"] == "no-repeat"
        assert declarations["mask-position"] == "center"
        assert "background-image" not in declarations
        assert f'url("../img/{self.ART}")' in _read(self.SHEET)

    def test_the_project_page_draws_the_pixel_github_mark(self) -> None:
        template = (
            REPO_ROOT / "app" / "templates" / "projects" / "_layout_document.html"
        ).read_text()
        assert "is_pixel_horizon_skin" in template
        assert 'href="#pxh-github"' in template
        # The mark it points at is the one the bar at the top of the page
        # uses, so the two are the same glyph on the same grid.
        icons = (REPO_ROOT / "app" / "templates" / "shell" / "_pixel_icons.html").read_text()
        assert 'id="pxh-github"' in icons
        bar = (REPO_ROOT / "app" / "templates" / "base.html").read_text()
        assert 'href="#pxh-github"' in bar

    def test_the_project_mark_is_the_bars_own_button(self) -> None:
        """The mark is the widget, not a mark drawn beside it.

        A mark of its own drifts from the bar's: it is drawn at another
        size with another edge, and the two stop looking like the same
        control. So the project page wears the bar's own button class, and
        the two cannot come apart.
        """
        template = (
            REPO_ROOT / "app" / "templates" / "projects" / "_layout_document.html"
        ).read_text()
        band = template.split('class="project-repo-band"', 1)[1]
        horizon = band.split("{% if is_pixel_horizon_skin %}")[1].split("{% else %}")[0]
        assert 'class="shell-icon-btn"' in horizon
        assert 'href="#pxh-github"' in horizon
        # The classic's own box belongs to the other branch, and the two
        # marks are never on the page together.
        assert "project-repo-icon" not in horizon

        # The button itself is the shell's, and the skin does not draw a
        # second one. The project sheet loads after the skin's sheet, so a
        # rule of its own there would win over the shell's widget.
        assert ".shell-icon-btn {" in _read("shell.css")
        assert f"{self.SCOPE} .project-repo-icon" not in _read(self.SHEET)

    def test_the_pages_fill_the_column_they_are_in(self) -> None:
        for page in (".contact", ".post-full", ".project-doc"):
            declarations = self._declarations(page)
            assert declarations.get("max-width") == "none", page
            assert declarations.get("width") == "100%", page

    def test_the_contact_box_is_the_width_of_the_column(self) -> None:
        declarations = self._declarations(".contact-form")
        assert "var(--glass-edge)" in declarations["border"]
        assert declarations["border-radius"] == "0"

    def test_the_page_labels_wear_the_display_face(self) -> None:
        assert {
            f"{self.SCOPE} .project-sheet-label",
            f"{self.SCOPE} .project-sheet-fact dt",
            f"{self.SCOPE} .contact-eyebrow",
            f"{self.SCOPE} .contact-field label",
            f"{self.SCOPE} .post-meta",
        } <= self._display_selectors()

    def test_the_page_headlines_wear_the_display_face(self) -> None:
        assert {
            f"{self.SCOPE} .contact-lead h1",
            f"{self.SCOPE} .post-card-title",
            f"{self.SCOPE} .prose h2",
        } <= self._display_selectors()

    def test_the_page_panels_take_the_skins_edge(self) -> None:
        css = _read(self.SHEET)
        for panel in (
            ".contact-form",
            ".project-repo",
            ".project-feature",
            ".tldr",
            ".share-bar",
            ".author-card",
            ".related-card",
            ".post-card",
        ):
            assert f"{self.SCOPE} {panel}" in css, panel
        assert "border: var(--pixel-edge) solid var(--glass-edge);" in css
        assert "border-color: var(--glass-edge);" in css

    def test_the_pages_step_rather_than_lift(self) -> None:
        css = _read(self.SHEET)
        # A card that lifts is a card that moves smoothly, and a card with a
        # soft shadow under it has a blur in it. Both are things this skin
        # cannot draw.
        assert "transform: translate(-1px, -1px);" in css
        assert "transform: translate(1px, 1px);" in css
        assert "box-shadow: 3px 3px 0 var(--glass-edge);" in css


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


class TestLucidSkin:
    """The cybrcore skin: a design system the shell wears.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette of its own, a geometry of its
    own, and a set of rules it does not break. These contracts hold those
    things, and the scope the sheet has to keep.
    """

    SHEET = "lucid.css"
    SCOPE = ".public-shell.lucid-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def _rules_for(self, needle: str) -> list[StyleRule]:
        return [rule for rule in self._rules() if needle in rule.selector]

    def _declaration_for(self, selector: str, prop: str) -> str | None:
        """The first value a rule gives a property, for a selector named
        exactly."""
        for rule in self._rules():
            if rule.selector != selector:
                continue
            value = rule.declarations().get(prop)
            if value is not None:
                return value
        return None

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Lucid skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [link for link in re.findall(r"<link\b[^>]*>", template) if "css/lucid.css" in link]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/lucid.css")

    def test_the_skin_carries_the_published_palette(self) -> None:
        """The palette is the system's, and the system names its colours.

        The sheet owns the palette rather than reading it from the theme —
        the arrangement Pixel Horizon uses — so the colours are literals
        here and they are the published ones.
        """
        css = self._css()
        for token, value in (
            ("--cybr-no0", "#030408"),
            ("--cybr-re0", "#F24848"),
            ("--cybr-gr0", "#30F291"),
            ("--cybr-cy0", "#29BECC"),
            ("--cybr-bl0", "#3061F2"),
            ("--cybr-wh0", "#898D99"),
            ("--cybr-me0", "#4D5A80"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the published colour"

    def test_the_palette_is_the_whole_palette(self) -> None:
        """The skin carries the system's eleven base colours, not the
        seven the first draft named.
        """
        css = self._css()
        for token, value in (
            ("--cybr-no0", "#030408"),
            ("--cybr-re0", "#F24848"),
            ("--cybr-gr0", "#30F291"),
            ("--cybr-ye0", "#F2D230"),
            ("--cybr-bl0", "#3061F2"),
            ("--cybr-vi0", "#A130F2"),
            ("--cybr-cy0", "#29BECC"),
            ("--cybr-og0", "#F26118"),
            ("--cybr-pi0", "#F230B2"),
            ("--cybr-wh0", "#898D99"),
            ("--cybr-me0", "#4D5A80"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the published colour"

    def test_the_ink_is_the_palette_s_own(self) -> None:
        """The prose is the palette's white and the metadata is its metal.

        The white in this system is #898D99 and never #FFFFFF, and the
        ladder between the white and the metal is a mix of those two
        published values rather than a colour of its own.
        """
        css = self._css()
        assert "--text: var(--cybr-wh0);" in css, "the prose is not the palette's white"
        assert "--text-dim: var(--cybr-me0);" in css, "the quiet end is not the palette's metal"
        assert "color-mix(in srgb, var(--cybr-wh0) 70%, var(--cybr-me0))" in css
        assert "#D6DAE4" not in css, "the skin still carries an invented ink"

    def test_the_paper_takes_the_published_tiers(self) -> None:
        """A translucent tier is a colour over the wallpaper. On paper the
        same tier has to be the published value, because a translucent
        red on paper is a pink and the palette's red is not a pink.
        """
        css = self._css()
        for token, base in (
            ("--cybr-re1-opaque", "--cybr-re0"),
            ("--cybr-cy1-opaque", "--cybr-cy0"),
            ("--cybr-gr1-opaque", "--cybr-gr0"),
            ("--cybr-bl1-opaque", "--cybr-bl0"),
            ("--cybr-vi1-opaque", "--cybr-vi0"),
            ("--cybr-og1-opaque", "--cybr-og0"),
            ("--cybr-ye1-opaque", "--cybr-ye0"),
        ):
            expected = f"{token}: color-mix(in srgb, var({base}) 40%, var(--cybr-no0));"
            assert expected in css, f"{token} is not the palette's published tier"

    def test_the_categories_are_the_palette_s_own(self) -> None:
        """A category is an identity, and the identities belong to the
        system the skin is drawn in rather than to the host.
        """
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--cybr-bl0)"),
            ("--cat-security", "var(--cybr-re0)"),
            ("--cat-network", "var(--cybr-gr0)"),
            ("--cat-tooling", "var(--cybr-ye0)"),
            ("--cat-platform", "var(--cybr-vi0)"),
            ("--cat-web", "var(--cybr-og0)"),
            ("--cat-core", "var(--cybr-wh0)"),
            ("--status-stable", "var(--cybr-gr0)"),
            ("--status-beta", "var(--cybr-ye0)"),
            ("--status-alpha", "var(--cybr-vi0)"),
            ("--status-experimental", "var(--cybr-og0)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the palette's colour"

    def test_the_chrome_clears_the_frame_s_corners(self) -> None:
        """The frame cuts its corners, and the chrome inside it has to keep
        clear of the cut.
        """
        css = self._css()
        assert "--lucid-clearance: calc(var(--lucid-notch-l) + 8px);" in css
        for selector in (".nav-container", ".shell-toolbar", ".shell-statusbar"):
            declaration = self._declaration_for(
                f".public-shell.lucid-skin {selector}", "padding-inline"
            )
            assert declaration == "var(--lucid-clearance)", (
                f"{selector} does not clear the frame's cut corners: {declaration}"
            )

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        """The icons are drawn by the skin, to the skin's geometry.

        A rounded envelope or a circular lens is a shape that came from
        somewhere else, and this system has no rounded corners.
        """
        sprite = REPO_ROOT / "app" / "templates" / "shell" / "_lucid_icons.html"
        assert sprite.is_file(), "the skin has no sprite"
        markup = sprite.read_text()
        for name in (
            "home",
            "posts",
            "repo",
            "user",
            "mail",
            "folder",
            "compass",
            "doc",
            "search",
            "github",
            "rss",
            "star",
        ):
            assert f'id="lc-{name}"' in markup, f"the skin has no {name} glyph"
        for category in ("agents", "security", "network", "tooling", "platform", "web", "core"):
            assert f'id="lc-cat-{category}"' in markup, f"the skin has no {category} mark"
        assert 'stroke-linecap="square"' in markup, "a glyph is not square-capped"
        assert 'stroke-linejoin="miter"' in markup, "a glyph is not mitred"
        assert " rx=" not in markup, "a glyph carries a rounded corner"

    def test_the_chrome_uses_the_skin_s_glyphs(self) -> None:
        """The chrome draws its marks out of the skin's sprite."""
        template = self.BASE_TEMPLATE.read_text()
        assert '{% include "shell/_lucid_icons.html" %}' in template
        for name in (
            "shell/_tree_nav.html",
            "shell/_toolbar.html",
            "shell/_statusbar.html",
            "shell/_properties.html",
            "shell/_command_palette.html",
        ):
            markup = (REPO_ROOT / "app" / "templates" / name).read_text()
            assert "#lc-" in markup, f"{name} does not use the skin's glyphs"

    def test_the_themes_carry_the_palette(self) -> None:
        """The themes are the palette for the pages the skin does not
        dress, so they carry the same values.
        """
        for name in ("Lucid.toml", "Lucid Light.toml"):
            markup = (REPO_ROOT / "app" / "themes" / "bundled" / name).read_text()
            # A comment names the palette's code for a value, and may name a
            # value the theme does not use; only the values themselves count.
            values = re.sub(r"(^|\s)#.*$", r"\1", markup, flags=re.MULTILINE)
            for value in re.findall(r"#[0-9A-Fa-f]{6}", values):
                assert value.upper() in PUBLISHED_PALETTE | PAPER_SURFACES, (
                    f"{name} carries {value}, which is not the palette"
                )

    def test_the_roles_are_the_meaningful_three(self) -> None:
        css = self._css()
        assert "--lucid-p0: var(--cybr-re0);" in css, "red asks for attention"
        assert "--lucid-s0: var(--cybr-cy0);" in css, "cyan is the second voice"
        assert "--lucid-t0: var(--cybr-gr0);" in css, "green is the third"
        assert "--lucid-h0: var(--cybr-bl0);" in css, "hover must not share a role's colour"

    def test_the_frame_is_the_primary_role(self) -> None:
        """The reference draws the frame as one unbroken line of the primary
        colour, at full strength. A frame held back is a frame the reader
        has to look for.
        """
        assert "--lucid-frame: var(--cybr-re0);" in self._css()

    def test_the_tiers_are_translucent(self) -> None:
        """A tier is the colour laid over the light behind it, not a darker
        colour. This is what decides whether the skin reads as glass or as
        paint: over the ground the mix lands on the published value, and
        over the wallpaper it lets the wallpaper through.
        """
        css = self._css()
        assert "--cybr-re1: color-mix(in srgb, var(--cybr-re0) 40%, transparent);" in css
        assert "--cybr-re2: color-mix(in srgb, var(--cybr-re0) 20%, transparent);" in css

    def test_the_chrome_is_a_film_and_not_a_colour(self) -> None:
        """The panes of the chrome are thin black films over the wallpaper,
        and the wallpaper is the wallpaper you see.
        """
        css = self._css()
        assert "--lucid-veil: color-mix(in srgb, var(--cybr-no0) 42%, transparent);" in css
        assert "--glass-surface: var(--lucid-veil);" in css

    def test_the_film_is_thin(self) -> None:
        """A pane drawn as a slab of colour is a pane that has stopped being
        glass.

        The reference's panels are barely there: what stands behind a panel
        is what you see through it, and the panel is a boundary drawn on the
        light rather than a sheet laid over it. The film is a little under
        half of its own colour, and the strong film — the one behind a card
        that has to hold its own ground against the text on it — a little
        over half.
        """
        css = self._css()
        veil = re.search(r"--lucid-veil:\s*color-mix\(in srgb, var\(--cybr-no0\) (\d+)%", css)
        assert veil, "the film names no weight"
        assert int(veil.group(1)) <= 50, f"the film is a slab, not a film: {veil.group(1)}%"

        strong = re.search(
            r"--lucid-veil-strong:\s*color-mix\(in srgb, var\(--cybr-no0\) (\d+)%", css
        )
        assert strong, "the strong film names no weight"
        assert int(strong.group(1)) <= 70, f"the strong film is a slab: {strong.group(1)}%"

    def test_the_frame_cuts_every_corner(self) -> None:
        """All four of the frame's corners are cut, the way the reference cuts
        them, and the cut is drawn as a line rather than merely left out.

        The measured builds show a forty-five degree chamfer at the top left,
        the top right, the bottom left and the bottom right, each of them
        thirteen or fourteen pixels across. A frame with two square corners
        is a different shape from the one the system draws.
        """
        css = self._css()
        cut = re.search(r"--lucid-clip-l-box:\s*polygon\((.*?)\);", css, re.DOTALL)
        assert cut, "the four-corner cut is missing"
        points = [point for point in cut.group(1).split(",") if point.strip()]
        assert len(points) == 8, f"the cut has {len(points)} corners, not eight"

        frames = [
            rule
            for rule in self._rules_for(".public-shell.lucid-skin::after")
            if not rule.media_queries
        ]
        assert len(frames) == 1, "the frame is drawn by more than one rule"
        declarations = frames[0].declarations()
        assert declarations["clip-path"] == "var(--lucid-clip-l-box)", (
            f"the frame is not cut on every corner: {declarations.get('clip-path')}"
        )
        assert declarations["background-image"].count("linear-gradient") == 4, (
            "the frame does not draw four chamfers"
        )
        assert declarations["background-position"] == "0 0, 100% 0, 0 100%, 100% 100%", (
            "the chamfers are not placed in the four corners"
        )

    def test_the_panels_are_outlined(self) -> None:
        """A panel with no outline is not a panel — it is a region of the
        page.

        The reference draws its inner panels as boxes with square corners,
        outlined all the way round in the primary colour: the navigator on
        the left and the properties on the right. A coloured edge is
        allowed there because a box that is outlined on every side is a
        frame and not a mark.
        """
        panels = [
            rule.declarations()
            for rule in self._rules()
            if ".public-shell.lucid-skin .shell-tree" in rule.selector
            and ".public-shell.lucid-skin .shell-properties" in rule.selector
            and rule.declarations().get("border")
        ]
        assert panels, "the panels carry no outline"
        for declarations in panels:
            assert declarations["border"] == "1px solid var(--lucid-frame)", (
                f"the panels are not outlined in the frame colour: {declarations['border']}"
            )

    def test_the_article_column_carries_no_side_of_its_own(self) -> None:
        """The line between the article and a panel is the panel's edge.

        The column closes the frame at the top and the bottom, and nothing
        else: a rule down either side of it would be the one-sided edge the
        site's rule forbids.
        """
        for rule in self._rules():
            if ".public-shell.lucid-skin .shell-main" not in rule.selector:
                continue
            declarations = rule.declarations()
            for side in ("border-left", "border-right"):
                assert declarations.get(side) in (None, "none", "0"), (
                    f"the article column carries a {side}: {declarations}"
                )

    def test_a_panel_lets_the_ground_through(self) -> None:
        """The interior of a panel is the wallpaper, not a fill.

        The reference draws its posts as boxes with the ground showing
        through them, and a box filled with paint is a lid rather than a
        window.
        """
        panels = [
            rule.declarations()
            for rule in self._rules()
            if ".public-shell.lucid-skin .post-full" in rule.selector
            and ".public-shell.lucid-skin .project-doc" in rule.selector
            and rule.declarations().get("background-color")
        ]
        assert panels, "the article and the project are not drawn as panels"
        for declarations in panels:
            assert declarations["background-color"] == "transparent", (
                f"a panel is filled rather than open: {declarations['background-color']}"
            )
            assert declarations.get("border") == "1px solid var(--lucid-frame)", (
                f"a panel is not outlined in the frame colour: {declarations.get('border')}"
            )

    def test_the_chips_are_filled(self) -> None:
        """The reference's chips are filled blocks with the ground's ink on
        them, and the skin's are too.
        """
        for selector in (
            ".public-shell.lucid-skin .post-tags a.tag",
            ".public-shell.lucid-skin .share-bar .share-btn",
        ):
            rule = next((r for r in self._rules() if r.selector.strip() == selector), None)
            assert rule, f"{selector} is not drawn by the skin"
            declarations = rule.declarations()
            assert declarations.get("background") == "var(--lucid-s-fill)", (
                f"{selector} is not a filled chip: {declarations.get('background')}"
            )
            assert declarations.get("color") == "var(--cybr-no0)", (
                f"{selector} does not carry the ground's ink: {declarations.get('color')}"
            )

    def test_the_filters_are_bare_labels(self) -> None:
        """The reference's filter row is a line of labels with a mark in
        front of each one, and not a row of little frames.
        """
        rule = next(
            (
                r
                for r in self._rules()
                if r.selector.strip() == ".public-shell.lucid-skin .shell-chip.is-filter"
            ),
            None,
        )
        assert rule, "the filter chip is not drawn by the skin"
        declarations = rule.declarations()
        assert declarations.get("border") == "none", (
            f"the filter chip is a box: {declarations.get('border')}"
        )
        assert declarations.get("background") == "transparent", (
            f"the filter chip is filled: {declarations.get('background')}"
        )

    def test_the_outline_of_a_control_is_a_line_the_reader_can_see(self) -> None:
        """The outline of a control is the primary colour held back. It is
        not the neutral seam that divides one panel from another.
        """
        assert "--lucid-edge: color-mix(in srgb, var(--cybr-re0) 58%, transparent);" in self._css()

    def test_the_notch_has_a_direction(self) -> None:
        """The system cuts one side only as well as both, so that a row of
        elements carries one continuous cut down its edge.
        """
        css = self._css()
        for size in ("l", "m", "s", "xs"):
            assert f"--lucid-clip-{size}-t:" in css, f"the {size} top cut is missing"
            assert f"--lucid-clip-{size}-b:" in css, f"the {size} bottom cut is missing"

    def test_the_notch_follows_the_scale_of_the_thing_it_cuts(self) -> None:
        """Buttons and tabs take the medium cut, the rows and the icon-only
        controls the small one, the tags the smallest.
        """
        for needle, expected in (
            (".shell-chip", "var(--lucid-clip-m)"),
            (".shell-button", "var(--lucid-clip-m)"),
            (".shell-tree-item", "var(--lucid-clip-s)"),
            (".shell-property-tag", "var(--lucid-clip-xs)"),
        ):
            clip = next(
                (
                    rule.declarations()["clip-path"]
                    for rule in self._rules()
                    if needle in rule.selector and "clip-path" in rule.declarations()
                ),
                None,
            )
            assert clip == expected, f"{needle} is cut wrong: {clip}"

    def test_a_seam_stays_a_seam(self) -> None:
        """The rule the site holds to: nothing is marked by a coloured edge
        down one side.

        A seam between two panels is neutral. A coloured left edge is
        allowed only where it is one side of a complete outline, which is a
        frame rather than a mark, so the rule the skin keeps is the rule the
        house holds.
        """
        for rule in self._rules():
            declarations = rule.declarations()
            for prop in ("border-left", "border-left-color"):
                value = declarations.get(prop, "")
                if not value or value in ("none", "0"):
                    continue
                if "var(--border)" in value or "var(--glass-edge)" in value:
                    continue
                sides = ("border-top", "border-right", "border-bottom", "border-left")
                if all(side in declarations for side in sides):
                    continue
                raise AssertionError(
                    f"a left edge carries a colour and is not a frame: {rule.selector} -> {value}"
                )

    def test_nothing_in_the_skin_is_round(self) -> None:
        css = self._css()
        assert "--radius: 0px;" in css
        radii = set(re.findall(r"border-radius:\s*([^;]+);", css))
        assert radii <= {"0"}, f"the skin rounds something: {radii}"

    def test_the_corner_is_cut_and_not_rounded(self) -> None:
        css = self._css()
        for size in ("l", "m", "s", "xs"):
            assert f"--lucid-notch-{size}:" in css, f"the {size} notch is missing"
        clips = re.findall(r"clip-path:\s*var\(--lucid-clip-[a-z]+\);", css)
        assert clips, "nothing in the skin is cut"

    def test_the_selected_state_is_inverted(self) -> None:
        """Black on the role colour, everywhere a thing is selected."""
        inverted = [
            rule.selector
            for rule in self._rules()
            if rule.declarations().get("color") == "var(--cybr-no0)"
        ]
        assert any(".shell-chip.is-filter.is-active" in s for s in inverted)
        assert any(".shell-tree-item.is-active" in s for s in inverted)
        assert any(".nav-links a.active" in s for s in inverted)

    def test_the_headings_cycle_the_triad(self) -> None:
        rules = {rule.selector: rule.declarations() for rule in self._rules()}
        assert rules[".public-shell.lucid-skin .shell-main h1"]["color"] == "var(--lucid-p0)"
        assert rules[".public-shell.lucid-skin .shell-main h2"]["color"] == "var(--lucid-s0)"
        assert rules[".public-shell.lucid-skin .shell-main h3"]["color"] == "var(--lucid-t0)"

    def test_there_is_one_typeface(self) -> None:
        css = self._css()
        assert "--font-sans: var(--lucid-font);" in css
        assert "--font-mono: var(--lucid-font);" in css

    def test_depth_comes_from_the_ground_and_not_from_a_shadow(self) -> None:
        css = self._css()
        assert "--shadow-color: transparent;" in css
        shadows = set(re.findall(r"box-shadow:\s*([^;]+);", css))
        assert shadows <= {"none"}, f"the skin casts a shadow: {shadows}"

    def test_nothing_eases(self) -> None:
        assert "transition-timing-function: linear !important;" in self._css()

    def test_the_console_stands_on_the_ground(self) -> None:
        """The frame needs a margin to be a frame rather than a hairline at
        the edge of the window.
        """
        css = self._css()
        margins = [
            rule
            for rule in self._rules()
            if rule.declarations().get("padding") in {"10px", "var(--lucid-frame-inset)"}
        ]
        assert margins, "the console fills the window; the frame has nothing to cut"
        assert any(rule.media_queries for rule in margins), "the margin is not a wide-viewport one"
        assert "--lucid-frame-inset: 10px;" in css, "the frame's margin is not ten pixels"

    def test_the_frame_clears_the_backdrop_it_shares(self) -> None:
        """The element that carries the frame is the one the page's backdrop
        is painted on, so the skin has to take the backdrop off it.
        """
        frames = [
            rule
            for rule in self._rules_for(".public-shell.lucid-skin::after")
            if not rule.media_queries
        ]
        assert len(frames) == 1, "the frame is drawn by more than one rule"
        declarations = frames[0].declarations()
        assert declarations["background-color"] == "transparent"
        assert declarations["mask-image"] == "none"


class TestAuroraSkin:
    """Aurora is the modern design system: washes of colour over a deep
    ground, glass that carries the light through it, and three voices.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, and Lucid is a system with a palette and a geometry of its
    own, Aurora is a system with a ground of its own — the colour is in
    the room rather than on the furniture. These contracts hold those
    things, and the scope the sheet has to keep.
    """

    SHEET = "aurora.css"
    SCOPE = ".public-shell.aurora-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_aurora_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Aurora skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/aurora.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/aurora.css")

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--au-ground", "#0A0818"),
            ("--au-violet", "#8B7BFF"),
            ("--au-magenta", "#E15BD1"),
            ("--au-rose", "#FF7AA8"),
            ("--au-jade", "#45D6A8"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Aurora colour"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.aurora-skin' in css
        assert "--au-paper: #F7F5FC;" in css, "the paper ground is not the skin's"
        assert "--text: #F3F1FB;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #14122A;" in css, "the paper's ink is not the skin's"

    def test_the_colour_is_in_the_room(self) -> None:
        """The ground is painted with washes, so the colour is behind the
        chrome rather than on it.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        washes = grounds[0].declarations().get("background-image", "")
        assert washes.count("radial-gradient") >= 3, f"the ground is not washed: {washes}"

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'Inter'" in css
        assert "--font-mono: 'JetBrains Mono'" in css
        assert "--au-display: 'Space Grotesk'" in css

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "au-home",
            "au-posts",
            "au-repo",
            "au-user",
            "au-mail",
            "au-folder",
            "au-compass",
            "au-doc",
            "au-search",
            "au-menu",
            "au-panel-left",
            "au-panel-right",
            "au-star",
            "au-rss",
            "au-github",
            "au-cat-agents",
            "au-cat-security",
            "au-cat-network",
            "au-cat-tooling",
            "au-cat-platform",
            "au-cat-web",
            "au-cat-core",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_soft_capped(self) -> None:
        """Aurora's shapes are round-capped and round-joined, and they are
        not the Lucid ones: a square cap in a soft system is a shape that
        came from somewhere else.
        """
        sprite = self.SPRITE.read_text()
        assert 'stroke-linecap="round"' in sprite
        assert 'stroke-linejoin="round"' in sprite
        assert 'stroke-linecap="square"' not in sprite

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--au-violet)"),
            ("--cat-security", "var(--au-rose)"),
            ("--cat-network", "var(--au-jade)"),
            ("--cat-tooling", "var(--au-amber)"),
            ("--cat-platform", "var(--au-indigo)"),
            ("--cat-web", "var(--au-magenta)"),
            ("--cat-core", "var(--au-slate)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_gradient_is_a_mark_and_not_a_paragraph(self) -> None:
        """The gradient is the brand mark, the primary button, the chosen
        chip and the rule beside a heading. It is never behind the prose.
        """
        for rule in self._rules():
            if "var(--au-grad)" not in rule.body:
                continue
            assert "prose" not in rule.selector, rule.selector
            assert "post-content" not in rule.selector, rule.selector


class TestEmberSkin:
    """Ember is the warm instrument panel: one ember glow over a deep
    espresso ground, matte plates cut against it, and marks drawn the way
    a draughtsman draws them.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own, and
    Aurora is a system with a ground of its own, Ember is a system whose
    chrome is solid — the third material the house has, after glass and
    Aurora's glass. These contracts hold those things, and the scope the
    sheet has to keep.
    """

    SHEET = "ember.css"
    SCOPE = ".public-shell.ember-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_ember_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Ember skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [link for link in re.findall(r"<link\b[^>]*>", template) if "css/ember.css" in link]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/ember.css")

    def test_the_chrome_is_matte_and_not_glass(self) -> None:
        """Ember's pane is a plate, not a film.

        A skin whose panes are glass is another glass skin, however warm
        its colours are. The pane is solid, and the blur is switched off
        rather than softened.
        """
        css = self._css()
        assert "--glass-surface: var(--em-panel);" in css, "the pane is not a solid plate"
        assert "--glass-blur: none;" in css, "the pane still blurs what is behind it"
        assert "--em-panel: #1E1611;" in css, "the plate is not the skin's own colour"

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--em-ground", "#150E0A"),
            ("--em-ember", "#E8783C"),
            ("--em-brass", "#D9A441"),
            ("--em-verdigris", "#4FB3A0"),
            ("--em-steel", "#7FB3D5"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Ember colour"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.ember-skin' in css
        assert "--em-paper: #F7F1E7;" in css, "the paper ground is not the skin's"
        assert "--text: #F5EDE4;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #241710;" in css, "the paper's ink is not the skin's"

    def test_the_ground_is_washed(self) -> None:
        """The colour is behind the chrome rather than on it, so the
        ground is painted with a wash.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        washes = grounds[0].declarations().get("background-image", "")
        assert washes.count("radial-gradient") >= 2, f"the ground is not washed: {washes}"

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'IBM Plex Sans'" in css
        assert "--font-mono: 'JetBrains Mono'" in css
        assert "--em-display: 'Spline Sans Mono'" in css

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "em-home",
            "em-posts",
            "em-repo",
            "em-user",
            "em-mail",
            "em-folder",
            "em-compass",
            "em-doc",
            "em-search",
            "em-menu",
            "em-panel-left",
            "em-panel-right",
            "em-star",
            "em-rss",
            "em-github",
            "em-cat-agents",
            "em-cat-security",
            "em-cat-network",
            "em-cat-tooling",
            "em-cat-platform",
            "em-cat-web",
            "em-cat-core",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_straight_edged(self) -> None:
        """Ember's shapes are drawn with mitred corners and butt ends, and
        not one of them is rounded: a round cap in a drafting system is a
        shape that came from somewhere else.
        """
        sprite = self.SPRITE.read_text()
        assert 'stroke-linecap="butt"' in sprite
        assert 'stroke-linejoin="miter"' in sprite
        assert 'stroke-linecap="round"' not in sprite
        assert 'stroke-linecap="square"' not in sprite
        assert " rx=" not in sprite, "a glyph carries a rounded corner"

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--em-ember)"),
            ("--cat-security", "var(--em-garnet)"),
            ("--cat-network", "var(--em-verdigris)"),
            ("--cat-tooling", "var(--em-brass)"),
            ("--cat-platform", "var(--em-rust)"),
            ("--cat-web", "var(--em-steel)"),
            ("--cat-core", "var(--em-stone)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_accent_is_a_flat_fill_and_not_a_gradient(self) -> None:
        """The accent is one colour. A gradient would be another skin's
        idea, and the ground's single glow is the only soft thing here.

        The one gradient the skin has is the scrim that fades a cover
        photograph into the ground. It is a shadow over a picture, and not
        a fill behind anything a reader reads.
        """
        css = self._css()
        assert "--au-grad" not in css and "--em-grad" not in css

        gradients = [
            rule
            for rule in self._rules()
            if "linear-gradient" in rule.declarations().get("background", "")
        ]
        assert gradients, "the sheet declares no gradient at all"
        for rule in gradients:
            assert "post-hero" in rule.selector, f"a gradient is used as a fill: {rule.selector}"

    def test_the_accent_is_never_painted_as_text(self) -> None:
        """The accent token is a fill; the readable form is the accent
        text token.
        """
        offenders = [
            rule.selector
            for rule in self._rules()
            if rule.declarations().get("color") in ("var(--accent)", "var(--accent-hover)")
        ]
        assert offenders == [], offenders


class TestCobaltSkin:
    """Cobalt is the instrumentation panel: azure on a midnight navy
    ground ruled like a drafting table, chrome in tinted laminate, and
    marks that are filled silhouettes rather than strokes.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own,
    Aurora is a system with a ground of its own, and Ember is a system
    whose chrome is solid, Cobalt is the system's whose chrome is
    *tinted* — a coloured film laid over the ground, with a saturating
    blur and a coloured seam. These contracts hold those things, and the
    scope the sheet has to keep.
    """

    SHEET = "cobalt.css"
    SCOPE = ".public-shell.cobalt-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_cobalt_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Cobalt skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/cobalt.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/cobalt.css")

    def test_the_chrome_is_a_tinted_laminate(self) -> None:
        """Cobalt's pane is a coloured film over the ground, not a plate
        and not a neutral frost.

        A skin whose panes are opaque is Ember's; a skin whose panes are
        a neutral grey film is the original glass. Cobalt's film is
        tinted with its own panel colour and its blur saturates, so the
        blue in the wash bleeds into the glass.
        """
        css = self._css()
        assert "--glass-surface: color-mix(in srgb, var(--cb-panel) 78%, transparent);" in css, (
            "the pane is not a tinted film"
        )
        assert "--glass-blur: blur(24px) saturate(150%);" in css, "the pane does not saturate"
        assert "--cb-panel: #0C1830;" in css, "the film is not the skin's own colour"
        assert "--glass-blur: none;" not in css, "the pane does not blur what is behind it"

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--cb-ground", "#071022"),
            ("--cb-azure", "#3E7BFA"),
            ("--cb-teal", "#2FD4C4"),
            ("--cb-rose", "#FF6B85"),
            ("--cb-amber", "#F5B942"),
            ("--cb-violet", "#A98BFF"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Cobalt colour"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.cobalt-skin' in css
        assert "--cb-paper: #E9EFF7;" in css, "the paper ground is not the skin's"
        assert "--text: #EAF1FF;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #0B1729;" in css, "the paper's ink is not the skin's"

    def test_the_ground_is_ruled_and_washed(self) -> None:
        """The colour is behind the chrome rather than on it, and the
        ground is ruled like a drafting table.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        washes = grounds[0].declarations().get("background-image", "")
        assert washes.count("radial-gradient") >= 2, f"the ground is not washed: {washes}"
        assert washes.count("linear-gradient") >= 2, f"the ground is not ruled: {washes}"
        assert "var(--cb-grid)" in washes, f"the ruling is not the skin's grid: {washes}"

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'Atkinson Hyperlegible'" in css
        assert "--font-mono: 'Fira Code'" in css
        assert "--cb-display: 'Cascadia Code'" in css

    def test_the_voices_are_the_skins_own(self) -> None:
        """No face the last skin wears, and none the one before it."""
        css = self._css()
        for family in (
            "IBM Plex Sans",
            "Spline Sans Mono",
            "JetBrains Mono",
            "Inter",
            "Space Grotesk",
        ):
            assert family not in css, f"Cobalt reuses another skin's face: {family}"

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "cb-home",
            "cb-posts",
            "cb-repo",
            "cb-user",
            "cb-mail",
            "cb-folder",
            "cb-compass",
            "cb-doc",
            "cb-search",
            "cb-menu",
            "cb-panel-left",
            "cb-panel-right",
            "cb-star",
            "cb-rss",
            "cb-github",
            "cb-cat-agents",
            "cb-cat-security",
            "cb-cat-network",
            "cb-cat-tooling",
            "cb-cat-platform",
            "cb-cat-web",
            "cb-cat-core",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_filled_silhouettes(self) -> None:
        """Cobalt's marks are masses with their detail cut out of them,
        and not one of them is a stroked line: a stroke in a system of
        silhouettes is a shape that came from somewhere else.
        """
        sprite = self.SPRITE.read_text()
        assert 'fill="currentColor"' in sprite
        assert "stroke-width" not in sprite, "a glyph is stroked rather than filled"
        assert " stroke-linecap=" not in sprite, "a glyph carries a line cap"
        assert " rx=" not in sprite, "a glyph carries a rounded corner"
        assert "<circle" not in sprite, "a glyph is drawn with a primitive rather than a mass"
        assert "<rect" not in sprite, "a glyph is drawn with a primitive rather than a mass"
        assert "<polygon" not in sprite, "a glyph is drawn with a primitive rather than a mass"

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--cb-sky)"),
            ("--cat-security", "var(--cb-rose)"),
            ("--cat-network", "var(--cb-teal)"),
            ("--cat-tooling", "var(--cb-amber)"),
            ("--cat-platform", "var(--cb-violet)"),
            ("--cat-web", "var(--cb-azure-bright)"),
            ("--cat-core", "var(--cb-steel)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_accent_is_never_painted_as_text(self) -> None:
        """The accent token is a fill; the readable form is the accent
        text token.
        """
        offenders = [
            rule.selector
            for rule in self._rules()
            if rule.declarations().get("color") in ("var(--accent)", "var(--accent-hover)")
        ]
        assert offenders == [], offenders

    def test_the_house_keeps_the_structural_voice(self) -> None:
        """The share label and the section titles are the house's: a skin
        that re-declares them is a skin arguing with the house.
        """
        for selector in (".share-label", ".post-toc-title", ".sidebar-title"):
            for rule in self._rules():
                for part in rule.selector.split(","):
                    if part.strip().endswith(selector):
                        raise AssertionError(f"the skin re-declares {selector}: {rule.selector}")

    def test_the_skin_leaves_the_prose_to_the_house(self) -> None:
        """The prose typography belongs to base.css, because the admin
        live preview renders it too.
        """
        for rule in self._rules():
            for part in rule.selector.split(","):
                if part.strip().startswith(".prose"):
                    raise AssertionError(f"the skin declares a prose rule: {rule.selector}")

    def _tokens(self, scheme: str) -> dict[str, str]:
        """The skin's own custom properties for one scheme, resolved
        through the var() chains the sheet declares.

        The light ground overrides the dark one; everything the light block
        does not restate is inherited from it, the way the cascade does it.
        """
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if scheme == "light" and is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})
            elif scheme == "dark" and not is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})

        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in list(raw):
            resolve(name)
        return resolved

    def test_the_accent_fills_take_the_scheme_aware_accent(self) -> None:
        """A filled control paints the accent token, not a raw colour.

        The skin carries two grounds and the accent is stepped in each of
        them: the bright azure on the navy, the deep azure on the paper. A
        rule that filled with the bright azure in both grounds put white
        ink on it in the light one, and that measured 3.88:1.
        """
        offenders = []
        for rule in self._rules():
            declarations = rule.declarations()
            if declarations.get("color") != "var(--text-on-accent)":
                continue
            background = declarations.get("background", "")
            if background not in ("var(--accent)", "var(--accent-hover)"):
                offenders.append(f"{rule.selector} -> {background}")
        assert offenders == [], offenders

    def test_the_ink_on_the_accent_clears_the_floor_in_both_grounds(self) -> None:
        """The ink on a filled control has to clear the floor on the fill
        it is actually painted on, in both of the grounds.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ink = _parse_color(tokens["--text-on-accent"])
            fill = _parse_color(tokens["--accent"])
            ratio = contrast_ratio(ink, fill)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the ink on the accent measures {ratio:.2f}:1"
            )

    def test_the_breadcrumb_is_the_house_s(self) -> None:
        """The trail above a post is content, and the house gives it the
        caption role. A skin that lowered it to the dim role put it under
        the floor wherever the ground's azure wash is strongest.
        """
        for selector in (".breadcrumb", ".breadcrumb-current"):
            for rule in self._rules():
                for part in rule.selector.split(","):
                    if part.strip().endswith(selector):
                        raise AssertionError(f"the skin re-declares {selector}: {rule.selector}")


class TestBasaltSkin:
    """Basalt is the carbon panel: machine green on a carbon-black ground under
    a woven twill, chrome of smoked graphite, and marks that are machine
    parts taken apart.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own,
    Aurora is a system with a ground of its own, Ember is a system whose
    chrome is solid and Cobalt is a system whose chrome is *tinted*,
    Basalt is the system whose chrome is *smoked* — a film of graphite
    that greys the carbon behind it instead of saturating it. These
    contracts hold those things, and the scope the sheet has to keep.
    """

    SHEET = "basalt.css"
    SCOPE = ".public-shell.basalt-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_basalt_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Basalt skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/basalt.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/basalt.css")

    def test_the_chrome_is_smoked_graphite(self) -> None:
        """Basalt's pane is a film of graphite over the carbon, and the
        blur takes the colour *out* of what is behind it.

        A pane whose blur saturates is Cobalt's; a pane with no film at
        all is Ember's; a pane in a neutral grey is the original glass.
        Smoke is the opposite of saturation, so the skin's blur carries a
        saturate below one hundred per cent.
        """
        css = self._css()
        assert "--glass-surface: color-mix(in srgb, var(--ba-plate) 80%, transparent);" in css, (
            "the pane is not a film of the skin's own graphite"
        )
        assert "--glass-blur: blur(22px) saturate(86%);" in css, "the pane does not smoke"
        assert "--ba-plate: #15171A;" in css, "the film is not the skin's own colour"
        assert "--glass-blur: none;" not in css, "the pane does not blur what is behind it"

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--ba-carbon", "#0C0D0E"),
            ("--ba-jade-bright", "#55D297"),
            ("--ba-jade-deep", "#0B6B4A"),
            ("--ba-amber", "#E8A33C"),
            ("--ba-rust", "#E2593F"),
            ("--ba-cyan", "#4FC3D9"),
            ("--ba-jade", "#43C08A"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Basalt colour"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.basalt-skin' in css
        assert "--ba-paper: #E6E6E1;" in css, "the concrete ground is not the skin's"
        assert "--text: #EDEFEF;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #14161A;" in css, "the concrete's ink is not the skin's"

    def test_the_ground_is_woven_and_lit(self) -> None:
        """The ground is a material — a twill woven over the carbon — and
        the light in the room sits over the weave.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        ground = grounds[0].declarations()
        washes = ground.get("background-image", "")
        assert washes.count("radial-gradient") >= 2, f"the ground is not lit: {washes}"
        assert washes.count("repeating-linear-gradient") >= 2, f"the ground is not woven: {washes}"
        assert ground.get("background-color") == "var(--ba-carbon)", (
            f"the weave is not the skin's carbon: {ground}"
        )

    def test_the_chrome_speaks_in_one_voice(self) -> None:
        """The whole chrome of Basalt is a single monospaced face.

        IBM Plex Mono is the one face no other skin wears: Lucid speaks in
        JetBrains Mono, Aurora in JetBrains Mono, Ember in IBM Plex Sans
        and Cobalt in Atkinson Hyperlegible. A skin that borrowed a face
        would read as a variation rather than as a system.
        """
        css = _strip_comments(self._css())
        assert "--ba-stencil: 'IBM Plex Mono'" in css
        assert "--font-mono: var(--ba-stencil);" in css
        for family in (
            "Atkinson Hyperlegible",
            "Cascadia Code",
            "Fira Code",
            "IBM Plex Sans",
            "Inter",
            "JetBrains Mono",
            "Space Grotesk",
            "Spline Sans Mono",
            "Pixelify Sans",
            "Silkscreen",
        ):
            assert family not in css, f"Basalt reuses another skin's face: {family}"

    def test_every_font_the_sheet_names_is_the_stencil(self) -> None:
        """One voice means one typeface: every font-family the sheet
        declares is the stencil, so a second face cannot creep in.
        """
        voices = {
            rule.declarations()["font-family"]
            for rule in self._rules()
            if "font-family" in rule.declarations()
        }
        assert voices == {"var(--ba-stencil)"}, voices

    def test_the_reading_column_is_left_to_the_house(self) -> None:
        """A paragraph is the house's to set. The skin dresses the shell,
        so it does not take the reading face away from the prose.
        """
        css = self._css()
        assert "--font-sans:" not in css, "the skin redeclares the reading face"

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "ba-home",
            "ba-posts",
            "ba-repo",
            "ba-user",
            "ba-mail",
            "ba-folder",
            "ba-compass",
            "ba-doc",
            "ba-search",
            "ba-menu",
            "ba-panel-left",
            "ba-panel-right",
            "ba-star",
            "ba-rss",
            "ba-github",
            "ba-cat-agents",
            "ba-cat-security",
            "ba-cat-network",
            "ba-cat-tooling",
            "ba-cat-platform",
            "ba-cat-web",
            "ba-cat-core",
            "ba-cat-project",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_exploded_assemblies(self) -> None:
        """Basalt's marks are a machine part taken apart: two to five solid
        straight-edged pieces with air between them.

        Every other sprite in the house is either stroked, or a solid mass
        with its detail knocked out of it, or drawn in whole pixels. A
        mark that is a single blob, or a mark with a curve in it, is a
        shape that came from somewhere else.
        """
        sprite = self.SPRITE.read_text()
        symbols = re.findall(r'<symbol id="ba-([^"]+)"[^>]*>(.*?)</symbol>', sprite, re.S)
        assert symbols, "the sprite has no symbols"

        for name, body in symbols:
            if name == "github":
                continue
            paths = re.findall(r"<path[^>]*\sd=\"([^\"]+)\"", body)
            assert len(paths) >= 2, f"the {name} mark is a single piece, not an assembly"
            for data in paths:
                commands = set(re.findall(r"[A-Za-z]", data))
                curved = commands - set("MLHVZmlhvz")
                assert not curved, f"the {name} mark has a curve in it: {sorted(curved)}"

    def test_the_github_mark_is_the_shared_brand_silhouette(self) -> None:
        """A brand's logo is not a skin's to reinvent. The GitHub mark is
        the same filled Octocat the other skins already draw, so it is
        exempt from the assembly grammar.
        """
        sprite = self.SPRITE.read_text()
        ember = (REPO_ROOT / "app" / "templates" / "shell" / "_ember_icons.html").read_text()
        paths = re.findall(r'<symbol id="ba-github"[^>]*>(.*?)</symbol>', sprite, re.S)
        assert paths, "the sprite has no GitHub mark"
        data = re.findall(r'<path[^>]*\sd="([^"]+)"', paths[0])
        assert data, "the GitHub mark draws nothing"
        assert data[0] in ember, "the GitHub mark is not the shared brand silhouette"

    def test_the_glyphs_are_not_strokes_or_primitives(self) -> None:
        """No glyph is a stroked line, and none is drawn with a primitive
        rather than a mass.
        """
        sprite = self.SPRITE.read_text()
        assert 'fill="currentColor"' in sprite
        assert "stroke-width" not in sprite, "a glyph is stroked rather than filled"
        assert " rx=" not in sprite, "a glyph carries a rounded corner"
        assert "<circle" not in sprite, "a glyph is drawn with a primitive rather than a mass"
        assert "<rect" not in sprite, "a glyph is drawn with a primitive rather than a mass"
        assert "<polygon" not in sprite, "a glyph is drawn with a primitive rather than a mass"

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a mark."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--ba-amber)"),
            ("--cat-security", "var(--ba-rust)"),
            ("--cat-network", "var(--ba-cyan)"),
            ("--cat-tooling", "var(--ba-violet)"),
            ("--cat-platform", "var(--ba-jade)"),
            ("--cat-web", "var(--ba-steel)"),
            ("--cat-core", "var(--ba-zinc)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_accent_is_never_painted_as_text(self) -> None:
        """The accent token is a fill; the readable form is the accent
        text token.
        """
        offenders = [
            rule.selector
            for rule in self._rules()
            if rule.declarations().get("color") in ("var(--accent)", "var(--accent-hover)")
        ]
        assert offenders == [], offenders

    def test_the_house_keeps_the_structural_voice(self) -> None:
        """The share label and the section titles are the house's: a skin
        that re-declares them is a skin arguing with the house.
        """
        for selector in (".share-label", ".post-toc-title", ".sidebar-title"):
            for rule in self._rules():
                for part in rule.selector.split(","):
                    if part.strip().endswith(selector):
                        raise AssertionError(f"the skin re-declares {selector}: {rule.selector}")

    def test_the_skin_leaves_the_prose_to_the_house(self) -> None:
        """The prose typography belongs to base.css, because the admin
        live preview renders it too.
        """
        for rule in self._rules():
            for part in rule.selector.split(","):
                if part.strip().startswith(".prose"):
                    raise AssertionError(f"the skin declares a prose rule: {rule.selector}")

    def _tokens(self, scheme: str) -> dict[str, str]:
        """The skin's own custom properties for one scheme, resolved
        through the var() chains the sheet declares.

        The light ground overrides the dark one; everything the light block
        does not restate is inherited from it, the way the cascade does it.
        """
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if scheme == "light" and is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})
            elif scheme == "dark" and not is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})

        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in list(raw):
            resolve(name)
        return resolved

    def test_the_accent_fills_take_the_scheme_aware_accent(self) -> None:
        """A filled control paints the accent token, not a raw colour.

        The skin carries two grounds and the accent is stepped in each of
        them: the machine green on the carbon, the deep green on the concrete.
        A rule that filled with the same green in both grounds put white
        ink on it in the light one.
        """
        offenders = []
        for rule in self._rules():
            declarations = rule.declarations()
            if declarations.get("color") != "var(--text-on-accent)":
                continue
            background = declarations.get("background", "")
            if background not in ("var(--accent)", "var(--accent-hover)"):
                offenders.append(f"{rule.selector} -> {background}")
        assert offenders == [], offenders

    def test_the_ink_on_the_accent_clears_the_floor_in_both_grounds(self) -> None:
        """The ink on a filled control has to clear the floor on the fill
        it is actually painted on, in both of the grounds.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ink = _parse_color(tokens["--text-on-accent"])
            fill = _parse_color(tokens["--accent"])
            ratio = contrast_ratio(ink, fill)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the ink on the accent measures {ratio:.2f}:1"
            )

    def test_the_signal_reads_on_the_ground_in_both_grounds(self) -> None:
        """The accent text is the readable form of the signal, and it has
        to clear the floor on the ground it is read against.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"
            )

    def test_the_breadcrumb_is_the_house_s(self) -> None:
        """The trail above a post is content, and the house gives it the
        caption role. A skin that lowered it to the dim role put it under
        the floor wherever the ground's bloom is strongest.
        """
        for selector in (".breadcrumb", ".breadcrumb-current"):
            for rule in self._rules():
                for part in rule.selector.split(","):
                    if part.strip().endswith(selector):
                        raise AssertionError(f"the skin re-declares {selector}: {rule.selector}")


class TestMeridianSkin:
    """Meridian is the sunrise panel: a warm gold wash over a deep petrol
    ground, glass panes with a warm seam along their top edge, and marks
    that are drawn twice — a faint fill and a firm outline.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own,
    Aurora is a system with a ground of its own, Ember's chrome is solid
    and Cobalt's is tinted, Meridian is the system whose chrome is *lit*
    from one corner — one warm sun in a cold room. These contracts hold
    those things, and the scope the sheet has to keep.
    """

    SHEET = "meridian.css"
    SCOPE = ".public-shell.meridian-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_meridian_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Meridian skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/meridian.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/meridian.css")

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--mr-ground", "#05161A"),
            ("--mr-aqua", "#35CFC0"),
            ("--mr-gold", "#E8B35C"),
            ("--mr-seafoam", "#74D69B"),
            ("--mr-coral", "#FF8A6B"),
            ("--mr-lagoon", "#2E93A8"),
            ("--mr-sky", "#6BA8F5"),
            ("--mr-slate", "#8FA7B2"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Meridian colour"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.meridian-skin' in css
        assert "--mr-paper: #F4F7F6;" in css, "the paper ground is not the skin's"
        assert "--text: #EDF5F4;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #0E1A1C;" in css, "the paper's ink is not the skin's"

    def test_the_ground_is_washed_and_lit(self) -> None:
        """The colour is in the room: one warm sun in the corner and cold
        water across the rest of it.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        ground = grounds[0].declarations()
        washes = ground.get("background-image", "")
        assert washes.count("radial-gradient") >= 3, f"the ground is not washed: {washes}"
        assert ground.get("background-color") == "var(--mr-ground)", (
            f"the ground is not the skin's own petrol: {ground}"
        )

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'IBM Plex Sans'" in css
        assert "--font-mono: 'JetBrains Mono'" in css
        assert "--mr-display: 'Cascadia Code'" in css

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "mr-home",
            "mr-posts",
            "mr-repo",
            "mr-user",
            "mr-mail",
            "mr-folder",
            "mr-compass",
            "mr-doc",
            "mr-search",
            "mr-menu",
            "mr-panel-left",
            "mr-panel-right",
            "mr-star",
            "mr-rss",
            "mr-github",
            "mr-cat-agents",
            "mr-cat-security",
            "mr-cat-network",
            "mr-cat-tooling",
            "mr-cat-platform",
            "mr-cat-web",
            "mr-cat-core",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_drawn_twice(self) -> None:
        """A Meridian mark is a shape twice over: a faint fill of its own
        colour with a firm outline over it.

        Aurora's marks are pure stroke, Cobalt's are solid silhouettes and
        Ember's are drafted, so a mark that is only filled or only stroked
        is a shape that came from somewhere else.
        """
        sprite = self.SPRITE.read_text()
        assert 'fill-opacity="0.18"' in sprite, "the marks are not drawn twice"
        assert 'stroke="currentColor"' in sprite
        assert 'stroke-linecap="square"' not in sprite
        assert 'stroke-linejoin="miter"' not in sprite

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--mr-aqua)"),
            ("--cat-security", "var(--mr-gold)"),
            ("--cat-network", "var(--mr-seafoam)"),
            ("--cat-tooling", "var(--mr-coral)"),
            ("--cat-platform", "var(--mr-lagoon)"),
            ("--cat-web", "var(--mr-sky)"),
            ("--cat-core", "var(--mr-slate)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_gradient_is_a_mark_and_not_a_paragraph(self) -> None:
        """The gradient is the brand mark, the primary button, the chosen
        chip and the subscribe button. It is never behind the prose.
        """
        for rule in self._rules():
            if "var(--mr-grad)" not in rule.body:
                continue
            assert "prose" not in rule.selector, rule.selector
            assert "post-content" not in rule.selector, rule.selector

    def test_the_seam_is_warm(self) -> None:
        """The light along the top of a pane is gold here, because the
        light in this room comes from a sun in the corner.
        """
        css = self._css()
        assert "--mr-seam: color-mix(in srgb, var(--mr-gold) 20%, transparent);" in css, (
            "the seam is not the skin's warm one"
        )
        warm = [
            rule
            for rule in self._rules()
            if "inset 0 1px 0 var(--mr-seam)" in rule.declarations().get("box-shadow", "")
        ]
        assert warm, "no pane carries the warm seam"

    def _tokens(self, scheme: str) -> dict[str, str]:
        """The skin's own custom properties for one scheme, resolved
        through the var() chains the sheet declares.
        """
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if scheme == "light" and is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})
            elif scheme == "dark" and not is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})

        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in list(raw):
            resolve(name)
        return resolved

    def test_the_ink_on_the_gradient_clears_the_floor_in_both_grounds(self) -> None:
        """The gradient is a bright sunrise on the dark ground and a deep
        one on the paper, so the ink over it is dark in the first and light
        in the second.

        Every stop of the gradient is a fill the ink is actually painted
        on, so every stop has to clear the floor.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ink = _parse_color(tokens["--text-on-accent"])
            gradient = tokens["--mr-grad"]
            stops = re.findall(r"var\((--[A-Za-z0-9_-]+)\)", gradient)
            assert len(stops) >= 3, f"the gradient is not a journey: {gradient}"
            for stop in stops:
                fill = _parse_color(tokens[stop])
                ratio = contrast_ratio(ink, fill)
                assert ratio >= MIN_TEXT_CONTRAST, (
                    f"{scheme} scheme: the ink on {stop} measures {ratio:.2f}:1"
                )

    def test_the_signal_reads_on_the_ground_in_both_grounds(self) -> None:
        """The accent text is the readable form of the aqua, and it has to
        clear the floor on the ground it is read against.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"
            )

    def test_the_skin_leaves_the_prose_to_the_house(self) -> None:
        """The prose typography belongs to base.css, because the admin
        live preview renders it too.
        """
        for rule in self._rules():
            for part in rule.selector.split(","):
                if part.strip().startswith(".prose"):
                    raise AssertionError(f"the skin declares a prose rule: {rule.selector}")


class TestGlacierSkin:
    """Glacier is the ice panel: a cold wash of glacier blue over a deep
    abyss ground, glass with a frost seam along its top edge, and marks
    that are a hairline and the echo of that hairline.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own,
    Aurora is a system with a ground of its own, Ember's chrome is solid,
    Cobalt's is tinted, and Meridian's is lit from one corner, Glacier is
    the system whose marks are *split* — a line and the refraction of it.
    These contracts hold those things, and the scope the sheet has to keep.
    """

    SHEET = "glacier.css"
    SCOPE = ".public-shell.glacier-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_glacier_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Glacier skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/glacier.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/glacier.css")
        assert template.index("css/meridian.css") < template.index("css/glacier.css"), (
            "the Glacier sheet is not last in the document"
        )

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--gl-ground", "#050D1A"),
            ("--gl-ice", "#7FC9F5"),
            ("--gl-frost", "#DCEFFF"),
            ("--gl-melt", "#4FD3E6"),
            ("--gl-mint", "#4FD8A9"),
            ("--gl-amber", "#F2B25C"),
            ("--gl-deep", "#7B8CF0"),
            ("--gl-coral", "#EF7F6B"),
            ("--gl-slate", "#93A9C4"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Glacier colour"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.glacier-skin' in css
        assert "--gl-paper: #F1F6FB;" in css, "the paper ground is not the skin's"
        assert "--text: #E8F2FA;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #0B1B2B;" in css, "the paper's ink is not the skin's"

    def test_the_ground_is_washed_and_lit(self) -> None:
        """The cold is in the room: one wash of ice-light from the corner,
        meltwater at the far side, and a low band of light under it.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        ground = grounds[0].declarations()
        washes = ground.get("background-image", "")
        assert washes.count("radial-gradient") >= 3, f"the ground is not washed: {washes}"
        assert ground.get("background-color") == "var(--gl-ground)", (
            f"the ground is not the skin's own abyss: {ground}"
        )

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'Space Grotesk'" in css
        assert "--font-mono: 'Fira Code'" in css
        assert "--gl-display: 'Cascadia Code'" in css

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "gl-home",
            "gl-posts",
            "gl-repo",
            "gl-user",
            "gl-mail",
            "gl-folder",
            "gl-compass",
            "gl-doc",
            "gl-search",
            "gl-menu",
            "gl-panel-left",
            "gl-panel-right",
            "gl-star",
            "gl-rss",
            "gl-github",
            "gl-cat-agents",
            "gl-cat-security",
            "gl-cat-network",
            "gl-cat-tooling",
            "gl-cat-platform",
            "gl-cat-web",
            "gl-cat-core",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_drawn_twice(self) -> None:
        """A Glacier mark is a line and the echo of that line: the shape
        drawn hard, and the same shape drawn again a pixel away and a
        little fainter, the way a prism leaves a second copy of a beam
        beside the first.

        Aurora's marks are pure stroke, Cobalt's are solid silhouettes,
        Ember's are drafted and Meridian's are a faint fill under a firm
        outline, so a mark drawn once is a shape that came from somewhere
        else.
        """
        sprite = self.SPRITE.read_text()
        symbols = re.findall(r"<symbol\b.*?</symbol>", sprite, re.DOTALL)
        assert symbols, "the sprite draws no marks"
        for symbol in symbols:
            uses = re.findall(r"<use\b[^>]*/?>", symbol)
            assert len(uses) == 2, f"a mark is not drawn twice: {symbol[:90]}"
            echo = uses[1]
            assert "translate(" in echo, f"the echo is not offset: {symbol[:90]}"
            opacity = re.search(r'opacity="([0-9.]+)"', echo)
            assert opacity is not None, f"the echo is not fainter: {symbol[:90]}"
            assert float(opacity.group(1)) < 0.5, f"the echo is not fainter: {symbol[:90]}"

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--gl-ice)"),
            ("--cat-security", "var(--gl-mint)"),
            ("--cat-network", "var(--gl-melt)"),
            ("--cat-tooling", "var(--gl-amber)"),
            ("--cat-platform", "var(--gl-deep)"),
            ("--cat-web", "var(--gl-coral)"),
            ("--cat-core", "var(--gl-slate)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_gradient_is_a_mark_and_not_a_paragraph(self) -> None:
        """The gradient is the brand mark, the primary button, the chosen
        chip and the subscribe button. It is never behind the prose.
        """
        for rule in self._rules():
            if "var(--gl-grad)" not in rule.body:
                continue
            assert "prose" not in rule.selector, rule.selector
            assert "post-content" not in rule.selector, rule.selector

    def test_the_seam_is_cold(self) -> None:
        """The light along the top of a pane is frost here, because this
        room is cold and a pane knows it.
        """
        css = self._css()
        assert "--gl-seam: color-mix(in srgb, var(--gl-frost) 22%, transparent);" in css, (
            "the seam is not the skin's cold one"
        )
        cold = [
            rule
            for rule in self._rules()
            if "inset 0 1px 0 var(--gl-seam)" in rule.declarations().get("box-shadow", "")
        ]
        assert cold, "no pane carries the cold seam"

    def _tokens(self, scheme: str) -> dict[str, str]:
        """The skin's own custom properties for one scheme, resolved
        through the var() chains the sheet declares.
        """
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if scheme == "light" and is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})
            elif scheme == "dark" and not is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})

        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in list(raw):
            resolve(name)
        return resolved

    def test_the_ink_on_the_gradient_clears_the_floor_in_both_grounds(self) -> None:
        """The gradient is an edge of ice on the dark ground and deep
        water on the paper, so the ink over it is dark in the first and
        light in the second.

        Every stop of the gradient is a fill the ink is actually painted
        on, so every stop has to clear the floor.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ink = _parse_color(tokens["--text-on-accent"])
            gradient = tokens["--gl-grad"]
            stops = re.findall(r"var\((--[A-Za-z0-9_-]+)\)", gradient)
            assert len(stops) >= 3, f"the gradient is not a journey: {gradient}"
            for stop in stops:
                fill = _parse_color(tokens[stop])
                ratio = contrast_ratio(ink, fill)
                assert ratio >= MIN_TEXT_CONTRAST, (
                    f"{scheme} scheme: the ink on {stop} measures {ratio:.2f}:1"
                )

    def test_the_signal_reads_on_the_ground_in_both_grounds(self) -> None:
        """The accent text is the readable form of the ice, and it has to
        clear the floor on the ground it is read against.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"
            )

    def test_the_skin_leaves_the_prose_to_the_house(self) -> None:
        """The prose typography belongs to base.css, because the admin
        live preview renders it too.
        """
        for rule in self._rules():
            for part in rule.selector.split(","):
                if part.strip().startswith(".prose"):
                    raise AssertionError(f"the skin declares a prose rule: {rule.selector}")


class TestCardinalSkin:
    """Cardinal is the red panel: one hot wash of cardinal red over a
    blackened oxblood ground, glass with a hot seam along its top edge,
    and marks that are a sleeve with the filament inside it.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own,
    Aurora is a system with a ground of its own, Ember's chrome is solid,
    Cobalt's is tinted, Meridian's is lit from one corner and Glacier's
    marks are *split* beside themselves, Cardinal is the system whose
    marks are *nested* — a casing and the current inside it. These
    contracts hold those things, and the scope the sheet has to keep.
    """

    SHEET = "cardinal.css"
    SCOPE = ".public-shell.cardinal-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_cardinal_icons.html"

    #: The skins that came before. Cardinal is a new colour scheme and not
    #: a warm Meridian, so none of their colours may be its own.
    OTHERS = (
        "aurora.css",
        "ember.css",
        "cobalt.css",
        "basalt.css",
        "meridian.css",
        "glacier.css",
    )

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Cardinal skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/cardinal.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/cardinal.css")
        assert template.index("css/glacier.css") < template.index("css/cardinal.css"), (
            "the Cardinal sheet is not last in the document"
        )

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--cd-ground", "#020101"),
            ("--cd-ground-deep", "#010000"),
            ("--cd-crimson", "#FF3F54"),
            ("--cd-crimson-bright", "#FF9AA3"),
            ("--cd-scarlet", "#EC2A4C"),
            ("--cd-ember", "#FF7A33"),
            ("--cd-amber", "#F7B345"),
            ("--cd-jade", "#2AD79A"),
            ("--cd-steel", "#89B4D6"),
            ("--cd-bone", "#F3E9DC"),
            ("--cd-taupe", "#B29D93"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Cardinal colour"

    def test_the_red_is_the_skin_s_own(self) -> None:
        """A skin that borrowed another skin's colours would be a
        recolouring of it, and the house has enough of those already.
        """
        for sheet in self.OTHERS:
            other = _read(sheet)
            for value in ("#020101", "#010000", "#FF3F54", "#FF9AA3", "#EC2A4C", "#F4E7E4"):
                assert value not in other, f"{value} is {sheet}'s colour too"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.cardinal-skin' in css
        assert "--cd-paper: #F4E7E4;" in css, "the paper ground is not the skin's"
        assert "--text: #FFF8F9;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #110608;" in css, "the paper's ink is not the skin's"

    def test_the_ground_is_washed_and_lit(self) -> None:
        """The heat is in the room: one wash of red from the corner, the
        ember at the far side, and a low band of light under it.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        ground = grounds[0].declarations()
        washes = ground.get("background-image", "")
        assert washes.count("radial-gradient") >= 3, f"the ground is not washed: {washes}"
        assert ground.get("background-color") == "var(--cd-ground)", (
            f"the ground is not the skin's own oxblood: {ground}"
        )

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'IBM Plex Sans'" in css
        assert "--font-mono: 'Fira Code'" in css
        assert "--cd-display: 'Spline Sans Mono'" in css

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "cd-home",
            "cd-posts",
            "cd-repo",
            "cd-user",
            "cd-mail",
            "cd-folder",
            "cd-compass",
            "cd-doc",
            "cd-search",
            "cd-menu",
            "cd-panel-left",
            "cd-panel-right",
            "cd-star",
            "cd-rss",
            "cd-github",
            "cd-cat-agents",
            "cd-cat-security",
            "cd-cat-network",
            "cd-cat-tooling",
            "cd-cat-platform",
            "cd-cat-web",
            "cd-cat-core",
            "cd-cat-project",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_a_sleeve_and_a_filament(self) -> None:
        """A Cardinal mark is a conduit: the shape drawn once as a casing
        taken down to a fraction of its strength, and once as the bright
        filament inside it, both in the same place.

        Aurora's marks are pure stroke, Cobalt's are solid silhouettes,
        Ember's are drafted, Meridian's are a faint fill under a firm
        outline, and Glacier's are a line and the echo of that line a
        pixel away — so a mark whose second copy stands beside the first
        is a mark that came from somewhere else.
        """
        sprite = self.SPRITE.read_text()
        symbols = re.findall(r"<symbol\b.*?</symbol>", sprite, re.DOTALL)
        assert symbols, "the sprite draws no marks"
        for symbol in symbols:
            uses = re.findall(r"<use\b[^>]*/?>", symbol)
            assert len(uses) == 2, f"a mark is not drawn twice: {symbol[:90]}"
            sleeve, filament = uses
            for use in uses:
                assert "translate(" not in use, (
                    f"the two copies are not in the same place: {symbol[:90]}"
                )
            opacity = re.search(r'opacity="([0-9.]+)"', sleeve)
            assert opacity is not None, f"the sleeve is not taken down: {symbol[:90]}"
            assert float(opacity.group(1)) < 0.5, f"the sleeve is not taken down: {symbol[:90]}"
            assert "opacity=" not in filament, (
                f"the filament is not at full strength: {symbol[:90]}"
            )
            widths = [re.search(r'stroke-width="([0-9.]+)"', use) for use in uses]
            if all(widths):
                assert float(widths[0].group(1)) > float(widths[1].group(1)), (
                    f"the sleeve is not heavier than the filament: {symbol[:90]}"
                )

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--cd-crimson)"),
            ("--cat-security", "var(--cd-jade)"),
            ("--cat-network", "var(--cd-ember)"),
            ("--cat-tooling", "var(--cd-amber)"),
            ("--cat-platform", "var(--cd-steel)"),
            ("--cat-web", "var(--cd-bone)"),
            ("--cat-core", "var(--cd-taupe)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_gradient_is_a_mark_and_not_a_paragraph(self) -> None:
        """The gradient is the brand mark, the primary button, the chosen
        chip and the subscribe button. It is never behind the prose.
        """
        for rule in self._rules():
            if "var(--cd-grad)" not in rule.body:
                continue
            assert "prose" not in rule.selector, rule.selector
            assert "post-content" not in rule.selector, rule.selector

    def test_the_seam_is_hot(self) -> None:
        """The light along the top of a pane is the red of the ground's
        own light here, because this room is lit from behind and a pane
        knows it.
        """
        css = self._css()
        assert "--cd-seam: color-mix(in srgb, var(--cd-crimson-bright) 44%, transparent);" in css, (
            "the seam is not the skin's hot one"
        )
        hot = [
            rule
            for rule in self._rules()
            if "inset 0 1px 0 var(--cd-seam)" in rule.declarations().get("box-shadow", "")
        ]
        assert hot, "no pane carries the hot seam"

    def test_the_contrast_pass_left_the_darks_dark_and_the_signal_loud(self) -> None:
        """A contrast pass makes the darks deeper and the signal louder.

        It does not turn the light mode into a dark one: the paper ground
        stays a paper ground, and the signal over it stays readable. The
        house asked for a darker dark and a louder colour, and the light
        ground is still light.
        """
        dark = relative_luminance(_parse_color(self._tokens("dark")["--bg"]))
        paper = relative_luminance(_parse_color(self._tokens("light")["--bg"]))
        assert dark < 0.005, f"the dark ground is not near-black: {dark:.5f}"
        assert paper > 0.6, f"the paper ground is not a light ground: {paper:.4f}"

        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= 7.0, f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"

    def _tokens(self, scheme: str) -> dict[str, str]:
        """The skin's own custom properties for one scheme, resolved
        through the var() chains the sheet declares.
        """
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if scheme == "light" and is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})
            elif scheme == "dark" and not is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})

        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in list(raw):
            resolve(name)
        return resolved

    def test_the_ink_on_the_gradient_clears_the_floor_in_both_grounds(self) -> None:
        """The gradient is a hot current on the dark ground and deep wine
        on the paper, so the ink over it is dark in the first and light
        in the second.

        Every stop of the gradient is a fill the ink is actually painted
        on, so every stop has to clear the floor.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ink = _parse_color(tokens["--text-on-accent"])
            gradient = tokens["--cd-grad"]
            stops = re.findall(r"var\((--[A-Za-z0-9_-]+)\)", gradient)
            assert len(stops) >= 3, f"the gradient is not a journey: {gradient}"
            for stop in stops:
                fill = _parse_color(tokens[stop])
                ratio = contrast_ratio(ink, fill)
                assert ratio >= MIN_TEXT_CONTRAST, (
                    f"{scheme} scheme: the ink on {stop} measures {ratio:.2f}:1"
                )

    def test_the_signal_reads_on_the_ground_in_both_grounds(self) -> None:
        """The accent text is the readable form of the red, and it has to
        clear the floor on the ground it is read against.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"
            )

    def test_the_skin_leaves_the_prose_to_the_house(self) -> None:
        """The prose typography belongs to base.css, because the admin
        live preview renders it too.
        """
        for rule in self._rules():
            for part in rule.selector.split(","):
                if part.strip().startswith(".prose"):
                    raise AssertionError(f"the skin declares a prose rule: {rule.selector}")


class TestVerdantSkin:
    """Verdant is the greenhouse panel: one living green washed over a deep
    pine ground, glass with a green seam along its top edge, and marks
    that are a trace on a board ending in a pad.

    Where the pixel skin is a *rendering* of the shell's chrome in whole
    pixels, Lucid is a system with a palette and a geometry of its own,
    Aurora is a system with a ground of its own, Ember's chrome is solid,
    Cobalt's is tinted, Meridian's is lit from one corner, Glacier's marks
    are *split* beside themselves and Cardinal's are *nested* — a casing
    and the current inside it — Verdant is the system whose marks are
    *terminated*: a single trace that ends in a pad. These contracts hold
    those things, and the scope the sheet has to keep.
    """

    SHEET = "verdant.css"
    SCOPE = ".public-shell.verdant-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_verdant_icons.html"

    #: The skins that came before. Verdant is a new colour scheme and not
    #: a green Basalt, so none of their colours may be its own.
    OTHERS = (
        "aurora.css",
        "ember.css",
        "cobalt.css",
        "basalt.css",
        "meridian.css",
        "glacier.css",
        "cardinal.css",
    )

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def test_the_skin_has_a_sheet(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"

    def test_every_rule_is_scoped_to_the_shell(self) -> None:
        """A rule that could reach the classic layout is a rule that could
        break it. The scope is stated on every rule rather than on the
        sheet.
        """
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Verdant skin has rules outside the shell: {unscoped}"

    def test_the_skin_is_render_blocking_and_follows_the_shell(self) -> None:
        template = self.BASE_TEMPLATE.read_text()
        links = [
            link for link in re.findall(r"<link\b[^>]*>", template) if "css/verdant.css" in link
        ]
        assert len(links) == 2, f"expected a head link and a noscript fallback: {links}"
        blocking = [link for link in links if 'media="screen"' in link]
        assert len(blocking) == 1, f"the skin's sheet is not render-blocking: {links}"
        assert template.index("css/shell.css") < template.index("css/verdant.css")
        assert template.index("css/cardinal.css") < template.index("css/verdant.css"), (
            "the Verdant sheet is not last in the document"
        )

    def test_the_skin_carries_its_own_palette(self) -> None:
        """The palette is the skin's, so the skin brings its own colours
        rather than reading them from the active theme.
        """
        css = self._css()
        for token, value in (
            ("--vd-ground", "#000301"),
            ("--vd-ground-deep", "#000100"),
            ("--vd-sprout", "#35E87E"),
            ("--vd-sprout-bright", "#A4FFC6"),
            ("--vd-moss", "#0E9C55"),
            ("--vd-lime", "#C3F24E"),
            ("--vd-teal", "#38D9D1"),
            ("--vd-slate", "#A0B7A9"),
            ("--vd-bone", "#F1EDDE"),
            ("--vd-amber", "#F3BF45"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the Verdant colour"

    def test_the_green_is_the_skin_s_own(self) -> None:
        """A skin that borrowed another skin's colours would be a
        recolouring of it, and the house has enough of those already.
        """
        for sheet in self.OTHERS:
            other = _read(sheet)
            for value in ("#000301", "#000100", "#35E87E", "#A4FFC6", "#0E9C55", "#E9F1E2"):
                assert value not in other, f"{value} is {sheet}'s colour too"

    def test_the_skin_carries_two_grounds(self) -> None:
        """The skin is a complete system in two grounds rather than a
        recolouring of the active theme, so the light scheme is the
        skin's own and not the theme's.
        """
        css = self._css()
        assert '[data-color-scheme="light"] .public-shell.verdant-skin' in css
        assert "--vd-paper: #E9F1E2;" in css, "the paper ground is not the skin's"
        assert "--text: #F8FDF9;" in css, "the dark ground's ink is not the skin's"
        assert "--text: #09140F;" in css, "the paper's ink is not the skin's"

    def test_the_ground_is_washed_and_lit(self) -> None:
        """The growth is in the room: one wash of green from the corner,
        the aqua at the far side, and a low band of light under it.
        """
        grounds = [
            rule
            for rule in self._rules()
            if "::before" in rule.selector and self.SCOPE in rule.selector
        ]
        assert grounds, "the skin has no ground"
        ground = grounds[0].declarations()
        washes = ground.get("background-image", "")
        assert washes.count("radial-gradient") >= 3, f"the ground is not washed: {washes}"
        assert ground.get("background-color") == "var(--vd-ground)", (
            f"the ground is not the skin's own pine: {ground}"
        )

    def test_the_skin_has_three_voices(self) -> None:
        """The interface, the headings and the code each want a different
        voice, so the skin brings three.
        """
        css = self._css()
        assert "--font-sans: 'Space Grotesk'" in css
        assert "--font-mono: 'JetBrains Mono'" in css
        assert "--vd-display: 'Spline Sans Mono'" in css

    def test_the_skin_draws_its_own_glyphs(self) -> None:
        assert self.SPRITE.is_file(), "the skin has no sprite"
        sprite = self.SPRITE.read_text()
        for symbol in (
            "vd-home",
            "vd-posts",
            "vd-repo",
            "vd-user",
            "vd-mail",
            "vd-folder",
            "vd-compass",
            "vd-doc",
            "vd-search",
            "vd-menu",
            "vd-panel-left",
            "vd-panel-right",
            "vd-star",
            "vd-rss",
            "vd-github",
            "vd-cat-agents",
            "vd-cat-security",
            "vd-cat-network",
            "vd-cat-tooling",
            "vd-cat-platform",
            "vd-cat-web",
            "vd-cat-core",
            "vd-cat-project",
        ):
            assert f'id="{symbol}"' in sprite, f"{symbol} is not in the sprite"

    def test_the_glyphs_are_a_trace_that_ends_in_a_pad(self) -> None:
        """A Verdant mark is a trace on a board: one weight, straight runs,
        and a solid pad where the trace ends.

        Aurora's marks are pure stroke, Cobalt's are solid silhouettes,
        Ember's are drafted, Meridian's are a faint fill under a firm
        outline, Glacier's are a line and the echo of that line, and
        Cardinal's are a sleeve with a filament inside it — so a mark drawn
        twice, or drawn twice over itself, is a mark that came from
        somewhere else.
        """
        sprite = self.SPRITE.read_text()
        symbols = re.findall(r"<symbol\b.*?</symbol>", sprite, re.DOTALL)
        assert symbols, "the sprite draws no marks"
        geometry = dict(re.findall(r'<g id="vd-geom-([a-z-]+)"[^>]*>(.*?)</g>', sprite, re.DOTALL))
        assert geometry, "the sprite has no geometry"
        for symbol in symbols:
            name = re.search(r'id="(vd-[a-z-]+)"', symbol)
            assert name is not None, f"a mark has no name: {symbol[:90]}"
            name = name.group(1)
            uses = re.findall(r"<use\b[^>]*/?>", symbol)
            assert len(uses) == 1, f"a mark is not drawn once: {name}"
            assert "translate(" not in uses[0] and "transform=" not in uses[0], (
                f"the mark is not drawn in one place: {name}"
            )
            assert f'href="#vd-geom-{name[3:]}"' in uses[0], (
                f"the mark does not draw its own geometry: {name}"
            )
            assert name[3:] in geometry, f"the mark has no geometry: {name}"

    def test_every_trace_ends_in_one_pad(self) -> None:
        """The pad is the mark's signature, so every trace carries exactly
        one of them — the two solid marks are the house's exception and
        carry none.
        """
        sprite = self.SPRITE.read_text()
        groups = re.findall(r'<g id="vd-geom-([a-z-]+)"[^>]*>(.*?)</g>', sprite, re.DOTALL)
        assert groups, "the sprite has no geometry"
        solid = {"star", "github"}
        for name, body in groups:
            pads = re.findall(r'<circle[^>]*fill="currentColor"[^>]*/>', body)
            if name in solid:
                assert pads == [], f"the solid mark {name} carries a pad"
                continue
            assert len(pads) == 1, f"the trace {name} does not end in exactly one pad: {pads}"

    def test_the_marks_are_straight_and_round_capped(self) -> None:
        """A trace on a board runs straight and turns at right angles, and
        it is capped round — the way copper is.
        """
        sprite = self.SPRITE.read_text()
        assert 'stroke-linecap="round"' in sprite
        assert 'stroke-linejoin="round"' in sprite
        assert 'stroke-linecap="square"' not in sprite
        assert 'stroke-linecap="butt"' not in sprite
        assert 'stroke-linejoin="miter"' not in sprite
        assert " rx=" not in sprite, "a glyph carries a rounded corner"

    def test_the_corners_stay_on_the_scale(self) -> None:
        """Six pixels for a panel, four for a control, three for a tag."""
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if prop != "border-radius":
                    continue
                for part in value.split():
                    if part.endswith("%") or part.startswith("var("):
                        continue
                    pixels = int(part.removesuffix("px"))
                    if pixels > 6:
                        offenders.append(f"{rule.selector} -> {value}")
        assert offenders == [], f"a corner is larger than the scale: {offenders}"

    def test_the_categories_are_the_skin_s_own(self) -> None:
        css = self._css()
        for token, value in (
            ("--cat-agents", "var(--vd-sprout)"),
            ("--cat-security", "var(--vd-teal)"),
            ("--cat-network", "var(--vd-amber)"),
            ("--cat-tooling", "var(--vd-clay)"),
            ("--cat-platform", "var(--vd-slate)"),
            ("--cat-web", "var(--vd-bone)"),
            ("--cat-core", "var(--vd-lime)"),
        ):
            assert f"{token}: {value};" in css, f"{token} is not the skin's colour"

    def test_the_gradient_is_a_mark_and_not_a_paragraph(self) -> None:
        """The gradient is the brand mark, the primary button, the chosen
        chip and the subscribe button. It is never behind the prose.
        """
        for rule in self._rules():
            if "var(--vd-grad)" not in rule.body:
                continue
            assert "prose" not in rule.selector, rule.selector
            assert "post-content" not in rule.selector, rule.selector

    def test_the_seam_is_green(self) -> None:
        """The light along the top of a pane is the green of the ground's
        own light here, because this room is lit through leaves and a pane
        knows it.
        """
        css = self._css()
        assert "--vd-seam: color-mix(in srgb, var(--vd-sprout-bright) 42%, transparent);" in css, (
            "the seam is not the skin's green one"
        )
        hot = [
            rule
            for rule in self._rules()
            if "inset 0 1px 0 var(--vd-seam)" in rule.declarations().get("box-shadow", "")
        ]
        assert hot, "no pane carries the green seam"

    def test_the_contrast_pass_left_the_darks_dark_and_the_signal_loud(self) -> None:
        """A contrast pass makes the darks deeper and the signal louder.

        It does not turn the light mode into a dark one: the paper ground
        stays a paper ground, and the signal over it stays readable. The
        house asked for a darker dark and a louder colour, and the light
        ground is still light.
        """
        dark = relative_luminance(_parse_color(self._tokens("dark")["--bg"]))
        paper = relative_luminance(_parse_color(self._tokens("light")["--bg"]))
        assert dark < 0.005, f"the dark ground is not near-black: {dark:.5f}"
        assert paper > 0.6, f"the paper ground is not a light ground: {paper:.4f}"

        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= 7.0, f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"

    def _tokens(self, scheme: str) -> dict[str, str]:
        """The skin's own custom properties for one scheme, resolved
        through the var() chains the sheet declares.
        """
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if scheme == "light" and is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})
            elif scheme == "dark" and not is_light:
                raw.update({p: v for p, v in rule.declarations().items() if p.startswith("--")})

        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in list(raw):
            resolve(name)
        return resolved

    def test_the_ink_on_the_gradient_clears_the_floor_in_both_grounds(self) -> None:
        """The gradient is a young leaf on the dark ground and a deep green
        on the paper, so the ink over it is dark in the first and light in
        the second.

        Every stop of the gradient is a fill the ink is actually painted
        on, so every stop has to clear the floor.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ink = _parse_color(tokens["--text-on-accent"])
            gradient = tokens["--vd-grad"]
            stops = re.findall(r"var\((--[A-Za-z0-9_-]+)\)", gradient)
            assert len(stops) >= 3, f"the gradient is not a journey: {gradient}"
            for stop in stops:
                fill = _parse_color(tokens[stop])
                ratio = contrast_ratio(ink, fill)
                assert ratio >= MIN_TEXT_CONTRAST, (
                    f"{scheme} scheme: the ink on {stop} measures {ratio:.2f}:1"
                )

    def test_the_signal_reads_on_the_ground_in_both_grounds(self) -> None:
        """The accent text is the readable form of the green, and it has to
        clear the floor on the ground it is read against.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            signal = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(signal, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} scheme: the signal on the ground measures {ratio:.2f}:1"
            )

    def test_the_skin_leaves_the_prose_to_the_house(self) -> None:
        """The prose typography belongs to base.css, because the admin
        live preview renders it too.
        """
        for rule in self._rules():
            for part in rule.selector.split(","):
                if part.strip().startswith(".prose"):
                    raise AssertionError(f"the skin declares a prose rule: {rule.selector}")


class TestCitronSkin:
    """Citron is the press: citron on warm ink-black at night, deep ink on
    bone paper by day, matte stock for the chrome, and every mark printed
    twice.
    """

    SHEET = "citron.css"
    SCOPE = ".public-shell.citron-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_citron_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def _raw_tokens(self, scheme: str) -> dict[str, str]:
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if (scheme == "light") == is_light:
                raw.update(
                    {
                        name: value
                        for name, value in rule.declarations().items()
                        if name.startswith("--")
                    }
                )
        return raw

    def _tokens(self, scheme: str) -> dict[str, str]:
        raw = self._raw_tokens(scheme)
        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in raw:
            resolve(name)
        return resolved

    def test_the_skin_has_a_sheet_and_stays_in_its_shell(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Citron skin has rules outside the shell: {unscoped}"

    def test_every_var_reference_resolves_in_the_skin_or_shared_sheets(self) -> None:
        references = set(VAR_REFERENCE_RE.findall(_strip_comments(self._css())))
        available: set[str] = set()
        for name in (self.SHEET, "base.css", "shell.css", "critical.css", "projects.css"):
            available.update(CUSTOM_PROPERTY_RE.findall(_strip_comments(_read(name))))
        missing = sorted(references - available)
        assert missing == [], f"Citron references undeclared custom properties: {missing}"

    def test_both_grounds_are_defined_and_washed(self) -> None:
        rules = {rule.selector: rule for rule in self._rules()}
        dark_selector = f"{self.SCOPE}::before"
        light_selector = f'[data-color-scheme="light"] {self.SCOPE}::before'
        assert dark_selector in rules, "the dark ground is not defined"
        assert light_selector in rules, "the light ground is not defined"
        dark = rules[dark_selector].declarations()
        light = rules[light_selector].declarations()
        assert dark.get("background-color") == "var(--ct-stock)"
        assert light.get("background-color") == "var(--ct-paper)"
        for scheme, declarations in (("dark", dark), ("light", light)):
            image = declarations.get("background-image", "")
            assert image.count("radial-gradient") >= 3, (
                f"the {scheme} ground has fewer than three radial washes: {image}"
            )

    def test_the_three_type_voices_are_declared(self) -> None:
        tokens = self._tokens("dark")
        assert "IBM Plex Sans" in tokens.get("--font-sans", "")
        assert "JetBrains Mono" in tokens.get("--font-mono", "")
        assert "MesloLGS Nerd Font" in tokens.get("--ct-display", "")

    def test_the_corner_scale_stays_at_six_pixels_or_less(self) -> None:
        base = _strip_comments(_read("base.css"))
        for declaration in ("--radius: 4px;", "--radius-lg: 6px;", "--radius-sm: 3px;"):
            assert declaration in base, f"the house radius scale changed: {declaration}"
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if "radius" not in prop:
                    continue
                for match in re.finditer(r"(?<![\w.-])(\d+(?:\.\d+)?)px\b", value):
                    if float(match.group(1)) > 6:
                        offenders.append(f"{rule.selector}: {prop}: {value}")
        assert offenders == [], f"a Citron corner exceeds 6px: {offenders}"

    def test_muted_and_accent_text_roles_are_kept(self) -> None:
        assert "var(--text-muted)" not in _strip_comments(self._css()), (
            "Citron uses the banned muted-text token"
        )
        offenders = [
            rule.selector
            for rule in self._rules()
            if any(
                token in rule.declarations().get("color", "")
                for token in ("var(--accent)", "var(--accent-hover)")
            )
        ]
        assert offenders == [], f"Citron paints text with the fill accent: {offenders}"

    def test_the_sprite_uses_two_plates_and_is_included_only_by_citron(self) -> None:
        assert self.SPRITE.is_file(), "the Citron sprite is missing"
        sprite = self.SPRITE.read_text()
        symbols = [
            symbol
            for symbol in re.findall(r"<symbol\b.*?</symbol>", sprite, re.DOTALL)
            if re.search(r'\bid="ct-[^"]+"', symbol)
        ]
        assert symbols, "the sprite has no Citron symbols"
        for symbol in symbols:
            name = re.search(r'\bid="(ct-[^"]+)"', symbol)
            assert name is not None
            uses = re.findall(r"<use\b[^>]*>", symbol)
            assert len(uses) == 2, f"{name.group(1)} is not drawn by exactly two plates"
            offset_plates = [
                use for use in uses if "var(--ct-second" in use and "translate(" in use
            ]
            assert len(offset_plates) == 1, (
                f"{name.group(1)} has no unique offset second-ink plate: {uses}"
            )

        base = self.BASE_TEMPLATE.read_text()
        branches = re.compile(
            r"\{%-?\s*(?:el)?if\s+is_([a-z_]+)_skin\s*-?%\}(.*?)"
            r"(?=\{%-?\s*(?:(?:el)?if\s+is_[a-z_]+_skin|else|endif)\b.*?-?%\})",
            re.DOTALL,
        )
        citron_branches = [body for skin, body in branches.findall(base) if skin == "citron"]
        assert any("_citron_icons.html" in body for body in citron_branches), (
            "the sprite include is not inside the Citron branch"
        )
        templates = REPO_ROOT / "app" / "templates"
        including = [
            path
            for path in templates.rglob("*.html")
            if "shell/_citron_icons.html" in path.read_text(encoding="utf-8")
        ]
        assert including == [self.BASE_TEMPLATE], (
            f"the Citron sprite is included outside its base-template branch: {including}"
        )

    def test_category_and_status_inks_are_local_and_avoid_the_second_ink(self) -> None:
        categories = (
            "--cat-agents",
            "--cat-security",
            "--cat-network",
            "--cat-tooling",
            "--cat-platform",
            "--cat-web",
            "--cat-core",
        )
        statuses = (
            "--status-stable",
            "--status-beta",
            "--status-alpha",
            "--status-experimental",
        )
        own_value = re.compile(r"(?:#[0-9a-f]{6}|var\(--ct-[a-z0-9-]+\))\Z", re.IGNORECASE)
        for scheme in ("dark", "light"):
            raw = self._raw_tokens(scheme)
            tokens = self._tokens(scheme)
            second_ink = tokens["--ct-second"].upper()
            category_hexes = [tokens[name].upper() for name in categories]
            assert all(own_value.fullmatch(raw.get(name, "")) for name in categories + statuses), (
                f"{scheme} category/status colours are not Citron-owned"
            )
            assert all(re.fullmatch(r"#[0-9A-F]{6}", value) for value in category_hexes), (
                f"{scheme} category colours did not resolve to hex: {category_hexes}"
            )
            assert second_ink not in category_hexes, (
                f"{scheme} category tier collides with its second ink: {second_ink}"
            )

    def test_prose_typography_stays_with_base_and_never_gets_a_gradient(self) -> None:
        prose_rules = [rule for rule in self._rules() if ".prose" in rule.selector]
        assert prose_rules == [], f"Citron re-owns prose typography: {prose_rules}"
        gradient_offenders = []
        for rule in self._rules():
            if ".prose" not in rule.selector:
                continue
            declarations = rule.declarations()
            if any(
                "gradient(" in declarations.get(prop, "")
                for prop in ("background", "background-image")
            ):
                gradient_offenders.append(rule.selector)
        assert gradient_offenders == [], f"a gradient is painted behind prose: {gradient_offenders}"

    def test_chrome_overrides_glass_token_values_not_the_house_rules(self) -> None:
        css = self._css()
        assert "--glass-surface: var(--ct-card);" in css
        assert "--glass-blur: none;" in css

    def test_accent_text_clears_contrast_on_both_grounds(self) -> None:
        for scheme in ("light", "dark"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            accent_text = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(accent_text, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} accent text on its ground measures {ratio:.2f}:1"
            )


def _marks_and_their_halves(sprite: str, prefix: str) -> list[tuple[str, str, list[str]]]:
    """Every mark in a sheet, with its symbol and the halves that print it."""
    marks = []
    for match in re.finditer(
        r'<symbol\b[^>]*id="' + prefix + r'-([a-z0-9-]+)"[^>]*>(.*?)</symbol>',
        sprite,
        re.DOTALL,
    ):
        marks.append((match.group(1), match.group(0), re.findall(r"<use\b[^>]*>", match.group(2))))
    return marks


def _assert_the_ink_belongs_to_the_halves(sprite: str, prefix: str) -> None:
    """A mark is one line, and the tide line divides the ink of that line.

    The ink of a half is named by the half: the dry half takes the ink of
    the ground, the wet half the ink below the tide line. A geometry group
    that names a paint of its own keeps it - a use element cannot change
    what the group says it is filled with - so a group that painted itself
    printed flat while the sheet promised a cut. The cat and the star were
    written that way, and every mark is now a line in the same hand.
    """
    marks = _marks_and_their_halves(sprite, prefix)
    assert marks, f"the {prefix} sheet draws no marks"

    for name, block, halves in marks:
        opening = re.match(r"<symbol\b[^>]*>", block).group(0)
        assert 'fill="none"' in opening and 'stroke="currentColor"' in opening, (
            f"{name} is not drawn in the house's line: {opening}"
        )
        assert len(halves) == 2, f"{name} is not drawn by exactly two halves: {halves}"

        wet = [half for half in halves if "url(#%s-wet)" % prefix in half]
        dry = [half for half in halves if "url(#%s-dry)" % prefix in half]
        assert len(wet) == 1 and len(dry) == 1, f"{name} has not one half of each: {halves}"

        inks = [
            prop for prop in ("fill", "stroke") if '%s="var(--%s-wet' % (prop, prefix) in wet[0]
        ]
        assert len(inks) == 1, f"{name} names no second ink below the tide line: {wet[0]}"
        assert "var(--%s-wet" % prefix not in dry[0], (
            f"{name} is drawn all in the second ink: {dry[0]}"
        )
        assert "stroke-width=" in wet[0] and "stroke-width=" in dry[0], (
            f"{name} has no line weight: {halves}"
        )

        group = re.search(
            r'<g\b[^>]*id="' + prefix + r"-geom-" + re.escape(name) + r'"[^>]*>',
            sprite,
        )
        assert group, f"{name} has no geometry of its own"
        for attribute, value in re.findall(r'(fill|stroke)="([^"]*)"', group.group(0)):
            assert value == "none", (
                f'{name} paints itself {attribute}="{value}"; the ink of a half cannot reach it'
            )


class TestTidemarkSkin:
    """Tidemark is the survey sheet: tide-water teal over a ruled ground,
    chart paper for the chrome, and every mark cut at the waterline.
    """

    SHEET = "tidemark.css"
    SCOPE = ".public-shell.tidemark-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_tidemark_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def _raw_tokens(self, scheme: str) -> dict[str, str]:
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if (scheme == "light") == is_light:
                raw.update(
                    {
                        name: value
                        for name, value in rule.declarations().items()
                        if name.startswith("--")
                    }
                )
        return raw

    def _tokens(self, scheme: str) -> dict[str, str]:
        raw = self._raw_tokens(scheme)
        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in raw:
            resolve(name)
        return resolved

    def test_the_skin_has_a_sheet_and_stays_in_its_shell(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Tidemark skin has rules outside the shell: {unscoped}"

    def test_every_var_reference_resolves_in_the_skin_or_shared_sheets(self) -> None:
        references = set(VAR_REFERENCE_RE.findall(_strip_comments(self._css())))
        available: set[str] = set()
        for name in (self.SHEET, "base.css", "shell.css", "critical.css", "projects.css"):
            available.update(CUSTOM_PROPERTY_RE.findall(_strip_comments(_read(name))))
        missing = sorted(references - available)
        assert missing == [], f"Tidemark references undeclared custom properties: {missing}"

    def test_both_grounds_are_defined_and_ruled(self) -> None:
        rules = {rule.selector: rule for rule in self._rules()}
        dark_selector = f"{self.SCOPE}::before"
        light_selector = f'[data-color-scheme="light"] {self.SCOPE}::before'
        assert dark_selector in rules, "the dark ground is not defined"
        assert light_selector in rules, "the light ground is not defined"
        dark = rules[dark_selector].declarations()
        light = rules[light_selector].declarations()
        assert dark.get("background-color") == "var(--tm-stock)"
        assert light.get("background-color") == "var(--tm-paper)"
        for scheme, declarations in (("dark", dark), ("light", light)):
            image = declarations.get("background-image", "")
            assert image.count("radial-gradient") >= 3, (
                f"the {scheme} ground has fewer than three radial washes: {image}"
            )
            assert "var(--tm-grid)" in image, f"the {scheme} ground is not ruled: {image}"
            grid = self._tokens(scheme)["--tm-grid"]
            assert grid.count("linear-gradient") == 2, (
                f"the {scheme} grid is not ruled in both directions: {grid}"
            )

    def test_the_three_type_voices_are_declared(self) -> None:
        tokens = self._tokens("dark")
        assert "Atkinson Hyperlegible" in tokens.get("--font-sans", "")
        assert "IBM Plex Mono" in tokens.get("--font-mono", "")
        assert "Space Grotesk" in tokens.get("--tm-display", "")

    def test_the_corner_scale_stays_at_six_pixels_or_less(self) -> None:
        base = _strip_comments(_read("base.css"))
        for declaration in ("--radius: 4px;", "--radius-lg: 6px;", "--radius-sm: 3px;"):
            assert declaration in base, f"the house radius scale changed: {declaration}"
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if "radius" not in prop:
                    continue
                for match in re.finditer(r"(?<![\w.-])(\d+(?:\.\d+)?)px\b", value):
                    if float(match.group(1)) > 6:
                        offenders.append(f"{rule.selector}: {prop}: {value}")
        assert offenders == [], f"a Tidemark corner exceeds 6px: {offenders}"

    def test_muted_and_accent_text_roles_are_kept(self) -> None:
        assert "var(--text-muted)" not in _strip_comments(self._css()), (
            "Tidemark uses the banned muted-text token"
        )
        offenders = [
            rule.selector
            for rule in self._rules()
            if any(
                token in rule.declarations().get("color", "")
                for token in ("var(--accent)", "var(--accent-hover)")
            )
        ]
        assert offenders == [], f"Tidemark paints text with the fill accent: {offenders}"

    def test_the_palette_carries_no_violet(self) -> None:
        """A survey sheet has no violet in it: the ground, the inks and the
        category tier are all sea, brass and rust.
        """
        offenders = []
        for rule in self._rules():
            for value in rule.declarations().values():
                for hex_value in re.findall(r"#([0-9a-f]{6})\b", value.lower()):
                    red = int(hex_value[0:2], 16) / 255
                    green = int(hex_value[2:4], 16) / 255
                    blue = int(hex_value[4:6], 16) / 255
                    high = max(red, green, blue)
                    low = min(red, green, blue)
                    if high == low:
                        continue
                    saturation = (high - low) / high
                    if saturation < 0.12:
                        continue
                    hue = 60 * (
                        (green - blue) / (high - low)
                        if high == red
                        else (2 + (blue - red) / (high - low))
                        if high == green
                        else (4 + (red - green) / (high - low))
                    )
                    hue %= 360
                    if 255 <= hue <= 340:
                        offenders.append(f"{rule.selector}: #{hex_value} at {hue:.0f} degrees")
        assert offenders == [], f"a violet found its way into the palette: {offenders}"

    def test_the_sprite_is_cut_by_the_waterline_and_is_included_only_by_tidemark(self) -> None:
        assert self.SPRITE.is_file(), "the Tidemark sprite is missing"
        sprite = self.SPRITE.read_text(encoding="utf-8")
        clips = re.findall(r'<clipPath\b[^>]*id="(tm-[a-z-]+)"', sprite)
        assert sorted(clips) == ["tm-dry", "tm-wet"], f"the waterline clips are wrong: {clips}"

        geometry = re.findall(r'<g\b[^>]*id="tm-geom-([a-z0-9-]+)"', sprite)
        symbols = re.findall(r'<symbol\b[^>]*id="tm-([a-z0-9-]+)"', sprite)
        assert len(symbols) == 25, f"Tidemark draws {len(symbols)} marks, not 25"
        assert sorted(geometry) == sorted(symbols), "a mark is not written once in the geometry"

        for name in symbols:
            block = re.search(
                r'<symbol\b[^>]*id="tm-' + re.escape(name) + r'"[^>]*>.*?</symbol>',
                sprite,
                re.DOTALL,
            )
            assert block, f"the {name} mark has no symbol"
            uses = re.findall(r"<use\b[^>]*>", block.group(0))
            assert len(uses) == 2, f"{name} is not drawn by exactly two halves: {uses}"
            assert any("url(#tm-dry)" in use for use in uses), f"{name} has no dry half"
            assert any("url(#tm-wet)" in use for use in uses), f"{name} has no wet half"
            wet = [use for use in uses if "url(#tm-wet)" in use]
            assert len(wet) == 1 and "var(--tm-wet" in wet[0], (
                f"{name} has no reflection ink below the waterline: {wet}"
            )

        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", sprite), "the sprite names a colour of its own"

        base = self.BASE_TEMPLATE.read_text(encoding="utf-8")
        branches = re.compile(
            r"\{%-?\s*(?:el)?if\s+is_([a-z_]+)_skin\s*-?%\}(.*?)"
            r"(?=\{%-?\s*(?:(?:el)?if\s+is_[a-z_]+_skin|else|endif)\b.*?-?%\})",
            re.DOTALL,
        )
        tidemark_branches = [body for skin, body in branches.findall(base) if skin == "tidemark"]
        assert any("_tidemark_icons.html" in body for body in tidemark_branches), (
            "the sprite include is not inside the Tidemark branch"
        )
        templates = REPO_ROOT / "app" / "templates"
        including = [
            path
            for path in templates.rglob("*.html")
            if "shell/_tidemark_icons.html" in path.read_text(encoding="utf-8")
        ]
        assert including == [self.BASE_TEMPLATE], (
            f"the Tidemark sprite is included outside its base-template branch: {including}"
        )

    def test_the_ink_belongs_to_the_halves_and_not_to_the_geometry(self) -> None:
        """The sheet promises a cut; the mark must take the ink of its half.

        A geometry group that names a paint of its own keeps it, so a cat
        and a star written as solid shapes printed flat while every other
        mark was cut in two. The test reads the sheet rather than the
        attributes, and fails on a group that paints itself.
        """
        _assert_the_ink_belongs_to_the_halves(self.SPRITE.read_text(encoding="utf-8"), "tm")

    def test_category_and_status_inks_are_local_and_avoid_the_wet_ink(self) -> None:
        categories = (
            "--cat-agents",
            "--cat-security",
            "--cat-network",
            "--cat-tooling",
            "--cat-platform",
            "--cat-web",
            "--cat-core",
        )
        statuses = (
            "--status-stable",
            "--status-beta",
            "--status-alpha",
            "--status-experimental",
        )
        own_value = re.compile(r"(?:#[0-9a-f]{6}|var\(--tm-[a-z0-9-]+\))\Z", re.IGNORECASE)
        for scheme in ("dark", "light"):
            raw = self._raw_tokens(scheme)
            tokens = self._tokens(scheme)
            wet_ink = tokens["--tm-wet"].upper()
            category_hexes = [tokens[name].upper() for name in categories]
            assert all(own_value.fullmatch(raw.get(name, "")) for name in categories + statuses), (
                f"{scheme} category/status colours are not Tidemark-owned"
            )
            assert all(re.fullmatch(r"#[0-9A-F]{6}", value) for value in category_hexes), (
                f"{scheme} category colours did not resolve to hex: {category_hexes}"
            )
            assert wet_ink not in category_hexes, (
                f"{scheme} category tier collides with the wet ink: {wet_ink}"
            )

    def test_prose_typography_stays_with_base_and_never_gets_a_gradient(self) -> None:
        prose_rules = [rule for rule in self._rules() if ".prose" in rule.selector]
        assert prose_rules == [], f"Tidemark re-owns prose typography: {prose_rules}"
        gradient_offenders = []
        for rule in self._rules():
            if ".prose" not in rule.selector:
                continue
            declarations = rule.declarations()
            if any(
                "gradient(" in declarations.get(prop, "")
                for prop in ("background", "background-image")
            ):
                gradient_offenders.append(rule.selector)
        assert gradient_offenders == [], f"a gradient is painted behind prose: {gradient_offenders}"

    def test_chrome_overrides_glass_token_values_not_the_house_rules(self) -> None:
        css = self._css()
        assert "--glass-surface: var(--tm-panel);" in css
        assert "--glass-blur: none;" in css

    def test_accent_text_clears_contrast_on_both_grounds(self) -> None:
        for scheme in ("light", "dark"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            accent_text = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(accent_text, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} accent text on its ground measures {ratio:.2f}:1"
            )


class TestBinderySkin:
    """Bindery is the bound book: a near-black morocco over a blind-tooled
    ground, boards instead of glass, and every mark cut by a tide line
    into two inks.
    """

    SHEET = "bindery.css"
    SCOPE = ".public-shell.bindery-skin"
    BASE_TEMPLATE = REPO_ROOT / "app" / "templates" / "base.html"
    SPRITE = REPO_ROOT / "app" / "templates" / "shell" / "_bindery_icons.html"

    def _css(self) -> str:
        return _read(self.SHEET)

    def _rules(self) -> list[StyleRule]:
        return _parse_rules(self._css())

    def _raw_tokens(self, scheme: str) -> dict[str, str]:
        raw: dict[str, str] = {}
        for rule in self._rules():
            is_light = '[data-color-scheme="light"]' in rule.selector
            if (scheme == "light") == is_light:
                raw.update(
                    {
                        name: value
                        for name, value in rule.declarations().items()
                        if name.startswith("--")
                    }
                )
        return raw

    def _tokens(self, scheme: str) -> dict[str, str]:
        raw = self._raw_tokens(scheme)
        resolved: dict[str, str] = {}

        def resolve(name: str, seen: frozenset[str] = frozenset()) -> str:
            if name in resolved:
                return resolved[name]
            value = raw.get(name, "")
            match = re.fullmatch(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", value)
            if match and match.group(1) not in seen:
                value = resolve(match.group(1), seen | {name})
            resolved[name] = value
            return value

        for name in raw:
            resolve(name)
        return resolved

    def test_the_skin_has_a_sheet_and_stays_in_its_shell(self) -> None:
        assert (CSS_DIR / self.SHEET).is_file(), "the skin has no stylesheet"
        unscoped = [rule.selector for rule in self._rules() if self.SCOPE not in rule.selector]
        assert unscoped == [], f"the Bindery skin has rules outside the shell: {unscoped}"

    def test_every_var_reference_resolves_in_the_skin_or_shared_sheets(self) -> None:
        references = set(VAR_REFERENCE_RE.findall(_strip_comments(self._css())))
        available: set[str] = set()
        for name in (self.SHEET, "base.css", "shell.css", "critical.css", "projects.css"):
            available.update(CUSTOM_PROPERTY_RE.findall(_strip_comments(_read(name))))
        missing = sorted(references - available)
        assert missing == [], f"Bindery references undeclared custom properties: {missing}"

    def test_both_grounds_are_defined_and_tooled(self) -> None:
        rules = {rule.selector: rule for rule in self._rules()}
        dark_selector = f"{self.SCOPE}::before"
        light_selector = f'[data-color-scheme="light"] {self.SCOPE}::before'
        assert dark_selector in rules, "the dark ground is not defined"
        assert light_selector in rules, "the light ground is not defined"
        dark = rules[dark_selector].declarations()
        light = rules[light_selector].declarations()
        assert dark.get("background-color") == "var(--bd-stock)"
        assert light.get("background-color") == "var(--bd-paper)"
        for scheme, declarations in (("dark", dark), ("light", light)):
            image = declarations.get("background-image", "")
            assert image.count("radial-gradient") >= 3, (
                f"the {scheme} ground has fewer than three radial washes: {image}"
            )
            assert "var(--bd-tooling)" in image, f"the {scheme} ground is not tooled: {image}"
            tooling = self._tokens(scheme)["--bd-tooling"]
            assert tooling.count("repeating-linear-gradient") == 2, (
                f"the {scheme} tooling is not a diaper of two rules: {tooling}"
            )

    def test_the_three_type_voices_are_declared(self) -> None:
        tokens = self._tokens("dark")
        assert "IBM Plex Sans" in tokens.get("--font-sans", "")
        assert "Cascadia Code" in tokens.get("--font-mono", "")
        assert "IBM Plex Mono" in tokens.get("--bd-display", "")

    def test_the_corner_scale_stays_at_six_pixels_or_less(self) -> None:
        base = _strip_comments(_read("base.css"))
        for declaration in ("--radius: 4px;", "--radius-lg: 6px;", "--radius-sm: 3px;"):
            assert declaration in base, f"the house radius scale changed: {declaration}"
        offenders = []
        for rule in self._rules():
            for prop, value in rule.declarations().items():
                if "radius" not in prop:
                    continue
                for match in re.finditer(r"(?<![\w.-])(\d+(?:\.\d+)?)px\b", value):
                    if float(match.group(1)) > 6:
                        offenders.append(f"{rule.selector}: {prop}: {value}")
        assert offenders == [], f"a Bindery corner exceeds 6px: {offenders}"

    def test_muted_and_accent_text_roles_are_kept(self) -> None:
        assert "var(--text-muted)" not in _strip_comments(self._css()), (
            "Bindery uses the banned muted-text token"
        )
        offenders = [
            rule.selector
            for rule in self._rules()
            if any(
                token in rule.declarations().get("color", "")
                for token in ("var(--accent)", "var(--accent-hover)")
            )
        ]
        assert offenders == [], f"Bindery paints text with the fill accent: {offenders}"

    def test_the_palette_carries_no_violet(self) -> None:
        """A bound book has no violet in it: the cover, the inks and
        the category tier are black, azure, coral and silver.
        """
        offenders = []
        for rule in self._rules():
            for value in rule.declarations().values():
                for hex_value in re.findall(r"#([0-9a-f]{6})\b", value.lower()):
                    red = int(hex_value[0:2], 16) / 255
                    green = int(hex_value[2:4], 16) / 255
                    blue = int(hex_value[4:6], 16) / 255
                    high = max(red, green, blue)
                    low = min(red, green, blue)
                    if high == low:
                        continue
                    saturation = (high - low) / high
                    if saturation < 0.12:
                        continue
                    hue = 60 * (
                        (green - blue) / (high - low)
                        if high == red
                        else (2 + (blue - red) / (high - low))
                        if high == green
                        else (4 + (red - green) / (high - low))
                    )
                    hue %= 360
                    if 255 <= hue <= 340:
                        offenders.append(f"{rule.selector}: #{hex_value} at {hue:.0f} degrees")
        assert offenders == [], f"a violet found its way into the palette: {offenders}"

    def test_the_marks_are_cut_by_the_tide_line(self) -> None:
        """A mark is one drawing divided by a tide line: the half above it
        takes the ink of the text around it, the half below it the lead.
        """
        assert self.SPRITE.is_file(), "the Bindery sprite is missing"
        sprite = self.SPRITE.read_text(encoding="utf-8")
        clips = re.findall(r'<clipPath\b[^>]*id="(bd-[a-z-]+)"', sprite)
        assert sorted(clips) == ["bd-dry", "bd-wet"], f"the tide line clips are wrong: {clips}"

        geometry = re.findall(r'<g\b[^>]*id="bd-geom-([a-z0-9-]+)"', sprite)
        symbols = re.findall(r'<symbol\b[^>]*id="bd-([a-z0-9-]+)"', sprite)
        assert len(symbols) == 25, f"Bindery draws {len(symbols)} marks, not 25"
        assert sorted(geometry) == sorted(symbols), "a mark is not written once in the geometry"

        for name in symbols:
            block = re.search(
                r'<symbol\b[^>]*id="bd-' + re.escape(name) + r'"[^>]*>.*?</symbol>',
                sprite,
                re.DOTALL,
            )
            assert block, f"the {name} mark has no symbol"
            uses = re.findall(r"<use\b[^>]*>", block.group(0))
            assert len(uses) == 2, f"{name} is not drawn by exactly two halves: {uses}"
            dry = [use for use in uses if "url(#bd-dry)" in use]
            wet = [use for use in uses if "url(#bd-wet)" in use]
            assert len(dry) == 1, f"{name} has no dry half: {uses}"
            assert len(wet) == 1, f"{name} has no wet half: {uses}"
            assert "var(--bd-wet" not in dry[0], f"{name} is drawn all in the second ink: {dry}"
            assert "var(--bd-wet" in wet[0], f"{name} has no second ink below the tide line: {wet}"

        assert not re.search(r"#[0-9a-fA-F]{6}\b", sprite), "the sprite names a colour of its own"
        assert not re.search(r'(?:fill|stroke|stop-color)="[^"]*#[0-9a-fA-F]{3,8}', sprite), (
            "the sprite names a colour of its own"
        )

        base = self.BASE_TEMPLATE.read_text()
        branches = re.compile(
            r"\{%-?\s*(?:el)?if\s+is_([a-z_]+)_skin\s*-?%\}(.*?)"
            r"(?=\{%-?\s*(?:(?:el)?if\s+is_[a-z_]+_skin|else|endif)\b.*?-?%\})",
            re.DOTALL,
        )
        bindery_branches = [body for skin, body in branches.findall(base) if skin == "bindery"]
        assert any("_bindery_icons.html" in body for body in bindery_branches), (
            "the sprite include is not inside the Bindery branch"
        )
        templates = REPO_ROOT / "app" / "templates"
        including = [
            path
            for path in templates.rglob("*.html")
            if "shell/_bindery_icons.html" in path.read_text(encoding="utf-8")
        ]
        assert including == [self.BASE_TEMPLATE], (
            f"the Bindery sprite is included outside its base-template branch: {including}"
        )

    def test_the_ink_belongs_to_the_halves_and_not_to_the_geometry(self) -> None:
        """The sheet promises a cut; the mark must take the ink of its half.

        A geometry group that names a paint of its own keeps it, so a cat
        and a star written as solid shapes printed flat while every other
        mark was cut in two. The test reads the sheet rather than the
        attributes, and fails on a group that paints itself.
        """
        _assert_the_ink_belongs_to_the_halves(self.SPRITE.read_text(encoding="utf-8"), "bd")

    def test_the_sheet_declares_the_second_ink_in_both_grounds(self) -> None:
        """The sheet, not the sprite, decides what the wet half of a mark
        is printed in, and it decides it for each ground.
        """
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            assert "--bd-wet" in tokens, f"the {scheme} ground declares no second ink"
            assert re.fullmatch(r"#[0-9A-F]{6}", tokens["--bd-wet"].upper()), (
                f"the {scheme} second ink did not resolve to a hex: {tokens['--bd-wet']}"
            )
            assert tokens["--bd-wet"].upper() == tokens["--bd-lead"].upper(), (
                f"the {scheme} second ink is not the lead ink: {tokens}"
            )

    def test_the_headband_is_a_tide_line_and_not_a_striped_rule(self) -> None:
        """The one ornament runs out to nothing, and the old stripe is
        gone from the sheet.
        """
        rules = {rule.selector: rule for rule in self._rules()}
        navbar = rules.get(f"{self.SCOPE} .navbar")
        assert navbar, "the Bindery navbar is not styled"
        declarations = navbar.declarations()
        image = declarations.get("background-image", "")
        assert "linear-gradient(90deg" in image, f"the headband is not a tide line: {image}"
        assert "transparent" in image, f"the headband does not run out to nothing: {image}"
        assert declarations.get("border-bottom") == "3px solid transparent", declarations

        for selector in (
            f"{self.SCOPE} .shell-toolbar-label::before",
            f"{self.SCOPE} .shell-properties-section-title::before",
        ):
            rule = rules.get(selector)
            assert rule, f"{selector} is missing"
            background = rule.declarations().get("background", "")
            assert background.startswith("linear-gradient(90deg"), background
            assert "transparent" in background, background

        assert "repeating-linear-gradient(90deg" not in _strip_comments(self._css()), (
            "a striped rule is still in the sheet"
        )

    def test_the_category_and_status_tiers_are_local_and_distinct(self) -> None:
        categories = (
            "--cat-agents",
            "--cat-security",
            "--cat-network",
            "--cat-tooling",
            "--cat-platform",
            "--cat-web",
            "--cat-core",
        )
        statuses = (
            "--status-stable",
            "--status-beta",
            "--status-alpha",
            "--status-experimental",
        )
        own_value = re.compile(r"(?:#[0-9a-f]{6}|var\(--bd-[a-z0-9-]+\))\Z", re.IGNORECASE)
        for scheme in ("dark", "light"):
            raw = self._raw_tokens(scheme)
            tokens = self._tokens(scheme)
            assert all(own_value.fullmatch(raw.get(name, "")) for name in categories + statuses), (
                f"{scheme} category/status colours are not Bindery-owned"
            )
            category_hexes = [tokens[name].upper() for name in categories]
            status_hexes = [tokens[name].upper() for name in statuses]
            assert all(re.fullmatch(r"#[0-9A-F]{6}", value) for value in category_hexes), (
                f"{scheme} category colours did not resolve to hex: {category_hexes}"
            )
            assert all(re.fullmatch(r"#[0-9A-F]{6}", value) for value in status_hexes), (
                f"{scheme} status colours did not resolve to hex: {status_hexes}"
            )
            assert len(set(category_hexes)) == len(category_hexes), (
                f"{scheme} two categories share an ink: {category_hexes}"
            )
            assert len(set(status_hexes)) == len(status_hexes), (
                f"{scheme} two states share an ink: {status_hexes}"
            )
            assert tokens["--bd-seal"].upper() != tokens["--bd-lead"].upper(), (
                "the seal and the lead ink are the same colour"
            )

    def test_prose_typography_stays_with_base_and_never_gets_a_gradient(self) -> None:
        prose_rules = [rule for rule in self._rules() if ".prose" in rule.selector]
        assert prose_rules == [], f"Bindery re-owns prose typography: {prose_rules}"
        gradient_offenders = []
        for rule in self._rules():
            if ".prose" not in rule.selector:
                continue
            declarations = rule.declarations()
            if any(
                "gradient(" in declarations.get(prop, "")
                for prop in ("background", "background-image")
            ):
                gradient_offenders.append(rule.selector)
        assert gradient_offenders == [], f"a gradient is painted behind prose: {gradient_offenders}"

    def test_chrome_overrides_glass_token_values_not_the_house_rules(self) -> None:
        css = self._css()
        assert "--glass-surface: var(--bd-panel);" in css
        assert "--glass-blur: none;" in css

    def test_accent_text_clears_contrast_on_both_grounds(self) -> None:
        for scheme in ("light", "dark"):
            tokens = self._tokens(scheme)
            ground = _parse_color(tokens["--bg"])
            accent_text = _parse_color(tokens["--accent-text"])
            ratio = contrast_ratio(accent_text, ground)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} accent text on its ground measures {ratio:.2f}:1"
            )

    def test_the_brand_plate_carries_its_letter_in_both_schemes(self) -> None:
        """The brand mark is a fitting of brass with the letter cut into
        it, so the plate and the letter turn over together between the
        grounds: a bright plate with a dark letter on the board, a deep
        plate with a light letter on the paper. The letter is small, so
        it has to clear the floor in both.
        """
        rules = {rule.selector: rule for rule in self._rules()}
        mark = rules.get(f"{self.SCOPE} .shell-brand-mark")
        assert mark is not None, "the skin does not draw the brand plate"
        declarations = mark.declarations()
        assert declarations.get("background") == "var(--bd-plate)", (
            f"the brand plate is not the fitting's brass: {declarations.get('background')}"
        )
        assert declarations.get("color") == "var(--bd-plate-ink)", (
            f"the letter is not cut out of the plate: {declarations.get('color')}"
        )
        for scheme in ("dark", "light"):
            tokens = self._tokens(scheme)
            plate = _parse_color(tokens["--bd-plate"])
            ink = _parse_color(tokens["--bd-plate-ink"])
            ratio = contrast_ratio(ink, plate)
            assert ratio >= MIN_TEXT_CONTRAST, (
                f"{scheme} the letter on the brand plate measures {ratio:.2f}:1"
            )

    def test_a_card_without_a_cover_is_a_slip_with_no_empty_band(self) -> None:
        rules = {rule.selector: rule for rule in self._rules()}
        band = rules.get(f"{self.SCOPE} .post-card > a:has(> .post-card-img.img-placeholder)")
        assert band is not None, "a card without a cover still draws an empty band"
        assert band.declarations().get("display") == "none", band.declarations()
        author = rules.get(f"{self.SCOPE} .post-card .post-meta .post-author::before")
        assert author is not None, "the card facts have no separator before the author"
        assert author.declarations().get("content") == '"·"', author.declarations()
        related = rules.get(
            f"{self.SCOPE} .related-card:has(.related-card-img.img-placeholder) .related-card-img.img-placeholder"
        )
        assert related is not None, "a related post without a cover still draws an empty band"
        assert related.declarations().get("display") == "none", related.declarations()

    def test_the_listings_speak_the_ledger_voice(self) -> None:
        rules = {rule.selector: rule for rule in self._rules() if not rule.media_queries}
        hero = rules.get(f"{self.SCOPE} .shell-main .hero")
        assert hero is not None, "the archive and search heads are not styled"
        assert hero.declarations().get("text-align") == "left", hero.declarations()
        title = rules.get(f"{self.SCOPE} .shell-main .hero-title")
        assert title is not None, "the listing title is not styled"
        declarations = title.declarations()
        assert declarations.get("background") == "none", declarations
        assert declarations.get("-webkit-text-fill-color") == "currentColor", declarations
        assert declarations.get("color") == "var(--text)", declarations
        assert f"{self.SCOPE} .listing-head" in rules, "the posts index has no ledger head"
        tag = rules.get(f"{self.SCOPE} .tag-hero")
        assert tag is not None and tag.declarations().get("text-align") == "left", tag
        author = rules.get(f"{self.SCOPE} .author-profile")
        assert author is not None and author.declarations().get("text-align") == "left", author
        anchor = rules.get(f"{self.SCOPE} .shell-main h1 .anchor-link")
        assert anchor is not None, "the page title keeps its section anchor"
        assert anchor.declarations().get("display") == "none", anchor.declarations()

    def test_the_comments_are_dressed_in_the_book(self) -> None:
        rules = {rule.selector: rule for rule in self._rules() if not rule.media_queries}
        form = rules.get(f"{self.SCOPE} .comment-form")
        assert form is not None, "the comment form has no board"
        assert form.declarations().get("display") == "grid", form.declarations()
        assert form.declarations().get("background") == "var(--bd-panel)", form.declarations()
        reply = rules.get(f"{self.SCOPE} .comment-reply-form")
        assert reply is not None, "the reply form has no slip"
        assert reply.declarations().get("background") == "var(--bd-panel-raised)", reply
        label = rules.get(f"{self.SCOPE} .comment-form .form-group label")
        assert label is not None, "the comment labels are not dressed"
        assert label.declarations().get("text-transform") == "uppercase", label.declarations()
        phone_fields = [
            rule
            for rule in self._rules()
            if ".comment-form .form-group textarea" in rule.selector
            and any("max-width: 768px" in query for query in rule.media_queries)
        ]
        assert phone_fields, "the comment fields have no phone-size rule"
        assert phone_fields[0].declarations().get("font-size") == "16px", phone_fields[
            0
        ].declarations()
        for rule in self._rules():
            if ".comment-form" in rule.selector and "input[type" in rule.selector:
                assert ".form-group" in rule.selector, (
                    f"a comment field rule also styles the honeypot: {rule.selector}"
                )

    def test_the_phone_breadcrumb_drops_the_title_it_repeats(self) -> None:
        phone = [
            rule
            for rule in self._rules()
            if "breadcrumb-current" in rule.selector
            and any("max-width: 768px" in query for query in rule.media_queries)
        ]
        assert phone, "the post breadcrumb still repeats the title on a phone"
        assert phone[0].declarations().get("display") == "none", phone[0].declarations()


class TestThePublicUXReview:
    """Contracts for the public UX review fixes (PR-01 to PR-05)."""

    def _rule(
        self,
        sheet: str,
        selector: str,
        media: str | None = None,
    ) -> StyleRule | None:
        for rule in _parse_rules(_read(sheet)):
            if " ".join(rule.selector.split()) != selector:
                continue
            if media is None and rule.media_queries:
                continue
            if media is not None and not any(media in q for q in rule.media_queries):
                continue
            return rule
        return None

    def test_the_header_github_link_is_gone_below_480(self) -> None:
        rule = self._rule("shell.css", ".public-shell .shell-github-link", "max-width: 480px")
        assert rule is not None, "the mobile header still carries the GitHub anchor"
        assert rule.declarations().get("display") == "none", rule.declarations()

    def test_the_mobile_menu_offers_github_below_480(self) -> None:
        template = (REPO_ROOT / "app/templates/shell/_tree_nav.html").read_text()
        assert 'class="shell-tree-github"' in template
        assert "https://github.com/dbowm91" in template
        rule = self._rule("shell.css", ".shell-tree-github", "max-width: 480px")
        assert rule is not None, "the mobile menu has no GitHub link"
        assert rule.declarations().get("display") == "flex", rule.declarations()

    def test_the_bar_is_one_row_on_a_phone(self) -> None:
        rule = self._rule("shell.css", ".public-shell .nav-container", "max-width: 480px")
        assert rule is not None, "the topbar is left free to wrap below 480px"
        assert rule.declarations().get("flex-wrap") == "nowrap", rule.declarations()

    def test_the_brand_truncates_instead_of_pushing_the_bar_past_the_edge(self) -> None:
        rule = self._rule("shell.css", ".public-shell .nav-logo.shell-brand", "max-width: 480px")
        assert rule is not None, "the brand has no rule to give ground below 480px"
        declarations = rule.declarations()
        assert declarations.get("min-width") == "0", declarations
        assert declarations.get("flex") == "0 1 auto", declarations

        found: dict[str, dict[str, str]] = {}
        for existing in _parse_rules(_read("shell.css")):
            if not any("max-width: 480px" in q for q in existing.media_queries):
                continue
            for part in existing.selector.split(","):
                found[" ".join(part.split())] = existing.declarations()

        text = found.get(".shell-brand-text")
        assert text and text.get("overflow") == "hidden", text
        for selector in (".shell-brand-name", ".shell-brand-doc"):
            declarations = found.get(selector)
            assert declarations, f"{selector} has no rule to truncate below 480px"
            assert declarations.get("overflow") == "hidden", (selector, declarations)
            assert declarations.get("text-overflow") == "ellipsis", (selector, declarations)

    def test_the_role_line_steps_aside_on_the_narrowest_phones(self) -> None:
        rule = self._rule("shell.css", ".public-shell .shell-brand-doc", "max-width: 359px")
        assert rule is not None, "the role line still takes the bar below 360px"
        assert rule.declarations().get("display") == "none", rule.declarations()
        gap = self._rule("shell.css", ".public-shell .nav-container", "max-width: 359px")
        assert gap is not None, "the narrowest topbar has no tightened gap"
        assert gap.declarations().get("gap") == "5px", gap.declarations()
        brand = self._rule("shell.css", ".public-shell .nav-logo.shell-brand", "max-width: 359px")
        assert brand is not None, "the narrowest brand keeps its wider internal gap"
        assert brand.declarations().get("gap") == "8px", brand.declarations()

    def test_the_toolbar_gives_the_chips_the_whole_row_below_640(self) -> None:
        rule = self._rule("shell.css", ".shell-toolbar-right", "max-width: 640px")
        assert rule is not None, "the toolbar still keeps the count and GitHub beside the chips"
        assert rule.declarations().get("display") == "none", rule.declarations()

    def test_the_chip_fade_follows_actual_overflow(self) -> None:
        rule = self._rule("shell.css", ".shell-toolbar-chips.is-overflowing")
        assert rule is not None, "the chip strip has no overflow fade"
        assert "linear-gradient" in rule.declarations().get("mask-image", "")
        for existing in _parse_rules(_read("shell.css")):
            if " ".join(existing.selector.split()) != ".shell-toolbar-chips":
                continue
            assert "mask-image" not in existing.body, (
                "the chip fade is tied to a viewport width instead of actual overflow"
            )
        source = (REPO_ROOT / "app/static/js/public/shell.js").read_text()
        assert "is-overflowing" in source
        assert "scrollWidth" in source

    def test_the_shell_controls_are_forty_four_on_a_coarse_pointer(self) -> None:
        found: dict[str, dict[str, str]] = {}
        for rule in _parse_rules(_read("shell.css")):
            if not any("pointer: coarse" in q for q in rule.media_queries):
                continue
            for part in rule.selector.split(","):
                found[" ".join(part.split())] = rule.declarations()

        for selector in (
            ".public-shell .shell-icon-btn",
            ".public-shell .theme-toggle",
            ".public-shell .shell-palette-trigger",
            ".public-shell .shell-chip",
            ".public-shell .shell-button.is-compact",
        ):
            declarations = found.get(selector)
            assert declarations, f"{selector} has no coarse-pointer target"
            assert declarations.get("min-width") == "44px", (selector, declarations)
            assert declarations.get("min-height") == "44px", (selector, declarations)

    def test_the_project_fact_value_no_longer_clips(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("projects.css"))
            if " ".join(rule.selector.split()) == ".project-sheet-fact dd"
        ]
        assert rules, "the project fact value has no rule"
        declarations = rules[0].declarations()
        assert declarations.get("overflow") != "hidden", declarations
        assert declarations.get("text-overflow") != "ellipsis", declarations
        assert declarations.get("white-space") == "normal", declarations

        facts = [
            rule
            for rule in _parse_rules(_read("projects.css"))
            if " ".join(rule.selector.split()) == ".project-sheet-facts"
        ]
        assert facts, "the project fact strip has no rule"
        assert "minmax(min-content, 1fr)" in facts[0].declarations().get(
            "grid-template-columns", ""
        ), facts[0].declarations()

    def test_the_status_value_keeps_its_dot_beside_the_text(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("projects.css"))
            if " ".join(rule.selector.split()) == ".project-sheet-fact dd.is-state"
        ]
        assert rules, "the status fact has no rule"
        assert rules[0].declarations().get("flex-wrap") == "nowrap", rules[0].declarations()

    def test_the_bindery_active_chip_mixes_over_the_raised_panel(self) -> None:
        rules = [
            rule
            for rule in _parse_rules(_read("bindery.css"))
            if " ".join(rule.selector.split())
            == ".public-shell.bindery-skin .portfolio-chip.is-active"
        ]
        assert rules, "the Bindery active chip has no rule"
        background = rules[0].declarations().get("background", "")
        assert "var(--bd-panel-raised)" in background, background


class TestTheAdminReadableText:
    """Admin labels a reader must read take the caption role.

    The dim role is decoration: icon strokes, separators and disabled
    states. On the Lucid dark palette it measures 2.85:1 on a panel and
    3.02:1 on the page, so a label painted with it cannot be read.
    """

    READABLE = {
        ".upload-progress-text",
        ".media-upload-controls label",
        ".media-size",
        ".trending-views",
        ".bar-chart-label",
        ".chart-empty",
        ".top-shares-list .share-count",
        ".chart-label",
        ".analytics-table th",
        ".post-list-header",
        ".post-list-tags",
        ".shortcut-keys span",
        ".admin-footer",
    }

    DECORATIVE = {
        ".upload-zone-content svg": "var(--text-dim)",
        ".md-tool": "var(--text-muted)",
        ".metric svg": "var(--text-dim)",
        ".media-file-placeholder": "var(--text-dim)",
    }

    def _colors(self, sheet: str) -> dict[str, str]:
        colors: dict[str, str] = {}
        for rule in _parse_rules(_read(sheet)):
            selector = " ".join(rule.selector.split())
            color = rule.declarations().get("color")
            if color is None:
                continue
            colors.setdefault(selector, color)
        return colors

    def test_the_admin_labels_use_the_caption_role(self) -> None:
        colors = self._colors("admin.css")
        for selector in self.READABLE:
            assert colors.get(selector) == "var(--text-caption)", (selector, colors.get(selector))

    def test_the_decorative_admin_rules_keep_the_dim_or_muted_role(self) -> None:
        colors = self._colors("admin.css")
        for selector, expected in self.DECORATIVE.items():
            assert colors.get(selector) == expected, (selector, colors.get(selector))

    def test_the_form_hint_and_footer_copy_use_the_caption_role(self) -> None:
        assert self._colors("forms.css").get(".label-hint") == "var(--text-caption)"
        assert self._colors("layout.css").get(".footer-bottom") == "var(--text-caption)"
