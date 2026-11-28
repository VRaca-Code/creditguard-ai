"use client";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type StressScenario } from "@/lib/api";
import { useSelectedReport } from "@/lib/hooks";
import { ratio, words } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { StressChart } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Input } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { NoReports, ReportPicker } from "@/components/report-bits";

const FIELDS: [string, string][] = [["revenue_change_pct", "Revenue %"], ["ebitda_change_pct", "EBITDA %"],
  ["interest_rate_bps", "Rate bp"], ["additional_debt_service", "Extra debt service"]];

export default function Stress() {
  const { list, id } = useSelectedReport();
  const defaults = useQuery({ queryKey: ["stress-defaults"], queryFn: api.stressDefaults });
  const [scen, setScen] = useState<StressScenario[]>([]);
  useEffect(() => { if (defaults.data) setScen(defaults.data); }, [defaults.data]);
  const run = useMutation({ mutationFn: () => api.stress(id!, scen) });
  if (list.data?.length === 0) return <NoReports />;
  const results = run.data?.results ?? [];
  const dscr = results.map((x: any) => {
    const m = x.metrics.find((y: any) => y.metric === "dscr");
    return { scenario: x.scenario.name, base: Number(m?.baseline ?? 0), stressed: Number(m?.stressed ?? 0) };
  });
  return (
    <>
      <PageHead title="Stress testing" lede="Scenarios recomputed deterministically from the cited baseline figures.">
        <ReportPicker list={list.data} value={id} />
      </PageHead>
      <Card className="mb-5">
        <CardHeader><CardTitle>Scenarios</CardTitle>
          <Button variant="primary" size="sm" disabled={!id || !scen.length || run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? "Calculating…" : "Run stress test"}</Button></CardHeader>
        <CardContent className="p-0">
          <Table>
            <THead><TR><TH>Scenario</TH>{FIELDS.map(([, l]) => <TH key={l}>{l}</TH>)}</TR></THead>
            <TBody>
              {scen.map((s, i) => (
                <TR key={s.scenario_id}>
                  <TD>{s.name}</TD>
                  {FIELDS.map(([k, l]) => (
                    <TD key={k}><Input aria-label={`${s.name} ${l}`} className="num w-28" value={String(s[k] ?? "0")}
                      onChange={(e) => setScen(scen.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} /></TD>
                  ))}
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent>
      </Card>
      {run.isError && <Alert tone="bad">{(run.error as Error).message}</Alert>}
      {results.length > 0 && (
        <div className="grid gap-5">
          <Card><CardHeader><CardTitle>DSCR under each scenario</CardTitle></CardHeader><CardContent><StressChart rows={dscr} metric="DSCR" /></CardContent></Card>
          <Card><CardContent className="p-0">
            <Table>
              <THead><TR><TH>Scenario</TH><TH>Metric</TH><TH className="text-right">Base</TH><TH className="text-right">Stressed</TH><TH className="text-right">Limit</TH><TH /></TR></THead>
              <TBody>
                {results.flatMap((x: any) => x.metrics.map((m: any) => (
                  <TR key={x.scenario.scenario_id + m.metric}>
                    <TD>{x.scenario.name}</TD><TD>{words(m.metric)}</TD><TD className="num text-right">{ratio(m.baseline)}</TD>
                    <TD className="num text-right">{ratio(m.stressed)}</TD><TD className="num text-right">{m.threshold ? ratio(m.threshold) : ""}</TD>
                    <TD>{m.status === "missing_input" ? <Badge>missing input</Badge> : m.breach_stressed ? <Badge tone="warn">breach</Badge> : null}</TD>
                  </TR>
                )))}
              </TBody>
            </Table>
          </CardContent></Card>
        </div>
      )}
    </>
  );
}
