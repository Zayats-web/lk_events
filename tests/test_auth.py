from datetime import timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import UserSession, utcnow
from app.security import token_hash


def test_wrong_password_does_not_create_session(client, make_user):
    make_user(email="user@example.org", password="password123")

    response = client.post(
        "/login",
        data={"email": "user@example.org", "password": "wrong-password"},
        follow_redirects=False,
    )

    assert response.status_code == 401
    with SessionLocal() as db:
        assert db.scalar(select(UserSession)) is None


def test_login_creates_session_and_logout_revokes_it(
    client, make_user, login, csrf_for
):
    make_user(email="user@example.org", password="password123")

    response = login("user@example.org", "password123")
    assert response.status_code == 303
    assert client.cookies.get("lk_session")

    with SessionLocal() as db:
        row = db.scalar(select(UserSession))
        assert row is not None
        assert row.revoked_at is None
        assert row.expires_at > utcnow()

    csrf = csrf_for("user@example.org")
    response = client.post(
        "/logout", data={"csrf_token": csrf}, follow_redirects=False
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        row = db.scalar(select(UserSession))
        assert row.revoked_at is not None

    response = client.get("/calendar", follow_redirects=False)
    assert response.status_code == 303
    assert "/login" in response.headers["location"]


def test_expired_session_is_rejected(client, make_user):
    user = make_user(email="user@example.org")
    raw = "expired-token-for-test"
    with SessionLocal() as db:
        db.add(
            UserSession(
                user_id=user.id,
                token_hash=token_hash(raw),
                csrf_token="csrf",
                expires_at=utcnow() - timedelta(minutes=1),
            )
        )
        db.commit()
    client.cookies.set("lk_session", raw)

    response = client.get("/calendar", follow_redirects=False)

    assert response.status_code == 303
    assert "/login" in response.headers["location"]


def test_login_rate_limit(client, make_user):
    make_user(email="user@example.org", password="password123")

    for _ in range(5):
        response = client.post(
            "/login",
            data={"email": "user@example.org", "password": "wrong-password"},
            follow_redirects=False,
        )
        assert response.status_code == 401

    response = client.post(
        "/login",
        data={"email": "user@example.org", "password": "password123"},
        follow_redirects=False,
    )
    assert response.status_code == 429


def test_successful_logins_do_not_consume_the_limit(client, make_user):
    """Регрессия: раньше любой вход считался попыткой, и шестой блокировался."""
    make_user(email="user@example.org", password="password123")

    for _ in range(6):
        response = client.post(
            "/login",
            data={"email": "user@example.org", "password": "password123"},
            follow_redirects=False,
        )
        assert response.status_code == 303


def test_change_without_csrf_is_rejected(client, make_user, make_activity, login):
    make_user(email="user@example.org")
    activity = make_activity()
    login("user@example.org")

    response = client.post(
        f"/activities/{activity.id}/register",
        data={"month": ""},
        follow_redirects=False,
    )

    assert response.status_code == 403


def test_request_from_foreign_origin_is_rejected(client, make_user, make_activity, login, csrf_for):
    make_user(email="user@example.org")
    activity = make_activity()
    login("user@example.org")
    csrf = csrf_for("user@example.org")

    response = client.post(
        f"/activities/{activity.id}/register",
        data={"csrf_token": csrf, "month": ""},
        headers={"sec-fetch-site": "cross-site"},
        follow_redirects=False,
    )

    assert response.status_code == 403


def test_login_from_foreign_origin_is_rejected(client, make_user):
    make_user(email="user@example.org")

    response = client.post(
        "/login",
        data={"email": "user@example.org", "password": "password123"},
        headers={"origin": "https://evil.example"},
        follow_redirects=False,
    )

    assert response.status_code == 403