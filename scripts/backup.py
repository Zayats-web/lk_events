"""Снимок базы SQLite: python scripts/backup.py [--out backups/file.db]"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def database_path() -> Path:
    from app.config import settings
    from sqlalchemy.engine import make_url

    raw = make_url(settings.database_url).database or "lk_mvp.db"
    path = Path(raw)
    return path if path.is_absolute() else (ROOT / path).resolve()


def backup_db(source: Path, target: Path) -> Path:
    """Согласованный снимок через Backup API, а не копирование файла."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(target))
    try:
        with dst:
            src.backup(dst)
    finally:
        src.close()
        dst.close()
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Резервная копия базы")
    parser.add_argument("--db", type=Path, default=None, help="исходная база")
    parser.add_argument("--out", type=Path, default=None, help="куда сохранить")
    args = parser.parse_args()

    source = args.db or database_path()
    if not source.exists():
        raise SystemExit(f"База не найдена: {source}")
    target = args.out or ROOT / "backups" / (
        f"lk_{datetime.now():%Y%m%d_%H%M%S}.db"
    )
    backup_db(source, target)
    print(f"Копия: {target}")


if __name__ == "__main__":
    main()