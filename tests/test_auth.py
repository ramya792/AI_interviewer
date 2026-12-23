import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_landing_page_offers_interview_without_login(client):
    response = client.get("/")

    assert response.status_code == 200
    assert 'href="/dashboard"' in response.text
    assert "Log in" not in response.text
    assert "Create account" not in response.text
    assert "Try Demo" not in response.text


def test_dashboard_opens_directly_and_legacy_auth_urls_redirect(client):
    assert client.get("/dashboard").status_code == 200

    for path in ("/login", "/signup", "/demo"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/dashboard"

    legacy_login = client.post(
        "/login",
        data={"email": "candidate@example.com", "password": "unused"},
        follow_redirects=False,
    )
    assert legacy_login.status_code == 303
    assert legacy_login.headers["location"] == "/dashboard"
    assert "ai_auth" not in client.cookies
