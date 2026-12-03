import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import clsx from "clsx";
import type { CompareRow, TimeSeries } from "../lib/api";
import { fmtNum, pct } from "../lib/util";

const axis = { stroke: "#64748b", fontSize: 11 };
const tooltipStyle = {
  contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 },
  labelStyle: { color: "#94a3b8" },
};

export function LiveSeries({ ts, time, height = 170 }: { ts: TimeSeries; time: number; height?: number }) {
  const data = ts.time.map((t, i) => ({ min: t / 60, running: ts.running[i], halting: ts.halting[i] }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ top: 6, right: 6, bottom: 0, left: -18 }}>
        <defs>
          <linearGradient id="gRun" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.5} />
            <stop offset="100%" stopColor="#22d3ee" stopOpacity={0} />
          </linearGradient>
          <linearGradient id="gHalt" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#f43f5e" stopOpacity={0.55} />
            <stop offset="100%" stopColor="#f43f5e" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
        <XAxis dataKey="min" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(v) => `${Math.round(v)}′`} {...axis} />
        <YAxis {...axis} />
        <Tooltip {...tooltipStyle} labelFormatter={(v) => `minute ${Number(v).toFixed(1)}`} formatter={(v: number, n) => [fmtNum(v, 0), n]} />
        <Area type="monotone" dataKey="running" name="vehicles in network" stroke="#22d3ee" fill="url(#gRun)" strokeWidth={2} isAnimationActive={false} />
        <Area type="monotone" dataKey="halting" name="halting (queued)" stroke="#f43f5e" fill="url(#gHalt)" strokeWidth={2} isAnimationActive={false} />
        <ReferenceLine x={time / 60} stroke="#a78bfa" strokeWidth={2} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function DualSeries({
  a,
  b,
  labels,
  field = "halting",
  time,
  height = 200,
}: {
  a: TimeSeries;
  b: TimeSeries;
  labels: [string, string];
  field?: "halting" | "running";
  time?: number;
  height?: number;
}) {
  const n = Math.max(a.time.length, b.time.length);
  const data = Array.from({ length: n }, (_, i) => ({
    min: (a.time[i] ?? b.time[i]) / 60,
    A: a[field][i] ?? null,
    B: b[field][i] ?? null,
  }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -14 }}>
        <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
        <XAxis dataKey="min" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(v) => `${Math.round(v)}′`} {...axis} />
        <YAxis {...axis} />
        <Tooltip {...tooltipStyle} labelFormatter={(v) => `minute ${Number(v).toFixed(1)}`} formatter={(v: number) => fmtNum(v, 0)} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Line type="monotone" dataKey="A" name={labels[0]} stroke="#64748b" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line type="monotone" dataKey="B" name={labels[1]} stroke="#22d3ee" strokeWidth={2.4} dot={false} isAnimationActive={false} />
        {time !== undefined && <ReferenceLine x={time / 60} stroke="#a78bfa" strokeWidth={2} />}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function DeltaTable({ rows }: { rows: CompareRow[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[11px] uppercase tracking-wider text-slate-500">
            <th className="py-2 pr-3">Metric</th>
            <th className="py-2 pr-3 text-right">Baseline</th>
            <th className="py-2 pr-3 text-right">Scenario</th>
            <th className="py-2 pr-3 text-right">Change</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className="border-t border-white/5">
              <td className="py-2 pr-3 text-slate-300">
                {r.metric} <span className="text-xs text-slate-500">({r.unit})</span>
              </td>
              <td className="py-2 pr-3 text-right font-mono text-slate-400">{fmtNum(r.baseline)}</td>
              <td className="py-2 pr-3 text-right font-mono text-white">{fmtNum(r.scenario)}</td>
              <td
                className={clsx(
                  "py-2 pr-3 text-right font-mono font-semibold",
                  r.improved === null ? "text-slate-500" : r.improved ? "text-emerald-400" : "text-rose-400",
                )}
              >
                {pct(r.pct_change)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
