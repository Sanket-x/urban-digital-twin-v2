import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import clsx from "clsx";
import { ChevronLeft, ChevronRight, Pause, Play, X } from "lucide-react";
import { api, forecastAvailable, networkId, type RunRow, type Table } from "../lib/api";
import { useBuildings, useCity, useGeometry, useV2Config } from "../lib/hooks";
import { clockHour, clockLabel, closedAt, useReplay } from "../lib/useReplay";
import { usePlayback } from "../lib/usePlayback";
import { numberLocale } from "../lib/util";
import TwinMap, { type ColorMode, type LayerToggles, type ViewTarget } from "../components/TwinMap";

interface Stat {
  value: number;
  unit?: string;
  label: string;
  digits?: number;
  sign?: boolean;
  tone?: "cyan" | "green" | "red" | "amber" | "violet";
}

interface Scene {
  id: string;
  kicker: string;
  title: string;
  text: string;
  run?: RunRow | null;
  t0?: number;
  speed?: number;
  view: ViewTarget;
  toggles: LayerToggles;
  colorMode?: ColorMode;
  forecast?: boolean;
  rotate?: boolean;
  stats: Stat[];
  bars?: { label: string; value: number; tone: string; text?: string }[];
  barMax?: number;           // scale of the bars (default: value in % up to 100)
  barCaption?: string;
  dur: number;
}

const TONE: Record<string, string> = {
  cyan: "text-cyan-300", green: "text-emerald-300", red: "text-rose-300", amber: "text-amber-300", violet: "text-violet-300",
};

function CountUp({ value, digits = 0, sign = false }: { value: number; digits?: number; sign?: boolean }) {
  const [v, setV] = useState(0);
  useEffect(() => {
    let raf = 0;
    const t0 = performance.now();
    const tick = (now: number) => {
      const k = Math.min(1, (now - t0) / 1400);
      setV(value * (1 - Math.pow(1 - k, 3)));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  const s = v.toLocaleString(numberLocale(), { maximumFractionDigits: digits, minimumFractionDigits: digits });
  return <>{sign && value > 0 ? "+" : ""}{s}</>;
}

const ALL: LayerToggles = { congestion: true, trails: true, vehicles: true, signals: true, heat: false, buildings: true, pois: true };

function row(t: Table | undefined, f: (r: Record<string, any>) => boolean) {
  return t?.rows.find(f) as Record<string, any> | undefined;
}

export default function Demo() {
  const nav = useNavigate();
  const geom = useGeometry();
  const v2 = useV2Config();
  const bld = useBuildings();
  const cfg = useQuery({ queryKey: ["config"], queryFn: api.config });
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  const runs = useQuery({ queryKey: ["runs", "demo"], queryFn: () => api.runs({ only_animated: true, limit: 300 }) });
  // the story follows the selected city: Greater Noida (synthetic demand) or a real-data city such as Madrid
  const nid = networkId();
  const { city } = useCity();
  const obs = city?.demand === "observed";
  const label = city?.label ?? "Greater Noida";
  const ml = useQuery({ queryKey: ["mlreport", nid], queryFn: () => api.mlReport(nid), retry: false });
  // a real-data city has only the experiments run on it (scripts/madrid_ml.py): E2 and E10
  const CITY_TABLES = ["E2_signal_paired.csv", "E10_playbook.csv"];
  const tab = (name: string) => useQuery({ queryKey: ["table", name, nid], queryFn: () => api.table(name, nid), retry: false, enabled: !!city && (!obs || CITY_TABLES.includes(name)) }).data; // eslint-disable-line react-hooks/rules-of-hooks
  const e10 = tab("E10_playbook.csv");
  const e3 = tab("E3_incident_paired.csv");
  const e4 = tab("E4_max_pressure_paired.csv");
  const e2 = tab("E2_signal_paired.csv");
  const e5 = tab("E5_ambulance_paired.csv");
  const e7 = tab("E7_weather_paired.csv");
  const e8 = tab("E8_detour_overload_summary.csv");
  const e9 = tab("E9_policies_paired.csv");

  const scenes = useMemo<Scene[]>(() => {
    if (!geom.data || !cfg.data) return [];
    const rs = runs.data?.runs ?? [];
    const find = (re: RegExp) => rs.find((r) => re.test(r.name)) ?? null;
    const site = (id: string) => cfg.data!.sites.find((s) => s.id === id);
    const mod = site(obs ? "showcase" : "moderate");
    const sev = obs ? undefined : site("severe");
    const road = mod?.label.replace(/\s*\(\d+ m\)$/, "") ?? "";
    const [cx, cy] = geom.data.center;
    const net = status.data?.networks.find((n) => n.id === nid);
    const day = find(/^Showcase 24-hour/);
    const closure = find(/^Showcase peak closure \(none\)/);
    const predictive = find(/^Showcase peak closure \(ML-predictive\)/) ?? find(/^Showcase peak closure \(congestion-aware\)/) ?? closure;
    const severe = find(/^Showcase severe closure/);
    const ambulance = find(/^Showcase ambulance/);
    const out: Scene[] = [];
    out.push({
      id: "intro", kicker: `${label} · digital twin`, title: obs ? "Real roads, real traffic counts" : "A living copy of real roads",
      text: obs
        ? `OpenStreetMap roads of a 2 × 2 km area of ${label} with ${net?.traffic_lights ?? "its"} signals, metro stations, hospitals and schools, rebuilt in SUMO. The city's own detectors count the traffic every 15 minutes, and the simulated demand is built from those counts.`
        : "Real OpenStreetMap roads around Pari Chowk, 10 traffic signals, hospitals, metro stations and thousands of buildings, rebuilt inside the SUMO traffic simulator.",
      view: { longitude: cx, latitude: cy - 0.006, zoom: 14.2, pitch: 58, bearing: -25, duration: 3000 }, toggles: { ...ALL, vehicles: false, trails: false, congestion: false },
      rotate: true, dur: 11,
      stats: [
        { value: net?.edges ?? 512, label: "road segments", tone: "cyan" },
        { value: bld.data?.features?.length ?? 0, label: "buildings (3D)", tone: "violet" },
        { value: v2.data?.pois.length ?? 0, label: "real places", tone: "amber" },
      ],
    });
    if (day) {
      out.push({
        id: "day", kicker: "Traffic Day", title: "A whole weekday, every vehicle",
        text: obs
          ? "Cars follow the 24-hour curve measured by the city's detectors over half a year. Watch the morning rush build up."
          : "Two-wheelers, cars, autos, buses and trucks follow a 24-hour demand curve with morning and evening peaks. Watch the morning rush build up.",
        run: day, t0: 7.25 * 3600, speed: 240, colorMode: "type",
        view: { longitude: cx, latitude: cy - 0.004, zoom: 14.3, pitch: 52, bearing: -18, duration: 2500 }, toggles: ALL, dur: 14,
        stats: [
          { value: (obs ? v2.data?.traffic_day?.peak_vph.car_only : v2.data?.traffic_day?.peak_vph.india_mixed) ?? 0, unit: "veh/h", label: "at the peak hour", tone: "cyan" },
          { value: Number(day.vehicles_loaded ?? 0) || 0, label: "trips in the day", tone: "amber" },
        ],
      });
    }
    if (closure && mod) {
      const imp = row(e3, (r) => r.site === "moderate" && r.demand_level === "peak" && r.arm === "predictive");
      out.push({
        id: "closure", kicker: "Incident", title: obs ? `${road} closes` : "A road near Pari Chowk closes",
        text: "At minute 10 the road is closed for 30 minutes. Drivers discover it on arrival; queues spread to the neighbouring junctions. Pink lines show the detours.",
        run: closure, t0: 540, speed: 45,
        view: { longitude: mod.lon, latitude: mod.lat - 0.002, zoom: 15.4, pitch: 55, bearing: 20, duration: 2500 }, toggles: { ...ALL, heat: true }, dur: 14,
        stats: imp ? [{ value: Number(imp.baseline_mean), unit: "veh·h", label: "delay with no response (10 seeds)", digits: 0, tone: "red" }] : [],
      });
      const mae = ml.data?.test;
      const gbm = mae?.hist_gbm?.mae ?? mae?.[ml.data?.best_model]?.mae;
      const pers = mae?.persistence?.mae;
      out.push({
        id: "forecast", kicker: "AI · forecasting", title: "The AI sees the jam 5 minutes ahead",
        text: "A gradient-boosting model predicts every road's speed five minutes ahead. Road colours now show the forecast, not the present.",
        run: closure, t0: 1200, speed: 20, forecast: true,
        view: { longitude: mod.lon, latitude: mod.lat - 0.002, zoom: 14.9, pitch: 45, bearing: -10, duration: 2000 }, toggles: { ...ALL, trails: false }, dur: 12,
        stats: gbm && pers ? [{ value: Math.round((100 * (gbm - pers)) / pers), unit: "%", label: "error vs 'no change' forecast", sign: true, tone: "green" }] : [],
      });
      const arms = ["broadcast", "dynamic", "predictive"].map((a) => row(e3, (r) => r.site === "moderate" && r.demand_level === "peak" && r.arm === a)).filter(Boolean) as Record<string, any>[];
      const book = e10?.rows ?? [];
      const OPT: Record<string, string> = { none: "do nothing", broadcast: "broadcast", congestion_aware: "congestion-aware", split_50: "split 50 %", actuated_signals: "actuated signals", ml_predictive: "ML-predictive" };
      const wins = Object.keys(OPT).map((o) => ({ o, n: book.filter((r) => r.best_option === o).length })).filter((w) => w.n > 0);
      if (!obs || book.length) out.push({
        id: "responses", kicker: "AI · decisions", title: "The twin tests every response",
        text: obs
          ? `For each of the ${book.length} busiest roads the twin closed the road and simulated every response on the same held-out traffic. Bars: on how many roads each response was best.${wins.some((w) => w.o === "actuated_signals") ? " Where actuated signals win, it is largely because they replace the fixed signal programs of the whole area, closure or not." : ""}`
          : "Each response is simulated on the same ten held-out traffic days. Forecast-informed rerouting cut delay the most at this site.",
        run: predictive, t0: 900, speed: 45,
        view: { longitude: mod.lon, latitude: mod.lat - 0.003, zoom: 14.6, pitch: 50, bearing: 35, duration: 2500 }, toggles: ALL, dur: 14,
        stats: [],
        barMax: obs ? book.length : undefined,
        barCaption: obs ? `roads where each response was best (of ${book.length}), ${String(book[0]?.seeds ?? 3)} held-out seeds each` : undefined,
        bars: obs
          ? wins.map((w) => ({ label: OPT[w.o], value: w.n, text: `${w.n} / ${book.length}`, tone: w.o === "none" ? "#94a3b8" : "#34d399" }))
          : arms.map((a) => ({ label: a.arm === "dynamic" ? "congestion-aware" : a.arm === "predictive" ? "ML-predictive" : a.arm, value: Number(a.mean_pct_change), tone: Number(a.mean_pct_change) < 0 ? "#34d399" : "#f43f5e" })),
      });
      const harmful = book.filter((r) => r.reroute_harmful === true || r.reroute_harmful === "True");
      if (obs && harmful.length) {
        const h = harmful[0];
        const hs = cfg.data!.sites.find((s) => s.edge === h.edge);
        out.push({
          id: "severe", kicker: "Honest result", title: "…but rerouting can make things worse",
          text: `On ${harmful.length} of the ${book.length} roads every rerouting strategy added delay (for example ${String(h.name)}); doing nothing was best there. The twin shows this before it happens on real roads.`,
          run: closure, t0: 900, speed: 45,
          view: { longitude: hs?.lon ?? mod.lon, latitude: (hs?.lat ?? mod.lat) - 0.002, zoom: 15.1, pitch: 55, bearing: -30, duration: 2500 }, toggles: { ...ALL, heat: true }, dur: 13,
          stats: [{ value: harmful.length, label: `roads where rerouting hurt (of ${book.length})`, tone: "red" }],
        });
      }
    }
    if (severe && sev) {
      const worst = row(e3, (r) => r.site === "severe" && r.demand_level === "peak" && r.arm === "dynamic");
      out.push({
        id: "severe", kicker: "Honest result", title: "…but rerouting can make things worse",
        text: "At the Pari Chowk exit the only detour is 6.7 km through roundabouts. Every rerouting strategy pushed traffic into them: here, doing nothing was best. The twin's job is to show this before it happens on real roads.",
        run: severe, t0: 900, speed: 45,
        view: { longitude: sev.lon, latitude: sev.lat - 0.002, zoom: 15.1, pitch: 55, bearing: -30, duration: 2500 }, toggles: { ...ALL, heat: true }, dur: 14,
        stats: worst ? [{ value: Number(worst.mean_pct_change), unit: "%", label: "delay with congestion-aware rerouting", sign: true, tone: "red" }] : [],
      });
    }
    const e8m = (e8?.rows ?? []).filter((r: any) => r.site === "moderate" && r.demand_level === "peak");
    if (e8m.length > 1) {
      const base = Number(e8m.find((r: any) => Number(r.share) === 0)?.mean ?? 0);
      out.push({
        id: "overload", kicker: "Detour advisor", title: "What if everyone takes the detour?",
        text: "Sending a share of drivers to the best detour: a little helps, everybody overloads it. The advisor finds the split that works.",
        run: closure, t0: 1300, speed: 45,
        view: { longitude: mod!.lon, latitude: mod!.lat - 0.004, zoom: 14.3, pitch: 50, bearing: 0, duration: 2500 }, toggles: ALL, dur: 13, stats: [],
        bars: e8m.filter((r: any) => Number(r.share) > 0).map((r: any) => ({ label: `${Math.round(Number(r.share) * 100)}% diverted`, value: base ? (100 * (Number(r.mean) - base)) / base : 0, tone: Number(r.mean) <= base ? "#34d399" : "#f43f5e" })),
      });
    }
    const amb = row(e5, (r) => r.metric === "ambulance_travel_time_s");
    if (amb || ambulance) {
      const allAmb = (e5?.rows ?? []).filter((r: any) => r.metric === "ambulance_travel_time_s");
      const meanPct = allAmb.length ? allAmb.reduce((s: number, r: any) => s + Number(r.mean_pct_change), 0) / allAmb.length : null;
      out.push({
        id: "ambulance", kicker: "Emergency", title: "A green corridor for ambulances",
        text: obs
          ? "When an ambulance approaches a signal, its movement turns green after a short yellow for the others."
          : "When an ambulance approaches a signal, its movement turns green after a short yellow for the others. Measured on peak-hour trips to the hospitals in the area.",
        run: ambulance ?? closure, t0: ambulance ? 1440 : 600, speed: 20,
        view: { longitude: cx, latitude: cy - 0.004, zoom: 14.6, pitch: 55, bearing: 10, duration: 2500 }, toggles: ALL, dur: 13,
        stats: meanPct != null ? [{ value: meanPct, unit: "%", label: `ambulance travel time (${allAmb.length} hospital trips × 10 seeds)`, sign: true, digits: 0, tone: "green" }] : [],
      });
    }
    const sig = row(e2, (r) => r.demand_level === "peak" && r.arm === "actuated");
    // a real-data city compares its signal plans in its own E2 (peak, vs the default programs)
    const e2peak = (arm: string) => row(e2, (r) => r.demand_level === "peak" && r.arm === arm && r.baseline === "default");
    const mp = obs ? e2peak("max_pressure") : row(e4, (r) => r.demand_level === "medium" && r.arm === "max_pressure");
    const cem = obs ? e2peak("cem_peak") : undefined;
    const rain = row(e7, (r) => r.demand_level === "peak" && r.arm === "heavy_rain" && r.metric === "total_delay_veh_h");
    const odd = row(e9, (r) => r.arm === "odd_even_30" && r.metric === "total_delay_veh_h");
    const what: Stat[] = [];
    if (sig) what.push({ value: Number(sig.mean_pct_change), unit: "%", label: "delay with sensor signals (peak)", sign: true, tone: "green" });
    if (mp) what.push({ value: Number(mp.mean_pct_change), unit: "%", label: `max-pressure signals (${obs ? "peak" : "medium"})`, sign: true, tone: Number(mp.mean_pct_change) < 0 ? "green" : "red" });
    if (cem) what.push({ value: Number(cem.mean_pct_change), unit: "%", label: "AI-optimised plan (CEM, peak)", sign: true, tone: Number(cem.mean_pct_change) < 0 ? "green" : "red" });
    if (rain) what.push({ value: Number(rain.mean_pct_change), unit: "%", label: "delay in heavy rain (peak)", sign: true, tone: "red" });
    if (odd) what.push({ value: Number(odd.mean_pct_change), unit: "%", label: "odd-even (30 % fewer cars)", sign: true, tone: "green" });
    if (what.length) {
      out.push({
        id: "whatif", kicker: "What-if lab", title: obs ? "Which signal control works best?" : "Signals, weather and policy",
        text: obs
          ? `Each signal plan is compared with the default fixed programs on the same 10 held-out traffic seeds at peak; the AI plan was optimised on other seeds.${cem && sig && Number(cem.mean_pct_change) > Number(sig.mean_pct_change) ? " The AI plan beat the default programs but not the simple adaptive controls." : ""}`
          : "Every intervention is compared with a reference on the same held-out traffic. Published weather factors (HCM 2010, FHWA) reduce speeds and road capacity.",
        run: day ?? closure, t0: day ? 17.5 * 3600 : 600, speed: day ? 240 : 30, colorMode: day ? "type" : "speed",
        view: { longitude: cx, latitude: cy - 0.004, zoom: 14.0, pitch: 50, bearing: -40, duration: 3000 }, toggles: { ...ALL, co2: !!day }, dur: 14, stats: what,
      });
    }
    out.push({
      id: "honest", kicker: "Built honestly", title: obs ? "Real counts, honest limits" : "Synthetic traffic, real method",
      text: obs
        ? `The demand is fitted to real counts, but the calibration has not passed yet (GEH < 5 on ${Math.round(100 * (city?.calibration?.geh_lt5_share ?? 0))} % of held-out detectors, target 85 %), so every ${label} result is labelled indicative. Results are tested on held-out random days and failures are reported.`
        : "No public traffic counts exist for this area, so all demand is synthetic and labelled as such. Results are tested on held-out random days, failures are reported, and the field-count calibration tool is ready for real data.",
      view: { longitude: cx, latitude: cy - 0.006, zoom: 13.6, pitch: 35, bearing: 0, duration: 3000 }, toggles: { ...ALL, vehicles: false, trails: false, congestion: false },
      rotate: true, dur: 14,
      stats: [
        { value: status.data?.runs_ok ?? 0, label: "simulations run", tone: "cyan" },
        { value: 11, label: "SDG: sustainable cities", tone: "green" },
        { value: 9, label: "SDG: resilient infrastructure", tone: "violet" },
      ],
    });
    return out;
  }, [geom.data, cfg.data, runs.data, status.data, v2.data, bld.data, ml.data, e2, e3, e4, e5, e7, e8, e9, e10, obs, label, nid, city]);

  const [i, setI] = useState(0);
  const [auto, setAuto] = useState(true);
  const [elapsed, setElapsed] = useState(0);
  const scene = scenes[Math.min(i, scenes.length - 1)];
  const replay = useReplay(scene?.run?.run_id, scene?.t0 ?? 0);
  const pb = usePlayback(0, replay.tMax, { autoplay: true, speed: scene?.speed ?? 30 });
  const lastScene = useRef<string>("");
  const seeked = useRef<string>("");
  useEffect(() => {
    if (!scene || lastScene.current === scene.id) return;
    lastScene.current = scene.id;
    seeked.current = "";
    pb.setSpeed(scene.speed ?? 30);
    setElapsed(0);
  }, [scene]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    // seek once the scene's run is loaded (before that the time range is still the default)
    if (!scene || seeked.current === scene.id) return;
    const ready = !scene.run || (replay.detail?.run_id === scene.run.run_id && replay.tMax >= (scene.t0 ?? 0));
    if (!ready) return;
    seeked.current = scene.id;
    pb.seek(scene.t0 ?? 0);
    pb.setPlaying(true);
  }, [scene, replay.detail, replay.tMax]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!auto || !scene) return;
    const t = setInterval(() => setElapsed((e) => e + 0.1), 100);
    return () => clearInterval(t);
  }, [auto, scene]);
  useEffect(() => {
    if (scene && elapsed >= scene.dur && i < scenes.length - 1) setI(i + 1);
  }, [elapsed, scene, i, scenes.length]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") setI((x) => Math.min(scenes.length - 1, x + 1));
      else if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
      else if (e.code === "Space") { e.preventDefault(); setAuto((a) => !a); }
      else if (e.key === "Escape") nav("/");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [scenes.length, nav]);

  const fcT = Math.floor(pb.time / 60) * 60;
  const forecast = useQuery({
    queryKey: ["forecast", scene?.run?.run_id, fcT],
    queryFn: () => api.forecast(scene!.run!.run_id, fcT),
    enabled: !!scene?.forecast && !!scene.run && fcT >= 300 && forecastAvailable(scene.run.name, fcT),
    placeholderData: (p) => p,
    staleTime: Infinity,
  });
  const fcMap = useMemo(() => {
    if (!scene?.forecast || !forecast.data) return null;
    const m: Record<string, number> = {};
    forecast.data.edges.forEach((e, k) => (m[e] = forecast.data!.pred[k]));
    return m;
  }, [scene?.forecast, forecast.data]);

  if (!geom.data || !scene) {
    return <div className="grid h-full place-items-center text-sm text-slate-400">Preparing the guided demo…</div>;
  }
  const sc = replay.detail?.scenario;
  const closures = closedAt(replay.edges, pb.time);
  const hasRun = !!scene.run && replay.detail?.run_id === scene.run.run_id;
  const hour = hasRun ? clockHour(sc?.clock_start, pb.time) : 10;

  return (
    <div className="relative h-full bg-ink-950">
      <TwinMap
        className="absolute inset-0"
        geometry={geom.data}
        time={pb.time}
        edgeStates={hasRun ? replay.edges : null}
        trajectories={hasRun ? replay.traj : null}
        signals={hasRun ? replay.signals : null}
        toggles={scene.toggles}
        colorMode={scene.colorMode ?? "speed"}
        buildings={bld.data}
        pois={v2.data?.pois}
        clockHour={hour}
        closures={hasRun ? closures : []}
        valueOverride={fcMap}
        view={scene.view}
        autoRotate={!!scene.rotate}
      />
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-ink-950/90 via-transparent to-ink-950/40" />

      <div className="absolute inset-x-0 top-0 z-20 flex items-center gap-3 p-4">
        <div className="flex flex-1 gap-1.5">
          {scenes.map((s, k) => (
            <button key={s.id} onClick={() => setI(k)} className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/15" aria-label={`Scene ${k + 1}`}>
              <div className="h-full bg-gradient-to-r from-neon-cyan to-neon-violet transition-all"
                style={{ width: k < i ? "100%" : k === i ? `${Math.min(100, (elapsed / s.dur) * 100)}%` : "0%" }} />
            </button>
          ))}
        </div>
        <Link to="/" className="grid h-9 w-9 place-items-center rounded-full bg-white/10 text-white hover:bg-white/20" aria-label="Exit demo"><X size={16} /></Link>
      </div>

      {hasRun && sc?.clock_start != null && (
        <div className="absolute right-6 top-14 z-20 rounded-2xl border border-white/10 bg-ink-900/70 px-4 py-1.5 font-mono text-2xl font-bold text-white backdrop-blur">
          {clockLabel(sc.clock_start, pb.time)}
        </div>
      )}

      <AnimatePresence mode="wait">
        <motion.div key={scene.id} initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }} transition={{ duration: 0.6 }}
          className="absolute bottom-24 left-6 right-6 z-20 max-w-2xl md:left-10">
          <div className="text-xs font-semibold uppercase tracking-[0.3em] text-neon-cyan">{scene.kicker}</div>
          <h1 className="mt-2 text-4xl font-extrabold leading-tight text-white md:text-5xl">{scene.title}</h1>
          <p className="mt-3 max-w-xl text-base leading-relaxed text-slate-300">{scene.text}</p>
          {scene.stats.length > 0 && (
            <div className="mt-5 flex flex-wrap gap-6">
              {scene.stats.map((s) => (
                <motion.div key={s.label} initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.4 }}>
                  <div className={clsx("font-mono text-4xl font-bold", TONE[s.tone ?? "cyan"])}>
                    <CountUp value={s.value} digits={s.digits} sign={s.sign} />
                    {s.unit && <span className="ml-1 text-lg text-slate-400">{s.unit}</span>}
                  </div>
                  <div className="text-xs uppercase tracking-wider text-slate-400">{s.label}</div>
                </motion.div>
              ))}
            </div>
          )}
          {scene.bars && scene.bars.length > 0 && (
            <div className="mt-5 w-full max-w-lg space-y-2">
              {scene.bars.map((b, k) => (
                <div key={b.label} className="flex items-center gap-3 text-sm">
                  <span className="w-36 shrink-0 text-slate-300">{b.label}</span>
                  <div className="relative h-5 flex-1 rounded-full bg-white/10">
                    <motion.div initial={{ width: 0 }} animate={{ width: `${Math.min(100, (100 * Math.abs(b.value)) / (scene.barMax ?? 100))}%` }} transition={{ duration: 1, delay: 0.3 + k * 0.2 }}
                      className="h-full rounded-full" style={{ background: b.tone }} />
                  </div>
                  <span className="w-16 text-right font-mono font-bold" style={{ color: b.tone }}>{b.text ?? `${b.value > 0 ? "+" : ""}${b.value.toFixed(0)}%`}</span>
                </div>
              ))}
              <div className="text-[11px] text-slate-500">{scene.barCaption ?? "change in total delay vs doing nothing, 10 held-out seeds"}</div>
            </div>
          )}
        </motion.div>
      </AnimatePresence>

      <div className="absolute bottom-6 left-1/2 z-20 flex -translate-x-1/2 items-center gap-2 rounded-full border border-white/10 bg-ink-900/80 px-2 py-1.5 backdrop-blur">
        <button onClick={() => setI(Math.max(0, i - 1))} className="grid h-9 w-9 place-items-center rounded-full text-white hover:bg-white/10" aria-label="Previous scene"><ChevronLeft size={18} /></button>
        <button onClick={() => setAuto(!auto)} className="grid h-10 w-10 place-items-center rounded-full bg-gradient-to-br from-neon-cyan to-neon-violet text-ink-950" aria-label={auto ? "Pause" : "Play"}>
          {auto ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" className="ml-0.5" />}
        </button>
        <button onClick={() => setI(Math.min(scenes.length - 1, i + 1))} className="grid h-9 w-9 place-items-center rounded-full text-white hover:bg-white/10" aria-label="Next scene"><ChevronRight size={18} /></button>
        <span className="px-2 text-xs text-slate-400">{i + 1} / {scenes.length}</span>
      </div>
      <div className="absolute bottom-2 right-3 z-20 text-[10px] text-slate-500">{obs ? "demand from real counts (not calibrated)" : "synthetic traffic"} · SUMO simulation · ← → scenes · space pause · esc exit</div>
    </div>
  );
}
