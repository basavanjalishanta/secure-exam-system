import io
import unittest

from pypdf import PdfReader

from services import pdf_service


class TestAnswerKeyPdf(unittest.TestCase):
    def test_answer_key_preserves_question_numbering_and_escapes_model_text(self):
        question = {
            "index": 4,
            "full_question_num": 3,
            "sub_part": "a",
            "question": "Compare A & B when x < y.",
            "answer": "A < B & C.",
            "marks": 6,
        }

        self.assertEqual(pdf_service._answer_key_question_number(question, 5), "Q03(a)")
        pdf = pdf_service.build_answer_key_pdf({"subject_name": "A & B"}, [question])
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_answer_key_pdf_rejects_missing_answers(self):
        with self.assertRaisesRegex(ValueError, "has no generated answer"):
            pdf_service.build_answer_key_pdf(
                {"subject_name": "Data Structures"},
                [{"question": "Explain a stack."}],
            )

    def test_question_paper_pdf_escapes_question_and_metadata(self):
        pdf = pdf_service.build_question_paper_pdf(
            {"subject_name": "A & B", "subject_code": "CS<1>"},
            [{"question": "Compare A & B when x < y.", "marks": 6, "unit": 1}],
        )

        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_question_paper_matches_reference_header_columns_and_numbering(self):
        questions = []
        for unit in range(1, 6):
            number = (unit - 1) * 2 + 1
            for full_number in (number, number + 1):
                for part, marks in zip(("a", "b", "c"), (8, 8, 4)):
                    questions.append({
                        "question": f"Explain an important concept in unit {unit} and provide a suitable example.",
                        "unit": unit, "full_question_num": full_number, "sub_part": part,
                        "marks": marks, "bl": 3, "co": unit, "po": 1, "pso": 1,
                        "is_or": full_number == number + 1,
                    })
        pdf = pdf_service.build_question_paper_pdf({
            "college_name": "Siddaganga Institute of Technology, Tumakuru - 572 103",
            "subject_code": "S6ISPEC012", "subject_name": "Generative AI and Prompt Engineering",
            "exam_name": "Even Semester B.E. Examinations", "date": "2025-06-01",
            "time": "3 Hours", "max_marks": 100,
            "instructions": ["1. Do not reveal your identity.", "2. Answer any five questions, one from each unit."],
        }, questions)
        reader = PdfReader(io.BytesIO(pdf))
        first_page = reader.pages[0].extract_text()
        all_text = "\n".join(page.extract_text() for page in reader.pages)
        for text in ("S6ISPEC012", "Generative AI and Prompt Engineering", "Time: 3 Hours",
                     "Max. Marks: 100", "Unit - I", "M", "BL", "CO", "PO", "PSO", "01 a)",
                     "OR", "Please Turn Over"):
            self.assertIn(text, all_text)
        self.assertGreaterEqual(len(reader.pages), 2)
        self.assertIn("-2-", reader.pages[1].extract_text())


if __name__ == "__main__":
    unittest.main()
