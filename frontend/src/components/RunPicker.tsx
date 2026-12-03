import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Clapperboard, Search } from "lucide-react";
import { api, type RunRow } from "../lib/api";
import { Segmented, Spinner } from "./ui";

export function runChips(r: RunRow): string[] {
  const tags: string[] = [];
  if (r.clock_start !== null && r.clock_start !== undefined) {
    const h = Math.floor(r.clock_start);
    tags.push(`from ${String(h).padStart(2, "0")}:${String(Math.round((r.clock_start - h) * 60)).padStart(2, "0")}`);
  }
  tags.push(`${r.vehicles_per_hour} veh/h`);
  if (r.vehicle_mix && r.vehicle_mix !== "car_only") tags.push("mixed traffic");
  if (r.weather && r.weather !== "clear") tags.push(r.weather.replace("_", " "));
  if (r.kinds) tags.push(...r.kinds.split(",").filter(Boolean).map((k) => k.replace("_", " ")));
  if (r.incident_edges && r.response) tags.push(`response · ${r.response}`);
  if (r.signal_plan && r.signal_plan !== "default") tags.push(`signals · ${r.signal_plan.split("_g")[0]}`);
  tags.push(`seed ${r.seed}`);
  return tags;
}

const GROUPS = [
  { id: "all", label: "All" },
  { id: "showcase", label: "Showcase" },
  { id: "day", label: "24 h / clock" },
  { id: "v2", label: "New features" },
  { id: "web", label: "Mine" },
];

export default function RunPicker({
  value,
  onPick,
  height = "h-52",
  defaultAnimated = true,
}: {
  value: string | null;
  onPick: (r: RunRow) => void;
  height?: string;
  defaultAnimated?: boolean;
}) {
  const [q, setQ] = useState("");
  const [onlyAnim, setOnlyAnim] = useState(defaultAnimated);
  const [group, setGroup] = useState("all");
  const runs = useQuery({
    queryKey: ["runs", q, onlyAnim],
    queryFn: () => api.runs({ q, only_animated: onlyAnim, limit: onlyAnim ? 300 : 1500 }),
  });
  const list = useMemo(() => {
    const rs = runs.data?.runs ?? [];
    const f = rs.filter((r) => {
      if (group === "showcase") return r.group === "showcase";
      if (group === "day") return r.clock_start !== null && r.clock_start !== undefined;
      if (group === "v2")
        return (
          (r.vehicle_mix && r.vehicle_mix !== "car_only") ||
          (r.weather && r.weather !== "clear") ||
          !!r.kinds?.match(/lane|slowdown|signal|ambulance|event|policy/) ||
          r.signal_plan?.startsWith("max_pressure")
        );
      if (group === "web") return r.group === "web" || r.source === "dashboard";
      return true;
    });
    // showcase and 24-hour runs first
    return f.sort((a, b) => Number(b.group === "showcase") - Number(a.group === "showcase"));
  }, [runs.data, group]);
  return (
    <div className="flex shrink-0 flex-col gap-2">
      <div className="relative">
        <Search size={14} className="absolute left-3 top-2.5 text-slate-500" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search runs (e.g. severe, peak, ambulance)"
          className="w-full rounded-lg border border-white/10 bg-ink-950/70 py-2 pl-8 pr-3 text-xs text-slate-200 outline-none focus:border-cyan-400/50"
        />
      </div>
      <div className="flex flex-wrap gap-1">
        {GROUPS.map((g) => (
          <button
            key={g.id}
            onClick={() => setGroup(g.id)}
            className={clsx(
              "rounded-full border px-2 py-0.5 text-[10px] font-semibold",
              group === g.id ? "border-cyan-400/50 bg-cyan-400/15 text-cyan-200" : "border-white/10 text-slate-400 hover:text-white",
            )}
          >
            {g.label}
          </button>
        ))}
      </div>
      <Segmented
        options={[
          { value: "anim", label: "Animated" },
          { value: "all", label: "All runs" },
        ]}
        value={onlyAnim ? "anim" : "all"}
        onChange={(v) => setOnlyAnim(v === "anim")}
      />
      <div className={clsx(height, "shrink-0 space-y-1 overflow-y-auto pr-1")}>
        {runs.isLoading && <Spinner label="loading runs" />}
        {list.slice(0, 250).map((r) => (
          <button
            key={r.run_id}
            onClick={() => onPick(r)}
            className={clsx(
              "w-full rounded-lg border px-2.5 py-2 text-left transition-colors",
              value === r.run_id ? "border-cyan-400/40 bg-cyan-400/10" : "border-transparent hover:bg-white/5",
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-xs font-medium text-slate-200">{r.name}</span>
              {r.animated && <Clapperboard size={12} className="shrink-0 text-neon-cyan" />}
            </div>
            <div className="mt-1 flex flex-wrap gap-1">
              {runChips(r).map((t) => (
                <span key={t} className="rounded bg-white/5 px-1.5 py-0.5 text-[10px] text-slate-400">
                  {t}
                </span>
              ))}
            </div>
          </button>
        ))}
        {runs.data && list.length === 0 && (
          <div className="p-2 text-xs text-slate-500">No runs match. Use the Scenario Lab to create one.</div>
        )}
      </div>
    </div>
  );
}
