import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { AlertTriangle, BrainCircuit, CheckCircle2, Lightbulb, Printer, Play, ShieldCheck, Users } from "lucide-react";
import { api, apiUrl } from "../lib/api";
import { Card, ErrorBox, Spinner } from "../components/ui";
import { fmtNum, pct } from "../lib/util";
import { useCity } from "../lib/hooks";

export default function Report() {
  const { runId } = useParams();
  const { cities } = useCity();
  const cityLabel = cities.find((c) => runId?.startsWith(`${c.id}-`))?.label ?? "Greater Noida";
  const [params] = useSearchParams();
  const baseline = params.get("baseline") ?? undefined;
  const rep = useQuery({ queryKey: ["report", runId, baseline], queryFn: () => api.report(runId!, baseline), enabled: !!runId });

  if (rep.isLoading) return <div className="grid h-full place-items-center"><Spinner label="writing the report from the simulation outputs…" /></div>;
  if (rep.error) return <div className="p-6"><ErrorBox error={rep.error} /></div>;
  const r = rep.data!;
  const mapUrl = apiUrl(`/api/report/${r.run_id}/map.png${r.baseline_run ? `?baseline=${r.baseline_run}` : ""}`);

  return (
    <div className="report mx-auto max-w-4xl space-y-5 p-6 print:max-w-none print:p-0">
      <div className="flex flex-wrap items-start justify-between gap-3 print:hidden">
        <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.2em] text-neon-violet">
          <BrainCircuit size={14} /> AI incident report
        </div>
        <div className="flex gap-2">
          <Link to={`/live?run=${r.run_id}`} className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-2 text-xs font-semibold text-white">
            <Play size={13} /> Replay
          </Link>
          <button onClick={() => window.print()} className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3 py-2 text-xs font-semibold text-ink-950">
            <Printer size={13} /> Print / save PDF
          </button>
        </div>
      </div>

      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
        <Card className="space-y-1 p-5 print:border-0 print:bg-white print:p-0">
          <div className="text-[11px] uppercase tracking-[0.2em] text-slate-500 print:text-slate-600">Urban Digital Twin · {cityLabel} · generated {r.generated}</div>
          <h1 className="text-2xl font-bold text-white print:text-black">{r.title}</h1>
          <ul className="mt-2 space-y-0.5 text-sm text-slate-300 print:text-slate-800">
            {r.scenario_text.map((s) => <li key={s}>• {s}</li>)}
          </ul>
          <div className="pt-1 text-[11px] text-slate-500">
            Run <span className="font-mono">{r.run_id}</span>
            {r.baseline_run ? <> · compared with reference <span className="font-mono">{r.baseline_run}</span></> : " · no matching reference run stored"}
          </div>
        </Card>
      </motion.div>

      <div className="grid gap-4 md:grid-cols-[1.1fr_1fr] print:grid-cols-[1.1fr_1fr]">
        <Card className="overflow-hidden bg-white p-2 print:border-0">
          <img src={mapUrl} alt="Map of disrupted roads and queue growth" className="w-full" />
        </Card>
        <div className="space-y-3">
          <Card className="space-y-2 p-4 print:border print:bg-white">
            <div className="flex items-center gap-2 text-sm font-semibold text-white print:text-black"><Lightbulb size={16} className="text-amber-300" /> Key findings</div>
            <ul className="space-y-1.5 text-sm text-slate-300 print:text-slate-800">
              {r.findings.length ? r.findings.map((f) => <li key={f}>• {f}</li>) : <li>No reference run available for a comparison.</li>}
            </ul>
          </Card>
          {r.affected_vehicles > 0 && (
            <Card className="flex items-center gap-3 p-4 print:border print:bg-white">
              <Users size={22} className="text-cyan-300" />
              <div className="text-sm text-slate-300 print:text-slate-800">
                <b className="text-white print:text-black">{fmtNum(r.affected_vehicles, 0)}</b> vehicles · about{" "}
                <b className="text-white print:text-black">{fmtNum(r.affected_people, 0)}</b> people planned to use the disrupted roads.
              </div>
            </Card>
          )}
        </div>
      </div>

      <Card className="overflow-hidden p-0 print:border print:bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-white/5 text-[11px] uppercase tracking-wider text-slate-400 print:bg-slate-100 print:text-slate-600">
            <tr><th className="px-4 py-2">Metric</th><th className="px-4 py-2">This scenario</th><th className="px-4 py-2">Reference</th><th className="px-4 py-2">Change</th></tr>
          </thead>
          <tbody>
            {r.metrics.map((m) => (
              <tr key={m.key} className="border-t border-white/5 text-slate-300 print:border-slate-200 print:text-slate-800">
                <td className="px-4 py-1.5">{m.label} <span className="text-[10px] text-slate-500">{m.unit}</span></td>
                <td className="px-4 py-1.5 font-mono">{fmtNum(m.scenario)}</td>
                <td className="px-4 py-1.5 font-mono">{fmtNum(m.baseline)}</td>
                <td className={`px-4 py-1.5 font-mono ${m.pct == null ? "" : m.pct > 0 ? "text-rose-400" : "text-emerald-400"}`}>{pct(m.pct)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="grid gap-4 md:grid-cols-2 print:grid-cols-2">
        <Card className="space-y-2 p-4 print:border print:bg-white">
          <div className="flex items-center gap-2 text-sm font-semibold text-white print:text-black"><CheckCircle2 size={16} className="text-emerald-400" /> Recommendations</div>
          <ul className="space-y-1.5 text-sm text-slate-300 print:text-slate-800">
            {r.recommendations.length ? r.recommendations.map((x) => <li key={x}>• {x}</li>) : <li>• No intervention was part of this scenario.</li>}
          </ul>
        </Card>
        <Card className="space-y-2 p-4 print:border print:bg-white">
          <div className="flex items-center gap-2 text-sm font-semibold text-white print:text-black"><AlertTriangle size={16} className="text-rose-400" /> Warnings</div>
          <ul className="space-y-1.5 text-sm text-slate-300 print:text-slate-800">
            {r.warnings.length ? r.warnings.map((x) => <li key={x}>• {x}</li>) : <li>• None.</li>}
          </ul>
        </Card>
      </div>

      {r.hotspots.length > 0 && (
        <Card className="p-4 print:border print:bg-white">
          <div className="mb-2 text-sm font-semibold text-white print:text-black">Where queues grew most</div>
          <div className="flex flex-wrap gap-2">
            {r.hotspots.map((h) => (
              <span key={h.edge} className="rounded-lg bg-rose-400/10 px-2 py-1 text-xs text-rose-100 print:bg-rose-50 print:text-rose-800">
                {h.name} · +{fmtNum(h.extra_queue_veh)} veh
              </span>
            ))}
          </div>
        </Card>
      )}

      <Card className="space-y-1 p-4 text-[11px] text-slate-500 print:border print:bg-white">
        <div className="flex items-center gap-1.5 font-semibold text-slate-300 print:text-slate-700"><ShieldCheck size={13} /> How this report was made</div>
        <div>{r.confidence}</div>
        {r.assumptions.map((a) => <div key={a}>• {a}</div>)}
      </Card>
    </div>
  );
}
