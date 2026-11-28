import * as React from "react";
import { cn } from "@/lib/utils";

const base = "w-full rounded-[var(--radius-card)] border border-rule bg-sheet px-3 py-2 text-sm text-ink placeholder:text-ink-3";
export const Input = ({ className, ...p }: React.InputHTMLAttributes<HTMLInputElement>) => <input className={cn(base, "h-9", className)} {...p} />;
export const Textarea = ({ className, ...p }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea className={cn(base, className)} {...p} />;
export const Select = ({ className, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) => <select className={cn(base, "h-9", className)} {...p} />;
export function Label({ className, ...p }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn("mb-1 block text-xs font-semibold text-ink-2", className)} {...p} />;
}
export function Alert({ tone = "neutral", className, ...p }: React.HTMLAttributes<HTMLDivElement> & { tone?: "neutral" | "warn" | "bad" }) {
  const t = { neutral: "border-rule bg-sheet text-ink-2", warn: "border-warn/40 bg-warn-bg text-warn", bad: "border-bad/40 bg-bad-bg text-bad" }[tone];
  return <div role={tone === "bad" ? "alert" : "status"} className={cn("rounded-[var(--radius-card)] border px-4 py-3 text-sm", t, className)} {...p} />;
}
export function Stat({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="rounded-[var(--radius-card)] border border-rule bg-sheet px-4 py-3">
      <div className="text-xs font-semibold text-ink-2">{label}</div>
      <div className="figure mt-1 text-2xl font-semibold text-ink">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-ink-3">{sub}</div>}
    </div>
  );
}
