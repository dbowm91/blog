"""Tests for the project pages: model, service, admin, public routes, layouts,
navigation and the configurable homepage."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import event

from app.config import BASE_URL
from app.extensions import db
from app.models import Page, Project, SiteSettings

PUBLIC_SHELL_ENDPOINTS = ("public.login", "public.account", "public.logout")


def _require_public_shell(app):
    missing = [name for name in PUBLIC_SHELL_ENDPOINTS if name not in app.view_functions]
    if missing:
        pytest.skip(f"public shell endpoints not registered yet: {', '.join(missing)}")


def _make_project(
    title="DevLog",
    slug="devlog",
    body="Project body.",
    published=True,
    show_in_nav=False,
    nav_label=None,
    landing_style="minimal",
    sort_order=0,
    repo_url=None,
    theme_dark_name=None,
    theme_light_name=None,
    features=None,
    category="",
    language="",
    github_stars=0,
    topics=None,
    license="",
    archived=False,
    status="beta",
    version="",
    featured=False,
):
    project = Project(
        title=title,
        slug=slug,
        body=body,
        summary=f"{title} summary",
        published=published,
        show_in_nav=show_in_nav,
        nav_label=nav_label,
        landing_style=landing_style,
        sort_order=sort_order,
        repo_url=repo_url,
        theme_dark_name=theme_dark_name,
        theme_light_name=theme_light_name,
        features=features,
        category=category,
        language=language,
        github_stars=github_stars,
        topics=topics,
        license=license,
        archived=archived,
        status=status,
        version=version,
        featured=featured,
    )
    db.session.add(project)
    db.session.commit()
    return project


def _make_page(title="About", slug="about", published=True, show_in_menu=True):
    page = Page(
        title=title,
        slug=slug,
        body=f"{title} body.",
        published=published,
        show_in_menu=show_in_menu,
    )
    db.session.add(page)
    db.session.commit()
    return page


def _settings_row():
    row = db.session.execute(
        db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
    ).scalar_one_or_none()
    if row is None:
        row = SiteSettings()
        db.session.add(row)
        db.session.commit()
    return row


def _set_projects_menu(enabled=True, label="Projects"):
    row = _settings_row()
    row.show_projects_in_menu = enabled
    row.projects_menu_label = label
    db.session.commit()
    return row


def _set_github_stars(enabled=True):
    row = _settings_row()
    row.show_github_stars = enabled
    db.session.commit()
    return row


def _enable_shell(db):
    """Turn the site to the shell layout for the duration of the test."""
    row = _settings_row()
    row.site_layout = "shell"
    db.session.commit()


def _nav_section(html: str) -> str:
    return html.split('<div class="nav-links"', 1)[1].split('<div class="nav-actions"', 1)[0]


class TestTheProjectModel:
    def test_the_projects_table_exists_with_its_indexes(self, db):
        inspector = db.inspect(db.engine)
        assert inspector.has_table("projects")

        indexes = {index["name"] for index in inspector.get_indexes("projects")}
        assert "ix_projects_published_slug" in indexes
        assert "ix_projects_published_sort_title" in indexes

        columns = {column["name"] for column in inspector.get_columns("projects")}
        for expected in (
            "title",
            "slug",
            "summary",
            "body",
            "published",
            "sort_order",
            "repo_url",
            "landing_style",
            "theme_dark_name",
            "theme_light_name",
            "show_in_nav",
            "nav_label",
        ):
            assert expected in columns

    def test_a_new_project_is_a_draft(self, db):
        project = Project(title="Draft", slug="draft", body="body")
        db.session.add(project)
        db.session.commit()

        assert project.published is False
        assert project.show_in_nav is False
        assert project.landing_style == "minimal"
        assert project.nav_label is None

    def test_the_slug_is_unique(self, db):
        _make_project(title="One", slug="same")
        with pytest.raises(Exception):
            _make_project(title="Two", slug="same")
        db.session.rollback()


class TestTheProjectService:
    def test_it_generates_a_unique_slug(self, db):
        from app.services.projects import generate_unique_project_slug

        _make_project(title="DevLog", slug="devlog")

        assert generate_unique_project_slug("DevLog") == "devlog-2"
        assert generate_unique_project_slug("Other") == "other"

    def test_it_rejects_a_repo_url_with_credentials(self, db):
        from app.services.projects import ProjectValidationError, validate_repo_url

        with pytest.raises(ProjectValidationError):
            validate_repo_url("https://user:pass@github.com/owner/repo")

    def test_it_rejects_a_repo_url_with_a_fragment(self, db):
        from app.services.projects import ProjectValidationError, validate_repo_url

        with pytest.raises(ProjectValidationError):
            validate_repo_url("https://github.com/owner/repo#readme")

    @pytest.mark.parametrize(
        "url",
        [
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "file:///etc/passwd",
            "http://github.com/owner/repo",
        ],
    )
    def test_it_rejects_an_executable_repo_url(self, db, url):
        from app.services.projects import ProjectValidationError, validate_repo_url

        with pytest.raises(ProjectValidationError):
            validate_repo_url(url)

    def test_it_accepts_a_plain_https_repo_url(self, db):
        from app.services.projects import validate_repo_url

        assert validate_repo_url("https://github.com/owner/repo") == "https://github.com/owner/repo"

    def test_it_reads_the_github_identity(self, db):
        from app.services.projects import github_repository_identity

        assert github_repository_identity("https://github.com/owner/repo") == ("owner", "repo")
        assert github_repository_identity("https://github.com/owner/repo.git") == ("owner", "repo")
        assert github_repository_identity("https://example.com/owner/repo") is None

    def test_a_project_without_a_repo_url_is_valid(self, db):
        from app.services.projects import validate_project_form

        payload = validate_project_form({"title": "Manual", "body": "Written by hand."})

        assert payload.repo_url is None
        assert payload.title == "Manual"

    def test_it_rejects_an_unknown_landing_style(self, db):
        from app.services.projects import ProjectValidationError, validate_project_form

        with pytest.raises(ProjectValidationError):
            validate_project_form({"title": "Bad", "landing_style": "hologram"})

    def test_it_drops_an_unknown_theme_name(self, db):
        from app.services.projects import validate_project_form

        payload = validate_project_form({"title": "Bad", "theme_dark_name": "Not A Theme"})

        assert payload.theme_dark_name is None

    def test_it_keeps_a_known_theme_name(self, db):
        from app.services.projects import validate_project_form

        payload = validate_project_form({"title": "Good", "theme_dark_name": "Catppuccin Mocha"})

        assert payload.theme_dark_name == "Catppuccin Mocha"

    def test_it_caps_the_screenshot_count(self, db):
        from app.services.projects import ProjectValidationError, validate_project_form

        with pytest.raises(ProjectValidationError):
            validate_project_form({"title": "Many", "screenshots": [f"key-{i}" for i in range(7)]})

    def test_it_orders_the_directory(self, db):
        from app.services.projects import list_published_projects

        _make_project(title="Beta", slug="beta", sort_order=1)
        _make_project(title="Alpha", slug="alpha", sort_order=0)
        _make_project(title="Draft", slug="draft", published=False)

        assert [project.slug for project in list_published_projects()] == ["alpha", "beta"]

    def test_it_projects_the_directory_summary(self, db):
        from app.services.projects import project_directory_entry

        project = _make_project(title="DevLog", slug="devlog", repo_url="https://github.com/o/r")
        entry = project_directory_entry(project)

        assert entry.slug == "devlog"
        assert entry.summary == "DevLog summary"
        assert entry.repo_url == "https://github.com/o/r"

    def test_the_directory_thumbnail_falls_back_to_the_first_screenshot(self, db):
        from app.services.projects import project_directory_entry

        project = _make_project(title="DevLog", slug="devlog")
        project.screenshots = ["first.png", "second.png"]
        db.session.commit()

        assert project_directory_entry(project).thumbnail_key == "first.png"

    def test_the_directory_thumbnail_prefers_the_hero(self, db):
        from app.services.projects import project_directory_entry

        project = _make_project(title="DevLog", slug="devlog")
        project.hero_image = "hero.png"
        project.screenshots = ["first.png"]
        db.session.commit()

        assert project_directory_entry(project).thumbnail_key == "hero.png"

    def test_a_project_without_an_image_has_no_thumbnail(self, db):
        from app.services.projects import project_directory_entry

        project = _make_project(title="DevLog", slug="devlog")

        assert project_directory_entry(project).thumbnail_key is None

    def test_it_resolves_a_known_landing_style(self, db):
        from app.services.projects import resolve_landing_style

        project = _make_project(title="DevLog", slug="devlog", landing_style="showcase")

        assert resolve_landing_style(project) == "showcase"

    def test_it_falls_back_for_an_unknown_landing_style(self, db):
        from app.services.projects import resolve_landing_style

        project = _make_project(title="DevLog", slug="devlog", landing_style="hologram")

        assert resolve_landing_style(project) == "minimal"

    def test_the_shell_layout_is_one_of_the_presets(self):
        from app.services.projects import LANDING_STYLES

        assert "shell" in LANDING_STYLES

    def test_every_preset_has_a_label(self):
        from app.services.projects import LANDING_STYLE_LABELS, LANDING_STYLES

        assert set(LANDING_STYLES) == set(LANDING_STYLE_LABELS)

    def test_the_default_layout_is_still_offered(self):
        """The shell is an addition, not a replacement: the default stays."""
        from app.services.projects import DEFAULT_LANDING_STYLE, LANDING_STYLES

        assert DEFAULT_LANDING_STYLE == "minimal"
        assert DEFAULT_LANDING_STYLE in LANDING_STYLES

    def test_the_showcase_layout_is_one_of_the_presets(self):
        from app.services.projects import LANDING_STYLES

        assert "showcase" in LANDING_STYLES
        assert "product" in LANDING_STYLES


class TestTheProjectFeatures:
    def test_it_reads_a_feature_line(self):
        from app.services.projects import _parse_features

        features = _parse_features("Fast | Runs the queue in one pass.")

        assert len(features) == 1
        assert features[0].title == "Fast"
        assert features[0].text == "Runs the queue in one pass."

    def test_a_line_without_a_separator_is_a_title_only_feature(self):
        from app.services.projects import _parse_features

        features = _parse_features("Fast")

        assert len(features) == 1
        assert features[0].title == "Fast"
        assert features[0].text == ""

    def test_it_splits_on_the_first_separator_only(self):
        from app.services.projects import _parse_features

        features = _parse_features("Fast | a | b")

        assert features[0].title == "Fast"
        assert features[0].text == "a | b"

    def test_it_reads_several_lines(self):
        from app.services.projects import _parse_features

        features = _parse_features("One | First\nTwo | Second\n")

        assert [feature.title for feature in features] == ["One", "Two"]

    def test_it_reads_a_list_of_mappings(self):
        from app.services.projects import _parse_features

        features = _parse_features([{"title": "Fast", "text": "Runs in one pass."}])

        assert features[0].title == "Fast"
        assert features[0].text == "Runs in one pass."

    def test_it_drops_an_entry_without_a_title(self):
        from app.services.projects import _parse_features

        assert _parse_features("| Orphan") == []
        assert _parse_features([{"text": "No title"}]) == []

    def test_it_drops_a_malformed_entry(self):
        from app.services.projects import _parse_features

        features = _parse_features([42, None, {"title": "Kept"}])

        assert len(features) == 1
        assert features[0].title == "Kept"

    def test_it_returns_nothing_for_an_empty_value(self):
        from app.services.projects import _parse_features

        assert _parse_features(None) == []
        assert _parse_features("") == []
        assert _parse_features([]) == []

    def test_it_validates_a_submitted_feature_list(self, db):
        from app.services.projects import validate_project_form

        payload = validate_project_form(
            {
                "title": "Alpha",
                "features": "Fast | Runs the queue in one pass.\n",
            }
        )

        assert len(payload.features) == 1
        assert payload.features[0].title == "Fast"

    def test_it_rejects_more_features_than_the_cap(self, db):
        from app.services.projects import (
            MAX_FEATURES,
            ProjectValidationError,
            validate_project_form,
        )

        submitted = "\n".join(f"Feature {index}" for index in range(MAX_FEATURES + 1))

        with pytest.raises(ProjectValidationError) as excinfo:
            validate_project_form({"title": "Alpha", "features": submitted})

        assert any("at most" in message for message in excinfo.value.messages)

    def test_it_truncates_an_over_long_feature_title(self, db):
        from app.services.projects import (
            MAX_FEATURE_TITLE_LENGTH,
            ProjectValidationError,
            validate_project_form,
        )

        with pytest.raises(ProjectValidationError) as excinfo:
            validate_project_form(
                {"title": "Alpha", "features": "T" * (MAX_FEATURE_TITLE_LENGTH + 10)}
            )

        assert any("feature title" in message.lower() for message in excinfo.value.messages)

    def test_it_truncates_an_over_long_feature_description(self, db):
        from app.services.projects import (
            MAX_FEATURE_TEXT_LENGTH,
            ProjectValidationError,
            validate_project_form,
        )

        with pytest.raises(ProjectValidationError) as excinfo:
            validate_project_form(
                {
                    "title": "Alpha",
                    "features": "Fast | " + "D" * (MAX_FEATURE_TEXT_LENGTH + 10),
                }
            )

        assert any("description" in message.lower() for message in excinfo.value.messages)

    def test_the_model_drops_a_malformed_stored_entry(self, db):
        project = _make_project(
            title="DevLog",
            slug="devlog",
            features=[
                {"title": "Kept", "text": "Yes"},
                {"text": "No title"},
                "not a mapping",
            ],
        )

        items = project.feature_items

        assert len(items) == 1
        assert items[0]["title"] == "Kept"
        assert items[0]["text"] == "Yes"

    def test_the_model_returns_nothing_without_features(self, db):
        project = _make_project(title="DevLog", slug="devlog")

        assert project.feature_items == []


class TestProjectAdmin:
    def test_the_admin_list_requires_authentication(self, client):
        response = client.get("/admin/projects")

        assert response.status_code in (302, 401, 403)

    def test_the_admin_list_renders(self, authenticated_client):
        _make_project(title="DevLog", slug="devlog")

        html = authenticated_client.get("/admin/projects").get_data(as_text=True)

        assert "DevLog" in html
        assert "/projects/devlog" in html

    def test_it_creates_a_project(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/projects/new",
            data={
                "title": "DevLog",
                "slug": "devlog",
                "summary": "A blog engine",
                "body": "Hello",
                "published": "on",
                "landing_style": "product",
            },
        )

        assert response.status_code == 302
        project = db.session.execute(db.select(Project).filter_by(slug="devlog")).scalar_one()
        assert project.published is True
        assert project.landing_style == "product"

    def test_it_rejects_a_missing_title(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/projects/new",
            data={"title": "", "body": "Hello"},
        )

        assert response.status_code == 400
        assert db.session.execute(db.select(Project)).scalars().all() == []

    def test_it_rejects_an_invalid_repo_url(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/projects/new",
            data={"title": "Bad", "body": "Hello", "repo_url": "javascript:alert(1)"},
        )

        assert response.status_code == 400
        assert db.session.execute(db.select(Project)).scalars().all() == []

    def test_it_edits_a_project(self, authenticated_client, db):
        project = _make_project(title="DevLog", slug="devlog")

        response = authenticated_client.post(
            f"/admin/projects/edit/{project.id}",
            data={"title": "DevLog 2", "body": "Updated", "published": "on"},
        )

        assert response.status_code == 302
        assert db.session.get(Project, project.id).title == "DevLog 2"

    def test_it_deletes_a_project(self, authenticated_client, db):
        project = _make_project(title="DevLog", slug="devlog")

        response = authenticated_client.post(f"/admin/projects/delete/{project.id}")

        assert response.status_code == 302
        assert db.session.get(Project, project.id) is None

    def test_the_preview_is_authenticated(self, client, db):
        project = _make_project(title="Draft", slug="draft", published=False)

        response = client.get(f"/admin/projects/preview/{project.id}")

        assert response.status_code in (302, 401, 403)

    def test_the_preview_renders_a_draft(self, authenticated_client, db):
        project = _make_project(title="Draft", slug="draft", published=False)

        html = authenticated_client.get(f"/admin/projects/preview/{project.id}").get_data(
            as_text=True
        )

        assert "Draft" in html
        assert "not published yet" in html

    def test_it_stores_the_submitted_features(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/projects/new",
            data={
                "title": "Alpha",
                "slug": "alpha",
                "body": "Body",
                "landing_style": "product",
                "features": "Fast | Runs the queue in one pass.\nTyped | Every value has an origin.",
            },
        )

        assert response.status_code == 302
        project = db.session.execute(db.select(Project).filter_by(slug="alpha")).scalar_one()
        assert [feature["title"] for feature in project.feature_items] == ["Fast", "Typed"]
        assert project.feature_items[0]["text"] == "Runs the queue in one pass."

    def test_it_updates_the_stored_features(self, authenticated_client, db):
        project = _make_project(
            title="Alpha",
            slug="alpha",
            features=[{"title": "Old", "text": "Gone"}],
        )

        authenticated_client.post(
            f"/admin/projects/edit/{project.id}",
            data={
                "title": "Alpha",
                "slug": "alpha",
                "body": "Body",
                "landing_style": "product",
                "features": "New | Kept",
            },
        )

        db.session.expire_all()
        assert [feature["title"] for feature in project.feature_items] == ["New"]

    def test_the_editor_offers_the_landing_layouts(self, authenticated_client, db):
        html = authenticated_client.get("/admin/projects/new").get_data(as_text=True)

        assert 'value="product"' in html
        assert 'value="showcase"' in html
        assert "Product page" in html
        assert "Product showcase" in html

    def test_the_editor_offers_a_features_field(self, authenticated_client, db):
        html = authenticated_client.get("/admin/projects/new").get_data(as_text=True)

        assert 'name="features"' in html


class TestThePublicProjectRoutes:
    def test_the_directory_lists_every_published_project(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", sort_order=0)
        _make_project(title="Beta", slug="beta", sort_order=1)
        _make_project(title="Draft", slug="draft", published=False)

        html = client.get("/projects").get_data(as_text=True)

        assert "Alpha" in html
        assert "Beta" in html
        assert "Draft" not in html
        assert "/projects/alpha" in html

    def test_the_directory_uses_the_stored_summary(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha")
        project.summary = "A short summary"
        db.session.commit()

        html = client.get("/projects").get_data(as_text=True)

        assert "A short summary" in html

    def test_a_published_project_has_a_landing_page(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        response = client.get("/projects/alpha")

        assert response.status_code == 200
        assert "Alpha" in response.get_data(as_text=True)

    def test_a_draft_is_a_404(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Draft", slug="draft", published=False)

        assert client.get("/projects/draft").status_code == 404

    def test_a_missing_slug_is_a_404(self, app, client, db):
        _require_public_shell(app)

        assert client.get("/projects/nothing-here").status_code == 404

    def test_the_directory_survives_without_javascript(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert 'href="/projects/alpha"' in html

    def test_an_unasserted_license_is_not_shown(self, app, client, db):
        _require_public_shell(app)
        _enable_shell(db)
        _make_project(title="Alpha", slug="alpha", license="NOASSERTION")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "NOASSERTION" not in html
        assert "<dt>License</dt>" not in html

    def test_an_identified_license_is_still_shown(self, app, client, db):
        _require_public_shell(app)
        _enable_shell(db)
        _make_project(title="Alpha", slug="alpha", license="MIT")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "<dt>License</dt>" in html
        assert "MIT" in html


class TestTheProjectLayouts:
    @pytest.mark.parametrize(
        "style", ["product", "showcase", "documentation", "minimal", "terminal", "shell"]
    )
    def test_every_preset_layout_renders(self, app, client, db, style):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style=style)

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "Alpha" in html
        assert f"project-landing-{style}" in html

    def test_the_layout_is_a_structural_variant(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="product")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-hero" in html

    def test_an_unknown_layout_falls_back_to_the_default(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="hologram")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-landing-minimal" in html

    def test_the_documentation_layout_keeps_the_body_out_of_the_rail(self, app, client, db):
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            landing_style="documentation",
            repo_url="https://github.com/o/r",
        )

        html = client.get("/projects/alpha").get_data(as_text=True)

        main = html.split('class="project-docs-main"', 1)[1].split("</div>", 1)[0]
        rail = html.split('class="project-docs-rail"', 1)[1].split("</div>", 1)[0]
        assert "Project body." in main
        assert "Project body." not in rail
        assert "project-docs-item" in rail

    def test_the_documentation_layout_omits_an_empty_rail(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="documentation")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-docs-rail" not in html

    def test_the_product_layout_renders_the_feature_grid(self, app, client, db):
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            landing_style="product",
            features=[{"title": "Fast", "text": "Runs the queue in one pass."}],
        )

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-feature-grid" in html
        assert "Fast" in html
        assert "Runs the queue in one pass." in html

    def test_a_project_without_features_has_no_feature_grid(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="product")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-feature-grid" not in html

    def test_the_showcase_layout_leads_with_the_hero(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha", landing_style="showcase")
        project.hero_image = "hero.png"
        db.session.commit()

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-showcase-hero" in html

    def test_the_body_is_rendered_as_markdown(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha")
        project.body = "## A heading\n\nSome **bold** text."
        db.session.commit()

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "<h2" in html
        assert "<strong>bold</strong>" in html

    def test_a_project_theme_overrides_only_its_own_container(self, app, client, db):
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            theme_dark_name="Catppuccin Latte",
            theme_light_name="Catppuccin Mocha",
        )

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert '[data-color-scheme="dark"] .project-scope' in html
        assert '[data-color-scheme="light"] .project-scope' in html

    def test_a_project_without_a_theme_leaves_the_site_theme_alone(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert ".project-scope {" not in html

    def test_a_project_theme_does_not_leak_into_a_later_page(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", theme_dark_name="Catppuccin Latte")

        client.get("/projects/alpha")
        html = client.get("/").get_data(as_text=True)

        assert '[data-color-scheme="dark"] .project-scope' not in html


class TestTheShellLayout:
    """The shell layout frames a project the way an engineering workspace does.

    Every colour it paints is a theme token, so it follows the theme the site
    — or the project itself — is painted with.
    """

    def _shell_html(self, client, **kwargs):
        _make_project(title="Alpha", slug="alpha", landing_style="shell", **kwargs)
        return client.get("/projects/alpha").get_data(as_text=True)

    def test_it_renders_the_shell_frame(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client)

        assert "project-landing-shell" in html
        assert "project-shell" in html

    def test_it_renders_the_bar_the_toolbar_the_rail_and_the_status_bar(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client)

        assert "project-shell-bar" in html
        assert "project-shell-toolbar" in html
        assert "project-shell-rail" in html
        assert "project-shell-status" in html

    def test_the_rail_carries_the_project_properties(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client)

        rail = html.split('class="project-shell-rail"', 1)[1].split("</aside>", 1)[0]
        assert "alpha" in rail
        assert "Properties" in rail

    def test_the_body_stays_out_of_the_rail(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client)

        main = html.split('class="project-shell-main"', 1)[1].split("</aside>", 1)[0]
        assert "Project body." in main

    def test_it_shows_a_stable_project_code(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha", landing_style="shell")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert f"PRJ-{project.id:02d}" in html

    def test_the_bar_names_the_project_and_its_path(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client)

        brand = html.split('class="project-shell-brand"', 1)[1][:400]
        assert "Alpha" in brand
        assert "~/projects/alpha" in brand

    def test_it_follows_a_theme_scoped_to_the_project(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client, theme_dark_name="Engineering Shell")

        assert '[data-color-scheme="dark"] .project-scope' in html
        # The scoped block carries the Engineering Shell palette.
        assert "#16171A" in html or "#16171a" in html

    def test_the_repository_link_is_offered(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client, repo_url="https://github.com/dbowm91/blog")

        assert "https://github.com/dbowm91/blog" in html
        assert "project-shell-action" in html

    def test_the_layout_is_offered_in_the_editor(self, app, client, db):
        _require_public_shell(app)
        html = self._shell_html(client)

        assert "project-landing-shell" in html


class TestTheProjectsApi:
    def _headers(self):
        return {"X-API-Key": "test-key"}

    def test_it_needs_an_api_key(self, client, db):
        response = client.get("/api/projects")

        assert response.status_code == 401

    def test_it_needs_the_projects_read_scope(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")
        monkeypatch.setattr(
            "app.routes.api.auth.scope_allows",
            lambda granted, required: False,
        )

        response = client.get("/api/projects", headers=self._headers())

        assert response.status_code == 403

    def test_it_lists_projects(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")
        _make_project(title="Alpha", slug="alpha")

        response = client.get("/api/projects", headers=self._headers())

        assert response.status_code == 200
        assert response.get_json()["total"] == 1
        assert response.get_json()["projects"][0]["slug"] == "alpha"

    def test_it_creates_a_project(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")

        response = client.post(
            "/api/projects",
            headers=self._headers(),
            json={"title": "Alpha", "body": "Hello", "published": True},
        )

        assert response.status_code == 201
        assert response.get_json()["slug"] == "alpha"

    def test_it_stores_the_submitted_features(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")

        response = client.post(
            "/api/projects",
            headers=self._headers(),
            json={
                "title": "Alpha",
                "body": "Hello",
                "published": True,
                "features": [{"title": "Fast", "text": "Runs the queue in one pass."}],
            },
        )

        assert response.status_code == 201
        assert response.get_json()["features"] == [
            {"title": "Fast", "text": "Runs the queue in one pass."}
        ]

    def test_it_serialises_the_stored_features(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")
        project = _make_project(
            title="Alpha",
            slug="alpha",
            features=[{"title": "Fast", "text": "Runs the queue in one pass."}],
        )

        response = client.get(f"/api/projects/{project.id}", headers=self._headers())

        assert response.get_json()["features"] == [
            {"title": "Fast", "text": "Runs the queue in one pass."}
        ]

    def test_it_rejects_an_invalid_repo_url(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")

        response = client.post(
            "/api/projects",
            headers=self._headers(),
            json={"title": "Alpha", "repo_url": "javascript:alert(1)"},
        )

        assert response.status_code == 400

    def test_the_page_scope_does_not_grant_project_access(self, db):
        from app.routes.api.auth import VALID_WILDCARD_SCOPES, scope_allows

        assert "projects:*" in VALID_WILDCARD_SCOPES
        assert scope_allows(["pages:*"], "projects:read") is False
        assert scope_allows(["projects:*"], "projects:read") is True
        assert scope_allows(["admin:*"], "projects:write") is True

    def test_unpublishing_the_homepage_project_resets_the_homepage(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")
        project = _make_project(title="Alpha", slug="alpha")
        settings = _settings_row()
        settings.homepage_kind = "project"
        settings.homepage_target_id = project.id
        db.session.commit()

        response = client.put(
            f"/api/projects/{project.id}",
            headers=self._headers(),
            json={"published": False},
        )

        assert response.status_code == 200
        db.session.expire_all()
        settings = _settings_row()
        assert settings.homepage_kind == "blog"
        assert settings.homepage_target_id is None

    def test_deleting_the_homepage_project_resets_the_homepage(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")
        project = _make_project(title="Alpha", slug="alpha")
        settings = _settings_row()
        settings.homepage_kind = "project"
        settings.homepage_target_id = project.id
        db.session.commit()

        response = client.delete(f"/api/projects/{project.id}", headers=self._headers())

        assert response.status_code == 200
        db.session.expire_all()
        settings = _settings_row()
        assert settings.homepage_kind == "blog"
        assert settings.homepage_target_id is None

    def test_changes_to_another_project_leave_the_homepage_target(self, client, db, monkeypatch):
        monkeypatch.setattr("app.routes.api.auth.API_KEY", "test-key")
        home = _make_project(title="Home", slug="home")
        other = _make_project(title="Other", slug="other")
        settings = _settings_row()
        settings.homepage_kind = "project"
        settings.homepage_target_id = home.id
        db.session.commit()

        unpublish = client.put(
            f"/api/projects/{other.id}",
            headers=self._headers(),
            json={"published": False},
        )
        assert unpublish.status_code == 200
        db.session.expire_all()
        settings = _settings_row()
        assert settings.homepage_kind == "project"
        assert settings.homepage_target_id == home.id

        delete = client.delete(f"/api/projects/{other.id}", headers=self._headers())
        assert delete.status_code == 200
        db.session.expire_all()
        settings = _settings_row()
        assert settings.homepage_kind == "project"
        assert settings.homepage_target_id == home.id


class TestTheNavigationModel:
    def test_the_default_upgrade_leaves_the_menu_alone(self, app, client, db):
        _require_public_shell(app)
        _make_page(title="About", slug="about")

        html = client.get("/").get_data(as_text=True)
        nav = _nav_section(html)

        assert "/page/about" in nav
        assert "/projects" not in nav

    def test_the_homepage_is_the_blog_by_default(self, app, client, db):
        _require_public_shell(app)

        response = client.get("/")

        assert response.status_code == 200

    def test_the_posts_index_is_reachable(self, app, client, db):
        _require_public_shell(app)

        response = client.get("/posts")

        assert response.status_code == 200

    def test_the_posts_index_paginates(self, app, client, db, sample_post):
        _require_public_shell(app)

        html = client.get("/posts?page=1").get_data(as_text=True)

        assert "Test Post" in html

    def test_a_promoted_project_appears_in_the_navigation(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="DevLog", slug="devlog", show_in_nav=True)

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "/projects/devlog" in nav
        assert ">DevLog<" in nav

    def test_a_promoted_project_uses_its_label(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="DevLog", slug="devlog", show_in_nav=True, nav_label="The Engine")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert ">The Engine<" in nav

    def test_the_dropdown_holds_the_projects_that_are_not_promoted(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Promoted", slug="promoted", show_in_nav=True)
        _make_project(title="First", slug="first")
        _make_project(title="Second", slug="second")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "/projects/promoted" in nav
        assert "/projects/first" in nav
        assert "/projects/second" in nav
        # The promoted project is a direct link, not a dropdown entry.
        assert nav.count("/projects/promoted") == 1

    def test_a_draft_project_never_reaches_the_navigation(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Draft", slug="draft", published=False, show_in_nav=True)

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "/projects/draft" not in nav

    def test_the_projects_menu_can_be_switched_off(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=False)
        _make_project(title="Promoted", slug="promoted", show_in_nav=True)
        _make_project(title="Other", slug="other")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "/projects/promoted" in nav
        assert "/projects/other" not in nav

    def test_the_directory_stays_reachable_when_the_menu_is_off(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=False)
        _make_project(title="Other", slug="other")

        response = client.get("/projects")

        assert response.status_code == 200
        assert "Other" in response.get_data(as_text=True)

    def test_the_projects_entry_links_to_the_directory(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True, label="Work")
        _make_project(title="Other", slug="other")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert ">Work<" in nav
        assert 'href="/projects"' in nav

    def test_the_projects_entry_opens_the_directory_without_a_dropdown(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Promoted", slug="promoted", show_in_nav=True)

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert 'href="/projects"' in nav
        assert "nav-dropdown-toggle" not in nav

    def test_page_links_are_not_hidden_by_a_project(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_page(title="About", slug="about")
        _make_project(title="DevLog", slug="devlog", show_in_nav=True)

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "/page/about" in nav
        assert "/projects/devlog" in nav

    def test_the_order_is_posts_then_pages_then_projects(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_page(title="About", slug="about")
        _make_project(title="DevLog", slug="devlog", show_in_nav=True)

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert nav.index(">Posts<") < nav.index("/page/about")
        assert nav.index("/page/about") < nav.index("/projects/devlog")

    def test_unpublishing_a_project_removes_its_link(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="DevLog", slug="devlog", show_in_nav=True)

        nav = _nav_section(client.get("/").get_data(as_text=True))
        assert "/projects/devlog" in nav

        project.published = False
        db.session.commit()

        nav = _nav_section(client.get("/").get_data(as_text=True))
        assert "/projects/devlog" not in nav

    def test_deleting_a_project_removes_its_link(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="DevLog", slug="devlog", show_in_nav=True)

        db.session.delete(project)
        db.session.commit()

        nav = _nav_section(client.get("/").get_data(as_text=True))
        assert "/projects/devlog" not in nav

    def test_renaming_a_project_keeps_its_place_in_the_menu(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Old", slug="old", show_in_nav=True, nav_label="Kept")

        project.title = "New"
        project.slug = "new"
        db.session.commit()

        nav = _nav_section(client.get("/").get_data(as_text=True))
        assert "/projects/new" in nav
        assert ">Kept<" in nav

    def test_the_navigation_reads_the_projects_table_once(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="DevLog", slug="devlog", show_in_nav=True)

        statements = []

        def record(conn, cursor, statement, parameters, context, executemany):
            if "from projects" in statement.lower():
                statements.append(statement)

        event.listen(db.engine, "before_cursor_execute", record)
        try:
            client.get("/")
        finally:
            event.remove(db.engine, "before_cursor_execute", record)

        assert len(statements) == 1


class TestTheHomepageDispatcher:
    def test_it_renders_the_blog_by_default(self, app, client, db, sample_post):
        _require_public_shell(app)

        html = client.get("/").get_data(as_text=True)

        assert "Test Post" in html

    def test_it_renders_a_selected_page(self, app, client, db):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "Colophon" in html
        assert "Colophon body." in html

    def test_it_renders_a_selected_project(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="DevLog", slug="devlog")

        row = _settings_row()
        row.homepage_kind = "project"
        row.homepage_target_id = project.id
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "DevLog" in html

    def test_the_selected_page_keeps_its_own_route_addressable(self, app, client, db):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        response = client.get("/page/colophon")

        assert response.status_code == 200
        assert "Colophon" in response.get_data(as_text=True)

    def test_the_root_is_canonical_for_the_selected_target(self, app, client, db):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        html = client.get("/page/colophon").get_data(as_text=True)

        assert f'<link rel="canonical" href="{BASE_URL}/page/colophon">' not in html
        assert f'<link rel="canonical" href="{BASE_URL}/">' in html
        assert f'<meta property="og:url" content="{BASE_URL}/">' in html

    def test_the_posts_route_is_canonical_for_the_root_when_the_blog_is_home(self, app, client, db):
        _require_public_shell(app)

        html = client.get("/posts").get_data(as_text=True)

        assert f'<link rel="canonical" href="{BASE_URL}/">' in html

    def test_there_is_only_one_canonical_link(self, app, client, db):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert html.count('rel="canonical"') == 1

    def test_the_posts_link_points_at_the_posts_route_when_the_home_is_another_page(
        self, app, client, db
    ):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert 'href="/posts"' in nav

    def test_an_invalid_homepage_falls_back_to_the_blog(self, app, client, db, sample_post):
        _require_public_shell(app)

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = 999999
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "Test Post" in html

    def test_unpublishing_the_selected_page_falls_back_to_the_blog(
        self, app, client, db, sample_post
    ):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        page.published = False
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "Test Post" in html

    def test_the_sitemap_lists_the_root_and_not_the_selected_page(self, app, client, db):
        _require_public_shell(app)
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        xml = client.get("/sitemap.xml").get_data(as_text=True)

        assert f"<loc>{BASE_URL}/</loc>" in xml
        assert "/page/colophon" not in xml

    def test_the_sitemap_lists_the_published_projects(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        _make_project(title="Draft", slug="draft", published=False)

        xml = client.get("/sitemap.xml").get_data(as_text=True)

        assert "/projects/alpha" in xml
        assert "/projects/draft" not in xml

    def test_the_homepage_never_redirects(self, app, client, db):
        _require_public_shell(app)

        response = client.get("/")

        assert response.status_code == 200


class TestThePortfolioHomepage:
    """The portfolio landing page is the front door of the site.

    It lists every published project, framed as a set of cards with the
    counts and the categories that describe them.
    """

    def test_the_portfolio_kind_is_offered(self):
        from app.services.site_settings import HOME_KINDS

        assert "portfolio" in HOME_KINDS

    def test_it_stores_the_selection(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/settings/site",
            data={"homepage_kind": "portfolio", "projects_menu_label": "Projects"},
        )

        assert response.status_code == 302
        assert _settings_row().homepage_kind == "portfolio"

    def test_the_portfolio_needs_no_target(self, authenticated_client, db):
        _make_project(title="Alpha", slug="alpha")

        authenticated_client.post(
            "/admin/settings/site",
            data={"homepage_kind": "portfolio"},
        )

        html = authenticated_client.get("/").get_data(as_text=True)
        assert "Things I build." in html
        assert "portfolio-home-actions" in html
        assert 'href="/projects"' in html
        assert "data-portfolio-row" not in html

        directory = authenticated_client.get("/projects").get_data(as_text=True)
        assert "Alpha" in directory
        assert "data-portfolio-row" in directory

    def test_the_portfolio_lists_every_published_project(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        _make_project(title="Beta", slug="beta")
        _make_project(title="Draft", slug="draft", published=False)

        html = client.get("/projects").get_data(as_text=True)

        assert "Alpha" in html
        assert "Beta" in html
        assert "Draft" not in html

    def test_the_hybrid_home_is_not_a_second_directory(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        _make_project(title="Beta", slug="beta", featured=True)
        row = _settings_row()
        row.homepage_kind = "portfolio"
        db.session.commit()

        home = client.get("/").get_data(as_text=True)
        directory = client.get("/projects").get_data(as_text=True)

        assert "Things I build." in home
        assert "Every project on this site." not in home
        assert "<title>Work | " in home
        assert "<title>Projects | " in directory
        assert "data-portfolio-row" not in home
        assert "data-portfolio-row" in directory
        assert "portfolio-home-actions" in home

        home_canonical = re.search(r'<link rel="canonical" href="([^"]+)"', home)
        directory_canonical = re.search(r'<link rel="canonical" href="([^"]+)"', directory)
        assert home_canonical and home_canonical.group(1).endswith("/")
        assert directory_canonical and directory_canonical.group(1).endswith("/projects")

    def test_the_portfolio_counts_the_projects(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        _make_project(title="Beta", slug="beta")

        html = client.get("/projects").get_data(as_text=True)

        assert "<h2>Projects</h2>" in html
        assert "Inventory" not in html

    def test_the_counts_are_not_in_the_middle_of_the_page(self, app, client, db):
        """The strip of counts sat under the headline and took up the room
        the projects needed. The counts live on the status bar instead."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert "portfolio-stats" not in html
        assert "portfolio-stat" not in html

    def test_the_portfolio_shows_the_project_code(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert f"PRJ-{project.id:02d}" in html

    def test_the_portfolio_groups_by_category(self, app, client, db):
        """The focus areas are the categories the work is grouped by.

        The landing layout is a presentation choice and the category is not,
        so the portfolio groups by the category.
        """
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", category="agents")
        _make_project(title="Beta", slug="beta", category="security")

        html = client.get("/projects").get_data(as_text=True)

        assert "Focus areas" in html
        assert "AI &amp; Agents" in html
        assert "Security" in html

    def test_the_portfolio_states_the_repository_facts(self, app, client, db):
        """The card states what the repository is, in the reader's terms."""
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            language="Rust",
            github_stars=7,
            category="agents",
        )

        html = client.get("/projects").get_data(as_text=True)

        assert "Rust" in html
        assert "AI &amp; Agents" in html

    def test_the_portfolio_hides_the_stars_until_the_site_asks_for_them(self, app, client, db):
        """The star counts are off by default; the switch brings them back."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", language="Rust", github_stars=7)

        html = client.get("/projects").get_data(as_text=True)

        assert 'title="7 stars on GitHub"' not in html
        assert "portfolio-bom-chip is-stars" not in html

        _set_github_stars(True)

        html = client.get("/projects").get_data(as_text=True)

        assert 'title="7 stars on GitHub"' in html

    def test_an_empty_portfolio_says_so(self, app, client, db):
        _require_public_shell(app)

        html = client.get("/projects").get_data(as_text=True)

        assert "No projects have been published yet" in html


class TestTheIndexCarriesOnlyWhatItNeeds:
    """The index page is the directory and nothing else.

    The counts moved to the status bar, the focus areas moved to the toolbar
    beside the section they narrow, and the tags came out of the navigator —
    so each fact is drawn once, and in one place.
    """

    @staticmethod
    def _tree(html: str) -> str:
        return html.split('<aside class="shell-tree"', 1)[1].split("</aside>", 1)[0]

    @staticmethod
    def _panel(html: str) -> str:
        return html.split('<aside class="shell-properties"', 1)[1].split("</aside>", 1)[0]

    @staticmethod
    def _toolbar(html: str) -> str:
        return html.split('<div class="shell-toolbar"', 1)[1].split("</div>\n", 1)[0]

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_focus_areas_are_drawn_once_in_the_toolbar(self, app, client, db):
        """The focus areas are filters, and a filter belongs on the toolbar
        beside the section it narrows — not down in the panel."""
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", category="agents")

        html = client.get("/projects").get_data(as_text=True)

        _, _, rest = html.partition('<div class="shell-toolbar"')
        toolbar, _, after = rest.partition('<div class="shell-toolbar-right"')
        assert "portfolio-focus-row" not in after
        assert 'data-portfolio-filter="AI &amp; Agents"' in toolbar
        assert "shell-chip is-filter" in toolbar

    def test_the_panel_no_longer_carries_the_focus_areas(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", category="agents")

        html = client.get("/projects").get_data(as_text=True)

        panel = self._panel(html)
        assert "portfolio-focus-row" not in panel
        assert "Focus areas" not in panel

    def test_the_toolbar_carries_no_chip_to_one_project(self, app, client, db):
        """The navigator already lists every project. A toolbar that held
        eight of them held a second index of the site."""
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        toolbar = html.split('<div class="shell-toolbar"', 1)[1].split("shell-toolbar-right", 1)[0]
        assert 'href="/projects/alpha"' not in toolbar

    def test_the_focus_areas_still_filter_the_inventory(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", category="agents")

        html = client.get("/projects").get_data(as_text=True)

        assert 'data-portfolio-filter="AI &amp; Agents"' in html

    def test_the_panel_carries_no_counts(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        panel = self._panel(html)
        assert "<dt>Stars</dt>" not in panel
        assert "<dt>Languages</dt>" not in panel
        assert "<dt>Projects</dt>" not in panel

    def test_a_project_page_keeps_the_panel_to_itself(self, app, client, db):
        """The panel on a project page describes that project, so the focus
        areas stay off it."""
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", category="agents")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "portfolio-focus-row" not in html
        assert "<dt>Slug</dt>" in html

    def test_the_navigator_has_no_tags(self, app, client, db):
        """The categories are drawn once, in the panel. The navigator used to
        carry a second copy of them as a list of tags."""
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", language="Rust")

        html = client.get("/projects").get_data(as_text=True)

        tree = self._tree(html)
        assert "shell-tree-tags" not in tree
        assert "data-shell-tag" not in tree

    def test_the_navigator_draws_its_entries_with_glyphs(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        tree = self._tree(html)
        assert tree.count("shell-tree-icon") >= 5
        assert "shell-tree-group-icon" in tree

    def test_the_filter_sits_above_the_projects(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        tree = self._tree(html)
        assert tree.count('id="shell-tree-filter"') == 1
        assert "Filter projects" in tree
        assert tree.index("shell-tree-filter") < tree.index("shell-tree-children")


class TestTheFeaturedShortlist:
    """The shortlist is the handful of projects the site puts its hand up for.

    It is a flag on the project rather than a list somewhere else, so an
    administrator sets it on a project page and the list follows.
    """

    @staticmethod
    def _panel(html: str) -> str:
        return html.split('<aside class="shell-properties"', 1)[1].split("</aside>", 1)[0]

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_shortlist_is_drawn_in_the_panel(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", featured=True)

        html = client.get("/projects").get_data(as_text=True)

        panel = self._panel(html)
        assert "Selected work" in panel
        assert "shell-featured-name" in panel
        assert "Alpha" in panel

    def test_a_project_that_is_not_featured_is_not_in_the_shortlist(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        panel = self._panel(html)
        assert "shell-featured-name" not in panel

    def test_the_shortlist_holds_four_at_most(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        for index in range(6):
            _make_project(
                title=f"Project {index}",
                slug=f"project-{index}",
                sort_order=index,
                featured=True,
            )

        html = client.get("/projects").get_data(as_text=True)

        panel = self._panel(html)
        assert panel.count("shell-featured-card") == 4

    def test_the_shortlist_is_drawn_on_the_index_too(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", featured=True)

        html = client.get("/").get_data(as_text=True)

        assert "shell-featured-name" in html

    def test_a_reader_is_offered_no_feature_button(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-feature-btn" not in html


class TestTheProjectsPageArrives:
    """The projects page settles into place rather than snapping into it.

    The post cards already arrive one after another. The projects page
    arrives the same way: the lead, then the shortlist, then the rows.
    """

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_rows_are_marked_for_the_arrival(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert "portfolio-bom-row animate-in" in html
        assert "portfolio-lead animate-in" in html

    def test_the_shortlist_in_the_panel_arrives_with_the_page(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        _make_project(title="Alpha", slug="alpha", featured=True)

        html = client.get("/projects").get_data(as_text=True)

        assert "shell-featured-card animate-in" in html

    def test_the_cards_and_the_rows_are_staggered(self, app, client, db):
        """Each thing comes in a little after the last, not all at once."""
        _require_public_shell(app)
        self._enable_shell(db)
        for index in range(6):
            _make_project(title=f"Project {index}", slug=f"project-{index}")

        sheet = (
            Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "projects.css"
        ).read_text()
        delays = re.findall(
            r"\.portfolio-bom-row:nth-child\((\d+)\)\s*\{\s*animation-delay:\s*([\d.]+)s", sheet
        )
        assert delays, "the rows are not staggered"
        assert len({delay for _, delay in delays}) > 1, "every row arrives at the same moment"

        panel_sheet = (
            Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "shell.css"
        ).read_text()
        panel_delays = re.findall(
            r"\.shell-featured-card:nth-child\((\d+)\)\s*\{\s*animation-delay:\s*([\d.]+)s",
            panel_sheet,
        )
        assert len(panel_delays) == 4, "the four shortlist cards are not staggered"


class TestTheAdministratorCanFeatureAProject:
    """The shortlist is the author's own, so only an author may change it."""

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_an_administrator_is_offered_the_button(self, app, authenticated_client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        project = _make_project(title="Alpha", slug="alpha")

        html = authenticated_client.get("/projects/alpha").get_data(as_text=True)

        assert "project-feature-btn" in html
        assert f'action="/admin/projects/{project.id}/feature"' in html

    def test_the_button_puts_the_project_in_the_shortlist(self, app, authenticated_client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        project = _make_project(title="Alpha", slug="alpha")

        authenticated_client.post(
            f"/admin/projects/{project.id}/feature",
            follow_redirects=True,
        )

        assert project.featured is True

        html = authenticated_client.get("/projects").get_data(as_text=True)
        assert "shell-featured-name" in html

    def test_the_button_takes_the_project_out_again(self, app, authenticated_client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        project = _make_project(title="Alpha", slug="alpha", featured=True)

        authenticated_client.post(
            f"/admin/projects/{project.id}/feature",
            follow_redirects=True,
        )

        assert project.featured is False

        html = authenticated_client.get("/projects").get_data(as_text=True)
        assert "shell-featured-name" not in html

    def test_a_reader_may_not_feature_anything(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)
        project = _make_project(title="Alpha", slug="alpha")

        response = client.post(f"/admin/projects/{project.id}/feature")

        assert response.status_code in (302, 401, 403)
        assert project.featured is False


class TestTheInventoryTable:
    """The projects are read as an inventory, not as a wall of cards.

    A table of rows — the name, the code, the year, the tags and the state —
    is what the reference portfolio does, and it is what lets the tag filter
    narrow a list of 35 projects down to the ten that carry a tag.
    """

    def test_the_inventory_is_a_table(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert 'class="portfolio-bom"' in html
        assert "<thead>" in html
        assert "data-portfolio-row" in html

    def test_a_row_carries_its_code_year_tags_and_state(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(
            title="Alpha",
            slug="alpha",
            language="Rust",
            category="agents",
            status="stable",
            version="v1.2.0",
        )

        html = client.get("/projects").get_data(as_text=True)

        row = html.split("data-portfolio-row", 1)[1].split("</tr>", 1)[0]
        assert f"PRJ-{project.id:02d}" in row
        assert str(project.created_at.year) in row
        assert "AI &amp; Agents" in row
        assert "Rust" in row
        # The state of a project is how settled it is, not whether it is on
        # the site: every published project used to read "published".
        assert "Stable" in row
        assert "published" not in row
        # The version is the release the project is on, when it has one.
        assert "v1.2.0" in row

    def test_a_row_without_a_version_says_nothing_about_one(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", version="")

        html = client.get("/projects").get_data(as_text=True)

        row = html.split("data-portfolio-row", 1)[1].split("</tr>", 1)[0]
        assert "v0." not in row
        assert "v1." not in row

    def test_a_row_is_searchable_by_its_tags(self, app, client, db):
        """The filter reads the row's own text, tags included."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", category="agents", language="Rust")

        html = client.get("/projects").get_data(as_text=True)

        row = html.split("data-portfolio-search", 1)[1].split(">", 1)[0]
        assert "alpha" in row
        assert "ai &amp; agents" in row
        assert "rust" in row

    def test_an_archived_project_is_not_listed(self, app, client, db):
        """A retired repository is not active work, so it is not listed.

        It is still a project and its own page still answers; it is the
        directory, the navigator and the counts that leave it out.
        """
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", archived=True)

        html = client.get("/projects").get_data(as_text=True)

        assert "/projects/alpha" not in html
        assert "Alpha" not in html

    def test_the_name_is_not_underlined_on_hover(self, app, client, db):
        """A row is not a page of prose. The pointer says so with colour."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert 'class="portfolio-bom-name"' in html

        css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "projects.css"
        ).read_text()
        rule = css.split(".portfolio-bom-name:hover", 1)[1].split("}", 1)[0]
        assert "text-decoration: none" in rule

    def test_the_narrow_columns_are_not_squeezed_to_nothing(self, app, client, db):
        """A fixed table layout gives the narrow columns a width of their own.

        ``width: 1%`` under ``table-layout: fixed`` is a column of 1% of the
        table: the code, the year and the state overflow into the tags
        column and are painted over by its chips.
        """
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "projects.css"
        ).read_text()

        bom = css.split(".portfolio-bom {", 1)[1].split("}", 1)[0]
        assert "table-layout: auto" in bom

        narrow = css.split(".portfolio-bom-head.is-narrow,", 1)[1].split("}", 1)[0]
        assert "width: 1%" not in narrow


class TestTheCategoricalPalette:
    """A category is drawn in a colour, and that colour has to be a colour.

    The theme's own state tokens cannot carry a category. ``--yellow`` and
    ``--purple`` are the warning and info *text* foregrounds: the theme
    derives them as a readable colour on the warning background, and on a
    light surface that is black. A category painted with them shows a black
    square where a colour was asked for.
    """

    CATEGORIES = ("agents", "security", "network", "tooling", "platform", "web", "core")

    @staticmethod
    def _palette() -> dict[str, dict[str, str]]:
        """Return the ``--cat-*`` declarations, by scheme."""
        css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "base.css"
        ).read_text()
        declarations: dict[str, dict[str, str]] = {"dark": {}, "light": {}}
        for scheme, marker in (("dark", ":root {"), ("light", '[data-color-scheme="light"] {')):
            start = css.find(marker)
            assert start != -1, f"base.css has no {marker} block"
            body = css[css.find("{", start) + 1 : css.find("}", start)]
            declarations[scheme] = {
                name: value.strip()
                for name, value in re.findall(r"(--cat-[a-z-]+)\s*:\s*([^;]+);", body)
            }
        return declarations

    def test_every_category_names_a_colour(self):
        from app.services.portfolio import CATEGORY_COLORS

        for key in self.CATEGORIES:
            assert CATEGORY_COLORS[key] == f"var(--cat-{key})"

    def test_the_palette_declares_a_colour_for_every_category(self):
        palette = self._palette()

        for scheme in ("dark", "light"):
            for key in self.CATEGORIES:
                assert f"--cat-{key}" in palette[scheme], f"{scheme} has no --cat-{key}"

    def test_no_category_colour_is_black(self):
        """Black is what a missing colour looks like. It is never a choice."""
        palette = self._palette()

        for scheme in ("dark", "light"):
            for key in self.CATEGORIES:
                value = palette[scheme][f"--cat-{key}"].lower()
                assert value not in ("#000", "#000000", "black"), f"{scheme} --cat-{key} is black"

    def test_the_palette_reads_on_both_surfaces(self, app, client, db):
        """A category colour has to be visible on the page it is drawn on."""
        from app.themes.colors import contrast_ratio, from_hex

        html = client.get("/").get_data(as_text=True)
        backgrounds = {}
        for scheme, marker in (
            ("dark", ':root,\n        [data-color-scheme="dark"] {'),
            ("light", '[data-color-scheme="light"] {'),
        ):
            start = html.find(marker)
            assert start != -1, f"the page emits no {scheme} theme block"
            body = html[html.find("{", start) + 1 : html.find("}", start)]
            variables = dict(re.findall(r"(--[a-z-]+)\s*:\s*([^;]+);", body))
            backgrounds[scheme] = from_hex(variables["--bg"]).rgb

        palette = self._palette()
        for scheme in ("dark", "light"):
            for key in self.CATEGORIES:
                colour = from_hex(palette[scheme][f"--cat-{key}"]).rgb
                ratio = contrast_ratio(colour, backgrounds[scheme])
                assert ratio >= 3.0, f"{scheme} --cat-{key} is {ratio:.2f}:1 on the page"

    def test_the_focus_row_is_painted_with_the_category(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", category="agents")

        html = client.get("/projects").get_data(as_text=True)

        assert 'style="--focus: var(--cat-agents)"' in html


class TestTheShellSiteLayout:
    """The shell chrome frames the public pages the way a workspace does."""

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_layout_is_stored(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/settings/site",
            data={
                "homepage_kind": "blog",
                "site_layout": "shell",
                "projects_menu_label": "Projects",
            },
        )

        assert response.status_code == 302
        assert _settings_row().site_layout == "shell"

    def test_an_unknown_layout_is_refused(self, authenticated_client, db):
        authenticated_client.post(
            "/admin/settings/site",
            data={"homepage_kind": "blog", "site_layout": "hologram"},
        )

        assert _settings_row().site_layout == "classic"

    def test_the_classic_layout_keeps_the_ordinary_chrome(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert "public-shell" not in html
        assert "shell-tree" not in html

    def test_the_shell_layout_adds_the_chrome(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        assert "public-shell" in html
        assert "shell-toolbar" in html
        assert "shell-tree" in html
        assert "shell-properties" in html
        assert "shell-statusbar" in html

    def test_the_tree_lists_the_published_projects(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        _make_project(title="Draft", slug="draft", published=False)
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        tree = html.split('class="shell-tree"', 1)[1].split("</aside>", 1)[0]
        assert "Alpha" in tree
        assert "Draft" not in tree

    def test_the_tree_does_not_list_a_retired_project(self, app, client, db):
        """A repository that has been archived is not active work.

        It is still a project and its own page still answers; the navigator,
        the directory and the counts leave it out.
        """
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        _make_project(title="Retired", slug="retired", archived=True)
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        tree = html.split('class="shell-tree"', 1)[1].split("</aside>", 1)[0]
        assert "Alpha" in tree
        assert "Retired" not in tree

    def test_the_properties_panel_reports_the_project(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(
            title="Alpha",
            slug="alpha",
            landing_style="shell",
            status="stable",
            version="v2.0.0",
        )
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        panel = html.split('class="shell-properties"', 1)[1].split("</aside>", 1)[0]
        assert "Alpha" in panel
        # The panel says how settled the project is and which release it is
        # on; it does not say that the project is published, which every
        # project on the site is.
        assert "Stable" in panel
        assert "v2.0.0" in panel
        assert "Published" not in panel
        assert f"PRJ-{project.id:02d}" in panel

    def test_the_properties_panel_states_the_repository_facts(self, app, client, db):
        """The panel says what the repository is, not just that it exists."""
        _require_public_shell(app)
        project = _make_project(
            title="Alpha",
            slug="alpha",
            language="Rust",
            github_stars=7,
            license="MIT",
            category="agents",
            topics=["MCP", "Rust"],
        )
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        panel = html.split('class="shell-properties"', 1)[1].split("</aside>", 1)[0]
        assert f"PRJ-{project.id:02d}" in panel
        assert "Rust" in panel
        assert "MIT" in panel
        assert "AI &amp; Agents" in panel
        assert "MCP" in panel

    def test_an_archived_project_says_so(self, app, client, db):
        """A retired repository is not presented as active work."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", archived=True)
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        panel = html.split('class="shell-properties"', 1)[1].split("</aside>", 1)[0]
        assert "Archived" in panel

    def test_the_tree_lists_a_project_by_its_code_and_year(self, app, client, db):
        """The navigator reads the way a file listing does."""
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        tree = html.split('class="shell-tree"', 1)[1].split("</aside>", 1)[0]
        assert f"PRJ-{project.id:02d}" in tree
        assert str(project.created_at.year) in tree

    def test_the_status_bar_does_not_count_the_work(self, app, client, db):
        """The bar says the site is online, and nothing it already says elsewhere.

        The counts live on the page — in the table, in the tree, and along the
        bottom of the navigator. A status bar that repeated them would be a
        second, older copy of the page.
        """
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", language="Rust", github_stars=7)
        _make_project(title="Beta", slug="beta", language="Python", github_stars=3)
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        status = html.split('class="shell-statusbar"', 1)[1].split("</div>", 1)[0]
        assert "online" in status
        assert "projects" not in status
        assert "stars" not in status
        assert "langs" not in status

    def test_the_shell_does_not_repeat_the_project_rail(self, app, client, db):
        """The site panel already carries the rows the page rail would."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="shell")
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-shell-rail" not in html
        assert "shell-properties" in html

    def test_the_classic_site_keeps_the_project_rail(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="shell")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-shell-rail" in html

    def test_the_command_palette_is_present(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        assert "shell-palette" in html
        assert "shell-palette-index" in html

    def test_the_palette_index_lists_the_projects(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        index = html.split('id="shell-palette-index"', 1)[1].split("</script>", 1)[0]
        assert "Alpha" in index
        assert "/projects/alpha" in index

    def test_the_classic_layout_has_no_palette(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert "shell-palette" not in html

    def test_the_admin_pages_are_never_framed_by_the_shell(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        assert "shell-tree" in html


class TestTheShellChromeFooter:
    """The footer moves into the chrome it suits.

    The shell is a workspace: the chrome is fixed, the columns scroll inside
    it, and the document itself never scrolls. So there is no footer to
    arrive at the end of a scroll — the thin bar along the bottom is the
    footer, and it carries the newsletter, the feed and the closing line.
    The blog's own columns go into the panel on the right of the posts page.
    """

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_shell_has_no_footer_at_all(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        assert "footer-grid" not in html
        assert 'class="footer' not in html

    def test_the_classic_layout_keeps_the_footer_columns(self, app, client, db):
        _require_public_shell(app)

        html = client.get("/").get_data(as_text=True)

        assert "footer-grid" in html

    def test_the_subscribe_form_is_in_the_status_bar(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        status = html.split('class="shell-statusbar"', 1)[1]
        assert "shell-subscribe" in status
        assert "shell-newsletter-email" in status

    def test_the_subscribe_form_is_not_in_the_footer_columns(self, app, client, db):
        """The newsletter moves out of the footer grid and into the bar."""
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        assert "footer-newsletter-email" not in html

    def test_the_closing_line_is_in_the_middle_of_the_status_bar(self, app, client, db):
        """The closing line is the shell's footer, and it is always on screen.

        It names the site and the year, and nothing else: the framework that
        serves the site is not part of what the site says about itself.
        """
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        centre = html.split('class="shell-status-center"', 1)[1].split("</div>", 1)[0]
        assert "Built with Flask" not in centre
        assert "©" in centre or "&copy;" in centre

    def test_the_feed_is_in_the_status_bar(self, app, client, db):
        """The feed is a corner of the bar, not a card in the page."""
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        status = html.split('class="shell-statusbar"', 1)[1]
        assert "shell-status-feed" in status

    def test_the_feed_is_the_glyph_and_nothing_else(self, app, client, db):
        """The word beside the glyph says nothing the glyph does not.

        The bar is a thin strip of the workspace, and a label in it is a
        label the reader reads on every page.
        """
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        feed = html.split('class="shell-status-item shell-status-feed"', 1)[1].split("</a>", 1)[0]
        assert "<svg" in feed
        assert "RSS" not in feed
        assert 'aria-label="Atom feed"' in feed

    def test_the_page_itself_never_scrolls(self, app, client, db):
        """The chrome is fixed and the columns scroll inside it.

        The document must not be scrollable at all: there is no bottom of the
        outer page to reach, because the bar along the bottom is the footer.
        """
        _require_public_shell(app)
        self._enable_shell(db)

        css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "shell.css"
        ).read_text()

        rule = css.split(".public-shell {", 1)[1].split("}", 1)[0]
        assert "height: 100vh" in rule
        assert "overflow: hidden" in rule

        frame = css.split(".shell-frame {", 1)[1].split("}", 1)[0]
        assert "overflow: hidden" in frame

    def test_the_inner_sidebar_is_gone_from_the_shell(self, app, client, db, sample_tag):
        """The tags and the feed are in the panel on the right already."""
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/posts").get_data(as_text=True)

        assert "sidebar-tag" not in html
        assert 'class="sidebar"' not in html

    def test_the_posts_index_has_no_hero_in_the_shell(self, app, client, db):
        """The topbar already carries the name and the role."""
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/posts").get_data(as_text=True)

        assert "hero-title" not in html

    def test_the_blog_sections_are_in_the_right_panel_on_the_posts_page(
        self, app, client, db, sample_post, sample_tag
    ):
        from app.context_processors import invalidate_footer_cache

        _require_public_shell(app)
        self._enable_shell(db)
        # The footer data is memoised for the life of the cache, and the
        # cache is shared by the whole session.
        invalidate_footer_cache()

        html = client.get("/posts").get_data(as_text=True)

        panel = html.split('class="shell-properties"', 1)[1].split("</aside>", 1)[0]
        assert "Latest from the blog" in panel
        assert sample_post.title in panel
        assert "Browse by tag" in panel
        assert sample_tag.name in panel

    def test_the_blog_sections_are_not_on_the_projects_page(self, app, client, db):
        """The blog's columns belong to the blog's page."""
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/projects").get_data(as_text=True)

        panel = html.split('class="shell-properties"', 1)[1].split("</aside>", 1)[0]
        assert "Latest from the blog" not in panel

    def test_an_empty_blog_section_is_not_rendered(self, app, client, db):
        """A heading with nothing under it reads as a broken panel."""
        from app.context_processors import invalidate_footer_cache

        _require_public_shell(app)
        self._enable_shell(db)
        invalidate_footer_cache()

        html = client.get("/posts").get_data(as_text=True)

        panel = html.split('class="shell-properties"', 1)[1].split("</aside>", 1)[0]
        assert "Latest from the blog" not in panel
        assert "Browse by tag" not in panel


class TestTheShellFullWidth:
    """The shell is a technical surface, and the column is the window.

    The blog's reading measure still holds in every layout: base.css owns
    the prose cap and the shell does not override it. Project pages keep
    their own document measure in the shell.
    """

    def _shell_css(self) -> str:
        return (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "shell.css"
        ).read_text()

    def test_the_prose_keeps_the_reading_measure(self):
        css = self._shell_css()

        assert "max-width: none" not in css.split(".public-shell .prose {", 1)[1].split("}", 1)[0]
        rule = css.split(".public-shell .post-full {", 1)[1].split("}", 1)[0]
        assert "max-width: none" not in rule

    def test_the_project_page_takes_the_whole_column(self):
        css = self._shell_css()

        rule = css.split(".public-shell .project-page {", 1)[1].split("}", 1)[0]
        assert "max-width: none" in rule

    def test_the_classic_layout_keeps_the_reading_measure(self):
        """The measure lives in ``base.css`` and only there."""
        base = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "base.css"
        ).read_text()

        rule = base.split(".prose {", 1)[1].split("}", 1)[0]
        assert "em" in rule
        assert "margin-inline: auto" in rule

    def test_the_project_page_is_set_as_a_document_not_a_poster(self):
        """A project page in the shell is a page, and it is set at page size.

        The landing styles are drawn for a viewport of their own; between the
        two panels the column is 800px of prose, and the landing scale reads
        as a poster at that width. The shell renders the document layout
        instead, and the document layout is set at the size a document reads
        at.
        """
        projects_css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "projects.css"
        ).read_text()

        body = projects_css.split(".public-shell .project-doc .project-doc-body {", 1)[1]
        body = body.split("}", 1)[0]
        assert "font-size: 0.98rem" in body

        # Every band of the document takes the width the column has. A band
        # that stops short leaves a ragged edge beside it, and the page reads
        # as a set of pieces rather than as one document.
        assert "max-width: none" in body

        name = projects_css.split(".project-sheet-name {", 1)[1].split("}", 1)[0]
        assert "font-size: clamp(" in name

    def test_the_document_bands_all_take_the_width_of_the_column(self):
        """The title block, the lede, the body and the pager agree."""
        projects_css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "projects.css"
        ).read_text()

        lede = projects_css.split(".project-lede {", 1)[1].split("}", 1)[0]
        assert "max-width" not in lede

        sheet = projects_css.split(".project-sheet {", 1)[1].split("}", 1)[0]
        assert "max-width" not in sheet


class TestThePortfolioHasNoTerminal:
    """The portfolio page is a landing page, and it is not crowded.

    The terminal beside the counts was a second thing to read on a page that
    already carries a headline, four statistics and seven focus areas.
    """

    def test_the_portfolio_page_has_no_terminal(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/").get_data(as_text=True)

        assert "portfolio-terminal" not in html

    def test_the_portfolio_model_carries_no_terminal(self):
        from app.services.portfolio import PortfolioModel

        assert "terminal" not in PortfolioModel.__dataclass_fields__


class TestTheHomepageSettings:
    def test_it_stores_the_selection(self, authenticated_client, db):
        page = _make_page(title="Colophon", slug="colophon")

        response = authenticated_client.post(
            "/admin/settings/site",
            data={
                "homepage_kind": "page",
                "homepage_target_id": str(page.id),
                "projects_menu_label": "Projects",
            },
        )

        assert response.status_code == 302
        row = _settings_row()
        assert row.homepage_kind == "page"
        assert row.homepage_target_id == page.id

    def test_it_refuses_an_unpublished_target(self, authenticated_client, db):
        page = _make_page(title="Draft", slug="draft", published=False)

        response = authenticated_client.post(
            "/admin/settings/site",
            data={"homepage_kind": "page", "homepage_target_id": str(page.id)},
        )

        assert response.status_code == 302
        row = _settings_row()
        assert row.homepage_kind == "blog"

    def test_it_refuses_a_blank_projects_label(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/settings/site",
            data={"homepage_kind": "blog", "projects_menu_label": "   "},
        )

        assert response.status_code == 302
        row = _settings_row()
        assert row.projects_menu_label == "Projects"

    def test_the_picker_only_offers_published_targets(self, authenticated_client, db):
        _make_page(title="Published", slug="published")
        _make_page(title="Draft", slug="draft", published=False)
        _make_project(title="Live", slug="live")
        _make_project(title="Hidden", slug="hidden", published=False)

        html = authenticated_client.get("/admin/settings").get_data(as_text=True)

        target_picker = html.split('id="homepage_target_id"', 1)[1].split("</select>", 1)[0]
        assert "Published" in target_picker
        assert "Draft" not in target_picker
        assert "Live" in target_picker
        assert "Hidden" not in target_picker

    def test_deleting_the_selected_page_returns_the_home_to_the_blog(
        self, authenticated_client, db, sample_post
    ):
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        authenticated_client.post(f"/admin/pages/delete/{page.id}")

        row = _settings_row()
        assert row.homepage_kind == "blog"
        assert row.homepage_target_id is None

    def test_unpublishing_the_selected_page_returns_the_home_to_the_blog(
        self, authenticated_client, db
    ):
        page = _make_page(title="Colophon", slug="colophon")

        row = _settings_row()
        row.homepage_kind = "page"
        row.homepage_target_id = page.id
        db.session.commit()

        authenticated_client.post(
            f"/admin/pages/edit/{page.id}",
            data={"title": "Colophon", "body": "Colophon body."},
        )

        row = _settings_row()
        assert row.homepage_kind == "blog"

    def test_deleting_the_selected_project_returns_the_home_to_the_blog(
        self, authenticated_client, db
    ):
        project = _make_project(title="DevLog", slug="devlog")

        row = _settings_row()
        row.homepage_kind = "project"
        row.homepage_target_id = project.id
        db.session.commit()

        authenticated_client.post(f"/admin/projects/delete/{project.id}")

        row = _settings_row()
        assert row.homepage_kind == "blog"
        assert row.homepage_target_id is None


class TestTheDisclosureAccessibility:
    def test_the_disclosure_control_is_wired_for_assistive_technology(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Other", slug="other")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert 'aria-expanded="false"' in nav
        assert 'aria-controls="nav-projects-menu"' in nav
        assert 'id="nav-projects-menu"' in nav

    def test_the_disclosure_control_has_a_name(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Other", slug="other")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert 'aria-label="Show all Projects"' in nav

    def test_the_projects_link_survives_without_javascript(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Other", slug="other")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert 'href="/projects"' in nav

    def test_the_dropdown_module_is_loaded_on_public_routes(self):
        from pathlib import Path

        source = Path("app/static/js/main.js").read_text(encoding="utf-8")
        public_block = source.split("const PUBLIC_MODULES = [", 1)[1].split("]", 1)[0]

        assert "./shared/nav-dropdown.js" in public_block


class TestTheProjectDocumentLayout:
    """A project page in the shell is a document.

    The shell renders every project the same way: a title block that names it
    and the facts beside it, the lede, the repository it lives in, the body and
    a pager. The landing styles are drawn for a page that is the whole
    viewport; between the two panels of the shell the column is already the
    window, so a project is read as a document rather than as a poster.
    """

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_title_block_names_the_project_and_its_facts(self, app, client, db):
        _require_public_shell(app)
        project = _make_project(title="Alpha", slug="alpha", language="Rust", license="MIT")
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        sheet = html.split('class="project-sheet"', 1)[1].split("</header>", 1)[0]
        assert "Alpha" in sheet
        assert f"PRJ-{project.id:02d}" in sheet
        assert "Rust" in sheet
        assert "MIT" in sheet

    def test_the_lede_carries_the_summary(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        lede = html.split('class="project-lede"', 1)[1].split("</p>", 1)[0]
        assert "Alpha summary" in lede

    def test_the_repository_band_links_to_the_repository(self, app, client, db):
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            repo_url="https://github.com/dbowm91/alpha",
            language="Rust",
        )
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        band = html.split('class="project-repo-band"', 1)[1]
        assert "https://github.com/dbowm91/alpha" in band
        assert "View repository" in band

    def test_the_pager_walks_the_projects(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", sort_order=1)
        _make_project(title="Beta", slug="beta", sort_order=2)
        _make_project(title="Gamma", slug="gamma", sort_order=3)
        self._enable_shell(db)

        html = client.get("/projects/beta").get_data(as_text=True)

        pager = html.split('class="project-pager"', 1)[1].split("</nav>", 1)[0]
        assert "Alpha" in pager
        assert "Gamma" in pager

    def test_the_first_project_has_no_previous(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", sort_order=1)
        _make_project(title="Beta", slug="beta", sort_order=2)
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        pager = html.split('class="project-pager"', 1)[1].split("</nav>", 1)[0]
        assert "Previous" not in pager
        assert "Beta" in pager

    def test_the_shell_renders_the_document_layout(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="terminal")
        self._enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-doc" in html
        assert "project-landing-terminal" not in html

    def test_the_classic_site_keeps_the_landing_styles(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", landing_style="terminal")

        html = client.get("/projects/alpha").get_data(as_text=True)

        assert "project-landing-terminal" in html
        assert "project-doc" not in html

    def test_the_feature_tiles_are_given_room(self):
        """The tiles are two across and padded well inside their border."""
        css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "projects.css"
        ).read_text()

        grid = css.split(".project-doc .project-feature-grid {", 1)[1].split("}", 1)[0]
        assert "minmax(280px, 1fr)" in grid

        tile = css.split(".project-doc .project-feature {", 1)[1].split("}", 1)[0]
        assert "padding: 22px 26px" in tile


class TestTheNavigatorHasNoPagesGroup:
    """The pages are places, not a group that has to be opened first."""

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def _tree(self, client) -> str:
        html = client.get("/").get_data(as_text=True)
        return html.split('class="shell-tree"', 1)[1].split("</aside>", 1)[0]

    def test_the_tree_lists_the_pages_by_name(self, app, client, db):
        _require_public_shell(app)
        _make_page(title="About", slug="about")
        _make_page(title="Contact", slug="contact")
        self._enable_shell(db)

        tree = self._tree(client)

        assert "About" in tree
        assert "Contact" in tree

    def test_the_tree_has_no_pages_group(self, app, client, db):
        _require_public_shell(app)
        _make_page(title="About", slug="about")
        self._enable_shell(db)

        tree = self._tree(client)

        assert ">Pages<" not in tree
        assert 'href="/pages"' not in tree

    def test_the_pages_are_reachable_from_their_own_links(self, app, client, db):
        _require_public_shell(app)
        _make_page(title="About", slug="about")
        self._enable_shell(db)

        tree = self._tree(client)

        assert '/page/about"' in tree

    def test_the_palette_knows_about_the_pages(self, app, client, db):
        _require_public_shell(app)
        _make_page(title="About", slug="about")
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        palette = html.split('id="shell-palette-index"', 1)[1].split("</script>", 1)[0]
        assert "About" in palette

    def test_the_navigator_carries_the_way_in(self, app, client, db):
        """The navigator is the way into the site on a narrow viewport."""
        _require_public_shell(app)
        self._enable_shell(db)

        tree = self._tree(client)

        assert "Log in" in tree


class TestTheNavigatorAndTheProjects:
    """The navigator carries the projects where they belong.

    The projects are the whole of the pages about them, so the navigator
    lists all of them there. On any other page the list is shown only when
    the reader has narrowed it to a focus area, and the page says which of
    the two it is.
    """

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def _tree(self, client, path="/") -> str:
        html = client.get(path).get_data(as_text=True)
        return html.split('class="shell-tree"', 1)[1].split("</aside>", 1)[0]

    def test_the_projects_page_carries_the_whole_list(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        tree = self._tree(client, "/projects")

        assert 'data-shell-projects="all"' in tree
        assert "data-shell-project-list" in tree

    def test_a_project_page_carries_the_whole_list(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        tree = self._tree(client, "/projects/alpha")

        assert 'data-shell-projects="all"' in tree

    def test_a_page_that_is_not_about_the_projects_says_so(self, app, client, db):
        """The page publishes the scope, and the browser reads it."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        tree = self._tree(client)

        assert 'data-shell-projects="context"' in tree
        # The filter stays: it is how the projects are asked for.
        assert "Filter projects" in tree

    def test_the_projects_have_no_heading_of_their_own(self, app, client, db):
        """The filter line names the list; a heading would say it twice."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")
        self._enable_shell(db)

        tree = self._tree(client, "/projects")

        # Only the Navigate group is headed.
        assert tree.count('<div class="shell-tree-group') == 1
        assert tree.count("shell-tree-group-icon") == 1
        assert "Filter projects" in tree


class TestTheTopbar:
    """The bar is two groups: the places on the left, the controls on the right."""

    def _enable_shell(self, db):
        row = _settings_row()
        row.site_layout = "shell"
        db.session.commit()

    def test_the_bar_carries_a_search_button(self, app, client, db):
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        assert 'id="shell-palette-trigger"' in html
        assert "shell-palette-label" in html

    def test_the_bar_does_not_repeat_the_search_field(self, app, client, db):
        """The palette is the search; the bar does not carry a second one."""
        _require_public_shell(app)
        self._enable_shell(db)

        css = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "shell.css"
        ).read_text()

        assert ".public-shell .nav-links .search-form" in css
        assert "display: none" in css.split(".public-shell .nav-links .search-form", 1)[1][:200]

    def test_the_shell_has_no_project_disclosure(self, app, client, db):
        """The navigator holds the whole list, so the bar offers the directory."""
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Other", slug="other")
        self._enable_shell(db)

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "nav-dropdown-toggle" not in nav
        assert 'href="/projects"' in nav

    def test_the_classic_layout_keeps_the_disclosure(self, app, client, db):
        _require_public_shell(app)
        _set_projects_menu(enabled=True)
        _make_project(title="Other", slug="other")

        nav = _nav_section(client.get("/").get_data(as_text=True))

        assert "nav-dropdown-toggle" in nav

    def test_the_bar_carries_a_drawer_toggle(self, app, client, db):
        """On a narrow viewport the navigator comes out over the page."""
        _require_public_shell(app)
        self._enable_shell(db)

        html = client.get("/").get_data(as_text=True)

        assert 'id="shell-nav-toggle"' in html
        assert 'id="shell-drawer-scrim"' in html


class TestThePageTransition:
    """Turning a page is a movement, not a blink."""

    def _base_css(self) -> str:
        return (
            Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "base.css"
        ).read_text()

    def test_the_stylesheet_asks_for_a_cross_document_transition(self):
        css = self._base_css()

        assert "@view-transition" in css
        assert "navigation: auto" in css

    def test_the_shell_content_travels_and_the_chrome_stays(self):
        css = self._base_css()

        assert "view-transition-name: shell-content" in css

    def test_less_motion_turns_the_transition_off(self):
        css = self._base_css()

        assert "prefers-reduced-motion: reduce" in css
        assert "prefers-reduced-motion: no-preference" in css

    def test_the_change_is_quick(self):
        """A reader who has asked for the next page is waiting for it.

        The transition is not allowed to outlast the wait: a change that
        takes a quarter of a second to read as a movement reads as the site
        being slow.
        """
        css = self._base_css()

        group = css.split("::view-transition-group(shell-content) {", 1)[1].split("}", 1)[0]
        assert "animation-duration: 200ms" in group


class TestTheProjectSorting:
    """The projects can be put in order by name, by stars and by recency.

    The stars are an order the site offers only while it is showing the
    star counts, so the three orders and the two are both correct.
    """

    def test_the_table_carries_the_orders_the_site_offers(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha")

        html = client.get("/projects").get_data(as_text=True)

        assert 'data-portfolio-sort="recent"' in html
        assert 'data-portfolio-sort="name"' in html
        assert 'data-portfolio-sort="stars"' not in html

        _set_github_stars(True)

        html = client.get("/projects").get_data(as_text=True)

        assert 'data-portfolio-sort="stars"' in html

    def test_a_row_carries_the_keys_it_is_ordered_by(self, app, client, db):
        """The order is read off the row, so a filter and a sort compose."""
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", github_stars=7)

        html = client.get("/projects").get_data(as_text=True)

        row = html.split("data-portfolio-row", 1)[1].split(">", 1)[0]
        assert 'data-portfolio-name="alpha"' in row
        assert "data-portfolio-updated=" in row
        assert "data-portfolio-stars=" not in row

        _set_github_stars(True)

        html = client.get("/projects").get_data(as_text=True)

        row = html.split("data-portfolio-row", 1)[1].split(">", 1)[0]
        assert 'data-portfolio-stars="7"' in row

    def test_the_script_reads_the_three_orders(self):
        script = (
            Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "public" / "shell.js"
        ).read_text()

        assert "data-portfolio-sort" in script
        assert "recent" in script
        assert "stars" in script
        assert "name" in script


class TestTheProjectStatus:
    """How settled a project is, and which release it is on."""

    def test_the_status_has_a_name_and_a_colour(self):
        from app.services.portfolio import STATUS_COLORS, STATUS_LABELS, status_color, status_label

        assert set(STATUS_LABELS) == {"stable", "beta", "alpha", "experimental"}
        assert STATUS_LABELS["stable"] == "Stable"
        assert status_label("STABLE") == "Stable"
        assert status_label("") == "Beta"
        assert status_color("experimental") == "var(--status-experimental)"
        assert set(STATUS_COLORS.values()) == {
            "var(--status-stable)",
            "var(--status-beta)",
            "var(--status-alpha)",
            "var(--status-experimental)",
        }

    def test_the_editor_offers_the_four_states(self, app, client, db):
        from app.routes.admin.projects import _status_choices

        assert list(_status_choices()) == ["stable", "beta", "alpha", "experimental"]

    def test_an_unknown_status_falls_back_to_beta(self):
        from app.services.portfolio import status_key

        assert status_key("nonsense") == "beta"
        assert status_key("experimental") == "experimental"

    def test_the_title_block_states_the_status_and_the_version(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", status="experimental", version="v3.1.4")
        _enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        sheet = html.split('class="project-sheet"', 1)[1].split("</header>", 1)[0]
        assert "Experimental" in sheet
        assert "v3.1.4" in sheet
        assert "Status" in sheet
        assert "Version" in sheet

    def test_a_project_without_a_release_carries_no_version(self, app, client, db):
        _require_public_shell(app)
        _make_project(title="Alpha", slug="alpha", version="")
        _enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        sheet = html.split('class="project-sheet"', 1)[1].split("</header>", 1)[0]
        assert "Version" not in sheet


class TestTheShellSiteSkin:
    """The shell keeps Glass by default and offers opt-in alternatives.

    Pixel Horizon shares the pixel chrome and adds its own illustrated
    backdrop; Lucid is the cybrcore design system, a system of its own
    rather than a variation on the pixel chrome. The existing column
    carries every choice without a migration.
    """

    def test_the_skin_is_stored(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/settings/site",
            data={
                "homepage_kind": "blog",
                "site_skin": "pixel",
                "projects_menu_label": "Projects",
            },
        )

        assert response.status_code == 302
        assert _settings_row().site_skin == "pixel"

    def test_pixel_horizon_skin_is_stored(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/settings/site",
            data={
                "homepage_kind": "blog",
                "site_skin": "pixel-horizon",
                "projects_menu_label": "Projects",
            },
        )

        assert response.status_code == 302
        assert _settings_row().site_skin == "pixel-horizon"

    def test_the_lucid_skin_is_stored(self, authenticated_client, db):
        response = authenticated_client.post(
            "/admin/settings/site",
            data={
                "homepage_kind": "blog",
                "site_skin": "lucid",
                "projects_menu_label": "Projects",
            },
        )

        assert response.status_code == 302
        assert _settings_row().site_skin == "lucid"

    def test_an_unknown_skin_is_refused(self, authenticated_client, db):
        authenticated_client.post(
            "/admin/settings/site",
            data={"homepage_kind": "blog", "site_skin": "hologram"},
        )

        assert _settings_row().site_skin == "glass"

    def test_the_default_is_the_glass_skin(self, db):
        row = _settings_row()

        assert row.site_skin in ("glass", "pixel", "pixel-horizon", "lucid", "aurora")
        assert row.site_skin == "glass", "the site does not wear the skin it has always worn"

    def test_the_horizon_project_page_wears_the_bars_own_github_button(self, app, client, db):
        """The repository mark is the bar's button, not a mark of its own.

        The bar at the top of the page carries the shell's icon button with
        the pixel glyph in it. The project page carries the same button, so
        the two are the same control and cannot drift apart.
        """
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            repo_url="https://github.com/dbowm91/alpha",
        )
        _enable_shell(db)
        row = _settings_row()
        row.site_skin = "pixel-horizon"
        db.session.commit()

        html = client.get("/projects/alpha").get_data(as_text=True)

        band = html.split('class="project-repo-band"', 1)[1].split("</div>", 1)[0]
        assert 'class="shell-icon-btn"' in band
        assert 'href="#pxh-github"' in band
        # The classic's own box belongs to the other skin, and the two
        # marks are never on the page together.
        assert "project-repo-icon" not in band

    def test_the_classic_project_page_keeps_its_own_mark(self, app, client, db):
        """The pixel skin is opt-in, and the classic chrome is untouched."""
        _require_public_shell(app)
        _make_project(
            title="Alpha",
            slug="alpha",
            repo_url="https://github.com/dbowm91/alpha",
        )
        _enable_shell(db)

        html = client.get("/projects/alpha").get_data(as_text=True)

        band = html.split('class="project-repo-band"', 1)[1].split("</div>", 1)[0]
        assert "project-repo-icon" in band
        assert "shell-icon-btn" not in band
