from fastapi import Cookie, Depends, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import engine
from app.database import Base, get_db
from app.routers.auth import router as auth_router
from app.routers.interviews import router
from app import models  # noqa: F401
from app.services.auth_service import get_authenticated_account


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="AI Interviewer",
    version="1.0",
    description="Resume-based mock interview platform",
)
app.include_router(auth_router)
app.include_router(router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.get("/")
def welcome(request: Request):
    return templates.TemplateResponse(request=request, name="landing.html")


@app.get("/dashboard")
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    ai_auth: str | None = Cookie(default=None),
    ai_demo: str | None = Cookie(default=None),
):
    account = get_authenticated_account(db, ai_auth)
    if not account and ai_demo != "1":
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"demo_mode": account is None},
    )


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}
