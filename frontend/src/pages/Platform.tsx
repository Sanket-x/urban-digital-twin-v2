import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Database, Download, Globe2, Hammer, ListChecks, Network, ShieldCheck, Upload } from "lucide-react";
import { api, type GehResult } from "../lib/api";
import { useCity, useJob, useV2Config } from "../lib/hooks";
import RunPicker from "../components/RunPicker";
import { Badge, Card, ErrorBox, Kpi, SectionTitle } from "../components/ui";
import { fmtNum } from "../lib/util";

const tt = { contentStyle: { background: "rgba(10,14,23,0.95)", border: "1px solid rgba(148,163,184,0.2)", borderRadius: 10, fontSize: 12 } };

function Calibration() {
  const [runId, setRunId] = useState<string | null>(null);
  const [csv, setCsv] = useState("");
  const [res, setRes] = useState<GehResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { city } = useCity();
  const observed = city?.demand === "observed";
  const check = async () => {
    if (!runId) return;
    setBusy(true);
    setError(null);
    setRes(null);
    try {
      setRes(await api.geh(runId, csv));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center gap-2 text-sm font-semibold text-white"><Database size={16} className="text-neon-cyan" /> Field counts → calibration check (GEH)</div>
      <p className="text-xs text-slate-400">
        {observed ? (
          <>
            {city?.label}'s demand is already built from its detector counts (calibration not finished). Counts from roads
            without a detector (e.g. 15-min phone videos) can be checked here against a simulated run.
          </>
        ) : (
          <>Count vehicles on a few roads (e.g. 15-min phone videos at Pari Chowk), enter them in the template and compare with a simulated run.</>
        )}{" "}
        The usual calibration target is GEH &lt; 5 for at least 85 % of counts.{observed ? "" : " This is how the synthetic demand becomes real-data-calibrated demand."}
      </p>
      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <div className="mb-1 text-xs text-slate-400">1. Run to compare (needs edge counts, i.e. a run from the current version)</div>
          <RunPicker value={runId} onPick={(r) => setRunId(r.run_id)} height="h-40" defaultAnimated={false} />
        </div>
        <div className="space-y-2">
          <div className="text-xs text-slate-400">2. Paste or load your counts CSV</div>
          <textarea value={csv} onChange={(e) => setCsv(e.target.value)} rows={7} placeholder={"edge,begin_s,end_s,count\n..."}
            className="w-full rounded-lg border border-white/10 bg-ink-950 p-2 font-mono text-[11px] text-slate-200" />
          <div className="flex flex-wrap gap-2">
            <a href="/api/calibration/template" download="field_counts_template.csv" className="inline-flex items-center gap-1 rounded-lg border border-white/15 px-2 py-1 text-[11px] text-slate-200"><Download size={12} /> template</a>
            <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-white/15 px-2 py-1 text-[11px] text-slate-200">
              <Upload size={12} /> load file
              <input type="file" accept=".csv,text/csv" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setCsv(await f.text()); }} />
            </label>
            <button onClick={check} disabled={!runId || !csv.trim() || busy} className="rounded-lg bg-neon-cyan px-3 py-1 text-[11px] font-bold text-ink-950 disabled:opacity-40">{busy ? "checking…" : "3. Check"}</button>
          </div>
        </div>
      </div>
      {error && <ErrorBox error={error} />}
      {res && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="space-y-3">
          <div className="grid grid-cols-3 gap-2">
            <Kpi label="Counts with GEH < 5" value={`${Math.round(res.share_geh_below_5 * 100)}%`} tone={res.share_geh_below_5 >= 0.85 ? "green" : "red"} />
            <Kpi label="Suggested demand scale" value={fmtNum(res.suggested_demand_scale, 2)} unit="×" tone="violet" />
            <Kpi label="Counts" value={res.rows.length} />
          </div>
          <ResponsiveContainer width="100%" height={Math.max(140, res.rows.length * 22)}>
            <BarChart data={res.rows.map((r, i) => ({ name: `${r.edge.slice(0, 14)} #${i + 1}`, geh: +r.geh.toFixed(2) }))} layout="vertical" margin={{ left: 40 }}>
              <XAxis type="number" stroke="#64748b" fontSize={10} />
              <YAxis type="category" dataKey="name" stroke="#94a3b8" fontSize={10} width={120} />
              <Tooltip {...tt} />
              <ReferenceLine x={5} stroke="#fbbf24" strokeDasharray="4 4" />
              <Bar dataKey="geh" radius={[0, 6, 6, 0]}>{res.rows.map((r, i) => <Cell key={i} fill={r.geh < 5 ? "#34d399" : "#f43f5e"} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
          <div className="text-[11px] text-slate-500">{res.criterion}</div>
        </motion.div>
      )}
    </Card>
  );
}

function BuildTwin() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [bbox, setBbox] = useState(["", "", "", ""]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<any>(null);
  const job = useJob(jobId, (j) => {
    setJobId(null);
    if (j.status === "done") setDone(j.analysis);
    else setError(j.error ?? "build failed");
    qc.invalidateQueries({ queryKey: ["status"] });
  });
  const nums = bbox.map(Number);
  const valid = name.trim().length > 1 && nums.every((x) => Number.isFinite(x)) && bbox.every((x) => x !== "") && nums[0] < nums[2] && nums[1] < nums[3];
  const start = async () => {
    setError(null);
    setDone(null);
    try {
      setJobId((await api.buildNetwork(name, nums)).job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center gap-2 text-sm font-semibold text-white"><Globe2 size={16} className="text-neon-violet" /> Build a twin of any area</div>
      <p className="text-xs text-slate-400">
        Enter a small box (up to about 5 × 5 km; get the corner coordinates from openstreetmap.org). The same pipeline that built the existing cities then downloads
        the OpenStreetMap roads, clips them, builds the SUMO network with the signal rule and extracts places and buildings. Needs internet.
      </p>
      <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-5">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="name, e.g. noida_sector_18" className="col-span-2 rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 text-slate-200 md:col-span-1" />
        {["west lon", "south lat", "east lon", "north lat"].map((ph, i) => (
          <input key={ph} value={bbox[i]} onChange={(e) => setBbox(bbox.map((x, j) => (j === i ? e.target.value : x)))} placeholder={ph}
            className="rounded-lg border border-white/10 bg-ink-950 px-2 py-1.5 font-mono text-slate-200" />
        ))}
      </div>
      <button onClick={start} disabled={!valid || !!jobId} className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-neon-violet to-neon-cyan px-4 py-2 text-sm font-bold text-ink-950 disabled:opacity-40">
        <Hammer size={14} /> {jobId ? "Building…" : "Build the twin"}
      </button>
      {job && job.status === "running" && (
        <div>
          <div className="h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-neon-violet transition-all" style={{ width: `${(job.progress ?? 0) * 100}%` }} /></div>
          <div className="mt-1 text-[11px] text-slate-400">{job.stage}</div>
        </div>
      )}
      {error && <ErrorBox error={error} />}
      {done && (
        <div className="rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-50">
          Built <b>{done.network_id}</b>: {done.info?.edges} roads, {done.info?.traffic_lights} signals, {done.places?.pois} places, {done.places?.buildings} buildings.
          It is stored in networks/{done.network_id}/ and can be simulated from the command line (python cli.py run --network {done.network_id}).
        </div>
      )}
    </Card>
  );
}

export default function Platform() {
  const v2 = useV2Config();
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <SectionTitle kicker="Platform" title="Real data, new cities and the honest fine print"
        sub="Tools that turn the prototype into something a city could adopt: calibration against field counts, a twin for any area, and an explicit register of every assumption." />
      <Calibration />
      <BuildTwin />
      <div className="grid gap-4 md:grid-cols-2">
        <Card className="space-y-2 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white"><Network size={16} className="text-neon-cyan" /> Networks on this machine</div>
          {status.data?.networks.map((n) => (
            <div key={n.id} className="flex items-center justify-between rounded-lg bg-white/5 px-3 py-2 text-xs">
              <span className="font-semibold text-slate-200">{n.id}</span>
              <span className="text-slate-400">{n.edges ?? "–"} roads · {n.traffic_lights ?? "–"} signals · {fmtNum(n.road_km)} km</span>
            </div>
          ))}
        </Card>
        <Card className="space-y-2 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white"><ListChecks size={16} className="text-amber-300" /> Assumptions register</div>
          <ul className="space-y-1.5 text-xs text-slate-300">
            {v2.data?.assumptions.map((a) => <li key={a} className="flex gap-2"><Badge tone="amber">assumed</Badge>{a}</li>)}
          </ul>
        </Card>
      </div>
      <Card className="space-y-2 p-5 text-xs text-slate-400">
        <div className="flex items-center gap-2 text-sm font-semibold text-white"><ShieldCheck size={16} className="text-emerald-400" /> Engineering</div>
        <div>Automated pytest suite (unit, simulation, API and end-to-end tests), a GitHub Actions workflow (.github/workflows/ci.yml) and one-command setup
          (scripts/setup.ps1). Every number on this site comes from a stored simulation run or experiment table; nothing is hard-coded.</div>
      </Card>
    </div>
  );
}
