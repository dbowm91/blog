from pathlib import Path
import re

from sqlalchemy import select

from app.models import Page, SiteSettings


def test_privacy_page_uses_public_layout_and_footer_link(client, db):
    settings = db.session.execute(select(SiteSettings).limit(1)).scalar_one_or_none()
    if settings is None:
        settings = SiteSettings()
        db.session.add(settings)
    settings.site_layout = "classic"
    db.session.commit()

    response = client.get("/privacy")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert '<main id="main-content"' in html
    assert '<footer class="footer"' in html
    assert 'href="/privacy">Privacy notice</a>' in html
    assert "Last updated: December 17, 2026" in html
    for topic in ("Comments", "Newsletter", "Contact messages", "Analytics", "Cookies"):
        assert topic in html
    assert "Personal information is not sold." in html
    assert 'href="/page/contact"' in html


def test_comment_form_shows_guidance_privacy_link_and_server_limits(client, sample_post):
    html = client.get(f"/post/{sample_post.slug}").get_data(as_text=True)

    assert "Comments are held for moderation before they appear." in html
    assert "Your email address is not published." in html
    assert 'href="/privacy">privacy notice</a>' in html

    name = re.search(r'<input[^>]*name="author_name"[^>]*>', html)
    email = re.search(r'<input[^>]*name="author_email"[^>]*>', html)
    content = re.search(r'<textarea[^>]*name="content"[^>]*>', html)
    assert name is not None and 'maxlength="100"' in name.group(0)
    assert email is not None and 'maxlength="254"' in email.group(0)
    assert content is not None
    assert re.search(r'minlength="\d+"', content.group(0))
    assert re.search(r'maxlength="\d+"', content.group(0))


def test_contact_human_checkbox_is_required_with_accessible_hint(client, db):
    page = Page(title="Contact", slug="contact", body="Get in touch.", published=True)
    db.session.add(page)
    db.session.commit()

    html = client.get("/page/contact").get_data(as_text=True)
    checkbox = re.search(r'<input type="checkbox" name="human"[^>]*>', html)

    assert checkbox is not None and " required" in checkbox.group(0)
    assert 'aria-describedby="contact-human-hint"' in checkbox.group(0)
    assert 'id="contact-human-hint"' in html
    assert "Please check this box before sending your message." in html
    assert 'href="/privacy">privacy notice</a>' in html


def test_shared_public_comment_css_preserves_line_breaks():
    root = Path(__file__).resolve().parents[1]
    public_css = (root / "app/static/css/public.css").read_text()
    bindery_css = (root / "app/static/css/bindery.css").read_text()

    assert re.search(r"\.comment-body\s*\{[^}]*white-space:\s*pre-line", public_css)
    assert "white-space: pre-line" not in bindery_css
