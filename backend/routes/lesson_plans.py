"""Lesson Plan Management & Export endpoints."""
import io
from bson import ObjectId
from flask import Blueprint, g, jsonify, request, send_file

from models import db
from services.ai_service import AIProviderError
from services import lesson_plan_service
from utils.audit import log_action
from utils.security import lecturer_required
from utils.serialization import jsonify_doc

bp = Blueprint("lesson_plans", __name__, url_prefix="/api/lesson-plans")


@bp.post("/generate")
@lecturer_required
def generate():
    data = request.get_json(force=True) or {}
    subject_id = data.get("subject_id")
    if not subject_id:
        return jsonify({"error": "subject_id is required"}), 400

    try:
        plan = lesson_plan_service.generate_lesson_plan(subject_id, meta=data.get("meta"))
        log_action("GENERATE_LESSON_PLAN", subject_id=subject_id, contact_hours=plan.get("total_contact_hours"))
        return jsonify({"lesson_plan": jsonify_doc(plan)}), 200
    except AIProviderError as exc:
        return jsonify({"error": str(exc)}), 503
    except lesson_plan_service.LessonPlanInputError as val_err:
        return jsonify({"error": str(val_err)}), 400
    except ValueError as val_err:
        return jsonify({"error": str(val_err)}), 404
    except Exception as exc:
        return jsonify({"error": f"Failed to generate lesson plan: {exc}"}), 500


@bp.get("/subject/<subject_id>")
@lecturer_required
def get_by_subject(subject_id):
    plan = db.lesson_plans().find_one({"subject_id": subject_id})
    if not plan:
        return jsonify({"lesson_plan": None}), 200
    plan = lesson_plan_service.normalize_lesson_plan_data(plan)
    return jsonify({"lesson_plan": jsonify_doc(plan)}), 200


@bp.get("/<plan_id>")
@lecturer_required
def get_plan(plan_id):
    if not ObjectId.is_valid(plan_id):
        return jsonify({"error": "Invalid lesson plan id"}), 400
    plan = db.lesson_plans().find_one({"_id": ObjectId(plan_id)})
    if not plan:
        return jsonify({"error": "Lesson plan not found"}), 404
    plan = lesson_plan_service.enrich_legacy_plan_from_unit_materials(plan)
    return jsonify({"lesson_plan": jsonify_doc(lesson_plan_service.normalize_lesson_plan_data(plan))}), 200


@bp.put("/<plan_id>")
@lecturer_required
def update_plan(plan_id):
    if not ObjectId.is_valid(plan_id):
        return jsonify({"error": "Invalid lesson plan id"}), 400
    data = request.get_json(force=True) or {}
    test_schedule = data.get("test_schedule")
    if isinstance(test_schedule, dict):
        quiz_1 = str(test_schedule.get("quiz_1", "")).strip()
        quiz_2 = str(test_schedule.get("quiz_2", "")).strip()
        if quiz_1 and quiz_2 and quiz_1 == quiz_2:
            return jsonify({"error": "Quiz 1 and Quiz 2 must have different dates."}), 400
    plan = db.lesson_plans().find_one({"_id": ObjectId(plan_id)})
    if not plan:
        return jsonify({"error": "Lesson plan not found"}), 404

    # Persist edits made on the preview page while keeping identity, ownership,
    # approval state and creation metadata controlled by the service.
    allowed = [
        "course_title", "course_code", "semester", "academic_year", "semester_start_date", "weeks_per_sem", "classes_per_week",
        "class_duration", "total_contact_hours", "tutorial_hours", "l_t_p", "cie_marks",
        "see_marks", "duration_see", "section", "faculty_name", "designation", "department",
        "institution", "affiliation", "prerequisites", "course_objectives", "course_outcomes",
        "textbooks", "references", "lecture_schedule", "unit_contents", "test_schedule", "sample_questions",
        "institution_vision", "department_vision", "institution_missions", "department_missions",
        "program_educational_objectives", "knowledge_profile", "program_outcomes",
        "program_specific_outcomes", "co_po_matrix", "assessment_tools", "teaching_methodologies",
        "ict_tools", "teaching_hours_distribution", "tutorial_lab_components",
    ]
    update_data = {k: data[k] for k in allowed if k in data}
    update_data["updated_at"] = db.utcnow()

    db.lesson_plans().update_one({"_id": ObjectId(plan_id)}, {"$set": update_data})
    updated = lesson_plan_service.normalize_lesson_plan_data(
        db.lesson_plans().find_one({"_id": ObjectId(plan_id)})
    )
    log_action("UPDATE_LESSON_PLAN", plan_id=plan_id, subject_id=str(plan["subject_id"]))
    return jsonify({"lesson_plan": jsonify_doc(updated)}), 200


@bp.post("/<plan_id>/approve")
@lecturer_required
def approve_plan(plan_id):
    plan = db.lesson_plans().find_one({"_id": ObjectId(plan_id)})
    if not plan:
        return jsonify({"error": "Lesson plan not found"}), 404

    db.lesson_plans().update_one(
        {"_id": ObjectId(plan_id)},
        {"$set": {"approved": True, "approved_by": str(g.current_user["_id"]), "approved_at": db.utcnow()}},
    )
    log_action("APPROVE_LESSON_PLAN", plan_id=plan_id, subject_id=str(plan["subject_id"]))
    return jsonify({"message": "Lesson plan successfully approved"}), 200


@bp.get("/<plan_id>/export-pdf")
@lecturer_required
def export_pdf(plan_id):
    plan = db.lesson_plans().find_one({"_id": ObjectId(plan_id)})
    if not plan:
        return jsonify({"error": "Lesson plan not found"}), 404

    plan = lesson_plan_service.enrich_legacy_plan_from_unit_materials(plan)
    plan = lesson_plan_service.normalize_lesson_plan_data(plan)
    pdf_bytes = lesson_plan_service.build_lesson_plan_pdf(plan)
    code = plan.get("course_code", "Course")
    filename = f"Course_Plan_{code}.pdf"
    log_action("EXPORT_LESSON_PLAN_PDF", plan_id=plan_id, filename=filename)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )
