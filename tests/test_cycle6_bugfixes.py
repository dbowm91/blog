"""Regression tests for the sixth bug audit cycle."""

from __future__ import annotations

import io
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.appearance.fonts import CUSTOM_FONT_PREFIX
from app.appearance.uploads import save_custom_backdrop
from app.context_processors import resolve_canonical_path
from app.models import AdminSession, CommentRule, Page, Post, Project, SiteSettings, Tag, User
from app.routes.admin.helpers.tags import _get_or_create_tags
from app.services.appearance_settings import CUSTOM_OPTION
from app.services.tag import get_or_create_tags
from app.utils import sanitize_css
from tests.conftest import TEST_PASSWORD


@pytest.mark.parametrize(
    "payload",
    [
        "</style><img src=x onerror=alert(1)>{color:red}",
        'a[title="</style><img src=x onerror=alert(1)>"]{color:red}',
        'a{font-family:"</style><img src=x onerror=alert(1)>"}',
        'a{font-family:"\\3c /style><img src=x>"}',
        "a{color:red/* </style> */}",
    ],
)
def test_sanitize_css_strips_style_tag_breakouts(payload):
    result = sanitize_css(payload)

    assert "<" not in result
    assert "</style" not in result.lower()


@pytest.mark.parametrize(
    "payload",
    [
        "a{background-image:image-set(url(http://evil/x.png) 1x)}",
        'a{background-image:image-set("http://evil/x.png" 1x)}',
        "a{background-image:cross-fade(url(http://evil/a.png), url(http://evil/b.png), 50%)}",
        "a{background-image:linear-gradient(red, url(http://evil/a.png))}",
    ],
)
def test_sanitize_css_strips_nested_url_functions(payload):
    result = sanitize_css(payload)

    assert "url(" not in result.lower()
    assert "image-set" not in result.lower()
    assert "cross-fade" not in result.lower()


def test_sanitize_css_keeps_safe_css_alongside_dropped_rules():
    result = sanitize_css('body { color: red; } a[title="</style>"]{color:blue}')

    assert "body" in result
    assert "color: red" in result
    assert "blue" not in result
    assert "<" not in result


def test_get_or_create_tags_deduplicates_slug_collisions(db):
    tags = _get_or_create_tags(["Python", "python", "  Python  "])

    assert len(tags) == 1
    db.session.commit()
    rows = db.session.execute(db.select(Tag)).scalars().all()
    assert len(rows) == 1


def test_get_or_create_tags_returns_an_existing_tag_once(db):
    existing = Tag(name="Python", slug="python")
    db.session.add(existing)
    db.session.commit()

    tags = _get_or_create_tags(["Python", "python"])

    assert len(tags) == 1
    assert tags[0].id == existing.id


def test_service_get_or_create_tags_deduplicates_slug_collisions(db):
    tags = get_or_create_tags(["Alpha", "alpha"])

    assert len(tags) == 1
    db.session.commit()


def test_backdrop_upload_rejects_non_utf8_bytes():
    class Upload:
        filename = "art.svg"

        def read(self):
            return b"\xff\xfe<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>"

    class Storage:
        files = {}

        def save(self, filename, data):
            self.files[filename] = data
            return filename

    storage = Storage()
    name, error = save_custom_backdrop(storage, Upload())

    assert name is None
    assert error == "The backdrop must be a UTF-8 encoded SVG document."
    assert storage.files == {}


def test_edit_post_recovery_redirects_to_dashboard(
    authenticated_client, db, sample_post, monkeypatch
):
    import app.routes.admin.posts.editor as editor

    state = {"failed": False}
    original_get = Session.get

    def fail_updates(post, searchable_changed):
        state["failed"] = True
        raise IntegrityError("UPDATE posts", {}, Exception("duplicate slug"))

    def fake_get(self, entity, ident, **kwargs):
        if state["failed"] and entity is Post:
            return None
        return original_get(self, entity, ident, **kwargs)

    monkeypatch.setattr(editor, "_apply_cache_and_fts_updates", fail_updates)
    monkeypatch.setattr(Session, "get", fake_get)

    response = authenticated_client.post(
        f"/admin/edit/{sample_post.id}",
        data={"title": "Changed", "body": "Changed body", "published": "on"},
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/")


def _make_user(db, username: str, *, is_admin: bool = False) -> User:
    user = User(username=username, email=f"{username}@example.com", is_admin=is_admin)
    user.set_password(TEST_PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def test_expired_public_session_redirects_to_public_login(client, db):
    _make_user(db, "reader")
    login = client.post("/login", data={"identifier": "reader", "password": TEST_PASSWORD})
    assert login.status_code == 302
    assert client.get("/account").status_code == 200

    with client.session_transaction() as sess:
        sess["last_activity"] = str(time.time() - 10_000_000)

    response = client.get("/account")

    assert response.status_code == 302
    location = urlparse(response.headers["Location"])
    assert location.path == "/login"
    assert parse_qs(location.query).get("next") == ["/account"]
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_expired_admin_session_still_redirects_to_admin_login(client, db):
    _make_user(db, "expiredadmin", is_admin=True)
    login = client.post(
        "/admin/login",
        data={"username": "expiredadmin", "password": TEST_PASSWORD},
    )
    assert login.status_code == 302
    assert client.get("/admin/").status_code == 200

    with client.session_transaction() as sess:
        sess["last_activity"] = str(time.time() - 10_000_000)

    response = client.get("/admin/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/login")
    assert db.session.execute(db.select(AdminSession)).scalars().all() == []


def _set_homepage(db, kind: str, target_id: int) -> None:
    settings = SiteSettings.get_instance()
    settings.homepage_kind = kind
    settings.homepage_target_id = target_id
    db.session.commit()


def test_canonical_path_page_target_does_not_capture_project_slug(app, db):
    page = Page(title="About", slug="about", body="Body", published=True)
    project = Project(title="About", slug="about", published=True)
    db.session.add_all([page, project])
    db.session.commit()
    _set_homepage(db, "page", page.id)

    with app.test_request_context("/page/about"):
        assert resolve_canonical_path("/page/about", {"slug": "about"}) == "/"
    with app.test_request_context("/projects/about"):
        assert resolve_canonical_path("/projects/about", {"slug": "about"}) == "/projects/about"


def test_canonical_path_project_target_ignores_subpaths_and_page_collision(app, db):
    page = Page(title="Demo", slug="demo", body="Body", published=True)
    project = Project(title="Demo", slug="demo", published=True)
    db.session.add_all([page, project])
    db.session.commit()
    _set_homepage(db, "project", project.id)

    with app.test_request_context("/projects/demo"):
        assert resolve_canonical_path("/projects/demo", {"slug": "demo"}) == "/"
    with app.test_request_context("/projects/demo/docs"):
        assert (
            resolve_canonical_path("/projects/demo/docs", {"slug": "demo"}) == "/projects/demo/docs"
        )
    with app.test_request_context("/page/demo"):
        assert resolve_canonical_path("/page/demo", {"slug": "demo"}) == "/page/demo"


def test_comment_rule_created_at_is_not_nullable():
    assert CommentRule.__table__.c.created_at.nullable is False


def test_appearance_settings_cleans_up_upload_after_validation_error(
    authenticated_client, db, isolated_uploads
):
    settings = SiteSettings.get_instance()
    settings.font_sans = "inter"
    settings.font_mono = "jetbrains-mono"
    settings.backdrop = "grid"
    db.session.commit()

    response = authenticated_client.post(
        "/admin/settings/appearance",
        data={
            "font_sans": CUSTOM_OPTION,
            "font_mono": "not-a-real-font",
            "backdrop": "grid",
            "font_sans_file": (io.BytesIO(b"wOF2" + b"\x00" * 32), "Mine.woff2"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"not an available" in response.data
    assert list(isolated_uploads.iterdir()) == []


def test_appearance_settings_ignores_uploads_for_bundled_selection(
    authenticated_client, db, isolated_uploads
):
    settings = SiteSettings.get_instance()
    settings.font_sans = "inter"
    settings.font_mono = "jetbrains-mono"
    settings.backdrop = "grid"
    db.session.commit()

    response = authenticated_client.post(
        "/admin/settings/appearance",
        data={
            "font_sans": "inter",
            "font_mono": "jetbrains-mono",
            "backdrop": "grid",
            "font_sans_file": (io.BytesIO(b"wOF2" + b"\x00" * 32), "Ignored.woff2"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert list(isolated_uploads.iterdir()) == []


def test_appearance_settings_keeps_a_valid_custom_font_upload(
    authenticated_client, db, isolated_uploads
):
    settings = SiteSettings.get_instance()
    settings.font_sans = "inter"
    settings.font_mono = "jetbrains-mono"
    settings.backdrop = "grid"
    db.session.commit()

    response = authenticated_client.post(
        "/admin/settings/appearance",
        data={
            "font_sans": CUSTOM_OPTION,
            "font_mono": "jetbrains-mono",
            "backdrop": "grid",
            "font_sans_file": (io.BytesIO(b"wOF2" + b"\x00" * 32), "Mine.woff2"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )

    assert response.status_code == 200
    files = list(isolated_uploads.iterdir())
    assert len(files) == 1
    assert files[0].name.startswith(CUSTOM_FONT_PREFIX)
    db.session.expire_all()
    assert SiteSettings.get_instance().font_sans == files[0].name


def test_backup_code_login_aborts_when_consumption_commit_fails(client, admin_user, db):
    admin_user.set_totp_secret("TESTSECRET234567TESTSECRET234567")
    admin_user.totp_enabled = True
    admin_user.backup_codes_hashed = [
        "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
    ]
    db.session.commit()

    with patch("pyotp.TOTP.verify", return_value=False):
        with patch.object(User, "check_password", return_value=True):
            client.post("/admin/login", data={"username": "admin", "password": TEST_PASSWORD})
            with patch.object(
                db.session,
                "commit",
                side_effect=OperationalError("UPDATE users", {}, Exception("db down")),
            ):
                response = client.post("/admin/login-2fa", data={"token": "12345678"})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/login-2fa")
    with client.session_transaction() as sess:
        assert "_user_id" not in sess
    assert db.session.execute(db.select(AdminSession)).scalars().all() == []
    db.session.expire_all()
    stored = db.session.get(User, admin_user.id)
    assert stored.verify_backup_code("12345678") is True


def test_engine_options_are_set_before_db_init_app(monkeypatch, tmp_path):
    from flask_sqlalchemy import SQLAlchemy

    from app import create_app, limiter
    from app.extensions import db as app_db

    captured = {}
    filters_before = list(limiter._request_filters)
    original_init_app = SQLAlchemy.init_app
    sqlite_path = tmp_path / "factory.db"

    def spy_init_app(self, application):
        captured["options"] = dict(application.config.get("SQLALCHEMY_ENGINE_OPTIONS", {}))
        original_uri = application.config.get("SQLALCHEMY_DATABASE_URI")
        application.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{sqlite_path}"
        application.config["SQLALCHEMY_ENGINE_OPTIONS"] = {}
        try:
            return original_init_app(self, application)
        finally:
            application.config["SQLALCHEMY_DATABASE_URI"] = original_uri

    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", "postgresql://user:pass@localhost/blog")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("DEVLOG_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DEVLOG_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("UPLOAD_FOLDER", str(tmp_path / "uploads"))
    monkeypatch.setattr(SQLAlchemy, "init_app", spy_init_app)

    try:
        application = create_app()
    finally:
        limiter._request_filters[:] = filters_before

    assert application.config["SQLALCHEMY_TRACK_MODIFICATIONS"] is False
    assert captured["options"] == {
        "pool_size": 10,
        "max_overflow": 20,
        "pool_recycle": 3600,
        "pool_pre_ping": True,
        "pool_timeout": 30,
    }
    assert app_db is not None
