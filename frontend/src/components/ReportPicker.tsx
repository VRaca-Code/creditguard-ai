// Choose the report version a workspace shows. The choice lives in the URL (?r=rpt_...), so it can be shared.
import React, { useEffect, useState } from "react";
import { api, Report, ReportSummary } from "../api";

export function useQueryParam(name: string): [string | null, (v: string) => void] {
  const read = () => new URLSearchParams(window.location.hash.split("?")[1] ?? "").get(name);
  const [v, setV] = useState<string | null>(read());
  useEffect(() => {
    const on = () => setV(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const set = (nv: string) => {
    const [path, q] = window.location.hash.replace(/^#/, "").split("?");
    const p = new URLSearchParams(q ?? "");
    p.set(name, nv);
    window.location.hash = `${path}?${p.toString()}`;
  };
  return [v, set];
}

export function useSelectedReport(): { list: ReportSummary[] | null; report: Report | null; error: string | null; picker: React.ReactNode } {
  const [rid, setRid] = useQueryParam("r");
  const [list, setList] = useState<ReportSummary[] | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.reports().then(setList).catch((e) => setError(e.message)); }, []);
  const chosen = rid ?? list?.[0]?.report_id ?? null;
  useEffect(() => {
    if (!chosen) return;
    setReport(null);
    api.report(chosen).then(setReport).catch((e) => setError(e.message));
  }, [chosen]);
  const picker = list && list.length > 0 ? (
    <label className="picker">
      <span className="label">Report version</span>
      <select value={chosen ?? ""} onChange={(e) => setRid(e.target.value)}>
        {list.map((r) => (
          <option key={r.report_id} value={r.report_id}>
            {r.case_id} v{r.version}, {r.state.replace(/_/g, " ").toLowerCase()}, {r.validator_mode === "real" ? "UAAS" : r.validator_mode === "mock" ? "mock (development)" : "not validated"}
          </option>
        ))}
      </select>
    </label>
  ) : null;
  return { list, report, error, picker };
}

export function NoReports() {
  return (
    <div className="empty">
      <p>No assessments yet.</p>
      <a className="button primary" href="#/underwriting">Run an assessment</a>
    </div>
  );
}
