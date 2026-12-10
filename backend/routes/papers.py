"""Question paper creation -> PDF -> AES-256 encryption -> secure storage/download.

The plaintext PDF is generated in memory, encrypted, and only the ciphertext is
persisted. Downloads are decrypted on the fly for authorized users only.
"""
import io
from datetime import date

from bson import ObjectId
from flask import Blueprint, g, jsonify, request, send_file

from models import db
from services import encryption_service, pattern_service, pdf_service, rag_service
from services.ai_service import infer_bloom_level
from utils.audit import log_action
from utils.security import jwt_required, lecturer_required
from utils.serialization import jsonify_doc

bp = Blueprint("papers", __name__, url_prefix="/api/papers")


def _can_access(paper: dict) -> bool:
    user = g.current_user
    if user["role"] == "admin":
        return True
    uid = str(user["_id"])
    if paper.get("created_by") == uid:
        return True
    return uid in paper.get("access_permissions", [])


def _store_questions_in_bank(subject_id: str, questions: list[dict]):
    stored = 0
    for q in questions:
        text = q.get("question", "")
        if not text:
            continue
        is_dup, score, _ = rag_service.is_duplicate(subject_id, text)
        if is_dup:
            db.question_bank().update_one(
                {"subject_id": subject_id, "question": text},
                {"$inc": {"usage_count": 1}},
            )
            continue
        db.question_bank().insert_one(
            {
                "subject_id": subject_id,
                "unit": q.get("unit"),
                "topic": q.get("topic"),
                "question": text,
                "answer": q.get("answer", ""),
                "marks": q.get("marks"),
                "difficulty": q.get("difficulty"),
                "bloom_level": q.get("bloom_level"),
                "question_type": q.get("question_type"),
                "source": q.get("source", []),
                "embedding": rag_service.embed_text(text),
                "usage_count": 1,
                "created_at": db.utcnow(),
            }
        )
        stored += 1
    return stored


def _assign_question_bloom_levels(questions: list[dict]) -> None:
    for question in questions:
        source = "" if question.get("bl_manual") else question.get("question", "")
        fallback = question.get("bl", question.get("bloom_level", 2))
        label, level = infer_bloom_level(source, fallback)
        question["bl"] = level
        question["bloom_level"] = label


def _paper_validation_error(meta: dict, questions: list[dict]) -> str | None:
    try:
        exam_date = date.fromisoformat(str(meta["date"])[:10])
    except (KeyError, TypeError, ValueError):
        return "Enter a valid exam date."
    if meta.get("semester") is not None:
        try:
            semester = int(meta["semester"])
            if semester < 1 or semester > 8:
                return "Semester must be between I and VIII."
            expected_type = "Odd" if semester % 2 else "Even"
            if meta.get("semester_type") and meta["semester_type"] != expected_type:
                return f"Semester {semester} must be marked {expected_type}."
        except (TypeError, ValueError):
            return "Enter a valid semester."
    try:
        max_marks = float(meta.get("max_marks"))
        if max_marks <= 0:
            return "Maximum marks must be greater than zero."
    except (TypeError, ValueError):
        return "Maximum marks must be a number greater than zero."
    if any(not str(q.get("question", "")).strip() for q in questions):
        return "Every question must have question text."
    numbers = []
    for q in questions:
        try:
            marks = float(q.get("marks"))
            bl = int(q.get("bl", q.get("bloom_level", 2)))
            number = int(q.get("full_question_num", q.get("index", 0) + 1))
            if marks <= 0 or bl < 1 or bl > 3 or number < 1:
                raise ValueError()
        except (TypeError, ValueError):
            return "Each question needs positive marks, a valid question number, and BL between 1 and 3."
        numbers.append((number, str(q.get("sub_part") or "").strip().casefold()))
    if len(numbers) != len(set(numbers)):
        return "Question numbering must be unique, including sub-parts."
    # OR alternatives with the same unit and question number are parallel papers;
    # alternatives are represented by distinct question numbers, as in the PDF.
    total = sum(float(q.get("marks", 0)) for q in questions if not q.get("is_or"))
    if abs(total - max_marks) > 0.01:
        return f"Question marks total {total:g}, but maximum marks is {max_marks:g}. Adjust the questions or maximum marks."
    return None


def _complete_paper_meta(meta: dict, subject: dict, questions: list[dict]) -> dict:
    """Supply the standard institutional header; the question editor owns only question content."""
    today = date.today()
    exam_date = str(meta.get("date") or today.isoformat())[:10]
    try:
        parsed_date = date.fromisoformat(exam_date)
    except ValueError:
        parsed_date = today
        exam_date = today.isoformat()
    semester = int(subject.get("semester") or 1)
    total_marks = sum(float(q.get("marks", 0)) for q in questions if not q.get("is_or"))
    start_year = parsed_date.year if parsed_date.month >= 6 else parsed_date.year - 1
    meta.update({
        "college_name": "Siddaganga Institute of Technology, Tumakuru - 572 103",
        "institution_tagline": "(An Autonomous Institution affiliated to VTU, Belagavi, Approved by AICTE, New Delhi)",
        "subject_name": subject.get("name", ""),
        "subject_code": subject.get("code", ""),
        "semester": semester,
        "semester_type": "Odd" if semester % 2 else "Even",
        "academic_year": f"{start_year}-{(start_year + 1) % 100:02d}",
        "date": exam_date,
        "exam_month_year": parsed_date.strftime("%B %Y"),
        "exam_name": meta.get("exam_name") or "End Semester Examination",
        "time": meta.get("time") or "3 Hours",
        "instructions": meta.get("instructions") or [
            "Answer ALL questions.", "Figures to the right indicate full marks."
        ],
        "max_marks": total_marks,
    })
    if float(total_marks).is_integer():
        meta["max_marks"] = int(total_marks)
    return meta


@bp.post("/generate")
@lecturer_required
def generate_paper():
    data = request.get_json(force=True) or {}
    subject = db.subjects().find_one({"_id": ObjectId(data["subject_id"])}) if data.get("subject_id") else None
    if not subject:
        return jsonify({"error": "subject not found"}), 404
    questions = data.get("questions") or []
    if not isinstance(questions, list) or not questions:
        return jsonify({"error": "questions must be a non-empty list"}), 400
    if any(not isinstance(question, dict) for question in questions):
        return jsonify({"error": "Each question must be an object"}), 400
    _assign_question_bloom_levels(questions)
    # Paper generation is independent of answer generation.
    # Answers are optional at paper-creation time; answer key PDF is only
    # built when all answers are present.
    missing_answers = [
        index + 1
        for index, question in enumerate(questions)
        if not isinstance(question.get("answer"), str) or not question["answer"].strip()
    ]

    pattern = data.get("pattern") or subject.get("selected_pattern")
    if pattern:
        pattern = pattern_service.normalize_pattern(pattern)
    unit_or_pattern = pattern and (
        pattern.get("format") == "unit_or" or "sub_parts" in pattern
    )
    effective_questions = [
        q for q in questions if not unit_or_pattern or not q.get("is_or")
    ]
    meta = data.get("meta") or {}
    if not isinstance(meta, dict):
        return jsonify({"error": "Paper details must be an object."}), 400
    meta = _complete_paper_meta(meta, subject, questions)
    error = _paper_validation_error(meta, questions)
    if error:
        return jsonify({"error": error}), 400

    paper_pdf = pdf_service.build_question_paper_pdf(meta, questions)

    paper_id = str(ObjectId())
    paper_meta = encryption_service.encrypt_file(paper_pdf, paper_id)

    # Only build & encrypt the answer key if all answers are present
    if missing_answers:
        answer_meta = None
    else:
        answer_pdf = pdf_service.build_answer_key_pdf(meta, questions)
        answer_meta = encryption_service.encrypt_file(answer_pdf, paper_id + "_key")

    stored = _store_questions_in_bank(str(subject["_id"]), questions)

    doc = {
        "_id": ObjectId(paper_id),
        "subject_id": str(subject["_id"]),
        "subject_name": subject["name"],
        "pattern": pattern,
        "meta": meta,
        "question_count": len(questions),
        "total_marks": meta["max_marks"],
        "encrypted": True,
        "encryption": {"paper": paper_meta, "answer_key": answer_meta},
        "created_by": str(g.current_user["_id"]),
        "created_by_name": g.current_user["name"],
        "access_permissions": [str(g.current_user["_id"])],
        "created_at": db.utcnow(),
    }
    db.question_papers().insert_one(doc)
    log_action("GENERATE_PAPER", paper_id=paper_id, subject_id=str(subject["_id"]),
               total_marks=meta["max_marks"], questions_banked=stored)

    out = jsonify_doc(doc)
    out["encryption"] = {
        "paper": {"algorithm": paper_meta["algorithm"], "size_bytes": paper_meta["size_bytes"]},
        "answer_key": (
            {"algorithm": answer_meta["algorithm"], "size_bytes": answer_meta["size_bytes"]}
            if answer_meta
            else None
        ),
    }
    out["questions_added_to_bank"] = stored
    out["answer_key_generated"] = answer_meta is not None
    out["missing_answer_count"] = len(missing_answers)
    return jsonify({"paper": out}), 201


@bp.post("/preview")
@lecturer_required
def preview_paper():
    """Render the same A4 PDF as final generation without storing or encrypting a draft."""
    data = request.get_json(force=True) or {}
    questions = data.get("questions") or []
    meta = data.get("meta") or {}
    if not isinstance(questions, list) or not questions or any(not isinstance(q, dict) for q in questions):
        return jsonify({"error": "Add at least one valid question before previewing."}), 400
    _assign_question_bloom_levels(questions)
    subject = db.subjects().find_one({"_id": ObjectId(data["subject_id"])}) if data.get("subject_id") else None
    if not subject:
        return jsonify({"error": "subject not found"}), 404
    if not isinstance(meta, dict):
        return jsonify({"error": "Paper details must be an object."}), 400
    meta = _complete_paper_meta(meta, subject, questions)
    error = _paper_validation_error(meta, questions)
    if error:
        return jsonify({"error": error}), 400
    try:
        content = pdf_service.build_question_paper_pdf(meta, questions)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Could not render preview: {exc}"}), 400
    return send_file(io.BytesIO(content), mimetype="application/pdf", as_attachment=False,
                     download_name="question-paper-preview.pdf")


@bp.post("/<paper_id>/encrypt")
@lecturer_required
def encrypt_status(paper_id):
    paper = db.question_papers().find_one({"_id": ObjectId(paper_id)})
    if not paper:
        return jsonify({"error": "not found"}), 404
    if not _can_access(paper):
        return jsonify({"error": "Access Denied"}), 403
    return jsonify(
        {
            "paper_id": paper_id,
            "encrypted": paper.get("encrypted", False),
            "algorithm": paper["encryption"]["paper"]["algorithm"],
            "plaintext_stored": False,
        }
    )


@bp.get("")
@jwt_required
def list_papers():
    q = {} if g.current_user["role"] == "admin" else {
        "$or": [
            {"created_by": str(g.current_user["_id"])},
            {"access_permissions": str(g.current_user["_id"])},
        ]
    }
    papers = list(db.question_papers().find(q).sort("created_at", -1))
    out = []
    for p in papers:
        j = jsonify_doc(p)
        j["encryption"] = {"algorithm": p["encryption"]["paper"]["algorithm"]}
        out.append(j)
    return jsonify({"papers": out})


@bp.get("/<paper_id>")
@jwt_required
def get_paper(paper_id):
    paper = db.question_papers().find_one({"_id": ObjectId(paper_id)})
    if not paper:
        return jsonify({"error": "not found"}), 404
    authorized = _can_access(paper)
    base = {
        "id": paper_id,
        "subject_name": paper.get("subject_name"),
        "total_marks": paper.get("total_marks"),
        "question_count": paper.get("question_count"),
        "encrypted": paper.get("encrypted"),
        "created_at": paper["created_at"].isoformat(),
        "authorized": authorized,
    }
    if not authorized:
        log_action("PAPER_ACCESS_DENIED", paper_id=paper_id)
        return jsonify({"paper": base, "message": "Access Denied"}), 403
    j = jsonify_doc(paper)
    j["encryption"] = {"algorithm": paper["encryption"]["paper"]["algorithm"]}
    j["answer_key_generated"] = bool(paper.get("encryption", {}).get("answer_key"))
    j["authorized"] = True
    return jsonify({"paper": j})


@bp.post("/<paper_id>/share")
@lecturer_required
def share_paper(paper_id):
    paper = db.question_papers().find_one({"_id": ObjectId(paper_id)})
    if not paper or (paper.get("created_by") != str(g.current_user["_id"])
                     and g.current_user["role"] != "admin"):
        return jsonify({"error": "Access Denied"}), 403
    data = request.get_json(force=True) or {}
    email = (data.get("email") or "").lower()
    target = db.users().find_one({"email": email})
    if not target:
        return jsonify({"error": "user not found"}), 404
    db.question_papers().update_one(
        {"_id": ObjectId(paper_id)},
        {"$addToSet": {"access_permissions": str(target["_id"])}},
    )
    log_action("SHARE_PAPER", paper_id=paper_id, shared_with=email)
    return jsonify({"message": f"Access granted to {email}"})


@bp.get("/<paper_id>/download")
@jwt_required
def download(paper_id):
    kind = request.args.get("type", "paper")  # paper | answer_key
    paper = db.question_papers().find_one({"_id": ObjectId(paper_id)})
    if not paper:
        return jsonify({"error": "not found"}), 404
    if not _can_access(paper):
        log_action("PAPER_DOWNLOAD_DENIED", paper_id=paper_id, kind=kind)
        return jsonify({"error": "Access Denied"}), 403

    meta = paper["encryption"].get("answer_key" if kind == "answer_key" else "paper")
    if meta is None:
        if kind == "answer_key":
            return jsonify({"error": "Answer key has not been generated for this paper yet."}), 404
        return jsonify({"error": "Paper file not found"}), 404
    try:
        plaintext = encryption_service.decrypt_file(meta)
    except Exception:  # noqa: BLE001
        return jsonify({"error": "decryption failed"}), 500

    log_action("DOWNLOAD_PAPER", paper_id=paper_id, kind=kind)
    filename = f"{paper.get('subject_name', 'paper')}_{kind}.pdf".replace(" ", "_")
    return send_file(
        io.BytesIO(plaintext),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@bp.post("/<paper_id>/answer-key")
@lecturer_required
def generate_answer_key(paper_id):
    """Generate (or regenerate) the answer key for an existing paper without modifying it."""
    paper = db.question_papers().find_one({"_id": ObjectId(paper_id)})
    if not paper:
        return jsonify({"error": "not found"}), 404
    if not _can_access(paper):
        return jsonify({"error": "Access Denied"}), 403

    data = request.get_json(force=True) or {}
    questions = data.get("questions") or []
    if not isinstance(questions, list) or not questions:
        return jsonify({"error": "questions must be a non-empty list"}), 400

    missing_answers = [
        index + 1
        for index, question in enumerate(questions)
        if not isinstance(question.get("answer"), str) or not question["answer"].strip()
    ]
    if missing_answers:
        return jsonify({
            "error": "All questions must have answers to generate the answer key.",
            "missing_question_numbers": missing_answers,
        }), 400

    meta = paper.get("meta", {})
    try:
        answer_pdf = pdf_service.build_answer_key_pdf(meta, questions)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    answer_meta = encryption_service.encrypt_file(answer_pdf, paper_id + "_key")

    # Update the existing paper's answer_key encryption record — do NOT change paper questions
    db.question_papers().update_one(
        {"_id": ObjectId(paper_id)},
        {"$set": {"encryption.answer_key": answer_meta, "answer_key_updated_at": db.utcnow()}},
    )
    log_action("GENERATE_ANSWER_KEY", paper_id=paper_id, subject_id=paper.get("subject_id"))
    return jsonify({
        "message": "Answer key generated successfully.",
        "answer_key": {"algorithm": answer_meta["algorithm"], "size_bytes": answer_meta["size_bytes"]},
    })
