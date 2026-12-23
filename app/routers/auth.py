import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import UserAccount
from app.services.auth_service import (
    DUMMY_PASSWORD_HASH,
    create_account_session,
    get_authenticated_account,
    hash_password,
    revoke_account_session,
    verify_password,
)


router = APIRouter()
settings = get_settings()
templates = Jinja2Templates(directory="app/templates")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
AUTH_COOKIE = "ai_auth"
DEMO_COOKIE = "ai_demo"


def normalize_email(email: str) -> str | None:
    normalized = email.strip().casefold()
    if len(normalized) > 254 or not EMAIL_PATTERN.fullmatch(normalized):
        return None
    return normalized


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc.casefold() != request.headers.get("host", "").casefold():
        raise HTTPException(403, "Cross-origin authentication requests are not allowed.")


def render_auth_page(request: Request, page: str, error: str | None = None, status_code: int = 200):
    response = templates.TemplateResponse(
        request=request,
        name=page,
        context={"error": error},
        status_code=status_code,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def set_auth_cookie(response: RedirectResponse, request: Request, token: str, max_age: int) -> None:
    response.set_cookie(
        AUTH_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=max_age,
        path="/",
    )
    response.delete_cookie(
        DEMO_COOKIE,
        path="/",
        samesite="lax",
        secure=request.url.scheme == "https",
        httponly=True,
    )


@router.get("/signup")
def signup_page(request: Request, db: Session = Depends(get_db)):
    if get_authenticated_account(db, request.cookies.get(AUTH_COOKIE)):
        return RedirectResponse("/dashboard", status_code=303)
    return render_auth_page(request, "signup.html")


@router.post("/signup")
def create_account(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    password_confirm: str = Form(...),
    db: Session = Depends(get_db),
):
    require_same_origin(request)
    normalized_email = normalize_email(email)
    if not normalized_email:
        return render_auth_page(request, "signup.html", "Enter a valid email address.", 400)
    if len(password) < 8 or len(password) > 128:
        return render_auth_page(request, "signup.html", "Use a password between 8 and 128 characters.", 400)
    if password != password_confirm:
        return render_auth_page(request, "signup.html", "The passwords do not match.", 400)
    if db.query(UserAccount).filter_by(email=normalized_email).first():
        return render_auth_page(request, "signup.html", "An account with that email already exists.", 400)

    account = UserAccount(email=normalized_email, password_hash=hash_password(password))
    db.add(account)
    try:
        db.commit()
        db.refresh(account)
    except IntegrityError:
        db.rollback()
        return render_auth_page(request, "signup.html", "An account with that email already exists.", 400)

    token, lifetime_seconds = create_account_session(db, account)
    response = RedirectResponse("/dashboard", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    set_auth_cookie(response, request, token, lifetime_seconds)
    return response


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    if get_authenticated_account(db, request.cookies.get(AUTH_COOKIE)):
        return RedirectResponse("/dashboard", status_code=303)
    return render_auth_page(request, "login.html")


@router.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    require_same_origin(request)
    normalized_email = normalize_email(email)
    account = (
        db.query(UserAccount).filter_by(email=normalized_email).one_or_none()
        if normalized_email
        else None
    )
    if len(password) > 128:
        return render_auth_page(request, "login.html", "Email or password is incorrect.", 400)
    if not account:
        verify_password(password, DUMMY_PASSWORD_HASH)
        return render_auth_page(request, "login.html", "Email or password is incorrect.", 400)
    if not verify_password(password, account.password_hash):
        return render_auth_page(request, "login.html", "Email or password is incorrect.", 400)

    token, lifetime_seconds = create_account_session(db, account)
    response = RedirectResponse("/dashboard", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    set_auth_cookie(response, request, token, lifetime_seconds)
    return response


@router.get("/demo")
def try_demo(request: Request):
    response = RedirectResponse("/dashboard", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        DEMO_COOKIE,
        "1",
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=settings.SESSION_RETENTION_HOURS * 60 * 60,
        path="/",
    )
    return response


@router.post("/logout")
def logout(
    request: Request,
    db: Session = Depends(get_db),
):
    require_same_origin(request)
    revoke_account_session(db, request.cookies.get(AUTH_COOKIE))
    response = RedirectResponse("/", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    secure = request.url.scheme == "https"
    response.delete_cookie(AUTH_COOKIE, path="/", samesite="lax", secure=secure, httponly=True)
    response.delete_cookie(DEMO_COOKIE, path="/", samesite="lax", secure=secure, httponly=True)
    response.delete_cookie("ai_session", path="/", samesite="lax", httponly=True)
    return response
