import pytest

from app.services.interview_service import final_score, question_score


def test_all_five_scores_to_one_hundred():
    scores = {"accuracy": 5, "relevance": 5, "reasoning": 5, "clarity": 5}
    assert question_score(scores) == 100


def test_all_zero_scores_to_zero():
    assert question_score({"accuracy": 0, "relevance": 0, "reasoning": 0, "clarity": 0}) == 0


def test_example_score():
    score = question_score({"accuracy": 4, "relevance": 5, "reasoning": 3, "clarity": 4})
    assert round(score, 1) == 81.0


def test_invalid_score_rejected():
    with pytest.raises(ValueError):
        question_score({"accuracy": 6, "relevance": 5, "reasoning": 5, "clarity": 5})


def test_final_score_empty():
    assert final_score([]) is None
