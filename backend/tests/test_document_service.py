import unittest

from services import document_service


class TestDocumentUnitAssignment(unittest.TestCase):
    def test_module_filename_provides_unit_when_text_has_no_unit_header(self):
        self.assertEqual(document_service.infer_unit_from_filename("Module_3.pdf"), 3)
        self.assertEqual(document_service.infer_unit_from_filename("unit-2-notes.docx"), 2)
        self.assertIsNone(document_service.infer_unit_from_filename("course_notes.pdf"))

    def test_explicit_text_unit_takes_precedence_over_filename(self):
        self.assertEqual(
            document_service.infer_document_unit(
                "Module_3.pdf",
                [{"unit": 2, "title": "Explicit unit heading"}],
            ),
            2,
        )

    def test_default_unit_is_applied_to_chunks_without_headings(self):
        text = "Topic content without a unit heading. " * 120

        chunks = document_service.chunk_text(text, default_unit=3)

        self.assertGreater(len(chunks), 1)
        self.assertEqual({chunk["unit"] for chunk in chunks}, {3})

    def test_explicit_chunk_heading_overrides_default_unit(self):
        chunks = document_service.chunk_text(
            "Unit 2: Explicit content. " + "More course content. " * 100,
            default_unit=3,
        )

        self.assertEqual(chunks[0]["unit"], 2)

    def test_explicit_unit_upload_can_force_every_chunk_to_one_unit(self):
        chunks = document_service.chunk_text(
            "Unit 1: This heading conflicts with the selected upload unit. " + "Course content. " * 100,
            default_unit=3,
            force_unit=3,
        )

        self.assertGreater(len(chunks), 1)
        self.assertEqual({chunk["unit_number"] for chunk in chunks}, {3})


if __name__ == "__main__":
    unittest.main()
