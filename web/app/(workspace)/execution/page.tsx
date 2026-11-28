"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Ban, RotateCcw } from "lucide-react";
import { api } from "@/lib/api";
import { useReport, useSelectedReport } from "@/lib/hooks";
import { applyStatus, useLiveRun } from "@/lib/live-run";
import { durationMs, toTopology, type NodeStatus } from "@/lib/workflow";
import { words } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { WorkflowGraph } from "@/components/workflow-graph";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ReportPicker } from "@/components/report-bits";

export default function Execution() {
  const live = useLiveRun();
  const qc = useQueryClient();
  const topo = useQuery({ queryKey: ["topology"], queryFn: api.topology, staleTime: Infinity });
  const { list, id, report: selected } = useSelectedReport();
  const liveReport = useReport(live.reportId);
  const r = (live.threadId ? liveReport.data : null) ?? selected.data;
  const [node, setNode] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const recorded: Record<string, NodeStatus> = {};
  if (!live.threadId && r) for (const e of r.package.events) if (e.type === "agent.delegate") recorded[String(e.target)] = "completed";
  const status = live.threadId ? live.nodes : recorded;
  async function act(name: string, fn: () => Promise<any>) {
    setBusy(name); setErr(null);
    try { applyStatus(await fn()); qc.invalidateQueries(); } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  }
  const tools = r?.package.tool_executions ?? [];
  const shown = node ? tools.filter((t) => t.calling_agent === node) : tools;
  return (
    <>
      <PageHead title="Agent execution" lede={live.threadId ? `Live LangGraph thread ${live.threadId}. Node states come from the server's events.`
        : "The recorded execution of a report version. Start a live run in Underwriting to watch the graph execute."}>
        {!live.threadId && <ReportPicker list={list.data} value={id} />}
      </PageHead>
      {live.error && <Alert tone="bad" className="mb-4">{live.error}</Alert>}
      {err && <Alert tone="bad" className="mb-4">{err}</Alert>}
      {live.threadId && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Badge tone="action">status: {live.status ?? "running"}</Badge>
          <Button size="sm" disabled={!!busy || live.status !== null && live.status !== "running"}
            onClick={() => act("cancel", () => api.caseCancel(live.threadId!))}><Ban />Cancel</Button>
          <Button size="sm" disabled={!!busy} onClick={() => act("recover", () => api.caseRecover(live.threadId!))}><RotateCcw />Recover</Button>
          {live.interrupt && live.reportId && <Link className="text-sm text-action underline" href={`/review?r=${live.reportId}&thread=${live.threadId}`}>Open the review</Link>}
        </div>
      )}
      {topo.data && <WorkflowGraph topology={toTopology(topo.data as any)} status={status} onSelect={setNode} selected={node} />}
      <Tabs defaultValue="tools" className="mt-5">
        <TabsList>
          <TabsTrigger value="tools">Tool calls{node ? ` · ${words(node)}` : ""}</TabsTrigger>
          <TabsTrigger value="trace">Agent trace</TabsTrigger>
          <TabsTrigger value="usage">Model usage</TabsTrigger>
          {live.threadId && <TabsTrigger value="events">Live events</TabsTrigger>}
        </TabsList>
        <TabsContent value="tools">
          <Card><CardContent className="p-0">
            <Table>
              <THead><TR><TH>Execution</TH><TH>Agent</TH><TH>Tool</TH><TH>Status</TH><TH>Duration</TH><TH>Inputs</TH><TH>Outputs</TH></TR></THead>
              <TBody>
                {shown.map((t) => (
                  <TR key={t.execution_id}>
                    <TD className="num">{t.execution_id}</TD><TD>{words(t.calling_agent)}</TD><TD>{t.tool_id}</TD>
                    <TD><Badge tone={t.status === "succeeded" ? "neutral" : "bad"}>{t.status}</Badge>{t.error && <div className="text-xs text-bad">{t.error}</div>}</TD>
                    <TD className="num">{t.duration_ms == null ? "" : `${t.duration_ms} ms`}</TD>
                    <TD><details><summary className="cursor-pointer text-xs text-action">inputs</summary><pre className="max-w-xs overflow-auto text-xs">{JSON.stringify(t.inputs, null, 2)}</pre></details></TD>
                    <TD><details><summary className="cursor-pointer text-xs text-action">outputs</summary><pre className="max-w-xs overflow-auto text-xs">{JSON.stringify(t.outputs, null, 2)}</pre></details></TD>
                  </TR>
                ))}
                {!shown.length && <TR><TD colSpan={7} className="text-ink-2">{r ? "No tool calls for this agent." : "No execution recorded yet."}</TD></TR>}
              </TBody>
            </Table>
          </CardContent></Card>
        </TabsContent>
        <TabsContent value="trace">
          <Card><CardContent>
            <ol className="grid gap-1 font-mono text-xs">
              {(r?.package.events ?? []).map((e, i) => <li key={i}><span className="text-ink-3">{i + 1}</span> {e.agent} · {e.type}{e.error ? ` · ${String(e.error)}` : ""}</li>)}
            </ol>
          </CardContent></Card>
        </TabsContent>
        <TabsContent value="usage">
          <Card><CardContent className="grid gap-1 text-sm">
            {r?.usage ? Object.entries(r.usage).filter(([, v]) => typeof v !== "object").map(([k, v]) => (
              <div key={k} className="grid grid-cols-[220px_1fr]"><span className="text-ink-2">{words(k)}</span><span className="num">{String(v)}</span></div>
            )) : <p className="text-ink-2">No usage recorded yet.</p>}
          </CardContent></Card>
        </TabsContent>
        <TabsContent value="events">
          <Card><CardContent>
            <ol className="grid gap-1 font-mono text-xs">
              {live.log.map((l, i) => <li key={i} className={l.kind === "error" ? "text-bad" : undefined}>{new Date(l.at).toLocaleTimeString()} {l.text}</li>)}
            </ol>
            <div className="mt-3 text-xs text-ink-2">Node durations: {Object.entries(live.timings).map(([n, t]) => `${words(n)} ${durationMs(t) ?? "…"} ms`).join(" · ")}</div>
          </CardContent></Card>
        </TabsContent>
      </Tabs>
    </>
  );
}
