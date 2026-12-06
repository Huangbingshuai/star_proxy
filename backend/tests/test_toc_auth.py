import logging
import hashlib
import re
import secrets
import smtplib
from email.message import EmailMessage
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import Database
from app.errors import ApiError
from app.toc_auth import normalize_email, validate_customer_password


class MockSMTP:
    messages: list[EmailMessage] = []

    def __init__(self, *args, **kwargs) -> None:
        self.messages = type(self).messages

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        return None

    def ehlo(self) -> None:
        return None

    def starttls(self, **kwargs) -> None:
        return None

    def login(self, username: str, password: str) -> None:
        return None

    def send_message(self, message: EmailMessage, **kwargs) -> dict:
        self.messages.append(message)
        return {}


def ready_client(path: Path, client_factory, **overrides: object) -> TestClient:
    database = Database(path)
    database.initialize()
    if not database.project_exists("toc-platform"):
        database.create_project("toc-platform", "ToC Platform", "")
    values: dict[str, object] = {
        "toc_shared_project_name": "toc-platform",
        "toc_public_base_url": "https://api.example.com",
        "toc_cookie_secure": True,
        "toc_email_smtp_host": "smtp.example.com",
        "toc_email_smtp_port": 587,
        "toc_email_smtp_username": "noreply@example.com",
        "toc_email_smtp_password": "example-secret-placeholder",
        "toc_email_from": "noreply@example.com",
        "toc_email_smtp_security": "starttls",
        **overrides,
    }
    return client_factory(path, **values)


@pytest.fixture(autouse=True)
def mock_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    MockSMTP.messages = []
    monkeypatch.setattr("app.toc_auth.smtplib.SMTP", MockSMTP)
    monkeypatch.setattr("app.toc_auth.smtplib.SMTP_SSL", MockSMTP)


def register_and_verify(client: TestClient, email: str = "customer@example.com") -> tuple[str, str]:
    response = client.post(
        "/api/customer/auth/register",
        json={"email": email, "password": "Very-Strong-Customer-Password-2026"},
    )
    assert response.status_code == 202
    assert len(MockSMTP.messages) == 1
    content = MockSMTP.messages[-1].get_content()
    match = re.search(r"(?<!\d)\d{6}(?!\d)", content)
    assert match is not None
    code = match.group(0)
    verified = client.post("/api/customer/auth/verify-email-code", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    assert verified.json()["authenticated"] is True
    assert "toc_session=" in verified.headers["set-cookie"]
    cookies = SimpleCookie()
    for item in verified.headers.get_list("set-cookie"):
        cookies.load(item)
    return cookies["toc_session"].value, cookies["toc_csrf"].value


def test_customer_email_and_password_validation_reject_invalid_inputs() -> None:
    with pytest.raises(ApiError) as invalid_email:
        normalize_email("not-an-email")
    assert invalid_email.value.code == "invalid_email"

    with pytest.raises(ApiError) as short_password:
        validate_customer_password("short", "customer@example.com")
    assert short_password.value.code == "invalid_customer_password"

    with pytest.raises(ApiError) as long_password:
        validate_customer_password("x" * 129, "customer@example.com")
    assert long_password.value.code == "invalid_customer_password"

    with pytest.raises(ApiError) as email_password:
        validate_customer_password("Customer@example.com", "customer@example.com")
    assert email_password.value.code == "invalid_customer_password"


def test_registration_verification_and_duplicate_response_are_generic(
    tmp_path: Path,
    client_factory,
) -> None:
    client = ready_client(tmp_path / "register.db", client_factory)
    with client:
        first = client.post(
            "/api/customer/auth/register",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )
        duplicate = client.post(
            "/api/customer/auth/register",
            json={"email": "CUSTOMER@example.com", "password": "Another-Strong-Customer-Password-2026"},
        )
        assert first.status_code == duplicate.status_code == 202
        assert first.json() == duplicate.json()
        assert len(MockSMTP.messages) == 1

        email_body = MockSMTP.messages[0].get_content()
        code = re.search(r"(?<!\d)\d{6}(?!\d)", email_body)
        assert code is not None
        with client.app.state.database.connect() as connection:
            rows = connection.execute(
                "SELECT token_hash,consumed_at,attempt_count FROM toc_email_tokens"
            ).fetchall()
            accounts = connection.execute("SELECT COUNT(*) FROM toc_accounts").fetchone()[0]
        assert all(code.group(0) not in row["token_hash"] for row in rows)
        assert len(rows) == 1
        assert rows[0]["consumed_at"] is None
        assert accounts == 1

        wrong_code = "000000" if code.group(0) != "000000" else "000001"
        invalid = client.post(
            "/api/customer/auth/verify-email-code",
            json={"email": "customer@example.com", "code": wrong_code},
        )
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "invalid_email_code"
        rate_limited_resend = client.post(
            "/api/customer/auth/resend-verification",
            json={"email": "customer@example.com"},
        )
        assert rate_limited_resend.status_code == 202
        assert len(MockSMTP.messages) == 1
        verified = client.post(
            "/api/customer/auth/verify-email-code",
            json={"email": "customer@example.com", "code": code.group(0)},
        )
        assert verified.status_code == 200
        assert verified.json()["authenticated"] is True
        assert "toc_session=" in verified.headers["set-cookie"]
        assert "httponly" in verified.headers["set-cookie"].lower()
        replay = client.post(
            "/api/customer/auth/verify-email-code",
            json={"email": "customer@example.com", "code": code.group(0)},
        )
        assert replay.status_code == 400
        assert replay.json() == invalid.json()


def test_verification_code_attempt_limit_and_resend_rotation(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "verification-limits.db", client_factory)
    with client:
        client.post(
            "/api/customer/auth/register",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )
        first_code = re.search(r"(?<!\d)\d{6}(?!\d)", MockSMTP.messages[-1].get_content())
        assert first_code is not None
        wrong_code = "000000" if first_code.group(0) != "000000" else "000001"
        for _ in range(5):
            rejected = client.post(
                "/api/customer/auth/verify-email-code",
                json={"email": "customer@example.com", "code": wrong_code},
            )
            assert rejected.status_code == 400

        blocked_correct_code = client.post(
            "/api/customer/auth/verify-email-code",
            json={"email": "customer@example.com", "code": first_code.group(0)},
        )
        assert blocked_correct_code.status_code == 400
        with client.app.state.database.connect() as connection:
            status = connection.execute("SELECT status FROM toc_accounts").fetchone()["status"]
            connection.execute("UPDATE toc_email_tokens SET issued_at=issued_at-61")
        assert status == "pending_email"

        resent = client.post(
            "/api/customer/auth/resend-verification",
            json={"email": "customer@example.com"},
        )
        assert resent.status_code == 202
        assert len(MockSMTP.messages) == 2
        second_code = re.search(r"(?<!\d)\d{6}(?!\d)", MockSMTP.messages[-1].get_content())
        assert second_code is not None
        verified = client.post(
            "/api/customer/auth/verify-email-code",
            json={"email": "customer@example.com", "code": second_code.group(0)},
        )
        assert verified.status_code == 200
        assert verified.json()["authenticated"] is True


def test_expired_verification_token_does_not_activate_account(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "expired.db", client_factory)
    with client:
        response = client.post(
            "/api/customer/auth/register",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )
        assert response.status_code == 202
        code = re.search(r"(?<!\d)\d{6}(?!\d)", MockSMTP.messages[-1].get_content())
        assert code is not None
        with client.app.state.database.connect() as connection:
            connection.execute("UPDATE toc_email_tokens SET expires_at='0'")

        expired = client.post(
            "/api/customer/auth/verify-email-code",
            json={"email": "customer@example.com", "code": code.group(0)},
        )
        with client.app.state.database.connect() as connection:
            status = connection.execute("SELECT status FROM toc_accounts").fetchone()["status"]
        assert expired.status_code == 400
        assert status == "pending_email"


def test_legacy_email_verification_link_also_creates_customer_session(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "legacy-verification-link.db", client_factory)
    with client:
        client.post(
            "/api/customer/auth/register",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )
        token = secrets.token_urlsafe(32)
        with client.app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_email_tokens SET token_hash=?",
                (hashlib.sha256(token.encode("utf-8")).hexdigest(),),
            )

        verified = client.post("/api/customer/auth/verify-email", json={"token": token})
        assert verified.status_code == 200
        assert verified.json()["authenticated"] is True
        assert "toc_session=" in verified.headers["set-cookie"]
        assert "httponly" in verified.headers["set-cookie"].lower()


def test_login_requires_verified_account_and_sets_separate_secure_cookie(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "login.db", client_factory)
    with client:
        payload = {"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"}
        missing = client.post("/api/customer/auth/login", json=payload)
        assert missing.status_code == 401

        register_and_verify(client)
        response = client.post("/api/customer/auth/login", json=payload)
        assert response.status_code == 200, response.text
        cookie = response.headers["set-cookie"].lower()
        assert "toc_session=" in cookie
        assert "httponly" in cookie
        assert "secure" in cookie
        assert "samesite=lax" in cookie
        assert "path=/" in cookie
        assert "sessiontoken" not in response.text.lower()
        assert response.json()["csrfToken"]


def test_login_failures_are_generic_and_rate_limited_for_known_and_unknown_emails(
    tmp_path: Path,
    client_factory,
) -> None:
    client = ready_client(
        tmp_path / "limits.db",
        client_factory,
        toc_login_max_failures=3,
    )
    with client:
        register_and_verify(client)
        wrong_known = client.post(
            "/api/customer/auth/login",
            json={"email": "customer@example.com", "password": "Wrong-Password-For-Customer-2026"},
        )
        wrong_unknown = client.post(
            "/api/customer/auth/login",
            json={"email": "unknown@example.com", "password": "Wrong-Password-For-Customer-2026"},
        )
        assert wrong_known.status_code == wrong_unknown.status_code == 401
        assert wrong_known.json() == wrong_unknown.json()

        for email in ("customer@example.com", "unknown@example.com"):
            first = client.post(
                "/api/customer/auth/login",
                json={"email": email, "password": "Wrong-Password-For-Customer-2026"},
            )
            limited = client.post(
                "/api/customer/auth/login",
                json={"email": email, "password": "Wrong-Password-For-Customer-2026"},
            )
            assert first.status_code == 401
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "toc_login_rate_limited"


def test_password_reset_is_single_use_and_revokes_customer_sessions(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "reset.db", client_factory)
    with client:
        session, csrf = register_and_verify(client)
        session_response = client.get(
            "/api/customer/auth/session",
            headers={"Cookie": f"toc_session={session}; toc_csrf={csrf}"},
        )
        assert session_response.status_code == 200

        requested = client.post(
            "/api/customer/auth/password-reset/request",
            json={"email": "customer@example.com"},
        )
        assert requested.status_code == 202
        token = MockSMTP.messages[-1].get_content().split("token=", 1)[1].split()[0]
        reset = client.post(
            "/api/customer/auth/password-reset/complete",
            json={"token": token, "newPassword": "New-Strong-Customer-Password-2026"},
        )
        replay = client.post(
            "/api/customer/auth/password-reset/complete",
            json={"token": token, "newPassword": "Another-Strong-Customer-Password-2026"},
        )
        with client.app.state.database.connect() as connection:
            revoked = connection.execute(
                "SELECT COUNT(*) FROM toc_sessions WHERE revoked_at IS NOT NULL"
            ).fetchone()[0]
        assert reset.status_code == 200
        assert replay.status_code == 400
        assert revoked == 1
        assert client.post(
            "/api/customer/auth/login",
            json={"email": "customer@example.com", "password": "New-Strong-Customer-Password-2026"},
        ).status_code == 200


def test_mail_delivery_failure_keeps_generic_response_and_does_not_log_token(
    tmp_path: Path,
    client_factory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail_smtp(*args, **kwargs):
        raise OSError("private smtp diagnostic")

    monkeypatch.setattr(smtplib, "SMTP", fail_smtp)
    client = ready_client(tmp_path / "mail-failure.db", client_factory)
    with client, caplog.at_level(logging.WARNING):
        response = client.post(
            "/api/customer/auth/register",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )

        assert response.status_code == 202
        assert response.json() == {
            "message": "如果该邮箱可以注册，验证码将发送至该邮箱。请检查收件箱和垃圾邮件。",
            "resendAfterSeconds": 60,
        }
        assert "private smtp diagnostic" not in caplog.text
        assert "customer@example.com" not in caplog.text
        with client.app.state.database.connect() as connection:
            account = connection.execute("SELECT status FROM toc_accounts").fetchone()
            token_hash = connection.execute("SELECT token_hash FROM toc_email_tokens").fetchone()["token_hash"]
        assert account["status"] == "pending_email"
        assert token_hash.startswith("$argon2")
