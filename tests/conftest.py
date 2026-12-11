"""Общая настройка тестов: отдельная временная база, чистое состояние."""
from __future__ import annotations

import os
import tempfile
from datetime import timedelta

import pytest

TMP = tempfile.mkdtemp(prefix="lk_mvp_tests_")
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["BASE_URL"] = "http://testserver"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

from app.db import SessionLocal, apply_migrations, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Activity,
    Registration,
    RegistrationEvent,
    User,
    UserSession,
    utcnow,
)
from app.security import hash_password, reset_attempts  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    apply_migrations(engine)
    yield


@pytest.fixture(autouse=True)
def clean_db():
    reset_attempts()
    with SessionLocal() as db:
        db.execute(delete(RegistrationEvent))
        db.execute(delete(Registration))
        db.execute(delete(UserSession))
        db.execute(delete(Activity))
        db.execute(delete(User))
        db.commit()
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def make_user():
    def _make(
        email: str = "user@example.org",
        role: str = "user",
        password: str = "password123",
        name: str = "Тестовый человек",
    ) -> User:
        with SessionLocal() as db:
            user = User(
                email=email,
                password_hash=hash_password(password),
                name=name,
                role=role,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            return user

    return _make


@pytest.fixture
def make_activity():
    def _make(
        title: str = "Тестовое мероприятие",
        days: int = 3,
        minutes_ago: int | None = None,
        duration_minutes: int = 60,
        seats: int | None = None,
        is_archived: bool = False,
    ) -> Activity:
        if minutes_ago is None:
            starts_at = utcnow() + timedelta(days=days)
        else:
            starts_at = utcnow() - timedelta(minutes=minutes_ago)
        with SessionLocal() as db:
            activity = Activity(
                title=title,
                description="",
                starts_at=starts_at,
                duration_minutes=duration_minutes,
                format="online",
                seats=seats,
                is_archived=is_archived,
            )
            db.add(activity)
            db.commit()
            db.refresh(activity)
            return activity

    return _make


@pytest.fixture
def login(client):
    def _login(email: str, password: str = "password123"):
        return client.post(
            "/login",
            data={"email": email, "password": password},
            follow_redirects=False,
        )

    return _login


@pytest.fixture
def csrf_for():
    def _csrf(email: str) -> str:
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.email == email))
            row = db.scalar(
                select(UserSession)
                .where(
                    UserSession.user_id == user.id,
                    UserSession.revoked_at.is_(None),
                )
                .order_by(UserSession.id.desc())
            )
            return row.csrf_token

    return _csrf