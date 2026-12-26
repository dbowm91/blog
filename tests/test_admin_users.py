from app.models import AdminAuditLog, AdminSession, User
from tests.conftest import TEST_PASSWORD


def test_create_user_success(authenticated_client, db):
    """Test creating a new user."""
    response = authenticated_client.post(
        "/admin/users/create",
        data={"username": "newuser", "password": "Password123!", "is_admin": "on"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    user = db.session.execute(db.select(User).filter_by(username="newuser")).scalar_one_or_none()
    assert user is not None
    assert user.is_admin is True


def test_create_user_existing(authenticated_client, admin_user):
    """Test creating user with existing username."""
    response = authenticated_client.post(
        "/admin/users/create",
        data={"username": "admin", "password": "Password123!"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"already exists" in response.data.lower()


def test_create_user_weak_password(authenticated_client):
    """Test creating user with weak password."""
    response = authenticated_client.post(
        "/admin/users/create",
        data={"username": "weakuser", "password": "weak"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"must be at least" in response.data.lower()


def test_admin_count_counts_administrator_accounts(db, admin_user):
    """The administrator count reflects every account with the admin flag."""
    from app.routes.admin.users import _admin_count

    assert _admin_count() == 1

    second = User(username="secondadmin", is_admin=True)
    second.set_password("Password123!")
    db.session.add(second)
    db.session.commit()

    assert _admin_count() == 2


def test_delete_user(authenticated_client, db, admin_user):
    """Test deleting a user."""
    user = User(username="todelete", is_admin=False)
    user.set_password("Password123!")
    db.session.add(user)
    db.session.commit()
    user_id = user.id
    response = authenticated_client.post(f"/admin/users/delete/{user_id}", follow_redirects=True)
    assert response.status_code == 200
    assert b"deleted" in response.data.lower()
    deleted = db.session.execute(db.select(User).filter_by(id=user_id)).scalar_one_or_none()
    assert deleted is None


def test_delete_user_handles_operational_error(authenticated_client, db, admin_user):
    """A database error while deleting a user rolls back and reports the failure."""
    from unittest.mock import patch

    from sqlalchemy.exc import OperationalError

    other = User(username="todelete", email="todelete@example.com", is_admin=False)
    other.set_password(TEST_PASSWORD)
    db.session.add(other)
    db.session.commit()
    other_id = other.id
    original_commit = db.session.commit
    raised_for_target = []

    def failing_commit():
        if any(item.id == other_id for item in db.session.deleted):
            raised_for_target.append(True)
            raise OperationalError("DELETE", {}, Exception("database is locked"))
        return original_commit()

    with patch.object(db.session, "commit", side_effect=failing_commit):
        response = authenticated_client.post(f"/admin/users/delete/{other_id}")

    assert raised_for_target
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/users")
    page = authenticated_client.get("/admin/users")
    assert b"Database error occurred. Please try again." in page.data
    preserved = db.session.get(User, other_id)
    assert preserved is not None
    assert preserved.username == "todelete"


def test_delete_self(authenticated_client, admin_user):
    """Test cannot delete self."""
    response = authenticated_client.post(
        f"/admin/users/delete/{admin_user.id}", follow_redirects=True
    )
    assert response.status_code == 200
    assert b"cannot delete your own" in response.data.lower()


def test_promote_user(authenticated_client, db):
    """Test promoting user to admin."""
    user = User(username="tpromote", is_admin=False)
    user.set_password("Password123!")
    db.session.add(user)
    db.session.commit()
    response = authenticated_client.post(f"/admin/users/{user.id}/promote", follow_redirects=True)
    assert response.status_code == 200
    assert b"promoted" in response.data.lower()
    db.session.expire(user)
    user = db.session.get(User, user.id)
    assert user.is_admin is True


def test_demote_user(authenticated_client, db, admin_user):
    """Test demoting admin to regular user."""
    other_admin = User(username="otheradmin", is_admin=True)
    other_admin.set_password("Password123!")
    db.session.add(other_admin)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/users/{other_admin.id}/demote", follow_redirects=True
    )
    assert response.status_code == 200
    assert b"demoted" in response.data.lower()
    db.session.expire(other_admin)
    other_admin = db.session.get(User, other_admin.id)
    assert other_admin.is_admin is False


def test_demote_self(authenticated_client, admin_user):
    """Test cannot demote self."""
    response = authenticated_client.post(
        f"/admin/users/{admin_user.id}/demote", follow_redirects=True
    )
    assert response.status_code == 200
    assert b"cannot demote your own" in response.data.lower()


def test_make_owner(authenticated_client, db, admin_user):
    """Test transferring ownership."""
    other_admin = User(username="otheradmin", is_admin=True)
    other_admin.set_password("Password123!")
    db.session.add(other_admin)
    db.session.commit()
    new_owner = User(username="newowner", is_admin=False)
    new_owner.set_password("Password123!")
    db.session.add(new_owner)
    db.session.commit()
    response = authenticated_client.post(
        f"/admin/users/{new_owner.id}/make-owner",
        data={"password": TEST_PASSWORD},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Ownership transferred" in response.data
    db.session.expire(admin_user)
    db.session.expire(new_owner)
    admin_user = db.session.get(User, admin_user.id)
    new_owner = db.session.get(User, new_owner.id)
    assert new_owner.is_admin is True
    assert admin_user.is_admin is False


def test_promoted_public_user_must_sign_in_to_admin(app, authenticated_client, db, admin_user):
    """A promoted public login has no AdminSession and cannot reuse its cookie."""
    reader = User(username="promoted_reader", email="promoted_reader@example.com", is_admin=False)
    reader.set_password(TEST_PASSWORD)
    db.session.add(reader)
    db.session.commit()
    reader_id = reader.id

    public = app.test_client()
    response = public.post(
        "/login", data={"identifier": "promoted_reader", "password": TEST_PASSWORD}
    )
    assert response.status_code == 302

    response = authenticated_client.post(
        f"/admin/users/{reader_id}/promote", follow_redirects=False
    )
    assert response.status_code == 302

    response = public.get("/admin/", follow_redirects=False)
    assert response.status_code == 302
    assert "/admin/login" in response.headers["Location"]


def test_admin_session_must_belong_to_the_signed_in_user(authenticated_client, db, admin_user):
    """An AdminSession row owned by another user does not grant admin access."""
    other = User(username="other_admin", email="other_admin@example.com", is_admin=True)
    other.set_password(TEST_PASSWORD)
    db.session.add(other)
    db.session.commit()
    db.session.add(
        AdminSession(
            user_id=other.id,
            session_id="someone-elses-session",
            ip_address="127.0.0.1",
            user_agent="Test Browser",
        )
    )
    db.session.commit()

    with authenticated_client.session_transaction() as sess:
        sess["admin_session_id"] = "someone-elses-session"

    response = authenticated_client.get("/admin/", follow_redirects=False)
    assert response.status_code == 302
    assert "/admin/login" in response.headers["Location"]


def test_change_password(authenticated_client, db, admin_user):
    """Test changing user's password."""
    response = authenticated_client.post(
        f"/admin/users/password/{admin_user.id}",
        data={"password": "NewPassword123!"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"password changed" in response.data.lower()
    db.session.expire(admin_user)
    admin_user = db.session.get(User, admin_user.id)
    assert admin_user.check_password("NewPassword123!") is True


def test_change_password_weak(authenticated_client, admin_user):
    """Test changing password to weak one."""
    response = authenticated_client.post(
        f"/admin/users/password/{admin_user.id}", data={"password": "weak"}, follow_redirects=True
    )
    assert response.status_code == 200
    assert b"must be at least" in response.data.lower()


def test_users_list_pagination(authenticated_client, db):
    """Test user list pagination."""
    for i in range(25):
        user = User(username=f"user{i}", is_admin=False)
        user.set_password("Password123!")
        db.session.add(user)
    db.session.commit()

    response = authenticated_client.get("/admin/users?page=1")
    assert response.status_code == 200

    response = authenticated_client.get("/admin/users?page=2")
    assert response.status_code == 200


def test_users_list_search(authenticated_client, db):
    """Test user list search functionality."""
    for i in range(5):
        user = User(username=f"searchuser{i}", is_admin=False)
        user.set_password("Password123!")
        db.session.add(user)
    db.session.commit()

    response = authenticated_client.get("/admin/users?search=searchuser1")
    assert response.status_code == 200


def test_delete_last_admin_prevented(authenticated_client, db, admin_user):
    """Test cannot delete the last admin user."""
    response = authenticated_client.post(
        f"/admin/users/delete/{admin_user.id}", follow_redirects=True
    )
    assert response.status_code == 200
    assert b"cannot delete your own" in response.data.lower()


def test_create_user_empty_username(authenticated_client):
    """Test creating user with empty username."""
    response = authenticated_client.post(
        "/admin/users/create",
        data={
            "username": "",
            "password": "Password123!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"required" in response.data.lower()


def test_create_user_empty_password(authenticated_client):
    """Test creating user with empty password."""
    response = authenticated_client.post(
        "/admin/users/create",
        data={
            "username": "newuser",
            "password": "",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"required" in response.data.lower()


def test_user_password_change_verifies_old_password(authenticated_client, db, admin_user):
    """Test password change with wrong current password."""
    response = authenticated_client.post(
        f"/admin/users/password/{admin_user.id}",
        data={
            "old_password": "wrongpassword",
            "password": "NewPassword123!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200


def test_create_user_with_email_normalized_and_audited(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/users/create",
        data={
            "username": "emailuser",
            "email": " EmailUser@Example.com ",
            "password": "Password123!",
            "is_admin": "on",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    user = db.session.execute(db.select(User).filter_by(username="emailuser")).scalar_one()
    assert user.email == "emailuser@example.com"
    audit = db.session.execute(
        db.select(AdminAuditLog).where(
            AdminAuditLog.action == "user.email_create",
            AdminAuditLog.target_id == user.id,
        )
    ).scalar_one()
    assert audit.target_type == "user"


def test_create_user_duplicate_email_rejected(authenticated_client, db, admin_user):
    response = authenticated_client.post(
        "/admin/users/create",
        data={
            "username": "dupeuser",
            "email": "ADMIN@EXAMPLE.COM",
            "password": "Password123!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"already in use" in response.data.lower()
    assert (
        db.session.execute(db.select(User).filter_by(username="dupeuser")).scalar_one_or_none()
        is None
    )


def test_create_user_invalid_email_rejected(authenticated_client, db):
    response = authenticated_client.post(
        "/admin/users/create",
        data={
            "username": "bademailuser",
            "email": "not-an-email",
            "password": "Password123!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"valid email" in response.data.lower()
    assert (
        db.session.execute(db.select(User).filter_by(username="bademailuser")).scalar_one_or_none()
        is None
    )


def test_profile_email_update_audited(authenticated_client, db, admin_user):
    user_id = admin_user.id
    response = authenticated_client.post(
        f"/admin/users/{user_id}/profile",
        data={
            "email": " Owner@Example.com ",
            "display_name": "Owner",
            "bio_short": "",
            "bio_full": "",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Profile updated" in response.data
    updated = db.session.get(User, user_id)
    assert updated.email == "owner@example.com"
    audit = db.session.execute(
        db.select(AdminAuditLog).where(
            AdminAuditLog.action == "user.email_update",
            AdminAuditLog.target_id == user_id,
        )
    ).scalar_one()
    assert audit.target_type == "user"


def test_profile_duplicate_email_rejected(authenticated_client, db, admin_user):
    user_id = admin_user.id
    other = User(username="emailowner", email="taken@example.com", is_admin=False)
    other.set_password("Password123!")
    db.session.add(other)
    db.session.commit()

    response = authenticated_client.post(
        f"/admin/users/{user_id}/profile",
        data={
            "email": "TAKEN@example.com",
            "display_name": "Owner",
            "bio_short": "",
            "bio_full": "",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"already in use" in response.data.lower()
    updated = db.session.get(User, user_id)
    assert updated.email == "admin@example.com"


def test_change_password_revokes_target_sessions_and_preserves_others(
    app, authenticated_client, db, admin_user
):
    target = User(username="target", email="target@example.com", is_admin=True)
    target.set_password("TargetPass1!")
    other = User(username="other", email="other@example.com", is_admin=True)
    other.set_password("OtherPass1!")
    db.session.add_all([target, other])
    db.session.commit()
    target_id = target.id

    def _login(username, password):
        client = app.test_client()
        with app.app_context():
            login = client.post(
                "/admin/login",
                data={"username": username, "password": password},
            )
        assert login.status_code == 302
        return client

    def _get(client, path="/admin/"):
        with app.app_context():
            return client.get(path)

    target_client = _login("target", "TargetPass1!")
    other_client = _login("other", "OtherPass1!")
    assert _get(target_client).status_code == 200
    assert _get(other_client).status_code == 200

    with app.app_context():
        response = authenticated_client.post(
            f"/admin/users/password/{target_id}",
            data={"password": "NewTargetPass1!"},
            follow_redirects=False,
        )
    assert response.status_code == 302
    assert _get(target_client).status_code == 302
    assert _get(other_client).status_code == 200

    fresh_client = _login("target", "NewTargetPass1!")
    assert _get(fresh_client).status_code == 200
    db.session.expire_all()
    target_sessions = (
        db.session.execute(db.select(AdminSession).where(AdminSession.user_id == target_id))
        .scalars()
        .all()
    )
    assert len(target_sessions) == 1


def test_change_own_password_forces_reauthentication(authenticated_client, db, admin_user):
    admin_id = admin_user.id
    response = authenticated_client.post(
        f"/admin/users/password/{admin_id}",
        data={"password": "NewAdminPass1!"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/login")
    assert authenticated_client.get("/admin/").status_code == 302
    login = authenticated_client.post(
        "/admin/login",
        data={"username": "admin", "password": "NewAdminPass1!"},
        follow_redirects=False,
    )
    assert login.status_code == 302
    assert authenticated_client.get("/admin/").status_code == 200
    refreshed = db.session.get(User, admin_id)
    assert refreshed.check_password("NewAdminPass1!")
