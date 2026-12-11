from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.engine import make_url

from app.config import settings
from app.db import SessionLocal
from app.models import Activity
from scripts.backup import backup_db
from scripts.restore_check import TABLES, compare, restore_db, table_digest


def test_backup_can_be_restored_and_matches(make_user, make_activity, tmp_path):
    make_user(email="anna@example.org")
    make_activity(title="До копии")

    source = Path(make_url(settings.database_url).database)
    backup = tmp_path / "backup.db"
    backup_db(source, backup)

    before = {table: table_digest(backup, table) for table in TABLES}
    assert before["activities"][0] == 1

    # Портил уже после снимка: восстановление должно вернуть состояние «до».
    with SessionLocal() as db:
        db.execute(delete(Activity))
        db.commit()

    restored = tmp_path / "restored.db"
    restore_db(backup, restored)

    assert compare(backup, restored) == []
    assert table_digest(restored, "activities") == before["activities"]

    with SessionLocal() as db:
        assert db.query(Activity).count() == 0  # рабочая база испорчена
    import sqlite3

    connection = sqlite3.connect(restored)
    try:
        titles = connection.execute("SELECT title FROM activities").fetchall()
    finally:
        connection.close()
    assert titles == [("До копии",)]