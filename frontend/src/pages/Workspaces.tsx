// Overview, credit cases, human review queue, evaluations, audit trail and settings. Every number on these
// screens comes from the API; nothing here is a placeholder.
import React, { useEffect, useMemo, useState } from "react";
import { api, AuditEvent, AppConfig, Dashboard, InternalStatus, Me, ReportSummary, ValidatorStatus } from "../api";
import { StatusPill, stateWords } from "../components/bits";
import { HBarChart, Stat } from "../components/charts";

function when(t: number) { return new Date(t * 1000).toLocaleString(); }
function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [v, setV] = useState<T | null>(null);
  const [e, setE] = useState<string | null>(null);
  useEffect(() => { setV(null); fn().then(setV).catch((x) => setE(x.message)); }, deps);
  return [v, e] as const;
}

export function Overview({ config }: { config: AppConfig | null }) {
  const [d, err] = useLoad<Dashboard>(api.dashboard);
  if (err) return <p className="error">{err}</p>;
  if (!d) return <p className="loading">Loading</p>;
  const pct = (x: number | null) => (x === null ? "none yet" : `${(x * 100).toFixed(1)}%`);
  return (
    <section>
      <div className="page-head"><h1>Overview</h1></div>
      <div className="stats">
        <Stat label="Credit cases" value={d.cases} />
        <Stat label="Report versions" value={d.reports} />
        <Stat label="Awaiting human review" value={(d.awaiting_review ?? 0) + (d.standalone_review ?? 0)} tone={(d.awaiting_review ?? 0) + (d.standalone_review ?? 0) ? "warn" : undefined} />
        <Stat label="Human-reviewed, not validated" value={d.standalone_approved ?? 0} />
        <Stat label="Independently validated" value={d.independently_validated ?? 0} />
        {d.validator_mode !== "not_performed" && <>
          <Stat label="Released" value={d.released} tone="ok" />
          <Stat label="Failed validation" value={d.blocked_or_failed} tone={d.blocked_or_failed ? "bad" : undefined} />
          <Stat label="Held or inconclusive" value={d.held} />
          <Stat label={d.validator_mode === "mock" ? "Critical findings (mock)" : "Critical findings"} value={d.critical_findings} tone={d.critical_findings ? "bad" : undefined} />
          <Stat label={d.validator_mode === "mock" ? "Mandatory coverage (mock)" : "Mandatory validation coverage"} value={pct(d.validation_coverage)} />
        </>}
      </div>
      <div className="two-col">
        <div className="panel">
          <h2>Report states</h2>
          <HBarChart title="Report versions by state" bars={Object.entries(d.by_state).map(([k, v]) => ({
            label: k.replace(/_/g, " ").toLowerCase(), value: v,
            tone: k === "RELEASED" ? "ok" : k === "VALIDATION_FAILED" ? "bad" : k === "AWAITING_HUMAN_REVIEW" || k === "STANDALONE_REVIEW" ? "warn" : "plain" }))} />
        </div>
        {d.validator_mode === "not_performed" ? (
          <div className="panel">
            <h2>Independent validation</h2>
            <p><strong>Independent validation has not been performed.</strong></p>
            <p className="hint">CreditGuard runs standalone. Reports are human-reviewed decision support. UAAS validation is deferred and
              will use the <a href="#/evidence">execution evidence</a> once UAAS is connected. Model execution: {config?.execution_mode ?? d.llm_provider}.</p>
          </div>
        ) : <div className="panel">
          <h2>{d.validator_mode === "mock" ? "Mock check outcomes (not independent validation)" : "Validation outcomes"}</h2>
          <HBarChart title="Report versions by validation outcome" bars={Object.entries(d.by_status).map(([k, v]) => ({
            label: String(k).toLowerCase(), value: v,
            tone: k === "PASS" ? "ok" : k === "FAIL" ? "bad" : k === "WARNING" ? "warn" : "plain" }))} />
          <p className="hint">Validator: {d.validator_mode === "real" ? "UAAS" : "mock validation, not UAAS"}. Model execution: {config?.execution_mode ?? d.llm_provider}.
</p>
        </div>}
      </div>
      <h2>Recent activity</h2>
      <ReportTable rows={d.recent.map((x) => ({ ...x, internal_status: x.status }))} />
    </section>
  );
}

const modeWord = (m: string) => (m === "real" ? "UAAS" : m === "mock" ? "mock (development)" : "not performed");

function ReportTable({ rows }: { rows: { report_id: string; case_id: string; version: number; state: string; internal_status?: string; validator_mode: string; created: number }[] }) {
  if (rows.length === 0) return <div className="empty"><p>No assessments yet.</p><a className="button primary" href="#/underwriting">Run an assessment</a></div>;
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th>Case</th><th>Version</th><th>State</th><th>Status</th><th>Independent validation</th><th>Created</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.report_id}>
            <td><a href={`#/reports/${r.report_id}`}>{r.case_id}</a></td><td>{r.version}</td>
            <td>{stateWords(r.state)}</td><td>{r.internal_status ? <StatusPill status={r.internal_status as InternalStatus} /> : ""}</td>
            <td>{modeWord(r.validator_mode)}</td><td>{when(r.created)}</td>
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

export function Cases() {
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [rows, err] = useLoad<ReportSummary[]>(() => api.reportsFiltered(state ? `state=${state}&limit=500` : "limit=500"), [state]);
  const cases = useMemo(() => {
    const m = new Map<string, ReportSummary[]>();
    for (const r of rows ?? []) if (!q || r.case_id.toLowerCase().includes(q.toLowerCase()) || r.first_line.toLowerCase().includes(q.toLowerCase()))
      m.set(r.case_id, [...(m.get(r.case_id) ?? []), r]);
    return [...m.entries()];
  }, [rows, q]);
  if (err) return <p className="error">{err}</p>;
  return (
    <section>
      <div className="page-head"><h1>Credit cases</h1><a className="button primary" href="#/underwriting">New assessment</a></div>
      <div className="filters">
        <label><span className="label">Search</span><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Case id or company" /></label>
        <label><span className="label">State</span>
          <select value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">Any</option>
            {["STANDALONE_REVIEW", "STANDALONE_APPROVED", "AWAITING_HUMAN_REVIEW", "RELEASED", "VALIDATION_FAILED", "VALIDATION_INCONCLUSIVE", "VALIDATION_UNAVAILABLE", "SUPERSEDED"].map((s) =>
              <option key={s} value={s}>{s.replace(/_/g, " ").toLowerCase()}</option>)}
          </select></label>
      </div>
      {!rows ? <p className="loading">Loading</p> : cases.length === 0 ? <p className="hint">No cases match.</p> : cases.map(([cid, vs]) => (
        <article key={cid} className="case-card">
          <h2>{cid}</h2>
          <p className="sub">{vs[0].first_line}</p>
          <ol className="versions">{vs.slice().sort((a, b) => a.version - b.version).map((v) => (
            <li key={v.report_id}><a href={`#/reports/${v.report_id}`}>Version {v.version}</a> {v.state.replace(/_/g, " ").toLowerCase()}, {v.internal_status}
              {v.validator_mode === "mock" && <span className="sub"> (mock validation)</span>}
              {v.validator_mode === "not_performed" && <span className="sub"> (not independently validated)</span>}</li>))}
          </ol>
        </article>
      ))}
    </section>
  );
}

export function ReviewQueue() {
  const [verified, err] = useLoad<ReportSummary[]>(() => api.reportsFiltered("state=AWAITING_HUMAN_REVIEW&limit=200"));
  const [standalone, err2] = useLoad<ReportSummary[]>(() => api.reportsFiltered("state=STANDALONE_REVIEW&limit=200"));
  const rows = verified && standalone ? [...standalone, ...verified] : null;
  if (err || err2) return <p className="error">{err || err2}</p>;
  return (
    <section>
      <div className="page-head"><h1>Human review</h1></div>
      <p className="lede">Assessments waiting for an authorised reviewer. Without independent validation, a reviewer can add comments,
        record corrections, request additional information, and approve the report as human-reviewed decision support that is not
        independently validated. The person who prepared an assessment cannot approve it.</p>
      {!rows ? <p className="loading">Loading</p> : rows.length === 0 ? <p className="hint">Nothing is waiting for review.</p> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>Case</th><th>Version</th><th>Report</th><th>Conclusion</th><th>Independent validation</th><th /></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.report_id}><td>{r.case_id}</td><td>{r.version}</td><td>{r.first_line.replace(/\s*\[demo data\]$/, "")}</td>
              <td>{r.conclusion ?? "none"}{r.internal_status === "WARNING" && <span className="sub">warnings to acknowledge</span>}</td><td>{modeWord(r.validator_mode)}</td>
              <td><a className="button" href={`#/reports/${r.report_id}`}>Review</a></td></tr>))}
          </tbody></table></div>)}
    </section>
  );
}

export function Evaluations() {
  const [d, err] = useLoad(api.evaluations);
  if (err) return <p className="error">{err}</p>;
  if (!d) return <p className="loading">Loading</p>;
  return (
    <section>
      <div className="page-head"><h1>Evaluations</h1></div>
      <p className="lede">Labelled cases with a known correct answer: each injects one defect (or none, as a control) into a real assessment and
        records whether the validator caught it. Mock and real UAAS results are measured and shown separately.</p>
      <EvalBlock title="Real UAAS" r={d.results.real} empty="No evaluation has been run against real UAAS yet. Run scripts/run_evaluation.py --real with UAAS access." />
      <EvalBlock title="Mock validation (not UAAS)" r={d.results.mock} empty="No mock evaluation has been run." />
    </section>
  );
}

function EvalBlock({ title, r, empty }: { title: string; r: any; empty: string }) {
  if (!r) return <div className="panel"><h2>{title}</h2><p className="hint">{empty}</p></div>;
  const o = r.overall;
  const p = (x: number | null) => (x === null || x === undefined ? "n/a" : `${(x * 100).toFixed(1)}%`);
  return (
    <div className="panel">
      <h2>{title}</h2>
      <p className="sub">{r.validator.name} {r.validator.version}, {r.cases?.length ?? o.cases} cases, generated {r.generated_at ?? ""}</p>
      <div className="stats">
        <Stat label="Precision" value={p(o.precision)} /><Stat label="Recall" value={p(o.recall)} /><Stat label="F1" value={p(o.f1)} />
        <Stat label="False negatives" value={o.false_negatives} tone={o.false_negatives ? "bad" : "ok"} />
        <Stat label="False positives" value={o.false_positives} tone={o.false_positives ? "bad" : "ok"} />
      </div>
      <div className="table-wrap"><table className="data">
        <thead><tr><th>Category</th><th>Cases</th><th>Detected</th><th>Missed</th><th>False alarms</th><th>Recall</th></tr></thead>
        <tbody>{Object.entries(r.by_category as Record<string, any>).map(([k, c]) => (
          <tr key={k}><td>{k.replace(/_/g, " ")}</td><td>{c.cases}</td><td>{c.true_positives}</td><td>{c.false_negatives}</td><td>{c.false_positives}</td><td>{p(c.recall)}</td></tr>))}
        </tbody></table></div>
      {r.missed?.length > 0 && <p className="hint">Missed: {r.missed.join(", ")}. Each miss is a measured capability gap, not hidden.</p>}
    </div>
  );
}

export function Audit() {
  const [type, setType] = useState("");
  const [caseId, setCaseId] = useState("");
  const [offset, setOffset] = useState(0);
  const q = `limit=100&offset=${offset}${type ? `&type=${encodeURIComponent(type)}` : ""}${caseId ? `&case_id=${encodeURIComponent(caseId)}` : ""}`;
  const [d, err] = useLoad<{ total: number; events: AuditEvent[] }>(() => api.audit(q), [q]);
  return (
    <section>
      <div className="page-head"><h1>Audit trail</h1></div>
      <div className="filters">
        <label><span className="label">Event type</span>
          <select value={type} onChange={(e) => { setType(e.target.value); setOffset(0); }}>
            <option value="">All</option>
            {["report.", "validation.", "enforcement.", "tool.", "remediation.", "review."].map((t) => <option key={t} value={t}>{t.replace(".", "")}</option>)}
          </select></label>
        <label><span className="label">Case</span><input value={caseId} onChange={(e) => { setCaseId(e.target.value); setOffset(0); }} placeholder="CASE-..." /></label>
      </div>
      {err ? <p className="error">{err}</p> : !d ? <p className="loading">Loading</p> : (
        <>
          <p className="sub">{d.total} events</p>
          <div className="table-wrap"><table className="data">
            <thead><tr><th>Time</th><th>Event</th><th>Actor</th><th>Report</th><th>Detail</th></tr></thead>
            <tbody>{d.events.map((e, i) => (
              <tr key={i}><td className="nowrap">{when(e.at)}</td><td>{e.type}</td><td>{e.actor}</td>
                <td><a href={`#/reports/${e.report_id}`} className="mono">{e.report_id}</a> v{e.version}</td><td>{e.detail}</td></tr>))}
            </tbody></table></div>
          <div className="pager">
            <button className="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 100))}>Previous</button>
            <button className="button" disabled={offset + 100 >= d.total} onClick={() => setOffset(offset + 100)}>Next</button>
          </div>
        </>
      )}
    </section>
  );
}

export function Settings({ config, me }: { config: AppConfig | null; me: Me | null }) {
  const [v] = useLoad<ValidatorStatus>(api.validatorStatus);
  const [pols] = useLoad<any[]>(api.policies);
  return (
    <section>
      <div className="page-head"><h1>Settings</h1></div>
      <p className="lede">Configuration is set by environment variables on the server. Secret values are never sent to this screen.</p>
      <div className="two-col">
        <div className="panel"><h2>Signed in</h2>
          {me ? <dl className="kv-list"><dt>Name</dt><dd>{me.name}</dd><dt>Organisation</dt><dd>{me.org}</dd><dt>Roles</dt><dd>{me.roles.join(", ")}</dd>
            <dt>Authentication</dt><dd>{me.method}</dd><dt>Permissions</dt><dd className="small">{me.permissions.join(", ")}</dd></dl> : <p className="hint">Legacy token mode.</p>}
        </div>
        <div className="panel"><h2>Independent validator</h2>
          {v && <dl className="kv-list"><dt>Mode</dt><dd>{v.label}</dd><dt>Endpoint host</dt><dd>{v.endpoint_host ?? "none"}</dd>
            <dt>Credentials</dt><dd>{v.credentials_configured ? "configured" : "not configured"}</dd>
            <dt>Supported versions</dt><dd>{v.supported_versions.join(", ") || "none configured"}</dd><dt>Connectivity</dt><dd>{v.connectivity}</dd></dl>}
          <p className="hint"><a href="#/evaluations">Internal regression evaluation</a> (development checks; mock results are not independent validation).</p>
        </div>
        <div className="panel"><h2>Model and orchestration</h2>
          {config && <dl className="kv-list"><dt>Execution mode</dt><dd>{config.execution_mode}</dd><dt>Provider</dt><dd>{config.llm_provider}</dd>
            <dt>Model</dt><dd>{config.llm_model}</dd><dt>Orchestrator</dt><dd>{config.orchestrator === "langgraph" ? "LangGraph" : "built-in graph (LangGraph not installed)"}</dd>
            <dt>Checkpoints</dt><dd>{config.checkpointer}</dd><dt>Environment</dt><dd>{config.app_env}</dd><dt>Identity</dt><dd>{config.auth_mode}</dd></dl>}
        </div>
        <div className="panel"><h2>Trusted credit policies</h2>
          {pols ? <ul>{pols.map((p) => <li key={p.policy_id + p.version}>{p.name} ({p.policy_id} v{p.version}): {p.status}<span className="sub mono">sha256 {p.document_sha256?.slice(0, 16)}</span></li>)}</ul> : null}
        </div>
      </div>
    </section>
  );
}
