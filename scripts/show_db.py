"""Показать базу без правок: python scripts/show_db.py [--table activities] [--limit 10]

Соединение открывается только для чтения (`mode=ro`), поэтому случайно
изменить или удалить данные этой командой нельзя.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy.engine import make_url  # noqa: E402

from app.config import settings  # noqa: E402


def database_path(raw: str | None) -> Path:
    if raw:
        path = Path(raw)
    else:
        database = make_url(settings.database_url).database or "lk_mvp.db"
        path = Path(database)
    return path if path.is_absolute() else (ROOT / path).resolve()


# Это не показываем даже локально: хеши паролей и токенов не помогают
# смотреть данные, а в терминале и на скриншоте им делать нечего.
SENSITIVE = {"password_hash", "token_hash", "csrf_token"}


def short(value, limit: int = 60) -> str:
    if value is None:
        return ""
    text = str(value)
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def cell(column: str, value) -> str:
    if column in SENSITIVE:
        return "***"
    return short(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Показать таблицы базы (только чтение)")
    parser.add_argument("--db", default=None, help="путь к файлу базы")
    parser.add_argument("--table", default=None, help="показать одну таблицу")
    parser.add_argument(
        "--limit", type=int, default=10, help="сколько строк показать (по умолчанию 10)"
    )
    args = parser.parse_args()

    path = database_path(args.db)
    if not path.exists():
        raise SystemExit(f"База не найдена: {path}")

    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master"
                " WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                " ORDER BY name"
            )
        ]
        if not tables:
            print("База пустая: таблиц пока нет. Запустите scripts/migrate.py")
            return

        print(f"База: {path}")
        print("\nТаблицы и число строк:")
        counts = {}
        for table in tables:
            counts[table] = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            print(f"  {table:22} {counts[table]}")

        chosen = [args.table] if args.table else tables
        for table in chosen:
            if table not in tables:
                print(f"\nНет таблицы {table!r}. Есть: {', '.join(tables)}")
                continue
            columns = [
                row[1] for row in connection.execute(f"PRAGMA table_info({table})")
            ]
            rows = connection.execute(
                f"SELECT * FROM {table} LIMIT ?", (max(1, args.limit),)
            ).fetchall()
            print(f"\n== {table}: показано {len(rows)} из {counts[table]} ==")
            print(" | ".join(columns))
            print("-" * 60)
            for row in rows:
                print(" | ".join(cell(column, row[column]) for column in columns))

        print(
            "\nДругая таблица: python scripts/show_db.py --table registrations --limit 20"
        )
    finally:
        connection.close()


if __name__ == "__main__":
    main()