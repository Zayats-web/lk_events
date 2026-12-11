from datetime import datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import MSK, Activity, Registration, RegistrationEvent


def future_local(days: int = 7) -> str:
    return (datetime.now(MSK) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def activity_payload(**overrides) -> dict:
    payload = {
        "title": "Мероприятие из теста",
        "description": "Описание",
        "starts_at": future_local(),
        "duration_minutes": "60",
        "format": "online",
        "seats": "",
        "room_url": "https://example.org/live/test",
    }
    payload.update(overrides)
    return payload


def test_admin_creates_edits_and_archives_activity(
    client, make_user, login, csrf_for
):
    make_user(email="admin@example.org", role="admin", password="adminpass1")
    login("admin@example.org", "adminpass1")
    csrf = csrf_for("admin@example.org")

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, **activity_payload()},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        activity = db.scalar(
            select(Activity).where(Activity.title == "Мероприятие из теста")
        )
        assert activity is not None
        activity_id = activity.id

    response = client.post(
        f"/admin/activities/{activity_id}",
        data={"csrf_token": csrf, **activity_payload(title="Новое название")},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        activity = db.get(Activity, activity_id)
        assert activity.title == "Новое название"

    response = client.post(
        f"/admin/activities/{activity_id}/archive",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        assert db.get(Activity, activity_id).is_archived is True

    page = client.get("/calendar")
    assert "Новое название" not in page.text


def test_participant_registers_and_cancels(
    client, make_user, make_activity, login, csrf_for
):
    make_user(email="user@example.org")
    activity = make_activity(title="Запись из теста")
    login("user@example.org")
    csrf = csrf_for("user@example.org")

    response = client.post(
        f"/activities/{activity.id}/register",
        data={"csrf_token": csrf, "month": ""},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        registration = db.scalar(select(Registration))
        assert registration is not None
        assert registration.status == "active"
        events = db.scalars(select(RegistrationEvent)).all()
        assert [event.action for event in events] == ["registered"]
        registration_id = registration.id

    response = client.post(
        f"/registrations/{registration_id}/cancel",
        data={"csrf_token": csrf, "month": ""},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with SessionLocal() as db:
        registration = db.get(Registration, registration_id)
        assert registration.status == "cancelled"
        events = db.scalars(select(RegistrationEvent)).all()
        assert [event.action for event in events] == ["registered", "cancelled"]


def test_calendar_shows_activity(client, make_user, make_activity, login):
    make_user(email="user@example.org")
    activity = make_activity(title="Видно в календаре")
    login("user@example.org")

    page = client.get("/calendar")

    assert page.status_code == 200
    assert "Видно в календаре" in page.text
    assert activity.title in page.text