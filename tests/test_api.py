from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_session_requires_account_or_demo_access():
    client.cookies.clear()
    response = client.post("/api/v1/sessions", json={"candidate_name": "Alex", "consent": True})
    assert response.status_code == 401


def test_create_session_requires_consent():
    client.cookies.clear()
    client.get("/demo", follow_redirects=False)
    response = client.post("/api/v1/sessions", json={"candidate_name": "Alex", "consent": False})
    assert response.status_code == 400


def test_create_session():
    client.cookies.clear()
    client.get("/demo", follow_redirects=False)
    response = client.post("/api/v1/sessions", json={"candidate_name": "Alex", "consent": True})
    assert response.status_code == 201
    assert response.json()["status"] == "CREATED"
