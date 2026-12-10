"""Document upload + text extraction + RAG indexing."""
import os

from bson import ObjectId
from flask import Blueprint, g, jsonify, request
from werkzeug.utils import secure_filename

from config import config
from models import db
from services import document_service, rag_service
from utils.audit import log_action
from utils.security import lecturer_required
from utils.serialization import jsonify_doc

bp = Blueprint("documents", __name__, url_prefix="/api/documents")

VALID_TYPES = {"syllabus", "textbook", "reference_material", "notes", "previous_paper"}
UNIT_REQUIRED_TYPES = {"syllabus", "textbook", "reference_material", "notes"}


@bp.post("/upload")
@lecturer_required
def upload():
    subject_id = request.form.get("subject_id")
    doc_type = request.form.get("type")
    raw_unit_number = request.form.get("unit_number")
    file = request.files.get("file")

    if not subject_id or doc_type not in VALID_TYPES or not file:
        return jsonify({"error": "subject_id, valid type and file are required"}), 400
    if not ObjectId.is_valid(subject_id):
        return jsonify({"error": "invalid subject_id"}), 400
    subject = db.subjects().find_one({"_id": ObjectId(subject_id)})
    if not subject:
        return jsonify({"error": "subject not found"}), 404
    try:
        unit_number = int(raw_unit_number) if raw_unit_number not in (None, "") else None
    except (TypeError, ValueError):
        return jsonify({"error": "unit_number must be an integer"}), 400
    valid_units = {
        int(item["unit"])
        for item in subject.get("units", [])
        if isinstance(item, dict) and item.get("unit") is not None
    } or {1, 2, 3, 4, 5}
    if unit_number is not None and unit_number not in valid_units:
        return jsonify({"error": "unit_number is not configured for this subject"}), 400
    if doc_type in UNIT_REQUIRED_TYPES and unit_number is None:
        return jsonify({"error": "unit_number is required for this document type"}), 400

    filename = secure_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        return jsonify({"error": f"file type {ext} not allowed"}), 400

    raw = file.read()
    if len(raw) > config.MAX_CONTENT_MB * 1024 * 1024:
        return jsonify({"error": "file too large"}), 413

    try:
        text = document_service.extract_text(filename, raw)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"could not extract text: {exc}"}), 422
    cleaned = document_service.clean_text(text)
    if len(cleaned) < 20:
        return jsonify({"error": "no readable text found in document"}), 422

    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    stored_name = f"{subject_id}_{doc_type}_{db.utcnow().timestamp():.0f}_{filename}"
    with open(os.path.join(config.UPLOAD_DIR, stored_name), "wb") as fh:
        fh.write(raw)

    doc = {
        "subject_id": subject_id,
        "type": doc_type,
        "document_type": doc_type,
        "filename": filename,
        "stored_name": stored_name,
        "extracted_text": cleaned,
        "char_count": len(cleaned),
        "unit": unit_number,
        "unit_number": unit_number,
        "assigned_unit": unit_number,
        "detected_units": document_service.detect_units(cleaned),
        "uploaded_by": str(g.current_user["_id"]),
        "created_at": db.utcnow(),
    }
    res = db.documents().insert_one(doc)
    doc["_id"] = res.inserted_id

    chunks = document_service.chunk_text(
        cleaned,
        default_unit=unit_number,
        force_unit=unit_number if doc_type in UNIT_REQUIRED_TYPES else None,
    )
    indexed = rag_service.index_chunks(subject_id, str(res.inserted_id), doc_type, chunks)

    log_action("UPLOAD_DOCUMENT", subject_id=subject_id, doc_type=doc_type,
               filename=filename, chunks=indexed)
    out = jsonify_doc(doc)
    out.pop("extracted_text", None)
    out["chunks_indexed"] = indexed
    out["preview"] = cleaned[:500]
    return jsonify({"document": out}), 201


@bp.get("/<subject_id>")
@lecturer_required
def list_by_subject(subject_id):
    docs = list(db.documents().find({"subject_id": subject_id}).sort("created_at", -1))
    out = []
    for d in docs:
        j = jsonify_doc(d)
        j.pop("extracted_text", None)
        j["document_type"] = d.get("document_type", d.get("type"))
        j["unit_number"] = d.get("unit_number", d.get("assigned_unit", d.get("unit")))
        j["preview"] = (d.get("extracted_text") or "")[:400]
        out.append(j)
    return jsonify({"documents": out})


@bp.patch("/<document_id>/unit")
@lecturer_required
def assign_document_unit(document_id):
    if not ObjectId.is_valid(document_id):
        return jsonify({"error": "invalid document_id"}), 400
    doc = db.documents().find_one({"_id": ObjectId(document_id)})
    if not doc:
        return jsonify({"error": "not found"}), 404

    data = request.get_json(force=True) or {}
    raw_unit_number = data.get("unit_number")
    if isinstance(raw_unit_number, bool):
        return jsonify({"error": "unit_number must be an integer or null"}), 400
    try:
        if isinstance(raw_unit_number, float) and not raw_unit_number.is_integer():
            raise ValueError
        unit_number = int(raw_unit_number) if raw_unit_number is not None else None
    except (TypeError, ValueError):
        return jsonify({"error": "unit_number must be an integer or null"}), 400

    if unit_number is not None:
        subject = db.subjects().find_one({"_id": ObjectId(doc["subject_id"])})
        valid_units = {
            int(item["unit"])
            for item in (subject or {}).get("units", [])
            if isinstance(item, dict) and item.get("unit") is not None
        } or {1, 2, 3, 4, 5}
        if unit_number not in valid_units:
            return jsonify({"error": "unit_number is not configured for this subject"}), 400

    document_id = str(doc["_id"])
    metadata = {
        "unit": unit_number,
        "unit_number": unit_number,
        "assigned_unit": unit_number,
    }
    db.documents().update_one({"_id": doc["_id"]}, {"$set": metadata})
    db.chunks().update_many(
        {"document_id": document_id},
        {"$set": metadata},
    )
    log_action("ASSIGN_DOCUMENT_UNIT", document_id=document_id, unit_number=unit_number)
    return jsonify({"message": "unit assignment updated", "unit_number": unit_number})


@bp.delete("/<document_id>")
@lecturer_required
def delete_document(document_id):
    if not ObjectId.is_valid(document_id):
        return jsonify({"error": "invalid document_id"}), 400
    doc = db.documents().find_one({"_id": ObjectId(document_id)})
    if not doc:
        return jsonify({"error": "not found"}), 404

    stored_name = doc.get("stored_name")
    if stored_name:
        if os.path.basename(stored_name) != stored_name:
            return jsonify({"error": "stored file path is invalid"}), 500
        stored_path = os.path.join(config.UPLOAD_DIR, stored_name)
        if os.path.isfile(stored_path):
            try:
                os.remove(stored_path)
            except OSError as exc:
                return jsonify({"error": f"could not delete stored file: {exc}"}), 500

    db.chunks().delete_many({"document_id": document_id})
    db.documents().delete_one({"_id": doc["_id"]})
    log_action("DELETE_DOCUMENT", document_id=document_id)
    return jsonify({"message": "deleted"})
