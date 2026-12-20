"""End-to-end coverage for project layouts and project navigation."""

from uuid import uuid4

import pytest

from app.extensions import db
from app.models import Project, SiteSettings

pytestmark = pytest.mark.e2e


def test_a_focus_area_survives_the_page_it_opens(app, app_server, page):
    """A focus area the reader chose is still chosen on the next page.

    The reader picks an area on the toolbar and opens a project from the
    narrowed list. The narrowing has to still be there when the project
    opens, or the choice is lost the moment it is acted on.
    """
    slug = f"filtered-project-{uuid4().hex[:10]}"
    other_slug = f"other-project-{uuid4().hex[:10]}"

    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        settings.site_layout = "shell"
        db.session.add_all(
            [
                Project(
                    title="Filtered Project",
                    slug=slug,
                    summary="A project in one area",
                    body="Readable project content.",
                    published=True,
                    category="network",
                ),
                Project(
                    title="Other Project",
                    slug=other_slug,
                    body="A project in another area",
                    published=True,
                    category="platform",
                ),
            ]
        )
        db.session.commit()
        project_ids = [
            project.id
            for project in db.session.execute(
                db.select(Project).where(Project.slug.in_([slug, other_slug]))
            ).scalars()
        ]

    try:
        page.goto(f"{app_server}/projects/{slug}")
        chip = page.locator('[data-portfolio-filter="Networking"]')
        chip.wait_for()
        chip.click()

        filter_box = page.locator("#shell-tree-filter")
        assert filter_box.input_value() == "Networking"
        assert chip.get_attribute("aria-pressed") == "true"

        # The narrowing is in force: the project in the other area is gone
        # from the navigator.
        assert page.locator(".shell-tree-children .shell-tree-item:not([hidden])").count() == 1

        # Open the project the way a reader does — from the narrowed list.
        page.locator(".shell-tree-children .shell-tree-item:not([hidden])").first.click()
        page.wait_for_load_state("networkidle")

        assert filter_box.input_value() == "Networking", (
            "the focus area was dropped when the project opened"
        )
        assert (
            page.locator('[data-portfolio-filter="Networking"]').get_attribute("aria-pressed")
            == "true"
        )
        assert page.locator(".shell-tree-children .shell-tree-item:not([hidden])").count() == 1

        # Choosing the area again clears it, and it stays cleared.
        page.locator('[data-portfolio-filter="Networking"]').click()
        assert filter_box.input_value() == ""
        page.reload(wait_until="networkidle")
        assert filter_box.input_value() == ""
    finally:
        with app.app_context():
            for project_id in project_ids:
                project = db.session.get(Project, project_id)
                if project is not None:
                    db.session.delete(project)
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            db.session.commit()


def test_the_projects_are_in_the_navigator_only_where_they_belong(app, app_server, page):
    """The navigator carries the projects where the page is about them.

    The projects are the whole of the pages about them, so the navigator
    lists all of them there and remembers a chosen focus area across loads.
    On any other page the list is shown only while the reader narrows it to
    a focus area for that page, and a page loaded with nothing chosen
    carries none of them.
    """
    slug = f"scoped-project-{uuid4().hex[:10]}"
    other_slug = f"scoped-other-{uuid4().hex[:10]}"

    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        settings.site_layout = "shell"
        db.session.add_all(
            [
                Project(
                    title="Scoped Project",
                    slug=slug,
                    summary="A project in one area",
                    body="Readable project content.",
                    published=True,
                    category="network",
                ),
                Project(
                    title="Scoped Other",
                    slug=other_slug,
                    body="A project in another area",
                    published=True,
                    category="platform",
                ),
            ]
        )
        db.session.commit()
        project_ids = [
            project.id
            for project in db.session.execute(
                db.select(Project).where(Project.slug.in_([slug, other_slug]))
            ).scalars()
        ]

    def in_the_navigator():
        """Return the projects the navigator is showing."""
        return page.locator(".shell-tree-children .shell-tree-item:visible").count()

    def listed():
        """Return every project the navigator carries."""
        return page.locator(".shell-tree-children .shell-tree-item").count()

    try:
        page.goto(f"{app_server}/posts", wait_until="networkidle")

        # Nothing is chosen, so the navigator carries no projects at all.
        assert page.locator("[data-shell-project-list]").is_hidden()
        assert in_the_navigator() == 0

        # A focus area the reader holds brings the projects it names.
        page.locator('[data-portfolio-filter="Networking"]').click()
        page.wait_for_timeout(200)
        assert in_the_navigator() == 1

        # The narrowing does not leak to the next page.
        page.goto(f"{app_server}/posts", wait_until="networkidle")
        assert page.locator("#shell-tree-filter").input_value() == ""
        assert page.locator("[data-shell-project-list]").is_hidden()
        assert in_the_navigator() == 0

        # The pages about the projects carry all of them and keep a choice.
        page.goto(f"{app_server}/projects", wait_until="networkidle")
        assert in_the_navigator() == listed()

        page.locator('[data-portfolio-filter="Networking"]').click()
        page.wait_for_timeout(200)
        assert page.locator("#shell-tree-filter").input_value() == "Networking"
        assert page.locator("#shell-tree-filter-active").is_visible()
        page.reload(wait_until="networkidle")
        assert page.locator("#shell-tree-filter").input_value() == "Networking"
        assert page.locator("#shell-tree-filter-active").is_visible()
        assert in_the_navigator() == 1

        # Clearing the held focus area brings the whole list back and stays cleared.
        page.locator("#shell-tree-filter-clear").click()
        page.wait_for_timeout(200)
        assert page.locator("#shell-tree-filter").input_value() == ""
        assert page.locator("#shell-tree-filter-active").is_hidden()
        assert in_the_navigator() == listed()
        page.reload(wait_until="networkidle")
        assert page.locator("#shell-tree-filter").input_value() == ""
        assert in_the_navigator() == listed()
    finally:
        with app.app_context():
            for project_id in project_ids:
                project = db.session.get(Project, project_id)
                if project is not None:
                    db.session.delete(project)
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            db.session.commit()


def test_project_page_responsive_and_projects_disclosure_keyboard(app, app_server, page):
    slug = f"responsive-project-{uuid4().hex[:10]}"
    child_slug = f"dropdown-project-{uuid4().hex[:10]}"

    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_settings = (
            settings.show_projects_in_menu,
            settings.projects_menu_label,
            settings.homepage_kind,
            settings.homepage_target_id,
        )
        settings.show_projects_in_menu = True
        settings.projects_menu_label = "Projects"
        settings.homepage_kind = "blog"
        settings.homepage_target_id = None
        db.session.add_all(
            [
                Project(
                    title="Responsive Project",
                    slug=slug,
                    summary="A project landing page",
                    body="Readable project content.",
                    published=True,
                    landing_style="product",
                    show_in_nav=True,
                ),
                Project(
                    title="Dropdown Project",
                    slug=child_slug,
                    body="Dropdown entry",
                    published=True,
                ),
            ]
        )
        db.session.commit()
        project_ids = [
            project.id
            for project in db.session.execute(
                db.select(Project).where(Project.slug.in_([slug, child_slug]))
            ).scalars()
        ]

    try:
        for width in (390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(f"{app_server}/projects/{slug}")
            page.get_by_role("heading", name="Responsive Project").wait_for()
            dimensions = page.evaluate(
                "({ viewport: document.documentElement.clientWidth, "
                "content: document.documentElement.scrollWidth })"
            )
            assert dimensions["content"] <= dimensions["viewport"] + 1

        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{app_server}/")
        toggle = page.get_by_role("button", name="Show all Projects")
        toggle.focus()
        page.keyboard.press("Enter")
        assert toggle.get_attribute("aria-expanded") == "true"
        page.get_by_role("link", name="Dropdown Project").wait_for(state="visible")
    finally:
        with app.app_context():
            for project_id in project_ids:
                project = db.session.get(Project, project_id)
                if project is not None:
                    db.session.delete(project)
            settings = SiteSettings.get_instance()
            (
                settings.show_projects_in_menu,
                settings.projects_menu_label,
                settings.homepage_kind,
                settings.homepage_target_id,
            ) = previous_settings
            db.session.commit()


def test_every_landing_layout_fits_every_width(app, app_server, page):
    slugs = {}
    with app.app_context():
        for style in ("product", "showcase", "documentation", "minimal", "terminal", "shell"):
            slug = f"layout-{style}-{uuid4().hex[:8]}"
            slugs[style] = slug
            db.session.add(
                Project(
                    title=f"{style.title()} Layout",
                    slug=slug,
                    summary="A project landing page",
                    body="Readable project content.",
                    published=True,
                    landing_style=style,
                    repo_url="https://github.com/dbowm91/blog",
                )
            )
        db.session.commit()
        project_ids = [
            project.id
            for project in db.session.execute(
                db.select(Project).where(Project.slug.in_(list(slugs.values())))
            ).scalars()
        ]

    try:
        for style, slug in slugs.items():
            for width in (390, 768, 1280):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(f"{app_server}/projects/{slug}")
                page.get_by_role("heading", level=1, name=f"{style.title()} Layout").wait_for()
                dimensions = page.evaluate(
                    "({ viewport: document.documentElement.clientWidth, "
                    "content: document.documentElement.scrollWidth })"
                )
                assert dimensions["content"] <= dimensions["viewport"] + 1, (
                    f"{style} overflows at {width}px"
                )
    finally:
        with app.app_context():
            for project_id in project_ids:
                project = db.session.get(Project, project_id)
                if project is not None:
                    db.session.delete(project)
            db.session.commit()


def test_the_documentation_layout_keeps_the_body_in_the_wide_column(app, app_server, page):
    slug = f"docs-layout-{uuid4().hex[:10]}"
    with app.app_context():
        db.session.add(
            Project(
                title="Docs Layout",
                slug=slug,
                body="Readable project content.",
                published=True,
                landing_style="documentation",
                repo_url="https://github.com/dbowm91/blog",
            )
        )
        db.session.commit()
        project_ids = [
            project.id
            for project in db.session.execute(
                db.select(Project).where(Project.slug == slug)
            ).scalars()
        ]

    try:
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{app_server}/projects/{slug}")
        page.get_by_role("heading", level=1, name="Docs Layout").wait_for()
        widths = page.evaluate(
            "(() => {"
            " const main = document.querySelector('.project-docs-main');"
            " const rail = document.querySelector('.project-docs-rail');"
            " return { main: main ? main.getBoundingClientRect().width : 0,"
            "         rail: rail ? rail.getBoundingClientRect().width : 0 };"
            "})()"
        )
        assert widths["rail"] > 0
        assert widths["main"] > widths["rail"]
    finally:
        with app.app_context():
            for project_id in project_ids:
                project = db.session.get(Project, project_id)
                if project is not None:
                    db.session.delete(project)
            db.session.commit()


def test_the_product_layout_renders_the_feature_grid(app, app_server, page):
    slug = f"feature-grid-{uuid4().hex[:10]}"
    with app.app_context():
        db.session.add(
            Project(
                title="Feature Grid",
                slug=slug,
                summary="A project landing page",
                body="Readable project content.",
                published=True,
                landing_style="product",
                features=[
                    {"title": "Single-writer scheduling", "text": "One process owns the queue."},
                    {"title": "Typed configuration", "text": "Every value has an origin."},
                ],
            )
        )
        db.session.commit()
        project_ids = [
            project.id
            for project in db.session.execute(
                db.select(Project).where(Project.slug == slug)
            ).scalars()
        ]

    try:
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{app_server}/projects/{slug}")
        page.get_by_role("heading", name="Single-writer scheduling").wait_for()
        assert page.get_by_role("heading", name="Typed configuration").is_visible()
    finally:
        with app.app_context():
            for project_id in project_ids:
                project = db.session.get(Project, project_id)
                if project is not None:
                    db.session.delete(project)
            db.session.commit()
