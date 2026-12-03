import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ScatterplotLayer } from "@deck.gl/layers";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Pause, Play, Radio } from "lucide-react";
import { api, networkId, STATIC, type RealDetector } from "../lib/api";
import { useCity, useGeometry } from "../lib/hooks";
import TwinMap from "../components/TwinMap";
import { Badge, Card, ErrorBox, Kpi, Segmented, Spinner } from "../components/ui";
import { esc, fmtNum } from "../lib/util";

type Metric = "flow" | "occupancy" | "speed";
type RGBA = [number, number, number, number];

const SOURCE =
  "Measured traffic: Ayuntamiento de Madrid open data (CC BY 4.0) · Roads © OpenStreetMap contributors (ODbL)";

const slotClock = (s: number) => `${String(Math.floor(s / 4)).padStart(2, "0")}:${String((s % 4) * 15).padStart(2, "0")}`;

/** Linear blend through colour stops; x in [0, 1]. */
function ramp(x: number, stops: [number, number, number][], alpha = 230): RGBA {
  const t = Math.max(0, Math.min(1, x)) * (stops.length - 1);
  const i = Math.min(Math.floor(t), stops.length - 2);
  const k = t - i;
  const a = stops[i];
  const b = stops[i + 1];
  return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k, alpha];
}

const LOAD_STOPS: [number, number, number][] = [
  [56, 189, 248],
  [52, 211, 153],
  [251, 191, 36],
  [244, 63, 94],
];
const SPEED_STOPS: [number, number, number][] = [
  [244, 63, 94],
  [251, 191, 36],
  [52, 211, 153],
];

const SCALE: Record<Metric, { label: string; unit: string; max: number; color: (v: number) => RGBA; legend: string }> = {
  flow: { label: "Flow", unit: "veh/h", max: 1800, color: (v) => ramp(v / 1800, LOAD_STOPS), legend: "0 → 1,800 veh/h" },
  occupancy: { label: "Occupancy", unit: "%", max: 30, color: (v) => ramp(v / 30, LOAD_STOPS), legend: "0 → 30 % (≥ 30 % = queueing)" },
  speed: { label: "Speed (M-30)", unit: "km/h", max: 90, color: (v) => ramp(v / 90, SPEED_STOPS), legend: "red slow → green 90 km/h" },
};

export default function RealTraffic() {
  const [params] = useSearchParams();
  const net = networkId();
  const { city } = useCity();
  const geom = useGeometry(net);
  const dets = useQuery({ queryKey: ["realdet", net], queryFn: () => api.realDetectors(net), retry: 0, staleTime: Infinity });
  const days = useQuery({ queryKey: ["obsdays", net], queryFn: () => api.observedDays(net), retry: 0, staleTime: Infinity });
  const prof = useQuery({ queryKey: ["obsprof", net], queryFn: () => api.observedProfile(net), retry: 0, staleTime: Infinity });

  const defaultDate = useMemo(() => {
    const d = days.data?.days ?? [];
    const mid = [...d].reverse().find((x) => ["Tuesday", "Wednesday", "Thursday"].includes(x.weekday));
    return (mid ?? d[d.length - 1])?.date ?? null;
  }, [days.data]);
  const forecastDemo = days.data?.forecast_replay;
  const requestedExample = params.get("example") === "1" ? forecastDemo : undefined;
  const [date, setDate] = useState<string | null>(null);
  const day = date ?? requestedExample?.day ?? defaultDate;
  const obs = useQuery({ queryKey: ["obs", net, day], queryFn: () => api.observed(net, day!), enabled: !!day, staleTime: Infinity });

  const [slot, setSlot] = useState(34); // 08:30
  const [metric, setMetric] = useState<Metric>("flow");
  const [playing, setPlaying] = useState(false);
  const [selection, setSel] = useState<number | null>();
  const sel = selection === undefined ? requestedExample?.detector ?? null : selection;
  const [horizon, setHorizon] = useState<15 | 30>(15);
  const forecastEnabled = net === "madrid_core" && Boolean(day?.startsWith("2026-09-")) && sel !== null
    && (!STATIC || (forecastDemo?.day === day && forecastDemo.detector === sel));
  const forecasts = useQuery({
    queryKey: ["observedForecast", net, day, sel, metric, horizon],
    queryFn: () => api.observedForecast(net, day!, sel!, metric, horizon),
    enabled: forecastEnabled,
    staleTime: Infinity,
    retry: false,
  });

  useEffect(() => {
    if (!playing) return;
    const h = setInterval(() => setSlot((s) => (s + 1) % 96), 650);
    return () => clearInterval(h);
  }, [playing]);

  const col = useMemo(() => {
    const m = new Map<number, number>();
    obs.data?.detectors.forEach((id, i) => m.set(id, i));
    return m;
  }, [obs.data]);

  // value of one detector at the current slot in the chosen metric (null = no valid sample)
  const valueOf = (id: number): number | null => {
    const c = col.get(id);
    if (c === undefined || !obs.data) return null;
    if (metric === "flow") {
      const v = obs.data.count[slot][c];
      return v == null ? null : v * 4;
    }
    return (metric === "occupancy" ? obs.data.occupancy : obs.data.speed)[slot][c];
  };

  const detList: RealDetector[] = useMemo(
    () => (dets.data?.detectors ?? []).filter((d) => metric !== "speed" || d.has_speed),
    [dets.data, metric],
  );

  // colour each matched road edge by the mean value of the detectors on it
  const edgeColors = useMemo(() => {
    const acc: Record<string, { s: number; n: number }> = {};
    for (const d of detList) {
      const v = valueOf(d.id);
      if (!d.edge || v == null) continue;
      const a = (acc[d.edge] ??= { s: 0, n: 0 });
      a.s += v;
      a.n += 1;
    }
    const out: Record<string, RGBA> = {};
    for (const [e, a] of Object.entries(acc)) out[e] = SCALE[metric].color(a.s / a.n);
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detList, obs.data, slot, metric, col]);

  const layers = useMemo(() => {
    const data = detList.map((d) => {
      const v = valueOf(d.id);
      return {
        ...d,
        v,
        tooltipHtml: `<div style="font-family:Inter;font-size:12px"><b>${esc(d.name)}</b><br/>detector ${esc(d.id)} · ${esc(d.type)}${
          d.direction ? ` · ${esc(d.direction)}` : ""
        }<br/>${slotClock(slot)}: <b>${v == null ? "no valid data" : `${fmtNum(v, 0)} ${SCALE[metric].unit}`}</b><br/><span style="opacity:.6">road ${
          esc(d.edge ?? "not matched")
        } · ${d.completeness != null ? `${Math.round(d.completeness * 100)}% complete` : ""}</span></div>`,
      };
    });
    return [
      new ScatterplotLayer<(typeof data)[number]>({
        id: "x-detectors",
        data,
        getPosition: (d) => [d.lon, d.lat],
        getRadius: (d) => (d.id === sel ? 26 : 16),
        radiusUnits: "meters",
        radiusMinPixels: 3,
        radiusMaxPixels: 12,
        stroked: true,
        getLineColor: (d) => (d.id === sel ? [255, 255, 255, 255] : [10, 14, 23, 220]),
        lineWidthMinPixels: 1,
        getFillColor: (d) => (d.v == null ? [100, 116, 139, 160] : SCALE[metric].color(d.v)),
        pickable: true,
        // drawn and picked above the roads, so a click on a dot selects the detector
        parameters: { depthCompare: "always" },
        onClick: (info) => info.object && setSel(info.object.id),
        updateTriggers: { getFillColor: [slot, metric, obs.data], getRadius: [sel], getLineColor: [sel] },
      }),
    ];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detList, obs.data, slot, metric, sel, col]);

  if (city && !city.has_real_data) {
    return (
      <div className="mx-auto max-w-2xl p-8">
        <Card className="p-6">
          <div className="text-xs font-semibold uppercase tracking-wider text-amber-300">No measured data</div>
          <h2 className="mt-2 text-xl font-bold text-white">{city.label} has no real traffic counts</h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-400">
            {city.label} is the simulation demo: its traffic is synthetic. Switch the city at the top of the menu to <b>Madrid</b> to see
            measured detector data.
          </p>
        </Card>
      </div>
    );
  }
  const pageError = dets.error ?? days.error ?? geom.error;
  if (pageError) return <div className="p-6"><ErrorBox error={pageError} /></div>;
  if (!geom.data || !dets.data || !days.data) return <div className="p-6"><Spinner label="Loading measured traffic…" /></div>;

  const total = obs.data?.total_by_slot[slot] ?? null;
  const reporting = obs.data ? obs.data.count[slot].filter((v) => v != null).length : 0;
  const weekend = obs.data ? ["Saturday", "Sunday"].includes(obs.data.weekday) : false;
  const typical = prof.data ? (weekend ? prof.data.weekend : prof.data.weekday)[slot] : null;
  const vsTypical = total != null && typical ? (100 * (total - typical)) / typical : null;

  const series = (obs.data?.total_by_slot ?? []).map((v, i) => ({
    s: i,
    today: v,
    typical: prof.data ? (weekend ? prof.data.weekend : prof.data.weekday)[i] : null,
  }));
  const selDet = dets.data.detectors.find((d) => d.id === sel) ?? null;
  const forecast = forecasts.data?.rows.find((r) => r.slot === slot);
  const selCol = sel != null ? col.get(sel) : undefined;
  const selSeries =
    selCol !== undefined && obs.data
      ? obs.data.count.map((r, i) => ({ s: i, flow: r[selCol] == null ? null : r[selCol]! * 4, occ: obs.data!.occupancy[i][selCol] }))
      : [];

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto p-3 lg:flex-row lg:overflow-hidden">
      <div className="relative min-h-[420px] flex-1 overflow-hidden rounded-2xl border border-white/10">
        <TwinMap
          className="absolute inset-0"
          geometry={geom.data}
          colorOverride={edgeColors}
          toggles={{ congestion: true, trails: false, vehicles: false, signals: false, heat: false, pois: false }}
          extraLayers={layers}
          onEdgeClick={(e) => {
            const d = detList.find((x) => x.edge === e.id);
            if (d) setSel(d.id);
          }}
          pitch={55}
          zoom={14.6}
          initialScope="city"
          areaLabel="Measured traffic area"
          footer={SOURCE}
          label={`${city?.label ?? "Madrid"} · measured ${SCALE[metric].label.toLowerCase()} · ${obs.data?.weekday ?? ""} ${day ?? ""} ${slotClock(slot)}`}
        />
        <div className="absolute bottom-6 left-3 rounded-lg border border-white/10 bg-ink-900/85 px-3 py-2 text-[11px] text-slate-300 backdrop-blur">
          <div className="mb-1 font-semibold text-white">{SCALE[metric].label}</div>
          <div
            className="h-2 w-40 rounded-full"
            style={{
              background: `linear-gradient(90deg, ${(metric === "speed" ? SPEED_STOPS : LOAD_STOPS).map((c) => `rgb(${c.join(",")})`).join(",")})`,
            }}
          />
          <div className="mt-1 text-slate-400">{SCALE[metric].legend}</div>
          <div className="mt-1 text-slate-500">dots = detectors · coloured roads = matched road segments</div>
        </div>
      </div>

      <div className="flex w-full flex-col gap-3 lg:w-[400px] lg:overflow-y-auto">
        <Card className="p-4">
          <div className="flex items-center gap-2">
            <Radio size={16} className="text-emerald-300" />
            <div className="font-semibold text-white">Real traffic (measured)</div>
            <Badge tone="green">real data</Badge>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
            {dets.data.total} city detectors in this area ({dets.data.matched} matched to a road of the twin). Every 15 minutes each
            detector reports vehicles counted, the share of time it detects a vehicle, and speed on the M-30.
            Choose a date, drag the timeline, then select a detector to see its readings and any available forecasts.
          </p>
          {forecastDemo && (day !== forecastDemo.day || sel !== forecastDemo.detector || slot !== 34) && (
            <button
              type="button"
              className="mt-3 rounded-lg border border-cyan-300/30 px-3 py-2 text-sm font-medium text-cyan-200 hover:bg-cyan-300/10"
              onClick={() => {
                setDate(forecastDemo.day);
                setSel(forecastDemo.detector);
                setSlot(34);
                setMetric("flow");
                setHorizon(15);
                setPlaying(false);
              }}
            >
              Open the saved forecast example
            </button>
          )}
          <div className="mt-3 grid grid-cols-2 gap-2">
            <label className="text-[11px] text-slate-400">
              Day
              <select
                aria-label="Day"
                className="mt-1 w-full rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-sm text-white"
                value={day ?? ""}
                onChange={(e) => setDate(e.target.value)}
              >
                {[...days.data.days].reverse().map((d) => (
                  <option key={d.date} value={d.date}>
                    {d.date} · {d.weekday.slice(0, 3)}
                  </option>
                ))}
              </select>
            </label>
            <div className="text-[11px] text-slate-400">
              Measure
              <div className="mt-1">
                <Segmented<Metric>
                  value={metric}
                  onChange={setMetric}
                  options={[
                    { value: "flow", label: "Flow" },
                    { value: "occupancy", label: "Occup." },
                    { value: "speed", label: "Speed" },
                  ]}
                />
              </div>
            </div>
          </div>
          <div className="mt-3 flex items-center gap-3">
            <button
              onClick={() => setPlaying((p) => !p)}
              className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-r from-neon-cyan to-neon-violet text-ink-950"
              aria-label={playing ? "Pause" : "Play the day"}
            >
              {playing ? <Pause size={16} /> : <Play size={16} />}
            </button>
            <input type="range" aria-label="Traffic replay time" min={0} max={95} value={slot} onChange={(e) => setSlot(Number(e.target.value))} className="flex-1 accent-cyan-400" />
            <span className="w-12 font-mono text-sm text-white">{slotClock(slot)}</span>
          </div>
          {obs.isFetching && (
            <p role="status" className="mt-2 text-xs text-slate-300">Loading readings for {day}…</p>
          )}
          {obs.error && <div className="mt-2"><ErrorBox error={obs.error} /></div>}
        </Card>

        <div className="grid grid-cols-3 gap-2">
          <Kpi label="Vehicles / 15 min" value={fmtNum(total, 0)} hint="sum over all reporting detectors" />
          <Kpi label="Detectors" value={`${reporting}`} tone="violet" hint="detectors with a valid sample in this 15 minutes" />
          <Kpi
            label="vs typical"
            value={vsTypical == null ? "–" : `${vsTypical > 0 ? "+" : ""}${vsTypical.toFixed(0)}%`}
            tone={vsTypical == null ? "cyan" : vsTypical > 10 ? "red" : vsTypical < -10 ? "green" : "amber"}
            hint={`compared with the mean ${weekend ? "weekend" : "weekday"} at the same time (${prof.data?.days ?? "–"} days)`}
          />
        </div>

        <Card className="p-4">
          <div className="mb-1 text-sm font-semibold text-white">Whole area, this day vs a typical {weekend ? "weekend" : "weekday"}</div>
          <div className="text-[11px] text-slate-500">vehicles per 15 minutes, summed over detectors</div>
          <ResponsiveContainer width="100%" height={170}>
            <AreaChart data={series} margin={{ top: 8, right: 6, bottom: 0, left: -12 }}>
              <defs>
                <linearGradient id="gToday" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.45} />
                  <stop offset="100%" stopColor="#22d3ee" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
              <XAxis dataKey="s" type="number" domain={[0, 95]} ticks={[0, 24, 48, 72, 95]} tickFormatter={(v) => slotClock(Number(v))} stroke="#64748b" fontSize={11} />
              <YAxis stroke="#64748b" fontSize={11} />
              <Tooltip
                contentStyle={{ background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 }}
                labelFormatter={(v) => slotClock(Number(v))}
                formatter={(v: number, n) => [fmtNum(v, 0), n]}
              />
              <Area type="monotone" dataKey="typical" name="typical" stroke="#94a3b8" strokeDasharray="4 3" fill="none" strokeWidth={1.5} isAnimationActive={false} />
              <Area type="monotone" dataKey="today" name={day ?? "today"} stroke="#22d3ee" fill="url(#gToday)" strokeWidth={2} isAnimationActive={false} />
              <ReferenceLine x={slot} stroke="#a78bfa" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </Card>

        <Card className="p-4">
          <label className="mb-3 block text-xs text-slate-400">
            Traffic detector
            <select
              className="mt-1 block w-full rounded-lg border border-white/10 bg-ink-900 px-2 py-1.5 text-sm text-white"
              value={sel ?? ""}
              onChange={(event) => setSel(event.target.value ? Number(event.target.value) : null)}
            >
              <option value="">Select a detector</option>
              {selDet && !detList.some((d) => d.id === selDet.id) && (
                <option value={selDet.id}>{selDet.name} ({selDet.id})</option>
              )}
              {detList.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.id})</option>)}
            </select>
          </label>
          {selDet ? (
            <>
              <div className="text-sm font-semibold text-white">{selDet.name}</div>
              <div className="text-[11px] text-slate-500">
                detector {selDet.id} · {selDet.type} · road {selDet.edge ?? "not matched"} ·{" "}
                {selDet.completeness != null ? `${Math.round(selDet.completeness * 100)}% of samples valid` : ""}
              </div>
              <ResponsiveContainer width="100%" height={150}>
                <LineChart data={selSeries} margin={{ top: 8, right: 6, bottom: 0, left: -12 }}>
                  <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
                  <XAxis dataKey="s" type="number" domain={[0, 95]} ticks={[0, 24, 48, 72, 95]} tickFormatter={(v) => slotClock(Number(v))} stroke="#64748b" fontSize={11} />
                  <YAxis yAxisId="f" stroke="#64748b" fontSize={11} />
                  <YAxis yAxisId="o" orientation="right" stroke="#64748b" fontSize={11} />
                  <Tooltip
                    contentStyle={{ background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 }}
                    labelFormatter={(v) => slotClock(Number(v))}
                  />
                  <Line yAxisId="f" type="monotone" dataKey="flow" name="flow (veh/h)" stroke="#22d3ee" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line yAxisId="o" type="monotone" dataKey="occ" name="occupancy (%)" stroke="#f59e0b" dot={false} strokeWidth={1.5} isAnimationActive={false} />
                  <ReferenceLine yAxisId="f" x={slot} stroke="#a78bfa" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
              {forecastEnabled && (
                <div className="mt-3 border-t border-white/10 pt-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-sm font-semibold text-white">Historical forecast replay</div>
                    <Segmented<15 | 30>
                      value={horizon}
                      onChange={setHorizon}
                      options={[{ value: 15, label: "+15 min" }, { value: 30, label: "+30 min" }]}
                    />
                  </div>
                  {forecasts.isFetching ? (
                    <div className="mt-2 text-xs text-slate-400">Loading forecast…</div>
                  ) : forecast ? (
                    <div className="mt-2 space-y-1 text-xs text-slate-400">
                      <div>For {forecast.target_time.replace("T", " ")} Madrid time</div>
                      <div className="font-semibold text-white">{fmtNum(forecast.point, 1)} {forecasts.data?.unit}</div>
                      <div>80% prediction interval {fmtNum(forecast.low, 1)}–{fmtNum(forecast.high, 1)} {forecasts.data?.unit}</div>
                      <div>{forecast.reading_age_minutes === null ? "No valid detector reading in the preceding 45 minutes" :
                        `Latest detector reading at issuance ${forecast.reading_age_minutes} min old`}</div>
                    </div>
                  ) : (
                    <div className="mt-2 text-xs text-slate-400">
                      {forecasts.isError ? "Could not load forecasts." : "No evaluated forecast for this detector, measure and time."}
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            <div className="text-sm text-slate-400">Click a detector dot on the map to see its whole day (flow and occupancy).</div>
          )}
        </Card>

        <Card className="p-4 text-[11px] leading-relaxed text-slate-400">
          <b className="text-slate-300">What this is used for.</b> These counts are the ground truth for calibrating the Madrid simulation
          (median weekday 07:30-09:00, April-July; 20 % of detectors held out) and for testing forecasts on real data. Calibration status:{" "}
          {city?.calibration?.calibrated ? (
            <span className="text-emerald-300">calibrated runs available</span>
          ) : city?.simulation_ready ? (
            <span className="text-amber-300">simulation runs available for exploration while calibration continues</span>
          ) : (
            <span className="text-amber-300">in progress, so simulation tools are not yet available for Madrid</span>
          )}
          .{" "}
          <Link to="/platform" className="text-neon-cyan hover:underline">
            Data &amp; Platform
          </Link>
          <div className="mt-2 text-slate-500">{SOURCE}. Counts are the published hourly intensity of each 15-minute period divided by 4; samples flagged as errors are excluded.</div>
        </Card>
      </div>
    </div>
  );
}
