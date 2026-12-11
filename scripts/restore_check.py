"""Проверить копию: развернуть в отдельный файл и сравнить данные.

Запуск: python scripts/restore_check.py backups/lk_....db --to restored.db
Выход 0 — данные совпали, 1 — есть расхождения.
"""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
from pathlib import Path

TABLES = (
    "users",
    "sessions",
    "activities",
    "registrations",
    "registration_events",
)


def restore_db(source: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(target))
    try:
        with dst:
            src.backup(dst)
    finally:
        src.close()
        dst.close()
    return target


def table_digest(path: Path, table: str) -> tuple[int, str]:
    connection = sqlite3.connect(str(path))
    try:
        rows = connection.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
    finally:
        connection.close()
    payload = repr(rows).encode("utf-8")
    return len(rows), hashlib.sha256(payload).hexdigest()


def compare(source: Path, restored: Path) -> list[str]:
    problems: list[str] = []
    for table in TABLES:
        count_a, digest_a = table_digest(source, table)
        count_b, digest_b = table_digest(restored, table)
        if count_a != count_b or digest_a != digest_b:
            problems.append(
                f"{table}: было {count_a}, стало {count_b}; "
                f"хеши {'совпали' if digest_a == digest_b else 'разные'}"
            )
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка восстановления копии")
    parser.add_argument("backup", type=Path, help="файл резервной копии")
    parser.add_argument("--to", type=Path, default=Path("restored.db"))
    args = parser.parse_args()

    target = restore_db(args.backup, args.to)
    connection = sqlite3.connect(str(target))
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        connection.close()
    problems = compare(args.backup, target)

    print(f"Восстановлено в: {target}")
    print(f"integrity_check: {integrity}")
    if integrity != "ok":
        problems.insert(0, "integrity_check не ok")
    if problems:
        print("РАСХОЖДЕНИЯ:")
        for problem in problems:
            print(" -", problem)
        raise SystemExit(1)
    print("PASS: число строк и данные совпали по всем таблицам.")


if __name__ == "__main__":
    main()