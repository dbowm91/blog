"""Regression tests for defects found in the admin console and themes audit.

Covers the reported problems:

1. the backup page header form pushed the page wider than a 390px phone;
2. the admin post preview rendered the article partial with no styles, since
   the admin shell does not load public.css;
3. the newsletter email's 600px layout table overflowed a 640px viewport;
4. bulk post checkboxes and the audit action filter had no accessible name,
   and decorative separators were read aloud;
5. chart axis labels rendered at 0.6rem (below 10px);
6. Settings kept Clear Preview enabled before a preview existed and hid the
   skin descriptions inside a 250-word paragraph;
7. status/danger buttons, toasts, badges, trends and links failed contrast
   in bundled themes;
8. abandoned admin sessions were never pruned from the sessions page.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CSS_DIR = REPO_ROOT / "app" / "static" / "css"
TEMPLATE_DIR = REPO_ROOT / "app" / "templates"


def read_css(name: str) -> str:
    return (CSS_DIR / name).read_text(encoding="utf-8")


def read_template(*parts: str) -> str:
    return TEMPLATE_DIR.joinpath(*parts).read_text(encoding="utf-8")


def rule_body(css: str, selector: str) -> str:
    """Return the declaration block of the first rule for ``selector``."""
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match, f"selector not found: {selector}"
    return match.group(1)


# ---------------------------------------------------------------------------
# 1. Backup header form
# ---------------------------------------------------------------------------


def test_backup_form_uses_wrapping_layout_instead_of_forcing_a_row():
    html = read_template("admin", "backup.html")
    assert "backup-create-form" in html
    assert "inline-form flex-row gap-sm" not in html
    assert 'class="backup-option"' in html
    assert "backup-option-hint" in html
    assert "Encrypt backup" in html
    assert "requires BACKUP_ENCRYPTION_KEY env var" in html


def test_backup_form_wraps_and_stacks_on_mobile():
    css = read_css("admin.css")
    body = rule_body(css, ".backup-create-form")
    assert "flex-wrap: wrap" in body
    assert "max-width: 100%" in body

    option = rule_body(css, ".backup-option")
    assert "min-width: 0" in option

    hint = rule_body(css, ".backup-option-hint")
    assert "var(--text-caption)" in hint

    mobile = css.split("@media (max-width: 768px)", 1)[1]
    assert ".backup-create-form" in mobile
    assert "flex-direction: column" in mobile
    assert ".backup-create-form .btn" in mobile


def test_backup_page_renders_the_wrapping_form(authenticated_client):
    response = authenticated_client.get("/admin/backup")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "backup-create-form" in html
    assert "backup-option-hint" in html


# ---------------------------------------------------------------------------
# 2. Admin post preview styles
# ---------------------------------------------------------------------------


def test_post_preview_has_scoped_styles_in_admin_css():
    css = read_css("admin.css")
    for selector in (
        ".admin-content .post-full",
        ".admin-content .post-hero",
        ".admin-content .post-hero-img",
        ".admin-content .post-hero-content",
        ".admin-content .post-hero-title",
        ".admin-content .post-content",
        ".admin-content .tldr",
        ".admin-content .share-bar",
        ".admin-content .author-card",
        ".admin-content .post-footer",
    ):
        assert selector in css, f"missing preview rule: {selector}"

    hero = rule_body(css, ".admin-content .post-hero")
    assert "aspect-ratio: 2 / 1" in hero
    assert "max-height: 400px" in hero

    img = rule_body(css, ".admin-content .post-hero-img")
    assert "width: 100%" in img
    assert "height: 100%" in img


def test_post_preview_scales_down_on_mobile():
    css = read_css("admin.css")
    mobile = css.rsplit("@media (max-width: 768px)", 1)[1]
    hero = re.search(r"\.admin-content \.post-hero\s*\{([^}]*)\}", mobile)
    assert hero is not None
    assert "aspect-ratio: 16 / 9" in hero.group(1)
    assert "max-height: 250px" in hero.group(1)

    content = re.search(r"\.admin-content \.post-content\s*\{([^}]*)\}", mobile)
    assert content is not None
    assert "padding: 16px 20px 24px" in content.group(1)


def test_post_preview_page_renders_with_admin_styles(authenticated_client, sample_post):
    response = authenticated_client.get(f"/admin/preview/{sample_post.id}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "post-full" in html
    assert "post-hero" in html
    assert "css/admin.css" in html


# ---------------------------------------------------------------------------
# 3. Newsletter email responsiveness
# ---------------------------------------------------------------------------


def test_email_layout_tables_are_presentational_and_fluid():
    html = read_template("email", "base_email.html")
    assert html.count('role="presentation"') >= 2
    assert 'width="600"' not in html
    assert 'width="100%"' in html
    assert "max-width:600px" in html


def test_newsletter_preview_is_fluid(authenticated_client, sample_post):
    response = authenticated_client.get("/admin/newsletter/preview")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'role="presentation"' in html
    assert "max-width:600px" in html
    assert 'width="600"' not in html


# ---------------------------------------------------------------------------
# 4. Accessible names and decorative separators
# ---------------------------------------------------------------------------


def test_dashboard_bulk_checkbox_has_an_accessible_name(authenticated_client, sample_post):
    response = authenticated_client.get("/admin/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert f'aria-label="Select {sample_post.title}"' in html


def test_audit_action_filter_has_an_accessible_name(authenticated_client):
    response = authenticated_client.get("/admin/audit")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'aria-label="Filter by action"' in html


def test_admin_footer_separators_are_hidden_from_assistive_tech():
    for template in ("base.html", "login_base.html"):
        html = read_template("admin", template)
        seps = re.findall(r'<span class="admin-footer-sep"[^>]*>', html)
        assert seps
        assert all('aria-hidden="true"' in tag for tag in seps), template


def test_public_breadcrumb_and_meta_separators_are_hidden_from_assistive_tech():
    for template in (("post.html",), ("tag.html",), ("_post_content.html",)):
        html = read_template(*template)
        for cls in ("breadcrumb-sep", "meta-sep"):
            seps = re.findall(rf'<span class="{cls}"[^>]*>', html)
            for tag in seps:
                assert 'aria-hidden="true"' in tag, (template, tag)


# ---------------------------------------------------------------------------
# 5. Chart label size
# ---------------------------------------------------------------------------


def test_chart_labels_are_at_least_ten_pixels():
    css = read_css("admin.css")
    for selector in (".bar-chart-label", ".chart-label"):
        body = rule_body(css, selector)
        size = re.search(r"font-size:\s*([0-9.]+)rem", body)
        assert size is not None, selector
        assert float(size.group(1)) >= 0.7, selector


# ---------------------------------------------------------------------------
# 6. Settings: preview controls and skin help
# ---------------------------------------------------------------------------


def test_clear_preview_starts_disabled(authenticated_client):
    response = authenticated_client.get("/admin/settings")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    button = re.search(r'<button[^>]*id="clear-preview"[^>]*>', html)
    assert button is not None
    assert "disabled" in button.group(0)


def test_clear_preview_state_follows_preview_lifecycle():
    src = read_template("admin", "settings.html")
    assert "function setPreviewActive(active)" in src
    assert "clearBtn.disabled = !active" in src

    show_loading = src.split("function showLoading()", 1)[1].split("function showError", 1)[0]
    assert "setPreviewActive(false)" in show_loading

    show_error = src.split("function showError(message)", 1)[1].split("function renderWarnings", 1)[
        0
    ]
    assert "setPreviewActive(true)" in show_error

    clear_handler = src.split("if (clearBtn) {", 1)[1].split("});", 1)[0]
    assert "removeAttribute('data-color-scheme')" in clear_handler
    assert "setPreviewActive(false)" in clear_handler


def test_skin_help_is_a_collapsible_list_of_every_skin(authenticated_client):
    response = authenticated_client.get("/admin/settings")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert '<details class="skin-help">' in html
    assert '<details class="skin-help" open' not in html
    assert "<summary>Compare the 15 skins</summary>" in html

    details = html.split('<details class="skin-help">', 1)[1].split("</details>", 1)[0]
    assert details.count("<li>") == 15
    for skin in (
        "Glass",
        "Pixel",
        "Pixel Horizon",
        "Lucid",
        "Aurora",
        "Ember",
        "Cobalt",
        "Basalt",
        "Meridian",
        "Glacier",
        "Cardinal",
        "Verdant",
        "Citron",
        "Tidemark",
        "Bindery",
    ):
        assert f"<strong>{skin}</strong>" in details

    # The old wall of text is gone, and the select still offers every skin.
    assert "Skin and color scheme are independent; Glass remains the default" not in html
    for value in (
        "glass",
        "pixel",
        "pixel-horizon",
        "lucid",
        "aurora",
        "ember",
        "cobalt",
        "basalt",
        "meridian",
        "glacier",
        "cardinal",
        "verdant",
        "citron",
        "tidemark",
        "bindery",
    ):
        assert f'value="{value}"' in html


# ---------------------------------------------------------------------------
# 7. Contrast-safe status and danger styling
# ---------------------------------------------------------------------------


def test_danger_buttons_and_toasts_use_surface_mix_and_primary_ink():
    css = read_css("base.css")

    danger = rule_body(css, ".btn-danger")
    assert "color-mix" in danger
    assert "color: var(--text)" in danger

    primed = rule_body(css, ".btn-danger-primed")
    assert "var(--red-dim)" in primed
    assert "color: var(--text)" in primed
    assert "border-color: var(--red)" in primed

    for selector in (".toast-success", ".toast-error"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "color: var(--text)" in body, selector


def test_admin_flash_badges_and_trends_use_contrast_safe_colors():
    css = read_css("admin.css")

    for selector in (".flash-success", ".flash-error"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "color: var(--text)" in body, selector

    for selector in (".badge-published", ".badge-spam", ".badge-action-spam"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "color: var(--text)" in body, selector

    for selector in (".trend-up", ".trend-down", ".stat-sub"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "var(--text)" in body, selector

    for selector in (".editor-media-status.is-error", "#confirm-modal.danger .modal-content h2"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "var(--text)" in body, selector

    pending = rule_body(css, ".nav-pending-badge")
    assert "color: var(--text-on-accent)" in pending

    sep = rule_body(css, ".admin-footer-sep")
    assert "color: var(--text-caption)" in sep


def test_form_errors_and_image_remove_label_use_mixed_red():
    css = read_css("forms.css")
    for selector in (".form-error", ".remove-image-label"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "var(--text)" in body, selector


def test_public_lede_and_author_bio_use_caption_ink():
    project_css = read_css("projects.css")
    assert "color: var(--text-caption)" in rule_body(project_css, ".portfolio-lede")
    assert "color: var(--text-secondary)" not in project_css
    for selector in (
        ".portfolio-chip",
        ".portfolio-bom-cell",
        ".portfolio-bom-summary",
        ".project-summary",
        ".project-feature-text",
        ".project-sheet-fact dd",
    ):
        assert "color: var(--text-caption)" in rule_body(project_css, selector), selector


def test_project_status_chip_uses_text_ink_on_the_surface():
    body = rule_body(read_css("projects.css"), ".portfolio-bom-state")
    assert "color: var(--text)" in body
    assert "background: var(--bg-surface)" in body
    assert "var(--status) 55%" in body


def test_project_category_chip_uses_text_ink_and_a_coloured_frame():
    body = rule_body(read_css("projects.css"), ".portfolio-bom-chip.is-category")
    assert "color: var(--text)" in body
    assert "border-color: color-mix" in body


@pytest.mark.parametrize(
    "skin",
    ["aurora", "basalt", "cardinal", "citron", "cobalt", "ember", "glacier", "meridian", "verdant"],
)
def test_skin_status_chip_uses_text_ink(skin):
    body = rule_body(read_css(f"{skin}.css"), f".public-shell.{skin}-skin .portfolio-bom-state")
    assert "color: var(--text)" in body
    assert "var(--status, var(--text-caption))" not in body


def test_project_active_chip_uses_surface_mix_and_text_ink():
    body = rule_body(read_css("projects.css"), ".portfolio-chip.is-active")
    assert "color-mix" in body
    assert "color: var(--text)" in body
    content = read_template("_post_content.html")
    bio = re.search(r"\.author-bio\s*\{([^}]*)\}", content)
    assert bio is not None
    assert "color: var(--text-caption)" in bio.group(1)
    assert "var(--text-dim)" not in bio.group(1)


@pytest.mark.parametrize(
    "skin",
    [
        "aurora",
        "bindery",
        "cardinal",
        "citron",
        "ember",
        "glacier",
        "meridian",
        "tidemark",
        "verdant",
    ],
)
def test_skin_share_label_uses_caption_ink(skin):
    css = read_css(f"{skin}.css")
    body = rule_body(css, f".public-shell.{skin}-skin .share-label")
    assert "color: var(--text-caption)" in body


def test_mobile_heading_anchor_uses_caption_ink_at_full_opacity():
    css = read_css("public.css")
    blocks = re.findall(r"\.prose \.anchor-link\s*\{([^}]*)\}", css)
    assert blocks
    mobile = next(
        b for b in blocks if "opacity:" in b and "0.35" not in b and "opacity: 0" not in b
    )
    assert "opacity: 1" in mobile
    assert "color: var(--text-caption)" in mobile


def test_public_flash_messages_use_contrast_safe_status_colors():
    css = read_css("public.css")
    for selector in (".flash-success", ".flash-error", ".flash-info"):
        body = rule_body(css, selector)
        assert "color-mix" in body, selector
        assert "color: var(--text)" in body, selector


@pytest.mark.parametrize(
    "selector",
    [
        ".contact-lead p",
        ".contact-check",
        ".contact-status",
        ".contact-fact dd",
        ".comment-form-guidance",
        ".comment-reply-link",
        ".comment-reply-heading",
    ],
)
def test_public_reader_text_uses_the_derived_caption_role(selector):
    """--text-secondary drops below 4.5:1 in 18 bundled themes; caption is derived."""
    assert "color: var(--text-caption)" in rule_body(read_css("public.css"), selector)


@pytest.mark.parametrize(
    "selector",
    [
        ".contact-inbox-intro",
        ".contact-message-body",
        ".comment-content",
        ".rule-note",
        ".rule-test",
    ],
)
def test_admin_reader_text_uses_the_derived_caption_role(selector):
    assert "color: var(--text-caption)" in rule_body(read_css("admin.css"), selector)


def test_block_action_badge_uses_surface_backed_ink():
    body = rule_body(read_css("admin.css"), ".badge-action-block")
    assert "var(--bg-surface)" in body
    assert "color: var(--text)" in body
    assert "text-secondary" not in body


# ---------------------------------------------------------------------------
# 8. Stale admin session pruning
# ---------------------------------------------------------------------------


def _make_session(db, user_id: int, session_id: str, last_activity=None):
    from app.models import AdminSession

    session = AdminSession(
        user_id=user_id,
        session_id=session_id,
        ip_address="127.0.0.1",
        user_agent="Test Browser",
    )
    if last_activity is not None:
        session.last_activity = last_activity
    db.session.add(session)
    db.session.commit()
    return session


def test_prune_stale_admin_sessions_removes_idle_and_null_rows(db, admin_user):
    from app.models import AdminSession
    from app.routes.admin.helpers import prune_stale_admin_sessions
    from app.utils import utc_now

    now = utc_now()
    _make_session(db, admin_user.id, "stale-session", now - timedelta(days=30))
    _make_session(db, admin_user.id, "fresh-session", now)
    never_seen = AdminSession(
        user_id=admin_user.id,
        session_id="null-activity-session",
        last_activity=None,
    )
    db.session.add(never_seen)
    db.session.commit()
    # The column default supplies a timestamp on insert, so clear it explicitly
    # to model a legacy row that never recorded activity.
    db.session.execute(
        db.text("UPDATE admin_sessions SET last_activity = NULL WHERE id = :id"),
        {"id": never_seen.id},
    )
    db.session.commit()

    pruned = prune_stale_admin_sessions()

    assert pruned == 2
    remaining = db.session.execute(db.select(AdminSession.session_id)).scalars().all()
    assert remaining == ["fresh-session"]


def test_app_config_publishes_the_configured_session_lifetime(app):
    """The pruning helper reads this key, so the factory must populate it."""
    from app.config import SESSION_LIFETIME_HOURS

    assert app.config.get("SESSION_LIFETIME_SECONDS") == SESSION_LIFETIME_HOURS * 3600


def test_sessions_page_prunes_abandoned_sessions(authenticated_client, db, admin_user, app):
    from app.models import AdminSession
    from app.utils import utc_now

    app.config["SESSION_LIFETIME_SECONDS"] = 3600
    _make_session(db, admin_user.id, "abandoned-session", utc_now() - timedelta(days=2))

    response = authenticated_client.get("/admin/sessions")
    assert response.status_code == 200
    assert "abandoned-session" not in response.get_data(as_text=True)
    remaining = db.session.execute(db.select(AdminSession.session_id)).scalars().all()
    assert "abandoned-session" not in remaining


def test_login_prunes_abandoned_sessions(client, db, admin_user, app):
    from app.models import AdminSession
    from app.utils import utc_now
    from tests.conftest import TEST_PASSWORD

    app.config["SESSION_LIFETIME_SECONDS"] = 3600
    _make_session(db, admin_user.id, "abandoned-session", utc_now() - timedelta(days=2))

    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": TEST_PASSWORD},
    )
    assert response.status_code in (302, 303)

    remaining = (
        db.session.execute(db.select(AdminSession).filter_by(user_id=admin_user.id)).scalars().all()
    )
    assert len(remaining) == 1
    assert remaining[0].session_id != "abandoned-session"
