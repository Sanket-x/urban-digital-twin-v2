import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Download, Image, Play, Search, Table2 } from "lucide-react";
import { api, networkId } from "../lib/api";
import { Badge, Card, SectionTitle, Spinner } from "../components/ui";
import { fmtNum } from "../lib/util";

function toCsv(columns: string[], rows: Record<string, unknown>[]) {
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [columns.join(","), ...rows.map((r) => columns.map((c) => esc(r[c])).join(","))].join("\n");
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

const FIGURES = [
  "network_overview.png",
  "E0_demand_sweep.png",
  "E1_ml_mae.png",
  "E1_pred_vs_actual.png",
  "E1_feature_importance.png",
  "E2_signal_plans.png",
  "E2_signal_per_seed_peak.png",
  "E2_cem_convergence_peak.png",
  "E2b_signal_plans.png",
  "E2b_signal_per_seed_peak.png",
  "E3_incident_response.png",
  "E3_tuning_grid.png",
];

export default function Experiments() {
  const [q, setQ] = useState("");
  const nid = networkId();     // runs and tables of the selected city
  const runs = useQuery({ queryKey: ["runs", "hist", q, nid], queryFn: () => api.runs({ q, limit: 500, network_id: nid }) });
  const tables = useQuery({ queryKey: ["tables", nid], queryFn: () => api.tables(nid) });
  const [tname, setTname] = useState<string | null>(null);
  const tbl = useQuery({ queryKey: ["tbl", tname, nid], queryFn: () => api.table(tname!, nid), enabled: !!tname });
  const cols = ["name", "vehicles_per_hour", "seed", "response", "signal_plan", "total_delay_veh_h", "mean_travel_time_s", "trips_completed", "teleports", "runtime_s"];
  const rows = runs.data?.runs ?? [];
  const shownTable = useMemo(() => tbl.data, [tbl.data]);

  return (
    <div className="space-y-6 p-4 md:p-8">
      <SectionTitle kicker="Experiments & reports" title="Every run, every table, every figure" sub="All results come from stored simulation runs (SQLite registry + Parquet outputs). Export anything to CSV." />

      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm font-semibold text-white">Run history <span className="text-slate-500">({rows.length} shown)</span></div>
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search size={14} className="absolute left-3 top-2.5 text-slate-500" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="filter by name" className="rounded-lg border border-white/10 bg-ink-950/70 py-2 pl-8 pr-3 text-xs" />
            </div>
            <button onClick={() => download("runs.csv", toCsv(["run_id", ...cols], rows as never))} className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-xs font-semibold text-white">
              <Download size={13} /> CSV
            </button>
          </div>
        </div>
        <div className="max-h-[420px] overflow-auto">
          {runs.isLoading ? (
            <Spinner label="loading runs" />
          ) : (
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-ink-850">
                <tr className="text-left uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3" />
                  {cols.map((c) => (
                    <th key={c} className="whitespace-nowrap py-2 pr-3">{c.replace(/_/g, " ")}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.run_id} className="border-t border-white/5 hover:bg-white/[0.03]">
                    <td className="py-1.5 pr-2">
                      <Link to={`/live?run=${r.run_id}`} title="open in Live Twin" className="text-neon-cyan">
                        <Play size={13} />
                      </Link>
                    </td>
                    {cols.map((c) => (
                      <td key={c} className="whitespace-nowrap py-1.5 pr-3 text-slate-300">
                        {typeof r[c] === "number" ? fmtNum(r[c] as number) : String(r[c] ?? "–")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <Card className="p-3">
          <div className="mb-2 flex items-center gap-2 px-1 text-sm font-semibold text-white">
            <Table2 size={15} /> Result tables
          </div>
          <div className="space-y-1">
            {tables.data?.tables.map((t) => (
              <button key={t} onClick={() => setTname(t)} className={`w-full truncate rounded-lg px-2 py-1.5 text-left text-xs ${tname === t ? "bg-cyan-400/10 text-cyan-200" : "text-slate-400 hover:bg-white/5"}`}>
                {t}
              </button>
            ))}
          </div>
        </Card>
        <Card className="min-w-0 p-4">
          {shownTable ? (
            <>
              <div className="mb-3 flex items-center justify-between">
                <Badge tone="cyan">{shownTable.name}</Badge>
                <button onClick={() => download(shownTable.name, toCsv(shownTable.columns, shownTable.rows))} className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-semibold text-white">
                  <Download size={13} /> download
                </button>
              </div>
              <div className="max-h-[420px] overflow-auto">
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-ink-850">
                    <tr className="text-left text-slate-500">
                      {shownTable.columns.map((c) => (
                        <th key={c} className="whitespace-nowrap py-2 pr-3">{c}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {shownTable.rows.slice(0, 400).map((r, i) => (
                      <tr key={i} className="border-t border-white/5">
                        {shownTable.columns.map((c) => (
                          <td key={c} className="whitespace-nowrap py-1 pr-3 font-mono text-slate-300">
                            {typeof r[c] === "number" ? fmtNum(r[c] as number, 3) : String(r[c] ?? "–")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="grid h-40 place-items-center text-sm text-slate-500">Select a table</div>
          )}
        </Card>
      </div>

      <div>
        <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
          <Image size={15} /> Report figures of the Greater Noida experiments (generated by <code className="text-neon-cyan">python cli.py report</code>)
        </div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {FIGURES.map((f) => (
            <Card key={f} className="overflow-hidden">
              <img src={`/api/figures/${f}`} alt={f} className="w-full bg-white" loading="lazy" onError={(e) => ((e.currentTarget.parentElement as HTMLElement).style.display = "none")} />
              <div className="px-3 py-2 text-[11px] text-slate-400">{f}</div>
            </Card>
          ))}
        </div>
      </div>
    </div>
  );
}
