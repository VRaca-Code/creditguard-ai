// Execution evidence workspace: what CreditGuard executed for one report version, exactly as recorded. This is
// evidence for a later independent evaluation by UAAS, not a validation result.
import React, { useEffect, useState } from "react";
import { api, Evidence } from "../api";
import { NoReports, useSelectedReport } from "../components/ReportPicker";

export function EvidencePage() {
  const { list, report: r, error, picker } = useSelectedReport();
  const [e, setE] = useState<Evidence | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!r) return;
    setE(null);
    setErr(null);
    api.evidence(r.report_id).then(setE).catch((x) => setErr(x.message));
  }, [r?.report_id]);
  if (error) return <p className="error">{error}</p>;
  if (list && list.length === 0) return <NoReports />;
  return (
    <section>
      <div className="page-head"><h1>Execution evidence</h1>{picker}</div>
      <p className="lede">A complete record of what the agents and tools did for this report version: model, prompts, topology,
        claims with their sources, calculations, every tool call with its timing, errors and retries. It is not a validation
        report. UAAS will evaluate CreditGuard from this evidence once it is connected.</p>
      {err && <p className="error">{err}</p>}
      {!e ? (!err && <p className="loading">Loading the execution evidence</p>) : (
        <>
          <div className="actions">
            <button className="button primary" onClick={() => api.download(`/api/v1/evidence-exports/${e.report_id}?download=1`, `${e.report_id}-v${e.version}-evidence.json`).catch((x) => setErr(x.message))}>
              Download evidence (JSON)
            </button>
            <span className="sub mono">evidence sha256 {e.integrity.evidence_sha256.slice(0, 16)}…</span>
          </div>
          <div className="evidence-grid">
            <Cell k="Independent validation" v={e.independent_validation.status === "NOT_PERFORMED" ? "Not performed" : "Performed"} />
            <Cell k="Model" v={`${e.model.provider} / ${e.model.model_id}`} />
            <Cell k="Execution" v={e.model.live_llm_execution ? "Live language model" : `${e.model.execution_mode}, no live model`} />
            <Cell k="Prompt version" v={e.model.prompt_version} mono />
            <Cell k="Orchestrator" v={e.agent_topology.executed_by_orchestrator} />
            <Cell k="Thread" v={e.thread_id ?? "None"} sub={e.thread_id_note ?? undefined} />
            <Cell k="Run duration" v={e.timing.run_duration_ms == null ? "Not recorded" : `${e.timing.run_duration_ms} ms`} sub={e.timing.run_started_at ?? undefined} />
            <Cell k="Tool executions" v={`${e.tool_executions.length}, ${e.tool_executions.filter((t) => t.status !== "succeeded").length} not succeeded`} />
          </div>

          <h2>Errors</h2>
          {e.errors.length === 0 ? <p className="empty-inline">No errors were recorded for this version.</p> : (
            <ul className="errors-list">
              {e.errors.map((x, i) => (
                <li key={i}><span className="tag tag-bad">{x.source.replace(/_/g, " ")}</span>{" "}
                  {x.execution_id && <span className="mono">{x.execution_id} </span>}{x.agent && `${String(x.agent).replace(/_/g, " ")}: `}
                  {x.error ?? (x.reasons ?? []).join("; ")}</li>
              ))}
            </ul>
          )}

          <h2>Agent delegation as executed</h2>
          <ol className="timeline">
            {e.agent_topology.observed_delegation_sequence.map((a, i) => {
              const out = e.agent_outputs[a] ?? {};
              return <li key={i}><strong>{a.replace(/_/g, " ")}</strong><span className="sub">{out.tool_execution_ids?.length ?? 0} tool calls{out.claims ? `, ${out.claims.length} claims` : ""}{out.calculations ? `, ${out.calculations.length} calculations` : ""}</span></li>;
            })}
          </ol>

          <h2>Tool executions</h2>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Execution</th><th>Agent</th><th>Tool</th><th>Status</th><th>Started</th><th>Duration</th><th>Attempt</th></tr></thead>
              <tbody>
                {e.tool_executions.map((t: any) => (
                  <tr key={t.execution_id}>
                    <td className="mono">{t.execution_id}</td>
                    <td>{t.calling_agent.replace(/_/g, " ")}</td>
                    <td>{t.tool_id}</td>
                    <td><span className={`tag tag-${t.status === "succeeded" ? "ok" : "bad"}`}>{t.status}</span>{t.error && <span className="sub">{t.error}</span>}</td>
                    <td className="mono small">{t.started_at ?? "not recorded"}</td>
                    <td className="mono">{t.duration_ms == null ? "" : `${t.duration_ms} ms`}</td>
                    <td>{t.attempt}{t.retry_of && <span className="sub mono">retry of {t.retry_of}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h2>Claims and sources</h2>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Claim</th><th>Value</th><th>Source</th><th>Excerpt</th></tr></thead>
              <tbody>
                {e.claims.map((c) => (
                  <tr key={c.claim_id}>
                    <td>{c.field.replace(/_/g, " ")}<span className="sub mono">{c.claim_id}, {c.period}</span></td>
                    <td className="mono">{c.value} {c.currency ?? ""}</td>
                    <td>{c.citation ? `${c.citation.document_id} p.${c.citation.page}` : "none"}</td>
                    <td className="excerpt">{c.citation?.excerpt ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h2>Retry history</h2>
          <ol className="timeline">
            {e.retry_history.report_versions.map((v) => (
              <li key={v.report_id}><strong>Version {v.version}</strong> <span className="tag">{v.state.replace(/_/g, " ").toLowerCase()}</span>
                <span className="sub">{v.action.replace(/_/g, " ")}{v.remediation_targets.length ? `, remediation targeted ${v.remediation_targets.join(", ")}` : ""}</span></li>
            ))}
          </ol>
          <p className="hint">The tool registry never retries a tool call by itself: {e.retry_history.tool_retries.length} tool call(s) were repeated by an agent after a failure.</p>
        </>
      )}
    </section>
  );
}

function Cell({ k, v, sub, mono }: { k: string; v: React.ReactNode; sub?: string; mono?: boolean }) {
  return <div className="cell"><span>{k}</span><strong className={mono ? "mono" : undefined}>{v}</strong>{sub && <span>{sub}</span>}</div>;
}
