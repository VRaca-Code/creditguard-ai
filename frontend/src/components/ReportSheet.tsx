import React, { useState } from "react";
import type { Report } from "../api";
import { annotate, checkWords } from "../lineChecks";
import { TickMark } from "./bits";

// The report as the credit memo it is, with the validator's audit ticks in the margin.
export function ReportSheet({ report, changed }: { report: Report; changed?: Set<number> }) {
  const { lines } = annotate(report);
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="sheet" aria-label={`Report ${report.case_id} version ${report.version}`}>
      {lines.map((ln, i) => {
        const has = ln.findings.some((f) => f.status !== "SKIP-NA");
        const cls = `sheet-line${i === 0 ? " sheet-title" : ""}${changed?.has(i) ? " changed" : ""}${
          ln.tick === "failed" ? " is-failed" : ""
        }`;
        return (
          <React.Fragment key={i}>
            <div className={cls}>
              <span className="gutter">{i > 0 && <TickMark tick={ln.tick} />}</span>
              {has ? (
                <button
                  className="line-text as-button"
                  aria-expanded={open === i}
                  onClick={() => setOpen(open === i ? null : i)}
                >
                  {ln.text}
                </button>
              ) : (
                <span className="line-text">{ln.text}</span>
              )}
            </div>
            {open === i && (
              <ul className="line-findings">
                {ln.findings
                  .filter((f) => f.status !== "SKIP-NA")
                  .map((f) => (
                    <li key={f.finding_id} className={`lf lf-${f.status}`}>
                      <span className="lf-status">{f.status}</span> {checkWords(f.check)}
                      {f.status !== "PASS" && f.observed != null && (
                        <span className="lf-detail">
                          {" "}
                          Found {String(f.observed)}
                          {f.expected != null && <>, expected {String(f.expected)}</>}.
                        </span>
                      )}
                    </li>
                  ))}
              </ul>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
}

export function TickLegend() {
  return (
    <p className="legend">
      <span><TickMark tick="verified" size={13} /> verified</span>
      <span><TickMark tick="failed" size={13} /> failed</span>
      <span><TickMark tick="warning" size={13} /> warning</span>
      <span><TickMark tick="unclear" size={13} /> inconclusive</span>
      <span><TickMark tick="unchecked" size={13} /> not checked</span>
      <span className="legend-hint">Select a ticked line to see its checks.</span>
    </p>
  );
}
