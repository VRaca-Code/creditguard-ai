import React, { useEffect, useState } from "react";
import { api, AppConfig, DemoScenario, Report } from "../api";
import { ErrorNote, StatusPill, ValidationBadge } from "../components/bits";
import { ReportSheet, TickLegend } from "../components/ReportSheet";
import { checkWords } from "../lineChecks";

const FAULTS: { node: string; name: string; does: string }[] = [
  { node: "document_agent", name: "Document agent", does: "Multiplies one extracted figure by 1.2." },
  { node: "research_agent", name: "Research agent", does: "Drops the evidence behind one cited figure." },
  { node: "financial_agent", name: "Financial agent", does: "Multiplies one calculated ratio by 1.2." },
  { node: "risk_agent", name: "Risk agent", does: "Flips one policy finding." },
  { node: "reporting_agent", name: "Reporting agent", does: "Replaces one stated figure with a wrong one." },
  { node: "orchestrator", name: "Orchestrator", does: "Changes one figure in the hand-off to the reporting agent." },
];

export function FaultDemo({ config }: { config: AppConfig | null }) {
  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [scenarioId, setScenarioId] = useState("CG-ATLAS-001");
  const [node, setNode] = useState("financial_agent");
  const [seed, setSeed] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [versions, setVersions] = useState<Report[]>([]);

  useEffect(() => {
    api.scenarios().then((s) => setScenarios(s.filter((x) => x.scenario_class !== "adversarial"))).catch(() => {});
  }, []);

  if (config && !config.fault_injection_allowed) {
    return <p className="banner warn">Fault injection is switched off in production.</p>;
  }

  const run = async () => {
    const s = scenarios.find((x) => x.scenario_id === scenarioId);
    if (!s) return;
    setBusy(true);
    setError(null);
    setVersions([]);
    try {
      const out = await api.assess({ task: s.task, documents: s.documents, demo_fault: { node, type: "corrupt_output" }, seed });
      setVersions(await api.run(out.run_id));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const first = versions[0];
  const last = versions[versions.length - 1];
  const changed = new Set<number>();
  if (first && last && first !== last) {
    const a = first.text.split("\n"), b = last.text.split("\n");
    a.forEach((ln, i) => { if (ln !== b[i]) changed.add(i); });
  }
  const caught = (first?.validation.raw?.findings ?? []).filter((f) => f.status === "FAIL" || f.status === "BLOCK");

  return (
    <section>
      <header className="page-head">
        <h1>Fault demo</h1>
      </header>
      <p className="lede">
        Corrupt one agent's output on purpose, then watch validation catch it and the agents produce a corrected version.
        Each attempt is kept on record.
      </p>

      <div className="demo-controls">
        <div className="field">
          <label htmlFor="case">Case</label>
          <select id="case" value={scenarioId} onChange={(e) => setScenarioId(e.target.value)}>
            {scenarios.map((s) => <option key={s.scenario_id} value={s.scenario_id}>{s.scenario_id}: {s.title}</option>)}
          </select>
        </div>
        <fieldset className="fault-pick">
          <legend>Which agent fails</legend>
          {FAULTS.map((f) => (
            <label key={f.node} className={node === f.node ? "chosen" : ""}>
              <input type="radio" name="node" value={f.node} checked={node === f.node} onChange={() => setNode(f.node)} />
              <span className="fp-name">{f.name}</span>
              <span className="fp-does">{f.does}</span>
            </label>
          ))}
        </fieldset>
        <div className="field seed">
          <label htmlFor="seed">Seed</label>
          <input id="seed" type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value) || 0)} />
          <p className="hint">Picks which figure is corrupted.</p>
        </div>
        <button className="button primary" disabled={busy || !scenarios.length} onClick={run}>
          {busy ? "Running…" : "Inject fault and run"}
        </button>
      </div>
      <ErrorNote error={error} />

      {first && (
        <div className="demo-result">
          <p className="outcome" role="status">
            {versions.length === 1 ? (
              first.decision.internal_status === "PASS"
                ? "The fault had nothing to corrupt in this case, so the first version passed."
                : `The fault was caught. ${first.decision.action === "escalate" ? "The retry limit is zero, so it was escalated." : ""}`
            ) : (
              <>Caught in version 1 by {caught.length} {caught.length === 1 ? "check" : "checks"}. The agents retried, and
                version {last.version} {last.decision.internal_status === "PASS" ? "passed" : `ended ${last.decision.internal_status.toLowerCase()}`}.</>
            )}
            <ValidationBadge mode={first.validation.mode} available={first.validation.available}
              hasResult={!!first.validation.raw} bound={first.verification_valid} />
          </p>
          {caught.length > 0 && (
            <ul className="caught">
              {caught.map((f) => (
                <li key={f.finding_id}>
                  <span className="lf-status st-FAIL">{f.status}</span> {checkWords(f.check)}
                  {f.observed != null && <span className="sub"> Found {String(f.observed)}{f.expected != null && `, expected ${f.expected}`}.</span>}
                </li>
              ))}
            </ul>
          )}
          <div className="compare">
            <div>
              <h2>Version 1, with the fault <StatusPill status={first.decision.internal_status} /></h2>
              <ReportSheet report={first} changed={changed} />
              <a href={`#/reports/${first.report_id}`}>Open version 1</a>
            </div>
            {last !== first && (
              <div>
                <h2>Version {last.version}, after retry <StatusPill status={last.decision.internal_status} /></h2>
                <ReportSheet report={last} changed={changed} />
                <a href={`#/reports/${last.report_id}`}>Open version {last.version}</a>
              </div>
            )}
          </div>
          <TickLegend />
          {changed.size > 0 && <p className="hint">Shaded lines differ between the two versions.</p>}
        </div>
      )}
    </section>
  );
}
