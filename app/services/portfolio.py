"""The portfolio landing page model.

The portfolio landing page is the front door of the site: it frames the work
as a set of projects, with the counts, the categories and the project cards
the way an engineering workspace would present them.

The model is built from the published projects and the site settings, and it
is the only place that knows how a project turns into a card.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


# The categories the work is grouped by. A category is a semantic grouping —
# what the project is about — not a presentation choice, which is what the
# landing layout is. The order is fixed so a category keeps its colour and
# its place between requests.
#
# The colours come from the categorical palette in ``base.css`` rather than
# from the theme's state tokens. ``--yellow`` and ``--purple`` are the warning
# and info *text* foregrounds: the theme derives them as a readable colour on
# the warning background, which is black on a light surface. A category needs
# a colour, not a text foreground.
CATEGORIES: tuple[tuple[str, str, str, str], ...] = (
    ("agents", "AI & Agents", "var(--cat-agents)", "MCP servers, agent harnesses, LLM pipelines"),
    ("security", "Security", "var(--cat-security)", "WAFs, assessment engines, provenance tooling"),
    ("network", "Networking", "var(--cat-network)", "Routers, proxies, tunnels, diagnostics"),
    (
        "tooling",
        "Tooling & CLI",
        "var(--cat-tooling)",
        "Terminal-native utilities people actually use",
    ),
    (
        "platform",
        "Platform",
        "var(--cat-platform)",
        "Shared machinery: packaging, updates, workers",
    ),
    ("web", "Web & Data", "var(--cat-web)", "Flask apps, crawlers, decision models"),
    ("core", "Core & Utilities", "var(--cat-core)", "Small sharp tools and performance work"),
)

# The label and the colour each category is drawn with.
CATEGORY_LABELS: dict[str, str] = {key: label for key, label, _color, _blurb in CATEGORIES}
CATEGORY_COLORS: dict[str, str] = {key: color for key, _label, color, _blurb in CATEGORIES}
CATEGORY_BLURBS: dict[str, str] = {key: blurb for key, _label, _color, blurb in CATEGORIES}

# The colour a category falls back to when a project carries none.
DEFAULT_CATEGORY = "core"

# How settled a project is. This is the author's word for how far along the
# work is, and it is not the same thing as whether the project is published
# or whether its repository has been retired. The site does not guess it from
# the repository; the author sets it.
#
# The order is the ladder, from the most settled to the least.
STATUSES: tuple[tuple[str, str, str], ...] = (
    ("stable", "Stable", "var(--status-stable)"),
    ("beta", "Beta", "var(--status-beta)"),
    ("alpha", "Alpha", "var(--status-alpha)"),
    ("experimental", "Experimental", "var(--status-experimental)"),
)

STATUS_KEYS: dict[str, str] = {key: label for key, label, _color in STATUSES}
STATUS_LABELS: dict[str, str] = {key: label for key, label, _color in STATUSES}
STATUS_COLORS: dict[str, str] = {key: color for key, _label, color in STATUSES}

# The status a project carries when none has been set.
DEFAULT_STATUS = "beta"

# How many of a repository's own topics a row of the inventory counts.
# The row says how many there are rather than laying them out.
MAX_SHOWN_TOPICS = 3

# How many featured projects the shortlist shows. The reference puts six on
# the page; four is what the panel it now lives in has room for, and a
# shortlist that fills the panel is not a shortlist.
FEATURED_LIMIT = 4


def status_key(status: str) -> str:
    """Return the canonical status key for a stored status."""
    key = (status or "").strip().lower()
    return key if key in STATUS_KEYS else DEFAULT_STATUS


def status_label(status: str) -> str:
    """Return the human label for a status."""
    return STATUS_LABELS[status_key(status)]


def status_color(status: str) -> str:
    """Return the colour a status is drawn with."""
    return STATUS_COLORS[status_key(status)]


def category_label(category: str) -> str:
    """Return the human label for a category key."""
    return CATEGORY_LABELS.get((category or "").strip().lower(), "Project")


def category_color(category: str) -> str:
    """Return the colour a category is drawn with."""
    return CATEGORY_COLORS.get((category or "").strip().lower(), CATEGORY_COLORS[DEFAULT_CATEGORY])


def category_blurb(category: str) -> str:
    """Return the one-line description of a category."""
    return CATEGORY_BLURBS.get((category or "").strip().lower(), "")


def license_label(value: Any) -> str:
    """Return a display licence, or nothing when GitHub could not identify one.

    GitHub writes ``NOASSERTION`` when the repository has no recognised
    licence file and ``NONE`` when it is unlicensed; neither names a
    licence to show a reader.
    """
    if value is None:
        return ""
    name = str(value).strip()
    if name.upper() in {"NOASSERTION", "NONE"}:
        return ""
    return name


def project_tags(project: Any) -> tuple[str, ...]:
    """Return the tags a project is filed under.

    The category comes first because it is the grouping the site chose; the
    language follows it, and any topics the repository itself carries come
    after. The tags are what the inventory is filtered by.
    """
    tags: list[str] = []

    category = (getattr(project, "category", "") or "").strip().lower()
    if category:
        tags.append(category_label(category))

    language = (getattr(project, "language", "") or "").strip()
    if language:
        tags.append(language)

    for topic in getattr(project, "topics", None) or ():
        topic = str(topic).strip()
        if topic and topic not in tags:
            tags.append(topic)

    return tuple(tags)


@dataclass(frozen=True, slots=True)
class PortfolioFocus:
    """One focus area: a category of projects."""

    label: str
    count: int
    color: str
    blurb: str = ""
    key: str = ""


def focus_areas(projects: list[Any]) -> tuple[PortfolioFocus, ...]:
    """Return the focus areas — the categories the work is grouped by.

    The order is the order the categories are met in, not the count order: a
    category that is listed second because it happens to have one more project
    does not move every time a project is added.
    """
    counts: dict[str, int] = {}
    for project in projects:
        category = (getattr(project, "category", "") or "").strip().lower()
        if not category:
            category = DEFAULT_CATEGORY
        counts[category] = counts.get(category, 0) + 1

    known = tuple(
        PortfolioFocus(
            label=category_label(key),
            count=count,
            color=category_color(key),
            blurb=category_blurb(key),
            key=key,
        )
        for key, count in counts.items()
        if key in CATEGORY_LABELS
    )
    unknown = tuple(
        PortfolioFocus(
            label=key.replace("-", " ").title(),
            count=count,
            color=category_color(DEFAULT_CATEGORY),
            blurb=category_blurb(DEFAULT_CATEGORY),
            key=key,
        )
        for key, count in counts.items()
        if key not in CATEGORY_LABELS
    )
    return known + unknown


@dataclass(frozen=True, slots=True)
class PortfolioProject:
    """One row in the inventory."""

    code: str
    title: str
    slug: str
    summary: str
    url: str
    style: str
    repo: str
    year: int
    docs: bool
    category: str = ""
    category_label: str = ""
    color: str = ""
    language: str = ""
    stars: int = 0
    license: str = ""
    topics: tuple[str, ...] = ()
    archived: bool = False
    tags: tuple[str, ...] = ()
    topic_count: int = 0
    status: str = DEFAULT_STATUS
    status_label: str = ""
    status_color: str = ""
    version: str = ""
    featured: bool = False
    updated_at: Any = None


@dataclass(frozen=True, slots=True)
class PortfolioModel:
    """The complete portfolio landing model."""

    eyebrow: str = "Projects"
    headline: str = "Every project on this site."
    lede: str = ""
    focus: tuple[PortfolioFocus, ...] = ()
    projects: tuple[PortfolioProject, ...] = ()
    featured: tuple[PortfolioProject, ...] = ()


def _year(project: Any) -> int:
    created = getattr(project, "created_at", None)
    return created.year if created else 0


def _code(project: Any) -> str:
    return "PRJ-%02d" % (getattr(project, "id", 0) or 0)


def build_portfolio_model(
    projects: list[Any],
    *,
    site_description: str = "",
    is_homepage: bool = False,
) -> PortfolioModel:
    """Build the portfolio landing model from the published projects.

    The directory is the full catalogue; the homepage is the hybrid view of
    the same work. The headline is the only copy that differs: the home has
    to say something of its own rather than repeat the directory's title
    word for word.
    """
    cards: list[PortfolioProject] = []

    for project in projects:
        style = getattr(project, "landing_style", "") or "minimal"

        owner = getattr(project, "github_owner", "") or ""
        repository = getattr(project, "github_repository", "") or ""
        repo = f"{owner}/{repository}" if owner and repository else ""

        category = (getattr(project, "category", "") or "").strip().lower()
        if not category:
            category = DEFAULT_CATEGORY

        language = (getattr(project, "language", "") or "").strip()

        topics = tuple(getattr(project, "topics", None) or ())

        # A repository carries its own topics, and some of them carry a
        # dozen. The row of the inventory counts them rather than laying
        # them out: a dozen chips in one cell turns the row into a wall.
        # They are listed on the project's own page, and the filter still
        # matches on every one of them.
        shown_topics: list[str] = []
        for topic in topics:
            topic = str(topic).strip()
            if not topic or topic in shown_topics:
                continue
            if topic == (category or "") or topic == (language or ""):
                continue
            shown_topics.append(topic)

        status = status_key(getattr(project, "status", "") or "")

        cards.append(
            PortfolioProject(
                code=_code(project),
                title=getattr(project, "title", "") or "",
                slug=getattr(project, "slug", "") or "",
                summary=getattr(project, "summary", "") or "",
                url=f"/projects/{getattr(project, 'slug', '')}",
                style=style,
                repo=repo,
                year=_year(project),
                docs=bool(getattr(project, "docs_enabled", False)),
                category=category,
                category_label=category_label(category),
                color=category_color(category),
                language=language,
                stars=int(getattr(project, "github_stars", 0) or 0),
                license=(getattr(project, "license", "") or "").strip(),
                topics=topics,
                archived=bool(getattr(project, "archived", False)),
                tags=project_tags(project),
                topic_count=len(shown_topics),
                status=status,
                status_label=STATUS_LABELS[status],
                status_color=STATUS_COLORS[status],
                version=(getattr(project, "version", "") or "").strip(),
                featured=bool(getattr(project, "featured", False)),
                updated_at=getattr(project, "updated_at", None),
            )
        )

    return PortfolioModel(
        eyebrow="Portfolio",
        headline="Things I build." if is_homepage else "Every project on this site.",
        lede=(
            site_description
            or "Each project carries its own landing layout, its own theme and its own body copy."
        ),
        focus=focus_areas(projects),
        projects=tuple(cards),
        featured=tuple(card for card in cards if card.featured)[:FEATURED_LIMIT],
    )
