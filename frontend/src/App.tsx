import { lazy, Suspense, useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { motion } from "framer-motion";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  Activity, BrainCircuit, CalendarClock, Clapperboard, Columns2, Compass, Construction, Database, FlaskConical, Home as HomeIcon,
  Lock, Map as MapIcon, Menu, MonitorPlay, Navigation, Network, Radio, ShieldAlert, Split, X,
} from "lucide-react";
import { api, networkId, setNetworkId, type City } from "./lib/api";
import { useCity } from "./lib/hooks";
import { setNumberLocale } from "./lib/util";
import ErrorBoundary from "./components/ErrorBoundary";
import { ErrorBox, Spinner } from "./components/ui";

// each page is its own bundle, loaded when first opened (keeps the first load small)
const Home = lazy(() => import("./pages/Home"));
const LiveTwin = lazy(() => import("./pages/LiveTwin"));
const ScenarioLab = lazy(() => import("./pages/ScenarioLab"));
const Compare = lazy(() => import("./pages/Compare"));
const AILab = lazy(() => import("./pages/AILab"));
const Experiments = lazy(() => import("./pages/Experiments"));
const TrafficDay = lazy(() => import("./pages/TrafficDay"));
const DetourAdvisor = lazy(() => import("./pages/DetourAdvisor"));
const WorkZone = lazy(() => import("./pages/WorkZone"));
const ControlRoom = lazy(() => import("./pages/ControlRoom"));
const Report = lazy(() => import("./pages/Report"));
const Commute = lazy(() => import("./pages/Commute"));
const Platform = lazy(() => import("./pages/Platform"));
const Demo = lazy(() => import("./pages/Demo"));
const RealTraffic = lazy(() => import("./pages/RealTraffic"));
const CityHome = lazy(() => import("./pages/CityHome"));
const StartHere = lazy(() => import("./pages/StartHere"));

type NavItem = { to: string; label: string; icon: typeof HomeIcon; sim?: boolean; real?: boolean };

const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Explore",
    items: [
      { to: "/start", label: "Start here", icon: Compass },
      { to: "/", label: "Home", icon: HomeIcon },
      { to: "/real", label: "Real traffic", icon: Radio, real: true },
      { to: "/live", label: "Live Twin", icon: MapIcon, sim: true },
      { to: "/day", label: "Traffic Day (24 h)", icon: CalendarClock, sim: true },
      { to: "/compare", label: "Compare", icon: Columns2, sim: true },
    ],
  },
  {
    group: "Plan & respond",
    items: [
      { to: "/lab", label: "Scenario Lab", icon: FlaskConical, sim: true },
      { to: "/control", label: "Control Room", icon: ShieldAlert, sim: true },
      { to: "/detour", label: "Detour Advisor", icon: Split, sim: true },
      { to: "/workzone", label: "Work Zone Planner", icon: Construction, sim: true },
      { to: "/commute", label: "When to leave?", icon: Navigation, sim: true },
    ],
  },
  {
    group: "Evidence",
    items: [
      { to: "/ai", label: "AI Lab", icon: BrainCircuit },
      { to: "/experiments", label: "Experiments", icon: Database },
      { to: "/platform", label: "Data & Platform", icon: Network },
    ],
  },
];

function Logo() {
  const { city } = useCity();
  return (
    <div className="flex items-center gap-2.5">
      <img src={`${import.meta.env.BASE_URL}favicon.svg`} className="h-8 w-8" alt="" />
      <div className="leading-tight">
        <div className="text-sm font-bold text-white">Urban Digital Twin</div>
        <div className="text-[10px] uppercase tracking-[0.18em] text-slate-500">{city?.label ?? "…"}</div>
      </div>
    </div>
  );
}

/** Dataset / city switch: changes the map, the runs and every page to the chosen network. */
function CitySelector({ onChange }: { onChange: (id: string) => void }) {
  const { id, cities } = useCity();
  if (cities.length < 2) return null;
  return (
    <div className="mb-4">
      <div className="mb-1 px-1 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-600">City / dataset</div>
      <div className="grid grid-cols-2 gap-1 rounded-xl border border-white/10 bg-ink-950/60 p-1">
        {cities.map((c) => (
          <button
            key={c.id}
            onClick={() => c.id !== id && onChange(c.id)}
            className={clsx(
              "rounded-lg px-2 py-1.5 text-left transition-colors",
              c.id === id ? "bg-gradient-to-r from-neon-cyan to-neon-violet text-ink-950" : "text-slate-300 hover:bg-white/5 hover:text-white",
            )}
            title={c.data ?? ""}
          >
            <div className="text-xs font-bold leading-tight">{c.label}</div>
            <div className={clsx("text-[10px] leading-tight", c.id === id ? "text-ink-900/80" : "text-slate-500")}>
              {c.kind === "real" ? "real data" : "simulation demo"}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

/** Shown instead of a simulation page when the selected city has no simulation runs yet. */
function SimulationGate({ city, onSwitch }: { city: City; onSwitch: (id: string) => void }) {
  return (
    <div className="mx-auto max-w-2xl p-6 md:p-10">
      <div className="rounded-2xl border border-amber-300/25 bg-amber-300/[0.06] p-6">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-300">
          <Lock size={14} /> Simulation not ready for {city.label}
        </div>
        <h2 className="mt-2 text-xl font-bold text-white">This tool needs calibrated simulation runs</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-300">
          {city.label} uses <b>real measured traffic</b>. Before the twin can replay, compare or test what-ifs here, the simulated demand must
          match those counts (GEH &lt; 5 on at least 85 % of detectors, checked on held-out detectors). That calibration is still in
          progress, so this page shows nothing for {city.label} rather than uncalibrated results.
        </p>
        <div className="mt-5 flex flex-wrap gap-3">
          <Link to="/real" className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-neon-cyan to-neon-violet px-4 py-2 text-sm font-semibold text-ink-950">
            <Radio size={16} /> Open real traffic for {city.label}
          </Link>
          <button
            onClick={() => onSwitch("greater_noida")}
            className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-sm font-semibold text-white hover:bg-white/10"
          >
            Use the Greater Noida simulation demo
          </button>
        </div>
      </div>
    </div>
  );
}

function StatusPill() {
  const { data } = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 30_000 });
  const { city } = useCity();
  return (
    <div className="space-y-1.5 rounded-xl border border-white/5 bg-white/[0.03] p-3 text-[11px] text-slate-400">
      <div className="flex items-center gap-2">
        <span className={clsx("h-2 w-2 rounded-full", data?.sumo.ok ? "bg-emerald-400 shadow-[0_0_8px_#34d399]" : "bg-rose-500")} />
        SUMO {data?.sumo.ok ? "ready" : "…"} · {data?.backend ?? "…"}
      </div>
      <div className="flex items-center gap-2">
        <Activity size={12} className="text-neon-cyan" />
        {city ? `${city.runs.toLocaleString()} simulation runs` : "loading…"}
      </div>
      <div className="flex items-center gap-2">
        <BrainCircuit size={12} className="text-neon-violet" />
        model {data?.model_trained ? "trained" : "not trained"}
      </div>
    </div>
  );
}

/** Presentation mode: larger text and higher contrast for projectors (toggle with P). */
function usePresentation() {
  const [on, setOn] = useState(() => {
    try {
      return localStorage.getItem("udt-presentation") === "1";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    document.documentElement.classList.toggle("presentation", on);
    try {
      localStorage.setItem("udt-presentation", on ? "1" : "0");
    } catch {
      /* storage unavailable */
    }
  }, [on]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "p" || e.key === "P") setOn((v) => !v);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return [on, setOn] as const;
}

export default function App() {
  const loc = useLocation();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [presentation, setPresentation] = usePresentation();
  const [cityId, setCityId] = useState(networkId());
  const { city, cities, loading, error } = useCity();
  setNumberLocale(city?.country); // module-level and idempotent, so set during render: children format with it
  const switchCity = (id: string) => {
    if (id === cityId) return;
    setNetworkId(id);
    // Some older query keys are city-dependent without a city ID. Keep only
    // global and explicitly city-keyed reads when switching the dataset.
    qc.removeQueries({ predicate: ({ queryKey: [scope] }) =>
      !["cities", "status", "geom", "buildings", "realdet", "obsdays", "obsprof", "obs", "observedForecast"].includes(String(scope)),
    });
    setCityId(id);
    setOpen(false);
  };
  // a stored city that does not exist (any more): fall back to the first one instead of showing no city
  useEffect(() => {
    if (cities.length && !cities.some((c) => c.id === cityId)) switchCity(cities[0].id);
  }, [cities, cityId]);
  useEffect(() => {
    if (city) document.title = `Urban Digital Twin · ${city.label}`;
  }, [city]);
  const simReady = city?.simulation_ready ?? true;
  const gated = (el: JSX.Element) => (city && !simReady ? <SimulationGate city={city} onSwitch={switchCity} /> : el);
  const fullBleed = loc.pathname === "/real" || (simReady && ["/live", "/compare", "/day", "/demo"].includes(loc.pathname));
  const bare = loc.pathname === "/demo" && simReady;
  return (
    <div className="flex h-full">
      {!bare && (
        <aside
          className={clsx(
            "fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-white/5 bg-ink-950/90 p-4 backdrop-blur-xl transition-transform lg:static lg:translate-x-0 print:hidden",
            open ? "translate-x-0" : "-translate-x-full",
          )}
        >
          <div className="mb-4 flex items-center justify-between">
            <Logo />
            <button className="lg:hidden" onClick={() => setOpen(false)} aria-label="Close menu">
              <X size={18} />
            </button>
          </div>
          <CitySelector onChange={switchCity} />
          {simReady && (
            <Link
              to="/demo"
              onClick={() => setOpen(false)}
              className="mb-4 flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-neon-cyan to-neon-violet px-3 py-2 text-sm font-bold text-ink-950 shadow-glow"
            >
              <Clapperboard size={16} /> Guided demo
            </Link>
          )}
          <nav className="flex-1 space-y-4 overflow-y-auto">
            {NAV.map((g) => (
              <div key={g.group}>
                <div className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-600">{g.group}</div>
                <div className="space-y-0.5">
                  {g.items.map(({ to, label, icon: Icon, sim, real }) => (
                    <NavLink
                      key={to}
                      to={to}
                      end={to === "/"}
                      onClick={() => setOpen(false)}
                      title={sim && !simReady ? "Simulation not calibrated yet for this city" : real && city && !city.has_real_data ? "No measured data for this city" : undefined}
                      className={({ isActive }) =>
                        clsx(
                          "group relative flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors",
                          isActive ? "text-white" : "text-slate-400 hover:bg-white/5 hover:text-slate-200",
                          ((sim && !simReady) || (real && city && !city.has_real_data)) && !isActive && "opacity-45",
                        )
                      }
                    >
                      {({ isActive }) => (
                        <>
                          {isActive && (
                            <motion.span layoutId="nav-active" className="absolute inset-0 rounded-xl border border-cyan-400/20 bg-gradient-to-r from-cyan-400/15 to-violet-400/10" />
                          )}
                          <Icon size={17} className={clsx("relative", isActive ? "text-neon-cyan" : "")} />
                          <span className="relative">{label}</span>
                          {sim && !simReady && <Lock size={11} className="relative ml-auto text-slate-500" />}
                          {real && city?.has_real_data && <span className="relative ml-auto h-1.5 w-1.5 rounded-full bg-emerald-400 shadow-[0_0_6px_#34d399]" />}
                        </>
                      )}
                    </NavLink>
                  ))}
                </div>
              </div>
            ))}
          </nav>
          <button
            onClick={() => setPresentation(!presentation)}
            className={clsx(
              "mb-2 mt-3 flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold",
              presentation ? "border-amber-300/50 bg-amber-300/15 text-amber-100" : "border-white/10 text-slate-400 hover:text-white",
            )}
            title="Larger text and higher contrast for projectors (key: P)"
          >
            <MonitorPlay size={14} /> Presentation mode {presentation ? "on" : "off"} <span className="ml-auto text-[10px] text-slate-500">P</span>
          </button>
          <StatusPill />
          <div className="mt-3 text-[10px] leading-relaxed text-slate-600">CSET400C Capstone · Bennett University · SDG 11 · SDG 9</div>
        </aside>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        {!bare && (
          <header className="flex items-center gap-3 border-b border-white/5 px-4 py-3 lg:hidden print:hidden">
            <button onClick={() => setOpen(true)} aria-label="Open menu">
              <Menu size={20} />
            </button>
            <Logo />
          </header>
        )}
        <main className={clsx("min-h-0 flex-1", fullBleed ? "overflow-hidden" : "overflow-y-auto")}>
          {!city ? (
            <div className="grid h-full place-items-center p-5">
              {error ? <ErrorBox error={error} /> : loading || cities.length
                ? <Spinner label="Loading cities…" />
                : <p className="text-sm text-slate-300">No city data is available. Check the local dashboard setup.</p>}
            </div>
          ) : (
            <div className="h-full" key={`${cityId}:${loc.pathname}`}>
              <ErrorBoundary>
              <Suspense fallback={<div className="grid h-full place-items-center"><Spinner label="loading" /></div>}>
              <Routes location={loc}>
                <Route path="/" element={city && (!simReady || city.kind === "real") ? <CityHome city={city} onSwitch={switchCity} /> : <Home />} />
                <Route path="/start" element={<StartHere city={city} cities={cities} onSwitch={switchCity} />} />
                <Route path="/real" element={<RealTraffic />} />
                <Route path="/live" element={gated(<LiveTwin />)} />
                <Route path="/day" element={gated(<TrafficDay />)} />
                <Route path="/lab" element={gated(<ScenarioLab />)} />
                <Route path="/compare" element={gated(<Compare />)} />
                <Route path="/control" element={gated(<ControlRoom />)} />
                <Route path="/detour" element={gated(<DetourAdvisor />)} />
                <Route path="/workzone" element={gated(<WorkZone />)} />
                <Route path="/commute" element={gated(<Commute />)} />
                <Route path="/ai" element={<AILab />} />
                <Route path="/experiments" element={<Experiments />} />
                <Route path="/platform" element={<Platform />} />
                <Route path="/report/:runId" element={<Report />} />
                <Route path="/demo" element={gated(<Demo />)} />
                <Route path="*" element={
                  <div className="grid min-h-full place-items-center p-8 text-center">
                    <div className="space-y-3">
                      <div className="text-sm font-semibold text-white">This page does not exist</div>
                      <Link to="/" className="text-sm text-neon-cyan hover:underline">Back to the home page</Link>
                    </div>
                  </div>
                } />
              </Routes>
              </Suspense>
              </ErrorBoundary>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
