import importlib
import re
from datetime import date, timedelta

from app.models import Comment


def test_new_post_cover_preview_is_hidden_without_a_source(authenticated_client):
    response = authenticated_client.get("/admin/new")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    match = re.search(r'<img[^>]*id="image-preview-img"[^>]*>', html)
    assert match is not None
    assert "src=" not in match.group(0)
    assert "style=" not in match.group(0)
    assert 'class="image-preview-hidden"' in match.group(0)


def test_edit_post_keeps_cover_preview_and_remove_control(
    authenticated_client, app, db, sample_post, monkeypatch
):
    sample_post.image = "cover.png"
    db.session.commit()
    monkeypatch.setitem(
        app.jinja_env.filters,
        "post_image_url",
        lambda post: "/static/uploads/cover.png" if post and post.image else None,
    )
    monkeypatch.setitem(app.jinja_env.filters, "post_image_srcset", lambda post: None)

    response = authenticated_client.get(f"/admin/edit/{sample_post.id}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="image-preview-img" src="/static/uploads/cover.png"' in html
    assert 'id="remove-image-btn"' in html


def test_pending_comment_count_excludes_spam_and_is_visible_in_admin(
    authenticated_client, db, sample_post
):
    db.session.add_all(
        [
            Comment(
                post_id=sample_post.id,
                author_name="Pending One",
                author_email="pending1@example.com",
                content="Awaiting review",
                approved=False,
                is_spam=False,
            ),
            Comment(
                post_id=sample_post.id,
                author_name="Pending Two",
                author_email="pending2@example.com",
                content="Also awaiting review",
                approved=False,
                is_spam=False,
            ),
            Comment(
                post_id=sample_post.id,
                author_name="Spam",
                author_email="spam@example.com",
                content="Quarantined",
                approved=False,
                is_spam=True,
            ),
        ]
    )
    db.session.commit()

    comments_html = authenticated_client.get("/admin/comments?approved=all&spam=all").get_data(
        as_text=True
    )
    assert "2 awaiting review" in comments_html
    assert 'class="nav-pending-badge" aria-label="2 pending comments">2</span>' in comments_html

    dashboard_html = authenticated_client.get("/admin/").get_data(as_text=True)
    assert (
        'href="/admin/comments" class="stat-card stat-card-accent-comments stat-card-link"'
        in dashboard_html
    )
    assert "Pending Comments" in dashboard_html
    assert 'class="nav-pending-badge" aria-label="2 pending comments">2</span>' in dashboard_html


def test_admin_login_links_to_forgot_password(client):
    response = client.get("/admin/login")
    assert response.status_code == 200
    assert b'href="/admin/forgot-password">Forgot password?</a>' in response.data


def test_chart_date_labels_are_distinct_and_readable(authenticated_client, monkeypatch):
    dashboard_html = authenticated_client.get("/admin/").get_data(as_text=True)
    dashboard_labels = re.findall(r'<span class="bar-chart-label">([^<]*)</span>', dashboard_html)
    visible_dashboard_labels = [label.strip() for label in dashboard_labels if label.strip()]
    assert len(visible_dashboard_labels) >= 4
    assert len(set(visible_dashboard_labels)) == len(visible_dashboard_labels)
    assert all(re.fullmatch(r"[A-Z][a-z]{2} \d{2}", label) for label in visible_dashboard_labels)

    daily_views = [
        {"date": date(2026, 1, 1) + timedelta(days=index), "views": index + 1}
        for index in range(30)
    ]
    analytics_module = importlib.import_module("app.routes.admin.analytics")
    monkeypatch.setattr(
        analytics_module,
        "_get_analytics_data",
        lambda days: {
            "daily_views": daily_views,
            "total_views": sum(item["views"] for item in daily_views),
            "top_posts": [],
            "share_platforms": [],
            "share_counts_analytics": {},
            "referrer_summary": {},
            "total_subscribers": 0,
            "confirmed_subscribers": 0,
        },
    )
    analytics_html = authenticated_client.get("/admin/analytics?days=30").get_data(as_text=True)
    analytics_labels = re.findall(r'<span class="chart-label">([^<]*)</span>', analytics_html)
    visible_analytics_labels = [label.strip() for label in analytics_labels if label.strip()]
    assert 4 <= len(visible_analytics_labels) <= 6
    assert len(set(visible_analytics_labels)) == len(visible_analytics_labels)
    assert all(re.fullmatch(r"[A-Z][a-z]{2} \d{2}", label) for label in visible_analytics_labels)
