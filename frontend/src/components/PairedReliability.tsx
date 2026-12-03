import type { PairedReliability } from "../lib/api";
import { fmtNum } from "../lib/util";

export default function ReliabilityLine({ evidence, workZone = false }: {
  evidence: PairedReliability;
  workZone?: boolean;
}) {
  const delay = evidence.worst_delay_change_veh_h;
  return (
    <div className="text-xs leading-relaxed text-slate-400">
      {workZone ? "No added delay or unserved trips" : "Less delay without more unserved trips"} on{" "}
      <span className="font-semibold text-slate-200">{evidence.wins}/{evidence.pairs}</span> paired simulation seeds.
      {" "}Worst delay change {delay > 0 ? "+" : ""}{fmtNum(delay, 1)} veh·h{workZone ? "/day" : ""}.
      {evidence.largest_unserved_increase > 0 && (
        <> Up to {fmtNum(evidence.largest_unserved_increase, 0)} more unserved trips{workZone ? "/day" : ""}.</>
      )}
    </div>
  );
}
