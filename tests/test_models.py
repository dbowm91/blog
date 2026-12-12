from app.models import User, Post, Tag, Subscriber, Comment
from app.utils import generate_slug


def test_user_password_hashing(db):
    """Test user password hashing."""
    user = User(username="testuser")
    user.set_password("mypassword")
    assert user.password_hash != "mypassword"
    assert user.check_password("mypassword")
    assert not user.check_password("wrongpassword")


def test_post_slug_generation(db):
    """Test post slug generation."""
    slug = Post.generate_slug("Hello World!")
    assert slug == "hello-world"


def test_post_slug_special_chars(db):
    """Test slug generation with special characters."""
    slug = Post.generate_slug("Python 3.10: What's New?")
    assert slug == "python-310-whats-new"


def test_generate_slug_util():
    """Test utility slug generation."""
    assert generate_slug("Hello World") == "hello-world"
    assert generate_slug("  Spaces  ") == "spaces"
    assert generate_slug("Multiple   Spaces") == "multiple-spaces"


def test_comment_depth_follows_the_parent_chain(db):
    """Test that a comment's depth counts the comments above it."""
    post = Post(title="Threaded", slug="threaded", body="Body text", published=True)
    db.session.add(post)
    db.session.commit()
    root = Comment(
        post_id=post.id,
        author_name="Root",
        author_email="root@example.com",
        content="Root",
    )
    db.session.add(root)
    db.session.commit()
    child = Comment(
        post_id=post.id,
        parent_id=root.id,
        author_name="Child",
        author_email="child@example.com",
        content="Child",
    )
    db.session.add(child)
    db.session.commit()
    assert root.depth == 0
    assert child.depth == 1


def test_comment_depth_terminates_on_a_cycle(db):
    """Test that a hand-edited loop in the parent chain still reports a depth."""
    post = Post(title="Loop", slug="loop", body="Body text", published=True)
    db.session.add(post)
    db.session.commit()
    root = Comment(
        post_id=post.id,
        author_name="Root",
        author_email="root@example.com",
        content="Root",
    )
    child = Comment(
        post_id=post.id,
        author_name="Child",
        author_email="child@example.com",
        content="Child",
    )
    db.session.add_all([root, child])
    db.session.commit()
    root.parent_id = child.id
    child.parent_id = root.id
    db.session.commit()
    assert root.depth == 1
    assert child.depth == 1


def test_tag_creation(db):
    """Test tag creation."""
    tag = Tag(name="JavaScript", slug="javascript")
    db.session.add(tag)
    db.session.commit()
    assert tag.id is not None
    assert tag.name == "JavaScript"
    assert tag.slug == "javascript"


def test_post_with_tags(db):
    """Test post with tags relationship."""
    tag1 = Tag(name="Python", slug="python")
    tag2 = Tag(name="Flask", slug="flask")
    db.session.add_all([tag1, tag2])

    post = Post(
        title="Test Post",
        slug="test-post",
        body="Content here",
        published=True,
    )
    post.tags.extend([tag1, tag2])
    db.session.add(post)
    db.session.commit()

    assert len(post.tags) == 2
    assert tag1 in post.tags
    assert tag2 in post.tags


def test_subscriber_creation(db):
    """Test subscriber creation with token."""
    sub = Subscriber(email="test@example.com")
    db.session.add(sub)
    db.session.commit()

    assert sub.id is not None
    assert sub.email == "test@example.com"
    assert sub.token is not None
    assert len(sub.token) == 32  # UUID hex length
    assert sub.confirmed is False


def test_subscriber_confirmation(db):
    """Test subscriber confirmation."""
    sub = Subscriber(email="test@example.com")
    db.session.add(sub)
    db.session.commit()

    sub.confirmed = True
    db.session.commit()

    assert sub.confirmed is True


def test_post_short_code(db, admin_user):
    """Test post short_code generation and decoding."""
    from app.base62 import decode

    post = Post(
        title="Test Post",
        slug="test-post",
        body="Content here",
        published=True,
    )
    db.session.add(post)
    db.session.commit()

    short_code = post.short_code()
    assert isinstance(short_code, str)
    assert len(short_code) > 0

    decoded_id = decode(short_code)
    assert decoded_id == post.id
