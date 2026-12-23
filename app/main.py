from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.database import Base, engine
from app.routers.interviews import router
from app import models  # noqa: F401


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="AI Interviewer",
    version="1.0",
    description="Resume-based mock interview platform",
)
app.include_router(router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.get("/")
def welcome(request: Request):
    return templates.TemplateResponse(request=request, name="landing.html")


@app.get("/dashboard")
def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.api_route("/login", methods=["GET", "POST"])
@app.api_route("/signup", methods=["GET", "POST"])
@app.get("/demo")
def open_interview():
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/logout")
def legacy_logout():
    response = RedirectResponse("/dashboard", status_code=303)
    response.delete_cookie("ai_auth", path="/", samesite="lax", httponly=True)
    response.delete_cookie("ai_demo", path="/", samesite="lax", httponly=True)
    return response


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}
