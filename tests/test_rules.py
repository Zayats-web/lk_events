"""Правила ролей из ПРАВИЛА.md. Написаны до реализации новых правил."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import MSK, Activity, Registration
from app.registration import RegistrationClosed, register


def future_local(days: int = 7) -> str:
    return (datetime.now(MSK) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def past_local(days: int = 1) -> str:
    return (datetime.now(MSK) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def payload(**overrides) -> dict:
    data = {
        "title": "Мероприятие по правилам",
        "description": "",
        "starts_at": future_local(),
        "duration_minutes": "60",
        "format": "online",
        "seats": "",
        "room_url": "https://example.org/live/room",
    }
    data.update(overrides)
    return data


def count_activities() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count(Activity.id)))


def admin_csrf(make_user, login, csrf_for) -> str:
    make_user(email="admin@example.org", role="admin")
    login("admin@example.org")
    return csrf_for("admin@example.org")


# ---------- участник: окно записи ----------


def test_register_allowed_during_first_hour(make_user, make_activity):
    user = make_user()
    activity = make_activity(minutes_ago=30)

    register(user.id, activity.id)

    with SessionLocal() as db:
        row = db.scalar(select(Registration))
        assert row is not None
        assert row.status == "active"


def test_register_closed_after_one_hour(make_user, make_activity):
    user = make_user()
    activity = make_activity(minutes_ago=61)

    with pytest.raises(RegistrationClosed):
        register(user.id, activity.id)

    with SessionLocal() as db:
        assert db.scalar(select(Registration)) is None


# ---------- аноним ----------


def test_anonymous_cannot_create(client):
    response = client.post(
        "/admin/activities", data=payload(), follow_redirects=False
    )
    assert response.status_code == 401
    assert count_activities() == 0


def test_anonymous_cannot_cancel(client):
    response = client.post(
        "/registrations/1/cancel", data={}, follow_redirects=False
    )
    assert response.status_code == 401


def test_empty_password_rejected(client, make_user):
    make_user(email="user@example.org", password="password123")

    response = client.post(
        "/login",
        data={"email": "user@example.org", "password": ""},
        follow_redirects=False,
    )

    assert response.status_code == 401


def test_forged_cookie_rejected(client, make_user):
    make_user(email="user@example.org")
    client.cookies.set("lk_session", "forged-token-that-nobody-issued")

    response = client.get("/calendar", follow_redirects=False)

    assert response.status_code == 303
    assert "/login" in response.headers["location"]


def test_user_id_from_form_is_ignored(
    client, make_user, make_activity, login, csrf_for
):
    anna = make_user(email="anna@example.org")
    boris = make_user(email="boris@example.org")
    activity = make_activity()
    login("boris@example.org")
    csrf = csrf_for("boris@example.org")

    response = client.post(
        f"/activities/{activity.id}/register",
        data={"csrf_token": csrf, "month": "", "user_id": str(anna.id)},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        row = db.scalar(select(Registration))
        assert row.user_id == boris.id
        assert row.user_id != anna.id


def test_participant_cannot_raise_role(
    client, make_user, login, csrf_for
):
    make_user(email="user@example.org")
    login("user@example.org")
    csrf = csrf_for("user@example.org")

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, "role": "admin", **payload()},
        follow_redirects=False,
    )

    assert response.status_code == 403
    assert count_activities() == 0


# ---------- организатор: поля мероприятия ----------


def test_admin_cannot_create_past_event(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, **payload(starts_at=past_local())},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert count_activities() == 0


def test_admin_requires_title(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, **payload(title="   ")},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert count_activities() == 0


def test_admin_requires_datetime(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, **payload(starts_at="")},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert count_activities() == 0


def test_admin_online_requires_link(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, **payload(room_url="")},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert count_activities() == 0


def test_admin_offline_requires_address(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={
            "csrf_token": csrf,
            **payload(format="offline", room_url=""),
        },
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert count_activities() == 0


def test_admin_offline_accepts_address(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={
            "csrf_token": csrf,
            **payload(format="offline", room_url="Москва, ул. Примерная, 1"),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    with SessionLocal() as db:
        activity = db.scalar(select(Activity))
        assert activity.format == "offline"
        assert activity.room_url == "Москва, ул. Примерная, 1"


def test_admin_online_rejects_address(client, make_user, login, csrf_for):
    csrf = admin_csrf(make_user, login, csrf_for)

    response = client.post(
        "/admin/activities",
        data={
            "csrf_token": csrf,
            **payload(format="online", room_url="Москва, ул. Примерная, 1"),
        },
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert count_activities() == 0