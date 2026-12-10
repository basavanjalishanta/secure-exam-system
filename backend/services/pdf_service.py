"""University-style question paper + answer key PDF generation with ReportLab.

Formats strictly according to the VTU / Autonomous Institution standards
(e.g., Siddaganga Institute of Technology):
- USN 10-box grid and Course Code header
- Institutional banner and examination details
- Numbered full questions (Q1 to Q10) with sub-questions a), b), c)
- Outcome Box (BL, CO, PO, PSO) aligned under each sub-question
- Right-aligned mark indicators
- Confidential Answer Key styling with mark-scaled answer keys
"""
from __future__ import annotations

import io
import base64
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
    Image,
)

_styles = getSampleStyleSheet()
_H = ParagraphStyle("clg", parent=_styles["Title"], fontSize=13, leading=15, spaceAfter=2, alignment=TA_CENTER)
_SUB = ParagraphStyle("sub", parent=_styles["Normal"], alignment=TA_CENTER, fontSize=8.5, leading=11)
_EXAM = ParagraphStyle("exam", parent=_styles["Normal"], alignment=TA_CENTER, fontSize=10, leading=12, fontName="Helvetica-Bold")
_COURSE = ParagraphStyle("course", parent=_styles["Title"], alignment=TA_CENTER, fontSize=12, leading=14, spaceBefore=3, spaceAfter=3)
_NOTE = ParagraphStyle("note", parent=_styles["Normal"], fontSize=8.5, leading=11, fontName="Helvetica-Bold")
_Q_TEXT = ParagraphStyle("q_text", parent=_styles["Normal"], fontSize=9, leading=12, alignment=TA_JUSTIFY)
_Q_MARK = ParagraphStyle("q_mark", parent=_styles["Normal"], fontSize=9.5, leading=12, alignment=TA_RIGHT, fontName="Helvetica-Bold")
_OUTCOME_CELL = ParagraphStyle("out_cell", parent=_styles["Normal"], fontSize=7, leading=8.5, alignment=TA_CENTER)
_OUTCOME_LABEL = ParagraphStyle("out_lbl", parent=_styles["Normal"], fontSize=7, leading=8.5, fontName="Helvetica-Bold")
_UNIT_HDR = ParagraphStyle("unit_hdr", parent=_styles["Normal"], fontSize=11, leading=14, fontName="Helvetica-Bold", alignment=TA_CENTER)
_OR_DIVIDER = ParagraphStyle("or_div", parent=_styles["Normal"], fontSize=10, leading=13, fontName="Helvetica-Bold", alignment=TA_CENTER)
_A = ParagraphStyle("a", parent=_styles["Normal"], fontSize=8.5, leading=11.5, spaceAfter=6, leftIndent=10, alignment=TA_JUSTIFY)


def _escaped(value) -> str:
    return escape(str(value if value is not None else ""))


def _answer_key_question_number(question: dict, index: int) -> str:
    full_number = question.get("full_question_num")
    if full_number is not None:
        try:
            number = f"Q{int(full_number):02d}"
        except (TypeError, ValueError):
            number = f"Q{index:02d}"
    else:
        try:
            number = f"Q{int(question.get('index', index - 1)) + 1}"
        except (TypeError, ValueError):
            number = f"Q{index}"

    sub_part = question.get("sub_part")
    if isinstance(sub_part, str) and sub_part.strip():
        number += f"({sub_part.strip().strip('()')})"
    return number


def _usn_and_code_header(meta: dict):
    """Draws the top row: USN boxes on the left, Course code on the right."""
    row = [
        Paragraph("<b>USN</b>", ParagraphStyle("usn_lbl", parent=_styles["Normal"], fontSize=9, fontName="Helvetica-Bold")),
        Paragraph("<b>1</b>", _OUTCOME_CELL),
        Paragraph("<b>S</b>", _OUTCOME_CELL),
        Paragraph("<b>I</b>", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph("", _OUTCOME_CELL),
        Paragraph(f"<b>{_escaped(meta.get('subject_code', '3RCS02'))}</b>", ParagraphStyle("code_lbl", parent=_styles["Normal"], fontSize=10, alignment=TA_RIGHT, fontName="Helvetica-Bold")),
    ]
    col_w = [1.2 * cm] + [0.42 * cm] * 10 + [12.6 * cm]
    t = Table([row], colWidths=col_w, rowHeights=[0.45 * cm])
    t.setStyle(TableStyle([
        ("GRID", (1, 0), (10, 0), 0.5, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (10, 0), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


def _build_outcome_box(q: dict) -> Table:
    """Builds the Bloom Level, CO, PO, PSO outcome box below each sub-question."""
    bl = q.get("bl") or 2
    co = q.get("co") or min(5, max(1, q.get("unit", 1)))
    po = q.get("po") or 3
    pso = q.get("pso", "")

    cells = [
        Paragraph("<b>BL:</b>", _OUTCOME_LABEL),
        Paragraph(str(bl), _OUTCOME_CELL),
        Paragraph("<b>CO:</b>", _OUTCOME_LABEL),
        Paragraph(str(co), _OUTCOME_CELL),
        Paragraph("<b>PO:</b>", _OUTCOME_LABEL),
        Paragraph(str(po), _OUTCOME_CELL),
        Paragraph("<b>PSO:</b>", _OUTCOME_LABEL),
        Paragraph(str(pso) if pso else "", _OUTCOME_CELL),
    ]
    t = Table([cells], colWidths=[0.8 * cm, 0.7 * cm, 0.8 * cm, 0.7 * cm, 0.8 * cm, 0.7 * cm, 0.9 * cm, 0.7 * cm], rowHeights=[0.38 * cm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, -1), colors.whitesmoke),
        ("TOPPADDING", (0, 0), (-1, -1), 0.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1),
    ]))
    return t


def build_question_paper_pdf(meta: dict, questions: list[dict]) -> bytes:
    """Render a VTU-style paper matching the supplied institutional reference."""
    buf = io.BytesIO()
    page_width, page_height = A4
    course_code = str(meta.get("subject_code", ""))
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=1.35 * cm, bottomMargin=1.15 * cm,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        title=f"Question Paper - {course_code}",
    )

    def first_page(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawCentredString(page_width / 2, 0.48 * cm, "-1- Please Turn Over")
        canvas.restoreState()

    def later_page(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(1.5 * cm, page_height - 0.62 * cm, f"-{document.page}-")
        canvas.drawRightString(page_width - 1.5 * cm, page_height - 0.62 * cm, course_code)
        canvas.restoreState()

    elems = [_usn_and_code_header(meta), Spacer(1, 4)]
    college = meta.get("college_name", "")
    logo_flowable = ""
    logo_data = meta.get("logo_data")
    if isinstance(logo_data, str) and logo_data.startswith("data:image/"):
        try:
            encoded = logo_data.split(",", 1)[1]
            raw_logo = base64.b64decode(encoded, validate=True)
            logo_flowable = Image(io.BytesIO(raw_logo), width=1.35 * cm, height=1.35 * cm,
                                  kind="proportional", hAlign="CENTER")
        except (ValueError, IndexError):
            logo_flowable = ""
    institution_title = Paragraph(f"<b>{_escaped(college)}</b>", _H)
    if logo_flowable:
        header_table = Table([[logo_flowable, institution_title]], colWidths=[1.7 * cm, 16.3 * cm])
        header_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        elems.append(header_table)
    else:
        elems.append(institution_title)
    tagline = meta.get("institution_tagline") or (
        "(An Autonomous Institution affiliated to VTU, Belagavi, Approved by AICTE, New Delhi)"
        if college.startswith("Siddaganga Institute of Technology") else ""
    )
    if tagline:
        elems.append(Paragraph(_escaped(tagline), _SUB))
    elems.append(Spacer(1, 4))

    try:
        max_marks = float(meta.get("max_marks", 100))
    except (TypeError, ValueError):
        max_marks = 100
    default_exam_title = "Continuous Internal Evaluation (CIE)" if max_marks <= 50 else "Semester End Examinations B.E."
    exam_title = str(meta.get("exam_name") or default_exam_title)
    exam_date = meta.get("exam_month_year") or meta.get("date")
    if exam_date and str(exam_date).casefold() not in exam_title.casefold():
        exam_title = f"{exam_title}, {exam_date}"
    elems.append(Paragraph(_escaped(exam_title), _EXAM))
    elems.append(Paragraph(f"<b>{_escaped(meta.get('subject_name', 'Course Examination'))}</b>", _COURSE))
    elems.append(Spacer(1, 2))

    time_str = meta.get("time") or ("90 Minutes" if max_marks <= 50 else "3 Hours")
    info_table = Table(
        [[Paragraph(f"<b>Time: {_escaped(time_str)}</b>", _NOTE),
          Paragraph(f"<b>Max. Marks: {_escaped(meta.get('max_marks', 100))}</b>",
                    ParagraphStyle("mm", parent=_NOTE, alignment=TA_RIGHT))]],
        colWidths=[8.5 * cm, 9.5 * cm],
    )
    info_table.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    elems.extend([info_table, Spacer(1, 2)])

    default_note = (
        "Answer any two full questions choosing one from each unit."
        if max_marks <= 50 else "Answer any five questions choosing one full question from each unit."
    )
    instructions = meta.get("note") or meta.get("instructions") or default_note
    if isinstance(instructions, str):
        instructions = [line.strip() for line in instructions.splitlines() if line.strip()]
    elif not isinstance(instructions, (list, tuple)):
        instructions = [default_note]
    for index, instruction in enumerate(instructions):
        line = str(instruction).strip()
        if index == 0 and not line.casefold().startswith("note"):
            line = f"Note : {line}"
        elems.append(Paragraph(_escaped(line), _NOTE))
    elems.extend([Spacer(1, 4), HRFlowable(width="100%", thickness=0.8, color=colors.black), Spacer(1, 5)])

    roman_units = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}
    sub_labels = ["a", "b", "c", "d", "e"]
    has_full_question_num = any(q.get("full_question_num") is not None for q in questions)
    unit_grouped: dict[int, dict[int, list[dict]]] = {}

    if has_full_question_num:
        for q in questions:
            try:
                unit = int(q.get("unit") or 1)
                full_number = int(q.get("full_question_num") or 1)
            except (TypeError, ValueError):
                unit, full_number = 1, 1
            unit_grouped.setdefault(unit, {}).setdefault(full_number, []).append(q)
    else:
        units = sorted({int(q.get("unit") or 1) for q in questions})
        if len(questions) > 10:
            for unit in units:
                unit_questions = [q for q in questions if int(q.get("unit") or 1) == unit]
                first_number = (unit - 1) * 2 + 1
                split = max(1, (len(unit_questions) + 1) // 2)
                unit_grouped.setdefault(unit, {})[first_number] = unit_questions[:split]
                if len(unit_questions) > split:
                    unit_grouped[unit][first_number + 1] = unit_questions[split:]
        else:
            for index, q in enumerate(questions):
                unit = int(q.get("unit") or ((index // 2) + 1))
                unit_grouped.setdefault(unit, {}).setdefault(index + 1, []).append(q)

    col_widths = [1.0 * cm, 11.8 * cm, 1.4 * cm, 0.9 * cm, 0.9 * cm, 0.9 * cm, 1.1 * cm]
    unit_heading_style = ParagraphStyle(
        "reference_unit", parent=_UNIT_HDR, fontSize=10, leading=12, spaceBefore=0, spaceAfter=0
    )
    col_heading_style = ParagraphStyle(
        "reference_column", parent=_OUTCOME_LABEL, alignment=TA_CENTER, fontSize=7.5, leading=9
    )
    label_style = ParagraphStyle(
        "reference_question_number", parent=_styles["Normal"], fontSize=8.7, leading=11,
        fontName="Helvetica-Bold",
    )
    question_style = ParagraphStyle(
        "reference_question", parent=_Q_TEXT, fontSize=8.7, leading=11, alignment=TA_LEFT
    )
    value_style = ParagraphStyle(
        "reference_value", parent=_OUTCOME_CELL, fontSize=7.5, leading=9, alignment=TA_CENTER
    )

    for unit in sorted(unit_grouped):
        unit_label = roman_units.get(unit, str(unit))
        header = [
            Paragraph(f"<b>Unit - {unit_label}</b>", unit_heading_style), "",
            Paragraph("<b>M</b>", col_heading_style), Paragraph("<b>BL</b>", col_heading_style),
            Paragraph("<b>CO</b>", col_heading_style), Paragraph("<b>PO</b>", col_heading_style),
            Paragraph("<b>PSO</b>", col_heading_style),
        ]
        unit_table = Table([header], colWidths=col_widths)
        unit_table.setStyle(TableStyle([
            ("SPAN", (0, 0), (1, 0)), ("ALIGN", (0, 0), (1, 0), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LINEBELOW", (0, 0), (-1, -1), 0.45, colors.grey),
        ]))
        elems.extend([Spacer(1, 5), unit_table, Spacer(1, 3)])

        full_questions = sorted(unit_grouped[unit])
        for full_index, full_number in enumerate(full_questions):
            parts = unit_grouped[unit][full_number]
            for part_index, question in enumerate(parts):
                part = question.get("sub_part")
                if not part:
                    part = sub_labels[part_index % len(sub_labels)]
                part = str(part).strip().strip("()")
                if part and not part.endswith(")"):
                    part = f"{part})"
                number_cell = f"<b>{full_number:02d}</b>&nbsp;{_escaped(part)}" if part_index == 0 else f"&nbsp;&nbsp;&nbsp;{_escaped(part)}"
                try:
                    bloom = min(3, max(1, int(question.get("bl", 2))))
                except (TypeError, ValueError):
                    bloom = 2
                outcome_values = [
                    question.get("marks", 6), bloom,
                    question.get("co") or min(5, max(1, unit)), question.get("po") or 3,
                    question.get("pso", ""),
                ]
                row = [
                    Paragraph(number_cell, label_style),
                    Paragraph(_escaped(question.get("question", "")), question_style),
                    *[Paragraph(_escaped(value), value_style) for value in outcome_values],
                ]
                question_table = Table([row], colWidths=col_widths)
                question_table.setStyle(TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1),
                    ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]))
                elems.append(question_table)

            next_question_is_or = (
                full_index < len(full_questions) - 1
                and bool(unit_grouped[unit][full_questions[full_index + 1]][0].get("is_or"))
            )
            if next_question_is_or:
                or_table = Table([[Paragraph("<b>OR</b>", _OR_DIVIDER)]], colWidths=[18 * cm])
                or_table.setStyle(TableStyle([
                    ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ]))
                elems.append(or_table)
        elems.append(Spacer(1, 5))

    elems.extend([HRFlowable(width="100%", thickness=0.45, color=colors.grey), Spacer(1, 1)])
    doc.build(elems, onFirstPage=first_page, onLaterPages=later_page)
    return buf.getvalue()


def build_answer_key_pdf(meta: dict, questions: list[dict]) -> bytes:
    """Renders the confidential institutional Answer Key PDF."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        title="Confidential Answer Key",
    )

    elems = [
        Paragraph(f"<b>{_escaped(meta.get('college_name', 'Siddaganga Institute of Technology, Tumakuru'))}</b>", _H),
        Paragraph("<b>EXAMINATION ANSWER KEY & SCHEME OF VALUATION (CONFIDENTIAL)</b>", _EXAM),
        Paragraph(f"Subject: {_escaped(meta.get('subject_name', '-'))} ({_escaped(meta.get('subject_code', '-'))})", _SUB),
        Spacer(1, 4),
        HRFlowable(width="100%", thickness=1, color=colors.black),
        Spacer(1, 6),
    ]

    for idx, q in enumerate(questions, 1):
        answer = q.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"Question {idx} has no generated answer.")
        q_number = _answer_key_question_number(q, idx)
        q_header = f"<b>{_escaped(q_number)}. [{_escaped(q.get('marks', 6))} Marks] (Unit {_escaped(q.get('unit', 1))}, BL: {_escaped(q.get('bl', 2))}, CO: {_escaped(q.get('co', 1))})</b>: {_escaped(q.get('question', ''))}"
        elems.append(Paragraph(q_header, ParagraphStyle("ak_q", parent=_styles["Normal"], fontSize=9, fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=3)))

        scheme = q.get("answer_scheme") or {}
        expected = scheme.get("expected_answer") if isinstance(scheme, dict) else None
        answer_text = _escaped(expected if isinstance(expected, str) and expected.strip() else answer).replace("\n", "<br/>")
        elems.append(Paragraph(f"<b>Expected Answer:</b><br/>{answer_text}", _A))
        criteria = scheme.get("points", []) if isinstance(scheme, dict) else []
        if isinstance(criteria, list) and criteria:
            elems.append(Paragraph("<b>Evaluation Scheme:</b>", _A))
            for point_index, criterion in enumerate(criteria, 1):
                if not isinstance(criterion, dict):
                    continue
                criterion_text = _escaped(criterion.get("point", ""))
                criterion_marks = _escaped(criterion.get("marks", "0"))
                line = f"{point_index}. {criterion_text} - {criterion_marks} marks"
                alternatives = criterion.get("alternatives", [])
                if isinstance(alternatives, list) and alternatives:
                    line += f"<br/><font size=8>Accept equivalent wording: {_escaped('; '.join(str(item) for item in alternatives))}</font>"
                partial = criterion.get("partial_credit")
                if partial:
                    line += f"<br/><font size=8>Partial credit: {_escaped(partial)}</font>"
                elems.append(Paragraph(line, _A))
            total = scheme.get("total_marks", q.get("marks", "-"))
            elems.append(Paragraph(f"<b>Total: {_escaped(total)}/{_escaped(q.get('marks', '-'))} Marks</b>", _A))

        if q.get("answer_support"):
            sources = ", ".join(str(source) for source in (q.get("answer_sources") or ["Course Notes"]))
            support_line = f"<font size=7 color='grey'>Supported by: {_escaped(sources)} | Support score: {_escaped(q.get('answer_support'))}</font>"
            elems.append(Paragraph(support_line, ParagraphStyle("ak_sup", parent=_styles["Normal"], fontSize=7, leftIndent=10)))
        elems.append(Spacer(1, 4))

    doc.build(elems)
    return buf.getvalue()
