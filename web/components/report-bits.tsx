"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReportState, ReportSummary } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/field";

const STATE_WORDS: Partial<Record<ReportState, string>> = {
  STANDALONE_REVIEW: "Awaiting human review (not validated)",
  STANDALONE_APPROVED: "Human-reviewed, not independently validated",
  AWAITING_HUMAN_REVIEW: "Awaiting human review", RELEASED: "Released", SUPERSEDED: "Superseded",
  VALIDATION_FAILED: "Validation failed", VALIDATION_UNAVAILABLE: "Validator unavailable",
};

export function StateBadge({ state }: { state: ReportState | null }) {
  if (!state) return null;
  const tone = state === "STANDALONE_APPROVED" || state === "STANDALONE_REVIEW" ? "notPerformed"
    : state === "VALIDATION_FAILED" ? "bad" : state === "RELEASED" ? "verified" : "neutral";
  return <Badge tone={tone}>{STATE_WORDS[state] ?? state.replace(/_/g, " ").toLowerCase()}</Badge>;
}

export function ValidationBadge({ performed }: { performed: boolean }) {
  return performed ? <Badge tone="verified">Independently validated by UAAS</Badge>
    : <Badge tone="notPerformed">Independent validation: not performed</Badge>;
}

export function ReportPicker({ list, value }: { list: ReportSummary[] | undefined; value: string | null }) {
  const router = useRouter();
  const path = usePathname();
  if (!list?.length) return null;
  return (
    <div className="w-80">
      <label htmlFor="report-picker" className="sr-only">Report version</label>
      <Select id="report-picker" value={value ?? ""} onChange={(e) => router.push(`${path}?r=${e.target.value}`)}>
        {list.map((r) => <option key={r.report_id} value={r.report_id}>{r.case_id} v{r.version} · {r.report_id}</option>)}
      </Select>
    </div>
  );
}

export function NoReports() {
  return (
    <div className="rounded-[var(--radius-card)] border border-dashed border-rule bg-sheet p-8 text-center">
      <p className="font-semibold">No assessments yet</p>
      <p className="mt-1 text-sm text-ink-2">Start one in <Link className="text-action underline" href="/underwriting">Underwriting</Link>.</p>
    </div>
  );
}
