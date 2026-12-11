import pytest
from sqlalchemy import select

import app.registration as registration_module
from app.db import SessionLocal
from app.models import Registration, RegistrationEvent
from app.registration import register


def test_success_writes_registration_and_event(make_user, make_activity):
    user = make_user()
    activity = make_activity()

    register(user.id, activity.id)

    with SessionLocal() as db:
        row = db.scalar(select(Registration))
        assert row is not None and row.status == "active"
        events = db.scalars(select(RegistrationEvent)).all()
        assert [event.action for event in events] == ["registered"]


def test_error_between_changes_rolls_back_both(monkeypatch, make_user, make_activity):
    user = make_user()
    activity = make_activity()

    def boom(*_args, **_kwargs):
        raise RuntimeError("искусственная ошибка между изменениями")

    monkeypatch.setattr(registration_module, "log_event", boom)

    with pytest.raises(RuntimeError):
        register(user.id, activity.id)

    with SessionLocal() as db:
        assert db.scalar(select(Registration)) is None
        assert db.scalar(select(RegistrationEvent)) is None