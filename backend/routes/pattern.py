"""Previous-paper pattern analysis + pattern selection + custom pattern management."""
from bson import ObjectId
from flask import Blueprint, g, jsonify, request

from models import db
from services import pattern_service
from utils.audit import log_action
from utils.security import lecturer_required

bp = Blueprint("pattern", __name__, url_prefix="/api/pattern")


# ── helpers ────────────────────────────────────────────────────────────────────

def _validate_custom_pattern(data: dict) -> list[str]:
    """Return a list of validation error messages (empty = valid)."""
    errors: list[str] = []

    name = (data.get("name") or "").strip()
    if not name:
        errors.append("Pattern name is required.")

    units_raw = data.get("units")
    try:
        units = int(units_raw)
        if units < 1:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("units must be a positive integer.")
        return errors  # can't validate further without valid unit count

    total_marks_raw = data.get("total_marks")
    try:
        total_marks = int(total_marks_raw)
        if total_marks < 1:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("total_marks must be a positive integer.")
        return errors

    sections = data.get("sections") or []
    if not sections:
        errors.append("At least one section is required.")
        return errors

    section_total = 0
    for idx, sec in enumerate(sections):
        try:
            sec_total = int(sec.get("total", 0))
            sec_count = int(sec.get("count", 0))
            sec_marks_each = int(sec.get("marks_each", 0))
        except (TypeError, ValueError):
            errors.append(f"Section {idx + 1}: count, marks_each and total must be integers.")
            continue
        if sec_count < 1:
            errors.append(f"Section {idx + 1}: count must be >= 1.")
        if sec_marks_each < 1:
            errors.append(f"Section {idx + 1}: marks_each must be >= 1.")
        expected = sec_count * sec_marks_each
        if sec_total != expected:
            errors.append(
                f"Section {idx + 1}: total ({sec_total}) must equal count × marks_each ({expected})."
            )
        section_total += sec_total

    # unit_or / sub_parts patterns: validate sub_parts sum = marks_per_question
    sub_parts = data.get("sub_parts")
    if sub_parts:
        try:
            sp = [int(m) for m in sub_parts]
        except (TypeError, ValueError):
            errors.append("sub_parts must be a list of integers.")
            sp = []
        if sp:
            sp_sum = sum(sp)
            marks_per_q_raw = data.get("marks_per_question")
            if marks_per_q_raw is not None:
                try:
                    mpq = int(marks_per_q_raw)
                    if sp_sum != mpq:
                        errors.append(
                            f"sub_parts sum ({sp_sum}) must equal marks_per_question ({mpq})."
                        )
                except (TypeError, ValueError):
                    errors.append("marks_per_question must be an integer.")
            # Validate total_marks vs units * sub_parts_sum
            expected_total = units * sp_sum
            if total_marks != expected_total:
                errors.append(
                    f"total_marks ({total_marks}) must equal units × sub_parts_sum "
                    f"({units} × {sp_sum} = {expected_total}) for a unit-OR pattern."
                )
    elif section_total != total_marks:
        errors.append(
            f"Sum of section totals ({section_total}) must equal total_marks ({total_marks})."
        )

    return errors


# ── predefined patterns ─────────────────────────────────────────────────────────

@bp.get("/defaults")
@lecturer_required
def defaults():
    return jsonify({"patterns": pattern_service.default_patterns()})


# ── previous-paper analysis ────────────────────────────────────────────────────

@bp.post("/analyze")
@lecturer_required
def analyze():
    data = request.get_json(force=True) or {}
    subject_id = data.get("subject_id")
    if not subject_id:
        return jsonify({"error": "subject_id required"}), 400
    docs = list(db.documents().find({"subject_id": subject_id, "type": "previous_paper"}))
    if not docs:
        return jsonify({"error": "No previous question papers uploaded for this subject"}), 404

    papers = [
        {
            "filename": d.get("filename") or d.get("original_name") or f"Paper {index + 1}",
            "text": d.get("extracted_text", ""),
        }
        for index, d in enumerate(docs)
    ]
    result = pattern_service.analyze_papers(papers)
    db.subjects().update_one(
        {"_id": ObjectId(subject_id)}, {"$set": {"pattern_analysis": result}}
    )
    log_action("ANALYZE_PATTERN", subject_id=subject_id,
               papers=len(docs), questions=result.get("questions_found"))
    return jsonify({"analysis": result})


# ── select pattern ─────────────────────────────────────────────────────────────

@bp.post("/select")
@lecturer_required
def select():
    """Persist the chosen pattern (auto-selected or manual) for a subject."""
    data = request.get_json(force=True) or {}
    subject_id = data.get("subject_id")
    mode = data.get("mode", "auto")  # auto | manual
    subject = db.subjects().find_one({"_id": ObjectId(subject_id)}) if subject_id else None
    if not subject:
        return jsonify({"error": "subject not found"}), 404

    if mode == "manual" and data.get("pattern"):
        pattern = data["pattern"]
    else:
        analysis = subject.get("pattern_analysis") or {}
        pattern = analysis.get("suggested_pattern") or pattern_service.default_patterns()[0]

    pattern = pattern_service.normalize_pattern(pattern)
    pattern.setdefault("total_marks", sum(s["total"] for s in pattern["sections"]))
    db.subjects().update_one(
        {"_id": ObjectId(subject_id)},
        {"$set": {"selected_pattern": pattern, "pattern_mode": mode}},
    )
    log_action("SELECT_PATTERN", subject_id=subject_id, mode=mode,
               total_marks=pattern["total_marks"])
    return jsonify({"pattern": pattern, "mode": mode})


# ── custom pattern CRUD ────────────────────────────────────────────────────────

@bp.get("/custom")
@lecturer_required
def list_custom():
    """List all custom patterns created by the current user (or all, for admin)."""
    user = g.current_user
    query = {} if user["role"] == "admin" else {
        "$or": [
            {"created_by": str(user["_id"])},
            {"public": True},
        ]
    }
    patterns = list(db.exam_patterns().find(query).sort("created_at", -1))
    out = []
    for p in patterns:
        d = {
            "id": str(p["_id"]),
            "name": p.get("name", ""),
            "description": p.get("description", ""),
            "total_marks": p.get("total_marks"),
            "units": p.get("units"),
            "sub_parts": p.get("sub_parts"),
            "sections": p.get("sections", []),
            "format": p.get("format"),
            "marks_per_question": p.get("marks_per_question"),
            "or_choice": p.get("or_choice", False),
            "num_or_choices": p.get("num_or_choices", 1),
            "instructions": p.get("instructions", ""),
            "subject_id": p.get("subject_id"),
            "created_by": p.get("created_by"),
            "created_by_name": p.get("created_by_name", ""),
            "created_at": p["created_at"].isoformat() if p.get("created_at") else None,
        }
        out.append(d)
    return jsonify({"patterns": out})


@bp.post("/custom")
@lecturer_required
def create_custom():
    """Create a new custom pattern."""
    data = request.get_json(force=True) or {}
    errors = _validate_custom_pattern(data)
    if errors:
        return jsonify({"error": " | ".join(errors), "details": errors}), 400

    sub_parts = data.get("sub_parts")
    has_or = bool(sub_parts)
    doc = {
        "name": data["name"].strip(),
        "description": (data.get("description") or "").strip(),
        "total_marks": int(data["total_marks"]),
        "units": int(data["units"]),
        "sections": data.get("sections") or [],
        "format": "unit_or" if has_or else data.get("format", "sectional"),
        "sub_parts": [int(m) for m in sub_parts] if sub_parts else None,
        "marks_per_question": int(data["marks_per_question"]) if data.get("marks_per_question") else None,
        "or_choice": bool(data.get("or_choice", has_or)),
        "num_or_choices": int(data.get("num_or_choices") or 1),
        "instructions": (data.get("instructions") or "").strip(),
        "subject_id": data.get("subject_id"),
        "created_by": str(g.current_user["_id"]),
        "created_by_name": g.current_user["name"],
        "is_custom": True,
        "created_at": db.utcnow(),
        "updated_at": db.utcnow(),
    }
    result = db.exam_patterns().insert_one(doc)
    pattern_id = str(result.inserted_id)
    log_action("CREATE_CUSTOM_PATTERN", pattern_id=pattern_id, name=doc["name"])
    doc["id"] = pattern_id
    del doc["_id"]
    doc["created_at"] = doc["created_at"].isoformat()
    doc["updated_at"] = doc["updated_at"].isoformat()
    return jsonify({"pattern": doc}), 201


@bp.get("/custom/<pattern_id>")
@lecturer_required
def get_custom(pattern_id):
    p = db.exam_patterns().find_one({"_id": ObjectId(pattern_id)})
    if not p:
        return jsonify({"error": "not found"}), 404
    user = g.current_user
    if user["role"] != "admin" and p.get("created_by") != str(user["_id"]) and not p.get("public"):
        return jsonify({"error": "Access Denied"}), 403
    p["id"] = str(p.pop("_id"))
    if p.get("created_at"):
        p["created_at"] = p["created_at"].isoformat()
    if p.get("updated_at"):
        p["updated_at"] = p["updated_at"].isoformat()
    return jsonify({"pattern": p})


@bp.put("/custom/<pattern_id>")
@lecturer_required
def update_custom(pattern_id):
    p = db.exam_patterns().find_one({"_id": ObjectId(pattern_id)})
    if not p:
        return jsonify({"error": "not found"}), 404
    user = g.current_user
    if user["role"] != "admin" and p.get("created_by") != str(user["_id"]):
        return jsonify({"error": "Access Denied"}), 403

    data = request.get_json(force=True) or {}
    errors = _validate_custom_pattern(data)
    if errors:
        return jsonify({"error": " | ".join(errors), "details": errors}), 400

    sub_parts = data.get("sub_parts")
    has_or = bool(sub_parts)
    update_fields = {
        "name": data["name"].strip(),
        "description": (data.get("description") or "").strip(),
        "total_marks": int(data["total_marks"]),
        "units": int(data["units"]),
        "sections": data.get("sections") or [],
        "format": "unit_or" if has_or else data.get("format", "sectional"),
        "sub_parts": [int(m) for m in sub_parts] if sub_parts else None,
        "marks_per_question": int(data["marks_per_question"]) if data.get("marks_per_question") else None,
        "or_choice": bool(data.get("or_choice", has_or)),
        "num_or_choices": int(data.get("num_or_choices") or 1),
        "instructions": (data.get("instructions") or "").strip(),
        "updated_at": db.utcnow(),
    }
    db.exam_patterns().update_one({"_id": ObjectId(pattern_id)}, {"$set": update_fields})
    log_action("UPDATE_CUSTOM_PATTERN", pattern_id=pattern_id, name=update_fields["name"])
    update_fields["id"] = pattern_id
    update_fields["updated_at"] = update_fields["updated_at"].isoformat()
    return jsonify({"pattern": update_fields})


@bp.delete("/custom/<pattern_id>")
@lecturer_required
def delete_custom(pattern_id):
    p = db.exam_patterns().find_one({"_id": ObjectId(pattern_id)})
    if not p:
        return jsonify({"error": "not found"}), 404
    user = g.current_user
    if user["role"] != "admin" and p.get("created_by") != str(user["_id"]):
        return jsonify({"error": "Access Denied"}), 403
    db.exam_patterns().delete_one({"_id": ObjectId(pattern_id)})
    log_action("DELETE_CUSTOM_PATTERN", pattern_id=pattern_id, name=p.get("name"))
    return jsonify({"message": "Pattern deleted."})


@bp.post("/custom/<pattern_id>/duplicate")
@lecturer_required
def duplicate_custom(pattern_id):
    p = db.exam_patterns().find_one({"_id": ObjectId(pattern_id)})
    if not p:
        return jsonify({"error": "not found"}), 404
    user = g.current_user
    if user["role"] != "admin" and p.get("created_by") != str(user["_id"]) and not p.get("public"):
        return jsonify({"error": "Access Denied"}), 403

    p.pop("_id")
    p["name"] = f"Copy of {p.get('name', 'Pattern')}"
    p["created_by"] = str(user["_id"])
    p["created_by_name"] = user["name"]
    p["created_at"] = db.utcnow()
    p["updated_at"] = db.utcnow()
    result = db.exam_patterns().insert_one(p)
    new_id = str(result.inserted_id)
    log_action("DUPLICATE_CUSTOM_PATTERN", source_id=pattern_id, new_id=new_id)
    return jsonify({"id": new_id, "name": p["name"]}), 201
