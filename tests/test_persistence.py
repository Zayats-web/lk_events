import sqlite3

from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import settings
from app.db import SessionLocal, engine
from app.models import Activity


def test_activity_survives_engine_restart(make_activity):
    created = make_activity(title="Живучая запись")

    engine.dispose()

    with SessionLocal() as db:
        found = db.scalar(select(Activity).where(Activity.title == "Живучая запись"))
        assert found is not None
        assert found.id == created.id


def test_data_is_in_file_not_in_memory(make_activity):
    make_activity(title="Лежит в файле")
    database = make_url(settings.database_url).database

    connection = sqlite3.connect(database)
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM activities WHERE title = ?", ("Лежит в файле",)
        ).fetchone()[0]
    finally:
        connection.close()

    assert count == 1