from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models import MSK, Activity, utcnow
from app.validation import parse_activity_form


def future_local(days: int = 7) -> str:
    return (datetime.now(MSK) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def form(**overrides) -> dict:
    payload = {
        "title": "Нормальное название",
        "description": "Описание",
        "starts_at": future_local(),
        "duration_minutes": "60",
        "format": "online",
        "seats": "",
        "room_url": "https://example.org/live/test",
    }
    payload.update(overrides)
    return payload


def test_empty_title_is_rejected():
    _, errors = parse_activity_form(form(title="   "))
    assert any("Название" in error for error in errors)


def test_title_length_boundaries():
    _, errors_120 = parse_activity_form(form(title="я" * 120))
    assert not any("Название" in error for error in errors_120)

    _, errors_121 = parse_activity_form(form(title="я" * 121))
    assert any("Название" in error for error in errors_121)


def test_past_date_is_rejected():
    _, errors = parse_activity_form(form(starts_at="2020-01-01T10:00"))
    assert any("будущем" in error for error in errors)


def test_duration_boundaries():
    _, errors_15 = parse_activity_form(form(duration_minutes="15"))
    assert not any("Длительность" in error for error in errors_15)

    _, errors_14 = parse_activity_form(form(duration_minutes="14"))
    assert any("Длительность" in error for error in errors_14)

    _, errors_481 = parse_activity_form(form(duration_minutes="481"))
    assert any("Длительность" in error for error in errors_481)


def test_bad_format_seats_and_url():
    _, errors = parse_activity_form(
        form(format="телепорт", seats="0", room_url="javascript:alert(1)")
    )
    assert any("Формат" in error for error in errors)
    assert any("Мест" in error for error in errors)
    assert any("ссылк" in error.lower() for error in errors)


def test_database_rejects_empty_title_directly():
    with SessionLocal() as db:
        db.add(
            Activity(
                title="   ",
                starts_at=utcnow(),
                duration_minutes=60,
                format="online",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_http_create_with_empty_title_returns_400(
    client, make_user, login, csrf_for
):
    make_user(email="admin@example.org", role="admin", password="adminpass1")
    login("admin@example.org", "adminpass1")
    csrf = csrf_for("admin@example.org")

    response = client.post(
        "/admin/activities",
        data={"csrf_token": csrf, **form(title="")},
        follow_redirects=False,
    )

    assert response.status_code == 400
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Activity.id))) == 0


def test_registration_for_missing_activity_returns_notice(
    client, make_user, login, csrf_for
):
    make_user(email="user@example.org")
    login("user@example.org")
    csrf = csrf_for("user@example.org")

    response = client.post(
        "/activities/999999/register",
        data={"csrf_token": csrf, "month": ""},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "notice=not_found" in response.headers["location"]