"""Сборка приложения и маршруты."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import auth
from .calendar_view import (
    MONTHS,
    WEEKDAYS,
    build_weeks,
    month_bounds,
    parse_month,
    prev_next,
)
from .config import ROOT, settings
from .db import get_db, init_db
from .models import MSK, Activity, Registration, User, as_msk, utcnow
from .registration import (
    RegistrationError,
    RegistrationNotFound,
    cancel as cancel_service,
    register as register_service,
    registration_open,
)
from .security import (
    dummy_verify,
    rate_limited,
    record_failure,
    same_origin,
    verify_password,
)
from .validation import parse_activity_form


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="ЛК активностей", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")
templates.env.filters["dt"] = lambda value, fmt="%d.%m.%Y %H:%M": as_msk(value).strftime(fmt)
templates.env.globals["format_label"] = {"online": "Онлайн", "offline": "Офлайн"}.get
templates.env.globals["WEEKDAYS"] = WEEKDAYS
templates.env.globals["registration_open"] = registration_open

NOTICES = {
    "registered": "Вы записаны на мероприятие.",
    "cancelled": "Запись отменена.",
    "already": "Вы уже записаны на это мероприятие.",
    "already_cancelled": "Запись уже отменена.",
    "closed": "Запись на это мероприятие закрыта: оно прошло или скрыто.",
    "not_found": "Мероприятие не найдено.",
    "error": "Не получилось. Попробуйте ещё раз.",
    "created": "Мероприятие создано.",
    "updated": "Изменения сохранены.",
    "archived": "Мероприятие скрыто из календаря.",
    "restored": "Мероприятие снова видно в календаре.",
}


def render(
    request: Request,
    name: str,
    user: User | None = None,
    csrf: str = "",
    status_code: int = 200,
    **context,
):
    return templates.TemplateResponse(
        request,
        name,
        {"request": request, "user": user, "csrf": csrf, **context},
        status_code=status_code,
    )


def login_redirect(request: Request) -> RedirectResponse:
    return RedirectResponse(f"/login?next={request.url.path}", status_code=303)


def csrf_of(request: Request, db: Session) -> str:
    row = auth.current_session_row(request, db)
    return row.csrf_token if row else ""


def safe_next(value: str) -> str:
    value = (value or "").strip()
    if value.startswith("/") and not value.startswith("//"):
        return value
    return "/calendar"


def notice_from(request: Request) -> str:
    return NOTICES.get(request.query_params.get("notice", ""), "")


def require_admin_action(request: Request, db: Session) -> User:
    user = auth.current_user(request, db)
    if user is None:
        raise StarletteHTTPException(status_code=401, detail="Нужно войти")
    if user.role != "admin":
        raise StarletteHTTPException(status_code=403, detail="Нет прав")
    return user


def activity_form_values(form) -> dict:
    return {
        "title": form.get("title", ""),
        "description": form.get("description", ""),
        "starts_at": form.get("starts_at", ""),
        "duration_minutes": form.get("duration_minutes", "90"),
        "format": form.get("format", "online"),
        "seats": form.get("seats", ""),
        "room_url": form.get("room_url", ""),
    }


def values_from_activity(activity: Activity) -> dict:
    return {
        "title": activity.title,
        "description": activity.description,
        "starts_at": as_msk(activity.starts_at).strftime("%Y-%m-%dT%H:%M"),
        "duration_minutes": activity.duration_minutes,
        "format": activity.format,
        "seats": activity.seats or "",
        "room_url": activity.room_url,
    }


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code in (401, 403, 404):
        return render(
            request,
            "error.html",
            status_code=exc.status_code,
            message=str(exc.detail),
            code=exc.status_code,
        )
    return render(request, "error.html", status_code=exc.status_code, message="Ошибка", code=exc.status_code)


# ---------- вход ----------


@app.get("/")
def root(request: Request, db: Session = Depends(get_db)):
    if auth.current_user(request, db) is None:
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse("/calendar", status_code=303)


@app.get("/login")
def login_page(request: Request, next: str = "", db: Session = Depends(get_db)):
    if auth.current_user(request, db) is not None:
        return RedirectResponse("/calendar", status_code=303)
    return render(
        request,
        "login.html",
        next=safe_next(next),
        demo_mode=settings.demo_mode,
    )


@app.post("/login")
async def login_submit(request: Request, db: Session = Depends(get_db)):
    if not same_origin(request):
        return render(
            request, "login.html", status_code=403, error="Запрос пришёл с чужой страницы."
        )
    form = await request.form()
    email = (form.get("email") or "").strip().lower()[:320]
    password = form.get("password") or ""
    nxt = safe_next(str(form.get("next") or ""))

    ip = request.client.host if request.client else "unknown"
    if rate_limited(f"login:{ip}:{email}", limit=5, window=300):
        return render(
            request,
            "login.html",
            status_code=429,
            error="Слишком много попыток. Подождите пять минут.",
            next=nxt,
            email=email,
            demo_mode=settings.demo_mode,
        )

    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        dummy_verify(password)
        ok = False
    else:
        ok = verify_password(password, user.password_hash)

    if not ok:
        record_failure(f"login:{ip}:{email}")
        return render(
            request,
            "login.html",
            status_code=401,
            error="Неверный email или пароль.",
            next=nxt,
            email=email,
            demo_mode=settings.demo_mode,
        )

    response = RedirectResponse(nxt, status_code=303)
    auth.start_session(db, user, response)
    return response


@app.post("/logout")
async def logout(request: Request, db: Session = Depends(get_db)):
    if auth.current_user(request, db) is None:
        return RedirectResponse("/login", status_code=303)
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    response = RedirectResponse("/login", status_code=303)
    auth.end_session(request, db, response)
    return response


# ---------- календарь ----------


@app.get("/calendar")
def calendar_page(request: Request, month: str = "", db: Session = Depends(get_db)):
    user = auth.current_user(request, db)
    if user is None:
        return login_redirect(request)

    today_local = as_msk(utcnow()).date()
    year, month_num = parse_month(month, today_local)
    start, end = month_bounds(year, month_num)
    prev_month, next_month = prev_next(year, month_num)

    activities = db.scalars(
        select(Activity)
        .where(
            Activity.is_archived.is_(False),
            Activity.starts_at >= start,
            Activity.starts_at < end,
        )
        .order_by(Activity.starts_at)
    ).all()
    regs = {
        row.activity_id: row
        for row in db.scalars(
            select(Registration).where(Registration.user_id == user.id)
        )
    }
    upcoming = db.scalars(
        select(Activity)
        .where(
            Activity.is_archived.is_(False),
            # Час после начала запись ещё открыта — такие события тоже
            # показываем в «Ближайших», иначе кнопку негде нажать.
            Activity.starts_at >= utcnow() - timedelta(minutes=60),
        )
        .order_by(Activity.starts_at)
        .limit(8)
    ).all()
    return render(
        request,
        "calendar.html",
        user,
        csrf_of(request, db),
        weeks=build_weeks(year, month_num, activities, today_local),
        month_title=f"{MONTHS[month_num - 1]} {year}",
        prev_month=prev_month,
        next_month=next_month,
        month=f"{year:04d}-{month_num:02d}",
        upcoming=upcoming,
        regs=regs,
        now=utcnow(),
        notice=notice_from(request),
    )


@app.post("/activities/{activity_id}/register")
async def register_activity(
    activity_id: int, request: Request, db: Session = Depends(get_db)
):
    user = auth.current_user(request, db)
    if user is None:
        raise StarletteHTTPException(status_code=401, detail="Нужно войти")
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    form = await request.form()
    month = str(form.get("month") or "")
    try:
        register_service(user.id, activity_id)
        code = "registered"
    except RegistrationError as exc:
        code = exc.code
    query = urlencode({k: v for k, v in {"month": month, "notice": code}.items() if v})
    return RedirectResponse(f"/calendar?{query}", status_code=303)


@app.post("/registrations/{registration_id}/cancel")
async def cancel_registration(
    registration_id: int, request: Request, db: Session = Depends(get_db)
):
    user = auth.current_user(request, db)
    if user is None:
        raise StarletteHTTPException(status_code=401, detail="Нужно войти")
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    form = await request.form()
    month = str(form.get("month") or "")
    back = str(form.get("back") or "")
    try:
        cancel_service(user.id, registration_id, is_admin=(user.role == "admin"))
        code = "cancelled"
    except RegistrationNotFound:
        # Чужой объект не отличаем от несуществующего — единый ответ 404.
        raise StarletteHTTPException(status_code=404, detail="Запись не найдена")
    except RegistrationError as exc:
        code = exc.code
    if back == "admin":
        return RedirectResponse(
            f"/admin/registrations?{urlencode({'notice': code})}", status_code=303
        )
    query = urlencode({k: v for k, v in {"month": month, "notice": code}.items() if v})
    return RedirectResponse(f"/calendar?{query}", status_code=303)


# ---------- админка мероприятий ----------


@app.get("/admin/activities")
def admin_activities(request: Request, db: Session = Depends(get_db)):
    user = auth.current_user(request, db)
    if user is None:
        return login_redirect(request)
    if user.role != "admin":
        return render(
            request,
            "error.html",
            user,
            status_code=403,
            code=403,
            message="Раздел доступен только организатору.",
        )
    activities = db.scalars(select(Activity).order_by(Activity.starts_at.desc())).all()
    counts = dict(
        db.execute(
            select(Registration.activity_id, func.count(Registration.id))
            .where(Registration.status == "active")
            .group_by(Registration.activity_id)
        ).all()
    )
    return render(
        request,
        "admin_activities.html",
        user,
        csrf_of(request, db),
        activities=activities,
        counts=counts,
        now=utcnow(),
        notice=notice_from(request),
    )


@app.get("/admin/activities/new")
def admin_activity_new(request: Request, db: Session = Depends(get_db)):
    user = auth.current_user(request, db)
    if user is None:
        return login_redirect(request)
    if user.role != "admin":
        return render(
            request, "error.html", user, status_code=403, code=403,
            message="Раздел доступен только организатору.",
        )
    tomorrow = (datetime.now(MSK) + timedelta(days=1)).replace(
        hour=19, minute=0, second=0, microsecond=0
    )
    return render(
        request,
        "activity_form.html",
        user,
        csrf_of(request, db),
        action="/admin/activities",
        values={
            "title": "",
            "description": "",
            "starts_at": tomorrow.strftime("%Y-%m-%dT%H:%M"),
            "duration_minutes": 90,
            "format": "online",
            "seats": "",
            "room_url": "",
        },
        errors=[],
        is_edit=False,
    )


@app.post("/admin/activities")
async def admin_activity_create(request: Request, db: Session = Depends(get_db)):
    user = require_admin_action(request, db)
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    form = await request.form()
    data, errors = parse_activity_form(form)
    values = activity_form_values(form)
    if errors:
        return render(
            request,
            "activity_form.html",
            user,
            csrf_of(request, db),
            action="/admin/activities",
            values=values,
            errors=errors,
            is_edit=False,
            status_code=400,
        )
    activity = Activity(**data)
    db.add(activity)
    db.commit()
    return RedirectResponse("/admin/activities?notice=created", status_code=303)


@app.get("/admin/activities/{activity_id}/edit")
def admin_activity_edit(activity_id: int, request: Request, db: Session = Depends(get_db)):
    user = auth.current_user(request, db)
    if user is None:
        return login_redirect(request)
    if user.role != "admin":
        return render(
            request, "error.html", user, status_code=403, code=403,
            message="Раздел доступен только организатору.",
        )
    activity = db.get(Activity, activity_id)
    if activity is None:
        raise StarletteHTTPException(status_code=404, detail="Мероприятие не найдено")
    return render(
        request,
        "activity_form.html",
        user,
        csrf_of(request, db),
        action=f"/admin/activities/{activity.id}",
        values=values_from_activity(activity),
        errors=[],
        is_edit=True,
        activity=activity,
    )


@app.post("/admin/activities/{activity_id}")
async def admin_activity_update(
    activity_id: int, request: Request, db: Session = Depends(get_db)
):
    user = require_admin_action(request, db)
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    activity = db.get(Activity, activity_id)
    if activity is None:
        raise StarletteHTTPException(status_code=404, detail="Мероприятие не найдено")
    form = await request.form()
    data, errors = parse_activity_form(form)
    values = activity_form_values(form)
    if errors:
        return render(
            request,
            "activity_form.html",
            user,
            csrf_of(request, db),
            action=f"/admin/activities/{activity.id}",
            values=values,
            errors=errors,
            is_edit=True,
            activity=activity,
            status_code=400,
        )
    for key, value in data.items():
        setattr(activity, key, value)
    db.commit()
    return RedirectResponse("/admin/activities?notice=updated", status_code=303)


@app.post("/admin/activities/{activity_id}/archive")
async def admin_activity_archive(
    activity_id: int, request: Request, db: Session = Depends(get_db)
):
    require_admin_action(request, db)
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    activity = db.get(Activity, activity_id)
    if activity is None:
        raise StarletteHTTPException(status_code=404, detail="Мероприятие не найдено")
    activity.is_archived = True
    db.commit()
    return RedirectResponse("/admin/activities?notice=archived", status_code=303)


@app.post("/admin/activities/{activity_id}/restore")
async def admin_activity_restore(
    activity_id: int, request: Request, db: Session = Depends(get_db)
):
    require_admin_action(request, db)
    if not await auth.csrf_valid(request, db):
        raise StarletteHTTPException(status_code=403, detail="Нет CSRF-токена")
    activity = db.get(Activity, activity_id)
    if activity is None:
        raise StarletteHTTPException(status_code=404, detail="Мероприятие не найдено")
    activity.is_archived = False
    db.commit()
    return RedirectResponse("/admin/activities?notice=restored", status_code=303)


@app.get("/admin/registrations")
def admin_registrations(request: Request, db: Session = Depends(get_db)):
    user = auth.current_user(request, db)
    if user is None:
        return login_redirect(request)
    if user.role != "admin":
        return render(
            request, "error.html", user, status_code=403, code=403,
            message="Раздел доступен только организатору.",
        )
    rows = db.execute(
        select(
            Registration,
            User.name,
            User.email,
            Activity.title,
            Activity.starts_at,
        )
        .join(User, Registration.user_id == User.id)
        .join(Activity, Registration.activity_id == Activity.id)
        .order_by(Registration.updated_at.desc())
    ).all()
    return render(
        request,
        "admin_registrations.html",
        user,
        csrf_of(request, db),
        rows=rows,
        notice=notice_from(request),
    )