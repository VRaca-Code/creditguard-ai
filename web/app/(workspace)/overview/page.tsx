"use client";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Stat } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { StateBadge } from "@/components/report-bits";

export default function Overview() {
  const d = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });
  if (d.isError) return <Alert tone="bad">{(d.error as Error).message}</Alert>;
  const x = d.data;
  return (
    <>
      <PageHead title="Overview" lede="Credit assessments prepared by the agents, waiting for or completed by human review." />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Credit cases" value={x?.cases ?? "…"} />
        <Stat label="Report versions" value={x?.reports ?? "…"} />
        <Stat label="Awaiting human review" value={x ? (x.awaiting_review ?? 0) + (x.standalone_review ?? 0) : "…"} />
        <Stat label="Human-reviewed, not validated" value={x?.standalone_approved ?? "…"} />
        <Stat label="Independently validated" value={x?.independently_validated ?? "…"} sub="UAAS validation is deferred" />
      </div>
      <Card>
        <CardHeader><CardTitle>Recent activity</CardTitle></CardHeader>
        <CardContent className="p-0">
          <Table>
            <THead><TR><TH>Case</TH><TH>Version</TH><TH>State</TH><TH>Created</TH><TH /></TR></THead>
            <TBody>
              {(x?.recent ?? []).map((r: any) => (
                <TR key={r.report_id}>
                  <TD>{r.case_id}</TD><TD className="num">{r.version}</TD><TD><StateBadge state={r.state} /></TD>
                  <TD>{when(r.created)}</TD>
                  <TD><Link className="text-action underline" href={`/reports/${r.report_id}`}>Open</Link></TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent>
      </Card>
    </>
  );
}
