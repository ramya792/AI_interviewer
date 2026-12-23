from app.services.groq_service import GroqService


WEIGHTS = {"accuracy": 0.40, "relevance": 0.25, "reasoning": 0.20, "clarity": 0.15}


def question_score(scores: dict[str, int]) -> float:
    if set(scores) != set(WEIGHTS):
        raise ValueError("All four rubric dimensions are required.")
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 5 for value in scores.values()):
        raise ValueError("Rubric scores must be integers from 0 to 5.")
    return 100 * sum(WEIGHTS[key] * scores[key] / 5 for key in WEIGHTS)


def final_score(question_scores: list[float]) -> float | None:
    if not question_scores:
        return None
    return round(sum(question_scores) / len(question_scores), 1)


def result_band(score: float) -> str:
    if score >= 90:
        return "Excellent performance"
    if score >= 75:
        return "Strong performance"
    if score >= 60:
        return "Developing proficiency"
    return "More practice recommended"


class InterviewService:
    def __init__(self):
        self.groq = GroqService()

    def next_question(self, role: str, profile: dict, history: list[dict], remaining: int, number: int):
        if self.groq.client:
            try:
                return self.groq.generate_question(role, profile, history, remaining)
            except Exception:
                pass
        return self.groq.generate_fallback_question(role, profile, number)
