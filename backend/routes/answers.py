"""Answer-key generation (RAG, depth scaled by marks)."""
from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, jsonify, request
import math

from models import db
from services import ai_service, rag_service
from utils.audit import log_action
from utils.security import lecturer_required

bp = Blueprint("answers", __name__, url_prefix="/api/answers")


@bp.post("/generate")
@lecturer_required
def generate_answers():
    data = request.get_json(force=True) or {}
    subject_id = data.get("subject_id")
    if not isinstance(subject_id, str) or not ObjectId.is_valid(subject_id):
        return jsonify({"error": "A valid subject_id is required"}), 400
    try:
        subject = db.subjects().find_one({"_id": ObjectId(subject_id)})
    except InvalidId:
        return jsonify({"error": "A valid subject_id is required"}), 400
    if not subject:
        return jsonify({"error": "subject not found"}), 404
    questions = data.get("questions") or []
    if not isinstance(questions, list) or not questions:
        return jsonify({"error": "questions must be a non-empty list"}), 400
    if any(
        not isinstance(question, dict)
        or not isinstance(question.get("question"), str)
        or not question["question"].strip()
        for question in questions
    ):
        return jsonify({"error": "Each question must include non-empty question text"}), 400

    for question in questions:
        marks = question.get("marks")
        if isinstance(marks, bool):
            return jsonify({"error": "Each question must include maximum marks greater than 0"}), 400
        try:
            marks = float(marks)
        except (TypeError, ValueError):
            return jsonify({"error": "Each question must include maximum marks greater than 0"}), 400
        if not math.isfinite(marks) or not 0 < marks <= 100:
            return jsonify({"error": "Maximum marks must be greater than 0 and at most 100"}), 400
        scheme = question.get("teacher_scheme", "")
        if not isinstance(scheme, str):
            return jsonify({"error": "teacher_scheme must be text"}), 400

    configured_units = {
        int(item["unit"])
        for item in subject.get("units", [])
        if isinstance(item, dict) and item.get("unit") is not None
    } or {1, 2, 3, 4, 5}
    question_units = []
    for question in questions:
        raw_unit = question.get("unit")
        if isinstance(raw_unit, bool) or (
            isinstance(raw_unit, float) and not raw_unit.is_integer()
        ):
            return jsonify({"error": "Each question must include a valid unit configured for this subject"}), 400
        try:
            unit = int(raw_unit)
        except (TypeError, ValueError):
            return jsonify({"error": "Each question must include a valid unit configured for this subject"}), 400
        if unit not in configured_units:
            return jsonify({"error": "Each question must include a valid unit configured for this subject"}), 400
        question_units.append(unit)

    out = []
    try:
        for q, unit in zip(questions, question_units):
            passages = rag_service.retrieve(
                str(subject["_id"]),
                f"{q.get('topic', '')} {q.get('question', '')}",
                unit=unit,
                doc_types=["textbook", "reference_material", "notes", "syllabus"],
            )
            context = rag_service.build_context(passages)
            teacher_scheme = q.get("teacher_scheme", "").strip()
            if not context.strip() and not teacher_scheme:
                question_index = q.get("index")
                if not isinstance(question_index, int) or isinstance(question_index, bool):
                    question_index = len(out)
                return jsonify({
                    "error": (
                        f"No course material was retrieved for question {question_index + 1}. "
                        f"Upload material for Unit {unit} before generating its answer."
                    )
                }), 422
            answer_scheme = ai_service.generate_answer(
                question={**q, "subject": subject.get("name")},
                context=context,
                teacher_scheme=teacher_scheme,
            )
            answer = answer_scheme["expected_answer"]
            support = rag_service.hallucination_score(answer, context) if context.strip() else None
            enriched = dict(q)
            enriched["unit"] = unit
            enriched["answer"] = answer
            enriched["answer_scheme"] = answer_scheme
            enriched["answer_support"] = support
            enriched["answer_sources"] = [f"{p['doc_type']} unit {p['unit']}" for p in passages]
            out.append(enriched)
    except ai_service.AIProviderError as exc:
        return jsonify({"error": str(exc)}), 503

    log_action("GENERATE_ANSWERS", subject_id=str(subject["_id"]), count=len(out))
    return jsonify({"questions": out})
