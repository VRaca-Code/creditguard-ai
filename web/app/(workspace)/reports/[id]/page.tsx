"use client";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { Download } from "lucide-react";
import { download, request } from "@/lib/api";
import { useReport } from "@/lib/hooks";
import { PageHead } from "@/components/shell/shell";
import { PdfViewer } from "@/components/pdf-viewer";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/field";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { StateBadge } from "@/components/report-bits";

export default function ReportDetail() {
  const { id } = useParams<{ id: string }>();
  const r = useReport(id);
  const exp = useQuery({ queryKey: ["export", id], queryFn: () => request<any>("GET", `/api/v1/reports/${id}/export.json`) });
  if (r.isError) return <Alert tone="bad">{(r.error as Error).message}</Alert>;
  return (
    <>
      <PageHead title={r.data ? `${r.data.case_id} v${r.data.version}` : "Report"} lede={exp.data?.validation_banner}>
        <div className="flex gap-2">
          {r.data && <StateBadge state={r.data.state} />}
          <Button size="sm" onClick={() => download(`/api/v1/reports/${id}/export.pdf`, `${id}.pdf`)}><Download />PDF</Button>
          <Button size="sm" onClick={() => download(`/api/v1/reports/${id}/export.json`, `${id}.json`)}><Download />JSON</Button>
          <Button size="sm" onClick={() => download(`/api/v1/evidence-exports/${id}?download=1`, `${id}-evidence.json`)}><Download />Evidence</Button>
        </div>
      </PageHead>
      <Tabs defaultValue="sections">
        <TabsList><TabsTrigger value="sections">Report (20 sections)</TabsTrigger><TabsTrigger value="pdf">PDF</TabsTrigger><TabsTrigger value="text">As produced</TabsTrigger></TabsList>
        <TabsContent value="sections">
          <div className="grid gap-3">
            {exp.data?.sections?.map((s: any) => (
              <Card key={s.number}>
                <CardHeader><CardTitle>{s.number}. {s.title}</CardTitle></CardHeader>
                <CardContent><ul className="grid gap-1 text-sm">{s.content.map((l: string, i: number) => <li key={i}>{l}</li>)}</ul></CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>
        <TabsContent value="pdf"><PdfViewer path={`/api/v1/reports/${id}/export.pdf`} /></TabsContent>
        <TabsContent value="text"><Card><CardContent><pre className="whitespace-pre-wrap font-sans text-sm">{r.data?.text}</pre></CardContent></Card></TabsContent>
      </Tabs>
    </>
  );
}
