import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeftRight, Columns2, GripVertical, SplitSquareHorizontal } from "lucide-react";
import { api, networkId, type RunRow } from "../lib/api";
import { clockHour, clockLabel, closedAt, useReplay } from "../lib/useReplay";
import { usePlayback } from "../lib/usePlayback";
import { useBuildings, useGeometry, usePlaybackKeys, useV2Config } from "../lib/hooks";
import TwinMap, { type ViewTarget } from "../components/TwinMap";
import PlaybackBar from "../components/PlaybackBar";
import { DeltaTable, DualSeries } from "../components/charts";
import { Card, Segmented, Spinner } from "../components/ui";
import { floorIndex, fmtNum } from "../lib/util";
import { useJob } from "../lib/hooks";

const GROUP_LABEL: Record<string, string> = { showcase: "Showcase (animated)", web: "Created in the web app", other: "Other" };
const COMPARE_RUNS_KEY = ["runs", "", false, "compare"] as const;

function groupOf(r: RunRow) {
  if (r.group === "showcase") return "showcase";
  if (r.group === "web" || r.source === "dashboard") return "web";
  return r.group && /^E\d/.test(r.group) ? r.group : "other";
}

function RunSelect({ value, onChange, label, currentName }: { value: string | null; onChange: (id: string) => void; label: string; currentName?: string }) {
  const runs = useQuery({ queryKey: COMPARE_RUNS_KEY, queryFn: () => api.runs({ limit: 3000 }) });
  const [filter, setFilter] = useState("");
  const groups = useMemo(() => {
    const m = new Map<string, RunRow[]>();
    const search = filter.trim().toLowerCase();
    for (const r of runs.data?.runs ?? []) {
      if (search && !`${r.name} ${r.kinds ?? ""} ${r.weather ?? ""}`.toLowerCase().includes(search)) continue;
      const g = groupOf(r);
      const group = m.get(g);
      if (group) group.push(r);
      else m.set(g, [r]);
    }
    const order = (g: string) => (g === "showcase" ? "0" : g === "web" ? "1" : g === "other" ? "9" : `5${g}`);
    return [...m.entries()].sort((a, b) => order(a[0]).localeCompare(order(b[0])));
  }, [runs.data, filter]);
  const listed = !!value && !!runs.data?.runs.some((r) => r.run_id === value);
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1">
      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-slate-500">
        {label}
        <input aria-label={`Filter runs: ${label}`} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="filter (e.g. severe, rain, ambulance)"
          className="ml-auto w-44 rounded-md border border-white/10 bg-ink-950/80 px-2 py-0.5 text-[11px] normal-case tracking-normal text-slate-200" />
      </div>
      <select aria-label={`Run: ${label}`} value={value ?? ""} onChange={(e) => onChange(e.target.value)}
        className="w-full truncate rounded-lg border border-white/10 bg-ink-950/80 px-2 py-2 text-xs text-slate-200">
        <option value="">choose a run…</option>
        {value && !listed && <option value={value}>{currentName ?? value}</option>}
        {groups.map(([g, rs]) => (
          <optgroup key={g} label={`${GROUP_LABEL[g] ?? `Experiment ${g}`} (${rs.length})`}>
            {rs.slice(0, 400).map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.animated ? "▶ " : ""}{r.name} · {r.vehicles_per_hour} veh/h · s{r.seed}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </div>
  );
}

function AnimateButton({ runId }: { runId: string }) {
  const qc = useQueryClient();
  const [job, setJob] = useState<string | null>(null);
  const j = useJob(job, () => {
    setJob(null);
    qc.invalidateQueries({ queryKey: ["run", runId] });
  });
  if (j) return <div className="text-xs text-amber-200">re-simulating {Math.round((j.progress ?? 0) * 100)}%</div>;
  return (
    <button onClick={async () => setJob((await api.animate(runId)).job_id)} className="rounded-lg bg-amber-300 px-3 py-1 text-xs font-semibold text-ink-950">
      Generate animation
    </button>
  );
}

export default function Compare() {
  const [params, setParams] = useSearchParams();
  const base = params.get("base");
  const other = params.get("other");
  const [showExample, setShowExample] = useState(params.get("example") === "1");
  const examples = useQuery({
    queryKey: ["runs", "animated"],
    queryFn: () => api.runs({ only_animated: true, limit: 50 }),
    enabled: !base && !other,
  });
  const closure = examples.data?.runs.find((r) => r.name.startsWith("Showcase peak closure (none)"));
  const exampleBaseline = useQuery({
    queryKey: ["compare-example-baseline", closure?.run_id],
    queryFn: () => api.baseline(closure!.run_id),
    enabled: showExample && !base && !other && !!closure,
    retry: false,
  });
  useEffect(() => {
    if (showExample && !base && !other && closure && exampleBaseline.data?.exists && exampleBaseline.data.animated) {
      setParams({ base: exampleBaseline.data.run_id, other: closure.run_id }, { replace: true });
      setShowExample(false);
    }
  }, [showExample, base, other, closure, exampleBaseline.data, setParams]);
  const geom = useGeometry();
  const v2 = useV2Config();
  const bld = useBuildings();
  const [tNow, setTNow] = useState(0);
  const A = useReplay(base, tNow);
  const B = useReplay(other, tNow);
  const tMax = Math.max(A.tMax || 0, B.tMax || 0, 60);
  const pb = usePlayback(0, tMax, { autoplay: true, speed: 30 });
  useEffect(() => setTNow(pb.time), [Math.floor(pb.time / 300)]); // eslint-disable-line react-hooks/exhaustive-deps
  usePlaybackKeys({ playing: pb.playing, setPlaying: pb.setPlaying, seek: pb.seek, time: pb.time });
  const cmp = useQuery({ queryKey: ["cmp", base, other], queryFn: () => api.compare(base!, other!), enabled: !!base && !!other });
  const [series, setSeries] = useState<"halting" | "running">("halting");
  const [mode, setMode] = useState<"side" | "swipe">("swipe");
  const [split, setSplit] = useState(50);
  const [viewA, setViewA] = useState<ViewTarget | null>(null);
  const [viewB, setViewB] = useState<ViewTarget | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const set = (k: "base" | "other", v: string) => {
    const p = new URLSearchParams(params);
    p.set(k, v);
    setParams(p);
  };
  useEffect(() => pb.seek(0), [base, other]); // eslint-disable-line react-hooks/exhaustive-deps

  const incEdge = B.detail?.scenario.incident?.kind === "closure" ? B.detail.scenario.incident.edges[0] : undefined;
  const detour = useQuery({ queryKey: ["detour", incEdge], queryFn: () => api.detour(networkId(), incEdge!), enabled: !!incEdge });
  const now = useMemo(() => {
    const f = (ts: typeof A.ts) => (ts ? ts.halting[floorIndex(ts.time, pb.time)] : null);
    return { a: f(A.ts), b: f(B.ts) };
  }, [A.ts, B.ts, pb.time]);
  const clock = B.detail?.scenario.clock_start ?? A.detail?.scenario.clock_start ?? null;

  const drag = (e: React.PointerEvent) => {
    e.preventDefault();
    const move = (ev: PointerEvent) => {
      const r = box.current?.getBoundingClientRect();
      if (r) setSplit(Math.max(3, Math.min(97, ((ev.clientX - r.left) / r.width) * 100)));
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  if (!geom.data) return <div className="grid h-full place-items-center"><Spinner label="loading network" /></div>;

  const markers = (() => {
    const inc = B.detail?.scenario.incident ?? A.detail?.scenario.incident;
    if (!inc) return [];
    return [{ t: inc.start, label: inc.kind.replace("_", " "), color: "#f43f5e" }, ...(inc.end ? [{ t: inc.end, label: "lifted", color: "#34d399" }] : [])];
  })();

  const mapFor = (r: typeof A, label: string, extra: Partial<React.ComponentProps<typeof TwinMap>> = {}) => (
    <TwinMap
      className="absolute inset-0"
      geometry={geom.data!}
      mapControls={false}
      time={pb.time}
      edgeStates={r.edges}
      trajectories={r.traj}
      signals={r.signals}
      closures={closedAt(r.edges, pb.time)}
      detours={label === "SCENARIO" && closedAt(r.edges, pb.time).length ? detour.data?.routes.map((x) => x.edges).slice(0, 2) ?? [] : []}
      pitch={40}
      zoom={13.3}
      buildings={bld.data}
      pois={v2.data?.pois}
      clockHour={clockHour(r.detail?.scenario.clock_start, pb.time)}
      colorMode={r.detail?.scenario.vehicle_mix && r.detail.scenario.vehicle_mix !== "car_only" ? "type" : "speed"}
      {...extra}
    />
  );

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto p-3">
      <div className="flex flex-wrap items-end gap-3">
        <RunSelect label="Baseline (left)" value={base} onChange={(v) => set("base", v)} currentName={A.detail?.scenario.name} />
        <button onClick={() => setParams({ ...(other ? { base: other } : {}), ...(base ? { other: base } : {}) })} className="mb-1 rounded-lg border border-white/10 p-2 text-slate-400 hover:text-white" aria-label="Swap">
          <ArrowLeftRight size={16} />
        </button>
        <RunSelect label="Scenario (right)" value={other} onChange={(v) => set("other", v)} currentName={B.detail?.scenario.name} />
        <Segmented
          options={[
            { value: "swipe" as const, label: <span className="flex items-center gap-1"><SplitSquareHorizontal size={13} /> Swipe</span> },
            { value: "side" as const, label: <span className="flex items-center gap-1"><Columns2 size={13} /> Side by side</span> },
          ]}
          value={mode}
          onChange={setMode}
        />
      </div>
      {!base && !other && (
        <Card className="flex flex-wrap items-center justify-between gap-3 p-4">
          <div>
            <p className="text-sm font-semibold text-white">Start with a fair comparison</p>
            <p className="mt-1 text-xs text-slate-400">Compare a peak-hour closure with a run using the same demand and random seed.</p>
            {showExample && (exampleBaseline.isError || (exampleBaseline.data && !exampleBaseline.data.animated) || (examples.isSuccess && !closure)) && (
              <p role="status" className="mt-1 text-xs text-amber-200">The saved pair is unavailable for this city. Choose two runs above.</p>
            )}
          </div>
          <button type="button" disabled={!closure || (showExample && exampleBaseline.isFetching)} onClick={() => setShowExample(true)}
            className="rounded-lg border border-cyan-300/30 px-3 py-2 text-sm font-medium text-cyan-200 hover:bg-cyan-300/10 disabled:opacity-50">
            {showExample && exampleBaseline.isFetching ? "Opening comparison…" : "Open example comparison"}
          </button>
        </Card>
      )}
      {cmp.data?.warnings.length ? (
        <div className="flex items-start gap-2 rounded-xl border border-amber-400/20 bg-amber-400/10 p-3 text-xs text-amber-100">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> Not directly comparable: {cmp.data.warnings.join("; ")}.
        </div>
      ) : null}

      {mode === "swipe" ? (
        <Card className="relative min-h-[420px] shrink-0 overflow-hidden md:flex-1">
          <div ref={box} className="absolute inset-0">
            {base ? mapFor(A, "BASELINE", { onViewChange: (v) => setViewB({ ...v, duration: 0 }), view: viewA }) : <div className="grid h-full place-items-center text-sm text-slate-500">select the baseline</div>}
            {other && (
              <div className="absolute inset-0" style={{ clipPath: `inset(0 0 0 ${split}%)` }}>
                {mapFor(B, "SCENARIO", { onViewChange: (v) => setViewA({ ...v, duration: 0 }), view: viewB })}
              </div>
            )}
            <div className="absolute inset-y-0 z-10 w-0.5 bg-white/80 shadow-[0_0_12px_rgba(255,255,255,0.6)]" style={{ left: `${split}%` }}>
              <button onPointerDown={drag} className="absolute top-1/2 -ml-4 -mt-5 grid h-10 w-8 cursor-ew-resize place-items-center rounded-lg bg-white text-ink-950 shadow-lg" aria-label="Drag to compare">
                <GripVertical size={16} />
              </button>
            </div>
            <div className="pointer-events-none absolute left-3 top-3 z-10 rounded-lg border border-white/10 bg-ink-900/85 px-3 py-1.5 text-xs backdrop-blur">
              <div className="font-semibold text-slate-200">◀ BASELINE · {A.detail?.scenario.name ?? "–"}</div>
              <div className="text-rose-300">queued now <b className="font-mono">{fmtNum(now.a, 0)}</b></div>
            </div>
            <div className="pointer-events-none absolute right-3 top-3 z-10 rounded-lg border border-white/10 bg-ink-900/85 px-3 py-1.5 text-right text-xs backdrop-blur">
              <div className="font-semibold text-slate-200">SCENARIO · {B.detail?.scenario.name ?? "–"} ▶</div>
              <div className="text-rose-300">queued now <b className="font-mono">{fmtNum(now.b, 0)}</b></div>
            </div>
            {[{ r: A, id: base, side: "left-3" }, { r: B, id: other, side: "right-3" }].map(({ r, id, side }) =>
              id && r.detail && !r.detail.animated ? (
                <div key={side} className={`absolute bottom-3 ${side} z-10 flex items-center gap-2 rounded-lg bg-ink-900/85 px-3 py-2 text-xs text-slate-300 backdrop-blur`}>
                  no vehicle trajectories <AnimateButton runId={id} />
                </div>
              ) : null,
            )}
          </div>
        </Card>
      ) : (
        <div className="grid shrink-0 gap-3 md:min-h-[380px] md:flex-1 md:grid-cols-2">
          {[
            { r: A, id: base, label: "BASELINE" },
            { r: B, id: other, label: "SCENARIO" },
          ].map(({ r, id, label }) => (
            <Card key={label} className="relative min-h-[360px] overflow-hidden">
              {id ? (
                <>
                  {mapFor(r, label, { label: `${label} · ${r.detail?.scenario.name ?? ""}` })}
                  <div className="absolute right-3 top-3 rounded-lg border border-white/10 bg-ink-900/85 px-3 py-1.5 text-right backdrop-blur">
                    <div className="text-[10px] uppercase tracking-wider text-slate-500">queued now</div>
                    <div className="font-mono text-xl font-bold text-rose-300">{fmtNum(label === "BASELINE" ? now.a : now.b, 0)}</div>
                  </div>
                  {r.detail && !r.detail.animated && (
                    <div className="absolute bottom-3 left-3 flex items-center gap-2 rounded-lg bg-ink-900/85 px-3 py-2 text-xs text-slate-300 backdrop-blur">
                      no vehicle trajectories <AnimateButton runId={id} />
                    </div>
                  )}
                  {r.loading && <div className="absolute bottom-3 right-3"><Spinner /></div>}
                </>
              ) : (
                <div className="grid h-full place-items-center text-sm text-slate-500">select a run</div>
              )}
            </Card>
          ))}
        </div>
      )}
      <PlaybackBar time={pb.time} tMin={0} tMax={tMax} playing={pb.playing} onPlay={pb.setPlaying} onSeek={pb.seek} speed={pb.speed} onSpeed={pb.setSpeed}
        markers={markers} format={(t) => clockLabel(clock, t)} unit={clock != null ? "clock" : "sim"} />
      {cmp.data && (
        <div className="grid gap-3 lg:grid-cols-2">
          <Card className="p-4">
            <div className="mb-2 text-sm font-semibold text-white">Whole-run metrics (scenario vs baseline)</div>
            <DeltaTable rows={cmp.data.rows} />
          </Card>
          <Card className="p-4">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-sm font-semibold text-white">Network state over time</div>
              <Segmented options={[{ value: "halting", label: "Queued" }, { value: "running", label: "In network" }]} value={series} onChange={(v) => setSeries(v as "halting" | "running")} />
            </div>
            {A.ts && B.ts && <DualSeries a={A.ts} b={B.ts} labels={["baseline", "scenario"]} field={series} time={pb.time} height={260} />}
          </Card>
        </div>
      )}
    </div>
  );
}
