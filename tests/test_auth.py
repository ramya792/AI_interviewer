import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.services.auth_service import hash_password, verify_password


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


def test_password_hash_is_salted_and_verifies_only_matching_passwords():
    first_hash = hash_password("secure-passphrase")
    second_hash = hash_password("secure-passphrase")

    assert first_hash != second_hash
    assert "secure-passphrase" not in first_hash
    assert verify_password("secure-passphrase", first_hash)
    assert not verify_password("another-passphrase", first_hash)


def test_landing_page_links_to_login_signup_and_demo(client):
    response = client.get("/")

    assert response.status_code == 200
    assert 'href="/login"' in response.text
    assert 'href="/signup"' in response.text
    assert 'href="/demo"' in response.text


def test_signup_normalizes_email_and_creates_authenticated_account(client):
    response = client.post(
        "/signup",
        data={
            "email": "  Candidate@Example.com ",
            "password": "secure-passphrase",
            "password_confirm": "secure-passphrase",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"
    assert "httponly" in response.headers["set-cookie"].lower()
    assert client.get("/dashboard").status_code == 200


def test_signup_rejects_duplicate_email(client):
    details = {
        "email": "candidate@example.com",
        "password": "secure-passphrase",
        "password_confirm": "secure-passphrase",
    }
    client.post("/signup", data=details, follow_redirects=False)
    client.post("/logout", follow_redirects=False)

    response = client.post("/signup", data=details)

    assert response.status_code == 400
    assert "already exists" in response.text


def test_login_requires_the_matching_email_and_password(client):
    client.post(
        "/signup",
        data={
            "email": "candidate@example.com",
            "password": "secure-passphrase",
            "password_confirm": "secure-passphrase",
        },
        follow_redirects=False,
    )
    client.post("/logout", follow_redirects=False)

    wrong_password = client.post(
        "/login",
        data={"email": "candidate@example.com", "password": "different-passphrase"},
        follow_redirects=False,
    )
    assert wrong_password.status_code == 400
    assert "Email or password is incorrect." in wrong_password.text
    assert "ai_auth" not in client.cookies

    correct_password = client.post(
        "/login",
        data={"email": "CANDIDATE@example.com", "password": "secure-passphrase"},
        follow_redirects=False,
    )
    assert correct_password.status_code == 303
    assert "ai_auth" in client.cookies
    assert client.get("/dashboard").status_code == 200


def test_dashboard_requires_login_and_demo_is_public(client):
    response = client.get("/dashboard", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    demo = client.get("/demo", follow_redirects=False)
    assert demo.status_code == 303
    assert demo.headers["location"] == "/dashboard"
    assert "httponly" in demo.headers["set-cookie"].lower()
    assert client.get("/dashboard").status_code == 200
