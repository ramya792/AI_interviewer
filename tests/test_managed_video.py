import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import InterviewSession, InterviewTurn, ResumeProfile, VideoInterviewAgent
from app.routers import interviews
from app.services.groq_service import (
    GeneratedQuestion,
    GroqService,
    TranscriptQuestionEvaluation,
    VideoTranscriptEvaluation,
)
from app.services.video_service import BeyondPresenceError


@pytest.fixture
def test_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


class FakeBeyondPresenceService:
    def __init__(self):
        self.deleted_agent_ids = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return None

    def create_agent(self, candidate_name, role, profile, questions, avatar_id=None):
        self.created = (candidate_name, role, profile, questions, avatar_id)
        return "agent-id"

    def list_avatars(self):
        return [{"id": "account-avatar", "name": "Interview Avatar", "visibility": "public", "model": "genesis-2"}]

    @classmethod
    def agent_url(cls, agent_id):
        return f"https://bey.chat/{agent_id}"

    def wait_for_completed_conversation(self, agent_id, conversation_id=None):
        return {"id": "conversation-id", "agent_id": agent_id, "status": {"type": "completed"}}

    def get_messages(self, conversation_id):
        return [
            {"sender": "ai", "message": "Tell me about your project.", "sent_at": "2025-01-01T00:00:00Z"},
            {"sender": "user", "message": "I built an API using Python.", "sent_at": "2025-01-01T00:00:01Z"},
        ]

    def delete_agent(self, agent_id):
        self.deleted_agent_ids.append(agent_id)


def provider_factory(provider):
    class Factory:
        agent_url = staticmethod(FakeBeyondPresenceService.agent_url)

        def __new__(cls):
            return provider

    return Factory


def create_video_session(db, question_limit=2):
    session = InterviewSession(
        session_secret_hash=interviews.secret_hash("test-session-secret"),
        candidate_name="Alex",
        target_role="Backend Developer",
        mode="VIDEO",
        status="IN_PROGRESS",
        consent=True,
        question_limit=question_limit,
    )
    session.profile = ResumeProfile(
        filename="resume.pdf",
        sanitized_summary_json=json.dumps({"skills": ["Python"]}),
        extraction_status="ANALYZED",
    )
    session.video_agent = VideoInterviewAgent(agent_id="agent-id")
    session.turns = [
        InterviewTurn(
            question_number=1,
            category="Project",
            question_text="Tell me about your project.",
            answer_status="PENDING",
        ),
        InterviewTurn(
            question_number=2,
            category="Technical",
            question_text="How do you validate API requests?",
            answer_status="PENDING",
        ),
    ]
    db.add(session)
    db.commit()
    return session


def test_start_video_creates_a_personalized_managed_agent_and_question_set(test_db, monkeypatch):
    session = InterviewSession(
        session_secret_hash=interviews.secret_hash("test-session-secret"),
        candidate_name="Alex",
        target_role="Backend Developer",
        status="RESUME_ANALYZED",
        consent=True,
        question_limit=2,
    )
    session.profile = ResumeProfile(
        filename="resume.pdf",
        sanitized_summary_json=json.dumps({"skills": ["Python"]}),
        extraction_status="ANALYZED",
    )
    test_db.add(session)
    test_db.commit()
    provider = FakeBeyondPresenceService()
    monkeypatch.setattr(interviews.settings, "BEY_AVATAR_ID", "")
    monkeypatch.setattr(interviews, "BeyondPresenceService", provider_factory(provider))
    monkeypatch.setattr(
        interviews.GroqService,
        "generate_video_questions",
        lambda self, role, profile, limit: [
            GeneratedQuestion(question="Tell me about your project.", category="Project"),
            GeneratedQuestion(question="How do you validate API requests?", category="Technical"),
        ],
    )

    result = interviews.start_interview(
        session.id,
        interviews.ModeUpdate(mode="video", avatar_id="account-avatar"),
        test_db,
        "test-session-secret",
    )

    assert result["agent_url"] == "https://bey.chat/agent-id"
    assert len(provider.created[3]) == 2
    assert "Alex" == provider.created[0]
    assert provider.created[4] == "account-avatar"
    assert test_db.query(InterviewTurn).filter_by(session_id=session.id).count() == 2
    assert test_db.get(InterviewSession, session.id).status == "IN_PROGRESS"


def test_video_avatar_list_returns_available_account_avatars(test_db, monkeypatch):
    session = create_video_session(test_db)
    monkeypatch.setattr(
        interviews,
        "BeyondPresenceService",
        provider_factory(FakeBeyondPresenceService()),
    )
    monkeypatch.setattr(interviews.settings, "BEY_AVATAR_ID", "")

    result = interviews.list_video_avatars(
        session.id,
        test_db,
        "test-session-secret",
    )

    assert result["avatars"][0]["id"] == "account-avatar"
    assert result["configured_avatar_available"] is False


def test_groq_video_questions_must_match_requested_count(monkeypatch):
    groq = GroqService()
    monkeypatch.setattr(
        groq,
        "_chat_json",
        lambda *args: {"questions": [
            {"question": "Tell me about your project.", "category": "Project"},
            {"question": "How do you validate API requests?", "category": "Technical"},
        ]},
    )

    questions = groq.generate_video_questions("Backend Developer", {"skills": ["Python"]}, 2)

    assert [item.category for item in questions] == ["Project", "Technical"]

    monkeypatch.setattr(
        groq,
        "_chat_json",
        lambda *args: {"questions": [{"question": "Only one question.", "category": "Technical"}]},
    )
    with pytest.raises(ValueError, match="wrong number"):
        groq.generate_video_questions("Backend Developer", {}, 2)


def test_groq_transcript_evaluation_requires_one_review_per_question(monkeypatch):
    groq = GroqService()
    monkeypatch.setattr(
        groq,
        "_chat_json",
        lambda *args: {"reviews": [{
            "question_number": 1,
            "outcome": "ANSWERED",
            "answer": "I built an API.",
            "accuracy": 4,
            "relevance": 5,
            "reasoning": 4,
            "clarity": 4,
            "explanation": "Relevant example.",
            "better_answer": "",
            "improvement": "Add the impact.",
        }]},
    )

    with pytest.raises(ValueError, match="incomplete or duplicate"):
        groq.evaluate_video_transcript(
            "Backend Developer",
            {},
            [
                {"question_number": 1, "question": "Tell me about a project."},
                {"question_number": 2, "question": "How do you validate API requests?"},
            ],
            [{"sender": "user", "message": "I built an API."}],
        )


def test_video_finish_evaluates_provider_transcript_and_cleans_up_agent(test_db, monkeypatch):
    session = create_video_session(test_db)
    provider = FakeBeyondPresenceService()
    monkeypatch.setattr(interviews, "BeyondPresenceService", provider_factory(provider))
    monkeypatch.setattr(
        interviews.GroqService,
        "evaluate_video_transcript",
        lambda self, role, profile, questions, transcript: VideoTranscriptEvaluation(reviews=[
            TranscriptQuestionEvaluation(
                question_number=1,
                outcome="ANSWERED",
                answer="I built an API using Python.",
                accuracy=5,
                relevance=5,
                reasoning=5,
                clarity=5,
                explanation="The answer directly describes a relevant project.",
                better_answer="",
                improvement="",
            ),
            TranscriptQuestionEvaluation(
                question_number=2,
                outcome="NOT_PRESENTED",
                answer="",
                accuracy=0,
                relevance=0,
                reasoning=0,
                clarity=0,
                explanation="The question was not reached.",
                better_answer="",
                improvement="",
            ),
        ]),
    )

    result = interviews.finish_session(
        session.id,
        test_db,
        "test-session-secret",
    )

    first, second = sorted(session.turns, key=lambda turn: turn.question_number)
    assert result["status"] == "COMPLETED"
    assert first.answer_text == "I built an API using Python."
    assert first.answer_source == "video"
    assert first.evaluation.accuracy == 5
    assert second.answer_status == "PENDING"
    assert provider.deleted_agent_ids == ["agent-id"]
    assert session.video_agent.agent_deleted is True


def test_video_finish_keeps_session_open_until_provider_marks_conversation_complete(test_db, monkeypatch):
    session = create_video_session(test_db)

    class IncompleteProvider(FakeBeyondPresenceService):
        def wait_for_completed_conversation(self, agent_id, conversation_id=None):
            raise BeyondPresenceError(409, "Close the avatar call first.")

    monkeypatch.setattr(interviews, "BeyondPresenceService", provider_factory(IncompleteProvider()))

    with pytest.raises(HTTPException) as error:
        interviews.finish_session(session.id, test_db, "test-session-secret")

    assert error.value.status_code == 409
    assert test_db.get(InterviewSession, session.id).status == "IN_PROGRESS"


def test_local_session_deletion_reports_provider_cleanup_failure(test_db, monkeypatch):
    session = create_video_session(test_db)

    class FailingCleanupProvider(FakeBeyondPresenceService):
        def delete_agent(self, agent_id):
            raise BeyondPresenceError(503, "Provider is unavailable.")

    monkeypatch.setattr(
        interviews,
        "BeyondPresenceService",
        provider_factory(FailingCleanupProvider()),
    )

    response = interviews.delete_session(session.id, test_db, "test-session-secret")
    data = json.loads(response.body)

    assert data["deleted"] is True
    assert data["provider_cleanup_warning"] == "Provider is unavailable."
    assert test_db.get(InterviewSession, session.id) is None
