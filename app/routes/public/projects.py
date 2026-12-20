"""Public routes for the project directory and the project landing pages."""

from __future__ import annotations

import logging
from typing import Any

from flask import abort, render_template
from flask.typing import ResponseReturnValue

from app import limiter
from app.services import projects as project_service
from app.middleware.rate_limit import PUBLIC_READ_LIMIT

logger = logging.getLogger(__name__)

_REGISTERED_BLUEPRINTS: set[str] = set()


def render_project(
    project: Any,
    is_homepage: bool = False,
    is_preview: bool = False,
) -> ResponseReturnValue:
    """Render the landing page of a project.

    The renderer is shared by the project route, the homepage dispatcher and
    the administrator preview, so there is one Markdown and theme path.
    """
    theme_scope = project_service.resolve_project_theme_scope(project)
    return render_template(
        "projects/landing.html",
        project=project,
        landing_style=project_service.resolve_landing_style(project),
        theme_scope=theme_scope,
        is_preview=is_preview,
        is_homepage=is_homepage,
    )


def render_portfolio_index(is_homepage: bool = False) -> ResponseReturnValue:
    """Render the portfolio landing page.

    The renderer is shared by the project directory and the homepage
    dispatcher, so the portfolio is built and painted in one place. The
    directory carries the full inventory; the homepage is the hybrid view,
    with its own headline, the featured shortlist and a link to the full
    catalogue rather than a second copy of every row.
    """
    from app.config import APP_DESCRIPTION

    from app.services.portfolio import build_portfolio_model

    projects = project_service.list_published_projects()
    portfolio = build_portfolio_model(
        projects,
        site_description=APP_DESCRIPTION,
        is_homepage=is_homepage,
    )
    return render_template(
        "projects/portfolio.html",
        portfolio=portfolio,
        is_homepage=is_homepage,
    )


def register_project_routes(public: Any) -> None:
    """Register the public project routes on the Blueprint.

    Registration is idempotent, matching the other public route modules.
    """
    if public.name in _REGISTERED_BLUEPRINTS:
        return
    _REGISTERED_BLUEPRINTS.add(public.name)

    @public.route("/projects")
    @limiter.limit(PUBLIC_READ_LIMIT)
    def projects_index() -> ResponseReturnValue:
        """The portfolio landing page.

        The directory is the front door of the site: every published project,
        framed as a set of cards with the counts and the categories that
        describe them.
        """
        return render_portfolio_index()

    @public.route("/projects/<slug>")
    @limiter.limit(PUBLIC_READ_LIMIT)
    def project(slug: str) -> ResponseReturnValue:
        """The landing page of a single published project.

        A draft is a 404 here for everybody. The preview of an unpublished
        project lives on an authenticated admin route.
        """
        found = project_service.get_published_project(slug)
        if found is None:
            abort(404)

        return render_project(found)
