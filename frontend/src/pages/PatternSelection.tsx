import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { Pattern } from "../services/api";
import { Alert, PageHeader } from "../components/ui";
import SubjectPicker from "../components/SubjectPicker";
import { useWorkflow } from "../context/WorkflowContext";

// ── Types ──────────────────────────────────────────────────────────────────────

interface CustomPattern extends Pattern {
  id?: string;
  description?: string;
  or_choice?: boolean;
  num_or_choices?: number;
  instructions?: string;
  subject_id?: string;
  created_by_name?: string;
  is_custom?: boolean;
}

interface SectionDraft {
  section: string;
  count: number;
  marks_each: number;
  total: number;
}

const emptyDraft = (): {
  name: string;
  description: string;
  total_marks: number | "";
  units: number | "";
  format: "unit_or" | "sectional";
  sub_parts: string;
  marks_per_question: number | "";
  or_choice: boolean;
  num_or_choices: number | "";
  instructions: string;
  sections: SectionDraft[];
} => ({
  name: "",
  description: "",
  total_marks: "",
  units: "",
  format: "unit_or",
  sub_parts: "",
  marks_per_question: "",
  or_choice: true,
  num_or_choices: 1,
  instructions: "",
  sections: [{ section: "A", count: 5, marks_each: 20, total: 100 }],
});

// ── Helper ─────────────────────────────────────────────────────────────────────

function buildSectionsFromUnits(units: number, marksPerUnit: number): SectionDraft[] {
  const romans = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
  return Array.from({ length: units }, (_, i) => ({
    section: `Unit-${romans[i] || i + 1}`,
    count: 2,
    marks_each: marksPerUnit,
    total: marksPerUnit,
  }));
}

// ── Main Component ─────────────────────────────────────────────────────────────

export default function PatternSelection() {
  const navigate = useNavigate();
  const { subjectId, pattern, setPattern } = useWorkflow();

  // Predefined patterns
  const [defaults, setDefaults] = useState<Pattern[]>([]);
  const [suggested, setSuggested] = useState<Pattern | null>(null);

  // Custom patterns
  const [customPatterns, setCustomPatterns] = useState<CustomPattern[]>([]);

  // UI state
  const [msg, setMsg] = useState("");
  const [msgKind, setMsgKind] = useState<"success" | "error" | "info">("success");
  const [showModal, setShowModal] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState(emptyDraft());
  const [draftErrors, setDraftErrors] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [patternSelected, setPatternSelected] = useState(false);

  // Load defaults
  useEffect(() => {
    api
      .get("/pattern/defaults")
      .then((r) => setDefaults(r.data.patterns))
      .catch(() => {});
  }, []);

  // Load subject data + custom patterns when subject changes
  useEffect(() => {
    setMsg("");
    setPatternSelected(false);
    if (!subjectId) {
      setSuggested(null);
      setCustomPatterns([]);
      return;
    }
    let active = true;
    api
      .get(`/subjects/${subjectId}`)
      .then((r) => {
        if (!active) return;
        const subject = r.data.subject;
        setSuggested(subject.pattern_analysis?.suggested_pattern || null);
        setPattern(subject.selected_pattern || null);
        if (subject.selected_pattern) setPatternSelected(true);
      })
      .catch(() => {});

    api
      .get("/pattern/custom")
      .then((r) => {
        if (!active) return;
        setCustomPatterns(r.data.patterns || []);
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, [subjectId, setPattern]);

  // ── Pattern selection ──────────────────────────────────────────────────────

  async function choose(mode: "auto" | "manual", p?: Pattern) {
    try {
      const r = await api.post("/pattern/select", { subject_id: subjectId, mode, pattern: p });
      setPattern(r.data.pattern);
      setMsg(`✓ Selected "${r.data.pattern.name}".`);
      setMsgKind("success");
      setPatternSelected(true);
    } catch (e: any) {
      setMsg(e.response?.data?.error || "Could not save the selected pattern.");
      setMsgKind("error");
    }
  }

  // ── Custom pattern form helpers ────────────────────────────────────────────

  function openCreate() {
    setDraft(emptyDraft());
    setEditingId(null);
    setDraftErrors([]);
    setShowModal(true);
  }

  function openEdit(cp: CustomPattern) {
    setDraft({
      name: cp.name || "",
      description: cp.description || "",
      total_marks: cp.total_marks ?? "",
      units: cp.units ?? "",
      format: (cp.format === "unit_or" ? "unit_or" : "sectional") as any,
      sub_parts: cp.sub_parts ? cp.sub_parts.join(", ") : "",
      marks_per_question: cp.marks_per_question ?? "",
      or_choice: cp.or_choice ?? false,
      num_or_choices: cp.num_or_choices ?? 1,
      instructions: cp.instructions || "",
      sections: cp.sections ? [...cp.sections] : [],
    });
    setEditingId(cp.id || null);
    setDraftErrors([]);
    setShowModal(true);
  }

  function updateSection(idx: number, field: keyof SectionDraft, value: number | string) {
    setDraft((d) => {
      const sections = [...d.sections];
      sections[idx] = { ...sections[idx], [field]: value };
      // Auto-compute total
      if (field === "count" || field === "marks_each") {
        const c = field === "count" ? Number(value) : sections[idx].count;
        const m = field === "marks_each" ? Number(value) : sections[idx].marks_each;
        sections[idx].total = c * m;
      }
      return { ...d, sections };
    });
  }

  function addSection() {
    setDraft((d) => ({
      ...d,
      sections: [
        ...d.sections,
        { section: String.fromCharCode(65 + d.sections.length), count: 1, marks_each: 10, total: 10 },
      ],
    }));
  }

  function removeSection(idx: number) {
    setDraft((d) => ({ ...d, sections: d.sections.filter((_, i) => i !== idx) }));
  }

  function handleFormatChange(fmt: "unit_or" | "sectional") {
    setDraft((d) => {
      const units = Number(d.units) || 5;
      const totalMarks = Number(d.total_marks) || 100;
      if (fmt === "unit_or") {
        const marksPerUnit = Math.round(totalMarks / units);
        return {
          ...d,
          format: fmt,
          or_choice: true,
          sections: buildSectionsFromUnits(units, marksPerUnit),
        };
      }
      return { ...d, format: fmt, or_choice: false, sub_parts: "" };
    });
  }

  function handleUnitsChange(val: number | "") {
    setDraft((d) => {
      if (d.format === "unit_or" && val) {
        const totalMarks = Number(d.total_marks) || 100;
        const marksPerUnit = Math.round(totalMarks / val);
        return {
          ...d,
          units: val,
          sections: buildSectionsFromUnits(val, marksPerUnit),
        };
      }
      return { ...d, units: val };
    });
  }

  // Client-side validation (mirrors backend)
  function validateDraft(): string[] {
    const errors: string[] = [];
    if (!draft.name.trim()) errors.push("Pattern name is required.");
    const units = Number(draft.units);
    if (!units || units < 1) errors.push("Units must be a positive number.");
    const totalMarks = Number(draft.total_marks);
    if (!totalMarks || totalMarks < 1) errors.push("Total marks must be positive.");

    if (draft.sections.length === 0) {
      errors.push("At least one section is required.");
    } else {
      let secTotal = 0;
      draft.sections.forEach((s, i) => {
        const expected = s.count * s.marks_each;
        if (s.total !== expected) {
          errors.push(`Section ${i + 1}: total (${s.total}) must equal count × marks_each (${expected}).`);
        }
        secTotal += s.total;
      });

      const spText = draft.sub_parts.trim();
      if (spText) {
        const sp = spText.split(",").map((x) => parseInt(x.trim(), 10));
        if (sp.some(isNaN)) {
          errors.push("Sub-parts must be comma-separated numbers.");
        } else {
          const spSum = sp.reduce((a, b) => a + b, 0);
          const mpq = Number(draft.marks_per_question);
          if (mpq && spSum !== mpq) {
            errors.push(`Sub-parts sum (${spSum}) must equal marks per question (${mpq}).`);
          }
          const expectedTotal = units * spSum;
          if (totalMarks !== expectedTotal) {
            errors.push(
              `For unit-OR patterns: total_marks (${totalMarks}) must equal units × sub_parts_sum (${units} × ${spSum} = ${expectedTotal}).`
            );
          }
        }
      } else if (secTotal !== totalMarks) {
        errors.push(`Section totals (${secTotal}) must equal total marks (${totalMarks}).`);
      }
    }
    return errors;
  }

  async function savePattern() {
    const errors = validateDraft();
    if (errors.length) {
      setDraftErrors(errors);
      return;
    }
    setDraftErrors([]);
    setSaving(true);

    const spText = draft.sub_parts.trim();
    const payload: any = {
      name: draft.name.trim(),
      description: draft.description.trim(),
      total_marks: Number(draft.total_marks),
      units: Number(draft.units),
      format: draft.format,
      sections: draft.sections,
      or_choice: draft.or_choice,
      num_or_choices: Number(draft.num_or_choices) || 1,
      instructions: draft.instructions.trim(),
      subject_id: subjectId || undefined,
    };
    if (spText) {
      payload.sub_parts = spText.split(",").map((x) => parseInt(x.trim(), 10));
      payload.marks_per_question = Number(draft.marks_per_question) || undefined;
    }

    try {
      if (editingId) {
        const r = await api.put(`/pattern/custom/${editingId}`, payload);
        setCustomPatterns((prev) =>
          prev.map((cp) => (cp.id === editingId ? { ...r.data.pattern, id: editingId } : cp))
        );
        setMsg("Custom pattern updated.");
      } else {
        const r = await api.post("/pattern/custom", payload);
        setCustomPatterns((prev) => [{ ...r.data.pattern, id: r.data.pattern.id }, ...prev]);
        setMsg("Custom pattern created.");
      }
      setMsgKind("success");
      setShowModal(false);
    } catch (e: any) {
      const details: string[] = e.response?.data?.details || [];
      if (details.length) setDraftErrors(details);
      else setDraftErrors([e.response?.data?.error || "Save failed."]);
    } finally {
      setSaving(false);
    }
  }

  async function deletePattern(id: string) {
    if (!window.confirm("Delete this custom pattern?")) return;
    try {
      await api.delete(`/pattern/custom/${id}`);
      setCustomPatterns((prev) => prev.filter((cp) => cp.id !== id));
      setMsg("Pattern deleted.");
      setMsgKind("info");
    } catch {
      setMsg("Could not delete pattern.");
      setMsgKind("error");
    }
  }

  async function duplicatePattern(id: string) {
    try {
      const r = await api.post(`/pattern/custom/${id}/duplicate`);
      const newR = await api.get(`/pattern/custom/${r.data.id}`);
      setCustomPatterns((prev) => [newR.data.pattern, ...prev]);
      setMsg(`Duplicated as "${r.data.name}".`);
      setMsgKind("success");
    } catch {
      setMsg("Could not duplicate pattern.");
      setMsgKind("error");
    }
  }

  // ── Build options list ─────────────────────────────────────────────────────

  const predefinedOptions = defaults.map((p) => ({
    pattern: p,
    isSuggested: p.name === suggested?.name,
    isCustom: false,
    id: undefined as string | undefined,
  }));
  if (suggested && !defaults.some((p) => p.name === suggested.name)) {
    predefinedOptions.unshift({ pattern: suggested, isSuggested: true, isCustom: false, id: undefined });
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div>
      <PageHeader
        title="Pattern Selection"
        subtitle="Choose a predefined pattern or create your own custom pattern"
      />
      <SubjectPicker />

      {!subjectId && <Alert kind="info">Select a subject first.</Alert>}

      {msg && (
        <div className="mb-4">
          <Alert kind={msgKind}>{msg}</Alert>
        </div>
      )}

      {/* Proceed to Generate Paper banner */}
      {patternSelected && pattern && (
        <div className="mb-6 flex flex-col gap-2 rounded-lg border border-green-200 bg-green-50 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-semibold text-green-800">
              ✓ Pattern selected: <span className="text-green-700">{pattern.name}</span>
            </p>
            <p className="text-sm text-green-600">{pattern.total_marks} marks · Subject preserved</p>
          </div>
          <button
            className="btn-primary shrink-0"
            onClick={() => navigate("/generate")}
          >
            Proceed to Generate Paper →
          </button>
        </div>
      )}

      {subjectId && (
        <>
          {/* Auto-select + Create Custom */}
          <div className="mb-4 flex flex-wrap gap-3">
            <button className="btn-primary" onClick={() => choose("auto")}>
              Auto-select pattern
            </button>
            <button
              className="btn-ghost border-2 border-brand-500 font-semibold text-brand-700"
              onClick={openCreate}
            >
              + Create Custom Pattern
            </button>
          </div>

          {/* Custom Patterns */}
          {customPatterns.length > 0 && (
            <div className="mb-6">
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
                Your Custom Patterns
              </h2>
              <div className="grid gap-4 md:grid-cols-2">
                {customPatterns.map((cp) => (
                  <PatternCard
                    key={cp.id}
                    pattern={cp}
                    isSelected={pattern?.name === cp.name}
                    isSuggested={false}
                    isCustom
                    onSelect={() => choose("manual", cp)}
                    onEdit={() => openEdit(cp)}
                    onDelete={() => deletePattern(cp.id!)}
                    onDuplicate={() => duplicatePattern(cp.id!)}
                  />
                ))}
              </div>
            </div>
          )}

          {/* Predefined Patterns */}
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
            Predefined Patterns
          </h2>
          <div className="grid gap-4 md:grid-cols-2">
            {predefinedOptions.map(({ pattern: p, isSuggested }) => (
              <PatternCard
                key={p.name}
                pattern={p}
                isSelected={pattern?.name === p.name}
                isSuggested={isSuggested}
                isCustom={false}
                onSelect={() => choose("manual", p)}
              />
            ))}
          </div>
        </>
      )}

      {/* Custom Pattern Modal */}
      {showModal && (
        <CustomPatternModal
          draft={draft}
          setDraft={setDraft}
          errors={draftErrors}
          saving={saving}
          editingId={editingId}
          onSave={savePattern}
          onClose={() => setShowModal(false)}
          onUpdateSection={updateSection}
          onAddSection={addSection}
          onRemoveSection={removeSection}
          onFormatChange={handleFormatChange}
          onUnitsChange={handleUnitsChange}
        />
      )}
    </div>
  );
}

// ── PatternCard ────────────────────────────────────────────────────────────────

function PatternCard({
  pattern: p,
  isSelected,
  isSuggested,
  isCustom,
  onSelect,
  onEdit,
  onDelete,
  onDuplicate,
}: {
  pattern: CustomPattern;
  isSelected: boolean;
  isSuggested: boolean;
  isCustom: boolean;
  onSelect: () => void;
  onEdit?: () => void;
  onDelete?: () => void;
  onDuplicate?: () => void;
}) {
  return (
    <div className={`card ${isSelected ? "ring-2 ring-brand-500" : ""}`}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-medium">{p.name}</h3>
          {(p as any).description && (
            <p className="mt-0.5 text-xs text-slate-500">{(p as any).description}</p>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap gap-1">
          {isSuggested && <span className="badge bg-blue-50 text-blue-700">Suggested</span>}
          {isCustom && <span className="badge bg-purple-50 text-purple-700">Custom</span>}
          <span className="badge bg-brand-50 text-brand-700">{p.total_marks} marks</span>
        </div>
      </div>

      <table className="mt-3 w-full text-sm">
        <tbody>
          {p.sub_parts && (
            <tr className="border-b border-slate-100 font-medium text-brand-600">
              <td className="py-1">Sub-parts per Q:</td>
              <td className="py-1 text-right">
                {p.sub_parts.join(" + ")} marks (with OR choice)
              </td>
            </tr>
          )}
          {(p.sections || []).map((s) => (
            <tr key={s.section} className="border-b border-slate-100">
              <td className="py-1">
                {s.section.startsWith("Unit") ? s.section : `Section ${s.section}`}
              </td>
              <td className="py-1 text-right">
                {p.format === "unit_or"
                  ? `${s.count} questions, one OR choice · ${s.total} marks`
                  : `${s.count} × ${s.marks_each} = ${s.total}`}
              </td>
            </tr>
          ))}
          {(p as any).instructions && (
            <tr>
              <td colSpan={2} className="pt-2 text-xs text-slate-400">
                Note: {(p as any).instructions}
              </td>
            </tr>
          )}
        </tbody>
      </table>

      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn-ghost flex-1" onClick={onSelect}>
          Use this pattern
        </button>
        {isCustom && (
          <>
            <button
              className="btn-ghost px-2 text-sm"
              title="Edit"
              onClick={onEdit}
            >
              ✎
            </button>
            <button
              className="btn-ghost px-2 text-sm"
              title="Duplicate"
              onClick={onDuplicate}
            >
              ⧉
            </button>
            <button
              className="btn-ghost px-2 text-sm text-red-600 hover:bg-red-50"
              title="Delete"
              onClick={onDelete}
            >
              ✕
            </button>
          </>
        )}
      </div>
    </div>
  );
}

// ── CustomPatternModal ─────────────────────────────────────────────────────────

function CustomPatternModal({
  draft,
  setDraft,
  errors,
  saving,
  editingId,
  onSave,
  onClose,
  onUpdateSection,
  onAddSection,
  onRemoveSection,
  onFormatChange,
  onUnitsChange,
}: {
  draft: ReturnType<typeof emptyDraft>;
  setDraft: React.Dispatch<React.SetStateAction<ReturnType<typeof emptyDraft>>>;
  errors: string[];
  saving: boolean;
  editingId: string | null;
  onSave: () => void;
  onClose: () => void;
  onUpdateSection: (idx: number, field: keyof SectionDraft, value: number | string) => void;
  onAddSection: () => void;
  onRemoveSection: (idx: number) => void;
  onFormatChange: (fmt: "unit_or" | "sectional") => void;
  onUnitsChange: (v: number | "") => void;
}) {
  const isUnitOr = draft.format === "unit_or";

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4">
      <div className="relative my-8 w-full max-w-2xl rounded-xl bg-white p-6 shadow-2xl">
        <button
          className="absolute right-4 top-4 text-slate-400 hover:text-slate-700"
          onClick={onClose}
        >
          ✕
        </button>
        <h2 className="mb-4 text-lg font-semibold">
          {editingId ? "Edit Custom Pattern" : "Create Custom Pattern"}
        </h2>

        {errors.length > 0 && (
          <div className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">
            <ul className="list-disc pl-4 space-y-1">
              {errors.map((e, i) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="space-y-4">
          {/* Name & Description */}
          <div className="grid grid-cols-2 gap-4">
            <div className="col-span-2">
              <label className="label">Pattern Name *</label>
              <input
                className="input"
                value={draft.name}
                placeholder="e.g. VTU Custom 100 (6+6+8)"
                onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))}
              />
            </div>
            <div className="col-span-2">
              <label className="label">Description</label>
              <input
                className="input"
                value={draft.description}
                placeholder="Optional description"
                onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
              />
            </div>
          </div>

          {/* Total Marks + Units + Format */}
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="label">Total Marks *</label>
              <input
                className="input"
                type="number"
                min={1}
                value={draft.total_marks}
                onChange={(e) =>
                  setDraft((d) => ({ ...d, total_marks: e.target.value === "" ? "" : Number(e.target.value) }))
                }
              />
            </div>
            <div>
              <label className="label">Number of Units *</label>
              <input
                className="input"
                type="number"
                min={1}
                value={draft.units}
                onChange={(e) =>
                  onUnitsChange(e.target.value === "" ? "" : Number(e.target.value))
                }
              />
            </div>
            <div>
              <label className="label">Pattern Format</label>
              <select
                className="input"
                value={draft.format}
                onChange={(e) => onFormatChange(e.target.value as any)}
              >
                <option value="unit_or">Unit with OR choice</option>
                <option value="sectional">Sectional (A/B/C)</option>
              </select>
            </div>
          </div>

          {/* OR Choice options */}
          <div className="grid grid-cols-3 gap-4">
            <div className="flex items-center gap-2 pt-5">
              <input
                id="or_choice"
                type="checkbox"
                className="h-4 w-4"
                checked={draft.or_choice}
                onChange={(e) => setDraft((d) => ({ ...d, or_choice: e.target.checked }))}
              />
              <label htmlFor="or_choice" className="text-sm font-medium text-slate-700">
                OR Choice
              </label>
            </div>
            {draft.or_choice && (
              <div>
                <label className="label">Number of OR Choices</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  value={draft.num_or_choices}
                  onChange={(e) =>
                    setDraft((d) => ({
                      ...d,
                      num_or_choices: e.target.value === "" ? "" : Number(e.target.value),
                    }))
                  }
                />
              </div>
            )}
          </div>

          {/* Sub-parts (for unit_or) */}
          {isUnitOr && (
            <div className="grid grid-cols-2 gap-4 rounded-lg bg-brand-50 p-3">
              <div>
                <label className="label">Sub-question marks distribution</label>
                <input
                  className="input"
                  value={draft.sub_parts}
                  placeholder="e.g. 6, 6, 8"
                  onChange={(e) => setDraft((d) => ({ ...d, sub_parts: e.target.value }))}
                />
                <p className="mt-1 text-xs text-slate-500">
                  Comma-separated marks per sub-question (a, b, c…). Sum must equal marks per question.
                </p>
              </div>
              <div>
                <label className="label">Marks per Full Question</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  value={draft.marks_per_question}
                  placeholder="e.g. 20"
                  onChange={(e) =>
                    setDraft((d) => ({
                      ...d,
                      marks_per_question: e.target.value === "" ? "" : Number(e.target.value),
                    }))
                  }
                />
                <p className="mt-1 text-xs text-slate-500">
                  Total marks for one full question (Q1 or Q2). Must equal sum of sub-parts.
                </p>
              </div>
            </div>
          )}

          {/* Sections */}
          <div>
            <div className="mb-2 flex items-center justify-between">
              <label className="label mb-0">
                {isUnitOr ? "Unit Sections (auto-generated)" : "Sections *"}
              </label>
              {!isUnitOr && (
                <button className="text-xs text-brand-600 hover:underline" onClick={onAddSection}>
                  + Add Section
                </button>
              )}
            </div>
            <div className="space-y-2">
              {draft.sections.map((s, i) => (
                <div key={i} className="grid grid-cols-12 gap-2 items-center">
                  <input
                    className="input col-span-3"
                    value={s.section}
                    placeholder="Section / Unit"
                    onChange={(e) => onUpdateSection(i, "section", e.target.value)}
                    disabled={isUnitOr}
                  />
                  <input
                    className="input col-span-2"
                    type="number"
                    min={1}
                    value={s.count}
                    placeholder="Count"
                    onChange={(e) => onUpdateSection(i, "count", Number(e.target.value))}
                    disabled={isUnitOr}
                  />
                  <span className="col-span-1 text-center text-slate-400">×</span>
                  <input
                    className="input col-span-2"
                    type="number"
                    min={1}
                    value={s.marks_each}
                    placeholder="Marks"
                    onChange={(e) => onUpdateSection(i, "marks_each", Number(e.target.value))}
                    disabled={isUnitOr}
                  />
                  <span className="col-span-1 text-center text-slate-400">=</span>
                  <input
                    className="input col-span-2 font-semibold text-brand-700"
                    type="number"
                    value={s.total}
                    readOnly
                    tabIndex={-1}
                  />
                  {!isUnitOr && draft.sections.length > 1 && (
                    <button
                      className="col-span-1 text-red-400 hover:text-red-600"
                      onClick={() => onRemoveSection(i)}
                    >
                      ✕
                    </button>
                  )}
                </div>
              ))}
            </div>
            <div className="mt-2 flex justify-between text-xs text-slate-500">
              <span>Section: Count × Marks = Total</span>
              <span className="font-semibold">
                Grand Total: {draft.sections.reduce((a, s) => a + s.total, 0)} / {draft.total_marks || "?"}
              </span>
            </div>
          </div>

          {/* Instructions */}
          <div>
            <label className="label">Optional Instructions</label>
            <textarea
              className="input min-h-[60px]"
              value={draft.instructions}
              placeholder="e.g. Answer all questions from each unit."
              onChange={(e) => setDraft((d) => ({ ...d, instructions: e.target.value }))}
            />
          </div>
        </div>

        <div className="mt-6 flex justify-end gap-3">
          <button className="btn-ghost" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button className="btn-primary" onClick={onSave} disabled={saving}>
            {saving ? "Saving…" : editingId ? "Update Pattern" : "Save Pattern"}
          </button>
        </div>
      </div>
    </div>
  );
}
