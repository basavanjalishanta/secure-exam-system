import { useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { questionPaperNumber } from "../services/api";
import { Alert, PageHeader, Spinner } from "../components/ui";
import { useWorkflow } from "../context/WorkflowContext";

export default function AnswerKey() {
  const navigate = useNavigate();
  const { subjectId, questions, setQuestions, paperId } = useWorkflow();
  const [busy, setBusy] = useState(false);
  const [answerPdfBusy, setAnswerPdfBusy] = useState(false);
  const [err, setErr] = useState("");
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [teacherSchemes, setTeacherSchemes] = useState<Record<number, string>>({});

  async function generate() {
    setBusy(true);
    setErr("");
    const updated = [...questions];
    let done = updated.filter((q) => q.answer && q.answer_scheme).length;
    let currentIndex = 0;
    setProgress({ done, total: updated.length });

    try {
      for (let i = 0; i < updated.length; i++) {
        currentIndex = i;
        if (updated[i].answer && updated[i].answer_scheme) continue;

        const r = await api.post("/answers/generate", {
          subject_id: subjectId,
          questions: [{ ...updated[i], teacher_scheme: teacherSchemes[i] || updated[i].teacher_scheme || "" }],
        });
        const answered = r.data.questions?.[0];
        if (!answered?.answer || !answered?.answer_scheme) {
          throw new Error("The server returned no answer.");
        }

        updated[i] = answered;
        setQuestions([...updated]);
        done++;
        setProgress({ done, total: updated.length });
      }
    } catch (e: any) {
      const message = e.response?.data?.error || e.message || "Answer generation failed";
      setErr(`Stopped at ${questionPaperNumber(updated[currentIndex], currentIndex)}: ${message}`);
    } finally {
      setBusy(false);
    }
  }

  async function createAnswerPdf() {
    if (!paperId) return;
    if (questions.some((question) => !question.answer?.trim())) {
      setErr("Generate answers for every question before creating the answer PDF.");
      return;
    }
    setAnswerPdfBusy(true);
    setErr("");
    try {
      await api.post(`/papers/${paperId}/answer-key`, { questions });
      navigate(`/papers/${paperId}`);
    } catch (e: any) {
      setErr(e.response?.data?.error || "Could not create the answer PDF.");
    } finally {
      setAnswerPdfBusy(false);
    }
  }

  if (questions.length === 0)
    return (
      <div>
        <PageHeader title="Answer Key" />
        <Alert kind="info">Generate questions first then come back here.</Alert>
      </div>
    );

  const withAnswers = questions.filter((q) => q.answer && q.answer_scheme).length;

  return (
    <div>
      <PageHeader
        title="Answer Key"
        subtitle={`${withAnswers}/${questions.length} answered \u2013 sourced from each question’s unit materials`}
        actions={
          <div className="flex gap-2">
            <button
              className="btn-primary"
              disabled={busy || withAnswers === questions.length}
              onClick={generate}
            >
              {busy ? "Generating..." : withAnswers ? "Generate Answer Schemes" : "Generate Answers"}
            </button>
            <button className="btn-ghost" onClick={() => navigate("/paper")}>
              Create Paper
            </button>
            {paperId && (
              <button
                className="btn-ghost"
                disabled={busy || answerPdfBusy || withAnswers !== questions.length}
                onClick={createAnswerPdf}
              >
                {answerPdfBusy ? "Creating PDF..." : "Create Answer PDF"}
              </button>
            )}
          </div>
        }
      />
      {err && <Alert kind="error">{err}</Alert>}

      {busy && (
        <div className="mb-4 space-y-2">
          <Spinner label={`Generating answers ${progress.done}/${progress.total}...`} />
          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
            <div
              className="h-full bg-brand-600 transition-all"
              style={{
                width: `${progress.total ? Math.round((progress.done / progress.total) * 100) : 0}%`,
              }}
            />
          </div>
          <p className="text-xs text-slate-500">
            Answers are generated locally with Ollama; generation time depends on the selected model and hardware.
          </p>
        </div>
      )}

      <div className="space-y-4">
        {questions.map((q, i) => (
          <div key={i} className="card">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-bold text-brand-700">
                {questionPaperNumber(q, i)}
              </span>
              <div className="flex-1">
                <p className="font-medium text-slate-800">
                  <span className="mr-2 badge bg-slate-100 text-slate-600">{q.marks} marks</span>
                  {q.question}
                </p>
                <div className="mt-1 flex flex-wrap gap-1 text-xs">
                  <span className="badge bg-blue-50 text-blue-700">Unit {q.unit}</span>
                  <span className="badge bg-slate-50 text-slate-600">{q.bloom_level}</span>
                  <span className="badge bg-slate-50 text-slate-600">{q.difficulty}</span>
                </div>
                {busy || !q.answer_scheme ? (
                  <label className="mt-3 block text-sm text-slate-600">
                    Teacher evaluation scheme or reference points (optional)
                    <textarea
                      className="input mt-1 min-h-20 w-full"
                      value={teacherSchemes[i] ?? q.teacher_scheme ?? ""}
                      disabled={busy}
                      placeholder="Add official criteria or reference points; the generated scheme will prioritize these."
                      onChange={(event) => setTeacherSchemes((current) => ({ ...current, [i]: event.target.value }))}
                    />
                  </label>
                ) : null}
                {q.answer ? (
                  <>
                    <p className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Expected Answer</p>
                    <pre className="mt-3 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm text-slate-700 border border-slate-200">
                      {q.answer}
                    </pre>
                    {q.answer_scheme?.points?.length ? (
                      <div className="mt-3 rounded-lg border border-slate-200 p-3 text-sm text-slate-700">
                        <p className="mb-2 font-semibold">Evaluation Scheme</p>
                        <ol className="list-decimal space-y-2 pl-5">
                          {q.answer_scheme.points.map((point, pointIndex) => (
                            <li key={pointIndex}>
                              {point.point} – {point.marks} {point.marks === 1 ? "mark" : "marks"}
                              {point.alternatives?.length ? <span className="block text-xs text-slate-500">Accept: {point.alternatives.join("; ")}</span> : null}
                              {point.partial_credit ? <span className="block text-xs text-slate-500">Partial credit: {point.partial_credit}</span> : null}
                            </li>
                          ))}
                        </ol>
                        <p className="mt-3 border-t border-slate-200 pt-2 font-semibold">
                          Total: {q.answer_scheme.points.reduce((sum, point) => sum + point.marks, 0)}/{q.marks} Marks
                        </p>
                      </div>
                    ) : null}
                    <p className="mt-1 text-xs text-slate-400">
                      Support score: {q.answer_support ?? "-"} &middot; Sources:{" "}
                      {q.answer_sources?.join(", ") || "unit-specific course materials"}
                    </p>
                  </>
                ) : (
                  <p className="mt-2 text-sm text-slate-400 italic">
                    {busy ? "Generating..." : "Not generated yet. Click 'Generate Answers' above."}
                  </p>
                )}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
