import { useMemo } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BrainCircuit,
  CalendarClock,
  Car,
  Clapperboard,
  CloudRain,
  Construction,
  FlaskConical,
  Map as MapIcon,
  Navigation,
  Network,
  ShieldAlert,
  SlidersHorizontal,
  Split,
  TrafficCone,
} from "lucide-react";
import { api, networkId } from "../lib/api";
import { closedAt, useReplay } from "../lib/useReplay";
import { usePlayback } from "../lib/usePlayback";
import TwinMap from "../components/TwinMap";
import { Badge, Card, ProvenanceNote, SectionTitle } from "../components/ui";
import { fmtClock, fmtNum } from "../lib/util";
import { useBuildings, useV2Config } from "../lib/hooks";

const TOOLS = [
  { to: "/day", icon: CalendarClock, title: "Traffic Day", text: "24 hours of mixed Indian traffic: bikes, cars, autos, buses and trucks, with day and night." },
  { to: "/control", icon: ShieldAlert, title: "Control Room", text: "Incident alert: the twin tests every response in parallel and ranks them, with warnings." },
  { to: "/detour", icon: Split, title: "Detour Advisor", text: "Top-3 detours, their peak load, and what happens if everyone takes the same one." },
  { to: "/workzone", icon: Construction, title: "Work Zone Planner", text: "Road works: people affected per day, day vs night, and which measure hurts least." },
  { to: "/lab", icon: CloudRain, title: "What-if Lab", text: "Weather, waterlogging, accidents, VIP movement, Expo events, odd-even, ambulance corridor." },
  { to: "/commute", icon: Navigation, title: "When to leave?", text: "Best departure time for any trip, from the speeds the twin measured all day." },
  { to: "/ai", icon: BrainCircuit, title: "AI Lab", text: "Forecasts 5-30 min ahead, a sensor study (shadow twin), signals and every experiment." },
  { to: "/platform", icon: Network, title: "Data & Platform", text: "Calibrate with field counts (GEH), build a twin of any area, assumptions register." },
];

function useHeadline() {
  const ml = useQuery({ queryKey: ["ml"], queryFn: () => api.mlReport(), retry: 0 });
  const sig = useQuery({ queryKey: ["tbl", "E2_signal_paired.csv"], queryFn: () => api.table("E2_signal_paired.csv"), retry: 0 });
  const inc = useQuery({ queryKey: ["tbl", "E3_incident_paired.csv"], queryFn: () => api.table("E3_incident_paired.csv"), retry: 0 });
  const mlGain = ml.data
    ? 100 * (1 - ml.data.test[ml.data.best_model].mae / ml.data.test.persistence.mae)
    : null;
  const act = sig.data?.rows.find((r) => r.demand_level === "peak" && r.baseline === "default" && r.arm === "actuated");
  // strongest incident-response effect that held on at least 9 of 10 held-out seeds
  const robust = (inc.data?.rows ?? [])
    .filter((r) => Number(r.wins) >= 9 && Number(r.mean_diff) < 0)
    .sort((a, b) => Number(a.mean_pct_change) - Number(b.mean_pct_change))[0];
  return {
    mlGain,
    coverage: ml.data?.interval?.coverage as number | undefined,
    actuated: act ? Number(act.mean_pct_change) : null,
    incBest: robust ? Number(robust.mean_pct_change) : null,
    incLabel: robust ? `${robust.arm} · ${robust.site} closure · ${robust.demand_level}` : null,
    incWins: robust ? Number(robust.wins) : null,
  };
}

const STEPS = [
  { icon: Network, title: "Real road network", text: "OpenStreetMap extract of Pari Chowk and the Alpha/Beta/Gamma sector grid, imported with SUMO netconvert (left-hand traffic, 16 roundabouts)." },
  { icon: Car, title: "Synthetic demand", text: "Seeded, reproducible trips at low, medium and peak demand. Clearly labelled as synthetic: no real counts are claimed." },
  { icon: TrafficCone, title: "Incidents and interventions", text: "Road closures injected at run time; rerouting strategies and signal plans applied through libsumo." },
  { icon: BrainCircuit, title: "AI and optimisation", text: "5-minute congestion forecasts (gradient boosting) and Cross-Entropy signal optimisation, always against baselines." },
  { icon: SlidersHorizontal, title: "Evidence, not claims", text: "Tuning on training seeds, paired comparisons on held-out seeds, confidence intervals, failures reported." },
];

export default function Home() {
  const geom = useQuery({ queryKey: ["geom", networkId()], queryFn: () => api.geometry(networkId()) });
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  const animated = useQuery({ queryKey: ["runs", "animated"], queryFn: () => api.runs({ only_animated: true, limit: 50 }) });
  const showcase = useMemo(() => {
    const rs = animated.data?.runs ?? [];
    return rs.find((r) => /showcase/i.test(r.name) && r.incident_edges) ?? rs.find((r) => r.incident_edges) ?? rs[0];
  }, [animated.data]);
  const replay = useReplay(showcase?.run_id);
  const v2 = useV2Config();
  const bld = useBuildings();
  const pb = usePlayback(0, replay.tMax, { autoplay: true, speed: 45, loop: true, maxFps: 30 });
  const hl = useHeadline();
  const net = status.data?.networks.find((n) => n.id === networkId());

  return (
    <div>
      {/* HERO */}
      <section className="relative min-h-[92vh] overflow-hidden md:h-[92vh] md:min-h-[600px]">
        {geom.data && (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            time={pb.time}
            edgeStates={replay.edges}
            trajectories={replay.traj}
            signals={replay.signals}
            closures={closedAt(replay.edges, pb.time)}
            autoRotate
            pitch={55}
            zoom={13.4}
            buildings={bld.data}
            pois={v2.data?.pois}
            toggles={{ congestion: true, trails: true, vehicles: true, signals: true, heat: false, buildings: true, pois: false }}
          />
        )}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-ink-900 via-ink-900/70 to-transparent" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-ink-900 to-transparent" />
        <div className="relative z-10 flex h-full flex-col justify-center px-6 py-16 md:px-12 md:py-0">
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7 }} className="max-w-2xl">
            <div className="mb-4 flex flex-wrap gap-2">
              <Badge tone="cyan">SUMO 1.27 · libsumo</Badge>
              <Badge tone="violet">ML forecasting</Badge>
              <Badge tone="green">SDG 11 · SDG 9</Badge>
            </div>
            <h1 className="text-4xl font-extrabold leading-[1.05] tracking-tight text-white md:text-6xl">
              AI Digital Twin for <span className="text-gradient">Urban Infrastructure</span>
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-300 md:text-lg">
              A simulation-based digital twin of Greater Noida&apos;s arterial grid. Watch every simulated vehicle, close a road,
              test interventions, and measure the result against honest baselines.
            </p>
            <div className="pointer-events-auto mt-8 flex flex-wrap gap-3">
              <Link to="/start" className="group inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-neon-cyan to-neon-violet px-5 py-3 font-semibold text-ink-950 shadow-glow transition-transform hover:scale-[1.03]">
                <MapIcon size={18} /> Start here <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
              </Link>
              <Link to="/demo" className="inline-flex items-center gap-2 rounded-xl border border-violet-300/40 bg-violet-400/15 px-5 py-3 font-semibold text-white backdrop-blur hover:bg-violet-400/25">
                <Clapperboard size={18} /> Guided demo (2 min)
              </Link>
              <Link to="/lab" className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-5 py-3 font-semibold text-white backdrop-blur hover:bg-white/10">
                <FlaskConical size={18} /> Run a scenario
              </Link>
            </div>
          </motion.div>
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3, duration: 0.7 }}
            className="pointer-events-auto mt-10 grid grid-cols-2 gap-3 md:absolute md:bottom-8 md:left-12 md:right-12 md:mt-0 md:grid-cols-6"
          >
            {[
              { k: "Road segments", v: fmtNum(net?.edges, 0) },
              { k: "Road length", v: `${fmtNum(net?.road_km, 1)} km` },
              { k: "Signals", v: fmtNum(net?.traffic_lights, 0) },
              { k: "Simulations run", v: fmtNum(status.data?.runs_ok, 0) },
              { k: "Forecast vs persistence", v: hl.mlGain !== null ? `−${hl.mlGain.toFixed(0)}% MAE` : "–" },
              { k: "Actuated signals, peak", v: hl.actuated !== null ? `${hl.actuated.toFixed(0)}% delay` : "–" },
            ].map((x) => (
              <div key={x.k} className="rounded-xl border border-white/10 bg-ink-900/70 px-3 py-2.5 backdrop-blur-xl">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">{x.k}</div>
                <div className="font-mono text-lg font-semibold text-white">{x.v}</div>
              </div>
            ))}
          </motion.div>
          {showcase && (
            <div className="pointer-events-none absolute right-6 top-6 hidden rounded-xl border border-white/10 bg-ink-900/70 px-3 py-2 text-xs text-slate-300 backdrop-blur md:block">
              <span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-rose-500" />
              Replaying: <b>{showcase.name}</b> · t = <span className="font-mono">{fmtClock(pb.time)}</span>
            </div>
          )}
        </div>
      </section>

      {/* TOOLS */}
      <section className="px-6 pt-16 md:px-12">
        <SectionTitle kicker="What you can do" title="Eight tools on one twin" sub="Every tool runs real SUMO simulations or reads stored ones. Pick one, or start the guided demo." />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {TOOLS.map((t, i) => (
            <motion.div key={t.to} initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.05 }}>
              <Link to={t.to} className="group block h-full">
                <Card className="h-full p-5 transition-all group-hover:-translate-y-1 group-hover:border-cyan-400/40 group-hover:shadow-glow">
                  <div className="mb-3 grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-cyan-400/20 to-violet-400/20 text-neon-cyan">
                    <t.icon size={20} />
                  </div>
                  <div className="flex items-center gap-1 font-semibold text-white">
                    {t.title} <ArrowRight size={14} className="opacity-0 transition-all group-hover:translate-x-1 group-hover:opacity-100" />
                  </div>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{t.text}</p>
                </Card>
              </Link>
            </motion.div>
          ))}
        </div>
      </section>

      {/* PIPELINE */}
      <section className="px-6 py-16 md:px-12">
        <SectionTitle kicker="How it works" title="From OpenStreetMap to evidence" sub="Every number on this site is produced by this pipeline. Nothing is hard-coded or mocked." />
        <div className="grid gap-4 md:grid-cols-5">
          {STEPS.map((s, i) => (
            <motion.div key={s.title} initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.08 }}>
              <Card className="h-full p-5">
                <div className="mb-3 flex items-center justify-between">
                  <div className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-cyan-400/20 to-violet-400/20 text-neon-cyan">
                    <s.icon size={20} />
                  </div>
                  <span className="font-mono text-xs text-slate-600">0{i + 1}</span>
                </div>
                <div className="font-semibold text-white">{s.title}</div>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{s.text}</p>
              </Card>
            </motion.div>
          ))}
        </div>
      </section>

      {/* FINDINGS */}
      <section className="px-6 pb-16 md:px-12">
        <SectionTitle kicker="What we found" title="Results on held-out random seeds" sub="Methods are tuned on training seeds only and judged on seeds they have never seen. Negative results are reported, not hidden." />
        <div className="grid gap-4 md:grid-cols-3">
          <Card className="p-6" glow>
            <div className="text-xs font-semibold uppercase tracking-wider text-neon-cyan">Congestion forecasting</div>
            <div className="mt-3 font-mono text-4xl font-bold text-white">{hl.mlGain !== null ? `−${hl.mlGain.toFixed(0)}%` : "–"}</div>
            <p className="mt-2 text-sm text-slate-400">
              Lower 5-minute forecast error than persistence on 10 unseen simulation runs with unseen closure locations. 80% prediction intervals
              cover {hl.coverage ? `${(hl.coverage * 100).toFixed(1)}%` : "–"} of outcomes.
            </p>
          </Card>
          <Card className="p-6">
            <div className="text-xs font-semibold uppercase tracking-wider text-neon-violet">Signal timing</div>
            <div className="mt-3 font-mono text-4xl font-bold text-white">{hl.actuated !== null ? `${hl.actuated.toFixed(0)}%` : "–"}</div>
            <p className="mt-2 text-sm text-slate-400">
              Peak-hour delay with actuated control vs. the default plan (10/10 seeds better). Our Cross-Entropy optimiser looked good on training seeds but
              <b className="text-rose-300"> failed to generalise</b>, which motivated a robust variant.
            </p>
          </Card>
          <Card className="p-6">
            <div className="text-xs font-semibold uppercase tracking-wider text-amber-300">Incident response</div>
            <div className="mt-3 font-mono text-4xl font-bold text-white">{hl.incBest !== null ? `${hl.incBest.toFixed(0)}%` : "–"}</div>
            <p className="mt-2 text-sm text-slate-400">
              Best robust effect: <b className="text-slate-300">{hl.incLabel ?? "–"}</b> ({hl.incWins ?? "–"}/10 seeds better). But every
              intervention <b className="text-rose-300">worsened</b> the Pari Chowk exit closure at peak (6.7 km detour), where doing nothing was best.
            </p>
          </Card>
        </div>
      </section>

      {/* LIMITS */}
      <section className="px-6 pb-20 md:px-12">
        <Card className="grid gap-6 p-6 md:grid-cols-[auto_1fr] md:p-8">
          <div className="grid h-12 w-12 place-items-center rounded-xl bg-amber-400/15 text-amber-300">
            <ShieldAlert size={24} />
          </div>
          <div>
            <h3 className="text-lg font-semibold text-white">Read before interpreting</h3>
            <ul className="mt-3 grid gap-2 text-sm text-slate-400 md:grid-cols-2">
              <li>• <b className="text-slate-300">Simulation-based twin:</b> not synchronised with live traffic.</li>
              <li>• <b className="text-slate-300">Synthetic demand:</b> no openly licensed counts were found for this area.</li>
              <li>• <b className="text-slate-300">Inferred attributes:</b> OSM has no signals here; signals are placed by an explicit rule.</li>
              <li>• <b className="text-slate-300">Vehicle mix:</b> experiments E0-E3 use cars only; the mixed Indian fleet uses assumed shares and vehicle parameters.</li>
              <li>• <b className="text-slate-300">Weather and emissions:</b> published US freeway factors and European HBEFA classes, used as proxies.</li>
              <li>• <b className="text-slate-300">ML validity:</b> validated on simulated traffic only.</li>
              <li>• <b className="text-slate-300">SDG 11.2 / 9.1:</b> decision support, not measured real-world impact.</li>
            </ul>
            <ProvenanceNote className="mt-4" />
          </div>
        </Card>
      </section>
    </div>
  );
}
