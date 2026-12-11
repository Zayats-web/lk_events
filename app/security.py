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
    """Запрос с чужой страницы не должен менять данные.

    Свой origin узнаём ещё и по заголовку Host: приложение может быть
    запущено не на 8000-м порту, и зашитый список адресов тогда ложно
    отбивал бы собственные формы.
    """
    site = request.headers.get("sec-fetch-site", "")
    if site and site not in ("same-origin", "none"):
        return False
    origin = (request.headers.get("origin") or "").rstrip("/")
    if not origin:
        return True
    if origin in settings.allowed_origins:
        return True
    host = (request.headers.get("host") or "").lower().rstrip("/")
    return bool(host) and origin in (f"http://{host}", f"https://{host}")


def csrf_ok(form_token: str, expected: str) -> bool:
    return bool(form_token) and hmac.compare_digest(form_token, expected)


_attempts: dict[str, list[float]] = defaultdict(list)


def rate_limited(key: str, limit: int = 5, window: int = 300) -> bool:
    """Пора ли блокировать. Считаем только неудачные попытки."""
    now = time.time()
    hits = [t for t in _attempts[key] if now - t < window]
    _attempts[key] = hits
    return len(hits) >= limit


def record_failure(key: str, window: int = 300) -> None:
    """Записать неудачную попытку. Успешный вход сюда не попадает."""
    now = time.time()
    hits = [t for t in _attempts[key] if now - t < window]
    hits.append(now)
    _attempts[key] = hits
    if len(_attempts) > 10_000:
        for k, values in list(_attempts.items()):
            if not values or now - values[-1] > 86400:
                _attempts.pop(k, None)


def reset_attempts() -> None:
    """Только для тестов: лимит не должен мешать прогону."""
    _attempts.clear()