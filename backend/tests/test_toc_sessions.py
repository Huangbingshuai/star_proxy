from email.message import EmailMessage
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import Database


class MockSMTP:
    messages: list[EmailMessage] = []

    def __init__(self, *args, **kwargs) -> None:
        pass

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


@pytest.fixture(autouse=True)
def mock_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    MockSMTP.messages = []
    monkeypatch.setattr("app.toc_auth.smtplib.SMTP", MockSMTP)
    monkeypatch.setattr("app.toc_auth.smtplib.SMTP_SSL", MockSMTP)


def ready_client(path: Path, client_factory) -> TestClient:
    database = Database(path)
    database.initialize()
    database.create_project("toc-platform", "ToC Platform", "")
    return client_factory(
        path,
        toc_shared_project_name="toc-platform",
        toc_public_base_url="https://api.example.com",
        toc_cookie_secure=True,
        toc_email_smtp_host="smtp.example.com",
        toc_email_smtp_username="noreply@example.com",
        toc_email_smtp_password="example-secret-placeholder",
        toc_email_from="noreply@example.com",
    )


def login_session(client: TestClient) -> tuple[str, str]:
    registration = client.post(
        "/api/customer/auth/register",
        json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
    )
    assert registration.status_code == 202
    token = MockSMTP.messages[-1].get_content().split("token=", 1)[1].split()[0]
    assert client.post("/api/customer/auth/verify-email", json={"token": token}).status_code == 200
    response = client.post(
        "/api/customer/auth/login",
        json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
    )
    assert response.status_code == 200
    cookies = SimpleCookie()
    for item in response.headers.get_list("set-cookie"):
        cookies.load(item)
    return cookies["toc_session"].value, cookies["toc_csrf"].value


def cookie_header(session: str, csrf: str | None = None) -> str:
    value = f"toc_session={session}"
    if csrf is not None:
        value += f"; toc_csrf={csrf}"
    return value


def test_customer_session_is_separate_and_protects_customer_namespace(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "session.db", client_factory)
    with client:
        session, csrf = login_session(client)
        response = client.get(
            "/api/customer/auth/session",
            headers={"Cookie": cookie_header(session, csrf)},
        )
        assert response.status_code == 200
        assert response.json()["account"]["email"] == "customer@example.com"
        assert response.json()["csrfToken"] == csrf
        assert response.headers["cache-control"] == "no-store"

        missing_cookie = client.get("/api/customer/profile")
        valid_cookie = client.get(
            "/api/customer/profile",
            headers={"Cookie": cookie_header(session, csrf)},
        )
        assert missing_cookie.status_code == 401
        assert valid_cookie.status_code == 404

        admin_response = client.get(
            "/api/internal/auth/me",
            headers={"Cookie": cookie_header(session, csrf)},
        )
        model_response = client.get(
            "/v1/models",
            headers={"Cookie": cookie_header(session, csrf)},
        )
        assert admin_response.status_code == 401
        assert model_response.status_code == 401


def test_customer_cookie_attributes_and_csrf_are_returned_without_session_token(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "cookie.db", client_factory)
    with client:
        registration = client.post(
            "/api/customer/auth/register",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )
        token = MockSMTP.messages[-1].get_content().split("token=", 1)[1].split()[0]
        assert registration.status_code == 202
        assert client.post("/api/customer/auth/verify-email", json={"token": token}).status_code == 200
        response = client.post(
            "/api/customer/auth/login",
            json={"email": "customer@example.com", "password": "Very-Strong-Customer-Password-2026"},
        )
        cookies = response.headers.get_list("set-cookie")
        session_cookie = next(item.lower() for item in cookies if item.lower().startswith("toc_session="))
        csrf_cookie = next(item.lower() for item in cookies if item.lower().startswith("toc_csrf="))
        assert "httponly" in session_cookie and "secure" in session_cookie
        assert "samesite=lax" in session_cookie and "path=/" in session_cookie
        assert "httponly" not in csrf_cookie and "secure" in csrf_cookie
        assert "samesite=lax" in csrf_cookie and "path=/" in csrf_cookie
        assert response.json()["csrfToken"]
        assert "sessiontoken" not in response.text.lower()


def test_customer_writes_require_same_origin_double_submit_csrf_and_logout_revokes_session(
    tmp_path: Path,
    client_factory,
) -> None:
    client = ready_client(tmp_path / "csrf.db", client_factory)
    with client:
        session, csrf = login_session(client)
        cookie = cookie_header(session, csrf)

        no_header = client.post(
            "/api/customer/auth/logout",
            headers={"Cookie": cookie, "Origin": "https://api.example.com"},
        )
        wrong_origin = client.post(
            "/api/customer/auth/logout",
            headers={
                "Cookie": cookie,
                "Origin": "https://evil.example.com",
                "X-CSRF-Token": csrf,
            },
        )
        wrong_token = client.post(
            "/api/customer/auth/logout",
            headers={
                "Cookie": cookie,
                "Origin": "https://api.example.com",
                "X-CSRF-Token": "wrong-token",
            },
        )
        assert no_header.status_code == wrong_origin.status_code == wrong_token.status_code == 403

        logout = client.post(
            "/api/customer/auth/logout",
            headers={
                "Cookie": cookie,
                "Origin": "https://api.example.com",
                "X-CSRF-Token": csrf,
            },
        )
        assert logout.status_code == 200
        assert "toc_session=" in logout.headers.get("set-cookie", "")
        after_logout = client.get(
            "/api/customer/auth/session",
            headers={"Cookie": cookie},
        )
        assert after_logout.status_code == 401
        with client.app.state.database.connect() as connection:
            revoked = connection.execute(
                "SELECT revoked_at FROM toc_sessions"
            ).fetchone()["revoked_at"]
        assert revoked is not None


def test_expired_customer_session_is_revoked_on_use(tmp_path: Path, client_factory) -> None:
    client = ready_client(tmp_path / "expired-session.db", client_factory)
    with client:
        session, csrf = login_session(client)
        with client.app.state.database.connect() as connection:
            connection.execute("UPDATE toc_sessions SET idle_expires_at='0'")

        response = client.get(
            "/api/customer/auth/session",
            headers={"Cookie": cookie_header(session, csrf)},
        )
        with client.app.state.database.connect() as connection:
            revoked = connection.execute("SELECT revoked_at FROM toc_sessions").fetchone()["revoked_at"]
        assert response.status_code == 401
        assert revoked is not None
