import { FormEvent, useEffect, useState } from "react";
import api, { Subject } from "../services/api";
import { Alert, PageHeader, Spinner } from "../components/ui";
import { useWorkflow } from "../context/WorkflowContext";

const initialForm = { name: "", code: "", semester: 1, unitCount: 5 };

export default function SubjectManagement() {
  const { subjectId, setSubjectId } = useWorkflow();
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [lockedUnitCount, setLockedUnitCount] = useState(0);
  const [form, setForm] = useState(initialForm);
  const [units, setUnits] = useState<{ unit: number; title: string }[]>(
    Array.from({ length: 5 }, (_, i) => ({ unit: i + 1, title: "" })),
  );

  async function load() {
    const response = await api.get("/subjects");
    setSubjects(response.data.subjects);
    setLoading(false);
  }

  useEffect(() => {
    load().catch(() => setLoading(false));
  }, []);

  function setUnitCount(count: number) {
    setForm((current) => ({ ...current, unitCount: count }));
    setUnits((current) => Array.from(
      { length: count },
      (_, index) => current[index] || { unit: index + 1, title: "" },
    ));
  }

  function editSubject(subject: Subject) {
    setEditingId(subject.id);
    setLockedUnitCount(subject.units.length);
    setUnits(subject.units.map((unit) => ({ ...unit })));
    setForm({ ...initialForm, name: subject.name, code: subject.code });
    setMsg("");
  }

  function cancelEdit() {
    setEditingId(null);
    setLockedUnitCount(0);
    setForm(initialForm);
    setUnits(Array.from({ length: 5 }, (_, i) => ({ unit: i + 1, title: "" })));
    setMsg("");
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setMsg("");
    try {
      if (editingId) {
        const changes: Record<string, unknown> = { name: form.name, code: form.code };
        if (units.length > lockedUnitCount) changes.units = units;
        await api.patch(`/subjects/${editingId}`, changes);
        await load();
        setEditingId(null);
        setLockedUnitCount(0);
        setForm(initialForm);
        setUnits(Array.from({ length: 5 }, (_, i) => ({ unit: i + 1, title: "" })));
        setMsg("Subject details updated. Uploaded materials were left unchanged.");
      } else {
        await api.post("/subjects", {
          name: form.name,
          code: form.code,
          semester: Number(form.semester),
          units,
        });
        setForm(initialForm);
        setUnits(Array.from({ length: 5 }, (_, i) => ({ unit: i + 1, title: "" })));
        await load();
        setMsg("Subject created.");
      }
    } catch (err: any) {
      setMsg(err.response?.data?.error || (editingId ? "Failed to update subject." : "Failed to create subject."));
    }
  }

  if (loading) return <Spinner label="Loading subjects..." />;

  return (
    <div>
      <PageHeader title="Subject Management" subtitle="Create subjects and select the one you are working on" />
      {msg && <div className="mb-4"><Alert kind="info">{msg}</Alert></div>}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="card">
          <h3 className="mb-3 font-medium">Subjects</h3>
          <div className="space-y-2">
            {subjects.map((subject) => (
              <div
                key={subject.id}
                className={`flex items-center gap-3 rounded-lg border p-3 ${
                  subjectId === subject.id ? "border-brand-500 bg-brand-50" : "border-slate-200"
                }`}
              >
                <label className="flex min-w-0 flex-1 cursor-pointer items-center justify-between gap-3">
                  <div>
                    <p className="font-medium">
                      {subject.name} <span className="text-slate-400">({subject.code})</span>
                    </p>
                    <p className="text-xs text-slate-500">
                      Sem {subject.semester} | {subject.units.length} units
                      {subject.selected_pattern && ` | pattern: ${subject.selected_pattern.name}`}
                    </p>
                  </div>
                  <input
                    type="radio"
                    name="subject"
                    checked={subjectId === subject.id}
                    onChange={() => setSubjectId(subject.id)}
                  />
                </label>
                <button
                  type="button"
                  className="btn-ghost shrink-0 px-3 py-1.5 text-sm"
                  onClick={() => editSubject(subject)}
                >
                  Edit
                </button>
              </div>
            ))}
            {subjects.length === 0 && <p className="text-sm text-slate-400">No subjects yet.</p>}
          </div>
        </div>

        <form onSubmit={save} className="card space-y-3">
          <h3 className="font-medium">{editingId ? "Edit Subject Details" : "New Subject"}</h3>
          {editingId && (
            <p className="text-sm text-slate-500">
              Changing details or adding units keeps this subject's uploaded documents and indexed materials attached.
            </p>
          )}
          <div>
            <label className="label">Name</label>
            <input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className={editingId ? "" : "grid grid-cols-2 gap-3"}>
            <div>
              <label className="label">Code</label>
              <input className="input" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required />
            </div>
            {!editingId && (
              <div>
                <label className="label">Semester</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={10}
                  value={form.semester}
                  onChange={(e) => setForm({ ...form, semester: Number(e.target.value) })}
                />
              </div>
            )}
          </div>
          {!editingId && (
            <>
              <div>
                <label className="label">Number of units</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={10}
                  value={form.unitCount}
                  onChange={(e) => setUnitCount(Number(e.target.value))}
                />
              </div>
              {units.map((unit, index) => (
                <input
                  key={unit.unit}
                  className="input"
                  placeholder={`Unit ${unit.unit} title`}
                  value={unit.title}
                  onChange={(e) => {
                    const next = [...units];
                    next[index] = { ...unit, title: e.target.value };
                    setUnits(next);
                  }}
                />
              ))}
            </>
          )}
          {editingId && (
            <div className="space-y-2">
              <label className="label">Units</label>
              {units.map((unit, index) => (
                index < lockedUnitCount ? (
                  <div key={unit.unit} className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600">
                    Unit {unit.unit}{unit.title ? ` - ${unit.title}` : ""}
                  </div>
                ) : (
                  <input
                    key={unit.unit}
                    className="input"
                    placeholder={`Unit ${unit.unit} title`}
                    value={unit.title}
                    onChange={(event) => {
                      setUnits((current) => current.map((item, itemIndex) =>
                        itemIndex === index ? { ...item, title: event.target.value } : item,
                      ));
                    }}
                  />
                )
              ))}
              <button
                type="button"
                className="btn-ghost w-full"
                disabled={units.length >= 10}
                onClick={() => setUnits((current) => {
                  const nextUnit = current.reduce((highest, item) => Math.max(highest, item.unit), 0) + 1;
                  return [...current, { unit: nextUnit, title: "" }];
                })}
              >
                + Add unit
              </button>
            </div>
          )}
          <div className="flex gap-2">
            <button className="btn-primary w-full">
              {editingId ? "Save subject details" : "Create subject"}
            </button>
            {editingId && (
              <button type="button" className="btn-ghost" onClick={cancelEdit}>
                Cancel
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}
