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


def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_session_does_not_require_account_or_demo_access(client):
    client.cookies.clear()
    response = client.post("/api/v1/sessions", json={"candidate_name": "Alex", "consent": True})
    assert response.status_code == 201


def test_create_session_requires_consent(client):
    client.cookies.clear()
    response = client.post("/api/v1/sessions", json={"candidate_name": "Alex", "consent": False})
    assert response.status_code == 400


def test_create_session(client):
    client.cookies.clear()
    response = client.post("/api/v1/sessions", json={"candidate_name": "Alex", "consent": True})
    assert response.status_code == 201
    assert response.json()["status"] == "CREATED"
