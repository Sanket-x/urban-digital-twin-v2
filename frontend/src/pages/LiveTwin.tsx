import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { FileText, Layers, LocateFixed, PanelLeftClose, PanelLeftOpen, Route, X } from "lucide-react";
import { api, forecastAvailable, networkId, type EdgeGeom, type Job } from "../lib/api";
import { closedAt, clockHour, clockLabel, useReplay } from "../lib/useReplay";
import { usePlayback } from "../lib/usePlayback";
import { useBuildings, useDemandSource, useGeometry, useJob as useJobHook, usePlaybackKeys, useV2Config } from "../lib/hooks";
import TwinMap, { DEFAULT_TOGGLES, TYPE_STYLE, type Basemap, type ColorMode, type LayerToggles, type VehiclePick } from "../components/TwinMap";
import PlaybackBar, { type Marker } from "../components/PlaybackBar";
import RunPicker from "../components/RunPicker";
import { LiveSeries } from "../components/charts";
import { Badge, Kpi, Segmented, Spinner, Toggle } from "../components/ui";
import { floorIndex, fmtNum, SPEED_LEGEND } from "../lib/util";

/** Backwards-compatible export (other pages import the job hook from here). */
export function useJob(jobId: string | null, onDone?: (j: Job) => void) {
  return useJobHook(jobId, onDone);
}

const INCIDENT_COLOR: Record<string, string> = {
  closure: "#f43f5e",
  lane_closure: "#fb923c",
  slowdown: "#38bdf8",
  signal_failure: "#facc15",
};

function RoadPanel({ edge, onClose, edgeStates, time, forecast, horizon = 5 }: {
  edge: EdgeGeom;
  onClose: () => void;
  edgeStates: ReturnType<typeof useReplay>["edges"];
  time: number;
  forecast?: number | null;
  horizon?: number;
}) {
  const ci = edgeStates?.edges.indexOf(edge.id) ?? -1;
  const series = useMemo(() => {
    if (!edgeStates || ci < 0) return [];
    return edgeStates.times.map((t, i) => ({ t, rel: edgeStates.rel[i][ci], halt: edgeStates.halt[i][ci] }));
  }, [edgeStates, ci]);
  const ti = edgeStates ? Math.min(floorIndex(edgeStates.times, time + 59), edgeStates.times.length - 1) : 0;
  const now = series[ti];
  const maxHalt = Math.max(1, ...series.map((s) => s.halt));
  return (
    <div className="rounded-xl border border-white/10 bg-ink-950/70 p-3 text-xs">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="font-semibold text-white">{edge.name || edge.type}</div>
          <div className="text-slate-400">
            {edge.type} · {edge.lanes} lane(s) · {Math.round(edge.length)} m · {Math.round(edge.speed * 3.6)} km/h
          </div>
          <div className="font-mono text-[10px] text-slate-600">{edge.id}</div>
        </div>
        <button onClick={onClose} className="text-slate-500 hover:text-white" aria-label="Close road panel">
          <X size={14} />
        </button>
      </div>
      {series.length > 0 && (
        <>
          <div className="mt-2 flex gap-3">
            <span>speed ÷ limit: <b className="text-white">{now && now.rel >= 0 ? (now.rel / 100).toFixed(2) : "empty"}</b></span>
            <span>queue: <b className="text-white">{now?.halt ?? 0}</b> veh</span>
            {forecast !== undefined && forecast !== null && (
              <span className="text-violet-300">AI +{horizon} min: <b>{forecast.toFixed(2)}</b></span>
            )}
          </div>
          <svg viewBox={`0 0 ${series.length} 40`} preserveAspectRatio="none" className="mt-2 h-12 w-full">
            {series.map((s, i) => (
              <rect key={i} x={i} y={40 - (s.halt / maxHalt) * 38} width={0.9} height={(s.halt / maxHalt) * 38}
                fill={s.rel < 0 ? "#334155" : s.rel >= 70 ? "#34d399" : s.rel >= 40 ? "#fbbf24" : "#f43f5e"} />
            ))}
            <line x1={ti} x2={ti} y1={0} y2={40} stroke="white" strokeWidth={0.6} />
          </svg>
          <div className="text-[10px] text-slate-500">queue per minute over the run (colour = speed ratio)</div>
        </>
      )}
    </div>
  );
}

export default function LiveTwin() {
  const [params, setParams] = useSearchParams();
  const runId = params.get("run");
  const qc = useQueryClient();
  const geom = useGeometry();
  const v2 = useV2Config();
  const bld = useBuildings();
  const firstAnimated = useQuery({ queryKey: ["runs", "animated"], queryFn: () => api.runs({ only_animated: true, limit: 50 }), enabled: !runId });
  useEffect(() => {
    if (!runId && firstAnimated.data?.runs.length) {
      const rs = firstAnimated.data.runs;
      const pick = rs.find((r) => /showcase/i.test(r.name) && r.incident_edges) ?? rs[0];
      setParams({ run: pick.run_id }, { replace: true });
    }
  }, [runId, firstAnimated.data, setParams]);

  const [tNow, setTNow] = useState(0);
  const replay = useReplay(runId, tNow);
  const sc = replay.detail?.scenario;
  const long = replay.long;
  const pb = usePlayback(0, replay.tMax, { autoplay: true, speed: long ? 300 : 30 });
  useEffect(() => setTNow(pb.time), [Math.floor(pb.time / 300)]); // eslint-disable-line react-hooks/exhaustive-deps
  usePlaybackKeys({ playing: pb.playing, setPlaying: pb.setPlaying, seek: pb.seek, time: pb.time, step: long ? 900 : 60 });

  const [toggles, setToggles] = useState<LayerToggles>(DEFAULT_TOGGLES);
  const [aiLayer, setAiLayer] = useState(false);
  const demand = useDemandSource();
  // forecasting models are trained per city; the API marks the ML response unavailable where none is trained
  const mlOk = !useV2Config().data?.responses?.find((r) => r.id === "predictive")?.disabled && forecastAvailable(sc?.name, 300);
  const [horizon, setHorizon] = useState<5 | 15 | 30>(5);
  const [aiView, setAiView] = useState<"forecast" | "check">("forecast");
  const [basemap, setBasemap] = useState<Basemap>("dark");
  const [colorMode, setColorMode] = useState<ColorMode>("speed");
  const [showDetour, setShowDetour] = useState(true);
  const [animJob, setAnimJob] = useState<string | null>(null);
  const [panel, setPanel] = useState(typeof window !== "undefined" ? window.innerWidth >= 900 : true);
  const [picked, setPicked] = useState<VehiclePick | null>(null);
  const [follow, setFollow] = useState(false);
  const [road, setRoad] = useState<EdgeGeom | null>(null);
  const job = useJobHook(animJob, () => {
    setAnimJob(null);
    qc.invalidateQueries({ queryKey: ["run", runId] });
    qc.invalidateQueries({ queryKey: ["runs"] });
  });
  useEffect(() => {
    setPicked(null);
    setFollow(false);
    if (sc && sc.vehicle_mix && sc.vehicle_mix !== "car_only") setColorMode("type");
  }, [runId, sc?.vehicle_mix]); // eslint-disable-line react-hooks/exhaustive-deps

  const incEdge = sc?.incident?.kind === "closure" ? sc.incident.edges[0] : undefined;
  const detour = useQuery({
    queryKey: ["detour", incEdge],
    queryFn: () => api.detour(networkId(), incEdge!),
    enabled: !!incEdge,
  });
  const closures = closedAt(replay.edges, pb.time);
  const hour = clockHour(sc?.clock_start, pb.time);
  const fmt = (t: number) => clockLabel(sc?.clock_start, t);

  const fcT = Math.floor(pb.time / 60) * 60;
  const forecast = useQuery({
    queryKey: ["forecast", runId, fcT, horizon],
    queryFn: () => api.forecast(runId!, fcT, horizon),
    enabled: aiLayer && !!runId && fcT >= 300 && forecastAvailable(sc?.name, fcT),
    staleTime: Infinity,
    placeholderData: (prev) => prev,
  });
  // AI vs reality: colour each road by how far the forecast was from what the simulation then measured
  const check = useMemo(() => {
    if (!aiLayer || aiView !== "check" || !forecast.data) return null;
    const colors: Record<string, [number, number, number, number]> = {};
    let good = 0;
    forecast.data.edges.forEach((e, i) => {
      const err = Math.abs(forecast.data!.pred[i] - forecast.data!.actual[i]);
      if (err < 0.1) good++;
      colors[e] = err < 0.1 ? [52, 211, 153, 235] : err < 0.2 ? [251, 191, 36, 235] : [244, 63, 94, 240];
    });
    const n = forecast.data.edges.length;
    return { colors, good, n };
  }, [aiLayer, aiView, forecast.data]);
  const fcMap = useMemo(() => {
    if (!aiLayer || aiView === "check" || !forecast.data) return null;
    const m: Record<string, number> = {};
    forecast.data.edges.forEach((e, i) => (m[e] = forecast.data!.pred[i]));
    return m;
  }, [aiLayer, aiView, forecast.data]);

  const markers: Marker[] = useMemo(() => {
    if (!sc) return [];
    const m: Marker[] = [];
    const incs = [...(sc.incident ? [sc.incident] : []), ...(sc.extra_incidents ?? [])];
    for (const inc of incs) {
      const c = INCIDENT_COLOR[inc.kind] ?? "#f43f5e";
      m.push({ t: inc.start, label: `${inc.kind.replace("_", " ")} starts`, color: c });
      if (inc.end) m.push({ t: inc.end, label: `${inc.kind.replace("_", " ")} ends`, color: "#34d399" });
    }
    if (sc.emergency) m.push({ t: sc.emergency.depart, label: "ambulance departs", color: "#ffffff" });
    return m;
  }, [sc]);

  const live = useMemo(() => {
    if (!replay.ts) return null;
    const i = floorIndex(replay.ts.time, pb.time);
    return { running: replay.ts.running[i], halting: replay.ts.halting[i], speed: replay.ts.meanSpeed[i] };
  }, [replay.ts, pb.time]);
  const typeCounts = useMemo(() => {
    const tr = replay.traj;
    if (!tr?.types) return null;
    const c = new Array(6).fill(0);
    for (let v = 0; v < tr.nVeh; v++) {
      const a = tr.offsets[v];
      const b = tr.offsets[v + 1] - 1;
      if (b >= a && pb.time >= tr.t[a] && pb.time <= tr.t[b]) c[tr.types[v]]++;
    }
    return c;
  }, [replay.traj, Math.floor(pb.time / 5)]); // eslint-disable-line react-hooks/exhaustive-deps
  const m = replay.detail?.metrics;
  const followCard = picked && (
    <div className="rounded-xl border border-cyan-400/30 bg-cyan-400/10 p-3 text-xs text-cyan-50">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-semibold">
          <LocateFixed size={13} /> Following a {TYPE_STYLE[picked.type]?.label.toLowerCase() ?? "vehicle"}
        </span>
        <button onClick={() => { setPicked(null); setFollow(false); }} className="text-cyan-200 hover:text-white">stop</button>
      </div>
      <div className="mt-1 text-cyan-100/80">vehicle #{picked.index} · {(picked.speed * 3.6).toFixed(0)} km/h when picked</div>
    </div>
  );
  const roadCard = road && (
    <RoadPanel edge={road} onClose={() => setRoad(null)} edgeStates={replay.edges} time={pb.time} forecast={fcMap?.[road.id]} horizon={horizon} />
  );

  if (!geom.data) return <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>;

  return (
    <div className="relative h-full">
      <TwinMap
        className="absolute inset-0"
        geometry={geom.data}
        initialScope="city"
        mapControls="center"
        mapInsets={{ left: panel ? 260 : 0, right: window.innerWidth >= 1280 ? 290 : 0 }}
        areaLabel="Simulation area"
        time={pb.time}
        edgeStates={replay.edges}
        trajectories={replay.traj}
        signals={replay.signals}
        toggles={toggles}
        closures={closures}
        detours={showDetour && closures.length ? detour.data?.routes.map((r) => r.edges) ?? [] : []}
        basemap={basemap}
        colorMode={colorMode}
        buildings={bld.data}
        pois={v2.data?.pois}
        clockHour={hour}
        valueOverride={fcMap}
        colorOverride={check?.colors ?? null}
        onVehicleClick={(v) => {
          setPicked(v);
          setFollow(!!v);
        }}
        followVehicle={follow && picked ? picked.index : null}
        onEdgeClick={setRoad}
        selectedEdge={road?.id}
      />

      <button
        onClick={() => setPanel(!panel)}
        className="absolute left-4 top-4 z-20 grid h-9 w-9 place-items-center rounded-xl border border-white/10 bg-ink-900/90 text-slate-300 backdrop-blur hover:text-white"
        aria-label={panel ? "Hide panel" : "Show panel"}
      >
        {panel ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />}
      </button>

      {hour !== null && (
        <div className="pointer-events-none absolute left-1/2 top-[84px] z-10 -translate-x-1/2 rounded-2xl border border-white/10 bg-ink-900/80 px-5 py-2 text-center backdrop-blur">
          <div className="font-mono text-3xl font-bold tracking-wider text-white">{fmt(pb.time)}</div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-slate-400">
            {sc?.day_type ?? "weekday"} · {hour >= 6 && hour < 18.25 ? "day" : "night"}
          </div>
        </div>
      )}

      {panel && (
        <motion.div initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} className="absolute left-4 top-16 z-10 flex max-h-[calc(100%-170px)] w-72 flex-col gap-3 overflow-y-auto rounded-2xl border border-white/10 bg-ink-900/85 p-4 backdrop-blur-xl">
          <div className="shrink-0">
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-cyan">Live twin</div>
            <div className="mt-1 text-sm font-semibold text-white">{sc?.name ?? "Choose a run"}</div>
            {sc && (
              <div className="mt-2 flex flex-wrap gap-1">
                <Badge tone="cyan">{sc.vehicles_per_hour} veh/h</Badge>
                <Badge>seed {sc.seed}</Badge>
                {sc.vehicle_mix && sc.vehicle_mix !== "car_only" && <Badge tone="amber">mixed traffic</Badge>}
                {sc.weather && sc.weather !== "clear" && <Badge tone="violet">{sc.weather.replace("_", " ")}</Badge>}
                {sc.incident && <Badge tone="red">{sc.incident.kind.replace("_", " ")} · {sc.response.name}</Badge>}
                {(sc.extra_incidents?.length ?? 0) > 0 && <Badge tone="red">+{sc.extra_incidents!.length} disruption(s)</Badge>}
                {sc.signal_plan !== "default" && <Badge tone="violet">signals · {sc.signal_plan.split("_g")[0]}</Badge>}
                {sc.emergency && <Badge tone="red">ambulance{sc.emergency.preemption ? " · green corridor" : ""}</Badge>}
                {(sc.events?.length ?? 0) > 0 && <Badge tone="green">event</Badge>}
                {sc.policy && <Badge tone="green">policy</Badge>}
              </div>
            )}
            {runId && (
              <Link to={`/report/${runId}`} className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-violet-300 hover:text-white">
                <FileText size={12} /> AI report for this run
              </Link>
            )}
          </div>
          <RunPicker value={runId} onPick={(r) => setParams({ run: r.run_id })} />
          {replay.detail && !replay.detail.animated && (
            <div className="rounded-xl border border-amber-400/20 bg-amber-400/10 p-3 text-xs text-amber-100">
              This run has no recorded vehicle trajectories (bulk experiment runs skip them). Congestion colours are shown.
              {job ? (
                <div className="mt-2">
                  <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                    <div className="h-full bg-amber-300 transition-all" style={{ width: `${(job.progress ?? 0) * 100}%` }} />
                  </div>
                  <div className="mt-1">re-simulating… {Math.round((job.progress ?? 0) * 100)}%</div>
                </div>
              ) : (
                <button
                  onClick={async () => setAnimJob((await api.animate(runId!)).job_id)}
                  className="mt-2 w-full rounded-lg bg-amber-300 px-3 py-1.5 font-semibold text-ink-950"
                >
                  Generate vehicle animation
                </button>
              )}
            </div>
          )}
          <div className="shrink-0 border-t border-white/5 pt-3">
            <div className="mb-1 flex items-center gap-2 text-xs font-semibold text-slate-300">
              <Layers size={14} /> Layers
            </div>
            <Toggle on={toggles.vehicles} onChange={(v) => setToggles({ ...toggles, vehicles: v })} label="Vehicles" color="#22d3ee" />
            <Toggle on={toggles.trails} onChange={(v) => setToggles({ ...toggles, trails: v })} label="Trails" color="#67e8f9" />
            <Toggle on={toggles.congestion} onChange={(v) => setToggles({ ...toggles, congestion: v })} label="Congestion" color="#34d399" />
            <Toggle on={!!toggles.co2} onChange={(v) => setToggles({ ...toggles, co2: v, trails: v ? false : toggles.trails })} label="Pollution map" color="#e879f9" />
            {toggles.co2 && (
              <div className="mb-1 ml-6 flex items-center justify-between text-xs text-slate-400">
                Pollutant
                <Segmented
                  options={[{ value: "co2" as const, label: "CO₂" }, { value: "nox" as const, label: "NOx" }]}
                  value={toggles.pollutant ?? "co2"}
                  onChange={(v) => setToggles({ ...toggles, pollutant: v })}
                />
              </div>
            )}
            {toggles.co2 && toggles.pollutant === "nox" && replay.edges && !replay.edges.nox && (
              <div className="mb-1 ml-6 text-[11px] text-amber-200">NOx per road is recorded only for runs made from 14 Oct 2026 on; this run shows CO₂.</div>
            )}
            {mlOk && <Toggle on={aiLayer} onChange={setAiLayer} label={`AI forecast (+${horizon} min)`} color="#a78bfa" />}
            {aiLayer && (
              <div className="mb-1 ml-6 flex items-center justify-between text-xs text-slate-400">
                Look ahead
                <Segmented
                  options={[5, 15, 30].map((h) => ({ value: h as 5 | 15 | 30, label: `${h} min` }))}
                  value={horizon}
                  onChange={setHorizon}
                />
              </div>
            )}
            {aiLayer && (
              <div className="mb-1 ml-6 flex items-center justify-between text-xs text-slate-400">
                Map shows
                <Segmented
                  options={[{ value: "forecast" as const, label: "forecast" }, { value: "check" as const, label: "AI vs reality" }]}
                  value={aiView}
                  onChange={(v) => {
                    setAiView(v);
                    if (v === "check") setToggles({ ...toggles, trails: false });
                  }}
                />
              </div>
            )}
            <Toggle on={toggles.signals} onChange={(v) => setToggles({ ...toggles, signals: v })} label="Signal heads" color="#f43f5e" />
            <Toggle on={toggles.heat} onChange={(v) => setToggles({ ...toggles, heat: v })} label="Queue heatmap" color="#f97316" />
            <Toggle on={toggles.buildings !== false} onChange={(v) => setToggles({ ...toggles, buildings: v })} label="3D buildings" color="#94a3b8" />
            <Toggle on={toggles.pois !== false} onChange={(v) => setToggles({ ...toggles, pois: v })} label="Hospitals, metro, places" color="#38bdf8" />
            {incEdge && <Toggle on={showDetour} onChange={setShowDetour} label="Detour routes" color="#d946ef" />}
            <div className="mt-2 flex items-center justify-between text-xs text-slate-400">
              Vehicle colour
              <Segmented options={[{ value: "speed" as ColorMode, label: "Speed" }, { value: "type" as ColorMode, label: "Type" }]} value={colorMode} onChange={setColorMode} />
            </div>
            <div className="mt-2 flex items-center justify-between text-xs text-slate-400">
              Basemap
              <Segmented options={[{ value: "dark" as Basemap, label: "Map" }, { value: "none" as Basemap, label: "Offline" }]} value={basemap} onChange={setBasemap} />
            </div>
          </div>
          <div className="shrink-0 border-t border-white/5 pt-3 text-[11px] text-slate-400">
            {colorMode === "type" ? (
              <>
                <div className="mb-1.5 font-semibold text-slate-300">Vehicle types (in network now)</div>
                <div className="grid grid-cols-2 gap-1">
                  {TYPE_STYLE.map((t, i) => (demand.observed && i > 0 && i < 5) ? null : (
                    <span key={t.id} className="flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full" style={{ background: `rgb(${t.color.join(",")})` }} />
                      {t.label}
                      {typeCounts && <b className="ml-auto text-slate-200">{typeCounts[i]}</b>}
                    </span>
                  ))}
                </div>
              </>
            ) : (
              <>
                <div className="mb-1.5 font-semibold text-slate-300">{check ? "Road colour = was the AI right?" : toggles.co2 && toggles.pollutant === "nox" && replay.edges?.nox ? "Road colour = NOx (relative to this run's busiest roads)" : toggles.co2 ? "Road colour = CO₂ (g/km/min)" : aiLayer ? "Road colour = AI forecast speed ratio" : "Road colour = simulated speed ÷ limit"}</div>
                {check ? (
                  <div className="space-y-1">
                    {[["#34d399", "close: error < 0.10"], ["#fbbf24", "off: 0.10–0.20"], ["#f43f5e", "wrong: > 0.20"]].map(([c, l]) => (
                      <span key={l} className="flex items-center gap-1.5"><span className="h-1.5 w-4 rounded-full" style={{ background: c }} />{l}</span>
                    ))}
                    <div className="text-slate-300">
                      {check.n ? `${Math.round((100 * check.good) / check.n)} % of ${check.n} roads within 0.10 of the simulated speed ratio` : "no roads with traffic"}
                      {forecast.data?.actual_complete === false ? " (run ends before the horizon: partial check)" : ""}
                    </div>
                  </div>
                ) : (
                <div className="grid grid-cols-2 gap-1">
                  {SPEED_LEGEND.map((l) => (
                    <span key={l.label} className="flex items-center gap-1.5">
                      <span className="h-1.5 w-4 rounded-full" style={{ background: l.color }} />
                      {l.label}
                    </span>
                  ))}
                </div>
                )}
                <div className="mt-2 flex items-center gap-1.5">
                  <span className="h-2 w-12 rounded-full" style={{ background: "linear-gradient(90deg,#f43f5e,#fbbf24,#22d3ee)" }} />
                  vehicle speed: stopped → fast
                </div>
              </>
            )}
            <div className="mt-2 text-[10px] text-slate-500">Tip: click a vehicle to follow it, click a road for its history. Space = play/pause, ← → = seek.</div>
          </div>
        </motion.div>
      )}

      {replay.detail && (
        <motion.div initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} className="absolute right-4 top-4 z-10 hidden max-h-[calc(100%-120px)] w-80 flex-col gap-3 overflow-y-auto rounded-2xl border border-white/10 bg-ink-900/85 p-4 backdrop-blur-xl xl:flex">
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-violet">Now · simulated</div>
          <div className="grid grid-cols-3 gap-2">
            <Kpi label="In network" value={fmtNum(live?.running, 0)} unit="veh" />
            <Kpi label="Queued" value={fmtNum(live?.halting, 0)} unit="veh" tone="red" />
            <Kpi label="Avg speed" value={live?.speed ? (live.speed * 3.6).toFixed(0) : "–"} unit="km/h" tone="green" />
          </div>
          {followCard}
          {roadCard}
          {aiLayer && forecast.data && (
            <div className="rounded-xl border border-violet-400/20 bg-violet-400/10 p-3 text-xs text-violet-100">
              AI forecast of the speed ratio {forecast.data.horizon_min === 5 ? "over the next 5 min" : `${forecast.data.horizon_min - 5}–${forecast.data.horizon_min} min ahead`}: error {fmtNum(forecast.data.mae_model, 3)} vs {fmtNum(forecast.data.mae_persistence, 3)} for "no change" (mean absolute error, this moment{forecast.data.actual_complete === false ? "; run ends before the horizon, so the error is partial" : ""}).
              {check && check.n > 0 && (
                <div className="mt-1 font-semibold text-white">AI vs reality: {Math.round((100 * check.good) / check.n)} % of {check.n} roads within 0.10 (green on the map; amber 0.10–0.20, red more).</div>
              )}
            </div>
          )}
          {replay.ts && <LiveSeries ts={replay.ts} time={pb.time} />}
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-500">Whole run</div>
          <div className="grid grid-cols-2 gap-2">
            <Kpi label="Total delay" value={fmtNum(m?.total_delay_veh_h)} unit="veh·h" tone="amber" />
            <Kpi label="Mean trip" value={fmtNum(m?.mean_travel_time_s, 0)} unit="s" tone="violet" />
            <Kpi label="Completed" value={fmtNum(m?.trips_completed, 0)} unit="trips" tone="green" />
            <Kpi label="Gridlock" value={fmtNum(m?.teleports, 0)} unit="teleports" tone={m?.teleports ? "red" : "cyan"} />
            {m?.co2_kg != null && <Kpi label="CO₂" value={fmtNum(m.co2_kg, 0)} unit="kg" tone="violet" />}
            {m?.ambulance_travel_time_s != null && <Kpi label="Ambulance" value={fmtNum(m.ambulance_travel_time_s, 0)} unit="s trip" tone="red" />}
          </div>
          {incEdge && detour.data && detour.data.routes.length > 0 && (
            <div className="flex items-start gap-2 rounded-xl border border-violet-400/20 bg-violet-400/10 p-3 text-xs text-violet-100">
              <Route size={14} className="mt-0.5 shrink-0" />
              Shortest detour around the closure: <b>{(detour.data.routes[0]?.length_m / 1000).toFixed(1)} km</b> ({detour.data.routes.length} alternatives shown while the road is closed).
            </div>
          )}
        </motion.div>
      )}

      {/* the side panel above needs an xl screen; on smaller screens the clicked road / followed vehicle shows here */}
      {(followCard || roadCard) && (
        <div className="absolute inset-x-4 bottom-40 z-20 max-h-[40%] space-y-2 overflow-y-auto rounded-2xl bg-ink-900/85 p-2 backdrop-blur-xl xl:hidden">
          {followCard}
          {roadCard}
        </div>
      )}

      <div className="absolute inset-x-4 bottom-4 z-10">
        {replay.loading && runId && (
          <div className="mb-2 inline-flex rounded-xl bg-ink-900/85 px-3 py-2 backdrop-blur">
            <Spinner label="loading simulation replay…" />
          </div>
        )}
        <PlaybackBar
          time={pb.time}
          tMin={0}
          tMax={replay.tMax}
          playing={pb.playing}
          onPlay={pb.setPlaying}
          onSeek={pb.seek}
          speed={pb.speed}
          onSpeed={pb.setSpeed}
          markers={markers}
          format={fmt}
          unit={hour !== null ? "clock" : "sim"}
          speeds={long ? [60, 300, 900, 1800] : [10, 30, 60, 120]}
          extra={
            closures.length ? (
              <Badge tone="red">road closed</Badge>
            ) : sc?.incident ? (
              <Badge tone="green">road open</Badge>
            ) : null
          }
        />
      </div>
    </div>
  );
}
