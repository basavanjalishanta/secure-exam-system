import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { Question } from "../services/api";
import { Alert, PageHeader, Spinner } from "../components/ui";
import { useWorkflow } from "../context/WorkflowContext";

type PaperMeta = {
  college_name: string; semester_type: string; semester: string;
  subject_name: string; subject_code: string; exam_name: string;
  exam_month_year: string; date: string; time: string; instructions: string;
};

const localToday = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const emptyMeta: PaperMeta = {
  college_name: "Siddaganga Institute of Technology, Tumakuru - 572 103",
  semester_type: "", semester: "", subject_name: "", subject_code: "",
  exam_name: "End Semester Examination",
  exam_month_year: new Date(`${localToday()}T00:00:00`).toLocaleString("en-US", { month: "long", year: "numeric" }),
  date: localToday(), time: "3 Hours",
  instructions: "Answer ALL questions.\nFigures to the right indicate full marks.",
};

function inferQuestionBloom(question: string, fallback = 2): number {
  const text = question.replace(/^\s*(?:q\s*)?\d+[.)]?\s*/i, "").trim().toLowerCase();
  if (/^(what is|define|list|name|state|identify|recall|enumerate|label|mention)\b/.test(text)) return 1;
  if (/\b(apply|implement|solve|calculate|compute|demonstrate|execute|design|develop|construct|formulate|analy[sz]e|compare|differentiate|distinguish|examine|evaluate|justify|assess|critique|create|propose|modify|perform|trace)\b/.test(text)) return 3;
  if (/\b(explain|describe|summari[sz]e|illustrate|interpret|discuss|outline|how does|why does)\b/.test(text)) return 2;
  return Math.min(3, Math.max(1, Number(fallback) || 2));
}
const bloomLabel = (level: number) => ["", "Remember", "Understand", "Apply"][Math.min(3, Math.max(1, level))];
const normalizeQuestionBloom = (question: Question): Question => {
  const bl = question.bl_manual ? Math.min(3, Math.max(1, Number(question.bl) || 2)) : inferQuestionBloom(question.question, question.bl || Number(question.bloom_level));
  return { ...question, bl, bloom_level: bloomLabel(bl) };
};

export default function GeneratePaper() {
  const navigate = useNavigate();
  const { subjectId, pattern, questions: workflowQuestions, setPaperId } = useWorkflow();
  const [questions, setQuestions] = useState<Question[]>(() => workflowQuestions.map(normalizeQuestionBloom));
  const [meta, setMeta] = useState<PaperMeta>(emptyMeta);
  const [bank, setBank] = useState<Question[]>([]);
  const [bankOpen, setBankOpen] = useState(false);
  const [bankSelected, setBankSelected] = useState<Record<number, boolean>>({});
  const [previewRequested, setPreviewRequested] = useState(false);
  const [previewUrl, setPreviewUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [err, setErr] = useState("");
  const [akMsg, setAkMsg] = useState("");

  useEffect(() => {
    setQuestions(workflowQuestions.map(normalizeQuestionBloom));
  }, [workflowQuestions]);

  useEffect(() => {
    if (!subjectId) return;
    api.get(`/subjects/${subjectId}`).then(({ data }) => {
      const s = data.subject;
      const semester = Number(s.semester || 1);
      setMeta((old) => ({ ...old, subject_name: s.name || "", subject_code: s.code || "", semester: String(semester), semester_type: semester % 2 ? "Odd" : "Even" }));
    }).catch(() => setErr("Could not load the active subject details."));
  }, [subjectId, pattern?.total_marks]);

  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);

  const totalMarks = useMemo(() => questions.reduce((n, q) => n + (q.is_or ? 0 : Number(q.marks || 0)), 0), [questions]);
  const missingAnswers = questions.filter((q) => !q.answer?.trim());
  const metaForApi = { ...meta, semester: Number(meta.semester), max_marks: totalMarks, instructions: meta.instructions.split("\n").map((x) => x.trim()).filter(Boolean) };

  async function renderPreview() {
    setPreviewBusy(true); setErr("");
    try {
      const response = await api.post("/papers/preview", { subject_id: subjectId, pattern, questions, meta: metaForApi }, { responseType: "blob" });
      const nextUrl = URL.createObjectURL(response.data);
      setPreviewUrl(nextUrl); setPreviewRequested(true);
    } catch (e: any) {
      let message = "Paper preview failed.";
      const body = e.response?.data;
      if (body instanceof Blob) {
        try { message = JSON.parse(await body.text()).error || message; } catch { /* use fallback */ }
      } else message = body?.error || message;
      setErr(message);
    } finally { setPreviewBusy(false); }
  }

  // Refresh the visible PDF after any edit so it remains the exact final layout.
  useEffect(() => {
    if (!previewRequested || result) return;
    const timer = window.setTimeout(() => { void renderPreview(); }, 450);
    return () => window.clearTimeout(timer);
  }, [meta, questions]);

  function editQuestion(index: number, patch: Partial<Question>) {
    setQuestions((old) => old.map((q, i) => i === index ? { ...q, ...patch } : q));
  }
  function moveQuestion(index: number, by: number) {
    setQuestions((old) => {
      const to = index + by;
      if (to < 0 || to >= old.length) return old;
      const copy = [...old];
      [copy[index], copy[to]] = [copy[to], copy[index]];
      const numbers = new Map<string, number>();
      let next = 1;
      return copy.map((q, i) => {
        const key = `${q.unit || 1}:${q.full_question_num ?? `row-${i}`}:${Boolean(q.is_or)}`;
        if (!numbers.has(key)) numbers.set(key, next++);
        return { ...q, full_question_num: numbers.get(key) };
      });
    });
  }
  function addQuestion(alternative = false, source?: Question) {
    const sameUnit = source?.unit || 1;
    const nextNo = Math.max(0, ...questions.map((q, i) => Number(q.full_question_num || i + 1))) + 1;
    setQuestions((old) => [...old, { question: "", unit: sameUnit, topic: "", marks: 1, difficulty: "Medium", bloom_level: "Understand", question_type: "Short Answer", full_question_num: nextNo, sub_part: "", is_or: alternative, bl: 2, bl_manual: false, co: sameUnit, po: 3, pso: "" } as Question]);
  }
  async function openBank() {
    try { const r = await api.get("/question-bank", { params: { subject_id: subjectId } }); setBank(r.data.questions || []); setBankOpen(true); }
    catch (e: any) { setErr(e.response?.data?.error || "Could not load the question bank."); }
  }
  function addBankQuestions() {
    const chosen = bank.filter((_, i) => bankSelected[i]);
    let nextNo = Math.max(0, ...questions.map((q, i) => Number(q.full_question_num || i + 1))) + 1;
    setQuestions((old) => [...old, ...chosen.map((q) => normalizeQuestionBloom({ ...q, full_question_num: nextNo++, co: q.co || q.unit }))]);
    setBankSelected({}); setBankOpen(false);
  }
  async function create() {
    setBusy(true); setErr("");
    try {
      const r = await api.post("/papers/generate", { subject_id: subjectId, pattern, questions, meta: metaForApi });
      setResult(r.data.paper); setPaperId(r.data.paper.id);
    } catch (e: any) { setErr(e.response?.data?.error || "Paper generation failed."); }
    finally { setBusy(false); }
  }
  async function generateAnswerKey() {
    if (missingAnswers.length) { setAkMsg(`${missingAnswers.length} question(s) still need answers. Go to Answer Key to generate them.`); return; }
    setBusy(true);
    try { await api.post(`/papers/${result.id}/answer-key`, { questions }); setAkMsg("Answer key generated and encrypted successfully."); setResult((p: any) => ({ ...p, answer_key_generated: true })); }
    catch (e: any) { setAkMsg(e.response?.data?.error || "Answer key generation failed."); }
    finally { setBusy(false); }
  }

  if (!subjectId) return <><PageHeader title="Generate Paper" /><Alert kind="info">Select an active subject first.</Alert></>;

  return <div>
    <PageHeader title="Generate Paper" subtitle="Enter examination details, edit the question list, then review the exact A4 PDF before encrypting it." />
    {err && <div className="mb-4"><Alert kind="error">{err}</Alert></div>}
    {!result ? <>
      <div className="card mb-5 flex flex-wrap items-start justify-between gap-4">
        <div><h2 className="font-semibold">Question paper header</h2><p className="mt-1 text-sm text-slate-600">{meta.college_name}</p><p className="text-sm text-slate-600">{meta.exam_name}, {meta.exam_month_year} · {meta.time}</p><p className="text-sm text-slate-600">{meta.subject_name} ({meta.subject_code}) · Semester {meta.semester_type} {meta.semester}</p></div>
        <p className="text-sm text-slate-500">Header follows the existing university PDF format. Only question paper contents are editable here.</p>
        <label className="label w-full max-w-md">Examination title
          <input
            className="input mt-1"
            value={meta.exam_name}
            onChange={(e) => setMeta((current) => ({ ...current, exam_name: e.target.value }))}
            placeholder="End Semester Examination"
          />
        </label>
      </div>
      <div className="card mb-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Question contents · {questions.length} questions · {totalMarks} marks</h2><div className="flex gap-2"><button className="btn-ghost" onClick={() => void openBank()}>Add from Question Bank</button><button className="btn-ghost" onClick={() => addQuestion()}>Add question</button></div></div>
        {questions.map((q, i) => <div className="mb-3 rounded-lg border border-slate-200 p-3" key={`${q.full_question_num}-${q.sub_part}-${i}`}>
          <div className="grid gap-2 md:grid-cols-12">
            <label className="label md:col-span-2">Number<input className="input mt-1" type="number" value={q.full_question_num || i + 1} onChange={(e) => editQuestion(i, { full_question_num: Number(e.target.value) })} /></label>
            <label className="label md:col-span-1">Unit<input className="input mt-1" type="number" min="1" value={q.unit || 1} onChange={(e) => editQuestion(i, { unit: Number(e.target.value) })} /></label>
            <label className="label md:col-span-1">Part<input className="input mt-1" value={q.sub_part || ""} onChange={(e) => editQuestion(i, { sub_part: e.target.value })} /></label>
            <label className="label md:col-span-2">Marks<input className="input mt-1" type="number" min="0.5" step="0.5" value={q.marks} onChange={(e) => editQuestion(i, { marks: Number(e.target.value) })} /></label>
            <label className="label md:col-span-1">BL ({q.bloom_level || "Understand"})<input className="input mt-1" type="number" min="1" max="3" value={q.bl || 2} onChange={(e) => { const bl = Math.min(3, Math.max(1, Number(e.target.value) || 1)); editQuestion(i, { bl, bloom_level: bloomLabel(bl), bl_manual: true }); }} /></label>
            <label className="label md:col-span-1">CO<input className="input mt-1" value={q.co || ""} onChange={(e) => editQuestion(i, { co: e.target.value })} /></label>
            <label className="label md:col-span-1">PO<input className="input mt-1" value={q.po || ""} onChange={(e) => editQuestion(i, { po: e.target.value })} /></label>
            <label className="label md:col-span-1">PSO<input className="input mt-1" value={q.pso || ""} onChange={(e) => editQuestion(i, { pso: e.target.value })} /></label>
            <div className="flex items-end gap-1 md:col-span-2"><button className="btn-ghost !px-2" title="Move up" onClick={() => moveQuestion(i, -1)}>↑</button><button className="btn-ghost !px-2" title="Move down" onClick={() => moveQuestion(i, 1)}>↓</button><button className="btn-ghost !px-2" title="Add OR alternative" onClick={() => addQuestion(true, q)}>OR</button><button className="btn-danger !px-2" onClick={() => setQuestions((old) => old.filter((_, j) => j !== i))}>Delete</button></div>
            <textarea className="input min-h-16 md:col-span-12" aria-label={`Question ${i + 1}`} value={q.question} onChange={(e) => { const question = e.target.value; const bl = inferQuestionBloom(question, q.bl || 2); editQuestion(i, { question, bl, bloom_level: bloomLabel(bl), bl_manual: false }); }} />
            <label className="flex items-center gap-2 text-sm md:col-span-12"><input type="checkbox" checked={Boolean(q.is_or)} onChange={(e) => editQuestion(i, { is_or: e.target.checked })} /> OR alternative (not counted again in total marks)</label>
          </div>
        </div>)}
        {!questions.length && <Alert kind="info">No questions selected. Add questions from the bank or create a new one.</Alert>}
      </div>
      {bankOpen && <div className="card mb-5"><div className="mb-3 flex justify-between"><h3 className="font-semibold">Question bank</h3><button className="btn-ghost" onClick={() => setBankOpen(false)}>Close</button></div><div className="max-h-72 space-y-2 overflow-auto">{bank.map((q, i) => <label key={q.id || i} className="flex gap-2 border-b py-2 text-sm"><input type="checkbox" checked={!!bankSelected[i]} onChange={(e) => setBankSelected({ ...bankSelected, [i]: e.target.checked })} /><span>{q.question} <span className="text-slate-500">(Unit {q.unit}, {q.marks} marks)</span></span></label>)}</div><button className="btn-primary mt-3" onClick={addBankQuestions}>Add selected questions</button></div>}
      <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-white/95 p-3 shadow"><span className="text-sm">Preview before approval · {questions.length} questions · {totalMarks} marks</span><div className="flex gap-2"><button className="btn-primary" disabled={previewBusy || !questions.length} onClick={() => void renderPreview()}>{previewBusy ? "Preparing preview…" : "Preview question paper"}</button>{previewRequested && <button className="btn-primary" disabled={busy || previewBusy} onClick={() => void create()}>{busy ? "Encrypting and saving…" : "Approve and create encrypted PDF"}</button>}</div></div>
      {previewRequested && <div className="card mt-5"><div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-semibold">4. Live PDF preview</h2><span className="text-sm text-slate-500">Changes refresh the PDF preview automatically.</span></div>{previewBusy && <Spinner label="Rendering A4 PDF preview" />}<iframe title="Question paper PDF preview" src={previewUrl || undefined} className="h-[78vh] w-full rounded border" />{missingAnswers.length > 0 && <p className="mt-2 text-sm text-amber-700">{missingAnswers.length} question(s) have no answer; an answer key will not be generated automatically.</p>}</div>}
    </> : <div className="max-w-2xl space-y-4"><div className="card space-y-3"><Alert kind="success">Paper approved, encrypted, and saved.</Alert><dl className="text-sm"><Row k="Paper ID" v={result.id} /><Row k="Subject" v={result.subject_name} /><Row k="Total marks" v={result.total_marks} /><Row k="Questions banked" v={result.questions_added_to_bank} /><Row k="Encryption" v={`${result.encryption?.paper?.algorithm || "AES-256-GCM"} · plaintext not stored`} /></dl><div className="flex gap-2"><button className="btn-primary" onClick={() => navigate(`/papers/${result.id}`)}>Secure Download</button><button className="btn-ghost" onClick={() => navigate("/papers")}>All Papers</button></div></div><div className="card space-y-3"><h3 className="font-medium">Answer key (optional)</h3>{akMsg && <Alert kind="info">{akMsg}</Alert>}<button className="btn-ghost" disabled={busy || missingAnswers.length > 0 || result.answer_key_generated} onClick={() => void generateAnswerKey()}>{result.answer_key_generated ? "Answer key generated" : "Generate and encrypt answer key"}</button></div></div>}
  </div>;
}

function Row({ k, v }: { k: string; v: any }) { return <div className="flex justify-between border-b border-slate-100 py-1"><dt className="text-slate-500">{k}</dt><dd className="font-medium">{String(v)}</dd></div>; }
