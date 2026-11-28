"use client";
import { useSelectedReport } from "@/lib/hooks";
import { money, ratio, words } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { RatioChart } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { NoReports, ReportPicker } from "@/components/report-bits";

const LIMIT: Record<string, [string, "min" | "max"]> = {
  dscr: ["dscr_min", "min"], debt_to_ebitda: ["debt_to_ebitda_max", "max"], current_ratio: ["current_ratio_min", "min"],
};

export default function Financials() {
  const { list, id, report } = useSelectedReport();
  const r = report.data;
  if (list.data?.length === 0) return <NoReports />;
  const th = r?.package.policy?.thresholds ?? {};
  const rows = (r?.package.calculations ?? []).map((k) => {
    const lim = LIMIT[k.metric];
    const t = lim ? Number(th[lim[0]]) : null;
    const v = Number(k.result);
    const breach = t != null && Number.isFinite(t) ? (lim![1] === "min" ? v < t : v > t) : null;
    return { k, t, v, breach, kind: lim?.[1] };
  });
  return (
    <>
      <PageHead title="Financial analysis" lede="Ratios calculated by deterministic tools from cited figures, against the approved credit policy.">
        <ReportPicker list={list.data} value={id} />
      </PageHead>
      {r && (
        <div className="grid gap-5">
          <Card>
            <CardHeader><CardTitle>Ratios</CardTitle><span className="text-xs text-ink-2">Policy {r.package.policy?.policy_id} v{r.package.policy?.version}</span></CardHeader>
            <CardContent className="p-0">
              <Table>
                <THead><TR><TH>Metric</TH><TH className="text-right">Result</TH><TH className="text-right">Policy limit</TH><TH>Observation</TH><TH>Formula</TH><TH>Tool execution</TH></TR></THead>
                <TBody>
                  {rows.map(({ k, t, breach, kind }) => (
                    <TR key={k.calc_id}>
                      <TD className="font-semibold">{words(k.metric)}</TD>
                      <TD className="num text-right">{k.unit === "%" ? `${Number(k.result).toFixed(1)}%` : ratio(k.result)}</TD>
                      <TD className="num text-right">{t != null && Number.isFinite(t) ? `${kind} ${ratio(t)}` : ""}</TD>
                      <TD>{breach === null ? "" : breach ? <Badge tone="warn">outside policy</Badge> : <Badge>within policy</Badge>}</TD>
                      <TD className="num text-xs">{k.formula_id}</TD><TD className="num text-xs">{k.tool_execution_id}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Ratios against policy limits</CardTitle></CardHeader>
            <CardContent><RatioChart data={rows.filter((x) => x.kind).map(({ k, t }) => ({ metric: words(k.metric), value: Number(k.result), threshold: t }))} /></CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Cited inputs</CardTitle></CardHeader>
            <CardContent className="p-0">
              <Table>
                <THead><TR><TH>Field</TH><TH>Period</TH><TH className="text-right">Value</TH><TH>Source</TH><TH>Excerpt</TH></TR></THead>
                <TBody>
                  {r.package.claims.map((c) => (
                    <TR key={c.claim_id}>
                      <TD>{words(c.field)}</TD><TD>{c.period}</TD><TD className="num text-right">{money(c.value as any, c.currency)}</TD>
                      <TD className="num text-xs">{c.citation?.document_id} p.{c.citation?.page}</TD>
                      <TD className="font-mono text-xs">{c.citation?.excerpt}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
