from sqlalchemy import select

from app.db import SessionLocal
from app.models import Registration
from app.registration import register


def test_guest_cannot_open_calendar(client):
    response = client.get("/calendar", follow_redirects=False)
    assert response.status_code == 303
    assert "/login" in response.headers["location"]


def test_guest_cannot_register(client, make_activity):
    activity = make_activity()
    response = client.post(
        f"/activities/{activity.id}/register",
        data={"month": ""},
        follow_redirects=False,
    )
    assert response.status_code == 401


def test_participant_cannot_open_admin(client, make_user, login):
    make_user(email="user@example.org")
    login("user@example.org")

    response = client.get("/admin/activities")
    assert response.status_code == 403

    response = client.get("/admin/registrations")
    assert response.status_code == 403


def test_participant_cannot_post_admin_action(
    client, make_user, login, csrf_for
):
    make_user(email="user@example.org")
    login("user@example.org")
    csrf = csrf_for("user@example.org")

    response = client.post(
        "/admin/activities",
        data={
            "csrf_token": csrf,
            "title": "Чужая попытка",
            "starts_at": "2027-01-01T10:00",
            "duration_minutes": "60",
            "format": "online",
        },
        follow_redirects=False,
    )
    assert response.status_code == 403


def test_user_b_cannot_cancel_registration_of_user_a(
    client, make_user, make_activity, login, csrf_for
):
    anna = make_user(email="anna@example.org")
    make_user(email="boris@example.org")
    activity = make_activity()
    registration_id = register(anna.id, activity.id)

    login("boris@example.org")
    csrf = csrf_for("boris@example.org")
    response = client.post(
        f"/registrations/{registration_id}/cancel",
        data={"csrf_token": csrf, "month": ""},
        follow_redirects=False,
    )

    assert response.status_code == 404
    with SessionLocal() as db:
        assert db.get(Registration, registration_id).status == "active"


def test_admin_can_cancel_foreign_registration(
    client, make_user, make_activity, login, csrf_for
):
    anna = make_user(email="anna@example.org")
    make_user(email="olga@example.org", role="admin", password="adminpass1")
    activity = make_activity()
    registration_id = register(anna.id, activity.id)

    login("olga@example.org", "adminpass1")
    csrf = csrf_for("olga@example.org")
    response = client.post(
        f"/registrations/{registration_id}/cancel",
        data={"csrf_token": csrf, "month": ""},
        follow_redirects=False,
    )

    assert response.status_code == 303
    with SessionLocal() as db:
        assert db.get(Registration, registration_id).status == "cancelled"


def test_admin_sees_all_registrations(client, make_user, make_activity, login):
    anna = make_user(email="anna@example.org")
    make_user(email="olga@example.org", role="admin", password="adminpass1")
    activity = make_activity()
    register(anna.id, activity.id)

    login("olga@example.org", "adminpass1")
    page = client.get("/admin/registrations")

    assert page.status_code == 200
    assert "anna@example.org" in page.text
    assert activity.title in page.text