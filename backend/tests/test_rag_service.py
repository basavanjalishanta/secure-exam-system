import unittest
from unittest.mock import Mock, patch

from services import document_service, rag_service


class TestEmbeddingCache(unittest.TestCase):
    def setUp(self):
        with rag_service._EMBEDDING_CACHE_LOCK:
            rag_service._EMBEDDING_CACHE.clear()

    def tearDown(self):
        with rag_service._EMBEDDING_CACHE_LOCK:
            rag_service._EMBEDDING_CACHE.clear()

    def test_repeated_texts_use_the_cached_embedding(self):
        with patch.object(rag_service.config, "EMBEDDING_PROVIDER", "llama"), \
                patch.object(rag_service.config, "EMBEDDING_MODEL", "test-model"), \
                patch.object(
                    rag_service,
                    "_compute_embeddings",
                    return_value=[[0.1, 0.2], [0.3, 0.4]],
                ) as compute:
            first = rag_service.embed_texts(["previous question", "new question", "previous question"])
            second = rag_service.embed_texts(["previous question", "new question"])

        self.assertEqual(first, [[0.1, 0.2], [0.3, 0.4], [0.1, 0.2]])
        self.assertEqual(second, [[0.1, 0.2], [0.3, 0.4]])
        compute.assert_called_once_with(["previous question", "new question"])


class TestContextBuilding(unittest.TestCase):
    def test_long_first_passage_is_truncated_to_budget_instead_of_discarded(self):
        context = rag_service.build_context(
            [{"doc_type": "notes", "unit": 1, "text": "course content " * 200}],
            max_chars=1400,
        )

        self.assertTrue(context.startswith("[Source 1 | notes | unit 1]\n"))
        self.assertIn("course content", context)
        self.assertLessEqual(len(context), 1400)


class TestStoredEmbeddingDimensions(unittest.TestCase):
    def test_generation_duplicate_check_can_allow_historical_bank_matches(self):
        question_bank = Mock()
        with patch.object(rag_service.db, "question_bank", return_value=question_bank), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0]):
            is_duplicate, score, matched = rag_service.is_duplicate(
                "subject-id",
                "A question used in a previous paper.",
                include_question_bank=False,
            )

        self.assertFalse(is_duplicate)
        self.assertEqual(score, 0.0)
        self.assertIsNone(matched)
        question_bank.find.assert_not_called()

    def test_generation_duplicate_check_still_rejects_repeats_in_current_paper(self):
        question_bank = Mock()
        with patch.object(rag_service.db, "question_bank", return_value=question_bank), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0]), \
                patch.object(rag_service, "embed_texts", return_value=[[1.0, 0.0]]):
            is_duplicate, score, matched = rag_service.is_duplicate(
                "subject-id",
                "Explain how binary search works.",
                extra_pool=["Explain how binary search works."],
                include_question_bank=False,
            )

        self.assertTrue(is_duplicate)
        self.assertEqual(score, 1.0)
        self.assertEqual(matched, "Explain how binary search works.")
        question_bank.find.assert_not_called()

    def test_indexed_chunk_stores_unit_and_document_references(self):
        collection = Mock()
        with patch.object(rag_service.db, "chunks", return_value=collection), \
                patch.object(rag_service, "embed_texts", return_value=[[0.2, 0.8]]):
            indexed = rag_service.index_chunks(
                "subject-id",
                "document-id",
                "reference_material",
                [{"text": "Unit-specific source.", "unit": 2, "unit_number": 2, "index": 0}],
            )

        self.assertEqual(indexed, 1)
        row = collection.insert_many.call_args.args[0][0]
        self.assertEqual(row["subject_id"], "subject-id")
        self.assertEqual(row["document_id"], "document-id")
        self.assertEqual(row["doc_type"], "reference_material")
        self.assertEqual(row["document_type"], "reference_material")
        self.assertEqual(row["unit_number"], 2)
        self.assertEqual(row["embedding"], [0.2, 0.8])

    def test_retrieval_deduplicates_repeated_chunks_from_uploaded_copies(self):
        rows = [
            {
                "_id": "copy-1",
                "text": "A stack follows last in first out order.",
                "embedding": [1.0, 0.0],
                "unit": 1,
                "unit_number": 1,
                "doc_type": "notes",
                "document_id": "doc-1",
            },
            {
                "_id": "copy-2",
                "text": "A stack follows last in first out order.",
                "embedding": [1.0, 0.0],
                "unit": 1,
                "unit_number": 1,
                "doc_type": "notes",
                "document_id": "doc-2",
            },
        ]
        chunk_collection = Mock()
        chunk_collection.distinct.return_value = ["doc-1", "doc-2"]
        chunk_collection.find.return_value = rows
        document_collection = Mock()
        document_collection.find.return_value = []

        with patch.object(rag_service.db, "chunks", return_value=chunk_collection), \
                patch.object(rag_service.db, "documents", return_value=document_collection), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0]):
            results = rag_service.retrieve("subject-id", "stack", unit=1, top_k=2)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["document_id"], "doc-1")

    def test_duplicate_check_reembeds_legacy_question_bank_vectors(self):
        row = {
            "_id": "legacy-question",
            "question": "Explain a primary key.",
            "embedding": [1.0, 0.0],
        }
        collection = Mock()
        collection.find.return_value = [row]

        with patch.object(rag_service.db, "question_bank", return_value=collection), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0, 0.0]), \
                patch.object(rag_service, "embed_texts", return_value=[[1.0, 0.0, 0.0]]):
            is_duplicate, score, matched = rag_service.is_duplicate(
                "subject-id", "Define a primary key."
            )

        self.assertTrue(is_duplicate)
        self.assertEqual(score, 1.0)
        self.assertEqual(matched, row["question"])
        collection.update_one.assert_called_once_with(
            {"_id": "legacy-question"},
            {"$set": {"embedding": [1.0, 0.0, 0.0]}},
        )

    def test_retrieval_reembeds_legacy_chunk_vectors(self):
        row = {
            "_id": "legacy-chunk",
            "text": "A primary key uniquely identifies each row.",
            "embedding": [1.0, 0.0],
            "unit": 1,
            "unit_number": 1,
            "doc_type": "syllabus",
            "document_id": "doc-id",
        }
        collection = Mock()
        collection.distinct.return_value = ["doc-id"]
        collection.find.return_value = [row]
        document_collection = Mock()
        document_collection.find.return_value = []

        with patch.object(rag_service.db, "chunks", return_value=collection), \
                patch.object(rag_service.db, "documents", return_value=document_collection), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0, 0.0]), \
                patch.object(rag_service, "embed_texts", return_value=[[1.0, 0.0, 0.0]]):
            results = rag_service.retrieve("subject-id", "primary key", unit=1)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["text"], row["text"])
        collection.update_one.assert_called_once_with(
            {"_id": "legacy-chunk"},
            {"$set": {"embedding": [1.0, 0.0, 0.0]}},
        )

    def test_cosine_reports_dimension_mismatch_without_numpy_dot_error(self):
        with self.assertRaisesRegex(ValueError, "Embedding dimensions do not match"):
            rag_service.cosine([1.0, 0.0, 0.0], [1.0, 0.0])

    def test_retrieve_indexes_existing_documents_that_have_no_chunks(self):
        row = {
            "_id": "new-chunk",
            "text": "A primary key uniquely identifies each row.",
            "embedding": [1.0, 0.0, 0.0],
            "unit": 1,
            "unit_number": 1,
            "doc_type": "syllabus",
            "document_id": "legacy-document",
        }
        chunk_collection = Mock()
        chunk_collection.distinct.return_value = []
        chunk_collection.find.return_value = [row]
        document_collection = Mock()
        document_collection.find.return_value = [{
            "_id": "legacy-document",
            "type": "syllabus",
            "extracted_text": "The uploaded course syllabus text.",
        }]

        with patch.object(rag_service.db, "chunks", return_value=chunk_collection), \
                patch.object(rag_service.db, "documents", return_value=document_collection), \
                patch.object(document_service, "chunk_text", return_value=[{"text": row["text"], "unit": 1}]), \
                patch.object(rag_service, "index_chunks", return_value=1) as index_chunks, \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0, 0.0]):
            results = rag_service.retrieve(
                "subject-id", "primary key", unit=1, doc_types=["syllabus"]
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["text"], row["text"])
        index_chunks.assert_called_once_with(
            "subject-id",
            "legacy-document",
            "syllabus",
            [{"text": row["text"], "unit": 1}],
        )

    def test_retrieve_backfills_unit_tags_for_existing_module_chunks(self):
        chunk_collection = Mock()
        chunk_collection.distinct.return_value = ["module-3"]
        chunk_collection.find.return_value = []
        document_collection = Mock()
        document_collection.find.return_value = [{
            "_id": "module-3",
            "filename": "Module_3.pdf",
            "detected_units": [],
            "type": "notes",
        }]

        with patch.object(rag_service.db, "chunks", return_value=chunk_collection), \
                patch.object(rag_service.db, "documents", return_value=document_collection), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0]):
            results = rag_service.retrieve(
                "subject-id", "course content", unit=3, doc_types=["notes"]
            )

        self.assertEqual(results, [])
        chunk_collection.update_one.assert_not_called()
        document_collection.update_one.assert_called_once_with(
            {"_id": "module-3"},
            {
                "$set": {
                    "unit": 3,
                    "unit_number": 3,
                    "assigned_unit": 3,
                    "document_type": "notes",
                }
            },
        )

    def test_unit_retrieval_uses_an_exact_unit_and_document_type_filter(self):
        rows = [
            {
                "_id": "unit-1",
                "text": "Unit one content.",
                "embedding": [1.0, 0.0],
                "unit": 1,
                "unit_number": 1,
                "doc_type": "notes",
                "document_id": "doc-1",
            },
            {
                "_id": "unit-2",
                "text": "Unit two content.",
                "embedding": [1.0, 0.0],
                "unit": 2,
                "unit_number": 2,
                "doc_type": "notes",
                "document_id": "doc-2",
            },
            {
                "_id": "unknown",
                "text": "Unassigned content.",
                "embedding": [1.0, 0.0],
                "unit": None,
                "unit_number": None,
                "doc_type": "notes",
                "document_id": "doc-3",
            },
        ]
        chunk_collection = Mock()
        chunk_collection.distinct.return_value = ["doc-1", "doc-2", "doc-3"]

        def find(query):
            if "$or" in query:
                return []
            return [
                row for row in rows
                if row.get("unit_number") == query.get("unit_number")
                and row.get("doc_type") in query["doc_type"]["$in"]
            ]

        chunk_collection.find.side_effect = find
        document_collection = Mock()
        document_collection.find.return_value = []

        with patch.object(rag_service.db, "chunks", return_value=chunk_collection), \
                patch.object(rag_service.db, "documents", return_value=document_collection), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0]):
            results = rag_service.retrieve(
                "subject-id",
                "course content",
                unit=2,
                doc_types=["notes", "reference_material"],
            )

        self.assertEqual([result["document_id"] for result in results], ["doc-2"])
        self.assertEqual(
            chunk_collection.find.call_args.args[0],
            {
                "subject_id": "subject-id",
                "unit_number": 2,
                "doc_type": {"$in": ["notes", "reference_material"]},
            },
        )

    def test_unknown_legacy_chunks_are_not_assigned_during_retrieval(self):
        legacy_chunk = {
            "_id": "unknown-chunk",
            "text": "Course content without an explicit unit.",
            "unit": None,
            "unit_number": None,
        }
        chunk_collection = Mock()
        chunk_collection.distinct.return_value = ["unknown-document"]

        def find(query, *_):
            if "$or" in query:
                return [legacy_chunk]
            return []

        chunk_collection.find.side_effect = find
        document_collection = Mock()
        document_collection.find.return_value = [{
            "_id": "unknown-document",
            "filename": "course_notes.pdf",
            "detected_units": [{"unit": 1, "title": "A unit mentioned in the text"}],
            "type": "notes",
            "extracted_text": "Course content without an explicit unit.",
        }]

        with patch.object(rag_service.db, "chunks", return_value=chunk_collection), \
                patch.object(rag_service.db, "documents", return_value=document_collection), \
                patch.object(rag_service, "embed_text", return_value=[1.0, 0.0]):
            results = rag_service.retrieve(
                "subject-id", "course content", unit=1, doc_types=["notes"]
            )

        self.assertEqual(results, [])
        chunk_collection.update_one.assert_not_called()
        document_collection.update_one.assert_not_called()


if __name__ == "__main__":
    unittest.main()
