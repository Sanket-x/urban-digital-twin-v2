import { useMemo, useState } from "react";
import { ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, MapPinned, Route, Signpost, Sparkles, Split } from "lucide-react";
import { api, type DetourStudy, type EdgeGeom } from "../lib/api";
import { useBuildings, useDemandSource, useGeometry, useJob, useV2Config } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import ReliabilityLine from "../components/PairedReliability";
import { Badge, Card, ErrorBox, Segmented, Spinner } from "../components/ui";
import { fmtNum, pct } from "../lib/util";

const LOAD_TONE = { light: "green", moderate: "amber", heavy: "red" } as const;
const DETOUR_COLORS = ["#d946ef", "#38bdf8", "#a78bfa"];
const tt = { contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 } };

export default function DetourAdvisor() {
  const geom = useGeometry();
  const v2 = useV2Config();
  const bld = useBuildings();
  const cfg = useQuery({ queryKey: ["config"], queryFn: api.config });
  const [edge, setEdge] = useState<EdgeGeom | null>(null);
  const [level, setLevel] = useState("peak");
  const [seeds, setSeeds] = useState(3);
  const [jobId, setJobId] = useState<string | null>(null);
  const [study, setStudy] = useState<DetourStudy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const det = useQuery({ queryKey: ["detours", edge?.id], queryFn: () => api.detours(edge!.id, 3), enabled: !!edge });
  const e8 = useQuery({ queryKey: ["table", "E8_detour_overload_summary.csv"], queryFn: () => api.table("E8_detour_overload_summary.csv"), retry: false });
  const job = useJob<DetourStudy>(jobId, (j) => {
    setJobId(null);
    if (j.status === "done" && j.analysis) setStudy(j.analysis);
    else setError(j.error ?? "study failed");
  });
  const site = cfg.data?.sites.find((s) => s.edge === edge?.id);
  const demand = useDemandSource();
  const e8rows = (e8.data?.rows ?? []).filter((r) => site && r.site === site.id && r.demand_level === level);

  const run = async () => {
    if (!edge) return;
    setError(null);
    setStudy(null);
    try {
      const r = await api.detourStudy({ edge: edge.id, level, seeds: [11, 12, 13, 14, 15].slice(0, seeds), smart: true });
      setJobId(r.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  // Diversion boards: main board where each detour leaves the normal route, an advance-warning board one
  // road link earlier (best detour only), and a marker where the detour rejoins.
  const boards = useMemo(() => {
    if (!geom.data || !det.data) return [];
    const byId = new Map(geom.data.edges.map((e) => [e.id, e]));
    const out: { pos: [number, number]; label: string; color: string; kind: "board" | "advance" | "rejoin" }[] = [];
    const seen = new Set<string>();
    det.data.routes.forEach((r, i) => {
      const col = DETOUR_COLORS[i] ?? "#ffffff";
      const add = (edgeId: string | null | undefined, end: boolean, label: string, kind: "board" | "advance" | "rejoin") => {
        const e = edgeId ? byId.get(edgeId) : undefined;
        if (!e || !e.path.length) return;
        const pos = (end ? e.path[e.path.length - 1] : e.path[0]) as [number, number];
        const key = `${kind}:${pos[0].toFixed(5)},${pos[1].toFixed(5)}`;
        if (seen.has(key)) return;
        seen.add(key);
        out.push({ pos, label, color: col, kind });
      };
      add(r.diversion_edge, false, i === 0 ? "DIVERSION BOARD" : `diversion ${r.rank}`, "board");
      if (i === 0) add(r.advance_edge, false, "advance warning", "advance");
      add(r.rejoin_edge, true, `detour ${r.rank} rejoins`, "rejoin");
    });
    return out;
  }, [geom.data, det.data]);
  const hex = (h: string, a = 255): [number, number, number, number] => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16), a];
  const boardLayers = boards.length
    ? [
        new ScatterplotLayer({
          id: "diversion-boards",
          data: boards,
          getPosition: (b) => b.pos,
          getRadius: (b) => (b.kind === "board" ? 22 : 14),
          radiusUnits: "meters",
          radiusMinPixels: 5,
          getFillColor: (b) => (b.kind === "advance" ? [251, 191, 36, 230] : b.kind === "rejoin" ? [52, 211, 153, 220] : hex(b.color, 240)),
          getLineColor: [255, 255, 255, 230],
          lineWidthMinPixels: 1.5,
          stroked: true,
        }),
        new TextLayer({
          id: "diversion-board-labels",
          data: boards,
          getPosition: (b) => b.pos,
          getText: (b) => b.label,
          getSize: (b) => (b.kind === "board" ? 13 : 11),
          getColor: [255, 255, 255, 240],
          getPixelOffset: (b) => (b.kind === "board" ? [0, -38] : b.kind === "rejoin" ? [0, 20] : [0, -18]),
          fontWeight: 700,
          background: true,
          getBackgroundColor: [10, 14, 23, 200],
          backgroundPadding: [4, 2],
        }),
      ]
    : [];

  const curveData = study?.curve.map((r) => ({ share: parseInt(r.option, 10), delay: +r.delay_mean.toFixed(1), lo: r.delay_min, hi: r.delay_max })) ?? [];

  return (
    <div className="grid min-h-full gap-4 p-4 xl:grid-cols-[1fr_480px]">
      <Card className="relative min-h-[460px] overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-2rem)]">
        {geom.data ? (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            toggles={{ congestion: false, trails: false, vehicles: false, signals: false, heat: false, buildings: true, pois: true }}
            buildings={bld.data}
            pois={v2.data?.pois}
            closures={edge ? [edge.id] : []}
            detours={det.data?.routes.map((r) => r.edges) ?? []}
            highlightEdges={(cfg.data?.sites ?? []).map((s) => s.edge)}
            extraLayers={boardLayers}
            onEdgeClick={(e) => {
              setEdge(e);
              setStudy(null);
            }}
            pitch={40}
          />
        ) : (
          <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>
        )}
        <div className="pointer-events-none absolute left-4 top-4 max-w-sm rounded-xl border border-white/10 bg-ink-900/85 p-3 text-xs text-slate-300 backdrop-blur">
          <div className="mb-1 flex items-center gap-2 font-semibold text-white">
            <MapPinned size={14} className="text-neon-cyan" /> Click any road to plan its detours
          </div>
          Pink = best detour · blue = second · violet = third · white = studied closure sites
        </div>
      </Card>

      <div className="space-y-4">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-cyan">Smart detour advisor</div>
          <h1 className="text-2xl font-bold text-white">If this road closes, where should traffic go?</h1>
          <p className="mt-1 text-sm text-slate-400">
            The three best alternatives, how loaded they already are at peak, and a live test of what happens if
            <b className="text-white"> everyone</b> takes the detour.
          </p>
        </div>

        {!edge && <Card className="p-5 text-sm text-slate-400">Select a road on the map to start.</Card>}

        {edge && (
          <Card className="space-y-3 p-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-semibold text-white">{edge.name || edge.type}</div>
                <div className="text-xs text-slate-400">{edge.type} · {edge.lanes} lane(s) · {Math.round(edge.length)} m · {Math.round(edge.speed * 3.6)} km/h</div>
              </div>
              {site && <Badge tone="violet">studied site{demand.observed ? "" : `: ${site.id}`}</Badge>}
            </div>
            {det.isLoading && <Spinner label="finding detours" />}
            {det.data && (
              <>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-lg bg-white/5 p-2">
                    traffic through it at peak
                    <div className="font-mono text-lg text-white">{fmtNum(det.data.through_flow_vph, 0)} <span className="text-xs text-slate-400">veh/h</span></div>
                  </div>
                  {det.data.original_m != null && (
                    <div className="rounded-lg bg-white/5 p-2">
                      normal path for that traffic
                      <div className="font-mono text-lg text-white">{fmtNum(det.data.original_m / 1000, 2)} <span className="text-xs text-slate-400">km</span></div>
                    </div>
                  )}
                </div>
                {det.data.routes.length === 0 && (
                  <div className="text-xs text-amber-200">
                    No alternative route around this road.{det.data.no_route_reason ? ` ${det.data.no_route_reason}` : ""}
                  </div>
                )}
                {det.data.routes.map((r, i) => (
                  <div key={i} className="flex items-center gap-3 rounded-xl border border-white/10 bg-ink-950/50 p-3 text-xs">
                    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full font-bold text-ink-950" style={{ background: DETOUR_COLORS[i] }}>{r.rank}</span>
                    <div className="flex-1">
                      <div className="font-semibold text-white">
                        {(r.length_m / 1000).toFixed(2)} km
                        {r.extra_m != null && <span className="ml-1 text-slate-400">(+{(r.extra_m / 1000).toFixed(2)} km, +{Math.round((r.extra_s ?? 0) / 60)} min free-flow)</span>}
                      </div>
                      <div className="text-slate-500">{r.names.length ? `via ${r.names.join(", ")}` : `${r.edges.length} road segments`}</div>
                    </div>
                    {r.load && <Badge tone={LOAD_TONE[r.load]}>{r.load} at peak</Badge>}
                  </div>
                ))}
                {det.data.routes[0]?.board_text && (
                  <div className="rounded-xl border border-amber-300/30 bg-amber-300/10 p-3 text-xs text-amber-100">
                    <div className="mb-1 flex items-center gap-1.5 font-semibold text-white"><Signpost size={13} /> Where to put diversion boards</div>
                    Main board {det.data.routes[0].board_text}, where detour 1 leaves the normal route; an advance-warning board one
                    junction earlier (yellow). Green marks where each detour rejoins. A planning suggestion from the network
                    geometry, for the main approach only.
                  </div>
                )}
                <div className="text-[10px] text-slate-500">{det.data.note}</div>
              </>
            )}
          </Card>
        )}

        {edge && det.data && det.data.routes.length > 0 && (
          <Card className="space-y-3 p-4" glow>
            <div className="flex items-center gap-2 text-sm font-semibold text-white"><Split size={16} className="text-neon-violet" /> "What if everyone takes the detour?"</div>
            <p className="text-xs text-slate-400">
              Simulates the closure (minute 10-40) with 0 %, 25 %, 50 %, 75 % and 100 % of affected drivers sent to detour 1, plus
              smart splits over detours 1 and 2. Same random traffic for every option.
            </p>
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
              Traffic <Segmented options={[{ value: "medium", label: "Medium" }, { value: "peak", label: "Peak" }]} value={level} onChange={setLevel} />
              Seeds <Segmented options={[1, 3, 5].map((n) => ({ value: n, label: String(n) }))} value={seeds} onChange={setSeeds} />
            </div>
            <button onClick={run} disabled={!!jobId}
              className="w-full rounded-xl bg-gradient-to-r from-neon-violet to-fuchsia-500 px-4 py-3 text-sm font-bold text-white disabled:opacity-50">
              {jobId ? "Simulating…" : `Run the detour study (${seeds * 11} simulations)`}
            </button>
            {job && job.status === "running" && (
              <div>
                <div className="h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-gradient-to-r from-neon-cyan to-neon-violet transition-all" style={{ width: `${(job.progress ?? 0) * 100}%` }} /></div>
                <div className="mt-1 text-[11px] text-slate-400">{job.stage}</div>
              </div>
            )}
            {error && <ErrorBox error={error} />}
          </Card>
        )}

        {study && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
            <Card className="space-y-3 p-4">
              <div className="flex items-start gap-2 rounded-xl border border-violet-400/30 bg-violet-400/10 p-3 text-sm text-violet-50">
                <Sparkles size={16} className="mt-0.5 shrink-0" /> {study.summary}
              </div>
              <div className="text-xs font-semibold text-slate-300">Network delay vs share of drivers sent to detour 1</div>
              <ResponsiveContainer width="100%" height={190}>
                <LineChart data={curveData} margin={{ top: 8, right: 10, bottom: 0, left: -10 }}>
                  <CartesianGrid stroke="rgba(148,163,184,0.08)" />
                  <XAxis dataKey="share" tickFormatter={(v) => `${v}%`} stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip {...tt} formatter={(v: number) => [`${v} veh·h`, "total delay"]} labelFormatter={(v) => `${v}% diverted`} />
                  <Line dataKey="delay" stroke="#d946ef" strokeWidth={3} dot={{ r: 5, fill: "#d946ef" }} isAnimationActive />
                </LineChart>
              </ResponsiveContainer>
              {study.worst_share && study.curve.length > 1 && study.curve[study.curve.length - 1].vs_reference_pct! > 10 && (
                <div className="flex items-start gap-2 rounded-xl border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-100">
                  <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                  Sending everyone to one detour overloads it: delay {pct(study.curve[study.curve.length - 1].vs_reference_pct)} compared with letting drivers find their own way.
                </div>
              )}
            </Card>
            <Card className="space-y-2 p-4">
              <div className="text-xs font-semibold text-slate-300">All options ranked (mean total delay, {study.seeds.length} seed{study.seeds.length > 1 ? "s" : ""})</div>
              <ResponsiveContainer width="100%" height={Math.max(160, study.ranking.length * 28)}>
                <BarChart data={study.ranking.map((r) => ({ name: r.option, delay: +r.delay_mean.toFixed(1) }))} layout="vertical" margin={{ left: 40, right: 20 }}>
                  <XAxis type="number" stroke="#64748b" fontSize={11} />
                  <YAxis type="category" dataKey="name" stroke="#94a3b8" fontSize={10} width={110} />
                  <Tooltip {...tt} formatter={(v: number) => [`${v} veh·h`, "delay"]} />
                  <Bar dataKey="delay" radius={[0, 6, 6, 0]}>
                    {study.ranking.map((r, i) => (
                      <Cell key={i} fill={i === 0 ? "#34d399" : r.option.startsWith("0%") ? "#94a3b8" : r.vs_reference_pct != null && r.vs_reference_pct > 0 ? "#f43f5e" : "#22d3ee"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
              {study.ranking.map((r) => r.reliability && (
                <div key={r.option} className="border-t border-white/10 pt-2">
                  <div className="text-xs font-semibold text-slate-200">{r.option}</div>
                  <ReliabilityLine evidence={r.reliability} />
                </div>
              ))}
              <div className="text-[10px] text-slate-500">{study.caveat} Grey = nobody informed (reference). Green = best. Red = worse than the reference.</div>
              {study.best.run_ids[0] && (
                <div className="flex gap-2">
                  <Link to={`/live?run=${study.best.run_ids[0]}`} className="text-xs font-semibold text-cyan-300 hover:text-white">Watch the best option (needs animation) →</Link>
                  <Link to={`/report/${study.best.run_ids[0]}`} className="text-xs font-semibold text-violet-300 hover:text-white">AI report →</Link>
                </div>
              )}
            </Card>
          </motion.div>
        )}

        {site && e8rows.length > 0 && (
          <Card className="space-y-2 p-4">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-300"><Route size={14} /> Evidence from experiment E8 (10 held-out seeds, {level})</div>
            <ResponsiveContainer width="100%" height={150}>
              <BarChart data={e8rows.map((r) => ({ share: `${Math.round(Number(r.share) * 100)}%`, delay: Number(r.mean) }))}>
                <XAxis dataKey="share" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip {...tt} />
                <Bar dataKey="delay" fill="#a78bfa" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </Card>
        )}
      </div>
    </div>
  );
}
