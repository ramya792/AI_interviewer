import json

from app.models import QuestionEvaluation
from app.services.groq_service import GroqService, AnswerEvaluation
from app.services.interview_service import WEIGHTS, question_score


class EvaluationService:
    def __init__(self):
        self.groq = GroqService()

    def evaluate(self, turn, role: str, profile: dict, db):
        if turn.evaluation:
            return turn.evaluation
        if turn.answer_status == "SKIPPED":
            scores = AnswerEvaluation(
                accuracy=0, relevance=0, reasoning=0, clarity=0,
                explanation="This question was explicitly skipped.",
                better_answer="",
                improvement="Practice this topic with a short, structured answer.",
            )
        elif turn.answer_text:
            try:
                scores = self.groq.evaluate_answer(role, turn.question_text, turn.answer_text, profile)
            except Exception as exc:
                raise RuntimeError("The evaluator provider is unavailable.") from exc
        else:
            raise RuntimeError("Only submitted answers and explicit skips may be evaluated.")

        evaluation = QuestionEvaluation(
            turn_id=turn.id,
            accuracy=scores.accuracy,
            relevance=scores.relevance,
            reasoning=scores.reasoning,
            clarity=scores.clarity,
            feedback_json=json.dumps({
                "explanation": scores.explanation,
                "better_answer": scores.better_answer,
                "improvement": scores.improvement,
                "question_score": round(question_score({
                    "accuracy": scores.accuracy,
                    "relevance": scores.relevance,
                    "reasoning": scores.reasoning,
                    "clarity": scores.clarity,
                }), 1),
            }),
            rubric_version="1.0",
            model_id=self.groq.settings.GROQ_EVALUATION_MODEL,
        )
        db.add(evaluation)
        db.flush()
        return evaluation
