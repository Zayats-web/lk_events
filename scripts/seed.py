"""Вымышленные люди и мероприятия для демонстрации.

Запуск: python scripts/seed.py
Скрипт можно запускать повторно: пользователи находятся по email,
мероприятия не дублируются, если они уже есть.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import MSK, Activity, Registration, RegistrationEvent, User  # noqa: E402
from app.security import hash_password  # noqa: E402

USERS = [
    ("anna@example.org", "user12345", "Анна Петрова", "user"),
    ("boris@example.org", "user12345", "Борис Соколов", "user"),
    ("olga@example.org", "admin12345", "Ольга Смирнова", "admin"),
]

# (смещение в днях, час МСК, длительность, название, формат, мест,
#  ссылка или адрес, описание)
ACTIVITIES = [
    (-3, 19, 90, "Нейросети в работе: разбор инструментов", "online", 100,
     "https://example.org/live/neuro",
     "Практический разбор: где нейросети экономят время, а где мешают."),
    (1, 19, 90, "Excel и таблицы: сводные без боли", "online", 80,
     "https://example.org/live/excel",
     "Собираем отчёт из выгрузки за пятнадцать минут."),
    (3, 18, 60, "Введение в Python: первая программа", "online", 120,
     "https://example.org/live/python",
     "Переменные, условия, цикл — на живом примере."),
    (5, 20, 120, "Разбор резюме и портфолио", "offline", 20,
     "Москва, ул. Примерная, 1",
     "Очная встреча в учебном центре, нужна регистрация."),
    (8, 19, 90, "SQL для аналитика: JOIN на практике", "online", 60,
     "https://example.org/live/sql",
     "Три таблицы, один отчёт, разбор типичных ошибок."),
    (12, 19, 90, "Как устроен Git и зачем ветки", "online", 100,
     "https://example.org/live/git",
     "Коммиты, ветки, pull request — без магии."),
    (18, 18, 120, "Мини-хакатон: собираем календарь", "offline", 30,
     "Москва, ул. Примерная, 1",
     "Командная работа над учебным проектом."),
    (25, 19, 90, "Безопасность веб-приложений: основы", "online", 150,
     "https://example.org/live/security",
     "Пароли, сессии, права доступа и типовые ошибки."),
    (-20, 19, 60, "Прошедший вебинар: вводный урок", "online", None,
     "https://example.org/live/intro",
     "Оставлен в базе как история."),
]


def local_to_utc(days: int, hour: int, minute: int = 0) -> datetime:
    day = datetime.now(MSK).date() + timedelta(days=days)
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=MSK)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def ensure_user(db, email: str, password: str, name: str, role: str) -> User:
    found = db.scalar(select(User).where(User.email == email))
    if found is not None:
        return found
    found = User(
        email=email,
        password_hash=hash_password(password),
        name=name,
        role=role,
    )
    db.add(found)
    db.commit()
    return found


def main() -> None:
    init_db()
    with SessionLocal() as db:
        users = {email: ensure_user(db, email, password, name, role)
                 for email, password, name, role in USERS}

        if db.scalar(select(Activity.id).limit(1)) is None:
            created: list[Activity] = []
            for days, hour, duration, title, fmt, seats, room_url, description in ACTIVITIES:
                activity = Activity(
                    title=title,
                    description=description,
                    starts_at=local_to_utc(days, hour),
                    duration_minutes=duration,
                    format=fmt,
                    seats=seats,
                    room_url=room_url,
                    is_archived=False,
                )
                db.add(activity)
                created.append(activity)
            db.commit()
            for activity in created:
                db.refresh(activity)
            print(f"Создано мероприятий: {len(created)}")
        else:
            print("Мероприятия уже есть, новые не добавляю.")

        # Демо-данные, заведённые до правила «ссылка или адрес»: заполняем
        # пустые места, чтобы старые мероприятия проходили проверку формы.
        updated = 0
        for _, _, _, title, _, _, room_url, _ in ACTIVITIES:
            old = db.scalar(
                select(Activity).where(
                    Activity.title == title, Activity.room_url == ""
                )
            )
            if old is not None:
                old.room_url = room_url
                updated += 1
        if updated:
            db.commit()
            print(f"Заполнено ссылок/адресов: {updated}")

        # Анна записана на ближайшее будущее мероприятие — так на демо
        # сразу видно состояние «Вы записаны».
        upcoming = db.scalar(
            select(Activity)
            .where(Activity.starts_at > local_to_utc(0, 0))
            .order_by(Activity.starts_at)
            .limit(1)
        )
        anna = users["anna@example.org"]
        if upcoming is not None:
            exists = db.scalar(
                select(Registration).where(
                    Registration.user_id == anna.id,
                    Registration.activity_id == upcoming.id,
                )
            )
            if exists is None:
                registration = Registration(
                    user_id=anna.id, activity_id=upcoming.id, status="active"
                )
                db.add(registration)
                db.flush()
                db.add(
                    RegistrationEvent(
                        registration_id=registration.id, action="registered"
                    )
                )
                db.commit()
                print(f"Анна записана: {upcoming.title}")

    print("\nДемо-доступы:")
    for email, password, name, role in USERS:
        print(f"  {role:5} {email:22} {password:12} {name}")


if __name__ == "__main__":
    main()