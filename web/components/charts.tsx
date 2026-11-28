"use client";
import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

/** Ratios against their policy thresholds. One series, one reference line per threshold. */
export function RatioChart({ data }: { data: { metric: string; value: number; threshold?: number | null }[] }) {
  return (
    <div className="h-64" role="img" aria-label="Financial ratios against policy thresholds">
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          <CartesianGrid vertical={false} stroke="#e7ebef" />
          <XAxis dataKey="metric" tick={{ fontSize: 12, fill: "#566272" }} />
          <YAxis tick={{ fontSize: 12, fill: "#566272" }} />
          <Tooltip formatter={(v: number) => v.toFixed(2)} />
          <Bar dataKey="value" name="Calculated" fill="#1d4e89" radius={[3, 3, 0, 0]} />
          {data.filter((d) => d.threshold != null).map((d) => (
            <ReferenceLine key={d.metric} y={d.threshold!} stroke="#a15c00" strokeDasharray="4 3" />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Base versus stressed values per scenario. */
export function StressChart({ rows, metric }: { rows: { scenario: string; base: number; stressed: number }[]; metric: string }) {
  return (
    <div className="h-64" role="img" aria-label={`${metric} under stress scenarios`}>
      <ResponsiveContainer>
        <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          <CartesianGrid vertical={false} stroke="#e7ebef" />
          <XAxis dataKey="scenario" tick={{ fontSize: 11, fill: "#566272" }} />
          <YAxis tick={{ fontSize: 12, fill: "#566272" }} />
          <Tooltip formatter={(v: number) => v.toFixed(2)} />
          <Legend />
          <Bar dataKey="base" name="Base" fill="#8592a3" />
          <Bar dataKey="stressed" name="Stressed" fill="#1d4e89" />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
