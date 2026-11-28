"use client";
import Link from "next/link";
import { useReports } from "@/lib/hooks";
import { when } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { Card, CardContent } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { NoReports, StateBadge, ValidationBadge } from "@/components/report-bits";

export default function Reports() {
  const list = useReports();
  if (list.data?.length === 0) return <NoReports />;
  return (
    <>
      <PageHead title="Reports" lede="Every report version, with PDF and JSON exports." />
      <Card><CardContent className="p-0">
        <Table>
          <THead><TR><TH>Report</TH><TH>Case</TH><TH>Version</TH><TH>State</TH><TH>Independent validation</TH><TH>Created</TH></TR></THead>
          <TBody>
            {list.data?.map((r) => (
              <TR key={r.report_id}>
                <TD><Link className="num text-action underline" href={`/reports/${r.report_id}`}>{r.report_id}</Link></TD>
                <TD>{r.case_id}</TD><TD className="num">v{r.version}</TD><TD><StateBadge state={r.state} /></TD>
                <TD><ValidationBadge performed={r.independent_validation === "PERFORMED"} /></TD><TD>{when(r.created)}</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </CardContent></Card>
    </>
  );
}
