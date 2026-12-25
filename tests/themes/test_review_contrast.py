"""Contrast audits for the pre-launch review fixes.

The admin dark theme is Lucid. Its --text-dim and --text-muted roles
measure 2.83:1 on a panel and 3.02:1 on the page, so they are decoration
only. Reader-facing labels take the derived caption role (or the secondary
role), which clears 4.5:1 on the page, on a panel and on an elevated panel.

The Bindery active chip used to lay its 13% lead tint over whatever was
behind it, which on the light ground measured below the floor. It now
mixes over the raised panel, so the pair is measurable in both schemes.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import tinycss2

from app.themes.colors import RGB, alpha_composite, contrast_ratio, from_hex, mix
from app.themes.registry import ThemeRegistry

REPO_ROOT = Path(__file__).resolve().parents[2]
CSS_DIR = REPO_ROOT / "app" / "static" / "css"

CONTRAST_FLOOR = 4.5

# The sheets that carry admin chrome and the shared forms/footer it uses.
ADMIN_SHEETS = ("admin.css", "forms.css", "layout.css")

# A readable rule names one of these; decorative rules keep the dim and
# muted roles and are not part of this audit.
READABLE_TOKENS = ("var(--text-caption)", "var(--text-secondary)")


def _rules(sheet: str) -> list[tuple[str, dict[str, str]]]:
    css = (CSS_DIR / sheet).read_text(encoding="utf-8")
    parsed = tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True)
    rules: list[tuple[str, dict[str, str]]] = []
    for rule in parsed:
        if rule.type != "qualified-rule":
            continue
        selector = tinycss2.serialize(rule.prelude).strip()
        declarations: dict[str, str] = {}
        for declaration in tinycss2.parse_declaration_list(
            rule.content, skip_comments=True, skip_whitespace=True
        ):
            if declaration.type == "declaration":
                declarations[declaration.lower_name] = tinycss2.serialize(declaration.value).strip()
        rules.append((selector, declarations))
    return rules


def _readable_rules() -> list[tuple[str, str, dict[str, str]]]:
    found: list[tuple[str, str, dict[str, str]]] = []
    for sheet in ADMIN_SHEETS:
        for selector, declarations in _rules(sheet):
            if ".sr-only" in selector:
                continue
            if declarations.get("color") in READABLE_TOKENS:
                found.append((sheet, selector, declarations))
    return found


@pytest.fixture(scope="module")
def registry() -> ThemeRegistry:
    return ThemeRegistry()


@pytest.mark.parametrize("theme_name", ["Lucid", "Lucid Light"])
def test_every_readable_admin_rule_clears_the_floor(
    registry: ThemeRegistry, theme_name: str
) -> None:
    theme = registry.load(theme_name).blog_theme
    tokens = {
        "var(--text-caption)": theme.text_caption,
        "var(--text-secondary)": theme.text_secondary,
    }

    failures: list[str] = []
    for sheet, selector, declarations in _readable_rules():
        foreground = tokens[declarations["color"]]
        opacity = float(declarations.get("opacity", "1"))
        for surface_name in ("bg_page", "surface_default", "surface_elevated"):
            surface = getattr(theme, surface_name)
            effective = (
                foreground if opacity >= 1 else alpha_composite(_rgba(foreground, opacity), surface)
            )
            ratio = contrast_ratio(effective, surface)
            if ratio < CONTRAST_FLOOR:
                failures.append(f"{theme_name} {sheet} {selector} on {surface_name}: {ratio:.2f}:1")

    assert failures == [], failures


def _rgba(color: RGB, alpha: float):
    from app.themes.colors import RGBA

    return RGBA(color.red, color.green, color.blue, alpha)


def test_the_decorative_roles_are_not_readable_in_admin_dark(registry: ThemeRegistry) -> None:
    theme = registry.load("Lucid").blog_theme
    for token in (theme.text_dim, theme.text_muted):
        assert contrast_ratio(token, theme.surface_default) < CONTRAST_FLOOR


def _bindery_token_blocks() -> tuple[str, dict[str, str], dict[str, str]]:
    css = (CSS_DIR / "bindery.css").read_text(encoding="utf-8")
    parsed = tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True)

    def declarations(rule: object) -> dict[str, str]:
        body = tinycss2.parse_declaration_list(
            rule.content, skip_comments=True, skip_whitespace=True
        )
        return {
            item.lower_name: tinycss2.serialize(item.value).strip()
            for item in body
            if item.type == "declaration"
        }

    dark: dict[str, str] = {}
    light: dict[str, str] = {}
    active = ""
    for rule in parsed:
        if rule.type != "qualified-rule":
            continue
        selector = " ".join(tinycss2.serialize(rule.prelude).split())
        if selector == ".public-shell.bindery-skin":
            dark.update(declarations(rule))
        elif selector == '[data-color-scheme="light"] .public-shell.bindery-skin':
            light.update(declarations(rule))
        elif selector == ".public-shell.bindery-skin .portfolio-chip.is-active":
            active = declarations(rule).get("background", "")
    return active, dark, light


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_the_bindery_active_chip_clears_the_floor(scheme: str) -> None:
    active, dark, light = _bindery_token_blocks()
    tokens = dark if scheme == "dark" else light

    assert "var(--bd-panel-raised)" in active, active
    match = re.search(r"var\(--bd-lead\)\s+(\d+)%", active)
    assert match is not None, f"the active chip has no lead tint: {active}"
    weight = int(match.group(1)) / 100

    lead = from_hex(tokens["--bd-lead"]).rgb
    panel = from_hex(tokens["--bd-panel-raised"]).rgb
    background = mix(panel, lead, weight)
    ratio = contrast_ratio(lead, background)
    assert ratio >= CONTRAST_FLOOR, f"the Bindery active chip measures {ratio:.2f}:1 in {scheme}"


def _declarations(sheet: str) -> dict[str, dict[str, str]]:
    parsed = tinycss2.parse_stylesheet(
        (CSS_DIR / sheet).read_text(encoding="utf-8"),
        skip_comments=True,
        skip_whitespace=True,
    )
    found: dict[str, dict[str, str]] = {}
    for rule in parsed:
        if rule.type != "qualified-rule":
            continue
        selector = " ".join(tinycss2.serialize(rule.prelude).split())
        found[selector] = {
            item.lower_name: tinycss2.serialize(item.value).strip()
            for item in tinycss2.parse_declaration_list(
                rule.content, skip_comments=True, skip_whitespace=True
            )
            if item.type == "declaration"
        }
    return found


def test_the_shell_primary_button_takes_the_derived_ink() -> None:
    """The GitHub and All projects buttons fill with the accent, so their
    ink is the foreground the theme selected against it, never a literal."""
    rules = _declarations("shell.css")
    for selector in (".shell-button.is-primary", ".shell-button.is-primary:hover"):
        declarations = rules[selector]
        assert declarations.get("color") == "var(--text-on-accent)", (
            f"{selector} paints {declarations.get('color')!r}"
        )
        assert declarations.get("background") in (
            "var(--accent)",
            "var(--accent-hover)",
        ), declarations


def test_the_filter_chip_does_not_shrink_in_the_strip() -> None:
    """The strip scrolls; a chip keeps its label rather than squeezing."""
    rules = _declarations("shell.css")
    assert rules[".shell-chip"].get("flex") == "0 0 auto"


def test_the_category_chip_keeps_its_hue_without_dropping_under_the_floor() -> None:
    """The base chip carries the theme's text ink and names the category
    through its frame; the light-ground skin overrides keep a hue mix that
    never drops under the floor: the hue takes 40%, the derived caption
    carries the rest."""
    base = _declarations("projects.css")
    chip = base[".portfolio-bom-chip.is-category"]
    assert chip.get("color") == "var(--text)"
    assert "var(--cat" in chip.get("border-color", "")
    mine = "color-mix(in srgb, var(--cat, var(--text-caption)) 40%, var(--text-caption))"
    for skin in (
        "aurora",
        "cardinal",
        "glacier",
        "meridian",
        "verdant",
        "citron",
    ):
        rules = _declarations(f"{skin}.css")
        selector = (
            f'[data-color-scheme="light"] .public-shell.{skin}-skin .portfolio-bom-chip.is-category'
        )
        assert rules[selector].get("color") == mine, (skin, selector)


def test_the_pixel_brand_doc_keeps_the_mono_face_on_mobile() -> None:
    """The desktop bitmap face is sixteen pixels; in the mobile bar the
    descriptor steps down to the mono face, not squeezed bitmap type."""
    css = (CSS_DIR / "pixel.css").read_text(encoding="utf-8")
    blocks = re.findall(
        r"\.public-shell\.pixel-skin \.shell-brand-doc\s*\{([^}]*)\}",
        css,
    )
    assert len(blocks) >= 2, "the Pixel brand descriptor has no mobile override"
    mobile = blocks[-1]
    assert "font-family: var(--font-mono)" in mobile, mobile
    assert "font-size: 0.63rem" in mobile, mobile
