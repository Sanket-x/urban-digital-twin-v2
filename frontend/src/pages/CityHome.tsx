import { useMemo } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { useQuery } from "@tanstack/react-query";
import { ScatterplotLayer } from "@deck.gl/layers";
import { ArrowRight, CheckCircle2, CircleDashed, Radio, Waves } from "lucide-react";
import { api, type City } from "../lib/api";
import { useBuildings, useGeometry, useV2Config } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import { Badge, Card, SectionTitle } from "../components/ui";
import { esc, fmtNum } from "../lib/util";

const SOURCE =
  "Measured traffic: Ayuntamiento de Madrid open data (CC BY 4.0) · Roads © OpenStreetMap contributors (ODbL)";

/** Home page for a real-data city (Madrid): measured traffic, and the simulation once demand exists. */
export default function CityHome({ city, onSwitch }: { city: City; onSwitch: (id: string) => void }) {
  const simReady = city.simulation_ready;
  const cal = city.calibration;
  const gehPct = cal?.geh_lt5_share != null ? Math.round(cal.geh_lt5_share * 100) : null;
  const geom = useGeometry(city.id);
  const bld = useBuildings(city.id);
  const nPlaces = useV2Config().data?.pois?.length ?? 0;
  const nBuildings = bld.data?.features?.length ?? 0;
  const ml = useQuery({ queryKey: ["ml", city.id], queryFn: () => api.mlReport(city.id), retry: 0, enabled: simReady });
  const book = useQuery({ queryKey: ["playbook"], queryFn: api.playbook, retry: 0, enabled: simReady });
  const mlBest = ml.data ? (ml.data.test?.[ml.data.best_model] ?? null) : null;
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  const dets = useQuery({ queryKey: ["realdet", city.id], queryFn: () => api.realDetectors(city.id), retry: 0, staleTime: Infinity });
  const days = useQuery({ queryKey: ["obsdays", city.id], queryFn: () => api.observedDays(city.id), retry: 0, staleTime: Infinity });
  const net = status.data?.networks.find((n) => n.id === city.id);
  const d = days.data?.days ?? [];
  const peaks = (dets.data?.detectors ?? []).map((x) => x.weekday_peak_vph ?? 0);
  const maxPeak = Math.max(1, ...peaks);

  const layers = useMemo(
    () => [
      new ScatterplotLayer({
        id: "x-home-detectors",
        data: (dets.data?.detectors ?? []).map((x) => ({
          ...x,
          tooltipHtml: `<div style="font-family:Inter;font-size:12px"><b>${esc(x.name)}</b><br/>weekday 08:00-10:00: <b>${fmtNum(x.weekday_peak_vph, 0)}</b> veh/h</div>`,
        })),
        getPosition: (x: any) => [x.lon, x.lat],
        getRadius: (x: any) => 8 + 22 * Math.sqrt((x.weekday_peak_vph ?? 0) / maxPeak),
        radiusUnits: "meters",
        radiusMinPixels: 2,
        getFillColor: (x: any) => (x.has_speed ? [244, 114, 182, 220] : [34, 211, 238, 210]),
        stroked: true,
        getLineColor: [10, 14, 23, 200],
        lineWidthMinPixels: 1,
        pickable: true,
        parameters: { depthCompare: "always" },
      }),
    ],
    [dets.data, maxPeak],
  );

  const facts = [
    { k: "Road segments", v: fmtNum(net?.edges, 0) },
    { k: "Road length", v: `${fmtNum(net?.road_km, 1)} km` },
    { k: "Signals (from OSM)", v: fmtNum(net?.traffic_lights, 0) },
    { k: "Real detectors", v: dets.data ? `${dets.data.matched} / ${dets.data.total}` : "–" },
    { k: "Days of counts", v: fmtNum(d.length, 0) },
    { k: "Period", v: d.length ? `${d[0].date.slice(0, 7)} → ${d[d.length - 1].date.slice(0, 7)}` : "–" },
  ];

  return (
    <div>
      <section className="relative min-h-[88vh] overflow-hidden md:h-[88vh] md:min-h-[600px]">
        {geom.data && (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            buildings={bld.data}
            toggles={{ congestion: false, trails: false, vehicles: false, signals: false, heat: false, pois: false }}
            extraLayers={layers}
            autoRotate
            pitch={50}
            zoom={14.4}
            footer={nBuildings ? `${SOURCE} · building heights partly estimated` : SOURCE}
          />
        )}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-ink-900 via-ink-900/70 to-transparent" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-ink-900 to-transparent" />
        <div className="relative z-10 flex h-full flex-col justify-center px-6 py-16 md:px-12 md:py-0">
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7 }} className="max-w-2xl">
            <div className="mb-4 flex flex-wrap gap-2">
              <Badge tone="green">real measured traffic</Badge>
              <Badge tone="cyan">{city.country ?? ""}</Badge>
              {simReady && <Badge tone="violet">simulation: demand from real counts</Badge>}
              {!cal?.calibrated && <Badge tone="amber">Simulation calibration in progress</Badge>}
            </div>
            <h1 className="text-4xl font-extrabold leading-[1.05] tracking-tight text-white md:text-6xl">
              {city.label}: <span className="text-gradient">a twin built on real counts</span>
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-300 md:text-lg">
              The same pipeline as the demo city, now with ground truth: {dets.data?.total ?? "…"} city traffic detectors inside a 2 × 2 km area of
              Chamartín and Ciudad Lineal report vehicles every 15 minutes. These counts calibrate and test the twin.
            </p>
            <div className="pointer-events-auto mt-8 flex flex-wrap gap-3">
              <Link
                to="/real"
                className="group inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-neon-cyan to-neon-violet px-5 py-3 font-semibold text-ink-950 shadow-glow transition-transform hover:scale-[1.03]"
              >
                <Radio size={18} /> Open real traffic <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
              </Link>
              {simReady ? (
                <Link
                  to="/live"
                  className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-5 py-3 font-semibold text-white backdrop-blur hover:bg-white/10"
                >
                  <Waves size={18} /> Open the Live Twin
                </Link>
              ) : (
                <button
                  onClick={() => onSwitch("greater_noida")}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-5 py-3 font-semibold text-white backdrop-blur hover:bg-white/10"
                >
                  Switch to the Greater Noida simulation demo
                </button>
              )}
            </div>
            <div className="mt-4 flex gap-4 text-[11px] text-slate-400">
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-cyan-400" /> urban detector
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-pink-400" /> M-30 detector (also speed)
              </span>
              <span>dot size = weekday morning flow</span>
            </div>
          </motion.div>
          <div className="pointer-events-auto mt-10 grid grid-cols-2 gap-3 md:absolute md:bottom-8 md:left-12 md:right-12 md:mt-0 md:grid-cols-6">
            {facts.map((x) => (
              <div key={x.k} className="rounded-xl border border-white/10 bg-ink-900/70 px-3 py-2.5 backdrop-blur-xl">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">{x.k}</div>
                <div className="font-mono text-lg font-semibold text-white">{x.v}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {city.id === "madrid_core" && (
        <section className="px-6 pt-12 md:px-12" aria-labelledby="madrid-evidence">
          <h2 id="madrid-evidence" className="mb-5 text-2xl font-bold text-white">Madrid validation results</h2>
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-5">
              <h3 className="mb-2 text-lg font-semibold text-white">Traffic forecasting</h3>
              <p className="text-sm leading-relaxed text-slate-300">
                The 15- and 30-minute forecasts reduced error by <strong className="text-emerald-300">16.5–33.7%</strong> versus using
                the most recent reading. October 2026 confirmation covered 178 detectors for counts and occupancy, and 20 for speed.
              </p>
              <Link to="/real?example=1" className="mt-3 inline-block text-sm font-medium text-cyan-300 hover:underline">Open forecast example</Link>
            </Card>
            <Card className="p-5">
              <h3 className="mb-2 text-lg font-semibold text-white">Observed traffic in rain</h3>
              <p className="text-sm leading-relaxed text-slate-300">
                Across 66 matched wet hours, observed M-30 speeds averaged <strong className="text-emerald-300">3.23 km/h lower</strong>{" "}
                than in comparable dry hours. Detector occupancy averaged 0.66 percentage points higher.
              </p>
            </Card>
            <Card className="p-5">
              <h3 className="mb-2 text-lg font-semibold text-white">Simulation road-count accuracy</h3>
              <p className="text-sm leading-relaxed text-slate-300">
                The mesoscopic research model passed 14–15 of 33 test roads per run. The latest microscopic research candidate passed
                <strong className="text-amber-300"> 14 of 33</strong> on each seed, against a target of 29. The app’s simulation outputs are indicative.
              </p>
              <p className="mt-2 text-sm leading-relaxed text-slate-300">
                Forecasts use recent detector readings. SUMO has to generate traffic from estimated demand, routes and signals.
                The road-count test checks how much traffic the simulator delivers to each road.
              </p>
            </Card>
          </div>
        </section>
      )}

      <section className="px-6 pb-20 pt-12 md:px-12">
        <SectionTitle
          kicker="Status"
          title="What is ready for this city"
          sub={
            simReady
              ? "Every simulation tool runs on this city with demand estimated from the real counts. Results stay labelled as indicative until the calibration passes on detectors it never saw."
              : "Simulation tools open for this city only after demand has been estimated from the real counts."
          }
        />
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="p-6">
            <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-emerald-300">Done</div>
            <ul className="space-y-2 text-sm text-slate-300">
              {[
                `Road network from OpenStreetMap: ${fmtNum(net?.edges, 0)} segments, ${fmtNum(net?.road_km, 1)} km, right-hand traffic`,
                `${fmtNum(net?.traffic_lights, 0)} signalised junctions taken from OSM signal tags (not placed by a rule)`,
                `${dets.data?.matched ?? "…"} of ${dets.data?.total ?? "…"} detectors matched to the correct road and direction`,
                `${d.length} days of 15-minute counts (${d[0]?.date ?? "…"} to ${d[d.length - 1]?.date ?? "…"}), error-flagged samples removed`,
                "Real traffic page: replay any day on the map, compare with a typical day, inspect any detector",
                ...(nBuildings ? [`${nPlaces} named places (metro, hospitals, schools, markets) and ${nBuildings.toLocaleString()} buildings in 3D from OpenStreetMap`] : []),
                ...(simReady
                  ? [
                      "Simulation demand from real counts: origin-destination pairs fitted to weekday 07:30-09:00 counts (SUMO routeSampler)",
                      "Measured 24-hour demand curve (weekday and weekend) from the same detectors",
                      `${city.runs.toLocaleString()} simulation runs: Live Twin, Traffic Day, Scenario Lab, Compare, Control Room, Detour, Work Zone, Commute`,
                      ...(mlBest && ml.data?.test?.persistence
                        ? [`Congestion forecasting trained on ${city.label} runs: 5-min error ${mlBest.mae.toFixed(3)} vs ${ml.data.test.persistence.mae.toFixed(3)} for "no change" (held-out runs); ML-predictive rerouting enabled`]
                        : []),
                      ...(book.data?.rows.length ? [`Incident playbook (E10): best response for the ${book.data.rows.length} busiest roads, in the Control Room`] : []),
                    ]
                  : []),
              ].map((t) => (
                <li key={t} className="flex gap-2">
                  <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-emerald-400" /> {t}
                </li>
              ))}
            </ul>
          </Card>
          <Card className="p-6">
            <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-amber-300">In progress</div>
            <ul className="space-y-2 text-sm text-slate-300">
              {[
                "Demand calibration, weekday 07:30-09:00: route sampling to median April-July counts, 20 % of detectors held out",
                `Target: GEH < 5 on at least 85% of test roads${gehPct != null ? `. The model used in the app passes ${gehPct}% on its test set.` : "."}`,
                simReady
                  ? "Until then, simulated volumes are indicative: the modelled network saturates below the measured morning peak"
                  : "Then: Live Twin, Control Room, Work Zone and the other tools on Madrid runs",
                "Additional road counts, measured turning movements and signal timings are needed for broader simulation validation.",
              ].map((t) => (
                <li key={t} className="flex gap-2">
                  <CircleDashed size={16} className="mt-0.5 shrink-0 text-amber-300" /> {t}
                </li>
              ))}
            </ul>
          </Card>
        </div>
        <p className="mt-6 text-[11px] leading-relaxed text-slate-500">{SOURCE}.</p>
      </section>
    </div>
  );
}
