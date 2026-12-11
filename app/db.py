"""Подключение к SQLite и применение SQL-миграций."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import ROOT, settings
from .models import utcnow

MIGRATIONS = ROOT / "migrations"

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False, "timeout": 10},
    future=True,
    hide_parameters=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record) -> None:
    """Внешние ключи, WAL и ожидание чужого замка вместо мгновенной ошибки."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("PRAGMA busy_timeout = 10000")
    cursor.close()


def _statements(sql: str) -> Iterator[str]:
    """Разбить файл миграции на команды. Комментарии `--` выбрасываем."""
    body = "\n".join(
        line for line in sql.splitlines() if not line.lstrip().startswith("--")
    )
    for part in body.split(";"):
        if part.strip():
            yield part.strip()


def apply_migrations(engine_, up_to: str | None = None) -> list[str]:
    """Применить недостающие миграции по порядку. Возвращает список версий."""
    applied_now: list[str] = []
    with engine_.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, applied_at DATETIME NOT NULL)"
        )
        done = {
            row[0]
            for row in connection.exec_driver_sql(
                "SELECT version FROM schema_migrations"
            )
        }
        for path in sorted(MIGRATIONS.glob("*.sql")):
            version = path.stem
            if version in done:
                continue
            if up_to is not None and version > up_to:
                break
            for statement in _statements(path.read_text(encoding="utf-8")):
                connection.exec_driver_sql(statement)
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, utcnow().isoformat(" ")),
            )
            applied_now.append(version)
    return applied_now


def init_db() -> None:
    apply_migrations(engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()