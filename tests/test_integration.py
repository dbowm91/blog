"""Integration tests covering critical user flows end-to-end."""

import io
import os
from unittest.mock import patch

from sqlalchemy import select, func

from app.models import NewsletterDelivery, Post, Tag, Subscriber, User
from app.utils import utc_now


# ---------------------------------------------------------------------------
# 1. Full post lifecycle
# ---------------------------------------------------------------------------


class TestPostLifecycle:
    """Create -> edit -> publish -> view publicly -> delete."""

    def test_full_post_lifecycle(self, authenticated_client, client, db, admin_user):
        # -- Create a draft post --
        resp = authenticated_client.post(
            "/admin/new",
            data={
                "title": "Lifecycle Post",
                "body": "Initial body content.",
                "summary": "Lifecycle summary",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Post created" in resp.data

        post = db.session.execute(select(Post).filter_by(title="Lifecycle Post")).scalar_one()
        assert post.slug == "lifecycle-post"
        assert post.published is False

        # -- Edit: update title and add tags --
        resp = authenticated_client.post(
            f"/admin/edit/{post.id}",
            data={
                "title": "Lifecycle Post Updated",
                "body": "Updated body content.",
                "summary": "Updated summary",
                "tags": "integration, testing",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Post updated" in resp.data

        db.session.expire(post)
        post = db.session.get(Post, post.id)
        assert post.title == "Lifecycle Post Updated"
        assert post.slug == "lifecycle-post-updated"
        tag_names = {t.name for t in post.tags}
        assert tag_names == {"integration", "testing"}

        # -- Publish --
        resp = authenticated_client.post(
            f"/admin/edit/{post.id}",
            data={
                "title": "Lifecycle Post Updated",
                "body": "Updated body content.",
                "summary": "Updated summary",
                "tags": "integration, testing",
                "published": "on",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        db.session.expire(post)
        post = db.session.get(Post, post.id)
        assert post.published is True
        assert post.published_at is not None

        # -- View publicly --
        resp = client.get(f"/post/{post.slug}")
        assert resp.status_code == 200
        assert b"Lifecycle Post Updated" in resp.data
        assert b"Updated body content" in resp.data

        # -- Delete --
        resp = authenticated_client.post(f"/admin/delete/{post.id}", follow_redirects=True)
        assert resp.status_code == 200
        assert b"Post deleted" in resp.data
        assert db.session.get(Post, post.id) is None


# ---------------------------------------------------------------------------
# 2. Subscription flow
# ---------------------------------------------------------------------------


class TestSubscriptionFlow:
    """Subscribe -> confirm -> unsubscribe."""

    def test_subscribe_confirm_unsubscribe(self, client, db):
        from unittest.mock import patch

        # -- Subscribe --
        with patch("app.routes.public.subscribe.send_confirmation_task"):
            resp = client.post(
                "/subscribe", data={"email": "flow@example.com"}, follow_redirects=True
            )
            assert resp.status_code == 200

        sub = db.session.execute(
            select(Subscriber).filter_by(email="flow@example.com")
        ).scalar_one()
        assert sub.confirmed is False
        token = sub.token

        # -- Confirm --
        resp = client.get(f"/confirm/{token}", follow_redirects=True)
        assert resp.status_code == 200
        sub = db.session.execute(
            select(Subscriber).filter_by(email="flow@example.com")
        ).scalar_one()
        assert sub.confirmed is True

        # -- Unsubscribe --
        resp = client.get(f"/unsubscribe/{token}", follow_redirects=True)
        assert resp.status_code == 200
        sub = db.session.execute(
            select(Subscriber).filter_by(email="flow@example.com")
        ).scalar_one()
        assert sub.unsubscribed_at is not None


# ---------------------------------------------------------------------------
# 3. Search flow
# ---------------------------------------------------------------------------


class TestSearchFlow:
    """Create posts -> search -> verify results."""

    def test_search_returns_matching_posts(self, client, db, admin_user):
        posts = [
            Post(
                title="Flask Tips",
                slug="flask-tips",
                body="Learn Flask best practices.",
                published=True,
                published_at=utc_now(),
            ),
            Post(
                title="Django Guide",
                slug="django-guide",
                body="A guide to Django.",
                published=True,
                published_at=utc_now(),
            ),
            Post(
                title="Python Tricks",
                slug="python-tricks",
                body="Useful Python tricks.",
                published=True,
                published_at=utc_now(),
            ),
        ]
        db.session.add_all(posts)
        db.session.commit()

        # Search for "Flask"
        resp = client.get("/search?q=Flask")
        assert resp.status_code == 200
        assert b"Flask Tips" in resp.data
        assert b"Django Guide" not in resp.data

        # Search for "Python"
        resp = client.get("/search?q=Python")
        assert resp.status_code == 200
        assert b"Python Tricks" in resp.data

    def test_search_no_results(self, client, db, admin_user):
        Post(title="Only Post", slug="only-post", body="Content", published=True)
        db.session.commit()
        resp = client.get("/search?q=nonexistentxyz")
        assert resp.status_code == 200
        assert b"No posts match your search" in resp.data


# ---------------------------------------------------------------------------
# 4. Tag flow
# ---------------------------------------------------------------------------


class TestTagFlow:
    """Create posts with tags -> browse by tag -> verify counts."""

    def test_tag_browse_and_counts(self, client, db, admin_user):
        tag_py = Tag(name="Python", slug="python")
        tag_fl = Tag(name="Flask", slug="flask")
        db.session.add_all([tag_py, tag_fl])
        db.session.flush()

        p1 = Post(title="Post A", slug="post-a", body="A", published=True, published_at=utc_now())
        p2 = Post(title="Post B", slug="post-b", body="B", published=True, published_at=utc_now())
        p1.tags.extend([tag_py, tag_fl])
        p2.tags.append(tag_py)
        db.session.add_all([p1, p2])
        db.session.commit()

        # Browse Python tag
        resp = client.get("/tag/python")
        assert resp.status_code == 200
        assert b"Post A" in resp.data
        assert b"Post B" in resp.data

        # Browse Flask tag
        resp = client.get("/tag/flask")
        assert resp.status_code == 200
        assert b"Post A" in resp.data
        assert b"Post B" not in resp.data

        # Tag counts: verify via direct DB query of the post_tags join
        from app.models import post_tags

        py_count = db.session.execute(
            select(func.count()).select_from(post_tags).filter(post_tags.c.tag_id == tag_py.id)
        ).scalar_one()
        fl_count = db.session.execute(
            select(func.count()).select_from(post_tags).filter(post_tags.c.tag_id == tag_fl.id)
        ).scalar_one()
        assert py_count == 2
        assert fl_count == 1


# ---------------------------------------------------------------------------
# 5. Newsletter reset flow
# ---------------------------------------------------------------------------


class TestNewsletterResetFlow:
    """Create post -> mark newsletter sent -> reset."""

    def test_newsletter_reset(self, authenticated_client, db, admin_user):
        post = Post(
            title="NL Post", slug="nl-post", body="Body", published=True, published_at=utc_now()
        )
        db.session.add(post)
        db.session.commit()

        # Mark newsletter as sent
        post.newsletter_sent_at = utc_now()
        post.newsletter_attempts = 2
        db.session.commit()

        # Reset
        resp = authenticated_client.post(
            f"/admin/newsletter-reset/{post.id}", follow_redirects=True
        )
        assert resp.status_code == 200

        db.session.expire(post)
        post = db.session.get(Post, post.id)
        assert post.newsletter_sent_at is None
        assert post.newsletter_attempts == 0


# ---------------------------------------------------------------------------
# 6. Bulk operations
# ---------------------------------------------------------------------------


class TestBulkOperations:
    """Create multiple posts -> bulk publish -> bulk delete."""

    def test_bulk_publish_then_delete(self, authenticated_client, db, admin_user):
        drafts = [
            Post(title=f"Bulk {i}", slug=f"bulk-{i}", body="Content", published=False)
            for i in range(3)
        ]
        db.session.add_all(drafts)
        db.session.commit()
        ids = [p.id for p in drafts]

        # Bulk publish
        resp = authenticated_client.post(
            "/admin/bulk",
            data={
                "action": "publish",
                "post_ids": ids,
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Published 3 post(s)" in resp.data

        for pid in ids:
            p = db.session.get(Post, pid)
            assert p.published is True
            assert p.published_at is not None

        # Bulk delete
        resp = authenticated_client.post(
            "/admin/bulk",
            data={
                "action": "delete",
                "post_ids": ids,
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Deleted 3 post(s)" in resp.data

        remaining = db.session.execute(
            select(func.count()).select_from(Post).filter(Post.id.in_(ids))
        ).scalar_one()
        assert remaining == 0


# ---------------------------------------------------------------------------
# 7. Media management
# ---------------------------------------------------------------------------


class TestMediaManagement:
    """Upload image -> view in media browser -> delete it."""

    def test_upload_browse_delete_image(self, authenticated_client, db, admin_user):
        # -- Upload image via post creation --
        from PIL import Image

        image_buffer = io.BytesIO()
        Image.new("RGB", (2, 2), (20, 40, 60)).save(image_buffer, format="PNG")
        data = {
            "title": "Image Post",
            "body": "Has an image.",
            "image": (io.BytesIO(image_buffer.getvalue()), "photo.png"),
        }
        resp = authenticated_client.post(
            "/admin/new", data=data, content_type="multipart/form-data", follow_redirects=True
        )
        assert resp.status_code == 200
        assert b"Post created" in resp.data

        post = db.session.execute(select(Post).filter_by(title="Image Post")).scalar_one()
        filename = post.image
        assert filename is not None

        # -- Browse media --
        resp = authenticated_client.get("/admin/media")
        assert resp.status_code == 200
        assert filename.encode() in resp.data

        # -- Delete via media endpoint --
        resp = authenticated_client.post(f"/admin/media/delete/{filename}", follow_redirects=True)
        assert resp.status_code == 200

        upload_dir = authenticated_client.application.config["UPLOAD_FOLDER"]
        assert not os.path.exists(os.path.join(upload_dir, filename))


# ---------------------------------------------------------------------------
# 8. User management flow
# ---------------------------------------------------------------------------


class TestUserManagement:
    """Create user -> change password -> delete user."""

    def test_create_change_password_delete_user(self, authenticated_client, db, admin_user):
        # -- Create user --
        resp = authenticated_client.post(
            "/admin/users/create",
            data={
                "username": "editor",
                "password": "Editorpass123!",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"User" in resp.data and b"created" in resp.data

        new_user = db.session.execute(select(User).filter_by(username="editor")).scalar_one()
        assert new_user.is_admin is False

        # -- Change password --
        resp = authenticated_client.post(
            f"/admin/users/password/{new_user.id}",
            data={"password": "Newpassword456!"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Password changed" in resp.data

        db.session.expire(new_user)
        new_user = db.session.get(User, new_user.id)
        assert new_user.check_password("Newpassword456!")
        assert not new_user.check_password("Editorpass123!")

        # -- Delete user --
        resp = authenticated_client.post(
            f"/admin/users/delete/{new_user.id}", follow_redirects=True
        )
        assert resp.status_code == 200
        assert b"deleted" in resp.data
        assert db.session.get(User, new_user.id) is None

    def test_cannot_delete_self(self, authenticated_client, db, admin_user):
        resp = authenticated_client.post(
            f"/admin/users/delete/{admin_user.id}", follow_redirects=True
        )
        assert resp.status_code == 200
        assert b"Cannot delete your own account" in resp.data
        assert db.session.get(User, admin_user.id) is not None

    def test_cannot_delete_last_admin(self, authenticated_client, db, admin_user):
        # Try to delete the only admin — should fail
        resp = authenticated_client.post(
            f"/admin/users/delete/{admin_user.id}", follow_redirects=True
        )
        assert resp.status_code == 200
        # Admin must still exist
        assert db.session.get(User, admin_user.id) is not None

        other_admin = User(username="otheradmin", is_admin=True)
        other_admin.set_password("pass1234")
        db.session.add(other_admin)
        db.session.commit()

        # Delete other_admin — fine, admin_user still exists
        resp = authenticated_client.post(
            f"/admin/users/delete/{other_admin.id}", follow_redirects=True
        )
        assert resp.status_code == 200
        assert db.session.get(User, other_admin.id) is None

        # Now admin_user is the only admin — cannot delete
        resp = authenticated_client.post(
            f"/admin/users/delete/{admin_user.id}", follow_redirects=True
        )
        assert db.session.get(User, admin_user.id) is not None


class TestAdminPublishWebhookEvents:
    def test_admin_create_emits_only_for_published_posts(
        self, authenticated_client, db, admin_user
    ):
        with patch("app.webhooks.create_webhook_event") as create_event:
            draft_response = authenticated_client.post(
                "/admin/new",
                data={"title": "Admin Draft", "body": "Draft body"},
                follow_redirects=True,
            )
            assert draft_response.status_code == 200
            assert b"Post created" in draft_response.data
            create_event.assert_not_called()

            published_response = authenticated_client.post(
                "/admin/new",
                data={"title": "Admin Published", "body": "Published body", "published": "on"},
                follow_redirects=True,
            )
            assert published_response.status_code == 200
            assert b"Post created" in published_response.data
            create_event.assert_called_once()
            kwargs = create_event.call_args.kwargs
            assert kwargs["event_type"] == "post.published"
            post = db.session.execute(select(Post).filter_by(title="Admin Published")).scalar_one()
            assert kwargs["payload"] == {
                "post_id": post.id,
                "title": post.title,
                "slug": post.slug,
            }
            assert kwargs["target_id"] == post.id
            assert kwargs["target_type"] == "post"

    def test_admin_edit_emits_only_on_publish_state_transitions(
        self, authenticated_client, db, admin_user
    ):
        post = Post(
            title="Admin State",
            slug="admin-state",
            body="Body",
            published=False,
        )
        db.session.add(post)
        db.session.commit()
        post_id = post.id

        with patch("app.webhooks.create_webhook_event") as create_event:
            publish_response = authenticated_client.post(
                f"/admin/edit/{post_id}",
                data={"title": "Admin State", "body": "Body", "published": "on"},
                follow_redirects=True,
            )
            assert publish_response.status_code == 200
            assert b"Post updated" in publish_response.data
            create_event.assert_called_once()
            assert create_event.call_args.kwargs["event_type"] == "post.published"
            assert create_event.call_args.kwargs["payload"]["post_id"] == post_id

            create_event.reset_mock()
            no_change_response = authenticated_client.post(
                f"/admin/edit/{post_id}",
                data={"title": "Admin State", "body": "Changed body", "published": "on"},
                follow_redirects=True,
            )
            assert no_change_response.status_code == 200
            assert b"Post updated" in no_change_response.data
            create_event.assert_not_called()

            unpublish_response = authenticated_client.post(
                f"/admin/edit/{post_id}",
                data={"title": "Admin State", "body": "Changed body"},
                follow_redirects=True,
            )
            assert unpublish_response.status_code == 200
            assert b"Post updated" in unpublish_response.data
            create_event.assert_called_once()
            assert create_event.call_args.kwargs["event_type"] == "post.unpublished"
            assert create_event.call_args.kwargs["payload"]["post_id"] == post_id

            create_event.reset_mock()
            still_draft_response = authenticated_client.post(
                f"/admin/edit/{post_id}",
                data={"title": "Admin State", "body": "Changed again"},
                follow_redirects=True,
            )
            assert still_draft_response.status_code == 200
            assert b"Post updated" in still_draft_response.data
            create_event.assert_not_called()

    def test_admin_bulk_publish_and_unpublish_emit_only_transitions(
        self, authenticated_client, db, admin_user
    ):
        draft = Post(title="Bulk Draft", slug="bulk-draft", body="Body", published=False)
        live = Post(
            title="Bulk Live",
            slug="bulk-live",
            body="Body",
            published=True,
            published_at=utc_now(),
        )
        db.session.add_all([draft, live])
        db.session.commit()
        draft_id = draft.id
        live_id = live.id

        with patch("app.webhooks.create_webhook_event") as create_event:
            publish_response = authenticated_client.post(
                "/admin/bulk",
                data={"action": "publish", "post_ids": [str(draft_id), str(live_id)]},
                follow_redirects=True,
            )
            assert publish_response.status_code == 200
            assert b"Published 2 post(s)" in publish_response.data
            create_event.assert_called_once()
            assert create_event.call_args.kwargs["event_type"] == "post.published"
            assert create_event.call_args.kwargs["target_id"] == draft_id

            create_event.reset_mock()
            repeat_publish = authenticated_client.post(
                "/admin/bulk",
                data={"action": "publish", "post_ids": [str(draft_id), str(live_id)]},
                follow_redirects=True,
            )
            assert repeat_publish.status_code == 200
            create_event.assert_not_called()

            create_event.reset_mock()
            unpublish_response = authenticated_client.post(
                "/admin/bulk",
                data={"action": "unpublish", "post_ids": [str(draft_id), str(live_id)]},
                follow_redirects=True,
            )
            assert unpublish_response.status_code == 200
            assert b"Unpublished 2 post(s)" in unpublish_response.data
            calls = create_event.call_args_list
            assert len(calls) == 2
            assert {call.kwargs["event_type"] for call in calls} == {"post.unpublished"}
            assert {call.kwargs["target_id"] for call in calls} == {draft_id, live_id}

            create_event.reset_mock()
            repeat_unpublish = authenticated_client.post(
                "/admin/bulk",
                data={"action": "unpublish", "post_ids": [str(draft_id), str(live_id)]},
                follow_redirects=True,
            )
            assert repeat_unpublish.status_code == 200
            create_event.assert_not_called()


class TestAdminPostDeliveryCleanup:
    def test_admin_delete_post_removes_delivery_rows(self, authenticated_client, db, admin_user):
        deleted_post = Post(title="Cleanup Delete", slug="cleanup-delete", body="Body")
        kept_post = Post(title="Cleanup Keep", slug="cleanup-keep", body="Body")
        subscriber = Subscriber(email="cleanup@example.com", confirmed=True)
        db.session.add_all([deleted_post, kept_post, subscriber])
        db.session.commit()
        deleted_id = deleted_post.id
        kept_id = kept_post.id
        subscriber_id = subscriber.id
        db.session.add_all(
            [
                NewsletterDelivery(post_id=deleted_id, subscriber_id=subscriber_id),
                NewsletterDelivery(post_id=kept_id, subscriber_id=subscriber_id),
            ]
        )
        db.session.commit()

        response = authenticated_client.post(f"/admin/delete/{deleted_id}", follow_redirects=True)

        assert response.status_code == 200
        assert b"Post deleted" in response.data
        db.session.expire_all()
        remaining = db.session.execute(select(NewsletterDelivery)).scalars().all()
        assert [(row.post_id, row.subscriber_id) for row in remaining] == [(kept_id, subscriber_id)]

    def test_admin_bulk_delete_posts_removes_delivery_rows(
        self, authenticated_client, db, admin_user
    ):
        deleted_posts = [
            Post(title=f"Bulk Cleanup {i}", slug=f"bulk-cleanup-{i}", body="Body") for i in range(2)
        ]
        kept_post = Post(title="Bulk Cleanup Keep", slug="bulk-cleanup-keep", body="Body")
        subscriber = Subscriber(email="bulk-cleanup@example.com", confirmed=True)
        db.session.add_all([*deleted_posts, kept_post, subscriber])
        db.session.commit()
        deleted_ids = [post.id for post in deleted_posts]
        kept_id = kept_post.id
        subscriber_id = subscriber.id
        for post_id in [*deleted_ids, kept_id]:
            db.session.add(NewsletterDelivery(post_id=post_id, subscriber_id=subscriber_id))
        db.session.commit()

        response = authenticated_client.post(
            "/admin/bulk",
            data={"action": "delete", "post_ids": [str(value) for value in deleted_ids]},
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert b"Deleted 2 post(s)" in response.data
        db.session.expire_all()
        remaining = db.session.execute(select(NewsletterDelivery)).scalars().all()
        assert [(row.post_id, row.subscriber_id) for row in remaining] == [(kept_id, subscriber_id)]
