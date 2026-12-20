"""The shell chrome: the tree navigator, the toolbar, the properties panel
and the status bar.

The blog's ``classic`` chrome is a navbar, a content column and a footer.
The ``shell`` chrome frames the public pages the way an engineering
workspace does: a topbar, a toolbar, a tree navigator down the left, a
properties panel on the right and a status bar along the bottom.

This service builds the model those four regions render from. It reads the
published projects and pages, the current request, and the site settings —
and it never writes. Every value it returns is a plain dataclass, so the
templates stay free of query logic.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# The glyph a page is drawn with in the tree, by its slug. The names are the
# ones the template knows; the template holds the paths themselves.
_PAGE_ICONS = {
    "about": "user",
    "contact": "mail",
}


@dataclass(frozen=True, slots=True)
class ShellNode:
    """One entry in the tree navigator.

    A node with children is a group; the children are the pages or projects
    that hang under it. ``search`` carries the extra words the navigator
    matches against — for a project, the tags it is filed under. ``icon``
    names the glyph the entry is drawn with.
    """

    key: str
    label: str
    url: str
    meta: str = ""
    is_active: bool = False
    children: tuple["ShellNode", ...] = ()
    search: str = ""
    is_page: bool = False
    icon: str = ""


@dataclass(frozen=True, slots=True)
class ShellChip:
    """One chip in the toolbar.

    A chip is either a place (``kind`` is ``"link"``) or a filter (``kind`` is
    ``"filter"``). A filter carries the colour of the thing it filters by.
    """

    label: str
    url: str = ""
    is_active: bool = False
    kind: str = "link"
    color: str = ""
    count: int = 0


@dataclass(frozen=True, slots=True)
class ShellFeatured:
    """One project in the featured shortlist the properties panel carries."""

    title: str
    url: str
    summary: str = ""
    code: str = ""
    color: str = ""
    stars: int = 0
    status_label: str = ""


@dataclass(frozen=True, slots=True)
class ShellProperty:
    """One row in the properties panel."""

    label: str
    value: str


@dataclass(frozen=True, slots=True)
class ShellAction:
    """One button in the properties panel."""

    label: str
    url: str
    is_primary: bool = False


@dataclass(frozen=True, slots=True)
class ShellStatus:
    """One item in the status bar."""

    label: str
    value: str = ""
    is_end: bool = False
    is_led: bool = False


@dataclass(frozen=True, slots=True)
class ShellPaletteItem:
    """One entry in the command palette index."""

    label: str
    url: str
    kind: str = "page"
    meta: str = ""


@dataclass(frozen=True, slots=True)
class ShellFocus:
    """One focus area on the toolbar: a category of projects."""

    label: str
    count: int
    color: str


@dataclass(frozen=True, slots=True)
class ShellModel:
    """The complete shell chrome model."""

    nodes: tuple[ShellNode, ...] = ()
    featured: tuple[ShellFeatured, ...] = ()
    show_featured: bool = False
    toolbar_label: str = "Site"
    toolbar_chips: tuple[ShellChip, ...] = ()
    toolbar_count: str = ""
    toolbar_note: str = ""
    properties_title: str = "Properties"
    properties_heading: str = ""
    properties_sub: str = ""
    properties_note: str = ""
    properties: tuple[ShellProperty, ...] = ()
    properties_tags: tuple[str, ...] = ()
    actions: tuple[ShellAction, ...] = ()
    is_contact: bool = False
    status: tuple[ShellStatus, ...] = ()
    status_right: str = ""
    palette: tuple[ShellPaletteItem, ...] = ()
    show_blog_sections: bool = False
    is_projects_page: bool = False
    project_previous: ShellNode | None = None
    project_next: ShellNode | None = None


def _endpoint() -> str:
    from flask import request

    try:
        return request.endpoint or ""
    except RuntimeError:
        return ""


def _path() -> str:
    from flask import request

    try:
        return request.path
    except RuntimeError:
        return ""


def _project_url(project: Any) -> str:
    from flask import url_for

    try:
        return url_for("public.project", slug=project.slug)
    except Exception:
        return "/projects"


def _published_projects() -> list[Any]:
    try:
        from app.services.projects import list_published_projects

        return list_published_projects()
    except Exception:
        logger.warning("shell: could not list the published projects", exc_info=True)
        return []


def _published_pages() -> list[Any]:
    try:
        from app.services.navigation import resolve_page_menu

        return list(resolve_page_menu())
    except Exception:
        logger.warning("shell: could not list the published pages", exc_info=True)
        return []


def _is_active(url: str, path: str) -> bool:
    return bool(url) and url != "/" and path.startswith(url)


def _is_contact_page() -> bool:
    """Return whether the page being read is the contact page.

    The contact page is the one page whose properties are facts about the
    author rather than facts about the site or about a project. The
    properties panel says those facts instead of the site's, so the page
    states the author's details once and once only.
    """
    if _endpoint() != "public.page":
        return False

    return _path().rstrip("/").rsplit("/", 1)[-1] == "contact"


def _is_projects_page() -> bool:
    """Return whether the page being read is one of the projects.

    The projects are the whole of these two pages, so the navigator lists
    all of them there. On any other page the list is noise, and it earns
    its place only when the reader has narrowed it to a focus area.
    """
    return _endpoint() in ("public.projects_index", "public.project")


def _project_code(project: Any) -> str:
    """Return the PRJ code a project is filed under."""
    return "PRJ-%02d" % (getattr(project, "id", 0) or 0)


def _project_year(project: Any) -> int:
    created = getattr(project, "created_at", None)
    return created.year if created else 0


def _project_meta(project: Any) -> str:
    """Return the meta shown against a project in the tree.

    It reads the way a file listing does: the code, then the year.
    """
    code = _project_code(project)
    year = _project_year(project)
    return f"{code} · {year}" if year else code


def _project_search(project: Any) -> str:
    """Return the extra words a project is found by in the navigator.

    The tags are the same ones the inventory is filtered by, so typing a tag
    in the navigator finds the projects that carry it.
    """
    try:
        from app.services.portfolio import project_tags

        return " ".join(project_tags(project))
    except Exception:
        logger.warning("shell: could not list the tags of a project", exc_info=True)
        return ""


def _site_identifier(projects: list[Any]) -> str:
    """Return who is behind the site, as the status bar names them.

    The identifier is the owners of the published work — "dbowm91 / eggstack"
    — which is a fact about the site rather than a count of it.
    """
    owners: list[str] = []

    for project in projects:
        owner = (getattr(project, "github_owner", "") or "").strip()
        if owner and owner not in owners:
            owners.append(owner)

    return " / ".join(owners[:2])


def _build_nodes() -> tuple[ShellNode, ...]:
    from flask import url_for

    path = _path()
    endpoint = _endpoint()

    try:
        home_url = url_for("public.index")
        posts_url = url_for("public.posts")
        projects_url = url_for("public.projects_index")
    except Exception:
        return ()

    projects = _published_projects()
    pages = _published_pages()

    project_children = tuple(
        ShellNode(
            key=f"project:{project.slug}",
            label=project.title,
            url=_project_url(project),
            meta=_project_meta(project),
            is_active=_is_active(_project_url(project), path),
            search=_project_search(project),
            icon="repo",
        )
        for project in projects
    )

    nodes: list[ShellNode] = [
        ShellNode(
            key="home",
            label="Home",
            url=home_url,
            is_active=endpoint == "public.index",
            icon="home",
        ),
        ShellNode(
            key="posts",
            label="Posts",
            url=posts_url,
            is_active=endpoint in ("public.posts", "public.post", "public.tag", "public.archive"),
            icon="posts",
        ),
    ]

    if projects:
        nodes.append(
            ShellNode(
                key="projects",
                label="Projects",
                url=projects_url,
                meta=str(len(projects)),
                is_active=endpoint in ("public.projects_index", "public.project"),
                children=project_children,
                icon="repo",
            )
        )

    # The pages are not a group of their own. A page is a place the reader can
    # go, so it sits in the list beside the other places rather than behind a
    # "Pages" heading that has to be opened before it can be reached.
    for page in pages:
        try:
            page_url = url_for("public.page", slug=page.slug)
        except Exception:
            continue
        nodes.append(
            ShellNode(
                key=f"page:{page.slug}",
                label=page.title,
                url=page_url,
                is_active=_is_active(page_url, path),
                is_page=True,
                icon=_page_icon(page.slug),
            )
        )

    return tuple(nodes)


def _project_siblings(projects: list[Any]) -> tuple[ShellNode | None, ShellNode | None]:
    """Return the projects either side of the one being read.

    The pager at the foot of a project page moves between the projects in the
    order the directory lists them, so the reader can walk the set without
    going back to the index.
    """
    slug = _path().rstrip("/").rsplit("/", 1)[-1]
    index = next(
        (position for position, project in enumerate(projects) if project.slug == slug),
        None,
    )
    if index is None:
        return (None, None)

    def node_for(position: int) -> ShellNode | None:
        if position < 0 or position >= len(projects):
            return None
        project = projects[position]
        return ShellNode(
            key=f"project:{project.slug}",
            label=project.title,
            url=_project_url(project),
            meta=_project_meta(project),
        )

    return (node_for(index - 1), node_for(index + 1))


def _page_icon(slug: str) -> str:
    """Return the glyph a page is drawn with in the tree.

    A page is named for what it is — a way to reach the author, a way to get
    in touch — so the well-known ones carry the glyph of their trade. The
    rest fall back to the plain document.
    """
    return _PAGE_ICONS.get((slug or "").strip().lower(), "doc")


def _build_focus(projects: list[Any]) -> tuple[ShellFocus, ...]:
    """Return the focus areas the toolbar carries.

    The focus areas come from the portfolio service, so the toolbar and the
    inventory never disagree about what a project is filed under.
    """
    try:
        from app.services.portfolio import focus_areas

        return tuple(
            ShellFocus(label=area.label, count=area.count, color=area.color)
            for area in focus_areas(projects)
        )
    except Exception:
        logger.warning("shell: could not list the focus areas", exc_info=True)
        return ()


def _build_featured(projects: list[Any]) -> tuple[ShellFeatured, ...]:
    """Return the featured shortlist the properties panel carries.

    A featured project is one the author has put their hand up for. The list
    is read from the projects themselves, so there is no second copy of it to
    keep in step, and it is capped: a shortlist that fills the panel is not a
    shortlist.
    """
    from app.services.portfolio import FEATURED_LIMIT, category_color, status_label

    entries: list[ShellFeatured] = []

    for project in projects:
        if not getattr(project, "featured", False):
            continue

        category = (getattr(project, "category", "") or "").strip().lower()
        entries.append(
            ShellFeatured(
                title=getattr(project, "title", "") or "",
                url=_project_url(project),
                summary=(getattr(project, "summary", "") or "").strip(),
                code=_project_code(project),
                color=category_color(category),
                stars=int(getattr(project, "github_stars", 0) or 0),
                status_label=status_label(getattr(project, "status", "") or ""),
            )
        )
        if len(entries) >= FEATURED_LIMIT:
            break

    return tuple(entries)


def _build_toolbar(projects: list[Any]) -> tuple[str, tuple[ShellChip, ...], str, str]:
    """Return the toolbar label, its chips, the count and the note.

    The chips are the **focus areas** — the categories the work is grouped by.
    They are filters rather than places, and a filter belongs on the toolbar
    where the section is named, not down in a panel beside the document.

    The projects themselves are no longer chips. The navigator down the left
    already lists every one of them, and a toolbar that held eight of them
    held a second index of the site: the same projects, in the same order,
    in the wrong place.
    """
    endpoint = _endpoint()
    count = f"{len(projects)} project{'' if len(projects) == 1 else 's'}"

    label = "Projects" if endpoint in ("public.projects_index", "public.project") else "Site"

    chips = tuple(
        ShellChip(
            label=area.label,
            kind="filter",
            color=area.color,
            count=area.count,
        )
        for area in _build_focus(projects)
    )

    return label, chips, count, ""


def _stars_are_shown() -> bool:
    """Return whether the site shows the projects' GitHub star counts.

    The switch lives in the site settings and is off by default. A site
    whose settings cannot be read hides the counts: a broken read must not
    put back a number the owner has turned off.
    """
    try:
        from app.services.site_settings import read_site_settings

        settings = read_site_settings()
    except Exception:
        logger.warning("shell: could not read the site settings", exc_info=True)
        return False

    return bool(getattr(settings, "show_github_stars", False))


def _build_properties(
    projects: list[Any],
) -> tuple[
    str,
    str,
    str,
    str,
    tuple[ShellProperty, ...],
    tuple[str, ...],
    tuple[ShellAction, ...],
]:
    """Return the properties panel for the current request.

    The panel reads the way a file's properties read: a name, a line of
    description, then the facts — and the buttons that act on it.
    """
    from flask import url_for

    endpoint = _endpoint()
    identifier = _site_identifier(projects)

    if endpoint == "public.project":
        from app.services.projects import get_published_project

        slug = _path().rstrip("/").rsplit("/", 1)[-1]
        project = None
        try:
            project = get_published_project(slug)
        except Exception:
            project = None

        if project is not None:
            from app.services.portfolio import category_label, license_label, status_label

            if getattr(project, "archived", False):
                state = "Archived"
            else:
                state = status_label(getattr(project, "status", ""))

            rows = [
                ShellProperty(label="Code", value=_project_code(project)),
                ShellProperty(label="Status", value=state),
            ]
            version = (getattr(project, "version", "") or "").strip()
            if version:
                rows.append(ShellProperty(label="Version", value=version))
            language = (getattr(project, "language", "") or "").strip()
            if language:
                rows.append(ShellProperty(label="Language", value=language))
            licence = license_label(getattr(project, "license", ""))
            if licence:
                rows.append(ShellProperty(label="License", value=licence))
            category = (getattr(project, "category", "") or "").strip()
            if category:
                rows.append(ShellProperty(label="Category", value=category_label(category)))
            star_count = int(getattr(project, "github_stars", 0) or 0)
            if star_count and _stars_are_shown():
                rows.append(ShellProperty(label="Stars", value=str(star_count)))
            year = _project_year(project)
            if year:
                rows.append(ShellProperty(label="Year", value=str(year)))
            rows.append(ShellProperty(label="Slug", value=project.slug))
            if project.github_owner and project.github_repository:
                rows.append(
                    ShellProperty(
                        label="Repository",
                        value=f"{project.github_owner}/{project.github_repository}",
                    )
                )

            actions: list[ShellAction] = []
            if project.repo_url:
                actions.append(
                    ShellAction(label="Open project", url=project.repo_url, is_primary=True)
                )
            try:
                actions.append(
                    ShellAction(label="All projects", url=url_for("public.projects_index"))
                )
            except Exception:
                pass

            topics = tuple(getattr(project, "topics", None) or ())

            return (
                "Properties",
                project.title,
                project.summary or "",
                f"{state} · {_project_code(project)}",
                tuple(rows),
                topics,
                tuple(actions),
            )

    if _is_contact_page():
        # The contact page's properties are the author's own details, and the
        # panel draws them from the contact template's shared block. The
        # site's own facts — the name, the role, the identifier — are not
        # repeated here: the panel is saying something else.
        return (
            "Contact",
            "",
            "",
            "",
            (),
            (),
            (),
        )

    # The site-level panel carries no counts of its own. The counts live on the
    # status bar along the bottom of the frame, and the panel is given over to
    # the shortlist — the one place the featured projects are drawn.
    actions = []
    try:
        actions.append(
            ShellAction(label="All projects", url=url_for("public.projects_index"), is_primary=True)
        )
    except Exception:
        pass

    from app.config import APP_DESCRIPTION, APP_TITLE

    return (
        "Site",
        APP_TITLE,
        APP_DESCRIPTION,
        identifier,
        (),
        (),
        tuple(actions),
    )


def _build_status(projects: list[Any]) -> tuple[tuple[ShellStatus, ...], str]:
    """Return the status bar items and the identifier shown on the right."""
    from flask import url_for

    endpoint = _endpoint()
    identifier = _site_identifier(projects)

    # The bar says the site is online. It does not count the work — the
    # counts are a fact the page already states elsewhere, and a status bar
    # that repeats them reads as a second, older copy of the page.
    items = [
        ShellStatus(label="online", value="", is_led=True),
    ]

    if endpoint == "public.project":
        slug = _path().rstrip("/").rsplit("/", 1)[-1]
        items.append(ShellStatus(label="page", value=slug, is_end=True))
    else:
        try:
            items.append(ShellStatus(label="view", value=url_for("public.index"), is_end=True))
        except Exception:
            items.append(ShellStatus(label="view", value="/", is_end=True))

    return tuple(items), identifier


def _build_palette(nodes: tuple[ShellNode, ...]) -> tuple[ShellPaletteItem, ...]:
    """Return the command palette index.

    The index is the site structure the tree navigator already carries, so
    the palette and the tree never disagree about what exists.
    """
    items: list[ShellPaletteItem] = []
    for node in nodes:
        items.append(
            ShellPaletteItem(
                label=node.label,
                url=node.url,
                kind="page" if node.is_page else "section",
                meta=node.meta,
            )
        )
        for child in node.children:
            items.append(
                ShellPaletteItem(
                    label=child.label,
                    url=child.url,
                    kind=node.label.lower(),
                    meta=child.meta,
                )
            )

    try:
        from app.models import Post

        posts = Post.query.filter_by(published=True).order_by(Post.created_at.desc()).all()
    except Exception:
        logger.warning(
            "shell: could not list published posts for the command palette", exc_info=True
        )
        posts = []

    from flask import url_for

    items.extend(
        ShellPaletteItem(
            label=post.title,
            url=url_for("public.post", slug=post.slug),
            kind="post",
        )
        for post in posts
    )
    return tuple(items)


def resolve_shell_model() -> ShellModel:
    """Build the shell chrome model for the current request.

    A failure anywhere in here must not take the page down: the shell is
    decoration, and a broken decoration falls back to an empty one.
    """
    try:
        projects = _published_projects()
        toolbar_label, toolbar_chips, toolbar_count, toolbar_note = _build_toolbar(projects)
        (
            properties_title,
            properties_heading,
            properties_sub,
            properties_note,
            properties,
            properties_tags,
            actions,
        ) = _build_properties(projects)
        status, status_right = _build_status(projects)
        nodes = _build_nodes()
        previous, following = _project_siblings(projects)
        return ShellModel(
            nodes=nodes,
            # The focus areas are drawn on the toolbar now — they are the
            # filters, and a filter belongs beside the section it narrows.
            # The panel is given over to the featured shortlist instead.
            featured=_build_featured(projects),
            show_featured=_endpoint() in ("public.index", "public.projects_index"),
            toolbar_label=toolbar_label,
            toolbar_chips=toolbar_chips,
            toolbar_count=toolbar_count,
            toolbar_note=toolbar_note,
            properties_title=properties_title,
            properties_heading=properties_heading,
            properties_sub=properties_sub,
            properties_note=properties_note,
            properties=properties,
            properties_tags=properties_tags,
            actions=actions,
            is_contact=_is_contact_page(),
            status=status,
            status_right=status_right,
            palette=_build_palette(nodes),
            show_blog_sections=_endpoint() == "public.posts",
            is_projects_page=_is_projects_page(),
            project_previous=previous,
            project_next=following,
        )
    except Exception:
        logger.warning("shell: could not build the shell model", exc_info=True)
        return ShellModel()
