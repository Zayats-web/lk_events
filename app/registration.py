"""Запись на мероприятие: два изменения в одной транзакции.

Строка в registrations и строка в registration_events фиксируются вместе.
Повторный запрос не создаёт дубль: пара (user_id, activity_id) уникальна,
а переход cancelled → active идёт условным UPDATE.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import Activity, Registration, RegistrationEvent, utcnow

# Записаться можно ещё час после начала: опоздавшие тоже люди.
REGISTRATION_GRACE = timedelta(minutes=60)


def registration_open(activity: Activity, now=None) -> bool:
    """Открыта ли запись: до старта и ещё час после него."""
    return activity.starts_at + REGISTRATION_GRACE >= (now or utcnow())


class RegistrationError(Exception):
    status_code = 400
    code = "error"


class ActivityNotFound(RegistrationError):
    status_code = 404
    code = "not_found"


class RegistrationNotFound(RegistrationError):
    status_code = 404
    code = "not_found"


class RegistrationClosed(RegistrationError):
    status_code = 400
    code = "closed"


class AlreadyRegistered(RegistrationError):
    status_code = 409
    code = "already"


class AlreadyCancelled(RegistrationError):
    status_code = 409
    code = "already_cancelled"


def log_event(db: Session, registration_id: int, action: str) -> None:
    """Второе изменение операции. В тесте подменяется на падающую функцию."""
    db.add(RegistrationEvent(registration_id=registration_id, action=action))
    db.flush()


def register(user_id: int, activity_id: int) -> int:
    with SessionLocal() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        try:
            activity = db.get(Activity, activity_id)
            if activity is None or activity.is_archived:
                raise ActivityNotFound
            if not registration_open(activity):
                raise RegistrationClosed

            found = db.scalar(
                select(Registration).where(
                    Registration.user_id == user_id,
                    Registration.activity_id == activity_id,
                )
            )
            if found is None:
                found = Registration(
                    user_id=user_id, activity_id=activity_id, status="active"
                )
                db.add(found)
                db.flush()
            elif found.status == "cancelled":
                found.status = "active"
                found.updated_at = utcnow()
                db.flush()
            else:
                raise AlreadyRegistered

            log_event(db, found.id, "registered")
            db.commit()
            return found.id
        except Exception:
            db.rollback()
            raise


def cancel(user_id: int, registration_id: int, *, is_admin: bool = False) -> int:
    with SessionLocal() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        try:
            found = db.get(Registration, registration_id)
            # Чужой объект намеренно не отличаем от несуществующего: 404.
            if found is None or (not is_admin and found.user_id != user_id):
                raise RegistrationNotFound
            if found.status != "active":
                raise AlreadyCancelled
            found.status = "cancelled"
            found.updated_at = utcnow()
            db.flush()
            log_event(db, found.id, "cancelled")
            db.commit()
            return found.activity_id
        except Exception:
            db.rollback()
            raise