"use client";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, download } from "@/lib/api";
import { useSelectedReport } from "@/lib/hooks";
import { words } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Stat } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { NoReports, ReportPicker } from "@/components/report-bits";

export default function Evidence() {
  const { list, id } = useSelectedReport();
  const e = useQuery({ queryKey: ["evidence", id], queryFn: () => api.evidence(id!), enabled: !!id });
  if (list.data?.length === 0) return <NoReports />;
  const x = e.data;
  return (
    <>
      <PageHead title="Execution evidence" lede="What the agents and tools did for this version, as recorded. Not a validation report:
        UAAS will evaluate CreditGuard from this evidence once it is connected.">
        <div className="flex gap-2">
          <ReportPicker list={list.data} value={id} />
          <Button variant="primary" disabled={!id} onClick={() => download(`/api/v1/evidence-exports/${id}?download=1`, `${id}-evidence.json`)}><Download />Download JSON</Button>
        </div>
      </PageHead>
      {e.isError && <Alert tone="bad">{(e.error as Error).message}</Alert>}
      {x && (
        <div className="grid gap-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Independent validation" value={x.independent_validation.status === "NOT_PERFORMED" ? "Not performed" : "Performed"} />
            <Stat label="Model" value={x.model.model_id ?? "n/a"} sub={x.model.live_llm_execution ? "live" : x.model.execution_mode} />
            <Stat label="Tool executions" value={x.tool_executions.length} sub={`${x.errors.length} errors recorded`} />
            <Stat label="Run duration" value={x.timing.run_duration_ms == null ? "n/a" : `${Math.round(x.timing.run_duration_ms)} ms`} sub={x.model.prompt_version} />
          </div>
          <Card>
            <CardHeader><CardTitle>Errors</CardTitle></CardHeader>
            <CardContent>{x.errors.length === 0 ? <p className="text-sm text-ink-2">No errors were recorded.</p> : (
              <ul className="grid gap-1 text-sm">{x.errors.map((er: any, i: number) => (
                <li key={i}><Badge tone="bad">{words(er.source)}</Badge> <span className="num">{er.execution_id ?? ""}</span> {er.error ?? (er.reasons ?? []).join("; ")}</li>
              ))}</ul>)}</CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Tool executions</CardTitle></CardHeader>
            <CardContent className="p-0">
              <Table>
                <THead><TR><TH>Execution</TH><TH>Agent</TH><TH>Tool</TH><TH>Status</TH><TH>Started</TH><TH className="text-right">Duration</TH><TH>Attempt</TH></TR></THead>
                <TBody>{x.tool_executions.map((t: any) => (
                  <TR key={t.execution_id}><TD className="num">{t.execution_id}</TD><TD>{words(t.calling_agent)}</TD><TD>{t.tool_id}</TD>
                    <TD><Badge tone={t.status === "succeeded" ? "neutral" : "bad"}>{t.status}</Badge></TD>
                    <TD className="num text-xs">{t.started_at}</TD><TD className="num text-right">{t.duration_ms} ms</TD><TD className="num">{t.attempt}</TD></TR>
                ))}</TBody>
              </Table>
            </CardContent>
          </Card>
          <p className="num text-xs text-ink-3">evidence sha256 {x.integrity.evidence_sha256}</p>
        </div>
      )}
    </>
  );
}
