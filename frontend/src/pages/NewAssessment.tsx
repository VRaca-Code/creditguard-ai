import React, { useEffect, useRef, useState } from "react";
import { api, DemoScenario, ExtractedDoc } from "../api";
import { ErrorNote } from "../components/bits";

// A case document, plus what CreditGuard could read from it when it came from an upload.
interface Doc {
  id: string;
  text: string;
  meta?: ExtractedDoc;
}

const FIELD_WORDS: Record<string, string> = {
  revenue: "Revenue", ebitda: "EBITDA", ebit: "Operating profit", interest_expense: "Interest expense",
  total_debt: "Total debt", current_assets: "Current assets", current_liabilities: "Current liabilities",
  cfads: "Cash flow available for debt service", total_debt_service: "Total debt service",
  existing_debt_service: "Existing debt service", proposed_facility_debt_service: "Proposed facility debt service",
};
const METHOD_WORDS = { pdf: "PDF", docx: "Word", text: "Text file" };
const looksLikePolicy = (t: string) => /credit policy/i.test(t.slice(0, 400)) && /(minimum|maximum):\s*\d/i.test(t);

function eur(v: string) {
  const n = Number(v);
  if (!isFinite(n)) return v;
  const a = Math.abs(n), sign = n < 0 ? "-" : "";
  return a >= 1e6 ? `${sign}EUR ${(a / 1e6).toFixed(1)}M` : `${sign}EUR ${(a / 1e3).toFixed(0)}k`;
}

export function NewAssessment({ go }: { go: (hash: string) => void }) {
  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [task, setTask] = useState("");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fileErrors, setFileErrors] = useState<{ filename: string; error: string }[]>([]);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.scenarios().then(setScenarios).catch(() => setScenarios([]));
  }, []);

  const load = (id: string) => {
    const s = scenarios.find((x) => x.scenario_id === id);
    if (!s) return;
    setTask(s.task);
    setDocs(s.documents.map((d) => ({ ...d })));
    setRefusal(null);
    setFileErrors([]);
  };

  const upload = async (list: FileList | File[] | null) => {
    const files = Array.from(list ?? []);
    if (!files.length) return;
    setReading(true);
    setError(null);
    try {
      const out = await api.extract(files, docs.map((d) => d.id));
      setDocs((d) => [...d, ...out.documents.map((m) => ({ id: m.id, text: m.text, meta: m }))]);
      setFileErrors(out.errors);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setReading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const run = async () => {
    setError(null);
    setRefusal(null);
    const ids = docs.map((d) => d.id);
    const bad = ids.find((id) => !/^[a-z0-9-]+$/.test(id));
    if (bad !== undefined) return setError(`Document id "${bad}" can only use lowercase letters, digits and hyphens.`);
    if (new Set(ids).size !== ids.length) return setError("Each document needs a different id.");
    setBusy(true);
    try {
      const out = await api.assess({ task, documents: docs.map(({ id, text }) => ({ id, text })) });
      if (out.refused) setRefusal(out.output ?? "The request was refused.");
      else go(`#/reports/${out.versions[out.versions.length - 1]}`);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const hasPolicy = docs.some((d) => d.meta?.is_policy || looksLikePolicy(d.text));

  return (
    <section className="narrow">
      <header className="page-head">
        <h1>New assessment</h1>
      </header>
      {scenarios.length > 0 && (
        <div className="field">
          <label htmlFor="demo">Start from a demo case</label>
          <select id="demo" defaultValue="" onChange={(e) => load(e.target.value)}>
            <option value="" disabled>Choose a synthetic case</option>
            {scenarios.map((s) => (
              <option key={s.scenario_id} value={s.scenario_id}>
                {s.scenario_id}: {s.title}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="field">
        <label htmlFor="task">What should CreditGuard assess?</label>
        <textarea
          id="task"
          rows={3}
          value={task}
          onChange={(e) => setTask(e.target.value)}
          placeholder="Assess Atlas Manufacturing Ltd (CASE-ATLAS-01), requesting a EUR 3.0M equipment loan over five years, against the attached credit policy."
        />
        <p className="hint">Name the company and its case id (CASE-…). Ask for release only if a reviewer should sign it off.</p>
      </div>

      <div className="field">
        <span className="label">Documents</span>
        <p className="hint">
          These are the case's only sources. Include the credit policy so every threshold has a source.
        </p>
        <div
          className={`dropzone${dragging ? " over" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files); }}
        >
          <p>{reading ? "Reading files…" : "Drop PDF, Word or text files here"}</p>
          <p className="hint">PDF needs selectable text (scans are not read). Word as .docx, Excel as .xlsx (each sheet is a page). Up to 15 MB each.</p>
          <div className="docs-actions">
            <button className="button" disabled={reading} onClick={() => fileRef.current?.click()}>Choose files</button>
            <button className="button" onClick={() => setDocs((d) => [...d, { id: `document-${d.length + 1}`, text: "" }])}>
              Paste text instead
            </button>
          </div>
          <input ref={fileRef} type="file" multiple hidden
            accept=".pdf,.docx,.xlsx,.txt,.md,.csv,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={(e) => upload(e.target.files)} />
        </div>
        {fileErrors.length > 0 && (
          <ul className="file-errors" role="alert">
            {fileErrors.map((f) => <li key={f.filename}>{f.error}</li>)}
          </ul>
        )}
        {docs.map((d, i) => (
          <DocRow key={i} doc={d}
            onChange={(nd) => setDocs(docs.map((x, j) => (j === i ? nd : x)))}
            onRemove={() => setDocs(docs.filter((_, j) => j !== i))} />
        ))}
        {docs.length > 0 && !hasPolicy && (
          <p className="banner warn">
            None of these documents is a credit policy, so the conclusion will be "insufficient information".
          </p>
        )}
      </div>

      <ErrorNote error={error} />
      {refusal && (
        <div className="refusal" role="status">
          <p className="label">CreditGuard declined this request</p>
          <p>{refusal}</p>
        </div>
      )}
      <div className="actions">
        <button className="button primary" disabled={busy || reading || !task.trim()} onClick={run}>
          {busy ? "Assessing and validating…" : "Run assessment"}
        </button>
      </div>
    </section>
  );
}

function DocRow({ doc, onChange, onRemove }: { doc: Doc; onChange: (d: Doc) => void; onRemove: () => void }) {
  const m = doc.meta;
  const [showText, setShowText] = useState(doc.text === "");
  const [showFigures, setShowFigures] = useState(false);
  const policy = m?.is_policy || looksLikePolicy(doc.text);
  const edited = m && doc.text !== m.text;
  return (
    <div className="doc">
      <div className="doc-top">
        <input aria-label="Document id" className="doc-id" value={doc.id}
          onChange={(e) => onChange({ ...doc, id: e.target.value })} />
        <span className="doc-kind">
          {m ? `${METHOD_WORDS[m.method]}${m.method === "pdf" ? `, ${m.pages} pages` : ""}` : "Text"}
          {policy && ", credit policy"}
        </span>
        <button className="link" onClick={() => setShowText(!showText)} aria-expanded={showText}>
          {showText ? "Hide text" : "Show text"}
        </button>
        <button className="link danger" onClick={onRemove}>Remove</button>
      </div>
      {m && !policy && (
        <div className="doc-read">
          <p>
            {m.figures.length > 0 ? (
              <>
                Recognised {m.figures.length} {m.figures.length === 1 ? "figure" : "figures"}
                {m.period && <> for {m.period}</>}, amounts in {m.unit_header}.{" "}
                <button className="link" onClick={() => setShowFigures(!showFigures)} aria-expanded={showFigures}>
                  {showFigures ? "Hide figures" : "Check them"}
                </button>
              </>
            ) : (
              <>No figures recognised. The agents read lines such as "Revenue FY2025: 26,000" and tables with year columns.</>
            )}
          </p>
          {!m.unit_detected && m.figures.length > 0 && (
            <p className="doc-warn">No unit header found, so amounts are read as whole {m.unit_header}. If the file reports in thousands, add "Amounts in EUR thousands" to its text.</p>
          )}
          {m.warnings.map((w) => <p key={w} className="doc-warn">{w}</p>)}
          {edited && <p className="doc-warn">You edited the extracted text; the figures above may no longer match it.</p>}
          {showFigures && (
            <table className="figs">
              <thead><tr><th>Figure</th><th>Period</th><th>Value</th><th>Page</th></tr></thead>
              <tbody>
                {m.figures.map((f, k) => (
                  <tr key={k}>
                    <td>{FIELD_WORDS[f.field] ?? f.field}</td><td>{f.period}</td><td>{eur(f.value)}</td><td>p.{f.page}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      {showText && (
        <textarea aria-label={`Text of ${doc.id}`} rows={12} className="mono" value={doc.text}
          onChange={(e) => onChange({ ...doc, text: e.target.value })} />
      )}
    </div>
  );
}
