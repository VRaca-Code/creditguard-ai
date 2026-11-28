"use client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { api, type NoteKind } from "@/lib/api";
import { useMe, useReport, useReports } from "@/lib/hooks";
import { applyStatus } from "@/lib/live-run";
import { when } from "@/lib/format";
import { PageHead } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Label, Select, Textarea } from "@/components/ui/field";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { StateBadge } from "@/components/report-bits";

export default function Review() {
  const params = useSearchParams();
  const queue = useReports({ state: "STANDALONE_REVIEW" });
  const id = params.get("r") ?? queue.data?.[0]?.report_id ?? null;
  const report = useReport(id);
  const me = useMe();
  const qc = useQueryClient();
  const [kind, setKind] = useState<NoteKind>("comment");
  const [text, setText] = useState("");
  const [ack, setAck] = useState(false);
  const [note, setNote] = useState("");
  const r = report.data;
  const thread = params.get("thread") ?? (r?.usage?.thread_id as string | undefined) ?? null;
  const refresh = () => qc.invalidateQueries();
  const addNote = useMutation({ mutationFn: () => api.note(id!, text, kind), onSuccess: () => { setText(""); refresh(); } });
  const approve = useMutation({
    mutationFn: async () => {
      if (thread) { const st = await api.caseReview(thread, { action: "approve", acknowledge_not_validated: true }); applyStatus(st); return st; }
      return api.approveStandalone(id!, note);
    },
    onSuccess: refresh,
  });
  const own = !!me.data && r?.prepared_by === me.data.sub;
  const allowed = !!me.data?.permissions.includes("report.standalone_approve") && !own;
  return (
    <>
      <PageHead title="Human review" lede="Comment, correct, request additional information, and approve assessments as human-reviewed
        decision support. Approval here is not independent validation, and the person who prepared an assessment cannot approve it." />
      <div className="grid gap-5 lg:grid-cols-[1fr_380px]">
        <div className="grid gap-5">
          <Card>
            <CardHeader><CardTitle>Queue</CardTitle></CardHeader>
            <CardContent className="p-0">
              <Table>
                <THead><TR><TH>Case</TH><TH>Version</TH><TH>Created</TH><TH /></TR></THead>
                <TBody>
                  {queue.data?.map((x) => (
                    <TR key={x.report_id} className={x.report_id === id ? "bg-ground" : undefined}>
                      <TD>{x.case_id}</TD><TD className="num">v{x.version}</TD><TD>{when(x.created)}</TD>
                      <TD><Link className="text-action underline" href={`/review?r=${x.report_id}`}>Review</Link></TD>
                    </TR>
                  ))}
                  {queue.data?.length === 0 && <TR><TD colSpan={4} className="text-ink-2">Nothing is waiting for review.</TD></TR>}
                </TBody>
              </Table>
            </CardContent>
          </Card>
          {r && (
            <Card>
              <CardHeader><CardTitle>{r.case_id} v{r.version}</CardTitle><StateBadge state={r.state} /></CardHeader>
              <CardContent><pre className="whitespace-pre-wrap font-sans text-sm">{r.text}</pre></CardContent>
            </Card>
          )}
        </div>
        {r && (
          <aside className="grid content-start gap-5">
            <Card>
              <CardHeader><CardTitle>Approve as decision support</CardTitle></CardHeader>
              <CardContent className="grid gap-3 text-sm">
                <p><strong>Independent validation: Not performed.</strong> No independent validator has evaluated this report.</p>
                {r.standalone_review ? (
                  <Alert>Approved by {r.standalone_review.reviewer} on {when(r.standalone_review.at)}. Human-reviewed, not independently validated.</Alert>
                ) : r.state === "STANDALONE_REVIEW" ? (
                  <>
                    <label className="flex items-start gap-2 rounded border border-rule bg-ground p-3">
                      <input type="checkbox" className="mt-1" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                      <span>I understand this report has not been independently validated. I am approving it only as human-reviewed decision support.</span>
                    </label>
                    {!thread && <><Label htmlFor="note">Review note (optional)</Label><Textarea id="note" rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></>}
                    {own && <p className="text-xs text-warn">You prepared this assessment, so you cannot approve it.</p>}
                    {!allowed && !own && <p className="text-xs text-ink-2">Your role cannot approve assessments.</p>}
                    <Button variant="primary" disabled={!ack || !allowed || approve.isPending} onClick={() => approve.mutate()}>
                      Approve as decision support (not validated)</Button>
                    {thread && <p className="text-xs text-ink-2">Resumes LangGraph thread {thread} from its human-review interrupt.</p>}
                    {approve.isError && <Alert tone="bad">{(approve.error as Error).message}</Alert>}
                  </>
                ) : <p className="text-ink-2">This version is not open for review.</p>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Reviewer notes</CardTitle></CardHeader>
              <CardContent className="grid gap-3 text-sm">
                <ul className="grid gap-2">
                  {r.commentary.map((c, i) => (
                    <li key={i} className="rounded border border-rule-soft p-2">
                      <span className="text-xs font-semibold text-ink-2">{(c.kind ?? "comment").replace(/_/g, " ")}</span> · {c.text}
                      <div className="text-xs text-ink-3">{c.author}, {when(c.at)}</div>
                    </li>
                  ))}
                </ul>
                <div><Label htmlFor="kind">Type</Label>
                  <Select id="kind" value={kind} onChange={(e) => setKind(e.target.value as NoteKind)}>
                    <option value="comment">Comment</option><option value="correction">Correction to the analysis</option>
                    <option value="information_request">Request for additional information</option>
                  </Select></div>
                <div><Label htmlFor="text">Note</Label><Textarea id="text" rows={3} value={text} onChange={(e) => setText(e.target.value)} /></div>
                <Button disabled={!text.trim() || addNote.isPending} onClick={() => addNote.mutate()}>Add note</Button>
                {addNote.isError && <Alert tone="bad">{(addNote.error as Error).message}</Alert>}
              </CardContent>
            </Card>
          </aside>
        )}
      </div>
    </>
  );
}
