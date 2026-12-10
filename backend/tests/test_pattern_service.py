import unittest
from unittest.mock import patch

from services import pattern_service, validation_service


class TestPatternGenerationPlan(unittest.TestCase):
    def test_analysis_parses_compact_numbering_packed_marks_and_units(self):
        text = """
Instructions: Answer any five questions.
Unit - I MBLCOPOPSO
01a)Justify the statement about language models with a supporting diagram. 65112
b)Discuss applications of generative models across
different data modalities. 66112
Unit - II
02a)Define prompt chaining and outline its benefits. 82112
"""

        result = pattern_service.analyze_papers([{"filename": "paper.pdf", "text": text}])

        self.assertEqual(result["questions_found"], 3)
        self.assertEqual(result["questions_with_marks"], 3)
        self.assertEqual(result["questions_with_unit"], 3)
        self.assertEqual(result["marks_distribution"], {"6": 2, "8": 1})
        self.assertEqual(result["unit_distribution_percent"], {"unit_1": 66.7, "unit_2": 33.3})
        self.assertIn("language models", result["frequently_asked_topics"])
        self.assertEqual(result["papers"][0]["filename"], "paper.pdf")
        questions, _ = pattern_service._parse_one(text)
        self.assertEqual(questions[0]["difficulty"], "Hard")

    def test_analysis_parses_bracketed_marks_and_section_structure(self):
        text = """
SECTION A - 2 x 2 = 4
1. What is a data model? (2) [Unit 1]
2. Define a database system. (2) [Unit 1]
SECTION B - 1 x 6 = 6
3. Explain database architecture with a
diagram. 6
"""

        result = pattern_service.analyze_papers([text])

        self.assertEqual(result["questions_found"], 3)
        self.assertEqual(result["marks_distribution"], {"2": 2, "6": 1})
        self.assertEqual(result["section_structure"], [
            {"section": "A", "count": 2, "marks_each": 2, "total": 4},
            {"section": "B", "count": 1, "marks_each": 6, "total": 6},
        ])
        self.assertEqual(result["suggested_pattern"]["name"], "Derived from previous papers")

    def test_analysis_does_not_count_question_instructions(self):
        result = pattern_service.analyze_papers([
            "Note: 1. Answer any five questions choosing one full question from each unit.\n"
            "Unit - I\n01a)Define a data structure. 62112"
        ])

        self.assertEqual(result["questions_found"], 1)

    def test_unit_or_pattern_generates_both_choices_for_each_subpart(self):
        pattern = pattern_service.default_patterns()[3]
        plan = pattern_service.build_generation_plan(pattern, [1, 2])

        self.assertEqual(len(plan), 12)
        self.assertEqual([slot["marks"] for slot in plan[:3]], [6, 6, 8])
        self.assertFalse(plan[0]["is_or"])
        self.assertTrue(plan[3]["is_or"])

    def test_unit_or_pattern_rejects_a_mismatched_unit_count(self):
        pattern = pattern_service.default_patterns()[3]

        with self.assertRaisesRegex(ValueError, "requires exactly 2 units"):
            pattern_service.build_generation_plan(pattern, [1, 2, 3])

    def test_unit_or_pattern_marks_and_validation_ignore_alternative_questions(self):
        pattern = pattern_service.default_patterns()[0]
        plan = pattern_service.build_generation_plan(pattern, [1, 2, 3, 4, 5])
        questions = [
            {
                **slot,
                "index": index,
                "question": f"Explain a distinct topic in unit {slot['unit']} part {index}.",
            }
            for index, slot in enumerate(plan)
        ]
        subject = {
            "_id": "subject-id",
            "units": [{"unit": unit} for unit in range(1, 6)],
        }

        with patch.object(
            validation_service.rag_service,
            "embed_texts",
            return_value=[[index, 1] for index in range(len(questions))],
        ), patch.object(
            validation_service.rag_service,
            "cosine",
            return_value=0,
        ), patch.object(
            validation_service.rag_service,
            "is_duplicate",
            return_value=(False, 0, None),
        ):
            result = validation_service.validate_paper(
                subject=subject,
                pattern=pattern,
                questions=questions,
            )

        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["summary"]["total_marks"], 100)

    def test_cie_unit_or_pattern_marks_match_generated_main_questions(self):
        pattern = pattern_service.default_patterns()[3]
        plan = pattern_service.build_generation_plan(pattern, [1, 2])
        total = sum(slot["marks"] for slot in plan if not slot["is_or"])

        self.assertEqual(pattern["total_marks"], total)

    def test_outdated_saved_unit_or_total_is_normalized(self):
        outdated = {
            **pattern_service.default_patterns()[3],
            "name": "CIE / Internals 50 Marks (2 Units, 6+6+8 OR Choice, Q1-Q4)",
            "total_marks": 50,
        }

        normalized = pattern_service.normalize_pattern(outdated)

        self.assertEqual(normalized["total_marks"], 40)
        self.assertIn("40 Marks", normalized["name"])
        self.assertEqual(normalized["sections"][0]["total"], 20)


if __name__ == "__main__":
    unittest.main()
