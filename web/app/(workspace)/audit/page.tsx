"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";

export default function Audit() {
  const [caseId, setCaseId] = useState("");
  const [type, setType] = useState("");
  const a = useQuery({ queryKey: ["audit", caseId, type], queryFn: () => api.audit({ case_id: caseId || undefined, type: type || undefined, limit: 200 }) });
  return (
    <>
      <PageHead title="Audit trail" lede="Every recorded action, oldest first: versions, state changes, reviews, exports.">
        <div className="flex gap-3">
          <div><Label htmlFor="case">Case</Label><Input id="case" value={caseId} onChange={(e) => setCaseId(e.target.value)} placeholder="CASE-ATLAS-01" /></div>
          <div><Label htmlFor="type">Event type</Label><Input id="type" value={type} onChange={(e) => setType(e.target.value)} placeholder="review.standalone_approval" /></div>
        </div>
      </PageHead>
      <Card><CardContent className="p-0">
        <Table>
          <THead><TR><TH>When</TH><TH>Case</TH><TH>Event</TH><TH>Actor</TH><TH>Detail</TH></TR></THead>
          <TBody>{a.data?.events.map((e, i) => (
            <TR key={i}><TD className="whitespace-nowrap">{when(e.at)}</TD><TD>{e.case_id}</TD><TD className="num text-xs">{e.type}</TD><TD>{e.actor}</TD><TD className="text-xs">{e.detail}</TD></TR>
          ))}</TBody>
        </Table>
      </CardContent></Card>
      <p className="mt-2 text-xs text-ink-2">{a.data?.total ?? 0} events</p>
    </>
  );
}
