"""Lesson Plan Generation & Export Service.

Implements Outcome-Based Education (OBE) course planning following the
NBA / VTU / Siddaganga Institute of Technology curriculum standards:
- Syllabus extraction and structuring
- Prerequisites, Course Objectives, and Course Outcomes (CO1-CO5)
- CO-PO and CO-PSO Articulation Matrix with compliance justifications
- Teaching Hours and Assessment Distribution
- 42-hour Lecture-by-Lecture Teaching Schedule with unit groupings
- Test and Quiz milestone schedules
- Institutional PDF generation using ReportLab
"""
from __future__ import annotations

import io
import math
import re
from datetime import date, timedelta
from typing import Any
from xml.sax.saxutils import escape
from bson import ObjectId

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from models import db
from services import ai_service


# Standard engineering Programme Outcomes (POs) and Program Specific Outcomes (PSOs)
DEFAULT_POS = [
    ("PO1", "Engineering Knowledge"),
    ("PO2", "Problem Analysis"),
    ("PO3", "Design/Development of Solutions"),
    ("PO4", "Conduct Investigations of Complex Problems"),
    ("PO5", "Modern Tool Usage"),
    ("PO6", "The Engineer and Society"),
    ("PO7", "Environment and Sustainability"),
    ("PO8", "Ethics"),
    ("PO9", "Individual and Team Work"),
    ("PO10", "Communication"),
    ("PO11", "Project Management and Finance"),
    ("PO12", "Life-Long Learning"),
]

DEFAULT_PSOS = [
    ("PSO1", "Computer Based Systems Development"),
    ("PSO2", "Software Development"),
    ("PSO3", "Computer Communications and Applications"),
]

INSTITUTION_VISION = (
    "To develop thoughtful and creative young minds in a learning environment of high academic ambience "
    "by synergising spiritual values and technological competence."
)
DEPARTMENT_VISION = (
    "To work towards the vision of the institution by building a strong teaching and research environment "
    "that can respond to the challenges of the 21st century."
)
INSTITUTION_MISSIONS = [
    "Develop students through state-of-the-art technologies, managerial competencies, professional ethics and societal commitment.",
    "Create a research environment that promotes interdisciplinary work for industry and society.",
    "Collaborate with academic and industry partners to strengthen education, applied research, innovation and entrepreneurship.",
]
DEPARTMENT_MISSIONS = [
    "Prepare students for productive careers through comprehensive Computer Science and Engineering education, technological competence and ethical values.",
    "Build research capability and problem-solving skills to address industry and societal needs.",
    "Collaborate with industry and research institutions to develop applied research, innovation and entrepreneurship.",
]
DEFAULT_PEOS = [
    "Pursue successful and ethical careers in software development and related technology fields.",
    "Work effectively in multidisciplinary and multicultural teams and demonstrate strong communication skills.",
    "Pursue higher education and successful careers in industry, academia or research.",
    "Continue lifelong learning and adapt to emerging technologies and entrepreneurial opportunities.",
]
DEFAULT_WK_PROFILE = [
    "WK1: Theory-based understanding of natural sciences and relevant social sciences.",
    "WK2: Mathematics, numerical and data analysis, statistics, and computing fundamentals.",
    "WK3: Theory-based engineering fundamentals required by the discipline.",
    "WK4: Specialist engineering knowledge and current practice frameworks.",
    "WK5: Resource efficiency, environmental impacts, lifecycle cost and sustainability.",
    "WK6: Engineering practice and technology in the discipline.",
    "WK7: Engineering responsibilities to public safety and sustainable development.",
    "WK8: Research literature, critical thinking and evaluation of emerging issues.",
    "WK9: Professional ethics, inclusion, diversity and responsible conduct.",
]
DEFAULT_PO_DESCRIPTIONS = [
    ("PO1", "Engineering Knowledge", "Apply mathematics, science, computing and engineering fundamentals to solve complex engineering problems."),
    ("PO2", "Problem Analysis", "Identify, formulate and analyze complex engineering problems using research literature and evidence."),
    ("PO3", "Design/Development of Solutions", "Design solutions and systems that address identified needs, safety, lifecycle and societal considerations."),
    ("PO4", "Conduct Investigations", "Investigate complex problems using research-based knowledge, experiments, analysis and interpretation of data."),
    ("PO5", "Modern Tool Usage", "Select and use appropriate engineering and IT tools while recognizing their limitations."),
    ("PO6", "The Engineer and The World", "Evaluate societal, legal, cultural, health, safety and environmental impacts of engineering solutions."),
    ("PO7", "Ethics", "Apply ethical principles, human values, inclusion and professional responsibilities."),
    ("PO8", "Individual and Collaborative Team Work", "Function effectively as an individual and as a member or leader of diverse teams."),
    ("PO9", "Communication", "Communicate effectively through reports, design documentation and presentations."),
    ("PO10", "Project Management and Finance", "Apply engineering management principles and economic decision-making to projects."),
    ("PO11", "Life-Long Learning", "Recognize the need and prepare for independent learning and emerging technologies."),
]
DEFAULT_PSO_DESCRIPTIONS = [
    ("PSO1", "Computer Based Systems Development", "Apply computing and systems fundamentals to develop computer-based systems."),
    ("PSO2", "Software Development", "Specify, design and develop application and system software using appropriate tools and practices."),
    ("PSO3", "Computer Communications and Internet Applications", "Design network protocols and internet applications using communications and security principles."),
]
DEFAULT_ASSESSMENT_TOOLS = [
    {"name": "Tests", "selected": True},
    {"name": "Quizzes", "selected": True},
    {"name": "Tutorial Based Learning", "selected": True},
    {"name": "Semester End Examination", "selected": True},
]
DEFAULT_TEACHING_METHODS = [
    {"name": "Group Activities", "selected": False},
    {"name": "Self Learning", "selected": True},
    {"name": "Assignments", "selected": True},
    {"name": "PPTs", "selected": True},
    {"name": "Student Seminars", "selected": False},
    {"name": "Web Resources", "selected": True},
    {"name": "Discussion Forum", "selected": False},
    {"name": "Flipped Classroom", "selected": False},
    {"name": "Think-Pair-Share", "selected": False},
    {"name": "Research Based", "selected": False},
    {"name": "Project Based", "selected": True},
    {"name": "Chalk and Talk", "selected": True},
]


class LessonPlanInputError(ValueError):
    """Raised when lesson-plan metadata cannot produce a valid schedule."""


def _text_items(value: Any) -> list[str]:
    if isinstance(value, str):
        values = re.split(r"(?:\r?\n)+|;\s*|\s+(?=\d{1,2}[.)]\s+)", value.strip())
    elif isinstance(value, list):
        values = value
    else:
        return []

    items = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("text") or item.get("objective") or item.get("description") or ""
        if isinstance(item, str):
            text = re.sub(r"^\s*(?:\d{1,2}[.)]|[-*•])\s*", "", item).strip()
            if text:
                items.append(text)
    return items


def _course_outcomes(value: Any) -> list[dict]:
    if isinstance(value, str):
        values = _text_items(value)
    elif isinstance(value, dict):
        values = [value]
    elif isinstance(value, list):
        values = value
    else:
        values = []

    outcomes = []
    for index, item in enumerate(values):
        if isinstance(item, str):
            match = re.match(r"^\s*(CO\s*\d+)\s*[:.)-]\s*(.*)$", item, re.IGNORECASE)
            code = re.sub(r"\s+", "", match.group(1)).upper() if match else f"CO{index + 1}"
            text = match.group(2).strip() if match else item.strip()
            bloom = "Understand"
            unit = index + 1
        elif isinstance(item, dict):
            text = str(
                item.get("text") or item.get("outcome") or item.get("description") or ""
            ).strip()
            code = str(item.get("co") or item.get("code") or f"CO{index + 1}").strip()
            bloom = str(item.get("bloom") or item.get("bloom_level") or "Understand").strip()
            raw_unit = item.get("unit", index + 1)
            unit_match = re.search(r"\d+", str(raw_unit))
            unit = int(unit_match.group()) if unit_match else index + 1
        else:
            continue

        if text:
            outcomes.append({
                "co": code or f"CO{index + 1}",
                "text": text,
                "bloom": bloom or "Understand",
                "unit": max(1, unit),
            })
    return outcomes


def _book_items(value: Any) -> list[dict]:
    if isinstance(value, str):
        values = [{"title": title} for title in _text_items(value)]
    elif isinstance(value, dict):
        values = [value]
    elif isinstance(value, list):
        values = value
    else:
        values = []

    books = []
    for item in values:
        if isinstance(item, str):
            item = {"title": item}
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("book_title") or "").strip()
        if title:
            books.append({
                "title": title,
                "author": str(item.get("author") or ""),
                "edition": str(item.get("edition") or ""),
                "publisher": str(item.get("publisher") or ""),
            })
    return books


def _sample_question_items(value: Any, outcomes: list[dict], course_title: str) -> list[dict]:
    by_co = {}
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                code = str(item.get("co") or item.get("code") or "").strip().upper()
                questions = _text_items(item.get("questions") or item.get("sample_questions"))
                if code and questions:
                    by_co[code] = questions
    result = []
    for index, outcome in enumerate(outcomes, 1):
        code = str(outcome.get("co") or f"CO{index}").upper()
        questions, seen = [], set()
        for question in by_co.get(code, []):
            key = re.sub(r"\W+", " ", question).strip().casefold()
            if key and key not in seen:
                questions.append(question)
                seen.add(key)
            if len(questions) == 2:
                break
        outcome_text = outcome.get("text", course_title)
        fallbacks = [
            f"How can {outcome_text.rstrip('.')} be applied to solve a relevant {course_title} problem?",
            f"Describe a practical example that demonstrates {outcome_text.rstrip('.')}.",
        ]
        for question in fallbacks:
            key = re.sub(r"\W+", " ", question).strip().casefold()
            if len(questions) >= 2:
                break
            if key not in seen:
                questions.append(question)
                seen.add(key)
        result.append({"co": code, "questions": questions})
    return result


def normalize_lesson_plan_data(plan: dict) -> dict:
    """Normalize model and previously saved lesson-plan fields for the UI and PDF."""
    normalized = dict(plan)
    course_title = normalized.get("course_title") or "the course"
    normalized["prerequisites"] = _text_items(normalized.get("prerequisites")) or [
        "Basic knowledge of foundational programming and problem solving.",
        "Elementary mathematics and discrete logic.",
    ]
    normalized["course_objectives"] = _text_items(normalized.get("course_objectives")) or [
        f"Understand core concepts and paradigms of {course_title}.",
        f"Implement and analyze standard techniques in {course_title}.",
    ]
    normalized["course_outcomes"] = _course_outcomes(normalized.get("course_outcomes")) or [
        {"co": f"CO{i}", "text": f"Apply and analyze key concepts from {course_title}.",
         "bloom": "Apply", "unit": i}
        for i in range(1, 6)
    ]
    normalized["textbooks"] = _book_items(normalized.get("textbooks")) or [
        {"title": f"Core Concepts in {course_title}", "author": "", "edition": "", "publisher": ""}
    ]
    normalized["references"] = _book_items(normalized.get("references")) or [
        {"title": f"Reference Manual for {course_title}", "author": "", "edition": "", "publisher": ""}
    ]
    normalized["sample_questions"] = _sample_question_items(
        normalized.get("sample_questions"), normalized["course_outcomes"], course_title
    )
    if not normalized.get("unit_contents"):
        by_unit: dict[int, list[str]] = {}
        for session in normalized.get("lecture_schedule", []):
            if isinstance(session, dict) and session.get("unit"):
                by_unit.setdefault(int(session["unit"]), []).append(str(session.get("topic") or ""))
        normalized["unit_contents"] = [
            {"unit": unit, "title": f"Unit {unit}", "topics": topics}
            for unit, topics in sorted(by_unit.items())
        ]
    schedule = normalized.get("test_schedule") if isinstance(normalized.get("test_schedule"), dict) else {}
    if not schedule.get("quiz_1_date") or not schedule.get("quiz_2_date"):
        generated_schedule = build_test_quiz_schedule(
            normalized.get("semester_start_date", "2026-09-01"),
            int(normalized.get("total_contact_hours") or 42),
            int(normalized.get("classes_per_week") or 3),
            int(normalized.get("weeks_per_sem") or 14),
        )
        schedule = {**schedule, **generated_schedule}
    normalized["test_schedule"] = schedule
    # Each unit's merged assessment cell shows its group's quiz date once.
    normalized_schedule = []
    assessment_units_seen: set[int] = set()
    for session in normalized.get("lecture_schedule", []):
        if not isinstance(session, dict):
            continue
        item = dict(session)
        try:
            unit = int(item.get("unit", 0))
        except (TypeError, ValueError):
            unit = 0
        if unit in (1, 2, 3, 4):
            saved_assessment = str(item.get("assessment_tool") or "")
            if unit not in assessment_units_seen:
                item["assessment_tool"] = (
                    format_unit_assessment(unit, schedule)
                    if not item.get("assessment_tool_manual")
                    and (not saved_assessment or "ABL" in saved_assessment.upper())
                    else saved_assessment
                )
            else:
                item["assessment_tool"] = ""
            assessment_units_seen.add(unit)
        elif unit > 4:
            saved_assessment = str(item.get("assessment_tool") or "")
            item["assessment_tool"] = (
                "SEE" if not item.get("assessment_tool_manual")
                and (not saved_assessment or "ABL" in saved_assessment.upper())
                else saved_assessment
            )
        else:
            item["assessment_tool"] = ""
        normalized_schedule.append(item)
    normalized["lecture_schedule"] = normalized_schedule
    return normalized


def _outline_topics(text: str, unit_number: int | None = None) -> list[str]:
    """Read unit outline topics before explanatory text in uploaded material."""
    if not text:
        return []
    normalized = text.replace("\r", "").replace("\f", "\n")
    if unit_number:
        unit_markers = list(re.finditer(
            rf"(?i)\b(?:unit|module|chapter)\s*[-:]?\s*0?{unit_number}\b",
            normalized,
        ))
        usable_markers = []
        for match in unit_markers:
            bullet_positions = [
                position for glyph in ("\ufffd", "\u2022")
                if (position := normalized.find(glyph, match.end())) >= 0
            ]
            if bullet_positions and min(bullet_positions) - match.end() >= 8:
                usable_markers.append(match)
        if usable_markers:
            normalized = normalized[usable_markers[-1].end():]
    normalized = re.split(r"\ufffd|\u2022", normalized, maxsplit=1)[0]
    normalized = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", normalized)
    normalized = re.sub(r"(?<=[?.:])(?=[A-Z])", " ", normalized)
    normalized = re.sub(r"(?i)\bLang\s+Chain\b", "LangChain", normalized)
    normalized = re.sub(r"(?i)\bLangChaink\s+NN\b", "LangChain kNN", normalized)
    normalized = re.sub(r"(?i)\bPub\s+Med\b", "PubMed", normalized)
    normalized = re.sub(r"(?i)(?<=tools)(?=working)", " ", normalized)
    lines = [re.sub(r"\s+", " ", line).strip(" \t-–—•") for line in normalized.splitlines()]
    lines = [line for line in lines if 3 <= len(line) <= 100]
    lines = [line for line in lines if not re.search(
        r"(?i)dr\.?\s|senior solution architect|ltimindtree|course objectives|course outcomes", line
    )]
    connectors = {"of", "for", "to", "with", "and", "in", "the", "by", "from", "on"}
    continuation_heads = {"generative", "understanding", "introducing", "working", "tokenization", "conditioning"}
    dangling_title_words = {"large", "language", "prompt", "vector", "effective", "common", "good", "data", "retrieval", "chatbot", "generative"}
    topics: list[str] = []
    for line in lines:
        if topics:
            previous = topics[-1]
            last_word = previous.split()[-1].casefold().strip(":")
            is_continuation = (
                line[:1].islower()
                or last_word in connectors
                or last_word in dangling_title_words
                or (previous.casefold() in continuation_heads and len(previous.split()) == 1)
            )
            if is_continuation and len(previous) + len(line) < 110:
                topics[-1] = f"{previous} {line}"
                continue
        topics.append(line)
    result, seen = [], set()
    for topic in topics:
        topic = re.sub(r"\s+", " ", topic).strip(" ,;:-")
        key = topic.casefold()
        if len(topic) >= 4 and key not in seen:
            result.append(topic)
            seen.add(key)
    return result


def extract_syllabus_topics(
    syllabus_text: str,
    num_units: int = 5,
    unit_materials: dict[int, str] | None = None,
    unit_titles: dict[int, str] | None = None,
) -> dict[int, list[str]]:
    """Extract actual topics from a syllabus or unit-scoped uploaded materials."""
    unit_blocks: dict[int, list[str]] = {u: [] for u in range(1, num_units + 1)}
    roman_map = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}
    marker = re.compile(r"(?i)\b(?:unit|module|chapter)\s*[-:]?\s*([1-5]|I|II|III|IV|V)\b")
    matches = list(marker.finditer(syllabus_text or ""))
    for index, match in enumerate(matches):
        raw_tag = match.group(1).casefold()
        unit = int(raw_tag) if raw_tag.isdigit() else roman_map.get(raw_tag, 0)
        if not 1 <= unit <= num_units:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(syllabus_text)
        unit_blocks[unit].extend(_outline_topics(syllabus_text[match.end():end]))

    for unit in unit_blocks:
        if not unit_blocks[unit]:
            unit_blocks[unit] = _outline_topics((unit_materials or {}).get(unit, ""), unit)
        title = str((unit_titles or {}).get(unit) or "").strip()
        if not unit_blocks[unit] and title and title.casefold() not in {f"unit {unit}", f"unit-{unit}"}:
            unit_blocks[unit] = [title]
    return unit_blocks


def enrich_legacy_plan_from_unit_materials(plan: dict) -> dict:
    """Replace old synthetic unit placeholders when a draft lacks saved contents."""
    if plan.get("unit_contents"):
        return plan
    schedule = plan.get("lecture_schedule") or []
    has_placeholders = any(
        re.search(r"(?i)Unit\s+\d+\s+(?:Core Principles|Theoretical Framework|Implementation and Algorithms|Practical Operations|Advanced Mechanisms|Problem Solving|Analytical Considerations)", str(row.get("topic", "")))
        for row in schedule if isinstance(row, dict)
    )
    if not has_placeholders:
        return plan
    subject_id = str(plan.get("subject_id") or "")
    try:
        subject = db.subjects().find_one({"_id": ObjectId(subject_id)}) if ObjectId.is_valid(subject_id) else None
    except Exception:
        subject = None
    if not subject:
        return plan
    documents = list(db.documents().find({
        "subject_id": subject_id,
        "type": {"$in": ["syllabus", "notes"]},
    }))
    syllabus = "\n".join(
        item.get("extracted_text", "") for item in documents
        if item.get("type") == "syllabus" and item.get("extracted_text")
    )
    materials: dict[int, str] = {}
    for item in documents:
        unit = item.get("unit_number")
        if unit and item.get("extracted_text"):
            materials[int(unit)] = materials.get(int(unit), "") + "\n" + item["extracted_text"]
    units = subject.get("units") or [1, 2, 3, 4, 5]
    titles = {
        int(item.get("unit", index + 1)): str(item.get("title") or "")
        for index, item in enumerate(units) if isinstance(item, dict)
    }
    topics = extract_syllabus_topics(syllabus, len(units), materials, titles)
    if any(not values for values in topics.values()):
        return plan
    plan = dict(plan)
    plan["unit_contents"] = [
        {"unit": unit, "title": titles.get(unit) or f"Unit {unit}", "topics": values}
        for unit, values in sorted(topics.items())
    ]
    refreshed = build_lecture_schedule(
        topics,
        total_hours=max(len(schedule), len(topics) * 2),
        classes_per_week=int(plan.get("classes_per_week") or 3),
        start_date=plan.get("semester_start_date") or "2026-09-01",
    )
    for index, row in enumerate(refreshed):
        if index < len(schedule):
            old = schedule[index]
            if old.get("date"):
                row["date"] = old["date"]
            if old.get("methodology"):
                row["methodology"] = old["methodology"]
    plan["lecture_schedule"] = refreshed
    return plan


def _classify_topic_weight(topic: str) -> tuple[int, str]:
    """Evaluates the conceptual weight/difficulty of a topic.
    
    Returns:
        (weight_score: int, explanation: str)
        1 = Introductory/definitions/basic syntax (takes less time)
        2 = Standard implementation/mechanisms/operations (normal 1 lecture)
        3 = Complex algorithms/proofs/multi-step analysis/advanced memory models (requires more time/split across lectures)
    """
    t_lower = topic.lower()
    
    # High-complexity keywords (weight 3)
    high_weight_keywords = [
        "tree traversal", "binary search tree", "threaded binary", "avl", "b-tree",
        "dynamic memory", "linked implementation", "recursion", "towers of hanoi",
        "pointer", "analysis", "derivation", "expression tree", "josephus",
        "polynomial", "graph", "sorting", "complexity", "doubly linked", "circular list",
        "priority queue", "file management", "random access", "error handling"
    ]
    
    # Low-complexity keywords (weight 1)
    low_weight_keywords = [
        "introduction", "definition", "overview", "basics", "prerequisites",
        "need for", "classification", "types of", "terminology", "revision", "summary"
    ]
    
    if any(k in t_lower for k in high_weight_keywords):
        return 3, "High complexity - requires detailed derivation, C code tracing, or multi-step analysis"
    elif any(k in t_lower for k in low_weight_keywords):
        return 1, "Introductory / Conceptual foundation"
    return 2, "Standard core topic"


def _as_date(value: Any, fallback: str = "2026-09-01") -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        raise LessonPlanInputError("Semester start date must use YYYY-MM-DD format.")


def build_test_quiz_schedule(
    start_date: str, total_contact_hours: int, classes_per_week: int, weeks_per_sem: int = 14
) -> dict:
    """Place two distinct quiz dates before their corresponding test windows."""
    start = _as_date(start_date)
    semester_days = max(28, int(weeks_per_sem or 14) * 7)
    quiz_1 = start + timedelta(days=max(7, math.ceil(semester_days * 0.30)))
    quiz_2 = start + timedelta(days=max(14, math.ceil(semester_days * 0.80)))
    if quiz_2 <= quiz_1 + timedelta(days=2):
        quiz_2 = quiz_1 + timedelta(days=7)

    test_1_start = quiz_1 + timedelta(days=2)
    test_1_end = test_1_start + timedelta(days=21)
    test_2_start = quiz_2 + timedelta(days=2)
    test_2_end = test_2_start + timedelta(days=14)
    test_1_end_lecture = max(1, total_contact_hours * 2 // 5)
    test_2_end_lecture = max(test_1_end_lecture + 1, total_contact_hours * 4 // 5)

    return {
        "test_1": (
            f"{test_1_start:%d-%m-%Y} to {test_1_end:%d-%m-%Y}: "
            f"Units 1 and 2 (Lectures 1 to {test_1_end_lecture})"
        ),
        "test_2": (
            f"{test_2_start:%d-%m-%Y} to {test_2_end:%d-%m-%Y}: "
            f"Units 3 and 4 (Lectures {test_1_end_lecture + 1} to {test_2_end_lecture})"
        ),
        "quiz_1": f"{quiz_1:%d-%m-%Y}",
        "quiz_2": f"{quiz_2:%d-%m-%Y}",
        "quiz_1_date": quiz_1.isoformat(),
        "quiz_2_date": quiz_2.isoformat(),
    }


def format_unit_assessment(unit: int, test_schedule: dict) -> str:
    """Show each two-unit assessment block once, including its covered syllabus."""
    quiz_1 = test_schedule.get("quiz_1", "")
    quiz_2 = test_schedule.get("quiz_2", "")
    assessments = {
        1: f"Test-1, Quiz-1 ({quiz_1}) - Units 1-2" if quiz_1 else "Test-1, Quiz-1 - Units 1-2",
        2: f"Test-1, Quiz-1 ({quiz_1}) - Units 1-2" if quiz_1 else "Test-1, Quiz-1 - Units 1-2",
        3: f"Test-2, Quiz-2 ({quiz_2}) - Units 3-4" if quiz_2 else "Test-2, Quiz-2 - Units 3-4",
        4: f"Test-2, Quiz-2 ({quiz_2}) - Units 3-4" if quiz_2 else "Test-2, Quiz-2 - Units 3-4",
    }
    return assessments.get(int(unit), "SEE" if int(unit) > 4 else "")


def build_lecture_schedule(
    unit_topics: dict[int, list[str]],
    total_hours: int = 42,
    classes_per_week: int = 3,
    start_date: str = "2026-09-01",
) -> list[dict]:
    """Distributes discrete topics across exactly total_hours lecture sessions considering topic weight & difficulty.
    
    - Complex topics (trees, pointers, recursive algorithms, dynamic lists) receive more lecture hours.
    - Simpler introductory topics receive fewer hours.
    - Dates are dynamically scheduled based on classes_per_week (3 or 4 classes/week).
    """
    num_units = len(unit_topics)
    if num_units == 0:
        return []
    minimum_hours = num_units * 2
    if total_hours < minimum_hours:
        raise LessonPlanInputError(
            f"At least {minimum_hours} contact hours are required for {num_units} units."
        )

    first_class = _as_date(start_date)
    week_day = first_class.weekday() if first_class.weekday() < 5 else 0
    offsets_by_frequency = {
        1: [0], 2: [0, 2], 3: [0, 1, 3], 4: [0, 1, 3, 4], 5: [0, 1, 2, 3, 4],
    }
    offsets = offsets_by_frequency.get(min(5, max(1, int(classes_per_week))), [0, 1, 3])
    class_days = {(week_day + offset) % 5 for offset in offsets}
    next_class = first_class

    def next_class_date() -> str:
        nonlocal next_class
        while next_class.weekday() >= 5 or next_class.weekday() not in class_days:
            next_class += timedelta(days=1)
        value = next_class.strftime("%d-%m-%Y")
        next_class += timedelta(days=1)
        return value

    # 1. Weight calculation per unit based on its topics
    unit_weights = {}
    for u, topics in unit_topics.items():
        score = sum(_classify_topic_weight(t)[0] for t in topics) if topics else 6
        unit_weights[u] = max(score, 4)

    total_weight = sum(unit_weights.values()) or 1
    
    # 2. Allocate hours per unit proportionally to its conceptual weight
    hours_per_unit = {}
    allocated = 0
    for u in sorted(unit_topics.keys()):
        h = max(2, round((unit_weights[u] / total_weight) * total_hours))
        hours_per_unit[u] = h
        allocated += h

    # Adjust difference so sum(hours_per_unit) == total_hours
    diff = total_hours - allocated
    u_keys = sorted(unit_topics.keys(), key=lambda k: unit_weights[k], reverse=True)
    idx = 0
    while diff != 0:
        u = u_keys[idx % len(u_keys)]
        if diff > 0:
            hours_per_unit[u] += 1
            diff -= 1
        elif diff < 0 and hours_per_unit[u] > 2:
            hours_per_unit[u] -= 1
            diff += 1
        idx += 1

    # 3. Schedule lectures with smart subtopic expansion for heavily-weighted topics
    schedule = []
    current_sl = 1

    for u in sorted(unit_topics.keys()):
        u_target_hours = hours_per_unit[u]
        raw_topics = unit_topics.get(u, [])
        if not raw_topics:
            raw_topics = [f"Unit {u} Core Topic"]

        # Score and expand topics within this unit
        expanded_unit_sessions = []
        for t in raw_topics:
            weight, reason = _classify_topic_weight(t)
            if weight == 3 and u_target_hours > len(raw_topics):
                # High complexity: break into Part 1 (Theory & Concepts) and Part 2 (Algorithms & Implementation)
                expanded_unit_sessions.append((f"{t}: Concepts, Representation & Theory", weight))
                expanded_unit_sessions.append((f"{t}: Algorithms, C Implementation & Trace", weight))
            else:
                expanded_unit_sessions.append((t, weight))

        # Fit or pad to exact u_target_hours
        while len(expanded_unit_sessions) < u_target_hours:
            # Duplicate the highest weight item with practical problem solving
            high_idx = max(range(len(expanded_unit_sessions)), key=lambda i: expanded_unit_sessions[i][1])
            orig_t, orig_w = expanded_unit_sessions[high_idx]
            expanded_unit_sessions.insert(high_idx + 1, (f"{orig_t} - Numerical Problems & Application Programs", 2))

        # If too many topics, merge lowest weight
        if len(expanded_unit_sessions) > u_target_hours:
            expanded_unit_sessions = expanded_unit_sessions[:u_target_hours]

        for topic_index, (topic_name, w) in enumerate(expanded_unit_sessions):
            methodology = "Black-Board / PPTs / Live Coding" if w == 3 else "Black-Board / PPTs"
            assessment_by_unit = {
                1: "Test-1, Quiz-1 - Units 1-2",
                2: "Test-1, Quiz-1 - Units 1-2",
                3: "Test-2, Quiz-2 - Units 3-4",
                4: "Test-2, Quiz-2 - Units 3-4",
            }
            assessment = assessment_by_unit.get(u, "SEE" if u > 4 else "")
            schedule.append({
                "sl_no": current_sl,
                "date": next_class_date(),
                "unit": u,
                "topic": topic_name,
                "weight": "High" if w == 3 else "Medium" if w == 2 else "Foundation",
                "methodology": methodology,
                "assessment_tool": assessment if topic_index == 0 else "",
            })
            current_sl += 1

    # Ensure last lecture of each unit or end of semester includes revision if hours permit
    if schedule:
        schedule[-1]["topic"] = f"{schedule[-1]['topic']} & Comprehensive Course Revision"

    return schedule


def generate_lesson_plan(subject_id: str, meta: dict | None = None) -> dict:
    """Generates a complete OBE Course Plan for the given subject."""
    meta = meta or {}
    subject = db.subjects().find_one({"_id": ObjectId(subject_id)})
    if not subject:
        raise ValueError("Subject not found")

    num_units = len(subject.get("units") or [1, 2, 3, 4, 5])
    classes_per_week = int(meta.get("classes_per_week") or 3)
    total_contact_hours = int(meta.get("total_contact_hours") or (classes_per_week * 14))
    minimum_hours = num_units * 2
    if total_contact_hours < minimum_hours:
        raise LessonPlanInputError(
            f"At least {minimum_hours} contact hours are required for {num_units} units."
        )

    # Prefer an uploaded syllabus; when one is absent, use the subject's own
    # unit-scoped syllabus/notes instead of fabricating generic topic labels.
    course_documents = list(db.documents().find({
        "subject_id": subject_id,
        "type": {"$in": ["syllabus", "notes"]},
    }))
    syllabus_documents = [item for item in course_documents if item.get("type") == "syllabus"]
    syllabus_text = "\n".join(
        item.get("extracted_text", "") for item in syllabus_documents
        if item.get("extracted_text")
    )
    unit_materials: dict[int, str] = {}
    for document in course_documents:
        unit = document.get("unit_number")
        content = document.get("extracted_text", "")
        if unit and content:
            unit_materials.setdefault(int(unit), "")
            unit_materials[int(unit)] += "\n" + content
    unit_titles = {
        int(unit.get("unit", index + 1)): str(unit.get("title") or "")
        for index, unit in enumerate(subject.get("units") or [])
        if isinstance(unit, dict)
    }

    semester_start_date = str(meta.get("semester_start_date") or "2026-09-01")
    weeks_per_sem = int(meta.get("weeks_per_sem") or 14)
    tutorial_hours = int(meta.get("tutorial_hours", 28))
    study_hours = int(meta.get("study_hours", 14))
    test_hours = int(meta.get("test_hours", 3))
    quiz_hours = int(meta.get("quiz_hours", 1))
    exam_hours = int(meta.get("exam_hours", 3))
    term_work_hours = int(meta.get("term_work_hours", 29))
    # L-T-P format reflects classes per week (e.g. 3-0-0 or 4-0-0)
    l_t_p = meta.get("l_t_p") or f"{classes_per_week}-0-0"

    unit_topics = extract_syllabus_topics(
        syllabus_text,
        num_units=num_units,
        unit_materials=unit_materials,
        unit_titles=unit_titles,
    )
    missing_units = [unit for unit, topics in unit_topics.items() if not topics]
    if missing_units:
        missing_list = ", ".join(str(unit) for unit in missing_units)
        raise LessonPlanInputError(
            f"Course content is missing for Unit(s) {missing_list}. Upload the syllabus or unit-wise notes before generating the plan."
        )
    unit_contents = [
        {
            "unit": unit,
            "title": unit_titles.get(unit) or f"Unit {unit}",
            "topics": topics,
        }
        for unit, topics in sorted(unit_topics.items())
    ]

    # The same extracted unit outline grounds the outcomes if the subject has
    # no standalone syllabus document.
    ai_syllabus_text = syllabus_text or "\n".join(
        f"Unit {unit}: {', '.join(topics)}" for unit, topics in unit_topics.items()
    )
    ai_content = ai_service.generate_lesson_plan_ai(subject=subject, syllabus_text=ai_syllabus_text)
    lecture_schedule = build_lecture_schedule(
        unit_topics,
        total_hours=total_contact_hours,
        classes_per_week=classes_per_week,
        start_date=semester_start_date,
    )
    test_schedule = build_test_quiz_schedule(
        semester_start_date, total_contact_hours, classes_per_week, weeks_per_sem
    )

    plan = normalize_lesson_plan_data({
        "subject_id": subject_id,
        "course_title": subject.get("name"),
        "course_code": subject.get("code"),
        "semester": subject.get("semester", 3),
        "section": meta.get("section", "CSE 'A'"),
        "academic_year": meta.get("academic_year", "2026-27 (Odd)"),
        "classes_per_week": classes_per_week,
        "weeks_per_sem": weeks_per_sem,
        "semester_start_date": semester_start_date,
        "class_duration": "1 Hour",
        "total_contact_hours": total_contact_hours,
        "tutorial_hours": tutorial_hours,
        "l_t_p": l_t_p,
        "cie_marks": meta.get("cie_marks", 50),
        "see_marks": meta.get("see_marks", 50),
        "duration_see": meta.get("duration_see", "3 hours"),
        "faculty_name": meta.get("faculty_name", "Assistant Professor"),
        "designation": meta.get("designation", "Assistant Professor"),
        "department": meta.get("department", "Department of Computer Science & Engineering"),
        "institution": meta.get("institution", "Siddaganga Institute of Technology, Tumakuru"),
        "affiliation": meta.get("affiliation", "An autonomous institution affiliated to VTU, Belagavi, Approved by AICTE"),

        # Pedagogical & OBE Components
        "prerequisites": ai_content.get("prerequisites", [
            "Basic knowledge of foundational programming and problem solving.",
            "Elementary mathematics and discrete logic.",
        ]),
        "course_objectives": ai_content.get("course_objectives", [
            f"Understand core concepts and paradigms of {subject.get('name')}.",
            f"Implement and analyze standard techniques and structures in {subject.get('name')}.",
            f"Evaluate engineering trade-offs and solve computational problems using {subject.get('name')}.",
            f"Apply theoretical principles to real-world software and system development.",
        ]),
        "course_outcomes": ai_content.get("course_outcomes", [
            {"co": "CO1", "text": "Apply foundational techniques and syntax to develop solutions for given problems.", "bloom": "Apply", "unit": 1},
            {"co": "CO2", "text": "Discuss and implement linear abstractions using appropriate memory allocation techniques.", "bloom": "Apply", "unit": 2},
            {"co": "CO3", "text": "Analyze and design dynamic data manipulation structures for engineering applications.", "bloom": "Analyze", "unit": 3},
            {"co": "CO4", "text": "Implement non-linear hierarchical models and examine traversal algorithms.", "bloom": "Analyze", "unit": 4},
            {"co": "CO5", "text": "Evaluate computational solutions and design robust software modules.", "bloom": "Evaluate", "unit": 5},
        ]),
        "sample_questions": ai_content.get("sample_questions", []),
        "textbooks": ai_content.get("textbooks", [
            {"title": f"Core Concepts in {subject.get('name')}", "author": "Standard Author", "edition": "2nd Edition", "publisher": "Pearson Education"},
        ]),
        "references": ai_content.get("references", [
            {"title": f"Reference Manual for {subject.get('name')}", "author": "Reference Author", "edition": "3rd Edition", "publisher": "McGraw-Hill"},
        ]),

        # Articulation matrices
        "co_po_matrix": [
            {"co": "CO1", "po": [2, 2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0], "pso": [0, 2, 0]},
            {"co": "CO2", "po": [2, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0], "pso": [0, 2, 0]},
            {"co": "CO3", "po": [2, 2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0], "pso": [0, 2, 0]},
            {"co": "CO4", "po": [2, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0], "pso": [0, 2, 0]},
            {"co": "CO5", "po": [2, 2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0], "pso": [0, 2, 0]},
        ],
        "teaching_hours_distribution": {
            "lecture_hours": total_contact_hours,
            "tutorial_lab_hours": tutorial_hours,
            "study_hr": study_hours,
            "test": test_hours,
            "quiz": quiz_hours,
            "exam": exam_hours,
            "term_work": term_work_hours,
            "total": total_contact_hours + tutorial_hours + study_hours + test_hours + quiz_hours + exam_hours + term_work_hours,
        },
        "lecture_schedule": lecture_schedule,
        "unit_contents": unit_contents,
        "test_schedule": test_schedule,
        "institution_vision": INSTITUTION_VISION,
        "department_vision": DEPARTMENT_VISION,
        "institution_missions": INSTITUTION_MISSIONS,
        "department_missions": DEPARTMENT_MISSIONS,
        "program_educational_objectives": DEFAULT_PEOS,
        "knowledge_profile": DEFAULT_WK_PROFILE,
        "program_outcomes": DEFAULT_PO_DESCRIPTIONS,
        "program_specific_outcomes": DEFAULT_PSO_DESCRIPTIONS,
        "assessment_tools": DEFAULT_ASSESSMENT_TOOLS,
        "teaching_methodologies": DEFAULT_TEACHING_METHODS,
        "tutorial_lab_components": [
            {"unit": unit, "activity": f"Practice and apply {topic}."}
            for unit, topics in sorted(unit_topics.items())
            for topic in topics[:2]
        ],
        "status": "draft",
        "approved": False,
        "created_at": db.utcnow(),
    })

    # Upsert in MongoDB
    res = db.lesson_plans().update_one(
        {"subject_id": subject_id},
        {"$set": plan},
        upsert=True,
    )
    if res.upserted_id:
        plan["_id"] = str(res.upserted_id)
    else:
        existing = db.lesson_plans().find_one({"subject_id": subject_id})
        plan["_id"] = str(existing["_id"]) if existing else ""

    return plan


def build_lesson_plan_pdf(plan: dict) -> bytes:
    """Render an institutional course plan following the supplied SIT template."""
    plan = normalize_lesson_plan_data(plan)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=1.2 * cm, bottomMargin=1.2 * cm,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm, title="Course Plan",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("lp_title_ref", parent=styles["Title"], fontSize=13, leading=15, alignment=TA_CENTER, spaceAfter=2)
    subtitle_style = ParagraphStyle("lp_sub_ref", parent=styles["Normal"], fontSize=8, leading=10, alignment=TA_CENTER)
    section_style = ParagraphStyle("lp_section_ref", parent=styles["Heading2"], fontSize=10, leading=12, spaceBefore=7, spaceAfter=3)
    body_style = ParagraphStyle("lp_body_ref", parent=styles["Normal"], fontSize=7.8, leading=10)
    cell_style = ParagraphStyle("lp_cell_ref", parent=styles["Normal"], fontSize=7, leading=8.5)
    cell_bold = ParagraphStyle("lp_cell_bold_ref", parent=cell_style, fontName="Helvetica-Bold")
    small_style = ParagraphStyle("lp_small_ref", parent=styles["Normal"], fontSize=6, leading=7)

    def p(value, style=body_style):
        return Paragraph(escape(str(value if value is not None else "")).replace("\n", "<br/>"), style)

    def section(title):
        return Paragraph(f"<b>{escape(title)}</b>", section_style)

    def make_table(rows, widths, repeat_rows=1, font_size=7):
        table = Table(rows, colWidths=widths, repeatRows=repeat_rows, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.45, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ]))
        return table

    elems = [
        p(plan.get("institution", "Siddaganga Institute of Technology, Tumakuru"), title_style),
        p(plan.get("affiliation", "An autonomous institution affiliated to VTU, Belagavi, Approved by AICTE, New Delhi, Accredited by NAAC with A++ grade and ISO 9001:2015 Certified"), subtitle_style),
        p(plan.get("department", "Department of Computer Science & Engineering"), subtitle_style),
        Spacer(1, 5),
        p(f"Course Plan for Academic Year {plan.get('academic_year', '2026-27 (Odd)')}", title_style),
        Spacer(1, 6),
    ]

    lecture_hours = plan.get("total_contact_hours", 42)
    tutorial_hours = plan.get("tutorial_hours", 28)
    total_hours_text = f"{lecture_hours}+{tutorial_hours}"
    meta_rows = [
        [p("COURSE TITLE", cell_bold), p(plan.get("course_title", "-"), cell_style), p("COURSE CODE", cell_bold), p(plan.get("course_code", "-"), cell_style)],
        [p("TOTAL CONTACT HOURS", cell_bold), p(total_hours_text, cell_style), p("L-T-P", cell_bold), p(plan.get("l_t_p", "3-2-0"), cell_style)],
        [p("CIE MARKS", cell_bold), p(plan.get("cie_marks", 50), cell_style), p("SEE MARKS", cell_bold), p(plan.get("see_marks", 50), cell_style)],
        [p("SEMESTER", cell_bold), p(plan.get("semester", "-"), cell_style), p("SECTION", cell_bold), p(plan.get("section", "-"), cell_style)],
        [p("FACULTY NAME", cell_bold), p(plan.get("faculty_name", "-"), cell_style), p("DESIGNATION", cell_bold), p(plan.get("designation", "-"), cell_style)],
    ]
    t_meta = make_table(meta_rows, [3.4 * cm, 5.3 * cm, 3.1 * cm, 5.3 * cm], repeat_rows=0)
    t_meta.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke), ("BACKGROUND", (2, 0), (2, -1), colors.whitesmoke)]))
    elems.extend([t_meta, Spacer(1, 5), section("PREREQUISITES:")])
    for index, item in enumerate(plan.get("prerequisites", []), 1):
        elems.append(p(f"{index}. {item}"))
    elems.extend([Spacer(1, 3), section("COURSE OBJECTIVES: The course will enable students to:")])
    for index, item in enumerate(plan.get("course_objectives", []), 1):
        elems.append(p(f"{index}. {item}"))

    elems.extend([Spacer(1, 4), section("UNIT-WISE COURSE CONTENTS:")])
    content_rows = [[p("Unit", cell_bold), p("Unit Title", cell_bold), p("Course Contents", cell_bold)]]
    for item in plan.get("unit_contents", []):
        topic_text = "\n".join(f"- {topic}" for topic in item.get("topics", []) if topic)
        content_rows.append([
            p(f"UNIT-{item.get('unit', '')}", cell_bold),
            p(item.get("title", ""), cell_style),
            p(topic_text, cell_style),
        ])
    elems.append(make_table(content_rows, [2.0 * cm, 4.2 * cm, 11.8 * cm]))
    elems.extend([Spacer(1, 5), section("COURSE DELIVERY PLAN:")])
    schedule_rows = [[p("Lect. No.", cell_bold), p("Date", cell_bold), p("Topic", cell_bold), p("Teaching / Instructional Methodology", cell_bold), p("Assessment Tool", cell_bold)]]
    last_unit = None
    assessment_spans: list[tuple[int, int]] = []
    assessment_by_unit: dict[int, str] = {}
    for session in plan.get("lecture_schedule", []):
        try:
            unit_number = int(session.get("unit", 1))
        except (TypeError, ValueError):
            unit_number = 1
        assessment_text = session.get("assessment_tool")
        if not session.get("assessment_tool_manual") and not assessment_text:
            assessment_text = format_unit_assessment(unit_number, plan.get("test_schedule", {}))
        assessment_by_unit.setdefault(unit_number, assessment_text or "")
    for item in plan.get("lecture_schedule", []):
        unit = item.get("unit", 1)
        if unit != last_unit:
            if assessment_spans:
                assessment_spans[-1] = (assessment_spans[-1][0], len(schedule_rows) - 1)
            schedule_rows.append([p(f"UNIT-{unit}", cell_bold), "", "", "", ""])
            last_unit = unit
            assessment_tool = item.get("assessment_tool", "")
            lecture_row = len(schedule_rows)
            assessment_spans.append((lecture_row, lecture_row))
        else:
            assessment_tool = ""
            assessment_spans[-1] = (assessment_spans[-1][0], len(schedule_rows))
        schedule_rows.append([
            p(item.get("sl_no", ""), cell_style), p(item.get("date", ""), cell_style),
            p(item.get("topic", ""), cell_style), p(item.get("methodology", "Black-Board / PPTS"), cell_style),
            p(assessment_by_unit.get(int(unit), format_unit_assessment(int(unit), plan.get("test_schedule", {}))), cell_style),
        ])
    t_schedule = make_table(schedule_rows, [1.25 * cm, 2.0 * cm, 7.1 * cm, 3.7 * cm, 3.05 * cm], repeat_rows=1)
    unit_rows = [i for i, row in enumerate(schedule_rows) if isinstance(row[0], Paragraph) and row[1] == "" and row[2] == ""]
    for row_index in unit_rows:
        t_schedule.setStyle(TableStyle([("SPAN", (0, row_index), (-1, row_index)), ("BACKGROUND", (0, row_index), (-1, row_index), colors.lightgrey)]))
    for first_row, last_row in assessment_spans:
        if last_row > first_row:
            t_schedule.setStyle(TableStyle([
                ("SPAN", (4, first_row), (4, last_row)),
                ("VALIGN", (4, first_row), (4, last_row), "MIDDLE"),
            ]))
    elems.extend([t_schedule, PageBreak(), section("TEXT BOOKS AND REFERENCE BOOKS:")])
    book_rows = [[p("Sl. No.", cell_bold), p("Title of the Book", cell_bold), p("Name of the Author/s", cell_bold), p("Name of the Publisher", cell_bold), p("Edition and Year", cell_bold)]]
    book_rows.append([p("Text books", cell_bold), "", "", "", ""])
    for index, book in enumerate(plan.get("textbooks", []), 1):
        book_rows.append([p(index, cell_style), p(book.get("title", ""), cell_style), p(book.get("author", ""), cell_style), p(book.get("publisher", ""), cell_style), p(book.get("edition", ""), cell_style)])
    book_rows.append([p("Reference Books", cell_bold), "", "", "", ""])
    for index, book in enumerate(plan.get("references", []), len(plan.get("textbooks", [])) + 1):
        book_rows.append([p(index, cell_style), p(book.get("title", ""), cell_style), p(book.get("author", ""), cell_style), p(book.get("publisher", ""), cell_style), p(book.get("edition", ""), cell_style)])
    t_books = make_table(book_rows, [1.2 * cm, 7.1 * cm, 3.3 * cm, 3.1 * cm, 2.4 * cm], repeat_rows=1)
    for row_index in (1, len(book_rows) - len(plan.get("references", [])) - 1):
        t_books.setStyle(TableStyle([("SPAN", (0, row_index), (-1, row_index)), ("BACKGROUND", (0, row_index), (-1, row_index), colors.lightgrey)]))
    elems.extend([t_books, Spacer(1, 8), section("VISION OF THE INSTITUTION:"), p(plan.get("institution_vision", INSTITUTION_VISION))])
    elems.extend([section("VISION OF THE DEPARTMENT:"), p(plan.get("department_vision", DEPARTMENT_VISION)), section("MISSION OF THE INSTITUTION:")])
    for index, text in enumerate(plan.get("institution_missions", INSTITUTION_MISSIONS), 1):
        elems.append(p(f"{index}. {text}"))
    elems.append(section("MISSION OF THE DEPARTMENT:"))
    for index, text in enumerate(plan.get("department_missions", DEPARTMENT_MISSIONS), 1):
        elems.append(p(f"{index}. {text}"))

    elems.extend([section("PROGRAM EDUCATIONAL OBJECTIVES (PEOs):")])
    for index, text in enumerate(plan.get("program_educational_objectives", DEFAULT_PEOS), 1):
        elems.append(p(f"{index}. {text}"))
    elems.append(section("KNOWLEDGE AND ATTITUDE PROFILE (WK):"))
    for text in plan.get("knowledge_profile", DEFAULT_WK_PROFILE):
        elems.append(p(text))

    elems.extend([PageBreak(), section("PROGRAM OUTCOMES (POs):")])
    po_rows = [[p("Code", cell_bold), p("Programme Outcome", cell_bold), p("Description", cell_bold)]]
    for code, title, description in plan.get("program_outcomes", DEFAULT_PO_DESCRIPTIONS):
        po_rows.append([p(code, cell_bold), p(title, cell_style), p(description, cell_style)])
    elems.extend([make_table(po_rows, [1.2 * cm, 4.2 * cm, 11.7 * cm]), section("PROGRAM SPECIFIC OUTCOMES (PSOs):")])
    pso_rows = [[p("Code", cell_bold), p("Programme Specific Outcome", cell_bold), p("Description", cell_bold)]]
    for code, title, description in plan.get("program_specific_outcomes", DEFAULT_PSO_DESCRIPTIONS):
        pso_rows.append([p(code, cell_bold), p(title, cell_style), p(description, cell_style)])
    elems.extend([make_table(pso_rows, [1.2 * cm, 4.2 * cm, 11.7 * cm]), section("COURSE OUTCOMES (COs): At the end of the course the student will be able to:")])
    co_rows = [[p("CO", cell_bold), p("Course Outcome", cell_bold), p("Bloom Level", cell_bold)]]
    for co in plan.get("course_outcomes", []):
        co_rows.append([p(co.get("co", "CO"), cell_bold), p(co.get("text", ""), cell_style), p(co.get("bloom", "Understand"), cell_style)])
    elems.extend([make_table(co_rows, [1.5 * cm, 13.0 * cm, 2.6 * cm]), Spacer(1, 5), section("COURSE ARTICULATION MATRIX (CO-PO AND CO-PSO MAPPING):")])

    co_po = plan.get("co_po_matrix", [])
    po_codes = [entry[0] for entry in plan.get("program_outcomes", DEFAULT_PO_DESCRIPTIONS)]
    pso_codes = [entry[0] for entry in plan.get("program_specific_outcomes", DEFAULT_PSO_DESCRIPTIONS)]
    matrix_header = [p("Course Outcomes", small_style)] + [p(code, small_style) for code in po_codes + pso_codes]
    matrix_rows = [matrix_header]
    for row_index, row in enumerate(co_po):
        po_values = list(row.get("po", []))[:len(po_codes)]
        po_values += [0] * (len(po_codes) - len(po_values))
        pso_values = list(row.get("pso", []))[:len(pso_codes)]
        pso_values += [0] * (len(pso_codes) - len(pso_values))
        matrix_rows.append([p(row.get("co", f"CO{row_index+1}"), small_style)] + [p(value if value else "-", small_style) for value in po_values + pso_values])
    if co_po:
        overall = [max((list(row.get("po", [])) + [0] * len(po_codes))[i] for row in co_po) for i in range(len(po_codes))]
        overall += [max((list(row.get("pso", [])) + [0] * len(pso_codes))[i] for row in co_po) for i in range(len(pso_codes))]
        matrix_rows.append([p("Overall CO", small_style)] + [p(value if value else "-", small_style) for value in overall])
    matrix_widths = [2.0 * cm] + [15.8 * cm / max(1, len(po_codes) + len(pso_codes))] * (len(po_codes) + len(pso_codes))
    elems.extend([make_table(matrix_rows, matrix_widths, font_size=5), Spacer(1, 5), section("PROGRAM ARTICULATION MATRIX:")])
    program_row = [p(plan.get("course_code", "Course"), small_style)] + [p(value if value else "-", small_style) for value in (overall if co_po else [0] * (len(po_codes) + len(pso_codes)))]
    elems.append(make_table([matrix_header, program_row], matrix_widths, font_size=5))
    elems.append(p("Degree of compliance: 1 - Low; 2 - Medium; 3 - High.", small_style))

    elems.append(section("JUSTIFICATION FOR CO-PO AND CO-PSO MAPPING:"))
    justification_rows = [[p("COs", cell_bold), p("PO/PSO Addressed", cell_bold), p("Degree of Compliance", cell_bold), p("Justification for Mapping and Compliance", cell_bold)]]
    for index, row in enumerate(co_po):
        co = next((item for item in plan.get("course_outcomes", []) if item.get("co") == row.get("co")), {})
        po_values = list(row.get("po", []))[:len(po_codes)]
        pso_values = list(row.get("pso", []))[:len(pso_codes)]
        addressed = [code for code, score in zip(po_codes, po_values) if score] + [code for code, score in zip(pso_codes, pso_values) if score]
        levels = [str(score) for score in po_values + pso_values if score]
        statement = co.get("text", "the course outcome")
        justification = f"{statement} supports the mapped programme outcomes through the knowledge and skills demonstrated by this outcome."
        justification_rows.append([p(row.get("co", f"CO{index+1}"), cell_style), p(", ".join(addressed) or "-", cell_style), p(", ".join(levels) or "-", cell_style), p(justification, cell_style)])
    elems.append(make_table(justification_rows, [1.0 * cm, 3.0 * cm, 2.4 * cm, 11.4 * cm]))

    elems.extend([PageBreak(), section("SAMPLE QUESTIONS FOR COs:")])
    for group in plan.get("sample_questions", []):
        elems.append(Paragraph(f"<b>{escape(str(group.get('co', 'CO')))}</b>", body_style))
        for index, question in enumerate(group.get("questions", []), 1):
            elems.append(p(f"{index}. {question}"))
        elems.append(Spacer(1, 3))

    elems.extend([section("ASSESSMENT TOOLS / METHODOLOGIES:")])
    assessment_rows = [[p("SL.NO", cell_bold), p("ASSESSMENT TOOLS", cell_bold), p("PUT TICK MARK", cell_bold)]]
    for index, item in enumerate(plan.get("assessment_tools", DEFAULT_ASSESSMENT_TOOLS), 1):
        assessment_rows.append([p(index, cell_style), p(item.get("name", ""), cell_style), p("X" if item.get("selected") else "", cell_style)])
    elems.append(make_table(assessment_rows, [1.2 * cm, 12.0 * cm, 4.6 * cm]))

    ict_rows = [[p("SUITABLE ICT TOOLS:", cell_bold), p("USE IN COURSE DELIVERY", cell_bold)]]
    ict_tools = plan.get("ict_tools") or [
        ("Interactive slides", "Present and review concepts across the units."),
        ("Institutional LMS / web resources", "Share course material, assignments and reference links."),
        ("Subject-specific software or IDE", "Demonstrate and practice course methods where applicable."),
        ("Collaborative documents", "Support group activities, reports and peer review."),
        ("Visualization or simulation tools", "Illustrate data, system behavior or conceptual models."),
    ]
    for tool, use in ict_tools:
        ict_rows.append([p(tool, cell_style), p(use, cell_style)])
    elems.extend([section("SUITABLE ICT TOOLS:"), make_table(ict_rows, [6.0 * cm, 11.8 * cm])])

    elems.append(section("TEACHING / DELIVERY / INSTRUCTIONAL METHODOLOGIES:"))
    method_rows = [[p("SL.NO", cell_bold), p("TEACHING / DELIVERY / INSTRUCTIONAL METHODOLOGIES", cell_bold), p("PUT TICK MARK", cell_bold)]]
    for index, item in enumerate(plan.get("teaching_methodologies", DEFAULT_TEACHING_METHODS), 1):
        method_rows.append([p(index, cell_style), p(item.get("name", ""), cell_style), p("X" if item.get("selected") else "", cell_style)])
    elems.append(make_table(method_rows, [1.2 * cm, 12.0 * cm, 4.6 * cm]))

    elems.append(section("DISTRIBUTION OF TEACHING HOURS:"))
    hours = plan.get("teaching_hours_distribution", {})
    hour_rows = [[p("Component", cell_bold), p("Hours", cell_bold)]]
    for label, key in (("Lecture Hours", "lecture_hours"), ("Tutorial / Lab Hours", "tutorial_lab_hours"), ("Study Hours", "study_hr"), ("Tests", "test"), ("Quizzes", "quiz"), ("Examination", "exam"), ("Term Work", "term_work"), ("Total", "total")):
        hour_rows.append([p(label, cell_style), p(hours.get(key, 0), cell_style)])
    elems.append(make_table(hour_rows, [12.5 * cm, 5.3 * cm]))

    elems.append(section("TUTORIAL / LAB COMPONENTS:"))
    for index, item in enumerate(plan.get("tutorial_lab_components", []), 1):
        elems.append(p(f"{index}. Unit {item.get('unit', '')}: {item.get('activity', '')}"))
    elems.append(section("ATTAINMENT OF DOMAIN INDEPENDENT POs:"))
    attainment_rows = [[p("Sl.no", cell_bold), p("Activity", cell_bold), p("Assessment Tool", cell_bold), p("Relevance to COs", cell_bold), p("Relevance to POs and PSOs", cell_bold)]]
    attainment_rows.extend([
        [p("1", cell_style), p("ABL1: Ongoing tutorial / lab work", cell_style), p("Assignments, practice and review", cell_style), p("CO1 to CO5", cell_style), p("PO1, PO2, PO3 and PO5", cell_style)],
        [p("2", cell_style), p("ABL2: Course assessment", cell_style), p("Tests, quizzes and final examination", cell_style), p("CO1 to CO5", cell_style), p("PO1 to PO5", cell_style)],
    ])
    elems.append(make_table(attainment_rows, [0.8 * cm, 3.2 * cm, 5.3 * cm, 2.8 * cm, 5.7 * cm]))

    test_schedule = plan.get("test_schedule", {})
    elems.extend([section("TEST AND QUIZ SCHEDULE:")])
    for label, key in (("Test 1", "test_1"), ("Test 2", "test_2"), ("Quiz 1", "quiz_1"), ("Quiz 2", "quiz_2")):
        elems.append(p(f"{label}: {test_schedule.get(key, '-') }"))
    elems.extend([Spacer(1, 14)])
    sign_rows = [[p("Faculty In-Charge", cell_bold), p("Head of Department (HOD)", cell_bold), p("Principal", cell_bold)]]
    sign_table = Table(sign_rows, colWidths=[5.9 * cm, 5.9 * cm, 6.0 * cm])
    sign_table.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 18)]))
    elems.append(sign_table)

    doc.build(elems)
    return buf.getvalue()
