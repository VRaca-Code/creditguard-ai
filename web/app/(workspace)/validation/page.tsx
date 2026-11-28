"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { PageHead } from "@/components/shell/shell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function Validation() {
  const st = useQuery({ queryKey: ["validator-status"], queryFn: api.validatorStatus });
  const s = st.data;
  const rows: [string, React.ReactNode][] = s ? [
    ["Validation mode", s.mode === "not_performed" ? "Not performed" : s.mode === "mock" ? "Mock (development and regression only)" : "Real UAAS"],
    ["UAAS endpoint", s.endpoint_host ?? "Not configured"],
    ["UAAS credentials", s.credentials_configured ? "Configured (never shown)" : "Not configured"],
    ["Connectivity", s.connectivity],
    ["Supported validator versions", s.supported_versions?.length ? s.supported_versions.join(", ") : "None configured"],
    ["Interface A (/uaas/invoke)", s.interface_a_enabled ? "Enabled, token protected" : "Disabled"],
    ["Execution evidence", <Link key="e" className="text-action underline" href="/evidence">Execution evidence workspace</Link>],
  ] : [];
  return (
    <>
      <PageHead title="Independent validation" />
      {s?.mode !== "real" && (
        <div className="mb-5 max-w-[78ch] rounded-[var(--radius-card)] border border-rule border-l-[6px] border-l-ink-3 bg-sheet px-6 py-5">
          <h2 className="text-xl font-semibold">Independent validation has not been performed.</h2>
          <p className="mt-2 text-sm text-ink-2">CreditGuard runs as a standalone underwriting application. Its reports are decision support
            for human review and carry no independently validated designation. UAAS validation is deferred by design: once UAAS is connected,
            it evaluates each report version from the execution evidence.</p>
        </div>
      )}
      <Card className="max-w-[78ch]">
        <CardHeader><CardTitle>Validator configuration</CardTitle></CardHeader>
        <CardContent>
          <dl className="grid grid-cols-[minmax(12rem,max-content)_1fr] gap-x-6 gap-y-2 text-sm">
            {rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-ink-2">{k}</dt><dd className="font-semibold">{v}</dd></div>)}
          </dl>
        </CardContent>
      </Card>
    </>
  );
}
