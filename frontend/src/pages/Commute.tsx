import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Clock3, MapPinned, Navigation, Sparkles } from "lucide-react";
import { api, type EdgeGeom, type Poi } from "../lib/api";
import { useBuildings, useDemandSource, useGeometry, useV2Config } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import { Badge, Card, ErrorBox, Kpi, Spinner } from "../components/ui";

const tt = { contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 } };

function PlaceSelect({ label, pois, value, onChange }: { label: string; pois: Poi[]; value: string | null; onChange: (edge: string) => void }) {
  return (
    <label className="block text-xs text-slate-400">
      {label}
      <select aria-label={label} value={pois.find((p) => p.edges[0] === value)?.edges[0] ?? ""} onChange={(e) => e.target.value && onChange(e.target.value)}
        className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200">
        <option value="">{value ? "road picked on the map" : "choose a place or click the map…"}</option>
        {pois.map((p) => <option key={p.id} value={p.edges[0]}>{p.name} ({p.kind})</option>)}
      </select>
    </label>
  );
}

export default function Commute() {
  const demand = useDemandSource();
  const geom = useGeometry();
  const v2 = useV2Config();
  const bld = useBuildings();
  const runs = useQuery({ queryKey: ["runs", "clocked"], queryFn: () => api.runs({ limit: 1500 }) });
  const clocked = useMemo(() => (runs.data?.runs ?? []).filter((r) => r.clock_start !== null && r.clock_start !== undefined), [runs.data]);
  const fallback = useMemo(() => (runs.data?.runs ?? []).filter((r) => r.group === "showcase" && !clocked.includes(r)), [runs.data, clocked]);
  const [runId, setRunId] = useState<string | null>(null);
  useEffect(() => {
    if (!runId && (clocked.length || fallback.length)) {
      const day = clocked.find((r) => r.clock_start === 0) ?? clocked[0] ?? fallback[0];
      setRunId(day.run_id);
    }
  }, [runId, clocked, fallback]);
  const [origin, setOrigin] = useState<string | null>(null);
  const [dest, setDest] = useState<string | null>(null);
  const dep = useQuery({
    queryKey: ["departure", runId, origin, dest],
    queryFn: () => api.departure(runId!, origin!, dest!, 15),
    enabled: !!runId && !!origin && !!dest && origin !== dest,
  });
  const pois = (v2.data?.pois ?? []).filter((p) => p.edges.length);
  const onClick = (e: EdgeGeom) => {
    if (!origin || (origin && dest)) {
      setOrigin(e.id);
      setDest(null);
    } else setDest(e.id);
  };
  const data = dep.data?.rows.map((r) => ({ t: r.t, clock: r.clock, min: +(r.travel_time_s / 60).toFixed(1) })) ?? [];
  const run = [...clocked, ...fallback].find((r) => r.run_id === runId);

  return (
    <div className="grid min-h-full gap-4 p-4 xl:grid-cols-[1fr_460px]">
      <Card className="relative min-h-[460px] overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-2rem)]">
        {geom.data ? (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            toggles={{ congestion: false, trails: false, vehicles: false, signals: false, heat: false, buildings: true, pois: true }}
            buildings={bld.data}
            pois={v2.data?.pois}
            highlightEdges={[...(dep.data?.path ?? []), ...(origin ? [origin] : []), ...(dest ? [dest] : [])]}
            highlightColor={[52, 211, 153, 255]}
            onEdgeClick={onClick}
            clockHour={dep.data?.best && run?.clock_start != null ? (run.clock_start + dep.data.best.t / 3600) % 24 : 9}
            pitch={40}
          />
        ) : (
          <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>
        )}
        <div className="pointer-events-none absolute left-4 top-4 max-w-sm rounded-xl border border-white/10 bg-ink-900/85 p-3 text-xs text-slate-300 backdrop-blur">
          <div className="mb-1 flex items-center gap-2 font-semibold text-white"><MapPinned size={14} className="text-emerald-400" /> Click your start road, then your destination road</div>
          Green = fastest route at the best departure time
        </div>
      </Card>

      <div className="space-y-4">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-emerald-300">Citizen view</div>
          <h1 className="text-2xl font-bold text-white">When should I leave?</h1>
          <p className="mt-1 text-sm text-slate-400">
            Travel time for every departure time, using the speeds the twin measured on every road in a simulated day.
          </p>
        </div>
        <Card className="space-y-3 p-4">
          <PlaceSelect label="From" pois={pois} value={origin} onChange={setOrigin} />
          <PlaceSelect label="To" pois={pois} value={dest} onChange={setDest} />
          <label className="block text-xs text-slate-400">
            Simulated day used
            <select aria-label="Simulated day used" value={runId ?? ""} onChange={(e) => setRunId(e.target.value)} className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200">
              {[...clocked, ...fallback].map((r) => <option key={r.run_id} value={r.run_id}>{r.name}</option>)}
            </select>
          </label>
          {run && run.clock_start == null && <div className="text-[11px] text-amber-200">This run has no clock (one simulated hour); times are minutes after its start. Record the 24-hour day for a full answer.</div>}
        </Card>
        {dep.isFetching && <Spinner label="routing every departure time…" />}
        {dep.error && <ErrorBox error={dep.error} />}
        {dep.data && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
            <Card className="space-y-3 p-4" glow>
              <div className="flex items-start gap-2 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-sm text-emerald-50">
                <Sparkles size={16} className="mt-0.5 shrink-0" />
                Leave at <b className="mx-1">{dep.data.best.clock}</b> for the quickest trip ({(dep.data.best.travel_time_s / 60).toFixed(1)} min). Avoid {dep.data.worst.clock} ({(dep.data.worst.travel_time_s / 60).toFixed(1)} min).
              </div>
              <div className="grid grid-cols-3 gap-2">
                <Kpi label="Best" value={(dep.data.best.travel_time_s / 60).toFixed(1)} unit="min" tone="green" />
                <Kpi label="Worst" value={(dep.data.worst.travel_time_s / 60).toFixed(1)} unit="min" tone="red" />
                <Kpi label="Empty roads" value={dep.data.free_flow_s ? (dep.data.free_flow_s / 60).toFixed(1) : "–"} unit="min" />
              </div>
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-300"><Clock3 size={13} /> Travel time by departure time</div>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -14 }}>
                  <CartesianGrid stroke="rgba(148,163,184,0.08)" />
                  <XAxis dataKey="clock" stroke="#64748b" fontSize={10} interval={Math.max(0, Math.floor(data.length / 8))} />
                  <YAxis stroke="#64748b" fontSize={10} unit="m" />
                  <Tooltip {...tt} formatter={(v: number) => [`${v} min`, "travel time"]} />
                  {dep.data.free_flow_s && <ReferenceLine y={dep.data.free_flow_s / 60} stroke="#64748b" strokeDasharray="4 4" />}
                  <Line dataKey="min" stroke="#34d399" strokeWidth={2.5} dot={false} isAnimationActive />
                </LineChart>
              </ResponsiveContainer>
              <div className="flex flex-wrap gap-1">
                <Badge tone="green"><Navigation size={11} /> {dep.data.path.length} road segments</Badge>
                <Badge>{demand.observed ? "traffic from real counts" : "synthetic traffic"}</Badge>
              </div>
              <div className="text-[10px] text-slate-500">{dep.data.note} Dashed line = travel time on empty roads.</div>
            </Card>
          </motion.div>
        )}
      </div>
    </div>
  );
}
