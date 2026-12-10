import unittest
from unittest.mock import Mock, patch

from bson import ObjectId
from flask import Flask

from routes import lesson_plans
from utils.security import create_access_token


class TestLessonPlanRoutes(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(lesson_plans.bp)
        self.client = self.app.test_client()
        self.user = {
            "_id": ObjectId(),
            "email": "lesson-plan-test@example.invalid",
            "role": "lecturer",
            "name": "Lesson plan test",
        }
        self.headers = {"Authorization": f"Bearer {create_access_token(self.user)}"}
        self.plan_id = ObjectId()
        self.plan = {
            "_id": self.plan_id,
            "subject_id": str(ObjectId()),
            "course_title": "Data Structures",
            "course_code": "DS201",
            "semester_start_date": "2026-09-01",
            "total_contact_hours": 42,
            "lecture_schedule": [{"sl_no": 1, "date": "01-09-2026", "unit": 1, "topic": "Arrays"}],
            "course_outcomes": [],
        }

    def test_get_plan_returns_public_id_for_preview_and_export(self):
        collection = Mock()
        collection.find_one.return_value = self.plan
        with patch("utils.security.db.users") as users, patch.object(lesson_plans.db, "lesson_plans", return_value=collection):
            users.return_value.find_one.return_value = self.user
            response = self.client.get(f"/api/lesson-plans/{self.plan_id}", headers=self.headers)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["lesson_plan"]["id"], str(self.plan_id))

    def test_preview_edits_are_saved_and_pdf_uses_saved_plan(self):
        collection = Mock()
        collection.find_one.return_value = self.plan
        with patch("utils.security.db.users") as users, \
                patch.object(lesson_plans.db, "lesson_plans", return_value=collection), \
                patch.object(lesson_plans, "log_action"), \
                patch.object(lesson_plans.lesson_plan_service, "build_lesson_plan_pdf", return_value=b"%PDF-test"):
            users.return_value.find_one.return_value = self.user
            edited = self.client.put(
                f"/api/lesson-plans/{self.plan_id}",
                headers=self.headers,
                json={
                    "semester_start_date": "2026-09-08",
                    "lecture_schedule": [{"sl_no": 1, "date": "08-09-2026", "unit": 1, "topic": "Updated arrays"}],
                    "test_schedule": {"quiz_1": "08-10-2026", "quiz_2": "19-11-2026"},
                },
            )
            pdf = self.client.get(f"/api/lesson-plans/{self.plan_id}/export-pdf", headers=self.headers)

        self.assertEqual(edited.status_code, 200)
        saved_fields = collection.update_one.call_args.args[1]["$set"]
        self.assertEqual(saved_fields["semester_start_date"], "2026-09-08")
        self.assertEqual(saved_fields["test_schedule"]["quiz_2"], "19-11-2026")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))

    def test_duplicate_quiz_dates_are_rejected(self):
        with patch("utils.security.db.users") as users:
            users.return_value.find_one.return_value = self.user
            response = self.client.put(
                f"/api/lesson-plans/{self.plan_id}",
                headers=self.headers,
                json={"test_schedule": {"quiz_1": "01-10-2026", "quiz_2": "01-10-2026"}},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("different dates", response.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
