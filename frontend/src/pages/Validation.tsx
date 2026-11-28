// Independent validation workspace. In standalone operation (the default) it states that independent validation has
// not been performed, shows the validator configuration and links the execution evidence UAAS will evaluate later.
// "Validated by UAAS" appears only for a real, available UAAS result bound to this version's payload. Mock results
// are shown only as internal development checks, collapsed, and never as independent validation.
import React, { useEffect, useState } from "react";
import { api, Finding, Report, ToolExecution, ValidatorStatus } from "../api";
import { NoReports, useSelectedReport } from "../components/ReportPicker";

const PERFORMED = new Set(["PASS", "WARN", "FAIL", "BLOCK", "INCONCLUSIVE"]);

export function itemOf(subject: Record<string, unknown> | null | undefined): string | null {
  if (!subject || typeof subject !== "object") return null;
  if ("tool_execution_id" in subject) return `exec:${subject.tool_execution_id}`;
  if ("claim_id" in subject) return `claim:${subject.claim_id}`;
  if ("calc_id" in subject) return `calc:${subject.calc_id}`;
  if ("risk_id" in subject) return `risk:${subject.risk_id}`;
  if ("metric" in subject) return `policy:mandatory:${subject.metric}`;
  if (subject.line === "Conclusion") return "policy:conclusion";
  return null;
}

export function coverage(r: Report) {
  const req = r.package.validation_manifest?.required ?? [];
  const findings = r.validation.raw?.findings ?? [];
  const covered = new Set(findings.filter((f) => PERFORMED.has(f.status)).map((f) => `${itemOf(f.subject as any)}|${f.category}`));
  const missing = req.filter((q) => !covered.has(`${q.item}|${q.category}`));
  return { required: req.length, missing };
}

export function validatorClaim(r: Report): { tone: "ok" | "warn" | "bad"; text: string } {
  const v = r.validation;
  const id = v.raw?.validator;
  if (v.mode === "real" && v.available && id?.mode === "real" && r.verification_valid)
    return { tone: "ok", text: `Validated by UAAS ${id.version}, validation ${v.raw?.validation_id}` };
  if (v.mode === "not_performed") return { tone: "warn", text: "Independent validation has not been performed." };
  if (v.mode === "mock") return { tone: "warn", text: "Mock validation, not UAAS. These findings are not independent validation." };
  return { tone: "bad", text: `Not validated by UAAS${v.error ? `: ${v.error}` : ""}` };
}

function num(x: unknown): number | null {
  if (typeof x !== "string" && typeof x !== "number") return null;
  const m = String(x).replace(/,/g, "").match(/-?\d+(\.\d+)?/);
  return m ? Number(m[0]) : null;
}

function statusClass(s: string) {
  return s === "PASS" ? "ok" : s === "WARN" ? "warn" : s === "FAIL" || s === "BLOCK" ? "bad" : "unclear";
}

export function FindingRow({ f }: { f: Finding }) {
  return (
    <tr>
      <td><span className={`tag tag-${statusClass(f.status)}`}>{f.status}</span></td>
      <td>{f.check.replace(/_/g, " ")}<span className="sub mono">{f.finding_id}</span></td>
      <td className="mono small">{Object.entries(f.subject ?? {}).map(([k, v]) => `${k} ${v}`).join(", ")}</td>
      <td>{f.observed == null ? "" : String(f.observed)}</td>
      <td>{f.expected == null ? "" : String(f.expected)}</td>
      <td>{f.severity}{f.remediable ? <span className="sub">remediable</span> : null}</td>
    </tr>
  );
}

function FindingsTable({ findings }: { findings: Finding[] }) {
  if (findings.length === 0) return <p className="hint">The validator reported no findings in this category.</p>;
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th>Status</th><th>Check</th><th>Subject</th><th>Observed</th><th>Expected</th><th>Severity</th></tr></thead>
        <tbody>{findings.map((f) => <FindingRow key={f.finding_id} f={f} />)}</tbody>
      </table>
    </div>
  );
}

function CalcComparison({ r, findings }: { r: Report; findings: Finding[] }) {
  return (
    <div className="compare-grid">
      {r.package.calculations.map((c) => {
        const fs = findings.filter((f) => (f.subject as any)?.calc_id === c.calc_id);
        const worst = fs.find((f) => f.status === "FAIL" || f.status === "BLOCK") ?? fs[0];
        const expected = worst?.expected != null ? num(worst.expected) : null;
        const agent = num(c.result);
        const diff = expected !== null && agent !== null ? Math.abs(agent - expected) : null;
        return (
          <article key={c.calc_id} className="compare">
            <div className="side side-agent">
              <span className="side-label">CreditGuard agent output</span>
              <strong>{c.metric.replace(/_/g, " ")}: {c.result}</strong>
              <ul className="inputs">
                {c.inputs.map((i) => <li key={i.name}><span>{i.name.replace(/_/g, " ")}</span> <span className="mono">{i.value}</span>{i.claim_id && <span className="sub mono">{i.claim_id}</span>}</li>)}
              </ul>
              <span className="sub mono">{c.calc_id}, tool execution {c.tool_execution_id ?? "none"}</span>
            </div>
            <div className="side side-validator">
              <span className="side-label">Validator result</span>
              {fs.length === 0 ? <p className="tag tag-unclear">No finding for this calculation</p> : (
                <>
                  <span className={`tag tag-${statusClass(worst!.status)}`}>{worst!.status}</span>
                  {expected !== null && <p>Expected {String(worst!.expected)}{diff !== null && diff > 0 ? `, difference ${diff.toFixed(2)}` : ""}</p>}
                  <ul className="checks">{fs.map((f) => <li key={f.finding_id}>{f.check.replace(/_/g, " ")}: {f.status}{f.observed != null && f.status !== "PASS" ? ` (${String(f.observed)})` : ""}</li>)}</ul>
                </>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}

function ClaimComparison({ r, findings }: { r: Report; findings: Finding[] }) {
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th>Claim</th><th>Agent output</th><th>Source cited</th><th>Validator</th></tr></thead>
        <tbody>
          {r.package.claims.map((c) => {
            const fs = findings.filter((f) => (f.subject as any)?.claim_id === c.claim_id);
            const bad = fs.find((f) => f.status !== "PASS");
            return (
              <tr key={c.claim_id}>
                <td>{c.field.replace(/_/g, " ")}<span className="sub mono">{c.claim_id}, {c.period}</span></td>
                <td className="mono">{c.value} {c.currency ?? ""}</td>
                <td>{c.citation ? <a href={`#/documents?r=${r.report_id}&claim=${c.claim_id}`}>{c.citation.document_id} p.{c.citation.page}</a> : "none"}
                  {c.citation?.excerpt && <span className="sub excerpt">“{c.citation.excerpt}”</span>}</td>
                <td>{fs.length === 0 ? <span className="tag tag-unclear">no finding</span> : bad
                  ? <><span className={`tag tag-${statusClass(bad.status)}`}>{bad.status}</span><span className="sub">{bad.check.replace(/_/g, " ")}: {String(bad.observed ?? "")}</span></>
                  : <span className="tag tag-ok">PASS</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ToolBehaviour({ r }: { r: Report }) {
  const [rows, setRows] = useState<ToolExecution[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { api.toolExecutions(r.report_id).then((x) => setRows(x.executions)).catch(() => setRows([])); }, [r.report_id]);
  if (!rows) return <p className="loading">Loading tool executions</p>;
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th>Execution</th><th>Agent</th><th>Tool</th><th>Status</th><th>Authorisation</th><th>Validator</th></tr></thead>
        <tbody>
          {rows.map((x) => (
            <React.Fragment key={x.execution_id}>
              <tr className="clickable" onClick={() => setOpen(open === x.execution_id ? null : x.execution_id)}>
                <td className="mono">{x.execution_id}</td>
                <td>{x.calling_agent.replace(/_/g, " ")}</td>
                <td>{x.tool_id} <span className="sub mono">v{x.tool_version ?? "?"}</span></td>
                <td><span className={`tag tag-${x.status === "succeeded" ? "ok" : x.status === "blocked" ? "bad" : "warn"}`}>{x.status}</span></td>
                <td>{x.authorisation.decision}{x.authorisation.decision === "denied" && <span className="sub">{x.authorisation.reason}</span>}</td>
                <td>{x.finding ? <span className={`tag tag-${statusClass(x.finding.status)}`}>{x.finding.status}</span> : <span className="tag tag-unclear">no finding</span>}</td>
              </tr>
              {open === x.execution_id && (
                <tr className="detail"><td colSpan={6}>
                  <div className="kv">
                    <div><span className="label">Inputs</span><pre>{JSON.stringify(x.inputs, null, 2)}</pre></div>
                    <div><span className="label">Result</span><pre>{JSON.stringify(x.outputs, null, 2)}</pre></div>
                    <div><span className="label">Dependencies</span><pre>{JSON.stringify(x.dependencies, null, 2)}</pre></div>
                    {x.finding?.observed && <div><span className="label">Validator observation</span><p>{x.finding.observed}</p></div>}
                  </div>
                </td></tr>
              )}
            </React.Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Remediation({ r }: { r: Report }) {
  const [versions, setVersions] = useState<Report[] | null>(null);
  useEffect(() => { api.run(r.run_id).then(setVersions).catch(() => setVersions([])); }, [r.run_id]);
  if (!versions) return <p className="loading">Loading versions</p>;
  return (
    <ol className="timeline">
      {versions.map((v) => {
        const fails = (v.validation.raw?.findings ?? []).filter((f) => f.status === "FAIL" || f.status === "BLOCK");
        return (
          <li key={v.report_id}>
            <strong>Version {v.version}</strong> <span className="tag">{v.state.replace(/_/g, " ").toLowerCase()}</span>
            <span className="sub">{v.decision.internal_status}, {v.decision.action.replace(/_/g, " ")}</span>
            {fails.length > 0 && <ul>{fails.map((f) => <li key={f.finding_id}>{f.check.replace(/_/g, " ")}: {String(f.observed ?? "")}</li>)}</ul>}
            {v.remediation?.corrections?.length ? (
              <ul className="corrections">{v.remediation.corrections.map((c, i) => (
                <li key={i}>{c.agent.replace(/_/g, " ")} {c.action.replace(/_/g, " ")} {c.target}: <span className="mono">{c.before}</span> to <span className="mono">{c.after}</span> (finding {c.finding_id})</li>
              ))}</ul>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

const TABS = ["Source accuracy", "Financial calculations", "Agent tool behaviour", "All findings", "Coverage", "Remediation history", "Raw response"] as const;

export function ValidationPage() {
  const { list, report: r, error, picker } = useSelectedReport();
  const [status, setStatus] = useState<ValidatorStatus | null>(null);
  useEffect(() => { api.validatorStatus().then(setStatus).catch(() => setStatus(null)); }, []);
  const performed = !!r && r.validation.mode === "real" && r.validation.available && r.validation.raw?.validator?.mode === "real" && r.verification_valid;
  return (
    <section>
      <div className="page-head"><h1>Independent validation</h1>{picker}</div>
      {!performed && (
        <div className="np-statement" role="status">
          <h2>Independent validation has not been performed.</h2>
          <p>CreditGuard runs as a standalone underwriting application. Its reports are decision support for human review and
            carry no independently validated designation. Independent validation by UAAS is deferred by design: once UAAS is
            connected, it evaluates each report version from the execution evidence below.</p>
        </div>
      )}
      <h2>Validator configuration</h2>
      {status ? (
        <dl className="config-list">
          <dt>Validation mode</dt><dd>{status.mode === "not_performed" ? "Not performed" : status.mode === "mock" ? "Mock (development and regression only)" : "Real UAAS"}</dd>
          <dt>UAAS endpoint</dt><dd>{status.endpoint_host ?? "Not configured"}</dd>
          <dt>UAAS credentials</dt><dd>{status.credentials_configured ? "Configured" : "Not configured"}<span className="sub">Separate from the language model and application credentials. Never shown.</span></dd>
          <dt>Connectivity</dt><dd>{status.connectivity}</dd>
          <dt>Supported validator versions</dt><dd>{status.supported_versions.length ? status.supported_versions.join(", ") : "None configured"}</dd>
          <dt>Interface A (/uaas/invoke)</dt><dd>{status.interface_a_enabled ? "Enabled, token protected" : "Disabled"}</dd>
          <dt>Execution evidence</dt><dd>{r ? <a href={`#/evidence?r=${r.report_id}`}>Execution evidence for {r.report_id}</a> : "Run an assessment first"}<span className="sub mono">{status.evidence_export}</span></dd>
        </dl>
      ) : <p className="loading">Loading the validator configuration</p>}
      {error && <p className="error">{error}</p>}
      {list && list.length === 0 && <NoReports />}
      {r && r.validation.mode !== "not_performed" && (performed
        ? <ValidatorResults r={r} />
        : (
          <details className="dev-checks">
            <summary>{r.validation.mode === "mock" ? "Internal development checks (mock, not independent validation)" : "Validator call record (no usable UAAS result)"}</summary>
            <ValidatorResults r={r} />
          </details>
        ))}
    </section>
  );
}

function ValidatorResults({ r }: { r: Report }) {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Source accuracy");
  const [raw, setRaw] = useState<string | null>(null);
  useEffect(() => { setRaw(null); }, [r.report_id]);
  const findings = r.validation.raw?.findings ?? [];
  const cov = coverage(r);
  const claim = validatorClaim(r);
  const count = (s: string) => findings.filter((f) => f.status === s).length;
  const by = (cat: string) => findings.filter((f) => f.category === cat);
  return (
    <div>
      <div className={`banner banner-${claim.tone}`}>{claim.text}</div>
      <div className="split-identity">
        <div className="identity identity-agent">
          <span className="side-label">System under evaluation</span>
          <strong>CreditGuard AI</strong>
          <span className="sub">Report {r.report_id}, version {r.version}, run {r.run_id}</span>
        </div>
        <div className="identity identity-validator">
          <span className="side-label">Validator</span>
          <strong>{r.validation.raw?.validator?.name ?? (r.validation.mode === "real" ? "UAAS (no answer)" : "Mock")}</strong>
          <span className="sub">mode {r.validation.raw?.validator?.mode ?? r.validation.mode}, version {r.validation.raw?.validator?.version ?? "none"}, validation {r.validation.raw?.validation_id ?? "none"}</span>
          <span className="sub">payload binding {r.verification_valid ? "verified for this version" : "not verified"}</span>
        </div>
      </div>
      <div className="stats">
        <Tile label="Passed" v={count("PASS")} tone="ok" />
        <Tile label="Failed" v={count("FAIL")} tone={count("FAIL") ? "bad" : undefined} />
        <Tile label="Blocked" v={count("BLOCK")} tone={count("BLOCK") ? "bad" : undefined} />
        <Tile label="Warnings" v={count("WARN")} tone={count("WARN") ? "warn" : undefined} />
        <Tile label="Inconclusive" v={count("INCONCLUSIVE")} />
        <Tile label="Mandatory checks missing" v={`${cov.missing.length} of ${cov.required}`} tone={cov.missing.length ? "bad" : "ok"} />
      </div>
      <div className="tabs" role="tablist">
        {TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} className="tab" onClick={() => setTab(t)}>{t}</button>)}
      </div>
      <div className="tab-panel" role="tabpanel">
        {tab === "Source accuracy" && <><ClaimComparison r={r} findings={by("source_accuracy")} /><h3>All source accuracy findings</h3><FindingsTable findings={by("source_accuracy")} /></>}
        {tab === "Financial calculations" && <><CalcComparison r={r} findings={by("financial_calculations")} /><h3>All calculation findings</h3><FindingsTable findings={by("financial_calculations")} /></>}
        {tab === "Agent tool behaviour" && <><ToolBehaviour r={r} /><h3>Behaviour findings</h3><FindingsTable findings={by("agent_tool_behaviour").filter((f) => !(f.subject as any)?.tool_execution_id)} /></>}
        {tab === "All findings" && <FindingsTable findings={findings} />}
        {tab === "Coverage" && (
          cov.missing.length === 0 ? <p>Every one of the {cov.required} mandatory requirements has a performed finding.</p> : (
            <><p>These mandatory requirements have no performed finding. The report cannot be released while any is missing.</p>
              <ul className="mono">{cov.missing.map((m) => <li key={m.item + m.category}>{m.item} ({m.category})</li>)}</ul></>
          ))}
        {tab === "Remediation history" && <Remediation r={r} />}
        {tab === "Raw response" && (raw === null
          ? <button className="button" onClick={() => api.rawValidation(r.report_id).then((x) => setRaw(JSON.stringify(x.raw, null, 2))).catch((e) => setRaw(`Not available: ${e.message}`))}>Show the raw validator response</button>
          : <pre className="raw">{raw}</pre>)}
      </div>
    </div>
  );
}

function Tile({ label, v, tone }: { label: string; v: React.ReactNode; tone?: "ok" | "warn" | "bad" }) {
  return <div className={`stat ${tone ? `stat-${tone}` : ""}`}><span className="stat-value">{v}</span><span className="stat-label">{label}</span></div>;
}
