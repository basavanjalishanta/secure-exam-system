"""Previous-question-paper pattern analysis + automatic pattern selection."""
import re
from collections import Counter

# Question lines vary substantially after PDF extraction. In particular, VTU
# papers often extract as ``01 a) Question text 6`` (with no brackets around
# the marks) and wrap a single question across several lines.
_SECTION_RE = re.compile(r"^\s*(?:section|part)\s*[-:]?\s*([A-D])\b.*$", re.IGNORECASE)
_UNIT_HINT_RE = re.compile(r"\bunit\s*[-:]?\s*(\d+|[IVX]+)\b", re.IGNORECASE)
_UNIT_HEADER_RE = re.compile(r"^\s*unit\s*[-:]?\s*(\d+|[IVX]+)\b", re.IGNORECASE)
_QUESTION_START_RE = re.compile(
    r"^\s*(?:Q(?:uestion)?\.?\s*)?(?P<number>\d{1,2})\s*"
    r"(?:(?P<sub>[a-e])\s*[.)]\s*|[.)-]\s*)",
    re.IGNORECASE,
)
_SUBQUESTION_START_RE = re.compile(r"^\s*\(?[a-e]\)?[.)]\s*", re.IGNORECASE)
_BRACKET_MARK_RE = re.compile(
    r"\s*[\[(]\s*(\d{1,2})\s*(?:marks?|m)?\s*[\])]\s*$", re.IGNORECASE
)
_PLAIN_MARK_RE = re.compile(r"\s+(\d{1,2})\s*$")
_PACKED_MARK_RE = re.compile(r"\s+(\d{4,6}(?:\s*,\s*\d{1,3}){1,2}|\d{4,6})\s*$")
_NON_MARK_NUMBER_RE = re.compile(
    r"\b(?:by|of|to|at|for)\s+\d{1,2}\s*$|\b(?:n|no\.?)\s*[=:]\s*\d{1,2}\s*$",
    re.IGNORECASE,
)
_NON_QUESTION_LINE_RE = re.compile(
    r"^\s*(?:BL\s*:|CO\s*:|PO\s*:|PSO\s*:|-\s*\d+\s*-|continued\b)",
    re.IGNORECASE,
)
_INSTRUCTIONS_RE = re.compile(r"^\s*(?:note\s*:|instructions?\s*:|answer any\b)", re.IGNORECASE)

_DIFFICULTY_VERBS = {
    "Easy": ["define", "list", "state", "name", "what is", "write short"],
    "Medium": ["explain", "describe", "discuss", "differentiate", "compare"],
    "Hard": ["analyze", "evaluate", "justify", "design", "derive", "prove", "critically"],
}
_TYPE_HINTS = {
    "Numerical": ["calculate", "compute", "find the value", "solve", "evaluate the"],
    "Analytical": ["analyze", "compare", "differentiate", "why", "critically"],
    "Application": ["apply", "design", "implement", "write a query", "construct", "develop"],
}


def analyze_papers(texts: list[str | dict]) -> dict:
    """Analyze a list of previous-paper plaintexts -> aggregate statistics."""
    all_questions: list[dict] = []
    section_structures: list[list[dict]] = []
    paper_results = []
    parse_notes = []

    for index, item in enumerate(texts):
        if isinstance(item, dict):
            text = item.get("text", "")
            filename = item.get("filename") or f"Paper {index + 1}"
        else:
            text = item
            filename = f"Paper {index + 1}"
        qs, sections = _parse_one(text)
        all_questions.extend(qs)
        if sections:
            section_structures.append(sections)
        marked = sum(q["marks"] is not None for q in qs)
        paper_results.append({
            "filename": filename,
            "questions_found": len(qs),
            "questions_with_marks": marked,
            "questions_without_marks": len(qs) - marked,
            "questions_with_unit": sum(q["unit"] is not None for q in qs),
        })
        if not qs:
            parse_notes.append(
                f"{filename}: no numbered questions were recognized; check whether the PDF contains selectable text."
            )
        elif marked < len(qs):
            parse_notes.append(
                f"{filename}: marks were recognized for {marked} of {len(qs)} questions."
            )

    if not all_questions:
        return {
            "papers_analyzed": len(texts),
            "questions_found": 0,
            "questions_with_marks": 0,
            "questions_with_unit": 0,
            "papers": paper_results,
            "parse_notes": parse_notes,
            "note": "No numbered questions found. Check the paper text or upload a text-based PDF.",
        }

    marks_counter = Counter(q["marks"] for q in all_questions if q["marks"] is not None)
    unit_counter = Counter(q["unit"] for q in all_questions if q["unit"])
    type_counter = Counter(q["type"] for q in all_questions)
    diff_counter = Counter(q["difficulty"] for q in all_questions)

    total_units = sum(unit_counter.values()) or 1
    unit_distribution = {
        f"unit_{u}": round(100 * c / total_units, 1) for u, c in sorted(unit_counter.items())
    }

    normalized_questions = [_normalize_q(q["text"]) for q in all_questions]
    repeats = [t for t, c in Counter(normalized_questions).items() if t and c > 1]
    topic_counter = Counter()
    for q in all_questions:
        for kw in _keywords(q["text"]):
            topic_counter[kw] += 1

    return {
        "papers_analyzed": len(texts),
        "questions_found": len(all_questions),
        "questions_with_marks": sum(q["marks"] is not None for q in all_questions),
        "questions_with_unit": sum(q["unit"] is not None for q in all_questions),
        "papers": paper_results,
        "parse_notes": parse_notes,
        "marks_distribution": {str(k): v for k, v in sorted(marks_counter.items())},
        "question_type_distribution": dict(type_counter),
        "difficulty_distribution": dict(diff_counter),
        "unit_distribution_percent": unit_distribution,
        "frequently_asked_topics": [t for t, _ in topic_counter.most_common(15)],
        "repeated_questions": repeats[:20],
        "repeated_question_count": len(repeats),
        "section_structure": _dominant_sections(section_structures),
        "suggested_pattern": suggest_pattern(marks_counter, section_structures),
    }


def _parse_one(text: str):
    questions, sections = [], []
    current_section = None
    current_unit = None
    current_question_number: str | None = None
    pending: list[str] = []
    has_outcome_columns = "MBLCOPOPSO" in text.upper()

    def flush_pending():
        """Parse one logical question assembled from wrapped PDF lines."""
        nonlocal pending
        if not pending:
            return
        joined = " ".join(pending)
        pending = []
        qtext, marks = _extract_marks(joined, has_outcome_columns)
        qtext = re.sub(r"\s+", " ", qtext).strip(" \t:;.-")
        if len(qtext) < 5:
            return
        um = _UNIT_HINT_RE.search(joined)
        questions.append(
            {
                "text": qtext,
                "marks": marks,
                "section": current_section,
                "unit": _unit_number(um.group(1)) if um else current_unit or _guess_unit(qtext),
                "difficulty": _classify(qtext, _DIFFICULTY_VERBS, "Medium"),
                "type": _classify(qtext, _TYPE_HINTS, "Theory"),
            }
        )

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        unit_match = _UNIT_HEADER_RE.match(line)
        if unit_match:
            flush_pending()
            current_unit = _unit_number(unit_match.group(1))
            current_question_number = None
            continue
        sm = _SECTION_RE.match(line)
        if sm:
            flush_pending()
            current_section = sm.group(1).upper()
            mm = re.search(r"(\d{1,2})\s*[x*×]\s*(\d{1,2})", line)
            if mm:
                sections.append(
                    {
                        "section": current_section,
                        "count": int(mm.group(1)),
                        "marks_each": int(mm.group(2)),
                        "total": int(mm.group(1)) * int(mm.group(2)),
                    }
                )
            current_question_number = None
            continue
        if _NON_QUESTION_LINE_RE.match(line):
            continue
        if _INSTRUCTIONS_RE.match(line):
            continue
        question_match = _QUESTION_START_RE.match(line)
        if question_match:
            question_text = line[question_match.end():]
            if _INSTRUCTIONS_RE.match(question_text):
                continue
            flush_pending()
            current_question_number = question_match.group("number")
            pending = [question_text]
            continue
        subquestion_match = _SUBQUESTION_START_RE.match(line)
        if subquestion_match and current_question_number:
            flush_pending()
            pending = [line[subquestion_match.end():]]
            continue
        if pending:
            pending.append(line)
    flush_pending()
    return questions, sections


def _extract_marks(text: str, has_outcome_columns: bool) -> tuple[str, int | None]:
    """Remove a trailing marks value, including marks joined to outcome codes."""
    without_unit = re.sub(
        r"\s*[\[(]?\s*unit\s*[-:]?\s*(?:\d+|[IVX]+)\s*[\])]?\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    bracket_match = _BRACKET_MARK_RE.search(without_unit)
    if bracket_match:
        return without_unit[:bracket_match.start()], int(bracket_match.group(1))

    if has_outcome_columns:
        packed_match = _PACKED_MARK_RE.search(without_unit)
        if packed_match:
            raw_value = packed_match.group(1).replace(" ", "")
            first_value = raw_value.split(",", 1)[0]
            marks = int(first_value[:2]) if first_value.startswith("10") else int(first_value[0])
            if 1 <= marks <= 30:
                return without_unit[:packed_match.start()], marks

    plain_match = _PLAIN_MARK_RE.search(without_unit)
    if plain_match and not _NON_MARK_NUMBER_RE.search(without_unit):
        marks = int(plain_match.group(1))
        if 1 <= marks <= 30:
            return without_unit[:plain_match.start()], marks
    return without_unit, None


def _unit_number(value: str) -> int | None:
    token = value.upper()
    if token in {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}:
        return {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5,
                "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}[token]
    return int(token) if token.isdigit() else None


def _dominant_sections(structures: list[list[dict]]):
    if not structures:
        return []
    key = Counter(tuple((s["section"], s["count"], s["marks_each"]) for s in st) for st in structures)
    best = key.most_common(1)[0][0]
    return [{"section": s, "count": c, "marks_each": m, "total": c * m} for s, c, m in best]


def suggest_pattern(marks_counter: Counter, structures: list[list[dict]]) -> dict:
    if structures:
        sec = _dominant_sections(structures)
        if sec:
            return {
                "name": "Derived from previous papers",
                "sections": sec,
                "total_marks": sum(s["total"] for s in sec),
            }
    if not marks_counter:
        return default_patterns()[0]

    # If dominant marks indicate a 6/6/8 or 4/8/8 or 10/10 structure, suggest VTU pattern
    # e.g., if 6, 8, 10, 4 are most frequent marks
    top_marks = [m for m, _ in marks_counter.most_common(5) if m > 2]
    # A small question count alone does not distinguish an internal from a semester paper.
    total_q_count = sum(marks_counter.values())
    observed_marks = sum(mark * count for mark, count in marks_counter.items())
    if total_q_count <= 14 and observed_marks <= 60:
        # Internal / CIE pattern
        return default_patterns()[3]  # CIE 50 Marks (6+6+8)

    if top_marks:
        # Check if 6 and 8 are present
        if 6 in top_marks and 8 in top_marks:
            return default_patterns()[0]  # VTU 6+6+8
        elif 4 in top_marks and 8 in top_marks:
            return default_patterns()[1]  # VTU 4+8+8
        elif 10 in top_marks:
            return default_patterns()[2]  # VTU 10+10

    # default to VTU standard pattern
    return default_patterns()[0]


def default_patterns() -> list[dict]:
    return [
        {
            "name": "VTU Standard 100 (6+6+8 per Unit, OR Choice)",
            "format": "unit_or",
            "units": 5,
            "sub_parts": [6, 6, 8],
            "marks_per_question": 20,
            "total_marks": 100,
            "exam_type": "Semester End Examination",
            "sections": [
                {"section": "Unit-I", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-II", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-III", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-IV", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-V", "count": 2, "marks_each": 20, "total": 20},
            ],
        },
        {
            "name": "VTU Standard 100 (4+8+8 per Unit, OR Choice)",
            "format": "unit_or",
            "units": 5,
            "sub_parts": [4, 8, 8],
            "marks_per_question": 20,
            "total_marks": 100,
            "exam_type": "Semester End Examination",
            "sections": [
                {"section": "Unit-I", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-II", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-III", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-IV", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-V", "count": 2, "marks_each": 20, "total": 20},
            ],
        },
        {
            "name": "VTU Standard 100 (10+10 per Unit, OR Choice)",
            "format": "unit_or",
            "units": 5,
            "sub_parts": [10, 10],
            "marks_per_question": 20,
            "total_marks": 100,
            "exam_type": "Semester End Examination",
            "sections": [
                {"section": "Unit-I", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-II", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-III", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-IV", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-V", "count": 2, "marks_each": 20, "total": 20},
            ],
        },
        {
            "name": "CIE / Internals 40 Marks (2 Units, 6+6+8 OR Choice, Q1-Q4)",
            "format": "unit_or",
            "units": 2,
            "sub_parts": [6, 6, 8],
            "marks_per_question": 20,
            "total_marks": 40,
            "exam_type": "Continuous Internal Evaluation (CIE)",
            "sections": [
                {"section": "Unit-I", "count": 2, "marks_each": 20, "total": 20},
                {"section": "Unit-II", "count": 2, "marks_each": 20, "total": 20},
            ],
        },
        {
            "name": "CIE / Internals 50 Marks (2 Units, 10+15 OR Choice, Q1-Q4)",
            "format": "unit_or",
            "units": 2,
            "sub_parts": [10, 15],
            "marks_per_question": 25,
            "total_marks": 50,
            "exam_type": "Continuous Internal Evaluation (CIE)",
            "sections": [
                {"section": "Unit-I", "count": 2, "marks_each": 25, "total": 25},
                {"section": "Unit-II", "count": 2, "marks_each": 25, "total": 25},
            ],
        },
        {
            "name": "CIE / Internals 50 Marks (5 Units, 10 Marks each with OR)",
            "format": "unit_or",
            "units": 5,
            "sub_parts": [5, 5],
            "marks_per_question": 10,
            "total_marks": 50,
            "exam_type": "Continuous Internal Evaluation (CIE)",
            "sections": [
                {"section": "Unit-I", "count": 2, "marks_each": 10, "total": 10},
                {"section": "Unit-II", "count": 2, "marks_each": 10, "total": 10},
                {"section": "Unit-III", "count": 2, "marks_each": 10, "total": 10},
                {"section": "Unit-IV", "count": 2, "marks_each": 10, "total": 10},
                {"section": "Unit-V", "count": 2, "marks_each": 10, "total": 10},
            ],
        },
        {
            "name": "Standard 100 (2/6/10 Sectional)",
            "sections": [
                {"section": "A", "count": 10, "marks_each": 2, "total": 20},
                {"section": "B", "count": 5, "marks_each": 6, "total": 30},
                {"section": "C", "count": 5, "marks_each": 10, "total": 50},
            ],
            "total_marks": 100,
        },
        {
            "name": "50 marks internal (2/6)",
            "sections": [
                {"section": "A", "count": 10, "marks_each": 2, "total": 20},
                {"section": "B", "count": 5, "marks_each": 6, "total": 30},
            ],
            "total_marks": 50,
        },
    ]


def normalize_pattern(pattern: dict) -> dict:
    """Keep unit-OR totals aligned with the marks actually generated for each unit."""
    if pattern.get("format") != "unit_or" and "sub_parts" not in pattern:
        return pattern

    sub_parts = [int(mark) for mark in pattern.get("sub_parts") or [6, 6, 8]]
    units = int(pattern.get("units") or 5)
    generated_total = units * sum(sub_parts)
    if pattern.get("total_marks") == generated_total:
        return pattern

    normalized = dict(pattern)
    normalized["total_marks"] = generated_total
    normalized["name"] = re.sub(
        r"\b\d+\s+Marks\b",
        f"{generated_total} Marks",
        pattern.get("name", ""),
        count=1,
        flags=re.IGNORECASE,
    )
    marks_per_unit = sum(sub_parts)
    normalized["sections"] = [
        {
            **section,
            "marks_each": marks_per_unit,
            "total": marks_per_unit,
        }
        if str(section.get("section", "")).startswith("Unit-")
        else section
        for section in pattern.get("sections", [])
    ]
    return normalized


def build_generation_plan(pattern: dict, units: list[int], unit_weights: dict | None = None) -> list[dict]:
    """Turn a pattern + unit weighting into per-question generation slots."""
    required_units = pattern.get("units")
    units = units or list(range(1, int(required_units or 5) + 1))
    try:
        units = list(dict.fromkeys(int(unit) for unit in units))
    except (TypeError, ValueError):
        raise ValueError("Selected units must be a list of unit numbers.") from None
    slots: list[dict] = []

    # Check if this is a VTU Unit-OR pattern
    if pattern.get("format") == "unit_or" or "sub_parts" in pattern:
        if required_units is not None and len(units) != int(required_units):
            raise ValueError(
                f"This pattern requires exactly {required_units} units; "
                f"{len(units)} selected."
            )
        sub_parts = pattern.get("sub_parts") or [6, 6, 8]
        sub_labels = ["a", "b", "c", "d", "e"]

        for u_idx, u in enumerate(units):
            fq_base = u_idx * 2 + 1  # 1, 3, 5, 7, 9
            roman_unit = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}.get(u, str(u))
            section_label = f"Unit-{roman_unit}"

            # Question group 1 (Main Question, e.g. Q01)
            for sp_idx, marks in enumerate(sub_parts):
                slots.append({
                    "section": section_label,
                    "unit": u,
                    "marks": marks,
                    "difficulty": _difficulty_for_marks(marks),
                    "bloom_level": _bloom_for_marks(marks),
                    "question_type": "Theory" if marks <= 2 else "Analytical" if marks >= 10 else "Application",
                    "full_question_num": fq_base,
                    "sub_part": sub_labels[sp_idx % len(sub_labels)],
                    "is_or": False,
                })

            # Question group 2 (OR Question, e.g. Q02)
            for sp_idx, marks in enumerate(sub_parts):
                slots.append({
                    "section": section_label,
                    "unit": u,
                    "marks": marks,
                    "difficulty": _difficulty_for_marks(marks),
                    "bloom_level": _bloom_for_marks(marks),
                    "question_type": "Theory" if marks <= 2 else "Analytical" if marks >= 10 else "Application",
                    "full_question_num": fq_base + 1,
                    "sub_part": sub_labels[sp_idx % len(sub_labels)],
                    "is_or": True,
                })
        return slots

    weights = _resolve_weights(units, unit_weights)
    ui = 0
    order = _weighted_unit_order(units, weights)
    for section in pattern.get("sections", []):
        for _ in range(section["count"]):
            unit = order[ui % len(order)]
            ui += 1
            marks = section["marks_each"]
            slots.append(
                {
                    "section": section["section"],
                    "unit": unit,
                    "marks": marks,
                    "difficulty": _difficulty_for_marks(marks),
                    "bloom_level": _bloom_for_marks(marks),
                    "question_type": "Theory" if marks <= 2 else "Analytical" if marks >= 10 else "Application",
                }
            )
    return slots


def _resolve_weights(units, unit_weights):
    if unit_weights:
        return {int(k.replace("unit_", "")) if isinstance(k, str) else int(k): float(v)
                for k, v in unit_weights.items()}
    return {u: 1.0 for u in units}


def _weighted_unit_order(units, weights):
    order = []
    scaled = {u: max(1, round(weights.get(u, 1.0) * 10)) for u in units}
    maxrep = max(scaled.values())
    for rep in range(maxrep):
        for u in units:
            if scaled[u] > rep:
                order.append(u)
    return order or list(units)


def _difficulty_for_marks(m):
    return "Easy" if m <= 2 else "Medium" if m <= 6 else "Hard"


def _bloom_for_marks(m):
    return "Remember" if m <= 2 else "Understand" if m <= 6 else "Analyze"


# --- small text classifiers ---
def _classify(text: str, table: dict, default: str) -> str:
    low = text.lower()
    for label, hints in table.items():
        if any(re.search(rf"(?<!\w){re.escape(h)}(?!\w)", low) for h in hints):
            return label
    return default


def _guess_unit(text: str):
    m = _UNIT_HINT_RE.search(text)
    return _unit_number(m.group(1)) if m else None


_STOP = set(
    "the a an of to in and or is are for with on by as explain describes describe discussed "
    "discuss define defined list state write give differentiate compare what why how any all "
    "following using use develop demonstrate illustrate construct identify outline summarize "
    "briefly example examples suitable neat following six four five two three first second "
    "different various each key important type types role between statement supporting diagram "
    "significance analyze analysis derive evaluate prove justify steps involved represent across".split()
)


def _keywords(text: str):
    tokens = list(re.finditer(r"[A-Za-z][A-Za-z-]*", text))
    words = [token.group().lower() for token in tokens if len(token.group()) > 2]
    meaningful = [word.lower() for word in words if word.lower() not in _STOP]
    phrases = [
        f"{left.group().lower()} {right.group().lower()}"
        for left, right in zip(tokens, tokens[1:])
        if text[left.end():right.start()].strip(" ,")
        == "" and left.group().lower() not in _STOP and right.group().lower() not in _STOP
    ]
    return list(dict.fromkeys(phrases or meaningful))[:8]


def _normalize_q(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()