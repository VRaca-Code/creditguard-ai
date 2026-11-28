import React, { useEffect, useState } from "react";
import { api, CommentKind, Me, Report } from "../api";
import { ACTION_WORDS, ErrorNote, StatusPill, ValidationBadge, stateWords, when } from "../components/bits";
import { ReportSheet, TickLegend } from "../components/ReportSheet";
import { useConfig, useMe } from "../config";
import { Trace } from "../components/Trace";
import { annotate, checkWords } from "../lineChecks";

export function ReportPage({ id, go }: { id: string; go: (h: string) => void }) {
  const [r, setR] = useState<Report | null>(null);
  const [versions, setVersions] = useState<Report[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<"findings" | "trace" | "sources">("findings");
  const config = useConfig();
  const me = useMe();

  const load = async () => {
    try {
      const rep = await api.report(id);
      setR(rep);
      setVersions(await api.run(rep.run_id));
    } catch (e: any) {
      setError(e.message);
    }
  };
  useEffect(() => {
    setR(null);
    load();
  }, [id]);

  if (error && !r) return <ErrorNote error={error} />;
  if (!r) return <p className="loading">Loading report…</p>;

  const raw = r.validation.raw;
  const findings = (raw?.findings ?? []).filter((f) => f.status !== "SKIP-NA");
  const problems = findings.filter((f) => f.status !== "PASS");
  const { unplaced } = annotate(r);
  const title = r.text.split("\n")[0].replace(/\s*\[demo data\]$/, "");

  return (
    <section>
      <p className="crumb"><a href="#/reports">Reports</a></p>
      <header className="report-head">
        <div>
          <h1>{title}</h1>
          <p className="sub">
            Version {r.version} of run {r.run_id}, {when(r.created)}
            {r.text.includes("[demo data]") && ". Synthetic demo data"}
          </p>
        </div>
        <span className="head-badges">
          <span className={`state state-${r.state}`}>{stateWords(r.state)}</span>
          <ValidationBadge mode={r.validation.mode} available={r.validation.available}
            hasResult={!!r.validation.raw} bound={r.verification_valid} />
          <button className="button small" onClick={() => api.download(`/api/v1/reports/${r.report_id}/export.pdf`, `${r.report_id}-v${r.version}.pdf`).catch((e) => setError(e.message))}>Export PDF</button>
          <button className="button small" onClick={() => api.download(`/api/v1/reports/${r.report_id}/export.json`, `${r.report_id}-v${r.version}.json`).catch((e) => setError(e.message))}>Export JSON</button>
          <a className="button small" href={`#/evidence?r=${r.report_id}`}>Execution evidence</a>
          <a className="button small" href={`#/validation?r=${r.report_id}`}>Independent validation</a>
        </span>
      </header>

      {versions.length > 1 && <VersionPath versions={versions} current={r.report_id} />}

      <div className="report-grid">
        <div>
          {r.state === "DRAFT" && (
            <p className="banner warn" role="status">
              This is an edited draft. It has not been validated and cannot be released until it is.
              {r.parent_id && <> It replaces <a href={`#/reports/${r.parent_id}`}>the previous version</a>, which is kept unchanged.</>}
            </p>
          )}
          <ReportSheet report={r} />
          {r.validation.mode !== "not_performed" && <TickLegend />}
          {unplaced.length > 0 && (
            <div className="unplaced">
              <p className="label">Checks on figures not printed in the report</p>
              <ul>
                {unplaced.map((f) => (
                  <li key={f.finding_id} className={`lf lf-${f.status}`}>
                    <span className="lf-status">{f.status}</span> {checkWords(f.check)}{" "}
                    <span className="sub">{subjectWords(r, f.subject)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {r.validation.mode === "not_performed" ? (
          <StandalonePanel report={r} onChange={setR} needsToken={!!config?.reviewer_auth_required && config?.auth_mode === "legacy"}
            identity={config?.auth_mode && config.auth_mode !== "legacy" ? me : undefined} />
        ) : <ReviewPanel report={r} onChange={setR} needsToken={!!config?.reviewer_auth_required && config?.auth_mode === "legacy"}
          identity={config?.auth_mode && config.auth_mode !== "legacy" ? me : undefined} />}
      </div>

      <Commentary report={r} onChange={setR} needsToken={!!config?.reviewer_auth_required && config?.auth_mode === "legacy"}
        identity={config?.auth_mode && config.auth_mode !== "legacy" ? me : undefined} />

      <nav className="tabs" aria-label="Report details">
        <button aria-pressed={tab === "findings"} onClick={() => setTab("findings")}>
          Findings <span className="count">{r.validation.mode === "not_performed" ? "validation not performed" : problems.length ? `${problems.length} to look at` : "all passed"}</span>
        </button>
        <button aria-pressed={tab === "trace"} onClick={() => setTab("trace")}>
          Agent trace <span className="count">{r.events.length} events</span>
        </button>
        <button aria-pressed={tab === "sources"} onClick={() => setTab("sources")}>
          Sources <span className="count">{r.package.documents.length} documents</span>
        </button>
      </nav>
      {tab === "findings" && (r.validation.mode === "not_performed"
        ? <p className="empty-inline">There are no validator findings: independent validation has not been performed for this report. Its execution evidence is <a href={`#/evidence?r=${r.report_id}`}>available for export</a>.</p>
        : <FindingsTable report={r} />)}
      {tab === "trace" && <Trace events={r.events} />}
      {tab === "sources" && <Sources report={r} />}
    </section>
  );
}

function VersionPath({ versions, current }: { versions: Report[]; current: string }) {
  return (
    <ol className="version-path" aria-label="Versions in this run">
      {versions.map((v, i) => (
        <li key={v.report_id} className={v.report_id === current ? "current" : ""}>
          <a href={`#/reports/${v.report_id}`}>
            Version {v.version} <StatusPill status={v.decision.internal_status} />
          </a>
          {i < versions.length - 1 && (
            <span className="why">
              {v.decision.action === "remediate" ? "agents retried" : "validated again"}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}

// Reviewer commentary is stored apart from the validated report and is never validated (Phase 2.1).
function Commentary({ report, onChange, needsToken, identity }: { report: Report; onChange: (r: Report) => void; needsToken: boolean; identity?: Me | null }) {
  const [text, setText] = useState("");
  const [author, setAuthor] = useState("");
  const [token, setTok] = useState("");
  const [kind, setKind] = useState<CommentKind>("comment");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const add = async () => {
    setBusy(true);
    setError(null);
    try {
      onChange(await api.comment(report.report_id, author, text, token || undefined, kind));
      setText("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="commentary" aria-label="Reviewer commentary">
      <h2>Reviewer notes <span className="mode mode-none">not validated</span></h2>
      <p className="hint">The report above is generated from the structured, evidence-backed analysis and cannot be edited.
        Comments, corrections and requests for additional information are kept separately, never change the report, and are
        not checked by any validator. To correct financial content, run the assessment again on corrected documents.</p>
      {report.commentary.length === 0 && <p className="empty-inline">No comments yet.</p>}
      <ul className="comments">
        {report.commentary.map((c, i) => (
          <li key={i}><p><span className="kind">{KIND_WORDS[c.kind ?? "comment"]}</span>{c.text}</p><span className="sub">{c.author}{c.authenticated ? "" : " (not authenticated)"}, {when(c.at)}</span></li>
        ))}
      </ul>
      <div className="note-field">
        <label htmlFor="comment-kind" className="label">Type</label>
        <select id="comment-kind" className="kind-select" value={kind} onChange={(e) => setKind(e.target.value as CommentKind)}>
          <option value="comment">Comment</option>
          <option value="correction">Correction to the analysis</option>
          <option value="information_request">Request for additional information</option>
        </select>
      </div>
      <label htmlFor="comment" className="label">Add a comment</label>
      <textarea id="comment" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="actions small">
        {identity !== undefined ? (
          <span className="sub">Commenting as {identity?.name ?? "unknown"}</span>
        ) : needsToken ? (
          <input aria-label="Reviewer token" type="password" placeholder="Reviewer token" value={token} onChange={(e) => setTok(e.target.value)} />
        ) : (
          <input aria-label="Your name" placeholder="Your name" value={author} onChange={(e) => setAuthor(e.target.value)} />
        )}
        <button className="button" disabled={busy || !text.trim() || (identity !== undefined ? !identity?.permissions.includes("report.commentary") : needsToken ? !token : !author.trim())} onClick={add}>{kind === "information_request" ? "Request information" : kind === "correction" ? "Record correction" : "Add comment"}</button>
      </div>
      <ErrorNote error={error} />
    </section>
  );
}

function ReviewPanel({ report, onChange, needsToken, identity }: { report: Report; onChange: (r: Report) => void; needsToken: boolean; identity?: Me | null }) {
  const d = report.decision;
  const [ack, setAck] = useState<string[]>([]);
  const [reviewer, setReviewer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const findings = report.validation.raw?.findings ?? [];
  const warnings = findings.filter((f) => d.warnings_to_acknowledge.includes(f.finding_id));
  const canRelease = (d.internal_status === "PASS" || d.internal_status === "WARNING") &&
    d.action === "continue_to_review" && report.verification_valid && !report.superseded_by && !report.released;

  const release = async () => {
    setBusy(true);
    setError(null);
    try {
      onChange(await api.release(report.report_id, reviewer, ack, needsToken ? reviewer : undefined));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="review" aria-label="Review">
      <h2>Review</h2>
      <p className="status-line">
        <StatusPill status={d.internal_status} />
        <span className="sub">UAAS status {d.uaas_status ?? "none"}</span>
      </p>
      <p>{report.superseded_by ? "A later version replaced this one." : ACTION_WORDS[d.action]}</p>
      {d.escalate_to && !report.superseded_by && <p className="sub">Escalated to {d.escalate_to}.</p>}
      {d.reasons.length > 0 && (
        <ul className="reasons">
          {d.reasons.map((x) => <li key={x}>{x.replace(/_/g, " ")}</li>)}
        </ul>
      )}
      {report.validation.error && <p className="sub">Validator: {report.validation.error}</p>}

      {report.released ? (
        <div className="released">
          <p><strong>Released</strong> by {report.review?.reviewer} on {report.review ? when(report.review.at) : ""}.</p>
          <p className="sub">This is a policy observation for the underwriter, not a lending decision.</p>
        </div>
      ) : (
        !report.superseded_by && (
          <div className="release-form">
            {warnings.length > 0 && (
              <fieldset>
                <legend>Acknowledge each warning</legend>
                {warnings.map((w) => (
                  <label key={w.finding_id} className="inline-check">
                    <input type="checkbox" checked={ack.includes(w.finding_id)}
                      onChange={(e) => setAck(e.target.checked ? [...ack, w.finding_id] : ack.filter((x) => x !== w.finding_id))} />
                    {checkWords(w.check)}
                  </label>
                ))}
              </fieldset>
            )}
            {identity !== undefined ? (
              <p className="sub">Reviewing as <strong>{identity?.name ?? "unknown"}</strong> ({identity?.roles.join(", ").replace(/_/g, " ")}).
                {report.prepared_by && identity?.sub === report.prepared_by && " You prepared this assessment, so you cannot approve it."}
                {identity && !identity.permissions.includes("report.release") && " Your role cannot approve a release."}</p>
            ) : (
              <>
                <label htmlFor="reviewer" className="label">{needsToken ? "Reviewer token" : "Reviewer"}</label>
                <input id="reviewer" type={needsToken ? "password" : "text"} value={reviewer} onChange={(e) => setReviewer(e.target.value)}
                  placeholder={needsToken ? "Your reviewer token" : "Your name"} disabled={!canRelease} />
              </>
            )}
            <button className="button primary wide" onClick={release}
              disabled={!canRelease || busy || ack.length < warnings.length || (identity !== undefined
                ? !identity?.permissions.includes("report.release") || identity?.sub === report.prepared_by
                : !reviewer.trim())}>
              {busy ? "Releasing…" : "Approve and release"}
            </button>
            {!canRelease && <p className="hint">Release opens once the report passes validation and has not changed since.</p>}
            <ErrorNote error={error} />
          </div>
        )
      )}

      <h3>Not checked yet</h3>
      <p className="hint">The validator could not perform these checks. They are gaps, not passes. A required check that was not performed holds the report.</p>
      <ul className="gaps">
        {d.gaps.map((g) => (
          <li key={g}>
            {g.split(":")[0].replace(/_/g, " ")}
            {(d.mandatory_gaps ?? []).includes(g) ? <strong> (required: report held)</strong> : <span className="sub"> (optional)</span>}
            <span className="sub">{g.split(":").slice(1).join(":")}</span>
          </li>
        ))}
        {d.gaps.length === 0 && <li>None reported.</li>}
      </ul>
      {raw(report) && (
        <p className="sub fine">
          {raw(report)!.validator?.name} {raw(report)!.validator?.version}, result bound to hash{" "}
          <code>{(raw(report)!.payload_sha256 ?? "").slice(0, 12)}</code>
        </p>
      )}
    </aside>
  );
}
const raw = (r: Report) => r.validation.raw;
const KIND_WORDS: Record<CommentKind, string> = { comment: "Comment", correction: "Correction", information_request: "Information requested" };

// Standalone review: independent validation was not performed. Approval here is human-reviewed decision support,
// never a release and never a verified designation. The verified release path is a different panel and gate.
function StandalonePanel({ report, onChange, needsToken, identity }: { report: Report; onChange: (r: Report) => void; needsToken: boolean; identity?: Me | null }) {
  const [ack, setAck] = useState(false);
  const [note, setNote] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sr = report.standalone_review;
  const open = report.state === "STANDALONE_REVIEW" && !report.superseded_by;
  const own = !!identity && !!report.prepared_by && identity.sub === report.prepared_by;
  const allowed = identity === undefined ? !!reviewer.trim() : !!identity?.permissions.includes("report.standalone_approve") && !own;
  const approve = async () => {
    setBusy(true);
    setError(null);
    try {
      onChange(await api.approveStandalone(report.report_id, reviewer, note, needsToken ? reviewer : undefined));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <aside className="review" aria-label="Human review">
      <h2>Human review</h2>
      <p className="status-line"><StatusPill status="NOT_PERFORMED" /></p>
      <p><strong>Independent validation: Not performed.</strong> CreditGuard's own controls ran (source grounding, tool guard,
        deterministic calculations, trusted policy), but no independent validator has evaluated this report.</p>
      {sr ? (
        <div className="standalone-approved">
          <p><strong>Approved as decision support</strong> by {sr.reviewer} on {when(sr.at)}.</p>
          <p className="sub">Human-reviewed, not independently validated. Not a lending decision.</p>
          {sr.note && <p className="sub">Note: {sr.note}</p>}
        </div>
      ) : open ? (
        <div className="release-form">
          <label className="np-ack">
            <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
            <span>I understand this report has not been independently validated. I am approving it only as human-reviewed decision support.</span>
          </label>
          <label htmlFor="approval-note" className="label">Review note (optional)</label>
          <textarea id="approval-note" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          {identity !== undefined ? (
            <p className="sub">Reviewing as <strong>{identity?.name ?? "unknown"}</strong> ({identity?.roles.join(", ").replace(/_/g, " ")}).
              {own && " You prepared this assessment, so you cannot approve it."}
              {identity && !identity.permissions.includes("report.standalone_approve") && " Your role cannot approve assessments."}</p>
          ) : (
            <>
              <label htmlFor="reviewer" className="label">{needsToken ? "Reviewer token" : "Reviewer"}</label>
              <input id="reviewer" type={needsToken ? "password" : "text"} value={reviewer} onChange={(e) => setReviewer(e.target.value)}
                placeholder={needsToken ? "Your reviewer token" : "Your name"} />
            </>
          )}
          <button className="button primary wide" onClick={approve} disabled={!ack || busy || !allowed}>
            {busy ? "Approving…" : "Approve as decision support (not validated)"}
          </button>
          <p className="hint">This does not release the report as independently validated. That requires UAAS.</p>
          <ErrorNote error={error} />
        </div>
      ) : <p className="sub">This version is no longer open for review.</p>}
    </aside>
  );
}

// "current assets FY2025" instead of {"claim_id":"c6"}
function subjectWords(r: Report, subject: Record<string, unknown>): string {
  const claim = r.package.claims.find((c) => c.claim_id === subject.claim_id);
  if (claim) return `${claim.field.replace(/_/g, " ")} ${claim.period}`;
  const calc = r.package.calculations.find((k) => k.calc_id === subject.calc_id);
  if (calc) return calc.metric.replace(/_/g, " ");
  if (subject.line) return `${subject.line} line`;
  if (subject.event) return `trace event ${subject.event}`;
  return "";
}

function FindingsTable({ report }: { report: Report }) {
  const [all, setAll] = useState(false);
  const findings = (report.validation.raw?.findings ?? []).filter((f) => f.status !== "SKIP-NA");
  const shown = all ? findings : findings.filter((f) => f.status !== "PASS");
  const fromWord = report.validation.mode === "mock" ? "mock" : "UAAS";
  return (
    <div>
      <label className="inline-check">
        <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Show passed checks too
      </label>
      {shown.length === 0 ? (
        <p className="empty-inline">Every check the validator ran passed. See "Not checked yet" for what it could not check.</p>
      ) : (
        <table className="findings">
          <thead>
            <tr><th>Result</th><th>Check</th><th>Found</th><th>Expected</th><th>What to do</th></tr>
          </thead>
          <tbody>
            {shown.map((f) => (
              <tr key={f.finding_id}>
                <td><span className={`lf-status st-${f.status}`}>{f.status}</span><span className="sub">from {fromWord}</span></td>
                <td>{checkWords(f.check)}<span className="sub">{subjectWords(report, f.subject)}, {f.family}</span></td>
                <td>{f.observed == null ? "" : String(f.observed)}</td>
                <td>{f.expected == null ? "" : String(f.expected)}</td>
                <td>{f.remediation ?? ""}{f.status !== "PASS" && !f.remediable && <span className="sub">Not fixable by the agents</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Sources({ report }: { report: Report }) {
  return (
    <div className="sources">
      {report.package.documents.map((d) => (
        <details key={d.document_id}>
          <summary>
            <strong>{d.document_id}</strong>
            <span className="sub">{d.period ?? "no period"}, amounts in {d.unit_header}, {d.pages.length} pages</span>
          </summary>
          {d.pages.map((p) => (
            <div key={p.page} className="page">
              <span className="page-n">p.{p.page}</span>
              <pre>{p.text.trim()}</pre>
            </div>
          ))}
        </details>
      ))}
    </div>
  );
}
