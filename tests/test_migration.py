from sqlalchemy import create_engine

from app.db import apply_migrations
from app.models import utcnow


def test_migration_keeps_existing_rows(tmp_path):
    database = tmp_path / "old.db"
    engine = create_engine(f"sqlite:///{database}")

    applied = apply_migrations(engine, up_to="001_init")
    assert applied == ["001_init"]

    now = utcnow().isoformat(" ")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO users(email, password_hash, name, role, is_active, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ("old@example.org", "hash", "Старый человек", "user", 1, now),
        )
        for title in ("Старое первое", "Старое второе"):
            connection.exec_driver_sql(
                "INSERT INTO activities(title, description, starts_at,"
                " duration_minutes, room_url, is_archived, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (title, "", now, 60, "", 0, now, now),
            )

    applied = apply_migrations(engine)
    assert applied == ["002_add_format"]
    assert apply_migrations(engine) == []

    with engine.connect() as connection:
        users = connection.exec_driver_sql("SELECT COUNT(*) FROM users").scalar()
        activities = connection.exec_driver_sql(
            "SELECT title, format FROM activities ORDER BY id"
        ).fetchall()
        columns = {
            row[1]
            for row in connection.exec_driver_sql("PRAGMA table_info(activities)")
        }

    assert users == 1
    assert activities == [("Старое первое", "online"), ("Старое второе", "online")]
    assert "format" in columns