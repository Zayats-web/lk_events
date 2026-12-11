from datetime import date, timedelta

from app.calendar_view import build_weeks, parse_month
from app.models import Activity, as_msk, utcnow


def test_activity_is_placed_in_its_month_day():
    starts_at = utcnow() + timedelta(days=1)
    activity = Activity(
        id=1,
        title="В сетке",
        starts_at=starts_at,
        duration_minutes=60,
        format="online",
    )
    local = as_msk(starts_at)

    weeks = build_weeks(local.year, local.month, [activity], local.date())
    found = [
        cell
        for week in weeks
        for cell in week
        if cell is not None and any(item is activity for item in cell["events"])
    ]

    assert len(found) == 1
    assert found[0]["day"] == local.day
    assert found[0]["is_today"] is True


def test_bad_month_falls_back_to_today():
    today = date(2026, 12, 11)
    assert parse_month("не-месяц", today) == (2026, 12)
    assert parse_month("2027-03", today) == (2027, 3)