// Small SVG charts drawn from real API data. No values are invented: a missing value draws no bar and says so.
import React from "react";

export interface Bar { label: string; value: number | null; tone?: "ok" | "warn" | "bad" | "plain"; note?: string }

export function HBarChart({ bars, unit = "", threshold, thresholdLabel, title }:
  { bars: Bar[]; unit?: string; threshold?: number | null; thresholdLabel?: string; title: string }) {
  const max = Math.max(1e-9, ...bars.map((b) => b.value ?? 0), threshold ?? 0) * 1.1;
  const rowH = 30, labelW = 170, width = 540, plotW = width - labelW - 70;
  const h = bars.length * rowH + 28;
  const x = (v: number) => labelW + (v / max) * plotW;
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${width} ${h}`} role="img" aria-label={title} width="100%">
        {bars.map((b, i) => (
          <g key={b.label} transform={`translate(0 ${i * rowH + 6})`}>
            <text x={labelW - 8} y={16} textAnchor="end" className="chart-label">{b.label}</text>
            {b.value === null ? (
              <text x={labelW + 4} y={16} className="chart-missing">{b.note ?? "not available"}</text>
            ) : (
              <>
                <rect x={labelW} y={4} width={Math.max(1, x(b.value) - labelW)} height={18} rx={2}
                  className={`bar bar-${b.tone ?? "plain"}`} />
                <text x={x(b.value) + 6} y={17} className="chart-value">{fmt(b.value)}{unit}</text>
              </>
            )}
          </g>
        ))}
        {threshold != null && (
          <g>
            <line x1={x(threshold)} x2={x(threshold)} y1={0} y2={h - 18} className="threshold" />
            <text x={x(threshold)} y={h - 4} textAnchor="middle" className="chart-label">
              {thresholdLabel ?? "threshold"} {fmt(threshold)}{unit}
            </text>
          </g>
        )}
      </svg>
      <figcaption className="sr-only">{title}</figcaption>
    </figure>
  );
}

export function GroupedBars({ groups, series, title, threshold, unit = "" }:
  { groups: { label: string; values: (number | null)[] }[]; series: string[]; title: string; threshold?: number | null; unit?: string }) {
  const all = groups.flatMap((g) => g.values.filter((v): v is number => v !== null));
  const max = Math.max(1e-9, ...all, threshold ?? 0) * 1.15;
  const min = Math.min(0, ...all) * 1.15;            // negative values (for example negative cash flow) draw below zero
  const width = 1000, height = 280, padL = 48, padR = 16, padT = 24, padB = 40;
  const gw = (width - padL - padR) / Math.max(1, groups.length);
  const bw = Math.min(44, (gw - 24) / series.length);
  const y = (v: number) => padT + ((max - v) / (max - min)) * (height - padT - padB);
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title} width="100%">
        <line x1={padL} x2={width - padR} y1={y(0)} y2={y(0)} className="axis" />
        {threshold != null && (
          <g>
            <line x1={padL} x2={width - padR} y1={y(threshold)} y2={y(threshold)} className="threshold" />
          </g>
        )}
        {groups.map((g, gi) => (
          <g key={g.label} transform={`translate(${padL + gi * gw + (gw - series.length * bw) / 2} 0)`}>
            {g.values.map((v, si) => v === null ? (
              <text key={si} x={si * bw + bw / 2} y={y(0) - 4} textAnchor="middle" className="chart-missing">n/a</text>
            ) : (
              <g key={si}>
                <rect x={si * bw} y={Math.min(y(v), y(0))} width={bw - 4} height={Math.max(1, Math.abs(y(v) - y(0)))} className={`bar bar-s${si}`} />
                <text x={si * bw + (bw - 4) / 2} y={v >= 0 ? y(v) - 5 : y(v) + 14} textAnchor="middle" className="chart-value">{fmt(v)}</text>
              </g>
            ))}
            <text x={(series.length * bw) / 2} y={height - 12} textAnchor="middle" className="chart-label">{g.label}</text>
          </g>
        ))}
      </svg>
      <figcaption className="legend">
        {series.map((s, i) => <span key={s}><i className={`swatch bar-s${i}`} />{s}</span>)}
        {threshold != null && <span><i className="swatch swatch-threshold" />dashed line: policy minimum {fmt(threshold)}{unit}</span>}
      </figcaption>
    </figure>
  );
}

export function fmt(v: number): string {
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(2)}m`;
  if (Math.abs(v) >= 1e3) return `${(v / 1e3).toFixed(1)}k`;
  return Number.isInteger(v) ? String(v) : v.toFixed(2);
}

export function Stat({ label, value, tone, hint }: { label: string; value: React.ReactNode; tone?: "ok" | "warn" | "bad"; hint?: string }) {
  return (
    <div className={`stat ${tone ? `stat-${tone}` : ""}`}>
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}
