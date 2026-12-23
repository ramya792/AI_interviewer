import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Cookie, Depends, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import (
    InterviewResult,
    InterviewSession,
    InterviewTurn,
    QuestionEvaluation,
    ResumeProfile as ProfileModel,
    VideoInterviewAgent,
)
from app.schemas import AnswerSubmit, CandidateCreate, ModeUpdate, ProfileUpdate, RoleUpdate
from app.services.auth_service import get_authenticated_account
from app.services.pdf_service import PDFValidationError, extract_pdf
from app.services.groq_service import GroqService
from app.services.interview_service import InterviewService, final_score, question_score, result_band
from app.services.evaluation_service import EvaluationService
from app.services.video_service import BeyondPresenceError, BeyondPresenceService


router = APIRouter(prefix="/api/v1")
settings = get_settings()
logger = logging.getLogger(__name__)


def secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def authorize(session_id: str, db: Session, ai_session: str | None) -> InterviewSession:
    session = db.get(InterviewSession, session_id)
    if not session:
        raise HTTPException(404, "Session not found.")
    if not ai_session or secret_hash(ai_session) != session.session_secret_hash:
        raise HTTPException(403, "Missing or invalid session authorization.")
    if session.status == "DELETED":
        raise HTTPException(404, "Session not found.")
    return session


def profile_dict(profile: ProfileModel | None) -> dict:
    if not profile:
        return {}
    return json.loads(profile.sanitized_summary_json)


def next_interview_turn(session: InterviewSession, next_number: int, db: Session) -> InterviewTurn:
    existing = db.query(InterviewTurn).filter_by(
        session_id=session.id,
        question_number=next_number,
    ).one_or_none()
    if existing:
        return existing
    history = [
        {"question": turn.question_text, "answer": turn.answer_text, "status": turn.answer_status}
        for turn in sorted(session.turns, key=lambda item: item.question_number)
    ]
    generated = InterviewService().next_question(
        session.target_role or "",
        profile_dict(session.profile),
        history,
        session.question_limit - next_number + 1,
        next_number,
    )
    turn = InterviewTurn(
        session_id=session.id,
        question_number=next_number,
        category=generated.category,
        question_text=generated.question,
        answer_status="PENDING",
    )
    db.add(turn)
    return turn


@router.post("/sessions", status_code=201)
def create_session(
    payload: CandidateCreate,
    db: Session = Depends(get_db),
    ai_auth: str | None = Cookie(default=None),
    ai_demo: str | None = Cookie(default=None),
):
    if ai_demo != "1" and not get_authenticated_account(db, ai_auth):
        raise HTTPException(401, "Log in or choose Try Demo before starting an interview.")
    name = payload.candidate_name.strip()
    if not payload.consent:
        raise HTTPException(400, "Privacy consent is required.")
    credential = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=settings.SESSION_RETENTION_HOURS)
    session = InterviewSession(
        candidate_name=name,
        consent=True,
        session_secret_hash=secret_hash(credential),
        expires_at=expires,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    response = JSONResponse({"session_id": session.id, "status": session.status}, status_code=201)
    response.set_cookie(
        "ai_session",
        credential,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=settings.SESSION_RETENTION_HOURS * 3600,
    )
    return response


@router.patch("/sessions/{session_id}/role")
def set_role(session_id: str, payload: RoleUpdate, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    role = payload.target_role.strip()
    session.target_role = role
    if session.status == "CREATED":
        session.status = "ROLE_SET"
    db.commit()
    return {"status": session.status, "target_role": role}


@router.post("/sessions/{session_id}/resume")
def upload_resume(
    session_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    ai_session: str | None = Cookie(default=None),
):
    session = authorize(session_id, db, ai_session)
    if not session.target_role:
        raise HTTPException(409, "Set the target role before uploading a resume.")
    content = file.file.read(settings.MAX_PDF_SIZE_MB * 1024 * 1024 + 1)
    if len(content) > settings.MAX_PDF_SIZE_MB * 1024 * 1024:
        raise HTTPException(413, f"The PDF exceeds {settings.MAX_PDF_SIZE_MB} MB.")
    try:
        cleaned, truncated = extract_pdf(content, file.filename or "")
    except PDFValidationError as exc:
        raise HTTPException(400, str(exc)) from exc

    groq = GroqService()
    profile = groq.analyze_resume(cleaned)
    data = profile.model_dump()
    data["_truncated"] = truncated
    profile_row = session.profile
    if profile_row:
        profile_row.filename = file.filename or "resume.pdf"
        profile_row.sanitized_summary_json = json.dumps(data)
        profile_row.extraction_status = "ANALYZED"
    else:
        profile_row = ProfileModel(
            session_id=session.id,
            filename=file.filename or "resume.pdf",
            sanitized_summary_json=json.dumps(data),
            extraction_status="ANALYZED",
        )
        db.add(profile_row)
    session.status = "RESUME_ANALYZED"
    db.commit()
    db.refresh(profile_row)
    return {
        "status": session.status,
        "filename": profile_row.filename,
        "profile": data,
        "truncated": truncated,
    }


@router.patch("/sessions/{session_id}/resume/profile")
def confirm_profile(session_id: str, payload: ProfileUpdate, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    if not session.profile:
        raise HTTPException(409, "No resume profile is available.")
    data = payload.model_dump()
    session.profile.sanitized_summary_json = json.dumps(data)
    session.status = "RESUME_ANALYZED"
    db.commit()
    return {"status": session.status, "profile": data}


@router.get("/sessions/{session_id}/video/avatars")
def list_video_avatars(
    session_id: str,
    db: Session = Depends(get_db),
    ai_session: str | None = Cookie(default=None),
):
    authorize(session_id, db, ai_session)
    try:
        with BeyondPresenceService() as bey:
            avatars = bey.list_avatars()
    except BeyondPresenceError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    configured_avatar_available = any(
        avatar["id"] == settings.BEY_AVATAR_ID.strip() for avatar in avatars
    )
    return {
        "avatars": avatars,
        "configured_avatar_available": configured_avatar_available,
    }


@router.post("/sessions/{session_id}/start")
def start_interview(session_id: str, payload: ModeUpdate, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    if session.status != "RESUME_ANALYZED" or not session.profile:
        raise HTTPException(409, "A resume must be analyzed before the interview starts.")
    profile = profile_dict(session.profile)
    if payload.mode == "video":
        selected_avatar_id = (payload.avatar_id or settings.BEY_AVATAR_ID).strip()
        if not selected_avatar_id.strip():
            raise HTTPException(422, "Choose an available Beyond Presence avatar before starting video mode.")
        agent_id = None
        try:
            with BeyondPresenceService() as bey:
                available_avatar_ids = {avatar["id"] for avatar in bey.list_avatars()}
                if selected_avatar_id not in available_avatar_ids:
                    raise BeyondPresenceError(
                        422,
                        "That avatar is no longer available. Choose an available avatar and try again.",
                    )
                questions = GroqService().generate_video_questions(
                    session.target_role or "",
                    profile,
                    session.question_limit,
                )
                planned_questions = [
                    {
                        "question_number": number,
                        "question": question.question,
                    }
                    for number, question in enumerate(questions, start=1)
                ]
                agent_id = bey.create_agent(
                    session.candidate_name,
                    session.target_role or "",
                    profile,
                    planned_questions,
                    selected_avatar_id,
                )
                db.add_all([
                    InterviewTurn(
                        session_id=session.id,
                        question_number=number,
                        category=question.category,
                        question_text=question.question,
                        answer_status="PENDING",
                    )
                    for number, question in enumerate(questions, start=1)
                ])
                db.add(VideoInterviewAgent(session_id=session.id, agent_id=agent_id))
                session.mode = "VIDEO"
                session.status = "IN_PROGRESS"
                db.commit()
        except BeyondPresenceError as exc:
            db.rollback()
            if agent_id:
                try:
                    with BeyondPresenceService() as bey:
                        bey.delete_agent(agent_id)
                except BeyondPresenceError as cleanup_exc:
                    logger.error("Could not remove a partially created Beyond Presence agent: %s", cleanup_exc.detail)
                    raise HTTPException(
                        exc.status_code,
                        f"{exc.detail} The temporary agent could not be removed; remove it from Beyond Presence Studio.",
                    ) from exc
            raise HTTPException(exc.status_code, exc.detail) from exc
        except Exception as exc:
            db.rollback()
            if agent_id:
                try:
                    with BeyondPresenceService() as bey:
                        bey.delete_agent(agent_id)
                except BeyondPresenceError as cleanup_exc:
                    logger.error("Could not remove a partially created Beyond Presence agent: %s", cleanup_exc.detail)
                    raise HTTPException(
                        503,
                        "The video interview could not be prepared, and its temporary provider agent needs manual cleanup.",
                    ) from exc
            raise HTTPException(
                503,
                "Could not prepare the personalized video interview. Check the Groq configuration and retry.",
            ) from exc
        first_turn = min(session.turns, key=lambda turn: turn.question_number)
        return {
            "status": "AWAITING_ANSWER",
            "question_number": first_turn.question_number,
            "total_questions": session.question_limit,
            "turn_id": first_turn.id,
            "question": first_turn.question_text,
            "category": first_turn.category,
            "agent_url": BeyondPresenceService.agent_url(agent_id),
        }

    session.mode = "TEXT"
    session.status = "IN_PROGRESS"
    generated = InterviewService().next_question(session.target_role or "", profile, [], session.question_limit, 1)
    turn = InterviewTurn(
        session_id=session.id,
        question_number=1,
        category=generated.category,
        question_text=generated.question,
        answer_status="PENDING",
    )
    db.add(turn)
    db.commit()
    db.refresh(turn)
    return {
        "status": "AWAITING_ANSWER",
        "question_number": 1,
        "total_questions": session.question_limit,
        "turn_id": turn.id,
        "question": turn.question_text,
        "category": turn.category,
    }


@router.get("/sessions/{session_id}")
def get_session(session_id: str, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    profile = profile_dict(session.profile)
    active = next((turn for turn in sorted(session.turns, key=lambda x: x.question_number) if turn.answer_status == "PENDING"), None)
    return {
        "session_id": session.id,
        "candidate_name": session.candidate_name,
        "target_role": session.target_role,
        "mode": session.mode.lower() if session.mode else None,
        "status": session.status,
        "question_limit": session.question_limit,
        "profile": profile,
        "active_turn": {
            "turn_id": active.id,
            "question_number": active.question_number,
            "question": active.question_text,
            "category": active.category,
        } if active else None,
        "turn_count": len(session.turns),
    }


@router.patch("/sessions/{session_id}/mode")
def switch_mode(session_id: str, payload: ModeUpdate, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    if payload.mode == "video" and (session.mode != "VIDEO" or not session.video_agent):
        raise HTTPException(409, "Start a Managed Agent video interview before selecting video mode.")
    session.mode = payload.mode.upper()
    db.commit()
    return {"status": session.status, "mode": payload.mode}


@router.post("/sessions/{session_id}/turns/{turn_id}/answer")
def submit_answer(
    session_id: str,
    turn_id: str,
    payload: AnswerSubmit,
    db: Session = Depends(get_db),
    ai_session: str | None = Cookie(default=None),
):
    session = authorize(session_id, db, ai_session)
    turn = db.get(InterviewTurn, turn_id)
    if not turn or turn.session_id != session.id:
        raise HTTPException(404, "Turn not found.")
    if turn.answer_status != "PENDING":
        if turn.idempotency_key == payload.idempotency_key:
            raise HTTPException(409, "This answer has already been submitted.")
        raise HTTPException(409, "This question is not awaiting an answer.")
    existing = db.query(InterviewTurn).filter(
        InterviewTurn.session_id == session.id,
        InterviewTurn.idempotency_key == payload.idempotency_key,
    ).first()
    if existing:
        raise HTTPException(409, "Duplicate submission.")

    turn.answer_text = payload.answer.strip()
    turn.answer_source = payload.source
    turn.answer_status = "ANSWERED"
    turn.idempotency_key = payload.idempotency_key
    turn.answered_at = datetime.now(timezone.utc)
    db.commit()

    if turn.question_number >= session.question_limit:
        session.status = "COMPLETING"
        db.commit()
        return {"status": "COMPLETING", "accepted": True, "question_number": turn.question_number, "total_questions": session.question_limit}

    next_number = turn.question_number + 1
    next_turn = next_interview_turn(session, next_number, db)
    session.status = "AWAITING_ANSWER"
    db.commit()
    db.refresh(next_turn)
    return {
        "status": "AWAITING_ANSWER",
        "accepted": True,
        "question_number": next_number,
        "total_questions": session.question_limit,
        "next_turn_id": next_turn.id,
        "question": next_turn.question_text,
        "category": next_turn.category,
    }


@router.post("/sessions/{session_id}/turns/{turn_id}/skip")
def skip_question(session_id: str, turn_id: str, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    turn = db.get(InterviewTurn, turn_id)
    if not turn or turn.session_id != session.id:
        raise HTTPException(404, "Turn not found.")
    if turn.answer_status != "PENDING":
        raise HTTPException(409, "This question is not awaiting an answer.")
    turn.answer_status = "SKIPPED"
    turn.answered_at = datetime.now(timezone.utc)
    db.commit()
    if turn.question_number >= session.question_limit:
        session.status = "COMPLETING"
        db.commit()
        return {"status": "COMPLETING", "question_number": turn.question_number, "total_questions": session.question_limit}
    next_number = turn.question_number + 1
    next_turn = next_interview_turn(session, next_number, db)
    session.status = "AWAITING_ANSWER"
    db.commit()
    db.refresh(next_turn)
    return {"status": "AWAITING_ANSWER", "question_number": next_number, "total_questions": session.question_limit, "next_turn_id": next_turn.id, "question": next_turn.question_text, "category": next_turn.category}


@router.post("/sessions/{session_id}/finish")
def finish_session(session_id: str, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    if session.status == "COMPLETED" and session.result:
        return {
            "status": "COMPLETED",
            "result_id": session.result.id,
            "cleanup_warning": session.video_agent.cleanup_error if session.video_agent else None,
        }
    try:
        if session.mode == "VIDEO":
            video_agent = session.video_agent
            if not video_agent:
                raise HTTPException(409, "The Beyond Presence interview agent is missing. Restart video mode.")
            try:
                with BeyondPresenceService() as bey:
                    conversation = bey.wait_for_completed_conversation(
                        video_agent.agent_id,
                        video_agent.conversation_id,
                    )
                    if conversation.get("agent_id") != video_agent.agent_id:
                        raise BeyondPresenceError(502, "Beyond Presence returned a conversation for a different agent.")
                    conversation_id = conversation.get("id")
                    if not isinstance(conversation_id, str) or not conversation_id:
                        raise BeyondPresenceError(502, "Beyond Presence did not return a conversation ID.")
                    video_agent.conversation_id = conversation_id
                    db.commit()
                    transcript = bey.get_messages(conversation_id)
            except BeyondPresenceError as exc:
                session.status = "IN_PROGRESS"
                db.commit()
                raise HTTPException(exc.status_code, exc.detail) from exc

            try:
                questions = [
                    {"question_number": turn.question_number, "question": turn.question_text}
                    for turn in sorted(session.turns, key=lambda item: item.question_number)
                ]
                transcript_evaluation = GroqService().evaluate_video_transcript(
                    session.target_role or "",
                    profile_dict(session.profile),
                    questions,
                    transcript,
                )
                reviews = {review.question_number: review for review in transcript_evaluation.reviews}
                if not any(review.outcome in ("ANSWERED", "SKIPPED") for review in reviews.values()):
                    raise BeyondPresenceError(
                        409,
                        "No spoken answers were found in the completed avatar interview. Continue in text mode or try the video interview again.",
                    )
                for turn in session.turns:
                    review = reviews[turn.question_number]
                    if review.outcome == "NOT_PRESENTED":
                        continue
                    if review.outcome == "ANSWERED":
                        answer = review.answer.strip()
                        if not answer:
                            raise ValueError("Groq marked an interview answer as answered but returned no transcript text.")
                        scores = {
                            "accuracy": review.accuracy,
                            "relevance": review.relevance,
                            "reasoning": review.reasoning,
                            "clarity": review.clarity,
                        }
                        turn.answer_text = answer
                        turn.answer_status = "ANSWERED"
                        turn.answer_source = "video"
                    else:
                        scores = {"accuracy": 0, "relevance": 0, "reasoning": 0, "clarity": 0}
                        turn.answer_text = None
                        turn.answer_status = "SKIPPED"
                        turn.answer_source = "video"
                    turn.answered_at = datetime.now(timezone.utc)
                    evaluation = QuestionEvaluation(
                        turn_id=turn.id,
                        accuracy=scores["accuracy"],
                        relevance=scores["relevance"],
                        reasoning=scores["reasoning"],
                        clarity=scores["clarity"],
                        feedback_json=json.dumps({
                            "explanation": review.explanation,
                            "better_answer": review.better_answer,
                            "improvement": review.improvement,
                            "question_score": round(question_score(scores), 1),
                        }),
                        rubric_version="1.0",
                        model_id=settings.GROQ_EVALUATION_MODEL,
                    )
                    turn.evaluation = evaluation
                    db.add(evaluation)
                db.commit()
            except BeyondPresenceError as exc:
                db.rollback()
                session = authorize(session_id, db, ai_session)
                session.status = "IN_PROGRESS"
                db.commit()
                raise HTTPException(exc.status_code, exc.detail) from exc

        session.status = "EVALUATING"
        db.commit()
        evaluated = []
        service = EvaluationService()
        profile = profile_dict(session.profile)
        for turn in sorted(session.turns, key=lambda x: x.question_number):
            if turn.answer_status not in ("ANSWERED", "SKIPPED"):
                continue
            evaluation = service.evaluate(turn, session.target_role or "", profile, db)
            if turn.answer_status == "ANSWERED":
                scores = {"accuracy": evaluation.accuracy, "relevance": evaluation.relevance, "reasoning": evaluation.reasoning, "clarity": evaluation.clarity}
                evaluated.append(question_score(scores))
        if not evaluated and not any(t.answer_status == "SKIPPED" for t in session.turns):
            raise RuntimeError("There are no submitted answers or skips to evaluate.")
        for turn in sorted(session.turns, key=lambda x: x.question_number):
            if turn.answer_status == "SKIPPED" and turn.evaluation:
                scores = {"accuracy": turn.evaluation.accuracy, "relevance": turn.evaluation.relevance, "reasoning": turn.evaluation.reasoning, "clarity": turn.evaluation.clarity}
                evaluated.append(question_score(scores))
        total = final_score(evaluated)
        answered_count = sum(t.answer_status == "ANSWERED" for t in session.turns)
        presented_count = sum(t.answer_status in ("ANSWERED", "SKIPPED") for t in session.turns)
        strengths = []
        improvements = []
        for turn in sorted(session.turns, key=lambda x: x.question_number):
            if not turn.evaluation:
                continue
            feedback = json.loads(turn.evaluation.feedback_json)
            if turn.answer_status == "ANSWERED" and sum([turn.evaluation.accuracy, turn.evaluation.relevance, turn.evaluation.reasoning, turn.evaluation.clarity]) >= 14:
                strengths.append(feedback["explanation"][:180])
            if feedback.get("improvement"):
                improvements.append(feedback["improvement"])
        result = InterviewResult(
            session_id=session.id,
            total_score=total,
            answered_count=answered_count,
            presented_count=presented_count,
            is_partial=presented_count < session.question_limit,
            strengths_json=json.dumps(strengths[:5]),
            improvements_json=json.dumps(improvements[:8]),
        )
        db.add(result)
        session.status = "COMPLETED"
        session.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(result)
        cleanup_warning = None
        video_agent = session.video_agent
        if video_agent and not video_agent.agent_deleted:
            try:
                with BeyondPresenceService() as bey:
                    bey.delete_agent(video_agent.agent_id)
                video_agent.agent_deleted = True
                video_agent.cleanup_error = None
            except BeyondPresenceError as exc:
                video_agent.cleanup_error = exc.detail
                cleanup_warning = exc.detail
                logger.error("Could not clean up completed Beyond Presence agent: %s", exc.detail)
            db.commit()
        return {
            "status": "COMPLETED",
            "result_id": result.id,
            "cleanup_warning": cleanup_warning,
        }
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        session = authorize(session_id, db, ai_session)
        session.status = "EVALUATION_FAILED"
        db.commit()
        raise HTTPException(503, "Evaluation provider temporarily unavailable. Answers are saved; retry evaluation.") from exc


@router.post("/sessions/{session_id}/evaluation/retry")
def retry_evaluation(session_id: str, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    return finish_session(session_id, db, ai_session)


@router.get("/sessions/{session_id}/result")
def get_result(session_id: str, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    if session.status == "EVALUATION_FAILED":
        return {"status": "EVALUATION_FAILED", "retry_available": True}
    if not session.result:
        return {"status": session.status}
    result = session.result
    reviews = []
    for turn in sorted(session.turns, key=lambda x: x.question_number):
        if turn.answer_status not in ("ANSWERED", "SKIPPED"):
            continue
        evaluation = turn.evaluation
        review = {
            "question_number": turn.question_number,
            "category": turn.category,
            "question": turn.question_text,
            "answer": turn.answer_text,
            "answer_status": turn.answer_status,
            "source": turn.answer_source,
        }
        if evaluation:
            review.update({
                "accuracy": evaluation.accuracy,
                "relevance": evaluation.relevance,
                "reasoning": evaluation.reasoning,
                "clarity": evaluation.clarity,
                **json.loads(evaluation.feedback_json),
            })
        reviews.append(review)
    return {
        "status": session.status,
        "candidate_name": session.candidate_name,
        "target_role": session.target_role,
        "mode": session.mode.lower() if session.mode else None,
        "total_score": result.total_score,
        "practice_feedback": result_band(result.total_score) if result.total_score is not None else "No score",
        "answered_count": result.answered_count,
        "presented_count": result.presented_count,
        "question_limit": session.question_limit,
        "is_partial": result.is_partial,
        "strengths": json.loads(result.strengths_json),
        "improvements": json.loads(result.improvements_json),
        "reviews": reviews,
        "provider_cleanup_warning": session.video_agent.cleanup_error if session.video_agent else None,
    }


@router.delete("/sessions/{session_id}", status_code=200)
def delete_session(session_id: str, db: Session = Depends(get_db), ai_session: str | None = Cookie(default=None)):
    session = authorize(session_id, db, ai_session)
    cleanup_warning = None
    has_video_agent = bool(session.video_agent)
    if session.video_agent and not session.video_agent.agent_deleted:
        try:
            with BeyondPresenceService() as bey:
                bey.delete_agent(session.video_agent.agent_id)
        except BeyondPresenceError as exc:
            cleanup_warning = exc.detail
            logger.error("Could not clean up Beyond Presence agent during local session deletion: %s", exc.detail)
    db.delete(session)
    db.commit()
    response = {"deleted": True, "provider_cleanup_warning": cleanup_warning}
    if has_video_agent:
        response["provider_note"] = (
            "Beyond Presence retains conversation transcripts after an agent is removed; "
            "the provider does not document transcript deletion through this API."
        )
    result = JSONResponse(response)
    result.delete_cookie("ai_session")
    return result
