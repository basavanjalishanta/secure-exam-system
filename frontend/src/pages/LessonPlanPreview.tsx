import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import api, { getApiErrorMessage } from "../services/api";
import { Alert, PageHeader, Spinner } from "../components/ui";

type LessonPlan = Record<string, any> & { id: string; lecture_schedule: any[]; course_outcomes: any[] };

function lines(value: unknown): string {
  return Array.isArray(value) ? value.join("\n") : "";
}

function list(value: string): string[] {
  return value.split("\n").map((item) => item.trim()).filter(Boolean);
}

export default function LessonPlanPreview() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [plan, setPlan] = useState<LessonPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    api.get(`/lesson-plans/${id}`).then((response) => {
      if (active) setPlan(response.data.lesson_plan);
    }).catch((reason) => {
      if (active) setError(getApiErrorMessage(reason, "Could not load this lesson plan."));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [id]);

  function update(key: string, value: any) {
    setPlan((current) => current ? { ...current, [key]: value } : current);
  }

  function updateSession(index: number, key: string, value: any) {
    if (!plan) return;
    const schedule = [...plan.lecture_schedule];
    schedule[index] = {
      ...schedule[index],
      [key]: value,
      ...(key === "assessment_tool" ? { assessment_tool_manual: true } : {}),
    };
    update("lecture_schedule", schedule);
  }

  function updateOutcome(index: number, key: string, value: any) {
    if (!plan) return;
    const outcomes = [...plan.course_outcomes];
    outcomes[index] = { ...outcomes[index], [key]: value };
    update("course_outcomes", outcomes);
  }

  function updateTableEntry(key: string, index: number, column: number, value: string) {
    if (!plan) return;
    const entries = [...(plan[key] || [])];
    const row = [...entries[index]];
    row[column] = value;
    entries[index] = row;
    update(key, entries);
  }

  function updateChecklist(key: string, index: number, selected: boolean) {
    if (!plan) return;
    const entries = [...(plan[key] || [])];
    entries[index] = { ...entries[index], selected };
    update(key, entries);
  }

  function updateQuestion(groupIndex: number, questionIndex: number, value: string) {
    if (!plan) return;
    const groups = [...(plan.sample_questions || [])];
    const group = { ...groups[groupIndex], questions: [...groups[groupIndex].questions] };
    group.questions[questionIndex] = value;
    groups[groupIndex] = group;
    update("sample_questions", groups);
  }

  function updateUnitContent(index: number, key: string, value: any) {
    if (!plan) return;
    const contents = [...(plan.unit_contents || [])];
    contents[index] = { ...contents[index], [key]: value };
    update("unit_contents", contents);
  }

  function addSession() {
    if (!plan) return;
    const schedule = [...plan.lecture_schedule];
    const previous = schedule[schedule.length - 1] || { unit: 1, methodology: "Black-Board / PPTs", assessment_tool: "" };
    schedule.push({ sl_no: schedule.length + 1, date: "", unit: previous.unit, topic: "", methodology: previous.methodology, assessment_tool: previous.assessment_tool });
    update("lecture_schedule", schedule);
    update("total_contact_hours", Number(plan.total_contact_hours || 0) + 1);
  }

  function removeSession(index: number) {
    if (!plan || plan.lecture_schedule.length <= 1) return;
    update("lecture_schedule", plan.lecture_schedule.filter((_, itemIndex) => itemIndex !== index).map((item, itemIndex) => ({ ...item, sl_no: itemIndex + 1 })));
    update("total_contact_hours", Math.max(1, Number(plan.total_contact_hours || 1) - 1));
  }

  async function save() {
    if (!plan) return;
    if (plan.test_schedule?.quiz_1?.trim() && plan.test_schedule?.quiz_1?.trim() === plan.test_schedule?.quiz_2?.trim()) {
      setError("Quiz 1 and Quiz 2 must have different dates.");
      return;
    }
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const response = await api.put(`/lesson-plans/${plan.id}`, plan);
      setPlan(response.data.lesson_plan);
      setMessage("Your edits have been saved. The PDF will use this reviewed version.");
    } catch (reason) {
      setError(getApiErrorMessage(reason, "Could not save lesson plan edits."));
    } finally {
      setSaving(false);
    }
  }

  async function exportPdf() {
    if (!plan) return;
    if (plan.test_schedule?.quiz_1?.trim() && plan.test_schedule?.quiz_1?.trim() === plan.test_schedule?.quiz_2?.trim()) {
      setError("Quiz 1 and Quiz 2 must have different dates.");
      return;
    }
    setExporting(true);
    setError("");
    setMessage("");
    try {
      // Persist edits first so the exported document always matches the preview.
      const saved = await api.put(`/lesson-plans/${plan.id}`, plan);
      setPlan(saved.data.lesson_plan);
      const response = await api.get(`/lesson-plans/${plan.id}/export-pdf`, { responseType: "blob" });
      const url = URL.createObjectURL(new Blob([response.data], { type: "application/pdf" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `Course_Plan_${plan.course_code || "Course"}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setMessage("Reviewed course plan PDF downloaded.");
    } catch (reason) {
      setError(getApiErrorMessage(reason, "Could not export the reviewed course plan PDF."));
    } finally {
      setExporting(false);
    }
  }

  if (loading) return <Spinner label="Loading lesson plan preview..." />;
  if (!plan) return <div className="space-y-4"><PageHeader title="Lesson Plan Preview" /><Alert kind="error">{error || "Lesson plan not found."}</Alert><button className="btn-ghost" onClick={() => navigate("/lesson-plan")}>Back to lesson plans</button></div>;

  const textArea = (label: string, key: string, value: unknown) => (
    <label className="block space-y-1 text-sm font-medium text-slate-700">
      {label}
      <textarea className="input min-h-24" value={lines(value)} onChange={(event) => update(key, list(event.target.value))} />
    </label>
  );
  const scalarText = (label: string, key: string, value: unknown) => (
    <label className="block space-y-1 text-sm font-medium text-slate-700">
      {label}<textarea className="input min-h-20" value={typeof value === "string" ? value : ""} onChange={(event) => update(key, event.target.value)} />
    </label>
  );
  const sessionsByUnit = plan.lecture_schedule.reduce((groups: Record<string, any[]>, session: any) => {
    const unit = String(session.unit || 1);
    groups[unit] = groups[unit] || [];
    groups[unit].push(session);
    return groups;
  }, {} as Record<string, any[]>);
  const assessmentForUnit = (unit: number) => {
    const savedUnitAssessment = plan.lecture_schedule.find((session: any) => Number(session.unit) === unit);
    if (savedUnitAssessment && typeof savedUnitAssessment.assessment_tool === "string") {
      return savedUnitAssessment.assessment_tool;
    }
    const quiz1 = plan.test_schedule?.quiz_1 || "";
    const quiz2 = plan.test_schedule?.quiz_2 || "";
    if (unit === 1 || unit === 2) return `Test-1, Quiz-1 (${quiz1}) - Units 1-2`;
    if (unit === 3 || unit === 4) return `Test-2, Quiz-2 (${quiz2}) - Units 3-4`;
    return unit > 4 ? "SEE" : "";
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Review Course Lesson Plan" subtitle="Check and edit the generated draft before exporting its PDF." />
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}
      <div className="card flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="text-xl font-semibold">{plan.course_title} <span className="text-sm text-brand-700">({plan.course_code})</span></h2><p className="mt-1 text-sm text-slate-500">Draft preview · changes are saved before PDF export</p></div>
        <div className="flex flex-wrap gap-2">
          <button className="btn-ghost" onClick={() => navigate("/lesson-plan")}>Back</button>
          <button className="btn-ghost" onClick={save} disabled={saving || exporting}>{saving ? "Saving…" : "Save edits"}</button>
          <button className="btn-primary" onClick={exportPdf} disabled={saving || exporting}>{exporting ? "Preparing PDF…" : "Save and export PDF"}</button>
        </div>
      </div>

      <section className="card space-y-4">
        <h3 className="font-semibold text-slate-800">Course plan header</h3>
        <div className="grid gap-3 md:grid-cols-3">
          {([["Institution", "institution"], ["Affiliation", "affiliation"], ["Department", "department"], ["Course title", "course_title"], ["Course code", "course_code"], ["Academic year", "academic_year"], ["Semester", "semester"], ["Section", "section"], ["Faculty name", "faculty_name"], ["Designation", "designation"], ["L-T-P", "l_t_p"], ["Total lecture hours", "total_contact_hours"], ["Tutorial / lab hours", "tutorial_hours"], ["Semester start date", "semester_start_date"], ["CIE marks", "cie_marks"], ["SEE marks", "see_marks"]] as const).map(([label, key]) => (
            <label key={key} className="space-y-1 text-sm font-medium text-slate-700">{label}<input className="input" type={key === "semester_start_date" ? "date" : ["semester", "total_contact_hours", "tutorial_hours", "cie_marks", "see_marks"].includes(key) ? "number" : "text"} value={plan[key] ?? ""} onChange={(event) => update(key, event.target.type === "number" ? Number(event.target.value) : event.target.value)} /></label>
          ))}
        </div>
        <div className="grid gap-4 md:grid-cols-2">{textArea("Prerequisites", "prerequisites", plan.prerequisites)}{textArea("Course objectives", "course_objectives", plan.course_objectives)}</div>
      </section>

      <section className="card space-y-4">
        <h3 className="font-semibold text-slate-800">Unit-wise course contents</h3>
        <p className="text-xs text-slate-500">These topics are extracted from the uploaded syllabus or unit-wise course materials. Edit the list if needed.</p>
        <div className="grid gap-3 md:grid-cols-2">{(plan.unit_contents || []).map((item: any, index: number) => <div className="space-y-2 rounded border p-3" key={item.unit}><div className="font-semibold text-brand-700">Unit {item.unit}</div><input className="input" aria-label={`Unit ${item.unit} title`} value={item.title || ""} onChange={(event) => updateUnitContent(index, "title", event.target.value)} /><textarea className="input min-h-36" aria-label={`Unit ${item.unit} contents`} value={lines(item.topics)} onChange={(event) => updateUnitContent(index, "topics", list(event.target.value))} /></div>)}</div>
      </section>

      <section className="card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><div><h3 className="font-semibold text-slate-800">Course delivery plan</h3><p className="text-xs text-slate-500">Edit, add, or remove dated lecture rows before exporting.</p></div><button className="btn-ghost" onClick={addSession}>Add lecture row</button></div>
        <div className="overflow-x-auto"><table className="w-full min-w-[1000px] text-left text-sm"><thead><tr className="border-b text-xs uppercase text-slate-500"><th className="p-2">No.</th><th className="p-2">Date</th><th className="p-2">Unit</th><th className="p-2">Topic</th><th className="p-2">Teaching / Instructional Methodology</th><th className="p-2">Assessment Tool</th></tr></thead>
          <tbody>{Object.entries(sessionsByUnit).flatMap(([unit, sessions]) => sessions.map((session: any, sessionIndex: number) => {
            const index = plan.lecture_schedule.indexOf(session);
            return <tr key={session.sl_no ?? index} className="border-b align-top"><td className="p-2">{session.sl_no}</td><td className="p-2"><input className="input min-w-32" value={session.date || ""} onChange={(event) => updateSession(index, "date", event.target.value)} /></td><td className="p-2"><input className="input w-20" type="number" value={session.unit ?? 1} onChange={(event) => updateSession(index, "unit", Number(event.target.value))} /></td><td className="p-2"><textarea className="input min-w-56" value={session.topic || ""} onChange={(event) => updateSession(index, "topic", event.target.value)} /></td><td className="p-2"><textarea className="input min-w-52" value={session.methodology || ""} onChange={(event) => updateSession(index, "methodology", event.target.value)} /><button className="mt-1 text-xs text-red-700" onClick={() => removeSession(index)}>Remove lecture</button></td>{sessionIndex === 0 && <td rowSpan={sessions.length} className="border-l p-2 align-middle"><textarea className="input min-w-52" value={assessmentForUnit(Number(unit))} onChange={(event) => updateSession(index, "assessment_tool", event.target.value)} aria-label={`Assessment for Unit ${unit}`} /></td>}</tr>;
          }))}</tbody>
        </table></div>
      </section>

      <section className="card space-y-3">
        <h3 className="font-semibold text-slate-800">Course outcomes</h3>
        {plan.course_outcomes.map((outcome, index) => <div key={outcome.co || index} className="grid gap-2 rounded border p-3 md:grid-cols-[6rem_1fr_10rem_6rem]"><input className="input" value={outcome.co || ""} onChange={(event) => updateOutcome(index, "co", event.target.value)} /><textarea className="input" value={outcome.text || ""} onChange={(event) => updateOutcome(index, "text", event.target.value)} /><input className="input" value={outcome.bloom || ""} onChange={(event) => updateOutcome(index, "bloom", event.target.value)} /><input className="input" type="number" value={outcome.unit || 1} onChange={(event) => updateOutcome(index, "unit", Number(event.target.value))} /></div>)}
      </section>

      <section className="grid gap-5 md:grid-cols-2">
        <div className="card space-y-3"><h3 className="font-semibold text-slate-800">Books and references</h3>{[...[...(plan.textbooks || [])], ...(plan.references || [])].map((book, index) => <div key={`${book.title}-${index}`} className="grid gap-2 border-b pb-3 md:grid-cols-2"><input aria-label="Book title" className="input" value={book.title || ""} onChange={(event) => { const source = index < plan.textbooks.length ? "textbooks" : "references"; const listValue = [...plan[source]]; const localIndex = source === "textbooks" ? index : index - plan.textbooks.length; listValue[localIndex] = { ...listValue[localIndex], title: event.target.value }; update(source, listValue); }} /><input aria-label="Author" className="input" value={book.author || ""} onChange={(event) => { const source = index < plan.textbooks.length ? "textbooks" : "references"; const listValue = [...plan[source]]; const localIndex = source === "textbooks" ? index : index - plan.textbooks.length; listValue[localIndex] = { ...listValue[localIndex], author: event.target.value }; update(source, listValue); }} /></div>)}</div>
        <div className="card space-y-3"><h3 className="font-semibold text-slate-800">Test and quiz schedule</h3>{(["test_1", "test_2", "quiz_1", "quiz_2"] as const).map((key) => <label key={key} className="block space-y-1 text-sm font-medium capitalize text-slate-700">{key.replace(/_/g, " ")}<input className="input" value={plan.test_schedule?.[key] || ""} onChange={(event) => update("test_schedule", { ...plan.test_schedule, [key]: event.target.value })} /></label>)}</div>
      </section>

      <section className="card space-y-4">
        <h3 className="font-semibold text-slate-800">Institution and program sections</h3>
        <div className="grid gap-4 md:grid-cols-2">{scalarText("Institution vision", "institution_vision", plan.institution_vision)}{scalarText("Department vision", "department_vision", plan.department_vision)}{textArea("Institution missions", "institution_missions", plan.institution_missions)}{textArea("Department missions", "department_missions", plan.department_missions)}{textArea("Program educational objectives", "program_educational_objectives", plan.program_educational_objectives)}{textArea("Knowledge profile", "knowledge_profile", plan.knowledge_profile)}</div>
        <div className="grid gap-4 md:grid-cols-2">{([["Program outcomes", "program_outcomes"], ["Program specific outcomes", "program_specific_outcomes"]] as const).map(([title, key]) => <div key={key}><h4 className="mb-2 text-sm font-semibold">{title}</h4>{(plan[key] || []).map((item: any[], index: number) => <div className="mb-2 grid gap-1 rounded border p-2 md:grid-cols-[4rem_9rem_1fr]" key={index}>{item.map((value: any, column: number) => <input aria-label={`${title} ${index + 1}`} className="input text-xs" key={column} value={value} onChange={(event) => updateTableEntry(key, index, column, event.target.value)} />)}</div>)}</div>)}</div>
      </section>

      <section className="card space-y-4">
        <h3 className="font-semibold text-slate-800">Mapping, sample questions, and course activities</h3>
        <div className="grid gap-4 md:grid-cols-2"><div><h4 className="mb-2 text-sm font-semibold">CO-PO / CO-PSO mapping</h4>{(plan.co_po_matrix || []).map((row: any, index: number) => <div className="mb-2 rounded border p-2 text-xs" key={row.co}><b>{row.co}</b><label className="mt-1 block">PO mapping (comma separated)<input className="input" value={(row.po || []).join(",")} onChange={(event) => { const matrix = [...plan.co_po_matrix]; matrix[index] = { ...row, po: event.target.value.split(",").map((value: string) => Number(value.trim()) || 0) }; update("co_po_matrix", matrix); }} /></label><label className="mt-1 block">PSO mapping (comma separated)<input className="input" value={(row.pso || []).join(",")} onChange={(event) => { const matrix = [...plan.co_po_matrix]; matrix[index] = { ...row, pso: event.target.value.split(",").map((value: string) => Number(value.trim()) || 0) }; update("co_po_matrix", matrix); }} /></label></div>)}</div><div><h4 className="mb-2 text-sm font-semibold">Sample questions by CO</h4>{(plan.sample_questions || []).map((group: any, groupIndex: number) => <div className="mb-3 rounded border p-2 text-xs" key={group.co}><b>{group.co}</b>{group.questions?.map((question: string, index: number) => <textarea className="input mt-1" aria-label={`${group.co} sample question ${index + 1}`} value={question} key={index} onChange={(event) => updateQuestion(groupIndex, index, event.target.value)} />)}</div>)}</div></div>
        <div className="grid gap-4 md:grid-cols-2">{([["Assessment tools", "assessment_tools"], ["Teaching methodologies", "teaching_methodologies"]] as const).map(([title, key]) => <div key={key}><h4 className="mb-2 text-sm font-semibold">{title}</h4>{(plan[key] || []).map((item: any, index: number) => <label className="flex items-center gap-2 text-xs text-slate-600" key={index}><input type="checkbox" checked={Boolean(item.selected)} onChange={(event) => updateChecklist(key, index, event.target.checked)} />{item.name}</label>)}</div>)}</div>
        <div className="grid gap-4 md:grid-cols-2"><div><h4 className="mb-2 text-sm font-semibold">Teaching-hour distribution</h4>{Object.entries(plan.teaching_hours_distribution || {}).map(([key, value]) => <label className="mb-1 grid grid-cols-[1fr_6rem] items-center gap-2 text-xs text-slate-600" key={key}>{key.replace(/_/g, " ")}<input className="input" type="number" value={Number(value)} onChange={(event) => update("teaching_hours_distribution", { ...plan.teaching_hours_distribution, [key]: Number(event.target.value) })} /></label>)}</div><div><h4 className="mb-2 text-sm font-semibold">Tutorial / lab activities</h4>{(plan.tutorial_lab_components || []).map((item: any, index: number) => <div key={index} className="mb-2 grid grid-cols-[5rem_1fr] gap-2"><input className="input" type="number" value={item.unit} onChange={(event) => { const entries = [...plan.tutorial_lab_components]; entries[index] = { ...item, unit: Number(event.target.value) }; update("tutorial_lab_components", entries); }} /><input className="input" value={item.activity} onChange={(event) => { const entries = [...plan.tutorial_lab_components]; entries[index] = { ...item, activity: event.target.value }; update("tutorial_lab_components", entries); }} /></div>)}</div></div>
      </section>
      <div className="sticky bottom-3 flex justify-end"><button className="btn-primary shadow-lg" onClick={exportPdf} disabled={saving || exporting}>{exporting ? "Preparing PDF…" : "Save and export reviewed PDF"}</button></div>
    </div>
  );
}
