"use client";
import Link from "next/link";
import { useReports } from "@/lib/hooks";
import { when } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { Card, CardContent } from "@/components/ui/card";
import { Alert } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { NoReports, StateBadge, ValidationBadge } from "@/components/report-bits";

export default function Cases() {
  const list = useReports();
  if (list.isError) return <Alert tone="bad">{(list.error as Error).message}</Alert>;
  const latest = new Map<string, NonNullable<typeof list.data>[number]>();
  for (const r of list.data ?? []) {
    const k = r.case_id ?? r.report_id;
    if (!latest.has(k) || latest.get(k)!.version < r.version) latest.set(k, r);
  }
  return (
    <>
      <PageHead title="Credit cases" lede="Each case with its latest report version." />
      {list.data?.length === 0 ? <NoReports /> : (
        <Card><CardContent className="p-0">
          <Table>
            <THead><TR><TH>Case</TH><TH>Latest version</TH><TH>State</TH><TH>Independent validation</TH><TH>Updated</TH><TH /></TR></THead>
            <TBody>
              {[...latest.values()].map((r) => (
                <TR key={r.report_id}>
                  <TD className="font-semibold">{r.case_id}</TD><TD className="num">v{r.version}</TD>
                  <TD><StateBadge state={r.state} /></TD><TD><ValidationBadge performed={r.independent_validation === "PERFORMED"} /></TD>
                  <TD>{when(r.created)}</TD>
                  <TD><Link className="text-action underline" href={`/reports/${r.report_id}`}>Open</Link></TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent></Card>
      )}
    </>
  );
}
