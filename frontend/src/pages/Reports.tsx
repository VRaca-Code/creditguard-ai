import React, { useEffect, useState } from "react";
import { api, ReportSummary } from "../api";
import { ErrorNote, ModeBadge, StatusPill, stateWords, when } from "../components/bits";

export function Reports() {
  const [rows, setRows] = useState<ReportSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    api.reports().then(setRows).catch((e) => setError(e.message));
  }, []);

  const visible = (rows ?? []).filter((r) => showAll || !r.superseded_by);
  return (
    <section>
      <header className="page-head">
        <h1>Reports</h1>
        <a className="button primary" href="#/new">New assessment</a>
      </header>
      <ErrorNote error={error} />
      {rows && rows.length === 0 && (
        <div className="empty">
          <p>No reports yet.</p>
          <p>Start an assessment from a demo case or your own documents, and its validated draft appears here.</p>
          <a className="button primary" href="#/new">New assessment</a>
        </div>
      )}
      {rows && rows.length > 0 && (
        <>
          <label className="inline-check">
            <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
            Show earlier versions
          </label>
          <table className="reports">
            <thead>
              <tr>
                <th>Case</th>
                <th>Conclusion</th>
                <th>Validation</th>
                <th>Validator</th>
                <th>State</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.report_id} className={r.superseded_by ? "superseded" : ""}>
                  <td>
                    <a href={`#/reports/${r.report_id}`} className="case-link">
                      {r.first_line.replace(/\s*\[demo data\]$/, "")}
                    </a>
                    <span className="sub">
                      Version {r.version}
                      {r.first_line.includes("[demo data]") && ", demo data"}
                    </span>
                  </td>
                  <td>{r.conclusion ?? "Refused"}</td>
                  <td>
                    <StatusPill status={r.internal_status} />
                    <span className="sub">UAAS status {r.uaas_status ?? "none"}</span>
                  </td>
                  <td><ModeBadge mode={r.validator_mode} /></td>
                  <td>{stateWords(r.state)}</td>
                  <td className="nowrap">{when(r.created)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
