import json
from types import SimpleNamespace

import httpx
import pytest

from app.services import video_service
from app.services.video_service import BeyondPresenceError, BeyondPresenceService


def make_service(monkeypatch, handler):
    settings = SimpleNamespace(
        BEY_API_KEY="test-bey-key",
        BEY_AVATAR_ID="account-avatar",
        MAX_VIDEO_MINUTES=10,
    )
    monkeypatch.setattr(video_service, "get_settings", lambda: settings)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return BeyondPresenceService(client), client


def test_create_agent_uses_authenticated_managed_agent_api(monkeypatch):
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/v1/agents"
        assert request.headers["x-api-key"] == "test-bey-key"
        payload = json.loads(request.content)
        assert payload["avatar_id"] == "account-avatar"
        assert payload["max_session_length_minutes"] == 10
        assert "Candidate name: Alex" in payload["system_prompt"]
        assert "1. Describe your API project." in payload["system_prompt"]
        return httpx.Response(201, json={"id": "managed-agent-id"})

    service, client = make_service(monkeypatch, handler)
    try:
        agent_id = service.create_agent(
            "Alex",
            "Backend Developer",
            {"skills": ["Python"]},
            [{"question_number": 1, "question": "Describe your API project."}],
        )
    finally:
        client.close()

    assert agent_id == "managed-agent-id"
    assert service.agent_url(agent_id) == "https://bey.chat/managed-agent-id"


def test_missing_avatar_is_reported_without_using_a_default(monkeypatch):
    service, client = make_service(
        monkeypatch,
        lambda request: pytest.fail("No API call should be made without an avatar ID."),
    )
    service.settings.BEY_AVATAR_ID = ""
    try:
        with pytest.raises(BeyondPresenceError, match="BEY_AVATAR_ID"):
            service.create_agent("Alex", "Developer", {}, [])
    finally:
        client.close()


def test_api_authentication_error_is_explicit_and_does_not_expose_key(monkeypatch):
    service, client = make_service(
        monkeypatch,
        lambda request: httpx.Response(401, json={"detail": "Invalid API key."}),
    )
    try:
        with pytest.raises(BeyondPresenceError) as error:
            service.create_agent("Alex", "Developer", {}, [])
    finally:
        client.close()

    assert error.value.status_code == 503
    assert "BEY_API_KEY" in error.value.detail
    assert "test-bey-key" not in error.value.detail


def test_find_conversation_follows_cursor_pages(monkeypatch):
    def handler(request):
        cursor = request.url.params.get("cursor")
        if cursor is None:
            return httpx.Response(200, json={
                "data": [{"id": "other", "agent_id": "another-agent"}],
                "has_more": True,
                "next_cursor": "next-page",
            })
        assert cursor == "next-page"
        return httpx.Response(200, json={
            "data": [{
                "id": "conversation-id",
                "agent_id": "target-agent",
                "status": {"type": "completed"},
            }],
            "has_more": False,
        })

    service, client = make_service(monkeypatch, handler)
    try:
        conversation = service.find_conversation("target-agent")
    finally:
        client.close()

    assert conversation["id"] == "conversation-id"
    assert conversation["status"]["type"] == "completed"


def test_list_avatars_returns_only_available_avatars_across_pages(monkeypatch):
    def handler(request):
        assert request.url.path == "/v1/avatars"
        if request.url.params.get("cursor") is None:
            return httpx.Response(200, json={
                "data": [
                    {"id": "ready-avatar", "name": "Ready Avatar", "status": "available", "visibility": "public", "model": "genesis-2"},
                    {"id": "training-avatar", "name": "Training Avatar", "status": "training", "visibility": "private", "model": "genesis-3"},
                ],
                "has_more": True,
                "next_cursor": "next-page",
            })
        return httpx.Response(200, json={
            "data": [
                {"id": "private-avatar", "name": "Private Avatar", "status": "available", "visibility": "private", "model": None},
            ],
            "has_more": False,
        })

    service, client = make_service(monkeypatch, handler)
    try:
        avatars = service.list_avatars()
    finally:
        client.close()

    assert [avatar["id"] for avatar in avatars] == ["ready-avatar", "private-avatar"]


def test_get_messages_and_delete_agent_use_provider_endpoints(monkeypatch):
    def handler(request):
        if request.method == "GET":
            assert request.url.path == "/v1/conversations/conversation-id/messages"
            return httpx.Response(200, json=[
                {"message": "Tell me about your project.", "sent_at": "2025-01-01T00:00:00Z", "sender": "ai"},
                {"message": "I built an API.", "sent_at": "2025-01-01T00:00:01Z", "sender": "user"},
            ])
        assert request.method == "DELETE"
        assert request.url.path == "/v1/agents/agent-id"
        return httpx.Response(204)

    service, client = make_service(monkeypatch, handler)
    try:
        transcript = service.get_messages("conversation-id")
        service.delete_agent("agent-id")
    finally:
        client.close()

    assert [message["sender"] for message in transcript] == ["ai", "user"]
