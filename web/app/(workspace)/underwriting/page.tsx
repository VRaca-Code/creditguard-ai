"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Play, Upload } from "lucide-react";
import { api, request } from "@/lib/api";
import { useConfig } from "@/lib/hooks";
import { startLiveRun } from "@/lib/live-run";
import { PageHead } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Label, Select, Textarea } from "@/components/ui/field";

export default function Underwriting() {
  const router = useRouter();
  const qc = useQueryClient();
  const config = useConfig();
  const scenarios = useQuery({ queryKey: ["scenarios"], queryFn: api.scenarios });
  const [task, setTask] = useState("");
  const [docs, setDocs] = useState<{ id: string; text: string }[]>([]);
  const [error, setError] = useState<string | null>(null);
  const langgraph = config.data?.orchestrator === "langgraph";
  const direct = useMutation({
    mutationFn: () => request<any>("POST", "/api/v1/assessments", { task, documents: docs }),
    onSuccess: (out: any) => { qc.invalidateQueries(); if (out.report) router.push(`/reports/${out.report.report_id}`); },
    onError: (e: Error) => setError(e.message),
  });
  async function upload(files: FileList | null) {
    if (!files?.length) return;
    try {
      const out = await api.extract([...files]);
      setDocs((d) => [...d, ...out.documents.map((x) => ({ id: x.id, text: x.text }))]);
    } catch (e: any) { setError(e.message); }
  }
  function pickScenario(id: string) {
    const s = scenarios.data?.find((x) => x.scenario_id === id);
    if (s) { setTask(s.task); setDocs(s.documents); }
  }
  return (
    <>
      <PageHead title="Underwriting" lede="Describe the request, attach the financial documents, and run the agents. The result is a
        non-binding assessment for a human underwriter." />
      <div className="grid gap-5 lg:grid-cols-[1fr_360px]">
        <Card>
          <CardHeader><CardTitle>New assessment</CardTitle></CardHeader>
          <CardContent className="grid gap-4">
            <div><Label htmlFor="scenario">Synthetic demonstration case</Label>
              <Select id="scenario" defaultValue="" onChange={(e) => pickScenario(e.target.value)}>
                <option value="" disabled>Choose a case, or upload documents below</option>
                {scenarios.data?.map((s) => <option key={s.scenario_id} value={s.scenario_id}>{s.title}</option>)}
              </Select></div>
            <div><Label htmlFor="task">Credit request</Label>
              <Textarea id="task" rows={4} value={task} onChange={(e) => setTask(e.target.value)}
                placeholder="Assess Atlas Manufacturing's request for a EUR 5m five-year term loan…" /></div>
            <div>
              <Label htmlFor="files">Financial documents (PDF, DOCX, XLSX, CSV, text)</Label>
              <label className="flex cursor-pointer items-center gap-2 rounded border border-dashed border-rule px-4 py-3 text-sm text-ink-2 hover:bg-ground">
                <Upload className="size-4" />Upload files
                <input id="files" type="file" multiple className="sr-only" onChange={(e) => upload(e.target.files)} />
              </label>
              <ul className="mt-2 text-sm">{docs.map((d) => <li key={d.id} className="num">{d.id} · {d.text.length.toLocaleString()} characters</li>)}</ul>
            </div>
            {error && <Alert tone="bad">{error}</Alert>}
            <div className="flex flex-wrap gap-3">
              <Button variant="primary" disabled={!task.trim() || !docs.length || !langgraph}
                onClick={() => { startLiveRun({ task, documents: docs }); router.push("/execution"); }}>
                <Play />Run with LangGraph (live)
              </Button>
              <Button disabled={!task.trim() || !docs.length || direct.isPending} onClick={() => direct.mutate()}>
                {direct.isPending ? "Running…" : "Run without the workflow graph"}
              </Button>
            </div>
            {!langgraph && <p className="text-xs text-ink-2">The LangGraph workflow is not enabled on this server (ORCHESTRATOR is not langgraph).</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>How this run is labelled</CardTitle></CardHeader>
          <CardContent className="grid gap-2 text-sm text-ink-2">
            <p>Model: <strong className="text-ink">{config.data?.execution_mode === "live" ? "live language model" : "deterministic stand-in (no live model)"}</strong></p>
            <p>Arithmetic: deterministic tools only; the model never calculates ratios.</p>
            <p>Independent validation: <strong className="text-ink">not performed</strong>.</p>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
