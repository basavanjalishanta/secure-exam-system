import unittest
from io import BytesIO
from datetime import datetime
from unittest.mock import Mock, patch
from pypdf import PdfReader

from services import lesson_plan_service


class TestLessonPlanNormalization(unittest.TestCase):
    def test_normalizes_string_fields_and_structured_references(self):
        plan = lesson_plan_service.normalize_lesson_plan_data({
            "course_title": "Data Structures",
            "prerequisites": "1. Programming basics\n2. Discrete mathematics",
            "course_objectives": "1. Explain core structures\n2. Analyze algorithms",
            "course_outcomes": [
                "CO1: Explain foundational structures",
                {"code": "CO2", "description": "Analyze implementation", "bloom_level": "Analyze", "unit": "Unit 2"},
            ],
            "textbooks": "1. Data Structures by Author",
            "references": {"title": "Algorithms Reference", "author": "A. Writer"},
        })

        self.assertEqual(plan["prerequisites"], ["Programming basics", "Discrete mathematics"])
        self.assertEqual(plan["course_objectives"], ["Explain core structures", "Analyze algorithms"])
        self.assertEqual(plan["course_outcomes"][0]["co"], "CO1")
        self.assertEqual(plan["course_outcomes"][1]["unit"], 2)
        self.assertEqual(plan["textbooks"][0]["title"], "Data Structures by Author")
        self.assertEqual(plan["references"][0]["author"], "A. Writer")


class TestLessonPlanHourValidation(unittest.TestCase):
    def test_schedule_rejects_too_few_hours_without_looping(self):
        units = {unit: ["A topic"] for unit in range(1, 6)}

        with self.assertRaisesRegex(
            lesson_plan_service.LessonPlanInputError,
            "At least 10 contact hours",
        ):
            lesson_plan_service.build_lecture_schedule(units, total_hours=9)

    def test_generation_rejects_too_few_hours_before_calling_ai(self):
        subject_collection = Mock()
        subject_collection.find_one.return_value = {
            "name": "Data Structures",
            "units": [1, 2, 3, 4, 5],
        }
        documents_collection = Mock()
        documents_collection.find_one.return_value = {"extracted_text": "Unit 1: Arrays"}

        with patch.object(lesson_plan_service.db, "subjects", return_value=subject_collection), \
                patch.object(lesson_plan_service.db, "documents", return_value=documents_collection), \
                patch.object(lesson_plan_service.ai_service, "generate_lesson_plan_ai") as generate_ai:
            with self.assertRaisesRegex(lesson_plan_service.LessonPlanInputError, "At least 10 contact hours"):
                lesson_plan_service.generate_lesson_plan(
                    "507f1f77bcf86cd799439011",
                    meta={"total_contact_hours": 9},
                )

        generate_ai.assert_not_called()


class TestLessonPlanDates(unittest.TestCase):
    def test_unit_topics_come_from_unit_uploaded_materials(self):
        topics = lesson_plan_service.extract_syllabus_topics(
            "",
            num_units=2,
            unit_materials={
                1: "Module -1\nIntroducing\ngenerative AI\nWorking of GPT\nmodels\n\ufffdDefinition: explanatory text",
                2: "Module -2\nPrompt templates\nChatbot retrieval\n\ufffdExplanation follows",
            },
            unit_titles={2: "Unit 2"},
        )

        self.assertIn("Introducing generative AI", topics[1])
        self.assertIn("Working of GPT models", topics[1])
        self.assertIn("Prompt templates", topics[2])
        self.assertFalse(any("Core Principles" in topic for values in topics.values() for topic in values))

    def test_old_draft_placeholders_refresh_from_unit_uploads(self):
        subject_id = "507f1f77bcf86cd799439011"
        subject_collection = Mock()
        subject_collection.find_one.return_value = {
            "units": [{"unit": 1, "title": "Unit 1"}, {"unit": 2, "title": "Unit 2"}],
        }
        docs = [
            {"type": "notes", "unit_number": 1, "extracted_text": "Module -1\nArrays\nLinked lists\n\ufffdDefinition"},
            {"type": "notes", "unit_number": 2, "extracted_text": "Module -2\nStacks\nQueues\n\ufffdDefinition"},
        ]
        document_collection = Mock()
        document_collection.find.return_value = docs
        old_plan = {
            "subject_id": subject_id,
            "total_contact_hours": 4,
            "lecture_schedule": [
                {"sl_no": 1, "unit": 1, "date": "01-09-2026", "topic": "Unit 1 Core Principles and Foundations"},
                {"sl_no": 2, "unit": 1, "date": "02-09-2026", "topic": "Unit 1 Theoretical Framework and Architecture"},
                {"sl_no": 3, "unit": 2, "date": "04-09-2026", "topic": "Unit 2 Core Principles and Foundations"},
                {"sl_no": 4, "unit": 2, "date": "07-09-2026", "topic": "Unit 2 Theoretical Framework and Architecture"},
            ],
        }
        with patch.object(lesson_plan_service.db, "subjects", return_value=subject_collection), \
                patch.object(lesson_plan_service.db, "documents", return_value=document_collection):
            refreshed = lesson_plan_service.enrich_legacy_plan_from_unit_materials(old_plan)

        self.assertIn("Arrays", refreshed["lecture_schedule"][0]["topic"])
        self.assertEqual(refreshed["lecture_schedule"][0]["date"], "01-09-2026")
        self.assertIn("Linked lists", refreshed["unit_contents"][0]["topics"])

    def test_test_and_quiz_syllabus_is_shown_in_both_unit_columns_without_abl(self):
        sessions = lesson_plan_service.build_lecture_schedule(
            {1: ["Unit one topic"], 2: ["Unit two topic"], 3: ["Unit three topic"], 4: ["Unit four topic"]},
            total_hours=8,
            classes_per_week=3,
            start_date="2026-09-01",
        )
        by_unit = {item["unit"]: item["assessment_tool"] for item in sessions if item["assessment_tool"]}
        self.assertEqual(by_unit[1], "Test-1, Quiz-1 - Units 1-2")
        self.assertEqual(by_unit[2], "Test-1, Quiz-1 - Units 1-2")
        self.assertEqual(by_unit[3], "Test-2, Quiz-2 - Units 3-4")
        self.assertEqual(by_unit[4], "Test-2, Quiz-2 - Units 3-4")
        self.assertFalse(any("ABL" in item["assessment_tool"] for item in sessions))

    def test_normalized_plan_repeats_group_assessment_once_in_each_unit_column(self):
        plan = lesson_plan_service.normalize_lesson_plan_data({
            "semester_start_date": "2026-09-01",
            "lecture_schedule": [
                {"unit": 1, "topic": "U1"}, {"unit": 1, "topic": "U1 second"},
                {"unit": 2, "topic": "U2"}, {"unit": 3, "topic": "U3"},
                {"unit": 4, "topic": "U4"},
            ],
        })
        items = plan["lecture_schedule"]
        self.assertIn("Quiz-1 (01-10-2026)", items[0]["assessment_tool"])
        self.assertIn("Units 1-2", items[0]["assessment_tool"])
        self.assertEqual(items[1]["assessment_tool"], "")
        self.assertIn("Quiz-1 (01-10-2026)", items[2]["assessment_tool"])
        self.assertIn("Units 1-2", items[2]["assessment_tool"])
        self.assertIn("Quiz-2 (19-11-2026)", items[3]["assessment_tool"])
        self.assertIn("Units 3-4", items[3]["assessment_tool"])
        self.assertIn("Quiz-2 (19-11-2026)", items[4]["assessment_tool"])
        self.assertIn("Units 3-4", items[4]["assessment_tool"])

    def test_normalization_preserves_manual_assessment_edits_and_deletions(self):
        plan = lesson_plan_service.normalize_lesson_plan_data({
            "semester_start_date": "2026-09-01",
            "lecture_schedule": [
                {"unit": 1, "assessment_tool": "Custom Quiz 1 text", "assessment_tool_manual": True},
                {"unit": 2, "assessment_tool": "", "assessment_tool_manual": True},
            ],
        })
        self.assertEqual(plan["lecture_schedule"][0]["assessment_tool"], "Custom Quiz 1 text")
        self.assertEqual(plan["lecture_schedule"][1]["assessment_tool"], "")

    def test_quiz_dates_are_distinct_and_match_course_plan_calendar(self):
        schedule = lesson_plan_service.build_test_quiz_schedule(
            "2026-09-01", total_contact_hours=42, classes_per_week=3, weeks_per_sem=14
        )
        self.assertEqual(schedule["quiz_1_date"], "2026-10-01")
        self.assertEqual(schedule["quiz_2_date"], "2026-11-19")
        self.assertNotEqual(schedule["quiz_1_date"], schedule["quiz_2_date"])

    def test_lecture_dates_are_unique_and_skip_weekends(self):
        sessions = lesson_plan_service.build_lecture_schedule(
            {1: ["Topic A"], 2: ["Topic B"]},
            total_hours=6,
            classes_per_week=3,
            start_date="2026-09-01",
        )
        dates = [datetime.strptime(item["date"], "%d-%m-%Y").date() for item in sessions]
        self.assertEqual(len(dates), 6)
        self.assertEqual(len(set(dates)), 6)
        self.assertTrue(all(item.weekday() < 5 for item in dates))

    def test_pdf_exports_course_plan_sections(self):
        plan = lesson_plan_service.normalize_lesson_plan_data({
            "course_title": "Data Structures",
            "course_code": "CS201",
            "unit_contents": [{"unit": 1, "title": "Arrays", "topics": ["Array representation", "Insertion and deletion"]}],
            "lecture_schedule": [
                {"sl_no": 1, "date": "01-09-2026", "unit": 1, "topic": "Arrays", "assessment_tool": "Test-1, Quiz-1 - Units 1-2"},
                {"sl_no": 2, "date": "02-09-2026", "unit": 1, "topic": "Insertion", "assessment_tool": ""},
                {"sl_no": 3, "date": "03-09-2026", "unit": 2, "topic": "Linked lists", "assessment_tool": "Test-1, Quiz-1 - Units 1-2"},
            ],
        })
        pdf = lesson_plan_service.build_lesson_plan_pdf(plan)
        self.assertTrue(pdf.startswith(b"%PDF"))
        pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages)
        self.assertIn("UNIT-WISE COURSE CONTENTS", pdf_text)
        self.assertIn("Array representation", pdf_text)
        self.assertEqual(pdf_text.count("Test-1, Quiz-1"), 2)
        delivery_plan = pdf_text.split("COURSE DELIVERY PLAN:", 1)[1].split("TEXT BOOKS AND REFERENCE BOOKS:", 1)[0]
        self.assertNotIn("ABL", delivery_plan)
        self.assertIn("01-10-2026", pdf_text)
        self.assertIn("19-11-2026", pdf_text)


if __name__ == "__main__":
    unittest.main()
