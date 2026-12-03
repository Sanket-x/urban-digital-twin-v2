import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import clsx from "clsx";
import { AlertOctagon, BookOpen, CheckCircle2, Droplets, FileText, MapPinned, Play, Radar, ShieldAlert, Siren, TrafficCone, Zap } from "lucide-react";
import { api, type ControlResult, type EdgeGeom } from "../lib/api";
import { useBuildings, useGeometry, useJob, useV2Config } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import ReliabilityLine from "../components/PairedReliability";
import { Badge, Card, ErrorBox, Segmented, Spinner } from "../components/ui";
import { fmtNum, pct } from "../lib/util";

const KINDS = [
  { id: "closure", label: "Road closed", icon: TrafficCone },
  { id: "accident", label: "Accident", icon: Siren },
  { id: "waterlogging", label: "Waterlogging", icon: Droplets },
  { id: "signal_failure", label: "Signal failure", icon: Zap },
];

const PLAYBOOK_OPTION: Record<string, string> = {
  none: "Do nothing", broadcast: "Broadcast diversion", congestion_aware: "Congestion-aware rerouting",
  split_50: "Split 50 %", actuated_signals: "Actuated signals", ml_predictive: "ML-predictive rerouting",
};

export default function ControlRoom() {
  const geom = useGeometry();
  const v2 = useV2Config();
  const bld = useBuildings();
  const [kind, setKind] = useState("closure");
  const [edge, setEdge] = useState<EdgeGeom | null>(null);
  const [level, setLevel] = useState("peak");
  const [mix, setMix] = useState("car_only");
  const [weather, setWeather] = useState("clear");
  const [seeds, setSeeds] = useState(3);
  const [signals, setSignals] = useState(true);
  const [jobId, setJobId] = useState<string | null>(null);
  const [res, setRes] = useState<ControlResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const playbook = useQuery({ queryKey: ["playbook"], queryFn: api.playbook });
  const job = useJob<ControlResult>(jobId, (j) => {
    setJobId(null);
    if (j.status === "done" && j.analysis) setRes(j.analysis);
    else setError(j.error ?? "control-room analysis failed");
  });
  const tls = edge ? geom.data?.links.find((l) => l.lane.replace(/_\d+$/, "") === edge.id)?.tls : undefined;

  const run = async () => {
    if (!edge) return;
    setError(null);
    setRes(null);
    try {
      const r = await api.controlIncident({
        level, vehicle_mix: mix, weather, seeds: [11, 12, 13, 14, 15].slice(0, seeds), include_signals: signals,
        disruption: { kind, edges: kind === "signal_failure" ? [] : [edge.id], tls: kind === "signal_failure" && tls ? [tls] : [],
          start: 600, end: kind === "accident" ? 1800 : 2400, lanes: kind === "waterlogging" ? 0 : 1 },
      });
      setJobId(r.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const maxDelay = Math.max(1, ...(res?.ranking.map((r) => r.delay_max) ?? [1]));
  const doNothingBest = res?.best.option.startsWith("Do nothing");

  return (
    <div className="grid min-h-full gap-4 p-4 xl:grid-cols-[1fr_520px]">
      <Card className="relative min-h-[460px] overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-2rem)]">
        {geom.data ? (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            toggles={{ congestion: false, trails: false, vehicles: false, signals: true, heat: false, buildings: true, pois: true }}
            buildings={bld.data}
            pois={v2.data?.pois}
            closures={edge && kind === "closure" ? [edge.id] : []}
            highlightEdges={edge && kind !== "closure" ? [edge.id] : []}
            highlightColor={kind === "waterlogging" ? [56, 189, 248, 255] : kind === "signal_failure" ? [250, 204, 21, 255] : [251, 146, 60, 255]}
            onEdgeClick={(e) => { setEdge(e); setRes(null); }}
            pitch={45}
          />
        ) : (
          <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>
        )}
        <div className="pointer-events-none absolute left-4 top-4 max-w-sm rounded-xl border border-rose-400/30 bg-ink-900/85 p-3 text-xs text-slate-300 backdrop-blur">
          <div className="mb-1 flex items-center gap-2 font-semibold text-white"><MapPinned size={14} className="text-rose-400" /> Click the road where the incident is</div>
          The twin then tests every response in parallel on the same simulated traffic.
        </div>
        {jobId && (
          <div className="pointer-events-none absolute inset-0 grid place-items-center bg-ink-950/30">
            <div className="flex items-center gap-3 rounded-2xl border border-rose-400/40 bg-ink-900/90 px-5 py-3 text-sm text-white">
              <Radar className="animate-spin text-rose-400" size={20} /> Twin is testing responses…
            </div>
          </div>
        )}
      </Card>

      <div className="space-y-4">
        <div>
          <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.2em] text-rose-300"><AlertOctagon size={13} /> Control room</div>
          <h1 className="text-2xl font-bold text-white">Incident! Which response should we use?</h1>
          <p className="mt-1 text-sm text-slate-400">
            Every option is simulated on the same {seeds} random traffic day{seeds > 1 ? "s" : ""}, ranked by total delay, with a warning when an
            intervention makes things worse.
          </p>
        </div>

        <Card className="space-y-3 p-4">
          <div className="grid grid-cols-4 gap-2">
            {KINDS.map((k) => (
              <button key={k.id} onClick={() => setKind(k.id)}
                className={clsx("flex flex-col items-center gap-1 rounded-xl border p-2 text-[11px] font-semibold", kind === k.id ? "border-rose-400/60 bg-rose-400/15 text-white" : "border-white/10 text-slate-400 hover:text-white")}>
                <k.icon size={16} /> {k.label}
              </button>
            ))}
          </div>
          <div className="text-xs text-slate-300">
            {edge ? (
              <>Location: <b className="text-white">{edge.name || edge.type}</b> ({Math.round(edge.length)} m, {edge.lanes} lane{edge.lanes > 1 ? "s" : ""}){kind === "signal_failure" && (tls ? <> · signal <b>{tls}</b></> : <span className="text-amber-300"> · no signal at the end of this road; pick another</span>)}</>
            ) : <span className="text-slate-500">No location yet.</span>}
          </div>
          <div className="text-[11px] text-slate-500">Incident from minute 10 to {kind === "accident" ? 30 : 40} of the simulated hour.</div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
            Traffic <Segmented options={[{ value: "medium", label: "Medium" }, { value: "peak", label: "Peak" }]} value={level} onChange={setLevel} />
            {v2.data?.demand_source !== "observed" && (
              <>
                Fleet <Segmented options={[{ value: "car_only", label: "Cars" }, { value: "india_mixed", label: "Mixed" }]} value={mix} onChange={setMix} />
              </>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
            Weather <Segmented options={(v2.data?.weather ?? []).map((w) => ({ value: w.id, label: w.label.replace("Dense fog", "Fog") }))} value={weather} onChange={setWeather} />
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
            Seeds <Segmented options={[1, 3, 5].map((n) => ({ value: n, label: String(n) }))} value={seeds} onChange={setSeeds} />
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={signals} onChange={(e) => setSignals(e.target.checked)} /> also test signal control</label>
          </div>
          <button onClick={run} disabled={!edge || !!jobId || (kind === "signal_failure" && !tls)}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-rose-500 to-orange-400 px-4 py-3 text-sm font-bold text-white disabled:opacity-40">
            <ShieldAlert size={16} /> {jobId ? "Analysing…" : "Analyse responses"}
          </button>
          {job && job.status === "running" && (
            <div>
              <div className="h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-gradient-to-r from-rose-500 to-orange-300 transition-all" style={{ width: `${(job.progress ?? 0) * 100}%` }} /></div>
              <div className="mt-1 text-[11px] text-slate-400">{job.stage}</div>
            </div>
          )}
          {error && <ErrorBox error={error} />}
        </Card>

        <AnimatePresence>
          {res && (
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
              <Card className={clsx("space-y-2 p-4", doNothingBest ? "border-amber-400/40" : "border-emerald-400/40")} glow>
                <div className={clsx("flex items-start gap-2 text-sm font-semibold", doNothingBest ? "text-amber-100" : "text-emerald-100")}>
                  {doNothingBest ? <AlertOctagon size={18} className="mt-0.5 shrink-0 text-amber-300" /> : <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-300" />}
                  {res.recommendation}
                </div>
                {res.incident_impact_veh_h != null && res.incident_impact_veh_h > 0 && (
                  <div className="text-xs text-slate-400">The incident itself costs about <b className="text-white">{fmtNum(res.incident_impact_veh_h)} vehicle-hours</b> of extra delay when nothing is done.</div>
                )}
                {res.incident_impact_veh_h != null && res.incident_impact_veh_h <= 0 && (() => {
                  // a lower delay with the incident is not a gain: removed (stranded) trips stop accumulating delay
                  const stranded = res.ranking.find((r) => r.option.startsWith("Do nothing"))?.stranded_mean ?? 0;
                  return (
                    <div className="text-xs text-slate-400">
                      With nothing done, the measured delay is not higher than without the incident ({fmtNum(-res.incident_impact_veh_h)} vehicle-hours lower)
                      {stranded >= 1
                        ? `. This is not a gain: ${fmtNum(stranded, 0)} trips could not reach their destination and were removed, and their delay stops counting.`
                        : ": the difference is within run-to-run noise."}
                    </div>
                  );
                })()}
                {res.harmful.length > 0 && (
                  <div className="rounded-lg border border-rose-400/30 bg-rose-400/10 p-2 text-xs text-rose-100">
                    Do not use here: {res.harmful.join(", ")} (more than 5 % worse than doing nothing).
                  </div>
                )}
              </Card>
              <Card className="space-y-2 p-4">
                <div className="text-xs font-semibold text-slate-300">Options ranked by mean total delay (bar = range over seeds); options that abandon clearly more trips go last</div>
                {res.ranking.map((r, i) => (
                  <motion.div key={r.option} initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.08 }} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-1.5 font-semibold text-white">{i === 0 && <Badge tone="green">best</Badge>}{r.option}</span>
                      <span className="font-mono text-slate-300">{fmtNum(r.delay_mean)} veh·h {r.vs_reference_pct != null && !r.option.startsWith("Do nothing") && (
                        <span className={r.vs_reference_pct < 0 ? "text-emerald-400" : "text-rose-400"}>({pct(r.vs_reference_pct)})</span>)}</span>
                    </div>
                    <div className="relative h-2.5 rounded-full bg-white/5">
                      <div className="absolute inset-y-0 rounded-full bg-white/10" style={{ left: `${(r.delay_min / maxDelay) * 100}%`, width: `${Math.max(1, ((r.delay_max - r.delay_min) / maxDelay) * 100)}%` }} />
                      <motion.div initial={{ width: 0 }} animate={{ width: `${(r.delay_mean / maxDelay) * 100}%` }} transition={{ duration: 0.8, delay: i * 0.08 }}
                        className={clsx("absolute inset-y-0 left-0 rounded-full", i === 0 ? "bg-emerald-400" : r.option.startsWith("Do nothing") ? "bg-slate-400" : r.vs_reference_pct != null && r.vs_reference_pct > 0 ? "bg-rose-500" : "bg-cyan-400")} />
                    </div>
                    <div className="flex gap-3 text-[10px] text-slate-500">
                      {r.reliability && <ReliabilityLine evidence={r.reliability} />}
                      {r.teleports > 0 && <span className="text-rose-300">gridlock {r.teleports} teleports</span>}
                      {r.stranded_mean >= 1 && <span className={r.strands_more ? "text-amber-300" : ""}>{fmtNum(r.stranded_mean, 0)} trips abandoned{r.strands_more ? " (more than other options, so its delay looks too low)" : ""}</span>}
                      {r.run_ids[0] && <Link to={`/report/${r.run_ids[0]}`} className="text-violet-300 hover:text-white"><FileText size={10} className="mr-0.5 inline" />report</Link>}
                      {r.run_ids[0] && <Link to={`/live?run=${r.run_ids[0]}`} className="text-cyan-300 hover:text-white"><Play size={10} className="mr-0.5 inline" />replay</Link>}
                    </div>
                  </motion.div>
                ))}
                <div className="pt-1 text-[10px] text-slate-500">{res.caveat}</div>
              </Card>
            </motion.div>
          )}
        </AnimatePresence>

        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-300"><BookOpen size={14} /> Incident playbook (pre-computed)</div>
          {playbook.data?.rows.length ? (
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="text-slate-500"><tr><th className="py-1">Road</th><th>Best response</th><th>vs nothing</th><th>Warning</th></tr></thead>
                <tbody>
                  {playbook.data.rows.map((r, i, all) => (
                    <tr key={i} className="border-t border-white/5 text-slate-300">
                      <td className="py-1">
                        {String(r.name ?? r.edge)}
                        {/* several sections of one street: show the road id too */}
                        {r.name && all.filter((x) => x.name === r.name).length > 1 && <span className="text-slate-500"> · {String(r.edge)}</span>}
                      </td>
                      <td>{PLAYBOOK_OPTION[String(r.best_option)] ?? String(r.best_option)}</td>
                      <td className={Number(r.best_vs_none_pct) < 0 ? "text-emerald-400" : "text-slate-400"}>{pct(Number(r.best_vs_none_pct))}</td>
                      <td className="text-rose-300">
                        {[r.reroute_harmful ? "rerouting harmful" : "",
                          Number(r.best_vs_none_stranded) <= -5 ? `${Math.round(-Number(r.best_vs_none_stranded))} fewer trips abandoned` : ""]
                          .filter(Boolean).join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="text-[11px] text-slate-500">{playbook.data?.note ?? "loading…"}</div>
          )}
        </Card>
      </div>
    </div>
  );
}
