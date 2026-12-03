import { useMemo, useState } from "react";
import EvidenceV2 from "../components/EvidenceV2";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ErrorBar,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { BrainCircuit, Siren, TrafficCone } from "lucide-react";
import { api, forecastAvailable, networkId, STATIC, type Table } from "../lib/api";
import { useCity } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import { Badge, Card, ErrorBox, Kpi, ProvenanceNote, SectionTitle, Segmented, Spinner } from "../components/ui";
import { fmtNum } from "../lib/util";

const axis = { stroke: "#64748b", fontSize: 11 };
const tip = {
  contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 },
  labelStyle: { color: "#94a3b8" },
};
const ARM_COLORS: Record<string, string> = {
  default: "#64748b",
  webster: "#fbbf24",
  actuated: "#34d399",
  cem_peak: "#f43f5e",
  cem_robust_peak: "#a78bfa",
  none: "#64748b",
  broadcast: "#fbbf24",
  dynamic: "#22d3ee",
  predictive: "#a78bfa",
  site_tuned: "#34d399",
};

function useTable(name: string) {
  return useQuery<Table>({ queryKey: ["tbl", name], queryFn: () => api.table(name), retry: 0 });
}

function SmallTable({ t, cols, digits = 2 }: { t: Table; cols: string[]; digits?: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-left uppercase tracking-wider text-slate-500">
            {cols.map((c) => (
              <th key={c} className="whitespace-nowrap py-2 pr-3">{c.replace(/_/g, " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {t.rows.map((r, i) => (
            <tr key={i} className="border-t border-white/5">
              {cols.map((c) => {
                const v = r[c];
                const good = c === "mean_diff" && typeof v === "number" ? v < 0 : null;
                return (
                  <td key={c} className={`whitespace-nowrap py-1.5 pr-3 font-mono ${good === null ? "text-slate-300" : good ? "text-emerald-400" : "text-rose-400"}`}>
                    {typeof v === "number" ? fmtNum(v, digits) : String(v ?? "–")}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------------------------------------------------------- forecasting */
function Forecasting() {
  const nid = networkId();       // models are trained per city
  const rep = useQuery({ queryKey: ["ml", nid], queryFn: () => api.mlReport(nid), retry: 0 });
  const geom = useQuery({ queryKey: ["geom", nid], queryFn: () => api.geometry(nid) });
  const tests = useQuery({ queryKey: ["runs", "E1 ml-test", nid], queryFn: () => api.runs({ q: "E1 ml-test", limit: 20, network_id: nid }) });
  const horizons = useQuery<Table>({ queryKey: ["tbl", "E1b_multi_horizon.csv", nid], queryFn: () => api.table("E1b_multi_horizon.csv", nid), retry: 0 });
  const zoom = nid === "greater_noida" ? 13.2 : 14.6;
  const [run, setRun] = useState<string | null>(null);
  const [t, setT] = useState(1800);
  // the static demo has forecasts for one showcase run only, not for the E1 test runs
  const choices = (tests.data?.runs ?? []).filter((r) => forecastAvailable(r.name, 300));
  const tMax = STATIC ? 3600 : 3900;
  const runId = run ?? choices.find((r) => r.incident_edges)?.run_id ?? choices[0]?.run_id ?? null;
  const fc = useQuery({ queryKey: ["fc", runId, t], queryFn: () => api.forecast(runId!, t), enabled: !!runId, placeholderData: (p) => p });
  const maps = useMemo(() => {
    if (!fc.data) return null;
    const p: Record<string, number> = {};
    const a: Record<string, number> = {};
    fc.data.edges.forEach((e, i) => {
      p[e] = fc.data!.pred[i];
      a[e] = fc.data!.actual[i];
    });
    return { p, a };
  }, [fc.data]);

  if (rep.error) return <ErrorBox error={nid === "greater_noida" ? "Model not trained yet: run `python cli.py experiment ml`." : "No model trained for this city yet: run `python scripts/madrid_ml.py roads ml`."} />;
  if (!rep.data) return <Spinner label="loading model report" />;
  const r = rep.data;
  const best = r.best_model as string;
  const models = ["persistence", "historical", "ridge", "random_forest", "hist_gbm"];
  const bars = models.map((m) => ({ model: m.replace("_", " "), all: r.test[m].mae, changing: r.test[m].mae_changing, key: m }));
  const imp = (r.importance as { feature: string; importance: number }[]).slice(0, 10).reverse();

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label={`${best.replace("_", " ")} MAE`} value={r.test[best].mae.toFixed(3)} tone="cyan" hint="held-out test runs" />
        <Kpi label="persistence MAE" value={r.test.persistence.mae.toFixed(3)} tone="red" delta={{ text: `model ${(100 * (r.test[best].mae / r.test.persistence.mae - 1)).toFixed(0)}%`, good: true }} />
        <Kpi label="historical MAE" value={r.test.historical.mae.toFixed(3)} tone="amber" delta={{ text: `model ${(100 * (r.test[best].mae / r.test.historical.mae - 1)).toFixed(0)}%`, good: true }} />
        <Kpi label="80% interval coverage" value={`${(r.interval.coverage * 100).toFixed(1)}%`} tone="green" hint="calibration of the uncertainty band" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Test error by model (lower is better)</div>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={bars} margin={{ left: -10, right: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
              <XAxis dataKey="model" {...axis} />
              <YAxis {...axis} />
              <Tooltip {...tip} formatter={(v: number) => v.toFixed(4)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="all" name="all rows" radius={[6, 6, 0, 0]}>
                {bars.map((b) => (
                  <Cell key={b.key} fill={b.key === best ? "#22d3ee" : "#334155"} />
                ))}
              </Bar>
              <Bar dataKey="changing" name="rows where speed changes ≥0.1" fill="#a78bfa" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">What the model relies on (permutation importance)</div>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={imp} layout="vertical" margin={{ left: 40, right: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" horizontal={false} />
              <XAxis type="number" {...axis} />
              <YAxis type="category" dataKey="feature" {...axis} width={110} />
              <Tooltip {...tip} formatter={(v: number) => v.toFixed(4)} />
              <Bar dataKey="importance" fill="url(#impg)" radius={[0, 6, 6, 0]} />
              <defs>
                <linearGradient id="impg" x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0" stopColor="#22d3ee" />
                  <stop offset="1" stopColor="#a78bfa" />
                </linearGradient>
              </defs>
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-white">
              Forecast explorer · {STATIC ? "showcase closure run (not a training run)" : "held-out test run"}
            </div>
            <div className="text-xs text-slate-400">Left: <b>ML prediction</b> of mean relative speed over the next 5 min. Right: what the <b>simulation</b> then produced.</div>
          </div>
          <div className="flex items-center gap-3">
            <select aria-label={STATIC ? "Showcase run" : "Held-out test run"} value={runId ?? ""} onChange={(e) => setRun(e.target.value)} className="rounded-lg border border-white/10 bg-ink-950/80 px-2 py-1.5 text-xs">
              {choices.map((x) => (
                <option key={x.run_id} value={x.run_id}>
                  {x.name} · {x.vehicles_per_hour} veh/h{x.incident_edges ? " · closure" : ""}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="mb-3 flex items-center gap-3 text-xs text-slate-400">
          forecast issued at minute <b className="font-mono text-white">{Math.round(t / 60)}</b>
          <input type="range" aria-label="Forecast issued at minute" className="slider flex-1" min={300} max={tMax} step={60} value={Math.min(t, tMax)} onChange={(e) => setT(Number(e.target.value))} />
          {fc.data && (
            <span>
              snapshot MAE · model <b className="font-mono text-neon-cyan">{fmtNum(fc.data.mae_model, 3)}</b> · persistence <b className="font-mono text-rose-300">{fmtNum(fc.data.mae_persistence, 3)}</b>
            </span>
          )}
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          {geom.data && maps ? (
            <>
              <TwinMap className="h-80 rounded-xl" geometry={geom.data} valueOverride={maps.p} toggles={{ congestion: true, trails: false, vehicles: false, signals: false, heat: false }} label="ML PREDICTION · next 5 min" pitch={30} zoom={zoom} />
              <TwinMap className="h-80 rounded-xl" geometry={geom.data} valueOverride={maps.a} toggles={{ congestion: true, trails: false, vehicles: false, signals: false, heat: false }} label="SIMULATED OUTCOME · next 5 min" pitch={30} zoom={zoom} />
            </>
          ) : fc.error && !fc.data ? (
            <div className="md:col-span-2">
              <ErrorBox error={fc.error} />
            </div>
          ) : (
            <Spinner label="computing forecast" />
          )}
        </div>
      </Card>
      {nid !== "greater_noida" && <CitySensors nid={nid} />}
      {horizons.data && (
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Longer horizons (E1b): error 5, 15 and 30 min ahead, same held-out rows</div>
          <SmallTable t={horizons.data} cols={horizons.data.columns.filter((c) => ["horizon_min", "model", "mae", "jam_recall", "jam_precision"].includes(c))} digits={3} />
        </Card>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- signals */
function Signals() {
  const runs = useTable("E2_signal_runs.csv");
  const paired = useTable("E2_signal_paired.csv");
  const hist = useTable("E2_cem_history_peak.csv");
  const histR = useTable("E2_cem_history_cem_robust_peak.csv");
  const pairedB = useTable("E2b_signal_paired.csv");
  const runsB = useTable("E2b_signal_runs.csv");
  const [which, setWhich] = useState<"E2" | "E2b">("E2");
  const src = which === "E2" ? runs.data : runsB.data;
  const plans = useMemo(() => Array.from(new Set((src?.rows ?? []).map((r) => String(r.signal_plan)))), [src]);
  const dots = useMemo(
    () =>
      (src?.rows ?? [])
        .filter((r) => r.demand_level === "peak")
        .map((r) => ({ x: plans.indexOf(String(r.signal_plan)) + (Number(r.seed) % 10) * 0.035 - 0.16, y: Number(r.objective), plan: String(r.signal_plan), seed: r.seed })),
    [src, plans],
  );
  const conv = (hist.data?.rows ?? []).map((r, i) => ({
    it: Number(r.iteration),
    best: Number(r.best_so_far),
    mean: Number(r.iter_mean),
    robust: histR.data?.rows[i] ? Number(histR.data.rows[i].best_so_far) : undefined,
  }));
  return (
    <div className="space-y-4">
      <Card className="grid gap-4 p-5 md:grid-cols-3">
        <div>
          <Badge tone="violet">Decision variables · 31</Badge>
          <p className="mt-2 text-sm text-slate-400">Common cycle (40–150 s), one offset per signal, one split weight per green phase.</p>
        </div>
        <div>
          <Badge tone="cyan">Constraints · always satisfied</Badge>
          <p className="mt-2 text-sm text-slate-400">Green ≥ 7 s · yellow and all-red unchanged · phases sum to the cycle · 0 ≤ offset &lt; cycle.</p>
        </div>
        <div>
          <Badge tone="amber">Objective · minimise</Badge>
          <p className="mt-2 text-sm text-slate-400">J = total delay (veh·h) + 300 s per teleport, averaged over training seeds at peak demand. Cross-Entropy Method, 384 simulations.</p>
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="text-sm font-semibold text-white">Peak hour · one dot per held-out seed</div>
            <Segmented options={[{ value: "E2", label: "E2 · seeds 11–20" }, { value: "E2b", label: "E2b · fresh 21–30" }]} value={which} onChange={(v) => setWhich(v as "E2" | "E2b")} />
          </div>
          {src ? (
            <ResponsiveContainer width="100%" height={280}>
              <ScatterChart margin={{ left: -6, right: 8 }}>
                <CartesianGrid stroke="rgba(148,163,184,0.08)" />
                <XAxis type="number" dataKey="x" domain={[-0.5, plans.length - 0.5]} ticks={plans.map((_, i) => i)} tickFormatter={(i) => plans[i] ?? ""} {...axis} />
                <YAxis type="number" dataKey="y" scale="log" domain={[(lo: number) => lo * 0.85, (hi: number) => hi * 1.25]} allowDataOverflow tickFormatter={(v: number) => String(Math.round(v))} {...axis} name="J" />
                <ZAxis range={[60, 60]} />
                <Tooltip {...tip} formatter={(v: number, n) => (n === "J" ? `${v.toFixed(1)} veh·h` : v)} />
                {plans.map((p) => (
                  <Scatter key={p} data={dots.filter((d) => d.plan === p)} fill={ARM_COLORS[p] ?? "#94a3b8"} name={p} />
                ))}
              </ScatterChart>
            </ResponsiveContainer>
          ) : (
            <div className="text-sm text-slate-500">{which === "E2b" ? "E2b not run yet (python cli.py experiment signals-robust)" : "run python cli.py experiment signals"}</div>
          )}
          <p className="mt-2 text-xs text-slate-400">Log scale. The original CEM plan beats the default on most seeds but <b className="text-rose-300">gridlocks on some</b>. Classical actuated control is consistently best.</p>
        </Card>
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Optimiser convergence (training seeds)</div>
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={conv} margin={{ left: -6, right: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" />
              <XAxis dataKey="it" {...axis} />
              <YAxis {...axis} />
              <Tooltip {...tip} formatter={(v: number) => v?.toFixed(1)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line dataKey="mean" name="population mean" stroke="#64748b" dot={false} strokeWidth={2} />
              <Line dataKey="best" name="best so far (CEM)" stroke="#f43f5e" strokeWidth={2.5} />
              {histR.data && <Line dataKey="robust" name="best so far (robust CEM, other objective)" stroke="#a78bfa" strokeWidth={2.5} />}
            </LineChart>
          </ResponsiveContainer>
        </Card>
      </div>
      {paired.data && (
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">E2 · paired differences on held-out seeds (J, veh·h; negative = better)</div>
          <SmallTable t={paired.data} cols={["demand_level", "baseline", "arm", "baseline_mean", "arm_mean", "mean_diff", "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "wins", "losses"]} />
        </Card>
      )}
      {pairedB.data && (
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">E2b · robust CEM (post-hoc) on fresh seeds 21–30</div>
          <SmallTable t={pairedB.data} cols={["demand_level", "baseline", "arm", "baseline_mean", "arm_mean", "mean_diff", "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "wins", "losses"]} />
        </Card>
      )}
    </div>
  );
}

/* --------------------------------------------------------------- incidents */
function Incidents() {
  const summary = useTable("E3_incident_summary.csv");
  const paired = useTable("E3_incident_paired.csv");
  const impact = useTable("E3_incident_impact.csv");
  const plans = useTable("E3_site_plans.csv");
  const grid = useTable("E3_tuning_grid.csv");
  const [level, setLevel] = useState("peak");
  if (summary.error) return <ErrorBox error="E3 results not available yet: run `python cli.py experiment incidents`." />;
  if (!summary.data) return <Spinner label="loading incident results" />;
  const rows = summary.data.rows.filter((r) => r.metric === "objective" && r.demand_level === level);
  const arms = Array.from(new Set(rows.map((r) => String(r.arm))));
  const sites = ["mild", "moderate", "severe"];
  const data = sites.map((s) => {
    const o: Record<string, unknown> = { site: s };
    arms.forEach((a) => {
      const r = rows.find((x) => x.site === s && x.arm === a);
      if (r) {
        o[a] = r.mean;
        o[`${a}_err`] = [Number(r.mean) - Number(r.ci95_lo), Number(r.ci95_hi) - Number(r.mean)];
      }
    });
    return o;
  });
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-5">
        {[
          ["none", "Baseline", "drivers detour when they reach the closure"],
          ["broadcast", "Broadcast", "all affected vehicles rerouted at once"],
          ["dynamic", "Congestion-aware", "tuned share rerouted on measured travel times"],
          ["predictive", "ML-predictive", "same, using 5-min forecasts"],
          ["site_tuned", "Contingency plan", "best option per site, chosen on training seeds"],
        ].map(([k, t, d]) => (
          <Card key={k} className="p-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: ARM_COLORS[k] }} />
              {t}
            </div>
            <div className="mt-1 text-[11px] text-slate-400">{d}</div>
          </Card>
        ))}
      </div>
      <Card className="p-4">
        <div className="mb-2 flex items-center justify-between">
          <div className="text-sm font-semibold text-white">Objective J by closure site (mean ± 95% CI, 10 held-out seeds)</div>
          <Segmented options={[{ value: "medium", label: "medium demand" }, { value: "peak", label: "peak demand" }]} value={level} onChange={setLevel} />
        </div>
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={data} margin={{ left: -4, right: 8 }}>
            <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
            <XAxis dataKey="site" {...axis} />
            <YAxis scale="log" domain={["auto", "auto"]} {...axis} />
            <Tooltip {...tip} formatter={(v: number) => (typeof v === "number" ? `${v.toFixed(1)} veh·h` : v)} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {arms.map((a) => (
              <Bar key={a} dataKey={a} fill={ARM_COLORS[a] ?? "#94a3b8"} radius={[5, 5, 0, 0]}>
                <ErrorBar dataKey={`${a}_err`} stroke="#e2e8f0" width={4} />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        {impact.data && (
          <Card className="p-4">
            <div className="mb-2 text-sm font-semibold text-white">How much each closure hurts (extra J vs no incident)</div>
            <SmallTable t={impact.data} cols={["site", "demand_level", "n", "mean", "ci95_lo", "ci95_hi"]} digits={1} />
          </Card>
        )}
        {plans.data && (
          <Card className="p-4">
            <div className="mb-2 text-sm font-semibold text-white">Recommended contingency plans (selected on training seeds)</div>
            <SmallTable t={plans.data} cols={["site", "demand_level", "response", "compliance", "period", "min_gain"]} />
          </Card>
        )}
      </div>
      {paired.data && (
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Paired differences vs baseline response (negative = less delay)</div>
          <SmallTable t={paired.data} cols={["site", "demand_level", "arm", "baseline_mean", "arm_mean", "mean_diff", "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "wilcoxon_p", "wins", "losses"]} />
        </Card>
      )}
      {grid.data && (
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Grid search on training seeds (J ÷ J(none); &lt; 1 = better)</div>
          <SmallTable t={{ ...grid.data, rows: grid.data.rows.slice(0, 10) }} cols={["compliance", "period", "min_gain", "mean_ratio", "worst_ratio", "teleports", "runs"]} digits={3} />
        </Card>
      )}
    </div>
  );
}

/* ------------------------------------------------- other cities (Madrid): E2, E6 and E10 of that city */
const STRATEGY_LABEL: Record<string, string> = {
  city_detectors: "the city's real detector roads", random: "random roads (mean of 3 draws)", busiest: "busiest roads",
  coverage: "greedy coverage",
};

function CitySensors({ nid }: { nid: string }) {
  const t = useQuery<Table>({ queryKey: ["tbl", "E6_sensor_study.csv", nid], queryFn: () => api.table("E6_sensor_study.csv", nid), retry: 0 });
  const real = t.data?.rows.find((r) => r.strategy === "city_detectors");
  if (!t.data || !real) return null;
  const k = Number(real.sensors);
  const same: Table = { ...t.data, rows: t.data.rows.filter((r) => Number(r.sensors) === k).map((r) => ({ ...r, strategy: STRATEGY_LABEL[String(r.strategy)] ?? r.strategy })) };
  return (
    <Card className="p-4">
      <div className="mb-1 text-sm font-semibold text-white">Shadow twin (E6): speeds on every road from the {k} roads the city measures</div>
      <p className="mb-2 text-xs text-slate-400">
        The twin sees only the sensor roads and estimates the speed ratio on all other roads (held-out runs). The real detector
        locations are compared with other placements of the same number of sensors and with "no sensor" (each road's usual value).
      </p>
      <SmallTable t={same} cols={["strategy", "mae_twin", "mae_nearest_sensor", "mae_no_sensor", "jam_recall", "jam_precision"]} digits={3} />
      <p className="mt-2 text-xs text-slate-400">
        Result: with the city's detector roads the twin is {(100 * (1 - Number(real.mae_twin) / Number(real.mae_no_sensor))).toFixed(0)} % better
        than "no sensor" on the other roads{same.rows.every((r) => Number(r.jam_recall) <= Number(real.jam_recall)) ? ", and it catches the most jams of all placements" : ""}.
        Errors are measured on the roads without a sensor, which differ between placements.
      </p>
    </Card>
  );
}
const OPTION_LABEL: Record<string, string> = {
  none: "do nothing", broadcast: "broadcast", congestion_aware: "congestion-aware", split_50: "split 50 %",
  actuated_signals: "actuated signals", ml_predictive: "ML-predictive",
};

function useCityTable(name: string, nid: string) {
  return useQuery<Table>({ queryKey: ["tbl", name, nid], queryFn: () => api.table(name, nid), retry: 0 });
}

function CitySignals({ nid, label }: { nid: string; label: string }) {
  const runs = useCityTable("E2_signal_runs.csv", nid);
  const paired = useCityTable("E2_signal_paired.csv", nid);
  const hist = useCityTable("E2_cem_history_peak.csv", nid);
  const plans = useMemo(() => Array.from(new Set((runs.data?.rows ?? []).map((r) => String(r.signal_plan)))), [runs.data]);
  const seeds = useMemo(() => Array.from(new Set((runs.data?.rows ?? []).map((r) => Number(r.seed)))).sort((a, b) => a - b), [runs.data]);
  const dots = (runs.data?.rows ?? [])
    .filter((r) => r.demand_level === "peak")
    .map((r) => ({ x: plans.indexOf(String(r.signal_plan)) + (seeds.indexOf(Number(r.seed)) - (seeds.length - 1) / 2) * 0.06, y: Number(r.objective), plan: String(r.signal_plan) }));
  const conv = (hist.data?.rows ?? []).map((r) => ({ it: Number(r.iteration), best: Number(r.best_so_far), mean: Number(r.iter_mean) }));
  const vsDefault = (paired.data?.rows ?? []).filter((r) => r.demand_level === "peak" && r.baseline === "default");
  const peakBest = vsDefault.length ? vsDefault.reduce((b, r) => (Number(r.arm_mean) < Number(b.arm_mean) ? r : b)) : undefined;
  const cemVsAct = (paired.data?.rows ?? []).find((r) => r.demand_level === "peak" && r.baseline === "actuated" && r.arm === "cem_peak");
  if (runs.isLoading) return <Spinner label="loading" />;
  if (!runs.data) return <ErrorBox error={`No signal-timing experiment for ${label} yet: run python scripts/madrid_ml.py webster signals.`} />;
  return (
    <div className="space-y-4">
      <Card className="p-4 text-sm text-slate-400">
        <b className="text-white">{label} · signal timing (E2 method).</b> Cross-Entropy Method at peak demand, started from the Webster
        plan, objective J = total delay + 1800 s per teleport (the stricter penalty Greater Noida needed in E2b). The plans are then
        compared on held-out seeds {seeds.join(", ")} at low, medium and peak demand. Demand comes from real counts and is not calibrated.
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Peak hour · one dot per held-out seed (J, veh·h, log scale)</div>
          <ResponsiveContainer width="100%" height={280}>
            <ScatterChart margin={{ left: -6, right: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" />
              <XAxis type="number" dataKey="x" domain={[-0.5, plans.length - 0.5]} ticks={plans.map((_, i) => i)} tickFormatter={(i) => plans[i] ?? ""} {...axis} />
              <YAxis type="number" dataKey="y" scale="log" domain={[(lo: number) => lo * 0.85, (hi: number) => hi * 1.25]} allowDataOverflow tickFormatter={(v: number) => String(Math.round(v))} {...axis} name="J" />
              <ZAxis range={[60, 60]} />
              <Tooltip {...tip} formatter={(v: number, n) => (n === "J" ? `${v.toFixed(1)} veh·h` : v)} />
              {plans.map((pl) => <Scatter key={pl} data={dots.filter((d) => d.plan === pl)} fill={ARM_COLORS[pl] ?? "#94a3b8"} name={pl} />)}
            </ScatterChart>
          </ResponsiveContainer>
        </Card>
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Optimiser convergence (training seeds)</div>
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={conv} margin={{ left: -6, right: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" />
              <XAxis dataKey="it" {...axis} />
              <YAxis {...axis} />
              <Tooltip {...tip} formatter={(v: number) => v?.toFixed(1)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line dataKey="mean" name="population mean" stroke="#64748b" dot={false} strokeWidth={2} />
              <Line dataKey="best" name="best so far (CEM)" stroke="#f43f5e" strokeWidth={2.5} />
            </LineChart>
          </ResponsiveContainer>
        </Card>
      </div>
      {peakBest && (
        <Card className="p-4 text-sm text-slate-400">
          <b className="text-white">Reading.</b> At peak the best plan was <b className="text-white">{String(peakBest.arm).replace("_", "-")}</b>{" "}
          ({Number(peakBest.mean_pct_change).toFixed(1)} % vs the default programs, better on {String(peakBest.wins)} of {String(peakBest.n_pairs)} seeds).
          {cemVsAct && ` The CEM plan was ${Number(cemVsAct.mean_pct_change) > 0 ? "worse" : "better"} than actuated control by ${Math.abs(Number(cemVsAct.mean_pct_change)).toFixed(0)} % (${String(Number(cemVsAct.mean_pct_change) > 0 ? cemVsAct.losses : cemVsAct.wins)} of ${String(cemVsAct.n_pairs)} seeds).`}{" "}
          The default plans are generated by SUMO (fixed cycles), not the city's real timings.
        </Card>
      )}
      {paired.data && (
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Paired differences on held-out seeds (J, veh·h; negative = better)</div>
          <SmallTable t={paired.data} cols={["demand_level", "baseline", "arm", "baseline_mean", "arm_mean", "mean_diff", "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "wins", "losses"]} />
        </Card>
      )}
    </div>
  );
}

function CityIncidents({ nid, label }: { nid: string; label: string }) {
  const t = useCityTable("E10_playbook.csv", nid);
  if (t.isLoading) return <Spinner label="loading" />;
  if (!t.data) return <ErrorBox error={`No incident playbook for ${label} yet: run python scripts/madrid_ml.py playbook.`} />;
  const opts = t.data.columns.filter((c) => c.startsWith("delay_")).map((c) => c.slice(6));
  const rows = t.data.rows;
  const wins = opts.map((o) => ({ option: OPTION_LABEL[o] ?? o, roads: rows.filter((r) => r.best_option === o).length }));
  // Actuated signals change every signal of the network, not only those near the closure. When they give about the
  // same delay on most roads, the gain is the signals', so the responses to the closure are also ranked without them
  // (same eligibility rule as the playbook: at most max(5, 10 %) more stranded trips than the best option).
  const act = rows.map((r) => Number(r.delay_actuated_signals)).filter(Number.isFinite).sort((a, b) => a - b);
  const actMed = act[Math.floor(act.length / 2)] ?? 0;
  const near = act.filter((v) => Math.abs(v - actMed) < 0.15 * actMed).length;
  const flat = act.length === rows.length && near * 4 >= rows.length * 3;
  const resp = opts.filter((o) => o !== "actuated_signals");
  const respBest = rows.map((r) => {
    const s = resp.map((o) => Number(r[`stranded_${o}`] ?? 0));
    const lo = Math.min(...s);
    const ok = resp.filter((_, i) => s[i] <= lo + Math.max(5, 0.1 * lo));
    return ok.reduce((b, o) => (Number(r[`delay_${o}`]) < Number(r[`delay_${b}`]) ? o : b));
  });
  const respTop = resp.map((o) => ({ o, n: respBest.filter((b) => b === o).length })).sort((a, b) => b.n - a.n)[0];
  return (
    <div className="space-y-4">
      <Card className="p-4 text-sm text-slate-400">
        <b className="text-white">{label} · incident playbook (E10 method).</b> Each of the {t.data.rows.length} busiest roads at peak is
        closed for 30 minutes and every response is simulated on {String(t.data.rows[0]?.seeds ?? 3)} held-out seeds. Options that
        strand clearly more drivers are not eligible. ML-predictive uses the forecasting model trained on {label} runs; these roads
        were held out of its training data.
      </Card>
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Best response: number of roads</div>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={wins} layout="vertical" margin={{ left: 30, right: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" horizontal={false} />
              <XAxis type="number" allowDecimals={false} {...axis} />
              <YAxis type="category" dataKey="option" {...axis} width={110} />
              <Tooltip {...tip} />
              <Bar dataKey="roads" fill="#22d3ee" radius={[0, 6, 6, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card className="p-4">
          <div className="mb-2 text-sm font-semibold text-white">Total delay per response (veh·h, mean of the seeds)</div>
          <SmallTable t={t.data} cols={["name", "edge", "incident_extra_delay_veh_h", ...opts.map((o) => `delay_${o}`), "best_option", "best_vs_none_pct"]} digits={0} />
        </Card>
      </div>
      {flat && respTop && (
        <Card className="p-4 text-sm text-slate-400">
          <b className="text-white">Reading.</b> With actuated signals the delay is about {Math.round(actMed)} veh·h on {near} of {rows.length}{" "}
          roads, whichever road is closed: the gain comes from replacing the fixed default signal programs of the whole network (Signal timing tab), not
          from handling the closure. Without changing the signals, the best response to the closure was{" "}
          <b className="text-white">{OPTION_LABEL[respTop.o] ?? respTop.o}</b> on {respTop.n} of {rows.length} roads.
        </Card>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- page */
export default function AILab() {
  const [tab, setTab] = useState<"fc" | "sig" | "inc" | "v2">("fc");
  const { city } = useCity();
  return (
    <div className="space-y-5 p-4 md:p-8">
      <SectionTitle
        kicker="AI & optimisation"
        title="Prediction, optimisation and their limits"
        sub="Three kinds of output, kept apart: simulated measurements (SUMO), predictions (ML estimates of future simulated states) and recommendations (optimiser outputs, always checked on held-out seeds)."
      />
      <Segmented
        size="md"
        options={[
          { value: "fc", label: <span className="flex items-center gap-2"><BrainCircuit size={15} /> Congestion forecasting</span> },
          { value: "sig", label: <span className="flex items-center gap-2"><TrafficCone size={15} /> Signal timing</span> },
          { value: "inc", label: <span className="flex items-center gap-2"><Siren size={15} /> Incident response</span> },
          { value: "v2", label: <span className="flex items-center gap-2"><BrainCircuit size={15} /> New experiments</span> },
        ]}
        value={tab}
        onChange={(v) => setTab(v as typeof tab)}
      />
      {city && city.id !== "greater_noida" && (
        <div className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">
          <b>{city.label}:</b> forecasting, signal timing and incident response show experiments run on {city.label} (demand from
          real counts, not yet calibrated, so results are indicative). "New experiments" are the Greater Noida experiments.
        </div>
      )}
      {tab === "fc" && <Forecasting />}
      {tab === "sig" && (city && city.id !== "greater_noida" ? <CitySignals nid={city.id} label={city.label} /> : <Signals />)}
      {tab === "inc" && (city && city.id !== "greater_noida" ? <CityIncidents nid={city.id} label={city.label} /> : <Incidents />)}
      {tab === "v2" && <EvidenceV2 />}
      <ProvenanceNote />
    </div>
  );
}
