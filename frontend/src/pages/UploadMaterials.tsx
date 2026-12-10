import { FormEvent, useCallback, useEffect, useState } from "react";
import api, { Subject } from "../services/api";
import { Alert, PageHeader, Spinner } from "../components/ui";
import SubjectPicker from "../components/SubjectPicker";
import { useWorkflow } from "../context/WorkflowContext";

type MaterialType = "notes" | "syllabus" | "reference_material";

interface UploadedDocument {
  id: string;
  filename: string;
  type: string;
  document_type?: string;
  unit_number: number | null;
  assigned_unit?: number | null;
  char_count?: number;
  preview?: string;
}

const MATERIAL_TYPES: { value: MaterialType; label: string }[] = [
  { value: "notes", label: "Notes" },
  { value: "syllabus", label: "Syllabus" },
  { value: "reference_material", label: "Reference Material" },
];

export default function UploadMaterials() {
  const { subjectId } = useWorkflow();
  const [subject, setSubject] = useState<Subject | null>(null);
  const [docs, setDocs] = useState<UploadedDocument[]>([]);
  const [unitTypes, setUnitTypes] = useState<Record<number, MaterialType>>({});
  const [unitFiles, setUnitFiles] = useState<Record<number, File | null>>({});
  const [fileInputKeys, setFileInputKeys] = useState<Record<number, number>>({});
  const [paperFile, setPaperFile] = useState<File | null>(null);
  const [paperUnit, setPaperUnit] = useState("");
  const [paperInputKey, setPaperInputKey] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [assigning, setAssigning] = useState<string | null>(null);
  const [assignments, setAssignments] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<{ kind: "error" | "success" | "info"; text: string } | null>(null);
  const [loading, setLoading] = useState(false);

  const loadDocuments = useCallback(async () => {
    if (!subjectId) {
      setDocs([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const response = await api.get(`/documents/${subjectId}`);
      setDocs(response.data.documents);
    } catch (error: any) {
      setNotice({ kind: "error", text: error.response?.data?.error || "Could not load documents." });
    } finally {
      setLoading(false);
    }
  }, [subjectId]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  const units = subject?.units?.length
    ? subject.units
    : [1, 2, 3, 4, 5].map((unit) => ({ unit, title: "" }));
  const unassignedDocs = docs.filter(
    (doc) => doc.type !== "previous_paper" && doc.unit_number == null,
  );
  const previousPapers = docs.filter((doc) => doc.type === "previous_paper");

  async function upload(e: FormEvent, unitNumber?: number) {
    e.preventDefault();
    if (!subjectId) return;
    const file = unitNumber === undefined ? paperFile : unitFiles[unitNumber];
    if (!file) return;

    const type = unitNumber === undefined ? "previous_paper" : unitTypes[unitNumber] || "notes";
    const key = unitNumber === undefined ? "previous_paper" : `unit-${unitNumber}`;
    setBusy(key);
    setNotice(null);
    const formData = new FormData();
    formData.append("subject_id", subjectId);
    formData.append("type", type);
    if (unitNumber !== undefined) formData.append("unit_number", String(unitNumber));
    else if (paperUnit) formData.append("unit_number", paperUnit);
    formData.append("file", file);

    try {
      const response = await api.post("/documents/upload", formData);
      setNotice({
        kind: "success",
        text: `Uploaded "${response.data.document.filename}" — ${response.data.document.chunks_indexed} chunks indexed.`,
      });
      if (unitNumber === undefined) {
        setPaperFile(null);
        setPaperUnit("");
        setPaperInputKey((value) => value + 1);
      } else {
        setUnitFiles((current) => ({ ...current, [unitNumber]: null }));
        setFileInputKeys((current) => ({ ...current, [unitNumber]: (current[unitNumber] || 0) + 1 }));
      }
      await loadDocuments();
    } catch (error: any) {
      setNotice({ kind: "error", text: error.response?.data?.error || "Upload failed." });
    } finally {
      setBusy(null);
    }
  }

  async function removeDocument(documentId: string) {
    setDeleting(documentId);
    setNotice(null);
    try {
      await api.delete(`/documents/${documentId}`);
      setNotice({ kind: "success", text: "Document and its indexed chunks were deleted." });
      await loadDocuments();
    } catch (error: any) {
      setNotice({ kind: "error", text: error.response?.data?.error || "Could not delete the document." });
    } finally {
      setDeleting(null);
    }
  }

  async function assignDocument(documentId: string) {
    const unitNumber = assignments[documentId];
    if (!unitNumber) return;
    setAssigning(documentId);
    setNotice(null);
    try {
      await api.patch(`/documents/${documentId}/unit`, { unit_number: Number(unitNumber) });
      setAssignments((current) => ({ ...current, [documentId]: "" }));
      setNotice({ kind: "success", text: "Document assigned; its chunks are now scoped to that unit." });
      await loadDocuments();
    } catch (error: any) {
      setNotice({ kind: "error", text: error.response?.data?.error || "Could not assign the document." });
    } finally {
      setAssigning(null);
    }
  }

  function documentList(items: UploadedDocument[]) {
    if (loading) return <Spinner />;
    if (items.length === 0) return <p className="text-sm text-slate-400">No documents uploaded.</p>;
    return (
      <ul className="space-y-2">
        {items.map((doc) => (
          <li key={doc.id} className="rounded-lg border border-slate-200 p-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="break-all text-sm font-medium text-slate-800">{doc.filename}</p>
                <p className="mt-1 text-xs text-slate-500">
                  {doc.document_type || doc.type} · {doc.char_count ?? 0} characters
                </p>
                {doc.preview && <p className="mt-1 line-clamp-2 text-xs text-slate-400">{doc.preview}</p>}
              </div>
              <button
                className="shrink-0 text-xs text-red-600 hover:underline disabled:opacity-50"
                disabled={deleting === doc.id}
                onClick={() => void removeDocument(doc.id)}
                type="button"
              >
                {deleting === doc.id ? "Deleting…" : "Delete"}
              </button>
            </div>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div>
      <PageHeader
        title="Upload Materials"
        subtitle="Upload course documents by unit. Only the selected unit’s indexed material is used for its questions and answers."
      />
      <SubjectPicker onChange={setSubject} />
      {!subjectId && <Alert kind="info">Select a subject to upload materials.</Alert>}

      {subjectId && (
        <div className="space-y-6">
          {notice && <Alert kind={notice.kind}>{notice.text}</Alert>}

          <section>
            <h2 className="mb-3 text-lg font-semibold">Unit-wise course materials</h2>
            <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
              {units.map((unit) => {
                const unitDocs = docs.filter(
                  (doc) => doc.type !== "previous_paper" && Number(doc.unit_number) === unit.unit,
                );
                const selectedFile = unitFiles[unit.unit] || null;
                const uploadKey = `unit-${unit.unit}`;
                return (
                  <article key={unit.unit} className="card flex flex-col gap-4">
                    <div>
                      <h3 className="font-semibold">Unit {unit.unit} – Upload Materials</h3>
                      {unit.title && <p className="mt-1 text-sm text-slate-500">{unit.title}</p>}
                    </div>
                    <form onSubmit={(event) => void upload(event, unit.unit)} className="space-y-3">
                      <div>
                        <label className="label" htmlFor={`type-${unit.unit}`}>Document type</label>
                        <select
                          id={`type-${unit.unit}`}
                          className="input"
                          value={unitTypes[unit.unit] || "notes"}
                          onChange={(event) =>
                            setUnitTypes((current) => ({
                              ...current,
                              [unit.unit]: event.target.value as MaterialType,
                            }))
                          }
                        >
                          {MATERIAL_TYPES.map((type) => (
                            <option key={type.value} value={type.value}>{type.label}</option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="label" htmlFor={`file-${unit.unit}`}>PDF, DOCX or TXT file</label>
                        <input
                          key={fileInputKeys[unit.unit] || 0}
                          id={`file-${unit.unit}`}
                          className="input"
                          type="file"
                          accept=".pdf,.docx,.txt"
                          required
                          onChange={(event) =>
                            setUnitFiles((current) => ({
                              ...current,
                              [unit.unit]: event.target.files?.[0] || null,
                            }))
                          }
                        />
                      </div>
                      <button
                        className="btn-primary w-full"
                        disabled={!selectedFile || busy === uploadKey}
                        type="submit"
                      >
                        {busy === uploadKey ? "Uploading and indexing…" : "Upload and Index"}
                      </button>
                    </form>
                    <div className="border-t border-slate-100 pt-3">
                      <h4 className="mb-2 text-sm font-medium">Unit {unit.unit} documents</h4>
                      {documentList(unitDocs)}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>

          {unassignedDocs.length > 0 && (
            <section className="card">
              <h2 className="font-semibold">Unassigned legacy documents</h2>
              <p className="mt-1 text-sm text-slate-500">
                These documents are excluded from unit-specific retrieval until you assign them.
              </p>
              <ul className="mt-4 divide-y divide-slate-100">
                {unassignedDocs.map((doc) => (
                  <li key={doc.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                    <div>
                      <p className="text-sm font-medium">{doc.filename}</p>
                      <p className="text-xs text-slate-500">{doc.document_type || doc.type}</p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        className="input w-auto min-w-32"
                        aria-label={`Assign ${doc.filename} to a unit`}
                        value={assignments[doc.id] || ""}
                        onChange={(event) =>
                          setAssignments((current) => ({ ...current, [doc.id]: event.target.value }))
                        }
                      >
                        <option value="">Select unit</option>
                        {units.map((unit) => (
                          <option key={unit.unit} value={unit.unit}>Unit {unit.unit}</option>
                        ))}
                      </select>
                      <button
                        className="btn-ghost"
                        disabled={!assignments[doc.id] || assigning === doc.id}
                        onClick={() => void assignDocument(doc.id)}
                        type="button"
                      >
                        {assigning === doc.id ? "Assigning…" : "Assign unit"}
                      </button>
                      <button
                        className="text-xs text-red-600 hover:underline disabled:opacity-50"
                        disabled={deleting === doc.id}
                        onClick={() => void removeDocument(doc.id)}
                        type="button"
                      >
                        Delete
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="grid gap-5 lg:grid-cols-2">
            <form onSubmit={(event) => void upload(event)} className="card space-y-3">
              <div>
                <h2 className="font-semibold">Previous question papers</h2>
                <p className="mt-1 text-sm text-slate-500">
                  These remain available for previous-paper analysis and are not used as course notes.
                </p>
              </div>
              <div>
                <label className="label" htmlFor="paper-unit">Paper unit (optional)</label>
                <select
                  id="paper-unit"
                  className="input"
                  value={paperUnit}
                  onChange={(event) => setPaperUnit(event.target.value)}
                >
                  <option value="">Whole course / multiple units</option>
                  {units.map((unit) => <option key={unit.unit} value={unit.unit}>Unit {unit.unit}</option>)}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="paper-file">PDF, DOCX or TXT file</label>
                <input
                  key={paperInputKey}
                  id="paper-file"
                  className="input"
                  type="file"
                  accept=".pdf,.docx,.txt"
                  required
                  onChange={(event) => setPaperFile(event.target.files?.[0] || null)}
                />
              </div>
              <button
                className="btn-primary w-full"
                disabled={!paperFile || busy === "previous_paper"}
                type="submit"
              >
                {busy === "previous_paper" ? "Uploading and indexing…" : "Upload and Index Previous Paper"}
              </button>
            </form>
            <div className="card">
              <h2 className="mb-3 font-semibold">Uploaded previous papers</h2>
              {documentList(previousPapers)}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
