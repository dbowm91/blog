from sqlalchemy import insert

from app.models import Comment, Post, SiteSettings
from app.utils import utc_now


def test_add_comment_success(client, db, sample_post):
    """Test submitting a comment successfully."""
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "Great post!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Comment submitted" in response.data
    # Check comment was created (unapproved)
    comment = db.session.execute(
        db.select(Comment).filter_by(post_id=sample_post.id)
    ).scalar_one_or_none()
    assert comment is not None
    assert comment.author_name == "Test Author"
    assert comment.approved is False


def test_add_comment_missing_fields(client, db, sample_post):
    """Test submitting comment with missing fields."""
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={"author_name": "", "author_email": "test@example.com", "content": "Great post!"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"All fields are required" in response.data


def test_add_comment_invalid_post(client):
    """Test submitting comment to non-existent post."""
    response = client.post(
        "/post/nonexistent/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "Great post!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 404


def test_add_comment_honeypot(client, db, sample_post):
    """Honeypot submissions should be silently rejected without error."""
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Spam Bot",
            "author_email": "spam@example.com",
            "content": "Buy now! Click here! http://spam.com",
            "website_url": "http://spammersite.com",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Comment submitted" in response.data
    comment = db.session.execute(
        db.select(Comment).filter_by(post_id=sample_post.id)
    ).scalar_one_or_none()
    assert comment is None


def test_add_comment_too_short(client, db, sample_post):
    """Comments below minimum length should be rejected."""
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={"author_name": "Test Author", "author_email": "test@example.com", "content": "AB"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"at least" in response.data


def test_add_comment_too_long(client, db, sample_post):
    """Comments above maximum length should be rejected."""
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "A" * 10000,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"no more than" in response.data


def test_add_comment_rejects_a_name_over_100_characters(client, db, sample_post):
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "N" * 101,
            "author_email": "reader@example.com",
            "content": "A perfectly ordinary comment.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Name must be 100 characters or fewer." in response.data
    comment = db.session.execute(
        db.select(Comment).filter_by(post_id=sample_post.id)
    ).scalar_one_or_none()
    assert comment is None


def test_add_comment_accepts_a_name_of_100_characters(client, db, sample_post):
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "N" * 100,
            "author_email": "reader@example.com",
            "content": "A perfectly ordinary comment.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Comment submitted" in response.data
    comment = db.session.execute(
        db.select(Comment).filter_by(post_id=sample_post.id)
    ).scalar_one_or_none()
    assert comment is not None
    assert comment.author_name == "N" * 100


def _comment(
    db, post, content="A comment from a reader", approved=True, parent_id=None, name="Reader"
):
    comment = Comment(
        post_id=post.id,
        parent_id=parent_id,
        author_name=name,
        author_email="reader@example.com",
        content=content,
        approved=approved,
    )
    db.session.add(comment)
    db.session.commit()
    return comment


def _second_post(db):
    post = Post(title="Another post", slug="another-post", body="Body text.", published=True)
    db.session.add(post)
    db.session.commit()
    return post


def test_a_reply_is_stored_under_the_comment_it_answers(client, db, sample_post):
    parent = _comment(db, sample_post)
    client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "replier@example.com",
            "content": "Answering you.",
            "parent_id": str(parent.id),
        },
        follow_redirects=True,
    )
    reply = db.session.execute(
        db.select(Comment).where(Comment.id != parent.id)
    ).scalar_one()
    assert reply.parent_id == parent.id


def test_a_reply_returns_the_reader_to_the_thread_they_answered(client, db, sample_post):
    parent = _comment(db, sample_post)
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "replier@example.com",
            "content": "Answering you.",
            "parent_id": str(parent.id),
        },
    )
    assert response.headers["Location"].endswith(f"#comment-{parent.id}")


def test_a_top_level_comment_returns_to_the_post(client, db, sample_post):
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Reader",
            "author_email": "reader@example.com",
            "content": "A fresh thread.",
        },
    )
    assert "#comment-" not in response.headers["Location"]


def test_a_reply_to_another_posts_comment_starts_its_own_thread(client, db, sample_post):
    foreign = _comment(db, _second_post(db))
    client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "replier@example.com",
            "content": "Answering you.",
            "parent_id": str(foreign.id),
        },
        follow_redirects=True,
    )
    reply = db.session.execute(
        db.select(Comment).where(Comment.post_id == sample_post.id)
    ).scalar_one()
    assert reply.parent_id is None


def test_a_reply_to_a_pending_comment_starts_its_own_thread(client, db, sample_post):
    hidden = _comment(db, sample_post, approved=False)
    client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "replier@example.com",
            "content": "Answering you.",
            "parent_id": str(hidden.id),
        },
        follow_redirects=True,
    )
    reply = db.session.execute(
        db.select(Comment).where(Comment.id != hidden.id)
    ).scalar_one()
    assert reply.parent_id is None


def test_a_reply_beyond_the_depth_limit_moves_up_the_thread(client, db, sample_post):
    root = _comment(db, sample_post, content="Root")
    child = _comment(db, sample_post, content="Child", parent_id=root.id)
    grandchild = _comment(db, sample_post, content="Grandchild", parent_id=child.id)
    client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "replier@example.com",
            "content": "Too deep to nest here.",
            "parent_id": str(grandchild.id),
        },
        follow_redirects=True,
    )
    reply = db.session.execute(
        db.select(Comment).where(Comment.content == "Too deep to nest here.")
    ).scalar_one()
    assert reply.parent_id == child.id


def test_a_reply_stops_at_the_top_when_an_ancestor_is_pending(client, db, sample_post):
    root = _comment(db, sample_post, content="Root")
    hidden = _comment(db, sample_post, content="Held back", approved=False, parent_id=root.id)
    leaf = _comment(db, sample_post, content="Leaf", parent_id=hidden.id)
    client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "replier@example.com",
            "content": "Answering the leaf.",
            "parent_id": str(leaf.id),
        },
        follow_redirects=True,
    )
    reply = db.session.execute(
        db.select(Comment).where(Comment.content == "Answering the leaf.")
    ).scalar_one()
    assert reply.parent_id is None


def test_the_post_page_offers_a_reply_link(client, db, sample_post):
    parent = _comment(db, sample_post, name="Mira")
    response = client.get(f"/post/{sample_post.slug}")
    html = response.data.decode()
    assert f"?reply_to={parent.id}" in html
    assert 'aria-label="Reply to Mira"' in html


def test_the_reply_form_is_rendered_where_the_reader_asked(client, db, sample_post):
    parent = _comment(db, sample_post, name="Mira")
    response = client.get(f"/post/{sample_post.slug}?reply_to={parent.id}")
    html = response.data.decode()
    assert "Replying to <strong>Mira</strong>" in html
    assert f'name="parent_id" value="{parent.id}"' in html
    assert 'id="reply-author_name"' in html
    assert 'id="author_name"' in html


def test_the_two_forms_do_not_share_field_ids(client, db, sample_post):
    parent = _comment(db, sample_post)
    html = client.get(f"/post/{sample_post.slug}?reply_to={parent.id}").data.decode()
    assert html.count('id="author_name"') == 1
    assert html.count('id="author_email"') == 1
    assert html.count('id="content"') == 1
    assert html.count('id="reply-content"') == 1


def test_a_pending_comment_is_not_a_reply_target(client, db, sample_post):
    hidden = _comment(db, sample_post, content="Pending words", approved=False)
    html = client.get(f"/post/{sample_post.slug}?reply_to={hidden.id}").data.decode()
    assert "Replying to" not in html
    assert "Pending words" not in html


def test_a_reply_target_from_another_post_is_ignored(client, db, sample_post):
    foreign = _comment(db, _second_post(db), name="Stranger")
    html = client.get(f"/post/{sample_post.slug}?reply_to={foreign.id}").data.decode()
    assert "Replying to" not in html
    assert "Stranger" not in html


def test_an_unknown_reply_target_is_ignored(client, sample_post):
    response = client.get(f"/post/{sample_post.slug}?reply_to=9999")
    assert response.status_code == 200
    assert "Replying to" not in response.data.decode()


def test_the_deepest_comment_has_no_reply_link(client, db, sample_post):
    root = _comment(db, sample_post, content="Root")
    child = _comment(db, sample_post, content="Child", parent_id=root.id)
    grandchild = _comment(db, sample_post, content="Grandchild", parent_id=child.id)
    html = client.get(f"/post/{sample_post.slug}").data.decode()
    assert f"?reply_to={child.id}" in html
    assert f"?reply_to={grandchild.id}" not in html


def test_comments_closed_offer_no_reply_links(client, db, sample_post):
    settings = SiteSettings.get_instance()
    settings.comments_enabled = False
    db.session.commit()
    _comment(db, sample_post)
    html = client.get(f"/post/{sample_post.slug}").data.decode()
    assert "?reply_to=" not in html


def test_a_rejected_reply_returns_to_its_reply_form(client, db, sample_post):
    parent = _comment(db, sample_post)
    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Replier",
            "author_email": "not-an-email",
            "content": "This reply has a typo in the address.",
            "parent_id": str(parent.id),
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"?reply_to={parent.id}#comment-{parent.id}"
    )
    stored = db.session.execute(
        db.select(Comment).where(Comment.id != parent.id)
    ).scalar_one_or_none()
    assert stored is None


def test_a_thread_deeper_than_the_cap_renders_only_three_levels(client, db, sample_post):
    rows = []
    parent_id = None
    for index in range(1100):
        comment_id = 900000 + index
        rows.append(
            {
                "id": comment_id,
                "post_id": sample_post.id,
                "parent_id": parent_id,
                "author_name": "Deep Thread",
                "author_email": "deep@example.com",
                "content": f"depth {index}",
                "approved": True,
                "is_spam": False,
                "created_at": utc_now(),
            }
        )
        parent_id = comment_id
    db.session.execute(insert(Comment), rows)
    db.session.commit()

    response = client.get(f"/post/{sample_post.slug}")
    assert response.status_code == 200
    html = response.data.decode()
    assert html.count('id="comment-') == 3
    assert "depth 2" in html
    assert "depth 3" not in html

