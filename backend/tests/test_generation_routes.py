import unittest
from unittest.mock import patch

from bson import ObjectId
from flask import Flask

from routes import answers, papers
from utils.security import create_access_token


class TestGenerationRoutes(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(answers.bp)
        self.app.register_blueprint(papers.bp)
        self.client = self.app.test_client()
        self.user = {
            "_id": ObjectId(),
            "email": "generation-test@example.invalid",
            "role": "lecturer",
            "name": "Generation test",
        }
        self.token = create_access_token(self.user)
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.subject = {
            "_id": ObjectId(),
            "name": "Data Structures",
            "code": "DS101",
            "selected_pattern": None,
        }

    def test_paper_validation_rejects_marks_that_do_not_match_maximum(self):
        meta = {
            "college_name": "Example University", "department_name": "Computer Science",
            "institution_address": "Main Road", "academic_year": "2026-27",
            "semester_type": "Odd", "semester": 7, "section": "A",
            "subject_name": "Data Structures", "subject_code": "DS101",
            "faculty_name": "Dr. Example", "exam_name": "Quiz",
            "exam_month_year": "December 2026", "date": "2026-12-10",
            "time": "1 Hour", "max_marks": 10, "instructions": ["Answer all questions."],
        }
        questions = [{"question": "Explain a stack.", "marks": 8, "bl": 2, "full_question_num": 1}]
        self.assertIn("total 8", papers._paper_validation_error(meta, questions))

    def test_paper_validation_requires_matching_odd_even_semester(self):
        meta = {
            "college_name": "Example University", "department_name": "Computer Science",
            "institution_address": "Main Road", "academic_year": "2026-27",
            "semester_type": "Even", "semester": 7, "section": "A",
            "subject_name": "Data Structures", "subject_code": "DS101",
            "faculty_name": "Dr. Example", "exam_name": "Quiz",
            "exam_month_year": "December 2026", "date": "2026-12-10",
            "time": "1 Hour", "max_marks": 2, "instructions": ["Answer all questions."],
        }
        error = papers._paper_validation_error(meta, [{"question": "Explain a stack.", "marks": 2, "bl": 2}])
        self.assertIn("must be marked Odd", error)

    def test_paper_bloom_levels_follow_question_text_and_never_exceed_three(self):
        questions = [
            {"question": "Define a primary key.", "bl": 3},
            {"question": "Explain how a stack works.", "bl": 3},
            {"question": "Analyze stack operations.", "bl": 6},
        ]
        papers._assign_question_bloom_levels(questions)
        self.assertEqual([q["bl"] for q in questions], [1, 2, 3])
        self.assertEqual([q["bloom_level"] for q in questions], ["Remember", "Understand", "Apply"])

    def _paper_payload(self):
        return {
            "subject_id": str(self.subject["_id"]),
            "questions": [{"question": "Explain a stack.", "marks": 2, "bl": 2,
                           "unit": 1, "full_question_num": 1, "answer": "A stack is LIFO."}],
            "meta": {
                "college_name": "Example University", "department_name": "Computer Science",
                "institution_address": "Main Road", "academic_year": "2026-27",
                "semester_type": "Odd", "semester": 7, "section": "A",
                "subject_name": "Data Structures", "subject_code": "DS101",
                "faculty_name": "Dr. Example", "exam_name": "Quiz",
                "exam_month_year": "December 2026", "date": "2026-12-10",
                "time": "1 Hour", "max_marks": 2, "instructions": ["Answer all questions."],
            },
        }

    def test_preview_returns_pdf_without_persisting_paper(self):
        with patch("utils.security.db.users") as users, patch.object(
            papers.db, "subjects"
        ) as subjects, patch.object(papers.db, "question_papers") as saved, patch.object(
            papers.pdf_service, "build_question_paper_pdf", return_value=b"%PDF-preview"
        ) as build_pdf:
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            payload = self._paper_payload()
            payload["meta"] = {}
            response = self.client.post("/api/papers/preview", headers=self.headers, json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertEqual(response.data, b"%PDF-preview")
        build_pdf.assert_called_once()
        self.assertEqual(build_pdf.call_args.args[0]["max_marks"], 2)
        self.assertEqual(build_pdf.call_args.args[0]["college_name"], "Siddaganga Institute of Technology, Tumakuru - 572 103")
        saved.assert_not_called()

    def test_approval_encrypts_and_persists_the_validated_preview_input(self):
        encrypted = {"algorithm": "AES-256-GCM", "size_bytes": 128}
        with patch("utils.security.db.users") as users, patch.object(
            papers.db, "subjects"
        ) as subjects, patch.object(papers.db, "question_papers") as saved, patch.object(
            papers, "_store_questions_in_bank", return_value=0
        ), patch.object(papers.pdf_service, "build_question_paper_pdf", return_value=b"%PDF-final"), patch.object(
            papers.encryption_service, "encrypt_file", return_value=encrypted
        ) as encrypt, patch.object(papers, "log_action"):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            payload = self._paper_payload()
            payload["meta"] = {}
            response = self.client.post("/api/papers/generate", headers=self.headers, json=payload)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["paper"]["total_marks"], 2)
        paper_id = response.get_json()["paper"]["id"]
        encrypt.assert_any_call(b"%PDF-final", paper_id)
        encrypt.assert_any_call(unittest.mock.ANY, f"{paper_id}_key")
        saved.return_value.insert_one.assert_called_once()

    def test_secure_download_returns_decrypted_pdf_for_authorized_owner(self):
        paper_id = str(ObjectId())
        stored_paper = {
            "_id": ObjectId(paper_id), "subject_name": "Data Structures",
            "created_by": str(self.user["_id"]), "access_permissions": [str(self.user["_id"])],
            "encryption": {"paper": {"algorithm": "AES-256-GCM"}, "answer_key": None},
        }
        with patch("utils.security.db.users") as users, patch.object(
            papers.db, "question_papers"
        ) as papers_collection, patch.object(
            papers.encryption_service, "decrypt_file", return_value=b"%PDF-download"
        ) as decrypt, patch.object(papers, "log_action"):
            users.return_value.find_one.return_value = self.user
            papers_collection.return_value.find_one.return_value = stored_paper
            response = self.client.get(
                f"/api/papers/{paper_id}/download", headers=self.headers
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertEqual(response.data, b"%PDF-download")
        decrypt.assert_called_once_with(stored_paper["encryption"]["paper"])

    def test_paper_validation_does_not_require_answers(self):
        meta = {
            "college_name": "Example University", "department_name": "Computer Science",
            "institution_address": "Main Road", "academic_year": "2026-27",
            "semester_type": "Odd", "semester": 7, "section": "A",
            "subject_name": "Data Structures", "subject_code": "DS101",
            "faculty_name": "Dr. Example", "exam_name": "Quiz",
            "exam_month_year": "December 2026", "date": "2026-12-10",
            "time": "1 Hour", "max_marks": 2, "instructions": ["Answer all questions."],
        }
        self.assertIsNone(papers._paper_validation_error(
            meta, [{"question": "Explain a stack.", "marks": 2, "bl": 2}]
        ))

    def test_answer_route_rejects_malformed_question_before_model_call(self):
        with patch("utils.security.db.users") as users, patch.object(
            answers.db, "subjects"
        ) as subjects, patch.object(answers.ai_service, "generate_answer") as generate:
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            response = self.client.post(
                "/api/answers/generate",
                headers=self.headers,
                json={"subject_id": str(self.subject["_id"]), "questions": ["not a question object"]},
            )

        self.assertEqual(response.status_code, 400)
        generate.assert_not_called()

    def test_answer_route_requires_a_unit_before_retrieval(self):
        with patch("utils.security.db.users") as users, patch.object(
            answers.db, "subjects"
        ) as subjects, patch.object(answers.rag_service, "retrieve") as retrieve:
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            response = self.client.post(
                "/api/answers/generate",
                headers=self.headers,
                json={
                    "subject_id": str(self.subject["_id"]),
                    "questions": [{"question": "Explain a stack.", "marks": 2}],
                },
            )

        self.assertEqual(response.status_code, 400)
        retrieve.assert_not_called()

    def test_answer_retrieval_is_scoped_to_the_question_unit(self):
        with patch("utils.security.db.users") as users, patch.object(
            answers.db, "subjects"
        ) as subjects, patch.object(
            answers.rag_service,
            "retrieve",
            return_value=[{"text": "Unit 2 material", "unit": 2, "doc_type": "notes"}],
        ) as retrieve, patch.object(
            answers.rag_service, "build_context", return_value="Unit 2 material"
        ), patch.object(
            answers.ai_service, "generate_answer", return_value={
                "expected_answer": "Answer from Unit 2.",
                "points": [{"point": "Correct explanation.", "marks": 2, "alternatives": [], "partial_credit": "Partial marks."}],
                "total_marks": 2,
            }
        ):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = {
                **self.subject,
                "units": [{"unit": 1, "title": "Unit One"}, {"unit": 2, "title": "Unit Two"}],
            }
            response = self.client.post(
                "/api/answers/generate",
                headers=self.headers,
                json={
                    "subject_id": str(self.subject["_id"]),
                    "questions": [
                        {"question": "Explain a stack.", "unit": 2, "topic": "Stacks", "marks": 2}
                    ],
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["questions"][0]["unit"], 2)
        self.assertEqual(retrieve.call_args.kwargs["unit"], 2)
        self.assertIn("reference_material", retrieve.call_args.kwargs["doc_types"])

    def test_teacher_scheme_allows_generation_without_indexed_material(self):
        with patch("utils.security.db.users") as users, patch.object(
            answers.db, "subjects"
        ) as subjects, patch.object(answers.rag_service, "retrieve", return_value=[]), patch.object(
            answers.rag_service, "build_context", return_value=""
        ), patch.object(answers.ai_service, "generate_answer", return_value={
            "expected_answer": "OSI has seven layers.",
            "points": [{"point": "State seven layers", "marks": 2}],
            "total_marks": 2,
        }) as generate:
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            response = self.client.post(
                "/api/answers/generate", headers=self.headers,
                json={"subject_id": str(self.subject["_id"]), "questions": [{
                    "question": "Explain OSI.", "unit": 1, "marks": 2,
                    "teacher_scheme": "State seven layers",
                }]},
            )
        self.assertEqual(response.status_code, 200)
        generate.assert_called_once()
        self.assertEqual(response.get_json()["questions"][0]["answer"], "OSI has seven layers.")


if __name__ == "__main__":
    unittest.main()
