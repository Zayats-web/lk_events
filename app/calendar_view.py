"""Сетка календаря на месяц. В базе UTC, на экране — московское время."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone

from .models import MSK, as_msk

MONTHS = (
    "январь", "февраль", "март", "апрель", "май", "июнь",
    "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
)
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def parse_month(raw: str, today: date) -> tuple[int, int]:
    try:
        year, month = (int(x) for x in raw.split("-"))
        date(year, month, 1)
        return year, month
    except (ValueError, TypeError):
        return today.year, today.month


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Границы месяца в UTC без пояса — в таком виде они лежат в базе."""
    start = datetime(year, month, 1, tzinfo=MSK)
    end = datetime(year + 1, 1, 1, tzinfo=MSK) if month == 12 else datetime(
        year, month + 1, 1, tzinfo=MSK
    )
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        end.astimezone(timezone.utc).replace(tzinfo=None),
    )


def prev_next(year: int, month: int) -> tuple[str, str]:
    first = date(year, month, 1)
    prev = (first - timedelta(days=1)).strftime("%Y-%m")
    nxt = (first + timedelta(days=32)).replace(day=1).strftime("%Y-%m")
    return prev, nxt


def build_weeks(year: int, month: int, activities: list, today: date) -> list[list]:
    by_day: dict[int, list] = {}
    for activity in activities:
        by_day.setdefault(as_msk(activity.starts_at).day, []).append(activity)

    weeks: list[list] = []
    for week in calendar.Calendar(firstweekday=0).monthdayscalendar(year, month):
        cells = []
        for day in week:
            if day == 0:
                cells.append(None)
                continue
            day_date = date(year, month, day)
            cells.append(
                {
                    "day": day,
                    "date": day_date,
                    "events": by_day.get(day, []),
                    "is_today": day_date == today,
                }
            )
        weeks.append(cells)
    return weeks