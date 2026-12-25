"""Tests for 2FA/TOTP functionality."""

from unittest.mock import patch
from app.models import User
from tests.conftest import TEST_PASSWORD


class Test2FASetup:
    """Tests for 2FA setup route."""

    def test_setup_2fa_page(self, authenticated_client):
        """Test 2FA setup page renders."""
        response = authenticated_client.get("/admin/2fa/setup")
        assert response.status_code == 200

    def test_setup_2fa_generate_secret(self, authenticated_client, admin_user):
        """Test 2FA setup generates a secret and QR code after POST."""
        with patch("pyotp.random_base32", return_value="TESTSECRET123456"):
            response = authenticated_client.post("/admin/2fa/setup")
            assert response.status_code == 302

        from app.extensions import db

        db.session.refresh(admin_user)
        assert admin_user.totp_secret == "TESTSECRET123456"

        response = authenticated_client.get("/admin/2fa/setup")
        assert response.status_code == 200
        html = response.data.decode("utf-8")
        assert "data:image/png;base64," in html
        assert "TESTSECRET123456" in html


class Test2FAVerify:
    """Tests for 2FA verification route."""

    def test_verify_2fa_page_redirects_to_setup(self, authenticated_client):
        """Test 2FA verify page redirects to setup when no secret exists."""
        response = authenticated_client.get("/admin/2fa/verify")
        assert response.status_code == 302
        assert "/admin/2fa/setup" in response.location

    def test_verify_2fa_page_renders_with_secret(self, authenticated_client, admin_user):
        """Test 2FA verify page renders when secret is set."""
        admin_user.set_totp_secret("TESTSECRET123456")
        from app.extensions import db

        db.session.commit()

        response = authenticated_client.get("/admin/2fa/verify")
        assert response.status_code == 200


class Test2FALogin:
    """Tests for login with 2FA."""

    def test_login_2fa_page(self, client, admin_user):
        """Test login 2FA page renders after initial credentials."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        from app.extensions import db

        db.session.commit()

        with patch.object(User, "check_password", return_value=True):
            response = client.post(
                "/admin/login",
                data={
                    "username": "admin",
                    "password": TEST_PASSWORD,
                },
                follow_redirects=False,
            )
            assert response.status_code == 302
            assert "/admin/login-2fa" in response.location

    def test_login_requires_2fa_when_secret_is_missing(self, client, admin_user):
        """An enabled 2FA account must not fall back to password-only login."""
        admin_user.totp_enabled = True
        admin_user.totp_secret_encrypted = None
        from app.extensions import db

        db.session.commit()

        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": TEST_PASSWORD},
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/admin/login")
        with client.session_transaction() as sess:
            assert "_user_id" not in sess
            assert "pending_2fa_user_id" not in sess

        page = client.post(
            "/admin/login",
            data={"username": "admin", "password": TEST_PASSWORD},
            follow_redirects=True,
        )
        assert b"Two-factor authentication is not set up" in page.data

    def test_login_with_totp(self, client, admin_user):
        """Test login with valid TOTP token."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        from app.extensions import db

        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=True):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={
                        "username": "admin",
                        "password": TEST_PASSWORD,
                    },
                )
                response = client.post(
                    "/admin/login-2fa",
                    data={
                        "token": "123456",
                    },
                    follow_redirects=True,
                )
                assert response.status_code == 200

    def test_login_with_backup_code(self, client, admin_user):
        """Test login with valid backup code."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.backup_codes_hashed = [
            "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
        ]  # SHA256 of '12345678'
        from app.extensions import db

        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=False):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={
                        "username": "admin",
                        "password": TEST_PASSWORD,
                    },
                )
                response = client.post(
                    "/admin/login-2fa",
                    data={
                        "token": "12345678",
                    },
                    follow_redirects=True,
                )
                assert response.status_code == 200
                assert b"Invalid" not in response.data
                with client.session_transaction() as sess:
                    assert sess.get("_user_id") == str(admin_user.id)

    def test_login_with_invalid_totp(self, client, admin_user):
        """Test login fails with invalid TOTP token."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        from app.extensions import db

        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=False):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={
                        "username": "admin",
                        "password": TEST_PASSWORD,
                    },
                )
                response = client.post(
                    "/admin/login-2fa",
                    data={
                        "token": "000000",
                    },
                    follow_redirects=True,
                )
                assert b"Invalid code" in response.data


class Test2FABackupCodes:
    """Tests for backup codes display."""

    def test_backup_codes_page_redirects_without_codes(self, authenticated_client):
        """Test backup codes page redirects when no codes in session."""
        response = authenticated_client.get("/admin/2fa/backup-codes")
        assert response.status_code == 302
        assert "/admin/" in response.location


class Test2FADisable:
    """Tests for 2FA disable route."""

    def test_disable_2fa_page_redirects_when_not_enabled(self, authenticated_client):
        """Test disable 2FA page redirects when 2FA is not enabled."""
        response = authenticated_client.get("/admin/2fa/disable")
        assert response.status_code == 302
        assert "/admin/" in response.location

    def test_disable_2fa_page_renders_when_enabled(self, authenticated_client, admin_user):
        """Test disable 2FA page renders when 2FA is enabled."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        from app.extensions import db

        db.session.commit()

        response = authenticated_client.get("/admin/2fa/disable")
        assert response.status_code == 200

    def test_disable_2fa_confirm(self, authenticated_client, admin_user):
        """Test disabling 2FA removes secret and backup codes."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.backup_codes_hashed = [
            "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
        ]
        from app.extensions import db

        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=True):
            response = authenticated_client.post(
                "/admin/2fa/disable",
                data={"token": "123456"},
                follow_redirects=True,
            )
            assert response.status_code == 200

            db.session.refresh(admin_user)
            assert admin_user.totp_secret is None
            assert admin_user.backup_codes_hashed is None
            assert admin_user.totp_enabled is False

    def test_disable_2fa_success_reports_success_without_an_invalid_code(
        self, authenticated_client, admin_user
    ):
        """A successful disable confirms itself and never reports an invalid code."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        from app.extensions import db

        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=True):
            response = authenticated_client.post(
                "/admin/2fa/disable",
                data={"token": "123456"},
                follow_redirects=True,
            )

        assert response.status_code == 200
        body = response.data.decode("utf-8", "replace").lower()
        assert "two-factor authentication has been disabled" in body
        assert "invalid code" not in body


class TestTOTPSecretEncryption:
    """Tests for TOTP secret encryption via User.totp_secret property."""

    def test_totp_secret_encrypted_at_rest(self, admin_user):
        """Test TOTP secret is encrypted, not stored as plaintext."""
        admin_user.set_totp_secret("TESTSECRET123456")
        from app.extensions import db

        db.session.commit()

        user_from_db = db.session.get(User, admin_user.id)
        assert user_from_db.totp_secret_encrypted != "TESTSECRET123456"
        assert user_from_db.totp_secret == "TESTSECRET123456"

    def test_totp_secret_decrypted_on_access(self, admin_user):
        """Test TOTP secret is decrypted when accessed via property."""
        admin_user.set_totp_secret("TESTSECRET123456")
        from app.extensions import db

        db.session.commit()

        user_from_db = db.session.get(User, admin_user.id)
        assert user_from_db.totp_secret == "TESTSECRET123456"


class TestBackupCodeSingleUse:
    """Tests for backup code single-use enforcement."""

    def test_backup_code_invalidated_after_use(self, client, admin_user):
        """Test backup code cannot be used twice."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.backup_codes_hashed = [
            "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
        ]
        from app.extensions import db

        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=False):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={
                        "username": "admin",
                        "password": TEST_PASSWORD,
                    },
                )
                response1 = client.post(
                    "/admin/login-2fa",
                    data={
                        "token": "12345678",
                    },
                    follow_redirects=True,
                )
                assert response1.status_code == 200
                assert b"Invalid" not in response1.data

                client.post("/admin/logout")
                client.post(
                    "/admin/login",
                    data={
                        "username": "admin",
                        "password": TEST_PASSWORD,
                    },
                )
                response2 = client.post(
                    "/admin/login-2fa",
                    data={
                        "token": "12345678",
                    },
                    follow_redirects=True,
                )
                assert b"Invalid" in response2.data

    def test_backup_code_is_consumed_in_the_database(self, client, admin_user, db):
        """A used backup code must not survive the commit that records the login."""
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.backup_codes_hashed = [
            "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
        ]
        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=False):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={
                        "username": "admin",
                        "password": TEST_PASSWORD,
                    },
                )
                client.post(
                    "/admin/login-2fa",
                    data={
                        "token": "12345678",
                    },
                    follow_redirects=True,
                )

        db.session.expire_all()
        stored = db.session.get(User, admin_user.id)
        assert stored.backup_codes_hashed == []
        assert stored.verify_backup_code("12345678") is False


def _begin_2fa_login(client, admin_user, db):
    admin_user.set_totp_secret("TESTSECRET123456")
    admin_user.totp_enabled = True
    db.session.commit()
    with patch.object(User, "check_password", return_value=True):
        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": TEST_PASSWORD},
        )
    assert response.status_code == 302
    assert "/admin/login-2fa" in response.location


class Test2FALockout:
    """Tests for failure counting and lockout in the admin 2FA flow."""

    def test_repeated_invalid_totp_locks_account_and_clears_pending(self, client, admin_user, db):
        from app.config import MAX_FAILED_ATTEMPTS

        _begin_2fa_login(client, admin_user, db)
        with patch("pyotp.TOTP.verify", return_value=False):
            with patch("app.routes.admin.auth.time.sleep"):
                responses = [
                    client.post("/admin/login-2fa", data={"token": "000000"})
                    for _ in range(MAX_FAILED_ATTEMPTS)
                ]

        assert responses[-1].status_code == 302
        assert responses[-1].headers["Location"].endswith("/admin/login")
        db.session.expire_all()
        user = db.session.get(User, admin_user.id)
        assert user.failed_login_count == MAX_FAILED_ATTEMPTS
        assert user.is_locked()
        with client.session_transaction() as sess:
            assert "pending_2fa_user_id" not in sess

    def test_pending_post_cannot_bypass_external_lock(self, client, admin_user, db):
        from datetime import timedelta
        from app.config import LOCKOUT_DURATION_MINUTES, MAX_FAILED_ATTEMPTS
        from app.utils import utc_now

        _begin_2fa_login(client, admin_user, db)
        user = db.session.get(User, admin_user.id)
        user.failed_login_count = MAX_FAILED_ATTEMPTS
        user.locked_until = utc_now() + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=True):
            response = client.post("/admin/login-2fa", data={"token": "123456"})

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/admin/login")
        with client.session_transaction() as sess:
            assert "pending_2fa_user_id" not in sess
            assert "_user_id" not in sess

    def test_pending_get_cannot_bypass_external_lock(self, client, admin_user, db):
        from datetime import timedelta
        from app.config import LOCKOUT_DURATION_MINUTES, MAX_FAILED_ATTEMPTS
        from app.utils import utc_now

        _begin_2fa_login(client, admin_user, db)
        user = db.session.get(User, admin_user.id)
        user.failed_login_count = MAX_FAILED_ATTEMPTS
        user.locked_until = utc_now() + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
        db.session.commit()

        response = client.get("/admin/login-2fa", follow_redirects=True)

        assert response.status_code == 200
        assert b"locked" in response.data.lower()
        with client.session_transaction() as sess:
            assert "pending_2fa_user_id" not in sess

    def test_locked_account_rejects_password_and_valid_totp(self, client, admin_user, db):
        from datetime import timedelta
        from app.config import LOCKOUT_DURATION_MINUTES, MAX_FAILED_ATTEMPTS
        from app.utils import utc_now

        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.failed_login_count = MAX_FAILED_ATTEMPTS
        admin_user.locked_until = utc_now() + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=True):
            response = client.post(
                "/admin/login",
                data={"username": "admin", "password": TEST_PASSWORD},
                follow_redirects=True,
            )

        assert response.status_code == 200
        assert b"locked" in response.data.lower()
        with client.session_transaction() as sess:
            assert "pending_2fa_user_id" not in sess
            assert "_user_id" not in sess

    def test_successful_totp_resets_failure_counter(self, client, admin_user, db):
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.failed_login_count = 2
        admin_user.locked_until = None
        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=True):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={"username": "admin", "password": TEST_PASSWORD},
                )
                response = client.post("/admin/login-2fa", data={"token": "123456"})

        assert response.status_code == 302
        assert client.get("/admin/").status_code == 200
        db.session.expire_all()
        user = db.session.get(User, admin_user.id)
        assert user.failed_login_count == 0
        assert user.locked_until is None
        with client.session_transaction() as sess:
            assert "pending_2fa_user_id" not in sess
            assert sess.get("_user_id") == str(admin_user.id)

    def test_successful_backup_code_resets_failure_counter(self, client, admin_user, db):
        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.backup_codes_hashed = [
            "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
        ]
        admin_user.failed_login_count = 2
        admin_user.locked_until = None
        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=False):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={"username": "admin", "password": TEST_PASSWORD},
                )
                response = client.post("/admin/login-2fa", data={"token": "12345678"})

        assert response.status_code == 302
        assert client.get("/admin/").status_code == 200
        db.session.expire_all()
        user = db.session.get(User, admin_user.id)
        assert user.failed_login_count == 0
        assert user.locked_until is None

    def test_invalid_backup_code_counts_toward_lockout(self, client, admin_user, db):
        from app.config import MAX_FAILED_ATTEMPTS

        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.backup_codes_hashed = [
            "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f"
        ]
        admin_user.failed_login_count = MAX_FAILED_ATTEMPTS - 1
        db.session.commit()

        with patch("pyotp.TOTP.verify", return_value=False):
            with patch.object(User, "check_password", return_value=True):
                client.post(
                    "/admin/login",
                    data={"username": "admin", "password": TEST_PASSWORD},
                )
                with patch("app.routes.admin.auth.time.sleep"):
                    response = client.post("/admin/login-2fa", data={"token": "87654321"})

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/admin/login")
        db.session.expire_all()
        user = db.session.get(User, admin_user.id)
        assert user.failed_login_count == MAX_FAILED_ATTEMPTS
        assert user.is_locked()
        assert len(user.backup_codes_hashed) == 1
        with client.session_transaction() as sess:
            assert "pending_2fa_user_id" not in sess

    def test_lockout_expiry_allows_fresh_login_with_valid_totp(self, client, admin_user, db):
        from datetime import timedelta
        from app.config import LOCKOUT_DURATION_MINUTES, MAX_FAILED_ATTEMPTS
        from app.utils import utc_now

        admin_user.set_totp_secret("TESTSECRET123456")
        admin_user.totp_enabled = True
        admin_user.failed_login_count = MAX_FAILED_ATTEMPTS
        admin_user.locked_until = utc_now() + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
        db.session.commit()

        future = utc_now() + timedelta(minutes=LOCKOUT_DURATION_MINUTES + 1)
        with patch("app.models.utc_now", return_value=future):
            with patch("pyotp.TOTP.verify", return_value=True):
                response = client.post(
                    "/admin/login",
                    data={"username": "admin", "password": TEST_PASSWORD},
                )
                assert response.status_code == 302
                assert "/admin/login-2fa" in response.location
                response = client.post("/admin/login-2fa", data={"token": "123456"})

        assert response.status_code == 302
        assert client.get("/admin/").status_code == 200
        db.session.expire_all()
        user = db.session.get(User, admin_user.id)
        assert user.failed_login_count == 0
        assert user.locked_until is None
