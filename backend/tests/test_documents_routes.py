import io
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from bson import ObjectId
from flask import Flask

from routes import documents
from utils.security import create_access_token


class TestDocumentRoutes(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(documents.bp)
        self.client = self.app.test_client()
        self.user = {
            "_id": ObjectId(),
            "email": "documents-test@example.invalid",
            "role": "lecturer",
            "name": "Documents test",
        }
        self.headers = {"Authorization": f"Bearer {create_access_token(self.user)}"}
        self.subject_id = ObjectId()
        self.subject = {
            "_id": self.subject_id,
            "units": [{"unit": 1, "title": "Unit One"}, {"unit": 2, "title": "Unit Two"}],
        }

    def test_unit_upload_persists_unit_metadata_and_forces_chunk_scope(self):
        document_id = ObjectId()
        collection = Mock()
        collection.insert_one.return_value.inserted_id = document_id
        text = "Unit 1: This file name and content do not override the selected unit. " * 30

        with tempfile.TemporaryDirectory() as upload_dir, \
                patch.object(documents.config, "UPLOAD_DIR", upload_dir), \
                patch("utils.security.db.users") as users, \
                patch.object(documents.db, "subjects") as subjects, \
                patch.object(documents.db, "documents", return_value=collection), \
                patch.object(documents, "log_action"), \
                patch.object(documents.document_service, "extract_text", return_value=text), \
                patch.object(documents.document_service, "chunk_text", wraps=documents.document_service.chunk_text) as chunk_text, \
                patch.object(documents.rag_service, "index_chunks", return_value=2):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            response = self.client.post(
                "/api/documents/upload",
                headers=self.headers,
                data={
                    "subject_id": str(self.subject_id),
                    "type": "notes",
                    "unit_number": "2",
                    "file": (io.BytesIO(b"document bytes"), "Module_1.txt"),
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 201)
        stored_doc = collection.insert_one.call_args.args[0]
        self.assertEqual(stored_doc["subject_id"], str(self.subject_id))
        self.assertEqual(stored_doc["unit_number"], 2)
        self.assertEqual(stored_doc["document_type"], "notes")
        self.assertTrue(stored_doc["extracted_text"])
        self.assertEqual(chunk_text.call_args.kwargs["force_unit"], 2)
        self.assertEqual(response.get_json()["document"]["id"], str(document_id))

    def test_unit_material_upload_requires_explicit_unit(self):
        collection = Mock()
        with patch("utils.security.db.users") as users, \
                patch.object(documents.db, "subjects") as subjects, \
                patch.object(documents.db, "documents", return_value=collection), \
                patch.object(documents, "log_action"):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            response = self.client.post(
                "/api/documents/upload",
                headers=self.headers,
                data={
                    "subject_id": str(self.subject_id),
                    "type": "notes",
                    "file": (io.BytesIO(b"document bytes"), "notes.txt"),
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 400)
        collection.insert_one.assert_not_called()

    def test_manual_assignment_updates_document_and_all_chunks(self):
        document_id = ObjectId()
        stored_doc = {"_id": document_id, "subject_id": str(self.subject_id), "type": "notes"}
        docs_collection = Mock()
        docs_collection.find_one.return_value = stored_doc

        with patch("utils.security.db.users") as users, \
                patch.object(documents.db, "subjects") as subjects, \
                patch.object(documents.db, "documents", return_value=docs_collection), \
        patch.object(documents.db, "chunks") as chunks, \
        patch.object(documents, "log_action"):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.return_value = self.subject
            response = self.client.patch(
                f"/api/documents/{document_id}/unit",
                headers=self.headers,
                json={"unit_number": 2},
            )

        self.assertEqual(response.status_code, 200)
        metadata = {"unit": 2, "unit_number": 2, "assigned_unit": 2}
        docs_collection.update_one.assert_called_once_with(
            {"_id": document_id}, {"$set": metadata}
        )
        chunks.return_value.update_many.assert_called_once_with(
            {"document_id": str(document_id)},
            {"$set": metadata},
        )

    def test_deletion_removes_stored_file_and_document_chunks(self):
        document_id = ObjectId()
        stored_name = "subject_notes_123_material.txt"
        doc = {
            "_id": document_id,
            "subject_id": str(self.subject_id),
            "stored_name": stored_name,
        }
        docs_collection = Mock()
        docs_collection.find_one.return_value = doc
        chunks_collection = Mock()

        with tempfile.TemporaryDirectory() as upload_dir, \
                patch.object(documents.config, "UPLOAD_DIR", upload_dir), \
                patch("utils.security.db.users") as users, \
                patch.object(documents.db, "documents", return_value=docs_collection), \
                patch.object(documents.db, "chunks", return_value=chunks_collection), \
                patch.object(documents, "log_action"):
            stored_path = os.path.join(upload_dir, stored_name)
            with open(stored_path, "wb") as stored_file:
                stored_file.write(b"uploaded")
            users.return_value.find_one.return_value = self.user
            response = self.client.delete(
                f"/api/documents/{document_id}", headers=self.headers
            )

            self.assertFalse(os.path.exists(stored_path))

        self.assertEqual(response.status_code, 200)
        chunks_collection.delete_many.assert_called_once_with(
            {"document_id": str(document_id)}
        )
        docs_collection.delete_one.assert_called_once_with({"_id": document_id})


if __name__ == "__main__":
    unittest.main()
