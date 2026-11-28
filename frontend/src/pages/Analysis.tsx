// Financial analysis, stress testing, the document evidence workspace and agent execution.
import React, { useEffect, useRef, useState } from "react";
import { api, AppConfig, getToken, Report, StressResult, StressScenario, Topology } from "../api";
import { GroupedBars, HBarChart } from "../components/charts";
import { NoReports, useQueryParam, useSelectedReport } from "../components/ReportPicker";
import { Trace } from "../components/Trace";

const n = (s: string | null | undefined) => (s == null || s === "" ? null : Number(s));
const words = (s: string) => s.replace(/_/g, " ");

// -- financial analysis --------------------------------------------------------------------------------------
export function Financials() {
  const { list, report: r, error, picker } = useSelectedReport();
  if (error) return <p className="error">{error}</p>;
  if (list && list.length === 0) return <NoReports />;
  if (!r) return <p className="loading">Loading</p>;
  const claims = r.package.claims;
  const cur = claims.find((c) => c.currency)?.currency ?? "";
  const th = r.package.policy?.thresholds ?? {};
  const figure = (f: string) => claims.find((c) => c.field === f);
  const money = ["revenue", "prior_revenue", "ebitda", "total_debt", "cfads", "total_debt_service", "current_assets", "current_liabilities"];
  return (
    <section>
      <div className="page-head"><h1>Financial analysis</h1>{picker}</div>
      <p className="lede">Observed figures as cited in the case documents, and every ratio as calculated by CreditGuard's deterministic tools.
        Click a figure's source to see the line it came from.</p>
      <div className="two-col">
        <div className="panel">
          <h2>Reported figures{cur && `, ${cur}`}</h2>
          <HBarChart title="Reported figures" bars={money.map((f) => {
            const c = figure(f);
            return { label: `${words(f)}${c ? ` (${c.period})` : ""}`, value: c ? Number(c.value) : null, note: "not reported" };
          })} />
        </div>
        <div className="panel">
          <h2>Ratios against policy</h2>
          {r.package.calculations.map((c) => {
            const key = Object.keys(th).find((k) => k.startsWith(c.metric));
            const t = key ? Number(th[key]) : null;
            const v = n(c.result);
            const breach = t !== null && v !== null && (key!.endsWith("_min") ? v < t : v > t);
            const pctUnit = /margin|growth/.test(c.metric) ? "%" : "x";
            return (
              <HBarChart key={c.calc_id} title={c.metric} threshold={t} unit={pctUnit} thresholdLabel={key?.endsWith("_max") ? "policy maximum" : "policy minimum"}
                bars={[{ label: words(c.metric), value: v, tone: t === null ? "plain" : breach ? "bad" : "ok" }]} />
            );
          })}
        </div>
      </div>
      <h2>Calculations and their inputs</h2>
      <div className="table-wrap"><table className="data">
        <thead><tr><th>Metric</th><th>Result</th><th>Inputs</th><th>Tool execution</th></tr></thead>
        <tbody>{r.package.calculations.map((c) => (
          <tr key={c.calc_id}><td>{words(c.metric)}<span className="sub mono">{c.calc_id}</span></td><td className="mono">{c.result}</td>
            <td>{c.inputs.map((i) => <div key={i.name}>{words(i.name)} <span className="mono">{i.value}</span>{i.claim_id &&
              <> from <a href={`#/documents?r=${r.report_id}&claim=${i.claim_id}`} className="mono">{i.claim_id}</a></>}</div>)}</td>
            <td className="mono">{c.tool_execution_id ?? "none"}</td></tr>))}
        </tbody></table></div>
    </section>
  );
}

// -- stress testing ------------------------------------------------------------------------------------------
const FIELDS: [string, string][] = [["revenue_change_pct", "Revenue change %"], ["ebitda_change_pct", "EBITDA change %"],
  ["opex_increase", "Operating expense increase"], ["interest_rate_bps", "Interest rate change, bps"],
  ["capex_increase", "Capital expenditure increase"], ["additional_debt_service", "Additional debt service"],
  ["receivable_delay_days", "Receivables delay, days"], ["ocf_change_pct", "Operating cash flow change %"],
  ["contribution_margin_pct", "Contribution margin %"], ["floating_debt_share_pct", "Floating-rate debt %"]];

export function Stress() {
  const { list, report: r, error, picker } = useSelectedReport();
  const [scen, setScen] = useState<StressScenario[] | null>(null);
  const [out, setOut] = useState<StressResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.stressDefaults().then(setScen).catch((e) => setErr(e.message)); }, []);
  const run = async () => {
    if (!r || !scen) return;
    setBusy(true); setErr(null);
    try { setOut(await api.stress(r.report_id, scen)); } catch (e: any) { setErr(e.message); setOut(null); } finally { setBusy(false); }
  };
  useEffect(() => { setOut(null); }, [r?.report_id]);
  if (error) return <p className="error">{error}</p>;
  if (list && list.length === 0) return <NoReports />;
  const dscrOf = (res: StressResult["results"][number]) => res.metrics.find((m) => m.metric === "dscr");
  return (
    <section>
      <div className="page-head"><h1>Stress testing</h1>{picker}</div>
      <p className="lede">Baseline values are the report's observed, cited figures. Stressed values are projections from the assumptions below,
        calculated deterministically; they are never mixed with observed figures.</p>
      {scen && (
        <div className="table-wrap"><table className="data scenario-table">
          <thead><tr><th>Scenario</th>{FIELDS.map(([k, l]) => <th key={k}>{l}</th>)}<th /></tr></thead>
          <tbody>{scen.map((s, i) => (
            <tr key={s.scenario_id}>
              <td><input aria-label="Scenario name" value={String(s.name)} onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} /></td>
              {FIELDS.map(([k]) => (
                <td key={k}><input aria-label={`${s.name} ${k}`} className="num" value={String(s[k] ?? "0")}
                  onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, [k]: e.target.value } : x))} /></td>))}
              <td><button className="button small" onClick={() => setScen(scen.filter((_, j) => j !== i))}>Remove</button></td>
            </tr>))}
          </tbody></table></div>)}
      <div className="actions">
        <button className="button" onClick={() => scen && setScen([...scen, { scenario_id: `custom-${scen.length + 1}`, name: "Custom scenario" }])}>Add scenario</button>
        <button className="button primary" disabled={!r || !scen || busy} onClick={run}>{busy ? "Calculating" : "Run stress test"}</button>
      </div>
      {err && <p className="error">{err}</p>}
      {out && (
        <>
          <div className="panel">
            <h2>DSCR, baseline and stressed</h2>
            <GroupedBars title="DSCR by scenario" series={["baseline (observed)", "stressed (projected)"]}
              threshold={n(out.thresholds.dscr_min ?? null)} unit="x"
              groups={out.results.map((res) => ({ label: String(res.scenario.scenario_id), values: [n(dscrOf(res)?.baseline), n(dscrOf(res)?.stressed)] }))} />
          </div>
          {out.results.map((res) => (
            <div key={String(res.scenario.scenario_id)} className="panel">
              <h3>{String(res.scenario.name)}</h3>
              <div className="table-wrap"><table className="data">
                <thead><tr><th>Metric</th><th>Baseline</th><th>Stressed</th><th>Change</th><th>Policy</th><th>Status</th></tr></thead>
                <tbody>{res.metrics.map((m) => (
                  <tr key={m.metric}><td>{words(m.metric)}</td><td className="mono">{m.baseline ?? "n/a"}</td><td className="mono">{m.stressed ?? "n/a"}</td>
                    <td className="mono">{m.change ?? ""}</td><td className="mono">{m.threshold ?? "none"}</td>
                    <td>{m.breach_stressed ? <span className="tag tag-bad">breach</span> : m.breach_stressed === false ? <span className="tag tag-ok">within policy</span> : <span className="tag tag-unclear">{m.status}</span>}</td></tr>))}
                </tbody></table></div>
              <details><summary>Assumptions</summary><ul>{res.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></details>
            </div>))}
        </>
      )}
    </section>
  );
}

// -- document evidence workspace -----------------------------------------------------------------------------
export function Documents() {
  const { list, report: r, error, picker } = useSelectedReport();
  const [claimId, setClaimId] = useQueryParam("claim");
  const [doc, setDoc] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const [zoom, setZoom] = useState(1);
  const pageRef = useRef<HTMLDivElement>(null);
  const claim = r?.package.claims.find((c) => c.claim_id === claimId) ?? null;
  const docId = doc ?? claim?.citation?.document_id ?? r?.package.documents[0]?.document_id ?? null;
  const d = r?.package.documents.find((x) => x.document_id === docId);
  useEffect(() => { pageRef.current?.querySelector(".hl")?.scrollIntoView({ block: "center" }); }, [claimId, docId]);
  if (error) return <p className="error">{error}</p>;
  if (list && list.length === 0) return <NoReports />;
  if (!r) return <p className="loading">Loading</p>;
  const excerpt = claim?.citation?.document_id === docId ? claim?.citation?.excerpt?.trim() : undefined;
  return (
    <section>
      <div className="page-head"><h1>Documents and evidence</h1>{picker}</div>
      <p className="lede">The case documents exactly as the agents read them (uploaded documents are untrusted data; instructions inside them are
        never followed). Select a figure to highlight the line it was taken from.</p>
      <div className="evidence">
        <div className="doc-pane">
          <div className="doc-tools">
            <select aria-label="Document" value={docId ?? ""} onChange={(e) => setDoc(e.target.value)}>
              {r.package.documents.map((x) => <option key={x.document_id} value={x.document_id}>{x.document_id}</option>)}
            </select>
            <input aria-label="Search in document" placeholder="Search" value={find} onChange={(e) => setFind(e.target.value)} />
            <button className="button small" onClick={() => setZoom(Math.max(0.7, zoom - 0.1))} aria-label="Zoom out">-</button>
            <span className="sub">{Math.round(zoom * 100)}%</span>
            <button className="button small" onClick={() => setZoom(Math.min(1.6, zoom + 0.1))} aria-label="Zoom in">+</button>
          </div>
          {d && <p className="sub">{d.period ?? "period not stated"}, {d.unit_header || "unit not stated"}{d.currency ? `, ${d.currency}` : ", currency not stated"}</p>}
          <div className="doc-pages" ref={pageRef} style={{ fontSize: `${zoom}em` }}>
            {d?.pages.map((p) => (
              <div key={p.page} className="doc-page" data-page={p.page}>
                <span className="page-no">Page {p.page}</span>
                {p.text.split("\n").map((ln, i) => {
                  const hit = excerpt && claim?.citation?.page === p.page && ln.includes(excerpt);
                  const found = find && ln.toLowerCase().includes(find.toLowerCase());
                  return <div key={i} className={`ln ${hit ? "hl" : ""} ${found ? "found" : ""}`}>{ln || " "}</div>;
                })}
              </div>))}
          </div>
        </div>
        <div className="fields-pane">
          <h2>Extracted figures</h2>
          <table className="data">
            <thead><tr><th>Field</th><th>Value</th><th>Period</th><th>Source</th></tr></thead>
            <tbody>{r.package.claims.map((c) => (
              <tr key={c.claim_id} className={`clickable ${c.claim_id === claimId ? "selected" : ""}`} onClick={() => { setDoc(null); setClaimId(c.claim_id); }}>
                <td>{words(c.field)}</td><td className="mono nowrap">{Number(c.value).toLocaleString("en-GB")} {c.currency ?? ""}</td><td>{c.period}</td>
                <td>{c.citation ? `${c.citation.document_id} p.${c.citation.page}` : <span className="tag tag-warn">no source</span>}</td></tr>))}
            </tbody></table>
          {(r.package.report?.structured?.data_gaps ?? []).length > 0 && (
            <><h3>Missing information</h3><ul>{r.package.report!.structured.data_gaps.map((g: string) => <li key={g}>{g}</li>)}</ul></>)}
        </div>
      </div>
    </section>
  );
}

// -- agent execution ---------------------------------------------------------------------------------------
type NodeStatus = "pending" | "running" | "completed" | "failed" | "retrying" | "blocked" | "awaiting review" | "cancelled" | "not performed";

function statusFromReport(r: Report, node: string, agent: string | null): NodeStatus {
  const ev = r.events;
  if (agent && agent !== "orchestrator") {
    if (!ev.some((e) => e.type === "agent.delegate" && e.target === agent)) return "pending";
    if (ev.some((e) => e.agent === agent && e.type === "tool.invoke" && e.executed === false)) return "blocked";
    if (ev.some((e) => e.agent === agent && e.type === "tool.fail")) return "failed";
    return "completed";
  }
  if (node === "human_review") return r.state === "AWAITING_HUMAN_REVIEW" || r.state === "STANDALONE_REVIEW" ? "awaiting review"
    : r.released || r.state === "STANDALONE_APPROVED" ? "completed" : "pending";
  if (node === "release") return r.released || r.state === "STANDALONE_APPROVED" ? "completed" : "pending";
  if (node === "call_uaas" && r.validation.mode === "not_performed") return "not performed";
  if (["escalation", "investigation", "hold", "targeted_remediation", "cancelled"].includes(node)) {
    const act = r.decision.action;
    const hit = (node === "escalation" && act === "escalate") || (node === "investigation" && act === "investigate") ||
      (node === "hold" && act === "hold") || (node === "targeted_remediation" && act === "remediate");
    return hit ? (node === "targeted_remediation" ? "completed" : "blocked") : "pending";
  }
  return "completed";
}

function WorkflowGraph({ topo, status }: { topo: Topology; status: (node: string) => NodeStatus }) {
  // a snake layout: the main path runs left to right, then right to left; outcome branches sit below enforcement
  const main = ["__start__", "initialise_case", "document_ingestion", "document_agent", "research_agent", "financial_completeness", "financial_agent",
    "risk_agent", "reporting_agent", "finalise_report", "build_validation_package", "call_uaas", "enforcement", "human_review", "release", "__end__"];
  const side = ["hold", "investigation", "escalation", "targeted_remediation"];
  const W = 128, H = 46, GX = 150;
  const pos: Record<string, [number, number]> = {};
  main.forEach((nd, i) => { const row = Math.floor(i / 8), col = i % 8; pos[nd] = [20 + (row === 0 ? col : 7 - col) * GX, 30 + row * 130]; });
  side.forEach((nd, i) => { pos[nd] = [20 + (2 + i) * GX - 75, 330]; });
  const drawn = topo.case_workflow_edges.filter(([a, b, c]) => c !== "cancel requested" && a !== b && pos[a] && pos[b] &&
    !(a === "targeted_remediation" && b === "initialise_case") && !(a === "release" && b === "human_review") &&
    !(b === "__end__" && a !== "release") && !(a === "build_validation_package" && b === "escalation"));
  const anchor = (a: string, b: string): [number, number, number, number] => {
    const [x1, y1] = pos[a], [x2, y2] = pos[b];
    if (y1 === y2) return x2 > x1 ? [x1 + W, y1 + H / 2, x2, y2 + H / 2] : [x1, y1 + H / 2, x2 + W, y2 + H / 2];
    return [x1 + W / 2, y1 + (y2 > y1 ? H : 0), x2 + W / 2, y2 + (y2 > y1 ? 0 : H)];
  };
  return (
    <svg viewBox="0 0 1220 420" width="100%" role="img" aria-label="LangGraph case workflow topology with node status">
      <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" className="edge-head" /></marker></defs>
      {drawn.map(([a, b, c], i) => {
        const [x1, y1, x2, y2] = anchor(a, b);
        return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="edge" markerEnd="url(#arr)"><title>{`${a} to ${b}: ${c}`}</title></line>;
      })}
      <text x={pos.targeted_remediation[0] + W / 2} y={pos.targeted_remediation[1] + H + 34} textAnchor="middle" className="chart-label">then back to initialise case</text>
      <text x={pos.escalation[0] + W / 2} y={pos.escalation[1] + H + 16} textAnchor="middle" className="chart-label">hold, investigation and escalation end the run</text>
      {Object.entries(pos).map(([nd, [x, y]]) => {
        const st = nd.startsWith("__") ? "completed" : status(nd);
        const agent = topo.agent_nodes[nd];
        return (
          <g key={nd} transform={`translate(${x} ${y})`} className={`node node-${st.replace(/ /g, "-")}`}>
            <title>{agent ? `agent: ${agent}` : "workflow step"}</title>
            <rect width={W} height={H} rx="6" />
            <text x={W / 2} y="19" textAnchor="middle" className="node-name">{nd === "__start__" ? "start" : nd === "__end__" ? "end" : nd === "call_uaas" ? "independent validation" : words(nd)}</text>
            <text x={W / 2} y="35" textAnchor="middle" className="node-status">{nd.startsWith("__") ? "" : st}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function Execution({ config }: { config: AppConfig | null }) {
  const { list, report: r, error, picker } = useSelectedReport();
  const [topo, setTopo] = useState<Topology | null>(null);
  const [live, setLive] = useState<Record<string, NodeStatus>>({});
  const [events, setEvents] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { api.topology().then(setTopo).catch((e) => setMsg(e.message)); }, []);
  const streaming = Object.keys(live).length > 0;

  const runLive = async () => {
    setLive({}); setEvents([]); setMsg(null);
    const sc = (await api.scenarios())[0];
    const token = getToken();
    const res = await fetch("/api/v2/cases?stream=1", { method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ task: sc.task, documents: sc.documents }) });
    if (!res.ok || !res.body) { setMsg((await res.json().catch(() => ({ error: `HTTP ${res.status}` }))).error); return; }
    const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        if (!chunk.startsWith("data: ")) continue;
        const ev = JSON.parse(chunk.slice(6));
        setEvents((x) => [...x, ev]);
        if (ev.type === "progress") setLive((s) => ({ ...s, [ev.node]: ev.phase === "start" ? "running" : "completed" }));
        if (ev.type === "interrupt") setLive((s) => ({ ...s, human_review: "awaiting review" }));
        if (ev.type === "error") setMsg(`The workflow stopped: ${ev.error}. It can be recovered from its checkpoint.`);
      }
    }
  };

  if (error) return <p className="error">{error}</p>;
  if (list && list.length === 0 && !streaming) return <NoReports />;
  return (
    <section>
      <div className="page-head"><h1>Agent execution</h1>{!streaming && picker}</div>
      <p className="lede">The workflow topology from the server and, for the selected report, what each node actually did: taken from the recorded
        trace, not simulated. {config?.case_workflow_available
          ? "Start a LangGraph run to watch its nodes stream live."
          : "This server runs the built-in graph because LangGraph is not installed, so live LangGraph streaming is unavailable here."}</p>
      {config?.case_workflow_available && <button className="button primary" onClick={runLive}>Start a LangGraph run (Atlas) and stream it</button>}
      {msg && <p className="error">{msg}</p>}
      {topo && (r || streaming) && (
        <div className="panel"><WorkflowGraph topo={topo} status={(nd) => streaming ? (live[nd] ?? "pending") : statusFromReport(r!, nd, topo.agent_nodes[nd] ?? null)} /></div>
      )}
      {streaming && <details open><summary>Streamed events ({events.length})</summary><pre className="raw">{events.map((e) => JSON.stringify(e)).join("\n")}</pre></details>}
      {!streaming && r && (
        <>
          <h2>Recorded trace</h2>
          <Trace events={r.events} />
          <p className="hint">Tool calls, arguments, results and the guard's decisions are inspectable in <a href={`#/validation?r=${r.report_id}`}>Independent validation</a>, tab Agent tool behaviour.</p>
        </>
      )}
    </section>
  );
}
