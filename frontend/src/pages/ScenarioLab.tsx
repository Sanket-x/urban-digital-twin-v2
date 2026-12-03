import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import clsx from "clsx";
import {
  Ambulance, Ban, Bus, CalendarClock, Car, CheckCircle2, CloudFog, CloudRain, CloudSun, Columns2, Construction,
  Crown, Droplets, FileText, Gauge, MapPinned, Play, Plus, Radio, Rocket, Siren, Split, Sun, TrafficCone, Trash2,
  Users, XCircle, Zap,
} from "lucide-react";
import { api, networkId, type Job, type V2Config } from "../lib/api";
import { useBuildings, useDemandSource, useGeometry, useJob, useV2Config } from "../lib/hooks";
import { clockLabel } from "../lib/useReplay";
import TwinMap from "../components/TwinMap";
import { Card, ErrorBox, Kpi, ProvenanceNote, Segmented, Spinner, Toggle } from "../components/ui";
import { fmtNum, pct } from "../lib/util";

const LEVEL_TEXT: Record<string, string> = {
  low: "Free-flowing off-peak traffic",
  medium: "Moderate daytime traffic",
  peak: "Near capacity, peaked hour",
};
const RESPONSE_ICON: Record<string, typeof Ban> = { none: Ban, broadcast: Radio, dynamic: Gauge, predictive: Rocket, split: Split };
const WEATHER_ICON: Record<string, typeof Ban> = { clear: Sun, light_rain: CloudSun, heavy_rain: CloudRain, fog: CloudFog };
const DISRUPTION_ICON: Record<string, typeof Ban> = {
  closure: TrafficCone, lane_closure: Construction, accident: Siren, waterlogging: Droplets, vip: Crown, signal_failure: Zap,
};

interface Disruption {
  kind: string;
  edges: string[];
  tls: string[];
  start: number; // minutes from the start of the simulated window
  end: number;
  lanes: number;
  speed_kmh: number | null;
}

type Pick = { kind: "disruption"; index: number } | { kind: "amb_origin" } | { kind: "amb_dest" } | null;

function Ring({ value }: { value: number }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  return (
    <svg width="132" height="132" viewBox="0 0 132 132" className="drop-shadow-[0_0_20px_rgba(34,211,238,0.35)]">
      <circle cx="66" cy="66" r={r} stroke="rgba(255,255,255,0.08)" strokeWidth="10" fill="none" />
      <circle cx="66" cy="66" r={r} stroke="url(#ringg)" strokeWidth="10" fill="none" strokeLinecap="round"
        strokeDasharray={c} strokeDashoffset={c * (1 - value)} transform="rotate(-90 66 66)" style={{ transition: "stroke-dashoffset 0.4s" }} />
      <defs>
        <linearGradient id="ringg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#22d3ee" />
          <stop offset="1" stopColor="#a78bfa" />
        </linearGradient>
      </defs>
      <text x="66" y="72" textAnchor="middle" className="fill-white font-mono text-xl font-bold">{Math.round(value * 100)}%</text>
    </svg>
  );
}

export function OptionCard({ active, onClick, title, sub, icon: Icon, tone = "cyan", disabled = false }: {
  active: boolean; onClick: () => void; title: string; sub: string; icon?: typeof Ban; tone?: string; disabled?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={clsx(
        "relative rounded-xl border p-3 text-left transition-all disabled:cursor-not-allowed disabled:opacity-40",
        active ? "border-cyan-400/50 bg-gradient-to-br from-cyan-400/15 to-violet-400/10 shadow-glow" : "border-white/10 bg-white/[0.03] hover:border-white/20 hover:bg-white/[0.06]",
      )}
    >
      <div className="flex items-center gap-2 text-sm font-semibold text-white">
        {Icon && <Icon size={15} className={tone === "red" ? "text-rose-400" : tone === "amber" ? "text-amber-300" : "text-neon-cyan"} />}
        {title}
      </div>
      <div className="mt-1 text-[11px] leading-snug text-slate-400">{sub}</div>
      {active && <CheckCircle2 size={15} className="absolute right-2.5 top-2.5 text-neon-cyan" />}
    </button>
  );
}

function Section({ n, title, children, right }: { n: number; title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <Card className="space-y-3 p-4">
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          {n} · {title}
        </div>
        {right}
      </div>
      {children}
    </Card>
  );
}

function Slider({ label, value, min, max, step = 1, onChange, fmt }: {
  label: string; value: number; min: number; max: number; step?: number; onChange: (v: number) => void; fmt?: (v: number) => string;
}) {
  return (
    <label className="block text-xs text-slate-400">
      {label} <b className="font-mono text-white">{fmt ? fmt(value) : value}</b>
      <input type="range" className="slider mt-2 w-full" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

function eventsForWindow(cfg: V2Config, ids: string[], clockStart: number | null, durationS: number) {
  const out: { poi: string; start: number; end: number; vehicles: number; direction: string; mix: string }[] = [];
  const skipped: string[] = [];
  for (const id of ids) {
    const p = cfg.event_presets.find((e) => e.id === id);
    if (!p) continue;
    for (const ev of p.events) {
      let s: number;
      let e: number;
      if (ev.from_hour === null || ev.to_hour === null) {
        s = Math.min(600, durationS / 4);
        e = Math.min(durationS, s + (ev.duration_h ?? 1) * 3600);
      } else {
        if (clockStart === null) {
          skipped.push(p.label);
          continue;
        }
        s = (((ev.from_hour - clockStart) % 24) + 24) % 24 * 3600;
        e = s + (ev.to_hour - ev.from_hour) * 3600;
        if (s >= durationS) {
          skipped.push(p.label);
          continue;
        }
        e = Math.min(e, durationS);
      }
      out.push({ poi: ev.poi, start: Math.round(s), end: Math.round(e), vehicles: ev.vehicles, direction: ev.direction, mix: ev.mix ?? "default" });
    }
  }
  return { events: out, skipped: [...new Set(skipped)] };
}

export default function ScenarioLab() {
  const qc = useQueryClient();
  const cfg = useQuery({ queryKey: ["config"], queryFn: api.config });
  const v2 = useV2Config();
  const demand = useDemandSource();
  const geom = useGeometry();
  const bld = useBuildings();
  const [mode, setMode] = useState<"hour" | "day">("hour");
  const [level, setLevel] = useState("peak");
  const [pkg, setPkg] = useState("morning_rush");
  const [dayType, setDayType] = useState("weekday");
  const [mix, setMix] = useState("car_only");
  const [seed, setSeed] = useState(1);
  const [weather, setWeather] = useState("clear");
  const [disr, setDisr] = useState<Disruption[]>([]);
  const [pick, setPick] = useState<Pick>(null);
  const [eventIds, setEventIds] = useState<string[]>([]);
  const [oddEven, setOddEven] = useState(0);
  const [busShift, setBusShift] = useState(0);
  const [truckBan, setTruckBan] = useState(false);
  const [amb, setAmb] = useState(false);
  const [ambOrigin, setAmbOrigin] = useState<string | null>(null);
  const [ambDest, setAmbDest] = useState<string | null>(null);
  const [ambDepart, setAmbDepart] = useState(25);
  const [corridor, setCorridor] = useState(true);
  const [response, setResponse] = useState("none");
  const [compliance, setCompliance] = useState(0.5);
  const [period, setPeriod] = useState(180);
  const [split1, setSplit1] = useState(0.4);
  const [split2, setSplit2] = useState(0.3);
  const [plan, setPlan] = useState("default");
  const [baselineMode, setBaselineMode] = useState("normal");
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Job | null>(null);

  const pk = v2.data?.traffic_day?.packages.find((p) => p.id === pkg);
  const clockStart = mode === "day" ? pk?.clock_start ?? null : null;
  const durationS = mode === "day" ? pk?.demand_duration ?? 3600 : cfg.data?.demand_duration ?? 3600;
  const durMin = Math.round(durationS / 60);
  const fmtMin = (m: number) => clockLabel(clockStart, m * 60);
  const sites = cfg.data?.sites ?? [];

  const firstClosure = disr[0]?.kind === "closure" || disr[0]?.kind === "vip" ? disr[0].edges[0] : null;
  const detour = useQuery({ queryKey: ["detour", firstClosure], queryFn: () => api.detour(networkId(), firstClosure!), enabled: !!firstClosure });
  const job = useJob(jobId, (j) => {
    setJobId(null);
    if (j.status === "done") setDone(j);
    else setError(j.error ?? "simulation failed");
    qc.invalidateQueries({ queryKey: ["runs"] });
    qc.invalidateQueries({ queryKey: ["status"] });
  });
  const cmp = useQuery({
    queryKey: ["cmp", done?.baseline?.run_id, done?.result?.run_id],
    queryFn: () => api.compare(done!.baseline!.run_id, done!.result!.run_id),
    enabled: !!done?.baseline?.run_id && !!done?.result?.run_id,
  });

  const tlsByEdge = useMemo(() => {
    const m = new Map<string, string>();
    geom.data?.links.forEach((l) => m.set(l.lane.replace(/_\d+$/, ""), l.tls));
    return m;
  }, [geom.data]);
  const edgeLabel = (id: string) => {
    const e = geom.data?.edges.find((x) => x.id === id);
    return e ? `${e.name || e.type} · ${Math.round(e.length)} m` : id;
  };

  const onMapClick = (edgeId: string) => {
    if (!pick) return;
    if (pick.kind === "amb_origin") {
      setAmbOrigin(edgeId);
      setPick({ kind: "amb_dest" });
      return;
    }
    if (pick.kind === "amb_dest") {
      setAmbDest(edgeId);
      setPick(null);
      return;
    }
    setDisr((ds) =>
      ds.map((d, i) => {
        if (i !== pick.index) return d;
        if (d.kind === "signal_failure") {
          const tl = tlsByEdge.get(edgeId);
          return tl ? { ...d, tls: [tl], edges: [edgeId] } : d;
        }
        if (d.kind === "vip") return { ...d, edges: d.edges.includes(edgeId) ? d.edges.filter((x) => x !== edgeId) : [...d.edges, edgeId] };
        return { ...d, edges: [edgeId] };
      }),
    );
    const d = disr[pick.index];
    if (d && d.kind !== "vip") setPick(null);
  };

  const addDisruption = (kind: string) => {
    const base: Disruption = { kind, edges: [], tls: [], start: Math.min(10, durMin - 5), end: Math.min(40, durMin), lanes: 1, speed_kmh: null };
    if (kind === "accident") base.end = base.start + 20;
    if (kind === "waterlogging") base.speed_kmh = 10;
    if (kind === "lane_closure") base.speed_kmh = 30;
    if (kind === "vip") base.end = base.start + 15;
    setDisr([...disr, base]);
    setPick({ kind: "disruption", index: disr.length });
  };

  const evs = v2.data ? eventsForWindow(v2.data, eventIds, clockStart, durationS) : { events: [], skipped: [] };
  const hasDisruption = disr.length > 0;
  const effectiveResponse = hasDisruption ? response : "none";
  const primaryIsClosure = disr[0]?.kind === "closure" || disr[0]?.kind === "vip";
  const validation = (() => {
    for (const [i, d] of disr.entries()) {
      if (d.kind === "signal_failure" ? !d.tls.length : !d.edges.length)
        return `Disruption ${i + 1}: click a ${d.kind === "signal_failure" ? "signalised road" : "road"} on the map.`;
      if (d.end <= d.start) return `Disruption ${i + 1} must end after it starts.`;
      if (d.start * 60 >= durationS) return `Disruption ${i + 1} must start inside the simulated window.`;
    }
    if (amb && (!ambOrigin || !ambDest)) return "Pick the ambulance start and the hospital on the map (or from the lists).";
    if (effectiveResponse === "split" && !primaryIsClosure) return "The smart split needs a road closure as the first disruption.";
    if (effectiveResponse === "split" && split1 + split2 > 1) return "Split shares must add up to at most 100 %.";
    return null;
  })();

  const submit = async () => {
    setError(null);
    setDone(null);
    const tags = [
      mode === "day" ? pk?.label : level,
      mix !== "car_only" ? "mixed" : null,
      weather !== "clear" ? weather.replace("_", " ") : null,
      ...disr.map((d) => d.kind.replace("_", " ")),
      eventIds.length ? "event" : null,
      oddEven || busShift || truckBan ? "policy" : null,
      amb ? (corridor ? "ambulance corridor" : "ambulance") : null,
      effectiveResponse !== "none" ? effectiveResponse : null,
      plan !== "default" ? plan : null,
    ].filter(Boolean);
    try {
      const r = await api.createRun({
        name: `Lab · ${tags.join(" · ")}`.slice(0, 80),
        level: mode === "hour" ? level : null,
        package: mode === "day" ? pkg : null,
        day_type: dayType,
        vehicle_mix: mix,
        weather,
        seed,
        disruptions: disr.map((d) => ({
          kind: d.kind, edges: d.edges, tls: d.tls, start: d.start * 60, end: d.end * 60,
          lanes: d.kind === "waterlogging" ? d.lanes : d.lanes, speed_kmh: d.speed_kmh,
        })),
        events: evs.events,
        policy: oddEven || busShift || truckBan ? { odd_even: oddEven, bus_shift: busShift, truck_ban: truckBan ? [8, 22] : null } : null,
        emergency: amb ? { origin: ambOrigin, destination: ambDest, depart: ambDepart * 60, preemption: corridor } : null,
        response: effectiveResponse,
        compliance,
        period,
        min_gain: 0.1,
        split: effectiveResponse === "split" ? [split1, split2].filter((x) => x > 0) : [],
        signal_plan: plan,
        with_baseline: true,
        baseline_mode: baselineMode,
      });
      setJobId(r.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const keyRows = cmp.data?.rows.filter((r) => ["total_delay_veh_h", "mean_travel_time_s", "throughput_veh_h", "trips_unfinished", "teleports", "max_edge_queue_veh"].includes(r.key)) ?? [];
  const ambRow = done?.result?.metrics?.ambulance_travel_time_s;
  const pois = v2.data?.pois ?? [];
  const hospitals = pois.filter((p) => p.kind === "hospital");
  const metros = pois.filter((p) => p.kind === "metro");
  const highlight = [...sites.map((s) => s.edge)];
  const selected = [...disr.flatMap((d) => d.edges), ...(ambOrigin ? [ambOrigin] : []), ...(ambDest ? [ambDest] : [])];
  const closures = disr.filter((d) => d.kind === "closure" || d.kind === "vip").flatMap((d) => d.edges);

  const baselineOptions = [
    { value: "normal", label: "Same conditions, no disruption" },
    ...(weather !== "clear" ? [{ value: "clear_weather", label: "Clear weather" }] : []),
    ...(evs.events.length ? [{ value: "no_events", label: "Without the event" }] : []),
    ...(oddEven || busShift || truckBan ? [{ value: "no_policy", label: "Without the policy" }] : []),
    ...(mix !== "car_only" ? [{ value: "car_only", label: "Cars only" }] : []),
  ];

  return (
    <div className="grid min-h-full gap-4 p-4 xl:grid-cols-[1fr_480px]">
      <Card className="relative min-h-[460px] overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-2rem)]">
        {geom.data ? (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            toggles={{ congestion: false, trails: false, vehicles: false, signals: true, heat: false, buildings: true, pois: true }}
            buildings={bld.data}
            pois={pois}
            clockHour={clockStart !== null ? (clockStart + 0.5) % 24 : null}
            highlightEdges={[...highlight, ...selected]}
            closures={closures}
            detours={detour.data?.routes.map((r) => r.edges) ?? []}
            onEdgeClick={(e) => onMapClick(e.id)}
            pitch={40}
          />
        ) : (
          <div className="grid h-full place-items-center">
            <Spinner label="loading network" />
          </div>
        )}
        <div className="pointer-events-none absolute left-4 top-4 max-w-sm rounded-xl border border-white/10 bg-ink-900/85 p-3 text-xs text-slate-300 backdrop-blur">
          <div className="mb-1 flex items-center gap-2 font-semibold text-white">
            <MapPinned size={14} className="text-neon-cyan" />
            {pick
              ? pick.kind === "amb_origin"
                ? "Click where the ambulance starts"
                : pick.kind === "amb_dest"
                  ? "Click the road at the hospital"
                  : disr[pick.index]?.kind === "vip"
                    ? "Click every road of the VIP route (click again to remove)"
                    : disr[pick.index]?.kind === "signal_failure"
                      ? "Click a road that ends at a signal"
                      : "Click the road for this disruption"
              : "Add a disruption, then click roads on the map"}
          </div>
          White = preset closure sites · red pulse = closed road · violet = detours · letters = hospitals (H), metro (M){demand.observed ? "" : ", Expo (E)"}
          {firstClosure && detour.data?.routes[0] && (
            <div className="mt-1.5 text-violet-200">
              Shortest detour: <b>{(detour.data.routes[0].length_m / 1000).toFixed(2)} km</b>
            </div>
          )}
        </div>
      </Card>

      <div className="space-y-4">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-cyan">Scenario lab</div>
          <h1 className="text-2xl font-bold text-white">Design a what-if experiment</h1>
          <p className="mt-1 text-sm text-slate-400">
            SUMO runs your scenario plus a matching reference with the same random traffic, then you can watch both, compare them and read an AI report.
          </p>
        </div>

        <Section n={1} title={`When & how much traffic (${demand.word})`} right={
          <Segmented options={[{ value: "hour" as const, label: "Classic hour" }, { value: "day" as const, label: "Time of day" }]} value={mode} onChange={setMode} />
        }>
          {mode === "hour" ? (
            <div className="grid grid-cols-3 gap-2">
              {cfg.data?.levels.map((l) => (
                <OptionCard key={l.id} active={level === l.id} onClick={() => setLevel(l.id)} title={`${l.id[0].toUpperCase()}${l.id.slice(1)}`} sub={`${l.vph.toLocaleString()} veh/h · ${LEVEL_TEXT[l.id] ?? l.profile}`} />
              ))}
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {v2.data?.traffic_day?.packages.map((p) => (
                  <OptionCard key={p.id} active={pkg === p.id} onClick={() => setPkg(p.id)} icon={CalendarClock} title={p.label}
                    sub={p.hours >= 24 ? "00:00-24:00 (long run)" : `${clockLabel(p.start, 0)}-${clockLabel(p.start, p.hours * 3600)} + ${v2.data!.traffic_day!.warmup_min} min warm-up`} />
                ))}
              </div>
              <div className="flex items-center justify-between text-xs text-slate-400">
                Day
                <Segmented options={[{ value: "weekday", label: "Weekday" }, { value: "weekend", label: "Weekend" }]} value={dayType} onChange={setDayType} />
              </div>
              {pkg === "full_day" && <div className="text-[11px] text-amber-200">A 24-hour run takes several minutes (longer with mixed traffic).</div>}
            </>
          )}
          <div className="grid grid-cols-2 gap-2">
            <OptionCard active={mix === "car_only"} onClick={() => setMix("car_only")} icon={Car} title="Cars only" sub={v2.data?.demand_source === "observed" ? "Car demand fitted to the real counts" : "Original model (all experiments E0-E3)"} />
            {v2.data?.demand_source !== "observed" && (
              <OptionCard active={mix === "india_mixed"} onClick={() => setMix("india_mixed")} icon={Bus} tone="amber" title="Indian mixed traffic"
                sub="Two-wheelers, cars, autos, buses, trucks (assumed shares)" />
            )}
          </div>
          <label className="flex items-center justify-between text-xs text-slate-400">
            Random seed (same seed = identical traffic)
            <input type="number" min={0} value={seed} onChange={(e) => setSeed(Math.max(0, Number(e.target.value)))} className="w-24 rounded-lg border border-white/10 bg-ink-950/70 px-2 py-1 text-right font-mono" />
          </label>
        </Section>

        <Section n={2} title="Weather">
          <div className="grid grid-cols-2 gap-2">
            {v2.data?.weather.map((w) => (
              <OptionCard key={w.id} active={weather === w.id} onClick={() => setWeather(w.id)} icon={WEATHER_ICON[w.id]} title={w.label}
                sub={w.id === "clear" ? "Reference" : `speed −${Math.round(w.speed_reduction * 100)} %, capacity −${(w.capacity_reduction * 100).toFixed(0)} % (published factors)`} />
            ))}
          </div>
        </Section>

        <Section n={3} title="Disruptions">
          <div className="grid grid-cols-3 gap-2">
            {v2.data?.disruptions.map((d) => {
              const Icon = DISRUPTION_ICON[d.id] ?? TrafficCone;
              return (
                <button key={d.id} onClick={() => addDisruption(d.id)} title={d.desc}
                  className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 py-2 text-left text-[11px] font-semibold text-slate-200 hover:border-rose-400/40 hover:bg-rose-400/10">
                  <Plus size={12} className="text-rose-300" /> <Icon size={13} className="text-rose-300" /> {d.label}
                </button>
              );
            })}
          </div>
          {sites.length > 0 && disr.length === 0 && (
            <div className="flex flex-wrap gap-1 text-[11px] text-slate-400">
              Quick: close a studied site
              {sites.map((s) => (
                <button key={s.id} title={s.label} onClick={() => setDisr([{ kind: "closure", edges: [s.edge], tls: [], start: 10, end: 40, lanes: 1, speed_kmh: null }])}
                  className="rounded-full border border-white/10 px-2 py-0.5 text-slate-300 hover:border-cyan-400/40">
                  {/* the demo city's sites are named by severity (mild/moderate/severe); real cities' by their road */}
                  {demand.observed ? s.label : s.id}
                </button>
              ))}
            </div>
          )}
          {disr.map((d, i) => {
            const Icon = DISRUPTION_ICON[d.kind] ?? TrafficCone;
            const meta = v2.data?.disruptions.find((x) => x.id === d.kind);
            const upd = (p: Partial<Disruption>) => setDisr(disr.map((x, j) => (j === i ? { ...x, ...p } : x)));
            const picking = pick?.kind === "disruption" && pick.index === i;
            return (
              <div key={i} className={clsx("space-y-2 rounded-xl border p-3", picking ? "border-rose-400/60 bg-rose-400/10" : "border-white/10 bg-ink-950/40")}>
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-white"><Icon size={14} className="text-rose-300" /> {i + 1}. {meta?.label}{i === 0 && <span className="text-[10px] text-slate-500">(primary)</span>}</span>
                  <span className="flex gap-2">
                    <button onClick={() => setPick(picking ? null : { kind: "disruption", index: i })} className="text-cyan-300 hover:text-white">{picking ? "done" : "pick on map"}</button>
                    <button onClick={() => { setDisr(disr.filter((_, j) => j !== i)); setPick(null); }} className="text-slate-500 hover:text-rose-300" aria-label="Remove disruption"><Trash2 size={13} /></button>
                  </span>
                </div>
                <div className="text-[11px] text-slate-400">
                  {d.kind === "signal_failure"
                    ? d.tls.length ? `Signal ${d.tls[0]} (at ${edgeLabel(d.edges[0])})` : "No signal chosen yet"
                    : d.edges.length ? d.edges.map(edgeLabel).join(" → ").slice(0, 160) : "No road chosen yet"}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Slider label="from" value={d.start} min={0} max={Math.max(1, durMin - 5)} onChange={(v) => upd({ start: v })} fmt={fmtMin} />
                  <Slider label="until" value={d.end} min={5} max={durMin + 30} onChange={(v) => upd({ end: v })} fmt={fmtMin} />
                </div>
                {(d.kind === "lane_closure" || d.kind === "accident" || d.kind === "waterlogging") && (
                  <div className="grid grid-cols-2 gap-3">
                    <Slider label={d.kind === "waterlogging" ? "lanes flooded shut" : "lanes closed"} value={d.lanes} min={d.kind === "waterlogging" ? 0 : 1} max={3} onChange={(v) => upd({ lanes: v })} />
                    <Slider label="speed on open lanes" value={d.speed_kmh ?? (d.kind === "accident" ? 20 : 30)} min={5} max={50} onChange={(v) => upd({ speed_kmh: v })} fmt={(v) => `${v} km/h`} />
                  </div>
                )}
              </div>
            );
          })}
        </Section>

        <Section n={4} title="Demand events (illustrative volumes)">
          <div className="grid grid-cols-2 gap-2">
            {v2.data?.event_presets.map((e) => (
              <OptionCard key={e.id} active={eventIds.includes(e.id)} onClick={() => setEventIds(eventIds.includes(e.id) ? eventIds.filter((x) => x !== e.id) : [...eventIds, e.id])}
                icon={Users} tone="amber" title={e.label} sub={e.desc} />
            ))}
          </div>
          {evs.skipped.length > 0 && (
            <div className="text-[11px] text-amber-200">Not in the simulated time window: {evs.skipped.join(", ")} (choose "Time of day" with a matching package).</div>
          )}
        </Section>

        <Section n={5} title="Traffic policy (what-if)">
          <div className="grid grid-cols-2 gap-3">
            <Slider label="Odd-even: car trips removed" value={oddEven} min={0} max={0.5} step={0.05} onChange={setOddEven} fmt={(v) => `${Math.round(v * 100)} %`} />
            <Slider label="Car trips moved to buses" value={busShift} min={0} max={0.4} step={0.05} onChange={setBusShift} fmt={(v) => `${Math.round(v * 100)} %`} />
          </div>
          {/* cities with real counts simulate cars only, so a truck ban would change nothing there */}
          {v2.data?.demand_source !== "observed" && (
            <Toggle on={truckBan} onChange={setTruckBan} label="No-entry for trucks 08:00-22:00 (needs Time of day + mixed traffic)" color="#a78bfa" />
          )}
        </Section>

        <Section n={6} title="Ambulance green corridor" right={<Toggle on={amb} onChange={(v) => {
          setAmb(v);
          if (v && !ambOrigin) setPick({ kind: "amb_origin" });
          if (!v && (pick?.kind === "amb_origin" || pick?.kind === "amb_dest")) setPick(null);
        }} label="" ariaLabel="Ambulance green corridor" color="#f43f5e" />}>
          {amb ? (
            <>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <label className="text-slate-400">Start
                  <select value={ambOrigin ?? ""} onChange={(e) => setAmbOrigin(e.target.value || null)} className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200">
                    <option value="">{ambOrigin ? edgeLabel(ambOrigin) : "click map or choose…"}</option>
                    {metros.map((m) => <option key={m.id} value={m.edges[0]}>near {m.name} metro</option>)}
                  </select>
                </label>
                <label className="text-slate-400">Hospital
                  <select value={ambDest ?? ""} onChange={(e) => setAmbDest(e.target.value || null)} className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200">
                    <option value="">{ambDest ? edgeLabel(ambDest) : "click map or choose…"}</option>
                    {hospitals.map((h) => <option key={h.id} value={h.edges[0]}>{h.name}</option>)}
                  </select>
                </label>
              </div>
              <Slider label="departs at" value={ambDepart} min={1} max={Math.max(2, durMin - 5)} onChange={setAmbDepart} fmt={fmtMin} />
              <Toggle on={corridor} onChange={setCorridor} label="Green corridor (signals turn green ahead of it)" color="#34d399" />
              <button onClick={() => setPick({ kind: "amb_origin" })} className="text-[11px] text-cyan-300 hover:text-white">pick start and hospital on the map</button>
            </>
          ) : (
            <div className="text-xs text-slate-500"><Ambulance size={13} className="mr-1 inline" />Add one ambulance trip and compare travel time with and without signal pre-emption.</div>
          )}
        </Section>

        <AnimatePresence>
          {hasDisruption && (
            <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}>
              <Section n={7} title="Response strategy (to disruption 1)">
                <div className="grid grid-cols-2 gap-2">
                  {v2.data?.responses.map((r) => (
                    <OptionCard key={r.id} active={response === r.id} onClick={() => setResponse(r.id)} title={r.label} sub={r.desc}
                      icon={RESPONSE_ICON[r.id]} disabled={r.disabled || (r.id === "split" && !primaryIsClosure)} />
                  ))}
                </div>
                {(response === "dynamic" || response === "predictive") && (
                  <div className="grid grid-cols-2 gap-3">
                    <Slider label="Compliant share" value={compliance} min={0.1} max={1} step={0.05} onChange={setCompliance} fmt={(v) => `${Math.round(v * 100)}%`} />
                    <Slider label="Reroute every" value={period} min={60} max={600} step={30} onChange={setPeriod} fmt={(v) => `${v}s`} />
                  </div>
                )}
                {response === "split" && (
                  <div className="grid grid-cols-2 gap-3">
                    <Slider label="to detour 1" value={split1} min={0} max={1} step={0.05} onChange={setSplit1} fmt={(v) => `${Math.round(v * 100)}%`} />
                    <Slider label="to detour 2" value={split2} min={0} max={1} step={0.05} onChange={setSplit2} fmt={(v) => `${Math.round(v * 100)}%`} />
                    <div className="col-span-2 text-[11px] text-slate-500">The rest is not informed and detours on arrival. Try the Detour Advisor to find a good split.</div>
                  </div>
                )}
              </Section>
            </motion.div>
          )}
        </AnimatePresence>

        <Section n={hasDisruption ? 8 : 7} title="Traffic signals">
          <Segmented options={(v2.data?.signal_plans ?? ["default"]).map((p) => ({ value: p, label: p.replace("_", " ") }))} value={plan} onChange={setPlan} />
          <div className="text-[11px] text-slate-500">default = fixed plan · webster = formula · actuated = sensor-based · cem = our optimiser (failed on test seeds) · max pressure = adaptive (tuned on training seeds)</div>
        </Section>

        <Section n={hasDisruption ? 9 : 8} title="Compare against">
          <select aria-label="Compare against" value={baselineMode} onChange={(e) => setBaselineMode(e.target.value)} className="w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-2 text-sm text-slate-200">
            {baselineOptions.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
          </select>
        </Section>

        {validation && <div className="rounded-xl border border-amber-400/20 bg-amber-400/10 p-3 text-xs text-amber-100">{validation}</div>}
        {error && <ErrorBox error={error} />}

        <button
          disabled={!!validation || !!jobId}
          onClick={submit}
          className="group flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-neon-cyan via-sky-400 to-neon-violet px-6 py-4 text-base font-bold text-ink-950 shadow-glow transition-all hover:scale-[1.01] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Play size={18} fill="currentColor" /> Run simulation
        </button>

        <AnimatePresence>
          {job && job.status === "running" && (
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <Card className="flex items-center gap-5 p-5" glow>
                <Ring value={job.progress ?? 0} />
                <div className="space-y-1 text-sm">
                  <div className="font-semibold text-white">{job.stage === "baseline" ? "Simulating the reference…" : "Simulating your scenario…"}</div>
                  <div className="text-slate-400">sim clock <span className="font-mono text-white">{clockLabel(clockStart, job.sim_time ?? 0)}</span></div>
                  <div className="text-slate-400">vehicles in network <span className="font-mono text-neon-cyan">{job.running_vehicles ?? 0}</span></div>
                  <div className="text-[11px] text-slate-500">SUMO via libsumo in a separate process · recording trajectories</div>
                </div>
              </Card>
            </motion.div>
          )}
        </AnimatePresence>

        {done && done.result && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
            <Card className="space-y-4 p-5" glow>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 font-semibold text-white">
                  {done.result.status === "ok" ? <CheckCircle2 size={18} className="text-emerald-400" /> : <XCircle size={18} className="text-rose-400" />}
                  Simulation complete {done.result.cached && <span className="text-xs text-slate-500">(cached)</span>}
                </div>
                <span className="font-mono text-[11px] text-slate-500">{done.result.run_id}</span>
              </div>
              {keyRows.length > 0 ? (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {keyRows.map((r) => (
                    <Kpi key={r.key} label={r.metric} value={fmtNum(r.scenario)} unit={r.unit}
                      tone={r.improved === null ? "cyan" : r.improved ? "green" : "red"}
                      delta={{ text: `${pct(r.pct_change)} vs reference`, good: r.improved }} />
                  ))}
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  <Kpi label="Total delay" value={fmtNum(done.result.metrics.total_delay_veh_h)} unit="veh·h" />
                  <Kpi label="Mean travel time" value={fmtNum(done.result.metrics.mean_travel_time_s, 0)} unit="s" />
                </div>
              )}
              {ambRow != null && (
                <Kpi label="Ambulance travel time" value={fmtNum(ambRow, 0)} unit="s" tone="red"
                  delta={done.baseline?.metrics?.ambulance_travel_time_s ? { text: `${pct(100 * (ambRow - done.baseline.metrics.ambulance_travel_time_s) / done.baseline.metrics.ambulance_travel_time_s)} vs without corridor`, good: ambRow < done.baseline.metrics.ambulance_travel_time_s } : undefined} />
              )}
              <div className="flex flex-wrap gap-2">
                <Link to={`/live?run=${done.result.run_id}`} className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2 text-sm font-semibold text-ink-950">
                  <Play size={14} fill="currentColor" /> Watch replay
                </Link>
                {done.baseline && (
                  <Link to={`/compare?base=${done.baseline.run_id}&other=${done.result.run_id}`} className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-sm font-semibold text-white">
                    <Columns2 size={14} /> Side-by-side
                  </Link>
                )}
                <Link to={`/report/${done.result.run_id}${done.baseline ? `?baseline=${done.baseline.run_id}` : ""}`} className="inline-flex items-center gap-2 rounded-xl border border-violet-400/30 bg-violet-400/10 px-4 py-2 text-sm font-semibold text-violet-100">
                  <FileText size={14} /> AI report
                </Link>
              </div>
            </Card>
          </motion.div>
        )}
        <ProvenanceNote />
      </div>
    </div>
  );
}
