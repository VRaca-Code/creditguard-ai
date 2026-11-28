// Number formatting for a financial interface: fixed decimals, explicit units, never silent rounding of inputs.
export function ratio(v: number | string | null | undefined, digits = 2): string {
  if (v === null || v === undefined || v === "") return "n/a";
  const n = typeof v === "string" ? Number(v) : v;
  return Number.isFinite(n) ? `${n.toFixed(digits)}x` : "n/a";
}

export function percent(v: number | string | null | undefined, digits = 1): string {
  if (v === null || v === undefined || v === "") return "n/a";
  const n = typeof v === "string" ? Number(v) : v;
  return Number.isFinite(n) ? `${n.toFixed(digits)}%` : "n/a";
}

export function money(v: number | string | null | undefined, currency?: string | null): string {
  if (v === null || v === undefined || v === "") return "n/a";
  const n = typeof v === "string" ? Number(v) : v;
  if (!Number.isFinite(n)) return "n/a";
  const s = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 }).format(n);
  return currency ? `${currency} ${s}` : s;
}

export function words(id: string): string {
  return id.replace(/^__|__$/g, "").replace(/_/g, " ");
}

export function when(ts: number | string | null | undefined): string {
  if (ts === null || ts === undefined) return "";
  const d = typeof ts === "number" ? new Date(ts < 1e12 ? ts * 1000 : ts) : new Date(ts);
  return d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

export const NOT_PERFORMED = "Independent validation: Not performed.";

export function validationLabel(mode: string | undefined, performed: boolean): string {
  if (performed) return "Independently validated by UAAS";
  if (mode === "mock") return "Independent validation: Not performed (development mock checks only)";
  return NOT_PERFORMED;
}
