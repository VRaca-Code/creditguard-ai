"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { LogOut, ShieldHalf } from "lucide-react";
import { getToken, setToken } from "@/lib/api";
import { useConfig, useMe } from "@/lib/hooks";
import { NOT_PERFORMED } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { NAV } from "./nav";

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const me = useMe();
  const config = useConfig();
  useEffect(() => {
    if (!getToken() || (me.error && (me.error as any).status === 401)) router.replace("/sign-in");
  }, [me.error, router]);
  const c = config.data;
  const execution = c?.execution_mode === "live" ? "Live language model"
    : c?.execution_mode === "scripted" ? "Scripted test model" : "Deterministic stand-in, no live model";
  return (
    <div className="grid min-h-screen grid-cols-[240px_1fr]">
      <aside className="sticky top-0 flex h-screen flex-col bg-rail text-rail-ink">
        <div className="flex items-center gap-2 px-5 py-5">
          <ShieldHalf className="size-6" aria-hidden />
          <div>
            <div className="font-semibold text-white">CreditGuard AI</div>
            <div className="text-[11px] leading-tight">Intelligent Corporate Credit Underwriting Platform</div>
          </div>
        </div>
        <nav aria-label="Workspaces" className="flex-1 overflow-y-auto px-2">
          {NAV.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} aria-current={path.startsWith(href) ? "page" : undefined}
              className={cn("flex items-center gap-3 rounded px-3 py-2 text-sm hover:bg-rail-2 hover:text-white",
                            path.startsWith(href) && "bg-rail-2 font-semibold text-white")}>
              <Icon className="size-4" aria-hidden />{label}
            </Link>
          ))}
        </nav>
        <p className="px-5 py-4 text-[11px] leading-snug">Non-binding decision support for a human underwriter. All demonstration data is synthetic.</p>
      </aside>
      <div className="min-w-0">
        <header className="flex items-center justify-between gap-4 border-b border-rule bg-sheet px-6 py-2.5">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone={c?.execution_mode === "live" ? "action" : "neutral"}>{execution}</Badge>
            {c && <Badge>{c.orchestrator === "langgraph" ? "LangGraph" : "built-in orchestrator"}</Badge>}
            {c?.database && <Badge>{c.database === "postgresql" ? "PostgreSQL" : "SQLite (development)"}</Badge>}
          </div>
          <div className="flex items-center gap-3 text-sm">
            {me.data && <span>{me.data.name} <span className="text-ink-3">· {me.data.roles.join(", ").replace(/_/g, " ")}</span></span>}
            <button className="text-ink-2 hover:text-ink" aria-label="Sign out" onClick={() => { setToken(null); router.replace("/sign-in"); }}>
              <LogOut className="size-4" />
            </button>
          </div>
        </header>
        <div className="validation-band" role="note">
          {c?.validator_mode === "real" ? "UAAS is configured. Each report version states whether it was independently validated."
            : `${NOT_PERFORMED} Reports are human-reviewed decision support, not independently validated.`}
        </div>
        <main className="mx-auto max-w-[1280px] px-6 py-6">{children}</main>
      </div>
    </div>
  );
}

export function PageHead({ title, lede, children }: { title: string; lede?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {lede && <p className="mt-1 max-w-[72ch] text-sm text-ink-2">{lede}</p>}
      </div>
      {children}
    </div>
  );
}
