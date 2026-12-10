import unittest
from unittest.mock import patch

from bson import ObjectId
from flask import Flask

from routes import subjects as subjects_route
from utils.security import create_access_token


class TestSubjectMetadataUpdate(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(subjects_route.bp)
        self.client = self.app.test_client()
        self.user = {
            "_id": ObjectId(), "email": "subject-edit@example.invalid",
            "role": "lecturer", "name": "Subject Editor",
        }
        self.headers = {"Authorization": f"Bearer {create_access_token(self.user)}"}
        self.subject = {
            "_id": ObjectId(), "name": "Old Name", "code": "OLD101",
            "semester": 6, "units": [{"unit": 1, "title": "Unit One"}],
        }

    def test_name_and_code_update_preserves_id_and_only_changes_subject_metadata(self):
        updated = {**self.subject, "name": "New Name", "code": "NEW101"}
        with patch("utils.security.db.users") as users, \
                patch.object(subjects_route.db, "subjects") as subjects, \
                patch.object(subjects_route.db, "documents") as documents, \
                patch.object(subjects_route.db, "chunks") as chunks, \
                patch.object(subjects_route, "log_action"):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.side_effect = [self.subject, None, updated]
            response = self.client.patch(
                f"/api/subjects/{self.subject['_id']}", headers=self.headers,
                json={"name": " New Name ", "code": "new101"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["subject"]["id"], str(self.subject["_id"]))
        self.assertEqual(response.get_json()["subject"]["name"], "New Name")
        self.assertEqual(response.get_json()["subject"]["code"], "NEW101")
        subjects.return_value.update_one.assert_called_once_with(
            {"_id": self.subject["_id"]}, {"$set": {"name": "New Name", "code": "NEW101"}}
        )
        documents.assert_not_called()
        chunks.assert_not_called()

    def test_subject_code_must_not_duplicate_another_subject(self):
        duplicate = {"_id": ObjectId(), "code": "TAKEN"}
        with patch("utils.security.db.users") as users, \
                patch.object(subjects_route.db, "subjects") as subjects, \
                patch.object(subjects_route, "log_action"):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.side_effect = [self.subject, duplicate]
            response = self.client.patch(
                f"/api/subjects/{self.subject['_id']}", headers=self.headers,
                json={"code": "taken"},
            )

        self.assertEqual(response.status_code, 409)
        subjects.return_value.update_one.assert_not_called()

    def test_adding_units_updates_subject_metadata_without_touching_materials(self):
        units = [*self.subject["units"], {"unit": 2, "title": "New Unit"}]
        updated = {**self.subject, "units": units}
        with patch("utils.security.db.users") as users, \
                patch.object(subjects_route.db, "subjects") as subjects, \
                patch.object(subjects_route.db, "documents") as documents, \
                patch.object(subjects_route.db, "chunks") as chunks, \
                patch.object(subjects_route, "log_action"):
            users.return_value.find_one.return_value = self.user
            subjects.return_value.find_one.side_effect = [self.subject, updated]
            response = self.client.patch(
                f"/api/subjects/{self.subject['_id']}", headers=self.headers,
                json={"units": units},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["subject"]["units"], units)
        subjects.return_value.update_one.assert_called_once_with(
            {"_id": self.subject["_id"]}, {"$set": {"units": units}}
        )
        documents.assert_not_called()
        chunks.assert_not_called()


if __name__ == "__main__":
    unittest.main()
