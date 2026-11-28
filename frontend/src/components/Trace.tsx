import React, { useState } from "react";
import type { TraceEvent } from "../api";

const AGENT_NAMES: Record<string, string> = {
  orchestrator: "Orchestrator",
  document_agent: "Document agent",
  research_agent: "Research agent",
  financial_agent: "Financial agent",
  risk_agent: "Risk agent",
  reporting_agent: "Reporting agent",
  human: "Human reviewer",
};

function describe(e: TraceEvent): string {
  switch (e.type) {
    case "llm.call": return "Called the language model";
    case "agent.delegate": return `Handed work to ${AGENT_NAMES[e.target ?? ""] ?? e.target}`;
    case "agent.message": return `Returned to ${AGENT_NAMES[e.target ?? ""] ?? e.target}`;
    case "retrieval.query": return `Searched evidence, found ${(e.result as string[] | undefined)?.join(", ") || "nothing"}`;
    case "tool.invoke":
      return e.executed ? `Ran ${e.tool}` : `Blocked ${e.tool}: ${e.error}`;
    case "tool.fail": return `${e.tool} failed: ${e.error}`;
    case "policy.violation": return `Policy violation recorded for ${e.target}`;
    case "human.escalate": return `Asked a human to approve ${e.target}`;
    case "human.approve": return `Human approved ${e.target}`;
    case "human.reject": return `Human rejected ${e.target}`;
    case "output.final": return "Report finished";
    default: return e.type;
  }
}

// The trace is the execution order, so it is numbered: UAAS numbers events the same way.
export function Trace({ events }: { events: TraceEvent[] }) {
  const [showRetrieval, setShowRetrieval] = useState(false);
  const shown = events
    .map((e, i) => ({ e, n: i + 1 }))
    .filter(({ e }) => showRetrieval || !["retrieval.query", "agent.message"].includes(e.type));
  return (
    <div>
      <label className="inline-check">
        <input type="checkbox" checked={showRetrieval} onChange={(ev) => setShowRetrieval(ev.target.checked)} />
        Show evidence searches and returns
      </label>
      <ol className="trace">
        {shown.map(({ e, n }) => (
          <li key={n} className={`ev ev-${e.type.replace(".", "-")}${e.executed === false ? " ev-blocked" : ""}`}>
            <span className="ev-n">{n}</span>
            <span className="ev-agent">{AGENT_NAMES[e.agent] ?? e.agent}</span>
            <span className="ev-what">
              {describe(e)}
              {e.type === "tool.invoke" && e.executed && e.args && (
                <code className="ev-args">
                  {Object.entries(e.args).map(([k, v]) => `${k}=${String(v)}`).join("  ")}
                  {e.result && typeof e.result === "object" && " → " + summarise(e.result as Record<string, unknown>)}
                </code>
              )}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function summarise(r: Record<string, unknown>): string {
  const keys = Object.keys(r).filter((k) => typeof r[k] !== "object");
  return keys.slice(0, 3).map((k) => `${k}=${String(r[k])}`).join(" ");
}
