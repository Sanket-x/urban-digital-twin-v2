import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, ErrorBar, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import clsx from "clsx";
import { api, type Table } from "../lib/api";
import { Card, Spinner } from "./ui";
import { pct } from "../lib/util";

const tt = { contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 } };
const ax = { stroke: "#64748b", fontSize: 11 };

function useTab(name: string) {
  return useQuery({ queryKey: ["table", name], queryFn: () => api.table(name), retry: false });
}

function Missing({ cmd }: { cmd: string }) {
  return <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4 text-sm text-slate-400">Not run yet: <code className="text-cyan-300">python cli.py experiment {cmd}</code></div>;
}

function Box({ title, children, note }: { title: string; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <Card className="space-y-3 p-5">
      <div className="text-sm font-semibold text-white">{title}</div>
      {children}
      {note && <div className="text-[11px] leading-relaxed text-slate-500">{note}</div>}
    </Card>
  );
}

function PairedBars({ t, filter, label, metric }: { t: Table; filter: (r: Record<string, any>) => boolean; label: (r: Record<string, any>) => string; metric?: string }) {
  const rows = t.rows.filter((r) => filter(r) && (!metric || r.metric === metric));
  const data = rows.map((r) => ({
    name: label(r), v: Number(r.mean_pct_change), wins: `${r.wins}/${r.n_pairs}`,
    err: [Math.abs(100 * (Number(r.mean_diff) - Number(r.diff_ci95_lo)) / Number(r.baseline_mean)), Math.abs(100 * (Number(r.diff_ci95_hi) - Number(r.mean_diff)) / Number(r.baseline_mean))],
  }));
  return (
    <ResponsiveContainer width="100%" height={Math.max(160, data.length * 34)}>
      <BarChart data={data} layout="vertical" margin={{ left: 30, right: 30 }}>
        <CartesianGrid stroke="rgba(148,163,184,0.08)" horizontal={false} />
        <XAxis type="number" {...ax} tickFormatter={(v) => `${v}%`} />
        <YAxis type="category" dataKey="name" {...ax} width={150} />
        <Tooltip {...tt} formatter={(v: number, _n, p: any) => [`${pct(v)} (better on ${p.payload.wins} seeds)`, "mean change"]} />
        <ReferenceLine x={0} stroke="#94a3b8" />
        <Bar dataKey="v" radius={[4, 4, 4, 4]}>
          {data.map((d, i) => <Cell key={i} fill={d.v < 0 ? "#34d399" : "#f43f5e"} />)}
          <ErrorBar dataKey="err" width={4} stroke="#e2e8f0" direction="x" />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function Horizons() {
  const t = useTab("E1b_multi_horizon.csv");
  if (t.isLoading) return <Spinner />;
  if (!t.data) return <Missing cmd="multi-horizon" />;
  const hs = [...new Set(t.data.rows.map((r) => Number(r.horizon_min)))].sort((a, b) => a - b);
  const data = hs.map((h) => {
    const o: Record<string, number> = { h };
    t.data!.rows.filter((r) => Number(r.horizon_min) === h).forEach((r) => (o[String(r.model)] = Number(r.mae)));
    return o;
  });
  const jam = t.data.rows.filter((r) => r.jam_recall != null && r.jam_recall !== "");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Box title="Forecast error by horizon (held-out runs, MAE of the speed ratio)"
        note="Target: mean speed ratio in the 5 minutes ending h minutes ahead. All horizons are scored on the same test rows. Result: the ML model beats 'no change' at every horizon, but from 15 minutes on it is no better than the historical average on average error; its advantage is catching more jams.">
        <ResponsiveContainer width="100%" height={230}>
          <LineChart data={data} margin={{ left: -10, right: 10 }}>
            <CartesianGrid stroke="rgba(148,163,184,0.08)" />
            <XAxis dataKey="h" {...ax} tickFormatter={(v) => `${v} min`} />
            <YAxis {...ax} />
            <Tooltip {...tt} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Line dataKey="persistence" stroke="#94a3b8" strokeWidth={2} />
            <Line dataKey="historical" stroke="#fbbf24" strokeWidth={2} />
            <Line dataKey="hist_gbm" name="ML (gradient boosting)" stroke="#a78bfa" strokeWidth={3} />
          </LineChart>
        </ResponsiveContainer>
      </Box>
      <Box title="Early warning: does the model catch jams (speed ratio < 0.4)?">
        <table className="w-full text-left text-xs">
          <thead className="text-slate-500"><tr><th>horizon</th><th>model</th><th>recall</th><th>precision</th></tr></thead>
          <tbody>
            {jam.map((r, i) => (
              <tr key={i} className="border-t border-white/5 text-slate-300">
                <td className="py-1">{String(r.horizon_min)} min</td><td>{String(r.model)}</td>
                <td>{(Number(r.jam_recall) * 100).toFixed(0)}%</td><td>{(Number(r.jam_precision) * 100).toFixed(0)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Box>
    </div>
  );
}

function Sensors() {
  const t = useTab("E6_sensor_study.csv");
  if (t.isLoading) return <Spinner />;
  if (!t.data) return <Missing cmd="sensors" />;
  const ks = [...new Set(t.data.rows.map((r) => Number(r.sensors)))].sort((a, b) => a - b);
  const data = ks.map((k) => {
    const o: Record<string, number> = { k };
    t.data!.rows.filter((r) => Number(r.sensors) === k).forEach((r) => {
      o[String(r.strategy)] = Number(r.mae_twin);
      o.no_sensor = Number(r.mae_no_sensor);
      o.nearest = Math.min(o.nearest ?? Infinity, Number(r.mae_nearest_sensor));
    });
    return o;
  });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Box title="Shadow twin: error reconstructing every road's speed from K sensors (held-out runs)"
        note="The E1 simulations play 'reality'; the twin only sees the K sensor roads and estimates all others. Lower is better. Result (negative): the twin is no better than 'no sensors' (each road's usual speed, grey), because the synthetic days repeat the same pattern and jams form on the same roads. Valuing sensors needs real day-to-day variation.">
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={data} margin={{ left: -10, right: 10 }}>
            <CartesianGrid stroke="rgba(148,163,184,0.08)" />
            <XAxis dataKey="k" {...ax} tickFormatter={(v) => `${v}`} label={{ value: "sensors", position: "insideBottomRight", offset: -2, fill: "#64748b", fontSize: 10 }} />
            <YAxis {...ax} />
            <Tooltip {...tt} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Line dataKey="no_sensor" name="no sensors (usual speed)" stroke="#64748b" strokeDasharray="5 5" dot={false} />
            <Line dataKey="nearest" name="copy nearest sensor (best)" stroke="#f43f5e" strokeDasharray="2 4" dot={false} />
            <Line dataKey="random" stroke="#fbbf24" strokeWidth={2} />
            <Line dataKey="busiest" name="busiest roads" stroke="#22d3ee" strokeWidth={2} />
            <Line dataKey="coverage" name="greedy coverage" stroke="#a78bfa" strokeWidth={3} />
          </LineChart>
        </ResponsiveContainer>
      </Box>
      <Box title="Jams found (speed ratio < 0.4): twin vs no sensors">
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={t.data.rows.map((r) => ({ name: `${r.sensors} · ${r.strategy}`, recall: Math.round(Number(r.jam_recall) * 100), base: Math.round(Number(r.jam_recall_no_sensor ?? 0) * 100) }))} margin={{ left: -10 }}>
            <XAxis dataKey="name" {...ax} interval={0} angle={-40} textAnchor="end" height={70} />
            <YAxis {...ax} unit="%" />
            <Tooltip {...tt} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey="base" name="no sensors" fill="#64748b" radius={[4, 4, 0, 0]} />
            <Bar dataKey="recall" name="twin" fill="#a78bfa" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </Box>
    </div>
  );
}

function MaxPressure() {
  const t = useTab("E4_max_pressure_paired.csv");
  const tune = useTab("E4_max_pressure_tuning.csv");
  if (t.isLoading) return <Spinner />;
  if (!t.data) return <Missing cmd="max-pressure" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Box title="Signal control vs the default fixed plan (10 held-out seeds, objective J)"
        note="Max-pressure settings were chosen on training seeds 1-3 (36 settings). It helps at medium demand on every seed but gridlocked on one peak seed, so its peak mean is worse: like the CEM optimiser, a controller tuned on few seeds can fail. Actuated control remains the most robust.">
        <PairedBars t={t.data} filter={() => true} label={(r) => `${r.arm} · ${r.demand_level}`} />
      </Box>
      <Box title="Tuning on training seeds (best 8 of 36 settings, peak)">
        {tune.data && (
          <table className="w-full text-left text-xs">
            <thead className="text-slate-500"><tr><th>setting</th><th>mean J</th><th>teleports</th></tr></thead>
            <tbody>
              {tune.data.rows.slice(0, 8).map((r, i) => (
                <tr key={i} className={clsx("border-t border-white/5", i === 0 ? "text-emerald-300" : "text-slate-300")}>
                  <td className="py-1 font-mono">{String(r.signal_plan)}</td><td>{Number(r.mean_objective).toFixed(1)}</td><td>{String(r.teleports)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Box>
    </div>
  );
}

function Ambulance() {
  const t = useTab("E5_ambulance_paired.csv");
  if (t.isLoading) return <Spinner />;
  if (!t.data) return <Missing cmd="ambulance" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Box title="Ambulance travel time with a green corridor (peak, 10 seeds per hospital trip)"
        note="Signals on the ambulance's route turn green for its whole approach (max 45 s hold). Version 1 of this logic only greened the ambulance's own movement and caused deadlocks behind turning traffic; that defect was found by this experiment and fixed (see docs).">
        <PairedBars t={t.data} filter={() => true} metric="ambulance_travel_time_s" label={(r) => String(r.hospital).slice(0, 26)} />
      </Box>
      <Box title="Effect on all other traffic (total delay)">
        <PairedBars t={t.data} filter={() => true} metric="total_delay_veh_h" label={(r) => String(r.hospital).slice(0, 26)} />
      </Box>
    </div>
  );
}

function Weather() {
  const t = useTab("E7_weather_paired.csv");
  const [metric, setMetric] = useState("total_delay_veh_h");
  if (t.isLoading) return <Spinner />;
  if (!t.data) return <Missing cmd="weather" />;
  return (
    <Box title="Weather vs clear conditions (10 held-out seeds, paired)"
      note="Published capacity and free-flow-speed reductions (HCM 2010 Exhibit 10-15; FHWA / SHRP 2-L08) calibrated into the driver model on a test signal. These factors come from US freeways and are an approximation for Indian urban roads.">
      <div className="flex gap-2 text-xs">
        {["total_delay_veh_h", "mean_travel_time_s", "co2_kg"].map((m) => (
          <button key={m} onClick={() => setMetric(m)} className={clsx("rounded-full border px-2 py-0.5", metric === m ? "border-cyan-400/50 text-cyan-200" : "border-white/10 text-slate-400")}>{m.replace(/_/g, " ")}</button>
        ))}
      </div>
      <PairedBars t={t.data} filter={(r) => Number.isFinite(Number(r.mean_pct_change))} metric={metric} label={(r) => `${String(r.arm).replace("_", " ")} · ${r.demand_level}`} />
    </Box>
  );
}

function Overload() {
  const t = useTab("E8_detour_overload_summary.csv");
  if (t.isLoading) return <Spinner />;
  if (!t.data) return <Missing cmd="detour-overload" />;
  const sites = [...new Set(t.data.rows.map((r) => `${r.site} · ${r.demand_level}`))];
  const data = [0, 0.25, 0.5, 0.75, 1].map((s) => {
    const o: Record<string, number> = { share: s * 100 };
    t.data!.rows.filter((r) => Number(r.share) === s).forEach((r) => (o[`${r.site} · ${r.demand_level}`] = Number(r.mean)));
    return o;
  });
  const colors = ["#22d3ee", "#a78bfa", "#f472b6", "#34d399", "#fbbf24", "#f43f5e"];
  return (
    <Box title="What if everyone takes the detour? Total delay vs share of drivers sent to the best detour (10 seeds)"
      note="0 % = drivers find their own way on arrival (the E3 'none' arm).">
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={data} margin={{ left: -6, right: 10 }}>
          <CartesianGrid stroke="rgba(148,163,184,0.08)" />
          <XAxis dataKey="share" {...ax} tickFormatter={(v) => `${v}%`} />
          <YAxis {...ax} scale="log" domain={["auto", "auto"]} />
          <Tooltip {...tt} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          {sites.map((s, i) => <Line key={s} dataKey={s} stroke={colors[i % colors.length]} strokeWidth={2} />)}
        </LineChart>
      </ResponsiveContainer>
    </Box>
  );
}

function Policies() {
  const t = useTab("E9_policies_paired.csv");
  const sweep = useTab("E0b_mixed_sweep_summary.csv");
  if (t.isLoading) return <Spinner />;
  const delay = sweep.data?.rows.filter((r) => r.metric === "total_delay_veh_h").map((r) => ({ vph: Number(r.vehicles_per_hour), delay: Number(r.mean), br: Number(r.breakdown_runs) })) ?? [];
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {t.data ? (
        <Box title="Demand policies, peak hour with mixed traffic (10 seeds)"
          note="Odd-even removes 30 % of private-car trips; bus shift moves 20 % of car trips to buses (assumed 1.6 persons per car, 40 per bus). Effects on travel are simulated; compliance and mode shift are assumptions.">
          <PairedBars t={t.data} filter={(r) => Number.isFinite(Number(r.mean_pct_change))} label={(r) => `${String(r.arm).replace(/_/g, " ")} · ${String(r.metric).replace(/_/g, " ").replace(" veh h", "")}`} />
        </Box>
      ) : <Missing cmd="policies" />}
      {delay.length > 0 && (
        <Box title="Mixed-traffic calibration (E0b): delay vs demand, breakdowns out of 10 seeds"
          note="Same rule as the car-only peak: the peak rate is set about 10 % below the first demand level with breakdowns (>= 10 teleports): 3,600 veh/h.">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={delay} margin={{ left: -6 }}>
              <XAxis dataKey="vph" {...ax} />
              <YAxis {...ax} scale="log" domain={[10, "auto"]} />
              <Tooltip {...tt} formatter={(v: number, n: string, p: any) => [n === "delay" ? `${v.toFixed(0)} veh·h (${p.payload.br}/10 breakdowns)` : v, n]} />
              <Bar dataKey="delay" radius={[4, 4, 0, 0]}>{delay.map((d, i) => <Cell key={i} fill={d.br > 0 ? "#f43f5e" : "#34d399"} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
        </Box>
      )}
    </div>
  );
}

const TABS = [
  { id: "horizons", label: "Forecast 15/30 min (E1b)", el: Horizons },
  { id: "sensors", label: "Shadow twin & sensors (E6)", el: Sensors },
  { id: "mp", label: "Max-pressure signals (E4)", el: MaxPressure },
  { id: "amb", label: "Ambulance corridor (E5)", el: Ambulance },
  { id: "weather", label: "Weather (E7)", el: Weather },
  { id: "overload", label: "Detour overload (E8)", el: Overload },
  { id: "policy", label: "Policies & mixed traffic (E9, E0b)", el: Policies },
];

export default function EvidenceV2() {
  const [tab, setTab] = useState("horizons");
  const T = TABS.find((x) => x.id === tab)!.el;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5">
        {TABS.map((x) => (
          <button key={x.id} onClick={() => setTab(x.id)}
            className={clsx("rounded-full border px-3 py-1 text-xs font-semibold", tab === x.id ? "border-violet-400/60 bg-violet-400/15 text-violet-100" : "border-white/10 text-slate-400 hover:text-white")}>
            {x.label}
          </button>
        ))}
      </div>
      <T />
    </div>
  );
}
