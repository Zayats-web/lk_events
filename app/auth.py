"""Вход, выход и проверка роли на каждом запросе."""
from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User, UserSession, utcnow
from .security import csrf_ok, new_token, same_origin, token_hash

SESSION_COOKIE = "lk_session"


def current_session_row(request: Request, db: Session) -> UserSession | None:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    row = db.scalar(
        select(UserSession).where(UserSession.token_hash == token_hash(raw))
    )
    if row is None or row.revoked_at is not None:
        return None
    if row.expires_at <= utcnow():
        row.revoked_at = utcnow()
        db.commit()
        return None
    return row


def current_user(request: Request, db: Session) -> User | None:
    row = current_session_row(request, db)
    if row is None:
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        return None
    return user


def start_session(db: Session, user: User, response: Response) -> str:
    """Создать сессию и поставить куку. Возвращает CSRF-токен для формы."""
    token = new_token()
    csrf = new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=token_hash(token),
            csrf_token=csrf,
            expires_at=utcnow() + timedelta(days=settings.session_days),
        )
    )
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
    )
    return csrf


def end_session(request: Request, db: Session, response: Response) -> None:
    row = current_session_row(request, db)
    if row is not None:
        row.revoked_at = utcnow()
        db.commit()
    response.delete_cookie(SESSION_COOKIE)


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = current_user(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Нужно войти")
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Нет прав")
    return user


async def csrf_valid(request: Request, db: Session) -> bool:
    """Проверка источника и CSRF-токена для изменяющих запросов."""
    if not same_origin(request):
        return False
    row = current_session_row(request, db)
    if row is None:
        return False
    form = await request.form()
    return csrf_ok(str(form.get("csrf_token") or ""), row.csrf_token)