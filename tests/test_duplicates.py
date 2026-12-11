from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Registration, RegistrationEvent
from app.registration import (
    AlreadyRegistered,
    cancel,
    register,
)


def counts() -> tuple[int, int]:
    with SessionLocal() as db:
        return (
            db.scalar(select(func.count(Registration.id))),
            db.scalar(select(func.count(RegistrationEvent.id))),
        )


def test_repeated_request_does_not_create_duplicate(make_user, make_activity):
    user = make_user()
    activity = make_activity()

    register(user.id, activity.id)
    with pytest.raises(AlreadyRegistered):
        register(user.id, activity.id)

    assert counts() == (1, 1)


def test_two_parallel_requests_create_one_registration(make_user, make_activity):
    user = make_user()
    activity = make_activity()

    def worker() -> str:
        try:
            register(user.id, activity.id)
            return "ok"
        except AlreadyRegistered:
            return "already"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker(), range(2)))

    assert sorted(results) == ["already", "ok"]
    assert counts() == (1, 1)


def test_register_after_cancel_reuses_one_row(make_user, make_activity):
    user = make_user()
    activity = make_activity()

    first_id = register(user.id, activity.id)
    cancel(user.id, first_id)
    second_id = register(user.id, activity.id)

    assert first_id == second_id
    with SessionLocal() as db:
        row = db.get(Registration, first_id)
        assert row.status == "active"
        actions = [
            event.action
            for event in db.scalars(
                select(RegistrationEvent).order_by(RegistrationEvent.id)
            )
        ]
        assert actions == ["registered", "cancelled", "registered"]