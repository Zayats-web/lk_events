"""Проверка формы мероприятия. Возвращает данные и список понятных ошибок."""
from __future__ import annotations

from datetime import datetime, timezone

from .models import MSK, utcnow

TITLE_MIN, TITLE_MAX = 1, 120
DESC_MAX = 2000
DURATION_MIN, DURATION_MAX = 15, 480
LOCATION_MAX = 500


def parse_activity_form(form) -> tuple[dict, list[str]]:
    errors: list[str] = []

    title = (form.get("title") or "").strip()
    if not (TITLE_MIN <= len(title) <= TITLE_MAX):
        errors.append("Название: от 1 до 120 символов.")

    description = (form.get("description") or "").strip()
    if len(description) > DESC_MAX:
        errors.append("Описание: не больше 2000 символов.")

    starts_raw = (form.get("starts_at") or "").strip()
    starts_utc: datetime | None = None
    try:
        starts_local = datetime.strptime(starts_raw, "%Y-%m-%dT%H:%M")
    except ValueError:
        errors.append("Дата и время: формат ГГГГ-ММ-ДДTЧЧ:ММ.")
    else:
        starts_utc = (
            starts_local.replace(tzinfo=MSK)
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
        )
        if starts_utc <= utcnow():
            errors.append("Дата начала должна быть в будущем.")

    duration_raw = (form.get("duration_minutes") or "90").strip()
    try:
        duration = int(duration_raw)
    except ValueError:
        duration = 0
    if not (DURATION_MIN <= duration <= DURATION_MAX):
        errors.append("Длительность: целое число от 15 до 480 минут.")

    fmt = (form.get("format") or "online").strip()
    if fmt not in ("online", "offline"):
        errors.append("Формат: онлайн или офлайн.")
        fmt = "online"

    seats_raw = (form.get("seats") or "").strip()
    seats: int | None = None
    if seats_raw:
        try:
            seats = int(seats_raw)
        except ValueError:
            seats = 0
        if seats is None or seats <= 0:
            errors.append("Мест: целое число больше нуля или пусто.")
            seats = None

    room_url = (form.get("room_url") or "").strip()
    if not room_url:
        errors.append("Ссылка или адрес: поле обязательно.")
    elif len(room_url) > LOCATION_MAX:
        errors.append("Ссылка или адрес: не больше 500 символов.")
    elif fmt == "online" and not room_url.startswith(("http://", "https://")):
        errors.append("Для онлайн-формата нужна ссылка http:// или https://.")

    data = {
        "title": title,
        "description": description,
        "starts_at": starts_utc,
        "duration_minutes": duration,
        "format": fmt,
        "seats": seats,
        "room_url": room_url,
    }
    return data, errors