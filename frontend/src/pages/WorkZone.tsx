import { useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { Bar, BarChart, Cell, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Construction, Euro, HardHat, IndianRupee, MapPinned, Moon, Sparkles, Users } from "lucide-react";
import { api, type EdgeGeom, type WorkZoneResult } from "../lib/api";
import { hourLabel, useBuildings, useCity, useDemandSource, useGeometry, useJob, useV2Config } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import ReliabilityLine from "../components/PairedReliability";
import { Badge, Card, ErrorBox, Kpi, Segmented, Spinner } from "../components/ui";
import { fmtNum } from "../lib/util";

const OPTION_TEXT: Record<string, { label: string; desc: string }> = {
  work_day: { label: "Work by day, as planned", desc: "Closure as configured, during the day window" },
  work_day_full_closure: { label: "Close the whole road (day)", desc: "All lanes closed instead of some" },
  work_day_with_diversion: { label: "Full closure + early diversion", desc: "Drivers are told in advance and rerouted (broadcast)" },
  work_day_actuated_signals: { label: "As planned + sensor signals", desc: "Nearby signals switch to actuated control" },
  work_day_phased: { label: "Phased: half the road at a time", desc: "Half of the lanes closed, the other half open; assumed to take twice as many days" },
  work_night: { label: "Work at night instead", desc: "Same closure in the night window" },
};
const PETROL_KG_PER_L = 0.745; // assumed fuel density for converting simulated fuel mass to litres
const tt = { contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 } };

export default function WorkZone() {
  const { city } = useCity();
  const cur = city?.country === "Spain" ? "€" : "₹";
  const CurIcon = cur === "€" ? Euro : IndianRupee;
  const geom = useGeometry();
  const v2 = useV2Config();
  const demand = useDemandSource();
  const bld = useBuildings();
  const [edges, setEdges] = useState<EdgeGeom[]>([]);
  const [lanes, setLanes] = useState(0);
  const [speed, setSpeed] = useState(30);
  const [startHour, setStartHour] = useState(10);
  const [hours, setHours] = useState(4);
  const [nightHour, setNightHour] = useState(22);
  const [days, setDays] = useState(30);
  const [mix, setMix] = useState("car_only");
  const [seeds, setSeeds] = useState(2);
  const [vot, setVot] = useState("");
  const [fuelPrice, setFuelPrice] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [res, setRes] = useState<WorkZoneResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const job = useJob<WorkZoneResult>(jobId, (j) => {
    setJobId(null);
    if (j.status === "done" && j.analysis) setRes(j.analysis);
    else setError(j.error ?? "planning failed");
  });
  const maxLanes = Math.max(1, ...edges.map((e) => e.lanes));

  const run = async () => {
    setError(null);
    setRes(null);
    try {
      const r = await api.workzone({
        edges: edges.map((e) => e.id), lanes_closed: lanes >= maxLanes ? 0 : lanes, speed_kmh: speed, start_hour: startHour,
        hours, days, night_start_hour: nightHour, vehicle_mix: mix, seeds: [11, 12, 13].slice(0, seeds),
      });
      setJobId(r.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const votN = parseFloat(vot);
  const fuelN = parseFloat(fuelPrice);
  const money = (personH: number, fuelKg: number | null) => {
    if (!(votN > 0) && !(fuelN > 0)) return null;
    return (votN > 0 ? personH * votN : 0) + (fuelN > 0 && fuelKg ? (fuelKg / PETROL_KG_PER_L) * fuelN : 0);
  };
  const hourData = res?.affected_day.by_hour.map((n, h) => ({ h, n })) ?? [];

  return (
    <div className="grid min-h-full gap-4 p-4 xl:grid-cols-[1fr_500px]">
      <Card className="relative min-h-[460px] overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-2rem)]">
        {geom.data ? (
          <TwinMap
            className="absolute inset-0"
            geometry={geom.data}
            toggles={{ congestion: false, trails: false, vehicles: false, signals: true, heat: false, buildings: true, pois: true }}
            buildings={bld.data}
            pois={v2.data?.pois}
            highlightEdges={edges.map((e) => e.id)}
            highlightColor={[251, 146, 60, 255]}
            onEdgeClick={(e) => setEdges((cur) => (cur.some((x) => x.id === e.id) ? cur.filter((x) => x.id !== e.id) : [...cur, e]))}
            clockHour={startHour + 1}
            pitch={40}
          />
        ) : (
          <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>
        )}
        <div className="pointer-events-none absolute left-4 top-4 max-w-sm rounded-xl border border-white/10 bg-ink-900/85 p-3 text-xs text-slate-300 backdrop-blur">
          <div className="mb-1 flex items-center gap-2 font-semibold text-white"><MapPinned size={14} className="text-orange-400" /> Click the road(s) under construction</div>
          Orange = work zone (click again to remove)
        </div>
      </Card>

      <div className="space-y-4">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-orange-300">Work zone planner</div>
          <h1 className="text-2xl font-bold text-white">Road under construction: who is affected and what to do?</h1>
          <p className="mt-1 text-sm text-slate-400">
            Counts the trips that use the road over a full day ({demand.observed ? "demand from real counts" : "synthetic demand"}), then simulates the work window with different
            measures and compares each with the same window without works.
          </p>
        </div>

        <Card className="space-y-3 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400"><HardHat size={14} /> Works</div>
          <div className="text-xs text-slate-300">
            {edges.length ? edges.map((e) => `${e.name || e.type} (${Math.round(e.length)} m, ${e.lanes} lane${e.lanes > 1 ? "s" : ""})`).join(", ") : <span className="text-slate-500">No road selected yet.</span>}
          </div>
          <label className="block text-xs text-slate-400">
            Lanes closed <b className="text-white">{lanes === 0 || lanes >= maxLanes ? "all (full closure)" : lanes}</b>
            <input type="range" className="slider mt-2 w-full" min={0} max={maxLanes} value={lanes} onChange={(e) => setLanes(Number(e.target.value))} />
          </label>
          {lanes > 0 && lanes < maxLanes && (
            <label className="block text-xs text-slate-400">
              Work-zone speed on open lanes <b className="text-white">{speed} km/h</b>
              <input type="range" className="slider mt-2 w-full" min={10} max={50} step={5} value={speed} onChange={(e) => setSpeed(Number(e.target.value))} />
            </label>
          )}
          <div className="grid grid-cols-2 gap-3">
            <label className="block text-xs text-slate-400">
              Day work starts <b className="text-white">{hourLabel(startHour)}</b>
              <input type="range" className="slider mt-2 w-full" min={6} max={20} value={startHour} onChange={(e) => setStartHour(Number(e.target.value))} />
            </label>
            <label className="block text-xs text-slate-400">
              Hours per day <b className="text-white">{hours} h</b>
              <input type="range" className="slider mt-2 w-full" min={1} max={8} value={hours} onChange={(e) => setHours(Number(e.target.value))} />
            </label>
            <label className="block text-xs text-slate-400">
              Night alternative starts <b className="text-white">{hourLabel(nightHour)}</b>
              <input type="range" className="slider mt-2 w-full" min={20} max={23} value={nightHour} onChange={(e) => setNightHour(Number(e.target.value))} />
            </label>
            <label className="block text-xs text-slate-400">
              Duration of works <b className="text-white">{days} days</b>
              <input type="range" className="slider mt-2 w-full" min={1} max={180} value={days} onChange={(e) => setDays(Number(e.target.value))} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
            {v2.data?.demand_source !== "observed" && (
              <>
                Fleet <Segmented options={[{ value: "car_only", label: "Cars" }, { value: "india_mixed", label: "Mixed" }]} value={mix} onChange={setMix} />
              </>
            )}
            Seeds <Segmented options={[1, 2, 3].map((n) => ({ value: n, label: String(n) }))} value={seeds} onChange={setSeeds} />
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs text-slate-400">
            <label>
              <span className="flex items-center gap-1"><CurIcon size={12} /> value of time ({cur} / person-hour)</span>
              <input value={vot} onChange={(e) => setVot(e.target.value)} placeholder="optional, your value" className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200" />
            </label>
            <label>
              <span className="flex items-center gap-1"><CurIcon size={12} /> fuel price ({cur} / litre)</span>
              <input value={fuelPrice} onChange={(e) => setFuelPrice(e.target.value)} placeholder="optional, today's price" className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200" />
            </label>
          </div>
          <button onClick={run} disabled={!edges.length || !!jobId}
            className="w-full rounded-xl bg-gradient-to-r from-orange-400 to-amber-300 px-4 py-3 text-sm font-bold text-ink-950 disabled:opacity-40">
            {jobId ? "Planning…" : "Plan the work zone"}
          </button>
          {job && job.status === "running" && (
            <div>
              <div className="h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-orange-300 transition-all" style={{ width: `${(job.progress ?? 0) * 100}%` }} /></div>
              <div className="mt-1 text-[11px] text-slate-400">{job.stage}</div>
            </div>
          )}
          {error && <ErrorBox error={error} />}
        </Card>

        {res && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
            <Card className="space-y-3 p-4" glow>
              <div className="flex items-start gap-2 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-sm text-emerald-50">
                <Sparkles size={16} className="mt-0.5 shrink-0" /> {res.summary}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Kpi label="Affected per day (day window)" value={fmtNum(res.affected_day.vehicles, 0)} unit="vehicles" tone="amber" hint="planned routes through the work zone" />
                <Kpi label="People per day" value={fmtNum(res.affected_day.people, 0)} unit="people" tone="amber" />
                <Kpi label="Affected at night" value={fmtNum(res.affected_night.vehicles, 0)} unit="vehicles" tone="violet" />
                <Kpi label="People at night" value={fmtNum(res.affected_night.people, 0)} unit="people" tone="violet" />
              </div>
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-300"><Users size={13} /> Trips through the work zone by hour (24-hour demand, {demand.word})</div>
              <ResponsiveContainer width="100%" height={150}>
                <BarChart data={hourData} margin={{ top: 4, right: 6, bottom: 0, left: -14 }}>
                  <XAxis dataKey="h" tickFormatter={(h) => `${h}h`} stroke="#64748b" fontSize={10} />
                  <YAxis stroke="#64748b" fontSize={10} />
                  <Tooltip {...tt} labelFormatter={(h) => `${hourLabel(Number(h))}-${hourLabel(Number(h) + 1)}`} formatter={(v: number) => [v, "vehicles"]} />
                  <ReferenceArea x1={startHour} x2={Math.min(23, startHour + hours - 1)} fill="#fb923c" fillOpacity={0.12} />
                  <ReferenceArea x1={nightHour} x2={Math.min(23, nightHour + hours - 1)} fill="#38bdf8" fillOpacity={0.12} />
                  <Bar dataKey="n" radius={[4, 4, 0, 0]}>
                    {hourData.map((d) => (
                      <Cell key={d.h} fill={((d.h - startHour + 24) % 24) < hours ? "#fb923c" : ((d.h - nightHour + 24) % 24) < hours ? "#38bdf8" : "#475569"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
              <div className="text-[10px] text-slate-500">Orange = day work window · blue = night alternative.</div>
            </Card>

            <Card className="space-y-2 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-300"><Construction size={13} /> Options compared ({res.seeds.length} seed{res.seeds.length > 1 ? "s" : ""}, simulated {res.simulated_hours} h)</div>
              {res.options.map((o, i) => {
                const meta = o.option === "work_day_phased" && o.phasing === "length"
                  ? { label: "Phased: half the road at a time", desc: "First half of the selected road, then the second half; each half assumed to take half of the days" }
                  : OPTION_TEXT[o.option] ?? { label: o.option, desc: "" };
                const nDays = o.days_total ?? res.days;
                const rupees = money(o.total_person_hours, o.extra_fuel_kg_per_day != null ? o.extra_fuel_kg_per_day * nDays : null);
                return (
                  <div key={o.option} className={`rounded-xl border p-3 text-xs ${i === 0 ? "border-emerald-400/40 bg-emerald-400/10" : "border-white/10 bg-ink-950/40"}`}>
                    <div className="flex items-center justify-between">
                      <span className="flex items-center gap-1.5 font-semibold text-white">
                        {o.option === "work_night" && <Moon size={13} className="text-sky-300" />}
                        {meta.label}
                      </span>
                      {i === 0 && <Badge tone="green">least harmful</Badge>}
                    </div>
                    <div className="text-slate-500">{meta.desc}</div>
                    <div className="mt-2 grid grid-cols-3 gap-2">
                      <div><div className="text-slate-500">extra person-hours/day</div><div className="font-mono text-base text-white">{fmtNum(o.extra_person_hours_per_day, 0)}</div></div>
                      <div><div className="text-slate-500">extra CO₂/day</div><div className="font-mono text-base text-white">{fmtNum(o.extra_co2_kg_per_day, 0)} kg</div></div>
                      <div><div className="text-slate-500">whole project ({nDays} days)</div><div className="font-mono text-base text-white">{fmtNum(o.total_person_hours, 0)} h</div></div>
                    </div>
                    {o.reliability && <ReliabilityLine evidence={o.reliability} workZone />}
                    {rupees !== null && (
                      <div className="mt-1 text-amber-200">≈ {cur}{fmtNum(rupees, 0)} over {nDays} days at your values</div>
                    )}
                    {o.abandoned_trips_per_day != null && o.abandoned_trips_per_day >= 1 && (
                      <div className={`mt-1 ${o.strands_more ? "text-amber-200" : "text-slate-400"}`}>
                        ≈ {fmtNum(o.abandoned_trips_per_day, 0)} trips abandoned per day
                        {o.strands_more ? " — more than the best option, so its delay looks too low (ranked last)" : ""}
                      </div>
                    )}
                    {o.teleports > 0 && (
                      <div className="mt-1 text-rose-300">
                        gridlock indicator: {o.teleports} teleports
                        {o.reference_teleports != null && <span className="text-slate-400"> (same window without works: {o.reference_teleports})</span>}
                      </div>
                    )}
                    {o.run_ids[0] && (
                      <div className="mt-1 flex gap-3">
                        <Link to={`/live?run=${o.run_ids[0]}`} className="text-cyan-300 hover:text-white">replay</Link>
                        <Link to={`/report/${o.run_ids[0]}`} className="text-violet-300 hover:text-white">AI report</Link>
                      </div>
                    )}
                  </div>
                );
              })}
              <ul className="list-disc space-y-0.5 pl-4 text-[10px] text-slate-500">
                {res.notes.map((n) => <li key={n}>{n}</li>)}
                <li>{cur} values appear only if you enter your own value of time and fuel price; fuel litres assume {PETROL_KG_PER_L} kg/L.</li>
              </ul>
            </Card>
          </motion.div>
        )}
      </div>
    </div>
  );
}
