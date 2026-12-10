import unittest
from unittest.mock import patch

from services import validation_service


class TestHistoricalDuplicatePolicy(unittest.TestCase):
    def setUp(self):
        self.subject = {
            "_id": "subject-id",
            "units": [{"unit": 1, "title": "Unit One"}],
        }
        self.pattern = {
            "name": "Small test paper",
            "sections": [{"section": "A", "count": 1, "marks_each": 6, "total": 6}],
            "total_marks": 6,
        }
        self.question = {
            "section": "A",
            "unit": 1,
            "marks": 6,
            "question": "Explain how binary search trees preserve ordering.",
        }

    def test_historical_question_bank_match_is_advisory_not_a_paper_error(self):
        with patch.object(
            validation_service.rag_service, "embed_texts", return_value=[[1.0, 0.0]]
        ), patch.object(
            validation_service.rag_service,
            "is_duplicate",
            return_value=(True, 0.98, "A historical question"),
        ):
            result = validation_service.validate_paper(
                subject=self.subject,
                pattern=self.pattern,
                questions=[self.question],
            )

        self.assertNotIn("duplicate_questions", {error["type"] for error in result["errors"]})
        historical_check = next(
            check for check in result["checks"]
            if check["check"] == "Historical question-bank matches (allowed)"
        )
        self.assertTrue(historical_check["ok"])
        self.assertIn("1 historical matches", historical_check["detail"])

    def test_semantically_similar_questions_inside_the_paper_remain_errors(self):
        questions = [
            self.question,
            {
                **self.question,
                "section": "B",
                "question": "Explain how binary search trees maintain ordering.",
            },
        ]
        pattern = {
            **self.pattern,
            "sections": [
                {"section": "A", "count": 1, "marks_each": 6, "total": 6},
                {"section": "B", "count": 1, "marks_each": 6, "total": 6},
            ],
            "total_marks": 12,
        }
        with patch.object(
            validation_service.rag_service,
            "embed_texts",
            return_value=[[1.0, 0.0], [1.0, 0.0]],
        ), patch.object(
            validation_service.rag_service,
            "is_duplicate",
            return_value=(False, 0.2, None),
        ):
            result = validation_service.validate_paper(
                subject=self.subject,
                pattern=pattern,
                questions=questions,
            )

        self.assertIn("similar_questions", {error["type"] for error in result["errors"]})


if __name__ == "__main__":
    unittest.main()
