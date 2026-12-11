"""Пароли, токены и лимиты. Пароль хранится только хешем Argon2id."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError

from .config import settings

_hasher = PasswordHasher()
# Хеш-заглушка: на несуществующем логине всё равно тратим время на проверку,
# чтобы по скорости ответа нельзя было узнать, есть такой человек или нет.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str) -> bool:
    try:
        return _hasher.verify(stored, password)
    except (VerifyMismatchError, VerificationError):
        return False


def dummy_verify(password: str) -> None:
    try:
        _hasher.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError):
        pass


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """В базе лежит хеш токена: украденная база не даёт войти по кукам."""
    return hashlib.sha256(token.encode()).hexdigest()


def same_origin(request) -> bool:
    """Запрос с чужой страницы не должен менять данные."""
    site = request.headers.get("sec-fetch-site", "")
    if site and site not in ("same-origin", "none"):
        return False
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin and origin not in settings.allowed_origins:
        return False
    return True


def csrf_ok(form_token: str, expected: str) -> bool:
    return bool(form_token) and hmac.compare_digest(form_token, expected)


_attempts: dict[str, list[float]] = defaultdict(list)


def too_many_attempts(key: str, limit: int = 5, window: int = 300) -> bool:
    """Лимит попыток в памяти процесса. Для локального MVP этого достаточно."""
    now = time.time()
    hits = [t for t in _attempts[key] if now - t < window]
    _attempts[key] = hits
    if len(hits) >= limit:
        return True
    hits.append(now)
    if len(_attempts) > 10_000:
        for k, values in list(_attempts.items()):
            if not values or now - values[-1] > 86400:
                _attempts.pop(k, None)
    return False


def reset_attempts() -> None:
    """Только для тестов: лимит не должен мешать прогону."""
    _attempts.clear()