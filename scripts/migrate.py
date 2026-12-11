"""Применить миграции к базе из .env: python scripts/migrate.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import apply_migrations, engine  # noqa: E402


if __name__ == "__main__":
    applied = apply_migrations(engine)
    print("Применено:", ", ".join(applied) if applied else "нечего, схема актуальна")