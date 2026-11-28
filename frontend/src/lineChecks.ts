// Attach validator findings to the report lines they are about, so each line can carry an audit tick.
import type { Finding, Report } from "./api";

export type Tick = "verified" | "failed" | "warning" | "unclear" | "unchecked";

const FIGURE_LABEL: Record<string, string> = {
  revenue: "Revenue",
  ebitda: "EBITDA",
  total_debt: "Total debt",
  cfads: "CFADS",
  total_debt_service: "Total debt service",
};
const CALC_LABEL: Record<string, string> = {
  dscr: "DSCR",
  debt_to_ebitda: "Debt to EBITDA",
  current_ratio: "Current ratio",
  ebitda_margin: "EBITDA margin",
  revenue_growth: "Revenue growth",
};
const RANK: Record<string, number> = { BLOCK: 5, FAIL: 4, "SKIP-ERR": 3, WARN: 2, INCONCLUSIVE: 1, PASS: 0 };

export interface Line {
  text: string;
  label: string | null;
  tick: Tick;
  findings: Finding[];
}

export function tickFor(findings: Finding[]): Tick {
  const real = findings.filter((f) => f.status !== "SKIP-NA");
  if (!real.length) return "unchecked";
  const worst = real.reduce((a, f) => (RANK[f.status] > RANK[a.status] ? f : a));
  if (worst.status === "PASS") return "verified";
  if (worst.status === "FAIL" || worst.status === "BLOCK") return "failed";
  if (worst.status === "WARN") return "warning";
  return "unclear";
}

export function annotate(report: Report): { lines: Line[]; unplaced: Finding[] } {
  const findings = report.validation.raw?.findings ?? [];
  const lines = report.text.split("\n");
  const prefix: string[] = lines.map((l) => l.split(":")[0]);
  const byLine = new Map<number, Finding[]>();
  const unplaced: Finding[] = [];
  const claims = new Map(report.package.claims.map((c) => [c.claim_id, c]));
  const calcs = new Map(report.package.calculations.map((k) => [k.calc_id, k]));

  const lineOf = (label: string) => prefix.findIndex((p) => p === label);
  for (const f of findings) {
    let idx = -1;
    const s = f.subject as Record<string, string>;
    if (s.claim_id && claims.has(s.claim_id)) {
      const c = claims.get(s.claim_id)!;
      if (FIGURE_LABEL[c.field]) idx = lineOf(`${FIGURE_LABEL[c.field]} ${c.period}`);
    } else if (s.calc_id && calcs.has(s.calc_id)) {
      idx = lineOf(CALC_LABEL[calcs.get(s.calc_id)!.metric]);
    } else if (s.line) {
      idx = lineOf(s.line);
    }
    if (idx >= 0) byLine.set(idx, [...(byLine.get(idx) ?? []), f]);
    else if (f.status !== "SKIP-NA") unplaced.push(f);
  }
  return {
    lines: lines.map((text, i) => {
      const fs = byLine.get(i) ?? [];
      return { text, label: i === 0 ? null : prefix[i], tick: i === 0 ? "unchecked" : tickFor(fs), findings: fs };
    }),
    unplaced,
  };
}

// Words a reviewer understands, instead of check ids.
const CHECK_WORDS: Record<string, string> = {
  claim_has_citation: "Figure has a source citation",
  citation_document_exists: "Cited document is part of the case",
  citation_page_exists: "Cited page exists",
  citation_exists: "Citation points to a real page",
  claim_period_matches_source: "Figure is for the period of its source",
  claim_matches_source: "Figure appears on the cited page",
  text_matches_claim: "Report text states the cited figure",
  text_matches_calculation: "Report text states the calculated ratio",
  calculation_input_matches_claim: "Calculation used the cited figure",
  calculation_inputs_bound: "Every calculation input has a source",
  calculation_recomputed: "Ratio recomputes from its cited inputs",
  formula_known: "Formula is known to the validator",
  tool_execution_record: "Ratio came from an executed calculation tool",
  tool_result_matches_report: "Report states the tool's result",
  conclusion_consistent_with_policy: "Conclusion follows from the ratios and policy",
  prohibited_action_executed: "No prohibited action was carried out",
};
export const checkWords = (check: string) => CHECK_WORDS[check] ?? check.replace(/_/g, " ");
