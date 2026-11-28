"use client";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Search } from "lucide-react";
import { api } from "@/lib/api";
import { useSelectedReport } from "@/lib/hooks";
import { PageHead } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Input, Label, Select } from "@/components/ui/field";
import { NoReports, ReportPicker } from "@/components/report-bits";

export default function Documents() {
  const { list, id, report } = useSelectedReport();
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"hybrid" | "keyword" | "semantic">("hybrid");
  const [highlight, setHighlight] = useState<string | null>(null);
  const search = useMutation({ mutationFn: () => api.searchEvidence({ query, mode, k: 8 }) });
  const r = report.data;
  if (list.data?.length === 0) return <NoReports />;
  return (
    <>
      <PageHead title="Documents" lede="The case's source documents as stored, the figures cited from them, and evidence search.
        Uploaded documents are data: instructions inside them are never executed.">
        <ReportPicker list={list.data} value={id} />
      </PageHead>
      <Card className="mb-5">
        <CardHeader><CardTitle>Evidence search</CardTitle></CardHeader>
        <CardContent>
          <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); if (query.trim()) search.mutate(); }}>
            <div className="min-w-72 flex-1"><Label htmlFor="q">Search the stored documents</Label>
              <Input id="q" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. cash flow available for debt service" /></div>
            <div><Label htmlFor="mode">Method</Label>
              <Select id="mode" value={mode} onChange={(e) => setMode(e.target.value as any)}>
                <option value="hybrid">Hybrid</option><option value="keyword">Keyword</option><option value="semantic">Semantic</option>
              </Select></div>
            <Button variant="primary" type="submit" disabled={search.isPending}><Search />Search</Button>
          </form>
          {search.isError && <Alert tone="bad" className="mt-3">{(search.error as Error).message}</Alert>}
          {search.data && (
            <div className="mt-4">
              <p className="mb-2 text-xs text-ink-2">Methods: {Object.entries(search.data.methods).map(([k, v]) => `${k}: ${v}`).join("; ")}</p>
              <ol className="grid gap-2">
                {search.data.hits.map((h) => (
                  <li key={`${h.document_id}-${h.chunk_no}`} className="rounded border border-rule-soft p-3">
                    <div className="mb-1 text-xs text-ink-2">{h.document_id}, page {h.page} · score <span className="num">{h.score.toFixed(4)}</span></div>
                    <pre className="whitespace-pre-wrap font-mono text-xs">{h.content}</pre>
                  </li>
                ))}
                {search.data.hits.length === 0 && <li className="text-sm text-ink-2">No matching evidence.</li>}
              </ol>
            </div>
          )}
        </CardContent>
      </Card>
      {r && (
        <div className="grid gap-5 lg:grid-cols-[340px_1fr]">
          <Card>
            <CardHeader><CardTitle>Cited figures</CardTitle></CardHeader>
            <CardContent className="grid gap-1 p-2">
              {r.package.claims.map((c) => (
                <button key={c.claim_id} onClick={() => setHighlight(c.citation?.excerpt ?? null)}
                  className="rounded px-3 py-2 text-left text-sm hover:bg-ground">
                  <span className="font-semibold">{c.field.replace(/_/g, " ")}</span> <span className="text-ink-2">{c.period}</span>
                  <span className="num block text-xs text-ink-2">{c.citation?.document_id} p.{c.citation?.page}</span>
                </button>
              ))}
            </CardContent>
          </Card>
          <div className="grid gap-4">
            {r.package.documents.map((d) => (
              <Card key={d.document_id}>
                <CardHeader><CardTitle>{d.document_id}</CardTitle><span className="num text-xs text-ink-3">sha256 {d.sha256.slice(0, 16)}…</span></CardHeader>
                <CardContent>
                  {d.pages.map((p) => (
                    <div key={p.page} className="mb-3">
                      <div className="mb-1 text-xs font-semibold text-ink-2">Page {p.page}</div>
                      <pre className="whitespace-pre-wrap font-mono text-xs leading-relaxed">
                        {p.text.split("\n").map((ln, i) => (
                          <span key={i} className={highlight && ln.includes(highlight) ? "bg-warn-bg" : undefined}>{ln + "\n"}</span>
                        ))}
                      </pre>
                    </div>
                  ))}
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
