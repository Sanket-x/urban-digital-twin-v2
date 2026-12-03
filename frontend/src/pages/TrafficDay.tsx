import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Area, AreaChart, CartesianGrid, Line, ComposedChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CalendarClock, Moon, Sun, Sunrise, Sunset } from "lucide-react";
import { api } from "../lib/api";
import { useBuildings, useDemandSource, useGeometry, useJob, usePlaybackKeys, useV2Config } from "../lib/hooks";
import { clockHour, clockLabel, useReplay } from "../lib/useReplay";
import { usePlayback } from "../lib/usePlayback";
import TwinMap, { TYPE_STYLE } from "../components/TwinMap";
import PlaybackBar from "../components/PlaybackBar";
import { Badge, Card, Kpi, Spinner } from "../components/ui";
import { floorIndex, fmtNum } from "../lib/util";

const SHOWCASE_NAME = "Showcase 24-hour weekday (mixed traffic)";

function DayIcon({ h }: { h: number }) {
  if (h >= 5 && h < 7) return <Sunrise className="text-amber-300" size={22} />;
  if (h >= 7 && h < 17.5) return <Sun className="text-yellow-300" size={22} />;
  if (h >= 17.5 && h < 19.5) return <Sunset className="text-orange-400" size={22} />;
  return <Moon className="text-sky-300" size={22} />;
}

export default function TrafficDay() {
  const qc = useQueryClient();
  const geom = useGeometry();
  const v2 = useV2Config();
  const demand = useDemandSource();
  const bld = useBuildings();
  const runs = useQuery({ queryKey: ["runs", "day24"], queryFn: () => api.runs({ q: "24-hour", limit: 20 }) });
  const run = runs.data?.runs.find((r) => r.name === SHOWCASE_NAME && r.animated) ?? runs.data?.runs.find((r) => r.clock_start === 0 && r.animated);
  const [tNow, setTNow] = useState(7 * 3600);
  const replay = useReplay(run?.run_id, tNow);
  const pb = usePlayback(0, replay.tMax, { autoplay: true, speed: 300 });
  const [started, setStarted] = useState(false);
  useEffect(() => {
    if (run && !started && replay.detail?.run_id === run.run_id && replay.tMax > 8 * 3600) {
      pb.seek(7 * 3600);
      pb.setPlaying(true);
      setStarted(true);
    }
  }, [run, started, replay.detail, replay.tMax]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setTNow(pb.time), [Math.floor(pb.time / 300)]); // eslint-disable-line react-hooks/exhaustive-deps
  usePlaybackKeys({ playing: pb.playing, setPlaying: pb.setPlaying, seek: pb.seek, time: pb.time, step: 900 });
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, () => {
    setJobId(null);
    qc.invalidateQueries({ queryKey: ["runs"] });
  });

  const sc = replay.detail?.scenario;
  const hour = clockHour(sc?.clock_start ?? 0, pb.time) ?? 0;
  const td = v2.data?.traffic_day;
  const peak = td?.peak_vph.india_mixed ?? 3600;

  const curve = useMemo(() => {
    if (!td) return [];
    const byHour: Record<number, { n: number; sum: number }> = {};
    if (replay.ts) {
      replay.ts.time.forEach((t, i) => {
        const h = Math.floor(t / 3600);
        byHour[h] = byHour[h] ?? { n: 0, sum: 0 };
        byHour[h].n++;
        byHour[h].sum += replay.ts!.running[i];
      });
    }
    const spd: Record<number, { n: number; sum: number }> = {};
    if (replay.ts) {
      replay.ts.time.forEach((t, i) => {
        const v = replay.ts!.meanSpeed[i];
        if (v == null) return;
        const h = Math.floor(t / 3600);
        spd[h] = spd[h] ?? { n: 0, sum: 0 };
        spd[h].n++;
        spd[h].sum += v;
      });
    }
    return td.weekday.map((m, h) => ({
      h,
      label: `${String(h).padStart(2, "0")}:00`,
      demand: Math.round(m * peak),
      running: byHour[h] ? Math.round(byHour[h].sum / byHour[h].n) : null,
      speed: spd[h] ? +((spd[h].sum / spd[h].n) * 3.6).toFixed(1) : null,
    }));
  }, [td, peak, replay.ts]);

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
  }, [replay.traj, Math.floor(pb.time / 10)]); // eslint-disable-line react-hooks/exhaustive-deps

  const generate = async () => {
    const observed = v2.data?.demand_source === "observed";
    const r = await api.createRun({
      name: observed ? "Showcase 24-hour weekday (measured curve)" : SHOWCASE_NAME,
      package: "full_day", vehicle_mix: observed ? "car_only" : "india_mixed", seed: 1, with_baseline: false,
    });
    setJobId(r.job_id);
  };

  if (!geom.data) return <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>;

  return (
    <div className="relative h-full">
      <TwinMap
        className="absolute inset-0"
        geometry={geom.data}
        time={pb.time}
        edgeStates={replay.edges}
        trajectories={replay.traj}
        signals={replay.signals}
        toggles={{ congestion: true, trails: true, vehicles: true, signals: true, heat: false, buildings: true, pois: true }}
        colorMode="type"
        buildings={bld.data}
        pois={v2.data?.pois}
        clockHour={run ? hour : 9}
        autoRotate={!run}
      />

      <motion.div initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} className="pointer-events-none absolute left-1/2 top-4 z-10 -translate-x-1/2 text-center">
        <div className="rounded-2xl border border-white/10 bg-ink-900/80 px-6 py-2.5 backdrop-blur">
          <div className="flex items-center justify-center gap-3">
            <DayIcon h={hour} />
            <span className="font-mono text-4xl font-bold tracking-wider text-white">{run ? clockLabel(0, pb.time) : "--:--"}</span>
          </div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-slate-400">a simulated weekday in {demand.label || "Greater Noida"}</div>
        </div>
      </motion.div>

      <div className="absolute left-4 top-4 z-10 w-80 space-y-3">
        <Card className="space-y-3 p-4">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-cyan">Traffic day</div>
            <div className="mt-1 text-sm font-semibold text-white">
              {demand.observed ? "24 hours of traffic from real counts" : "24 hours of mixed Indian traffic"}
            </div>
            <div className="mt-1 flex flex-wrap gap-1">
              <Badge tone="amber">{demand.observed ? "measured day curve, not calibrated" : "assumed day curve"}</Badge>
              <Badge tone="cyan">peak {peak.toLocaleString()} veh/h</Badge>
              <Badge>{demand.observed ? "cars" : "synthetic"}</Badge>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {td?.packages.filter((p) => p.hours < 24).map((p) => (
              <button key={p.id} onClick={() => pb.seek(p.start * 3600)} disabled={!run}
                className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 py-1.5 text-left text-[11px] font-semibold text-slate-200 hover:border-cyan-400/40 disabled:opacity-40">
                <CalendarClock size={12} className="text-neon-cyan" /> {p.label} <span className="ml-auto font-mono text-slate-500">{String(p.start).padStart(2, "0")}h</span>
              </button>
            ))}
          </div>
          {typeCounts && (
            <div className="grid grid-cols-2 gap-1 text-[11px] text-slate-400">
              {TYPE_STYLE.slice(0, 5).map((t, i) => (demand.observed && i > 0) ? null : (
                <span key={t.id} className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: `rgb(${t.color.join(",")})` }} />
                  {t.label}
                  <b className="ml-auto text-slate-200">{typeCounts[i]}</b>
                </span>
              ))}
            </div>
          )}
          {!run && (
            <div className="space-y-2 rounded-xl border border-amber-400/20 bg-amber-400/10 p-3 text-xs text-amber-100">
              {runs.isLoading ? "Looking for the 24-hour run…" : "The 24-hour showcase run has not been recorded yet (it takes about 30 minutes)."}
              {job ? (
                <div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                    <div className="h-full bg-amber-300 transition-all" style={{ width: `${(job.progress ?? 0) * 100}%` }} />
                  </div>
                  <div className="mt-1">simulating… {clockLabel(0, job.sim_time ?? 0)} of 24:00</div>
                </div>
              ) : (
                !runs.isLoading && (
                  <button onClick={generate} className="w-full rounded-lg bg-amber-300 px-3 py-1.5 font-semibold text-ink-950">Record the 24-hour day</button>
                )
              )}
            </div>
          )}
        </Card>
      </div>

      {run && (
        <div className="absolute right-4 top-4 z-10 hidden w-96 space-y-3 xl:block">
          <Card className="space-y-3 p-4">
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-violet">Now</div>
            <div className="grid grid-cols-3 gap-2">
              <Kpi label="In network" value={fmtNum(live?.running, 0)} unit="veh" />
              <Kpi label="Queued" value={fmtNum(live?.halting, 0)} unit="veh" tone="red" />
              <Kpi label="Avg speed" value={live?.speed ? (live.speed * 3.6).toFixed(0) : "–"} unit="km/h" tone="green" />
            </div>
            <div className="text-[11px] font-semibold text-slate-300">Demand curve ({demand.observed ? "measured counts" : "assumed"}) vs vehicles in the simulation</div>
            <ResponsiveContainer width="100%" height={170}>
              <ComposedChart data={curve} margin={{ top: 6, right: 6, bottom: 0, left: -14 }}>
                <defs>
                  <linearGradient id="gDem" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#a78bfa" stopOpacity={0.45} />
                    <stop offset="100%" stopColor="#a78bfa" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
                <XAxis dataKey="h" tickFormatter={(h) => `${h}h`} stroke="#64748b" fontSize={10} />
                <YAxis stroke="#64748b" fontSize={10} />
                <Tooltip contentStyle={{ background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 }}
                  labelFormatter={(h) => `${String(h).padStart(2, "0")}:00`} />
                <Area dataKey="demand" name="demand (veh/h)" stroke="#a78bfa" fill="url(#gDem)" strokeWidth={2} isAnimationActive={false} />
                <Line dataKey="running" name="vehicles in network (avg)" stroke="#22d3ee" strokeWidth={2} dot={false} isAnimationActive={false} />
                <ReferenceLine x={Math.floor(hour)} stroke="#fbbf24" strokeWidth={2} />
              </ComposedChart>
            </ResponsiveContainer>
            <div className="text-[11px] font-semibold text-slate-300">Average speed by hour (km/h)</div>
            <ResponsiveContainer width="100%" height={100}>
              <AreaChart data={curve} margin={{ top: 4, right: 6, bottom: 0, left: -14 }}>
                <XAxis dataKey="h" tickFormatter={(h) => `${h}h`} stroke="#64748b" fontSize={10} />
                <YAxis stroke="#64748b" fontSize={10} domain={[0, "auto"]} />
                <Area dataKey="speed" stroke="#34d399" fill="rgba(52,211,153,0.15)" strokeWidth={2} isAnimationActive={false} />
                <ReferenceLine x={Math.floor(hour)} stroke="#fbbf24" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
            <div className="text-[10px] leading-relaxed text-slate-500">
              {demand.observed
                ? "The 24-hour shape is the city's measured hourly detector-count curve; the simulated demand is fitted to real counts but not calibrated yet."
                : "The 24-hour shape and the vehicle mix are assumptions until field counts exist; the model is calibrated so the peak hour is congested but stable (experiment E0b)."}
            </div>
            <Link to={`/live?run=${run.run_id}`} className="block text-center text-[11px] font-semibold text-violet-300 hover:text-white">Open in Live Twin (all layers) →</Link>
          </Card>
        </div>
      )}

      {run && (
        <div className="absolute inset-x-4 bottom-4 z-10">
          {replay.loading && (
            <div className="mb-2 inline-flex rounded-xl bg-ink-900/85 px-3 py-2 backdrop-blur">
              <Spinner label="loading the day…" />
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
            format={(t) => clockLabel(0, t)}
            unit="clock"
            speeds={[60, 300, 900, 1800]}
            markers={(td?.packages ?? []).filter((p) => p.hours < 24).map((p) => ({ t: p.start * 3600, label: p.label, color: "#a78bfa" }))}
          />
        </div>
      )}
    </div>
  );
}
