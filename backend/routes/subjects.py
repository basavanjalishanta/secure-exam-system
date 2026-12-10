"""Subject management."""
from bson import ObjectId
from flask import Blueprint, g, jsonify, request

from models import db
from utils.audit import log_action
from utils.security import admin_required, lecturer_required
from utils.serialization import jsonify_doc

bp = Blueprint("subjects", __name__, url_prefix="/api/subjects")


@bp.get("")
@lecturer_required
def list_subjects():
    subjects = list(db.subjects().find().sort("name", 1))
    return jsonify({"subjects": jsonify_doc(subjects)})


@bp.get("/<subject_id>")
@lecturer_required
def get_subject(subject_id):
    s = db.subjects().find_one({"_id": ObjectId(subject_id)})
    if not s:
        return jsonify({"error": "not found"}), 404
    counts = {
        "documents": db.documents().count_documents({"subject_id": subject_id}),
        "questions": db.question_bank().count_documents({"subject_id": subject_id}),
        "papers": db.question_papers().count_documents({"subject_id": subject_id}),
    }
    out = jsonify_doc(s)
    out["counts"] = counts
    return jsonify({"subject": out})


@bp.post("")
@lecturer_required
def create_subject():
    data = request.get_json(force=True) or {}
    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip().upper()
    if not name or not code:
        return jsonify({"error": "name and code required"}), 400
    if db.subjects().find_one({"code": code}):
        return jsonify({"error": "Subject code already exists"}), 409
    units = []
    for u in data.get("units", []):
        if isinstance(u, dict):
            units.append({"unit": int(u.get("unit")), "title": u.get("title", "")})
        else:
            units.append({"unit": int(u), "title": ""})
    doc = {
        "name": name,
        "code": code,
        "semester": int(data.get("semester", 1)),
        "units": units or [{"unit": i, "title": ""} for i in range(1, 6)],
        "created_by": str(g.current_user["_id"]),
        "created_at": db.utcnow(),
    }
    res = db.subjects().insert_one(doc)
    doc["_id"] = res.inserted_id
    log_action("CREATE_SUBJECT", subject_code=code)
    return jsonify({"subject": jsonify_doc(doc)}), 201


@bp.patch("/<subject_id>")
@lecturer_required
def update_subject(subject_id):
    if not ObjectId.is_valid(subject_id):
        return jsonify({"error": "not found"}), 404
    subject_object_id = ObjectId(subject_id)
    subject = db.subjects().find_one({"_id": subject_object_id})
    if not subject:
        return jsonify({"error": "not found"}), 404

    data = request.get_json(force=True) or {}
    update = {}
    if "name" in data:
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            return jsonify({"error": "name is required"}), 400
        update["name"] = name.strip()
    if "code" in data:
        code = data.get("code")
        if not isinstance(code, str) or not code.strip():
            return jsonify({"error": "code is required"}), 400
        code = code.strip().upper()
        duplicate = db.subjects().find_one({"code": code, "_id": {"$ne": subject_object_id}})
        if duplicate:
            return jsonify({"error": "Subject code already exists"}), 409
        update["code"] = code
    if "semester" in data:
        try:
            semester = int(data["semester"])
        except (TypeError, ValueError):
            return jsonify({"error": "semester must be between 1 and 10"}), 400
        if not 1 <= semester <= 10:
            return jsonify({"error": "semester must be between 1 and 10"}), 400
        update["semester"] = semester
    if "units" in data:
        if not isinstance(data["units"], list):
            return jsonify({"error": "units must be a list"}), 400
        update["units"] = [
            {"unit": int(u.get("unit")), "title": u.get("title", "")} if isinstance(u, dict)
            else {"unit": int(u), "title": ""}
            for u in data["units"]
        ]
    if not update:
        return jsonify({"error": "No subject changes were provided"}), 400

    db.subjects().update_one({"_id": subject_object_id}, {"$set": update})
    updated = db.subjects().find_one({"_id": subject_object_id})
    log_action(
        "UPDATE_SUBJECT",
        subject_id=subject_id,
        changed_fields=sorted(update.keys()),
    )
    return jsonify({"subject": jsonify_doc(updated)})


@bp.delete("/<subject_id>")
@admin_required
def delete_subject(subject_id):
    db.subjects().delete_one({"_id": ObjectId(subject_id)})
    db.documents().delete_many({"subject_id": subject_id})
    db.chunks().delete_many({"subject_id": subject_id})
    log_action("DELETE_SUBJECT", subject_id=subject_id)
    return jsonify({"message": "deleted"})
