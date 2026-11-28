"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useConfig, useMe } from "@/lib/hooks";
import { PageHead } from "@/components/shell/shell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function Settings() {
  const c = useConfig();
  const me = useMe();
  const policies = useQuery({ queryKey: ["policies"], queryFn: api.policies });
  const show = (o: Record<string, unknown>) => Object.entries(o).filter(([, v]) => typeof v !== "object" || v === null);
  return (
    <>
      <PageHead title="Settings" lede="How this deployment is configured. Secrets are never shown." />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card><CardHeader><CardTitle>Application</CardTitle></CardHeader><CardContent>
          <dl className="grid grid-cols-[14rem_1fr] gap-1 text-sm">{c.data && show(c.data).map(([k, v]) => (
            <div key={k} className="contents"><dt className="text-ink-2">{k.replace(/_/g, " ")}</dt><dd className="num">{String(v)}</dd></div>))}</dl>
        </CardContent></Card>
        <div className="grid content-start gap-5">
          <Card><CardHeader><CardTitle>Observability</CardTitle></CardHeader><CardContent className="text-sm">
            <p>LangSmith tracing: <strong>{c.data?.observability?.enabled ? `on (project ${c.data.observability.project})` : "off"}</strong></p>
            <p className="mt-1 text-ink-2">{c.data?.observability?.role}</p>
          </CardContent></Card>
          <Card><CardHeader><CardTitle>You</CardTitle></CardHeader><CardContent className="text-sm">
            <p>{me.data?.name} · {me.data?.org}</p><p className="text-ink-2">{me.data?.permissions.join(", ")}</p>
          </CardContent></Card>
          <Card><CardHeader><CardTitle>Credit policies</CardTitle></CardHeader><CardContent className="text-sm">
            <ul>{policies.data?.map((p: any) => <li key={`${p.policy_id}-${p.version}`}>{p.policy_id} v{p.version} · {p.status ?? (p.approved ? "approved" : "registered")}</li>)}</ul>
          </CardContent></Card>
        </div>
      </div>
    </>
  );
}
