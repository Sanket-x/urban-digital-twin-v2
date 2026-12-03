"""Paired independent seeds for the calibration-selected queue repair, preserving identical trips."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def peak_waiting(path: Path) -> float:
    total = 0.0
    for interval in ET.parse(path).getroot().iter("interval"):
        if 3600 <= float(interval.get("begin")) < 7200:
            total += sum(float(e.get("waitingTime", 0)) for e in interval.iter("edge"))
    return total / 3600


def main() -> int:
    folder = ROOT / "reports/madrid_core/queue_repair"
    original_evidence = folder / "evidence.json"
    original = json.loads(original_evidence.read_text())
    chosen = next(r for r in original["results"] if r["run"] == original["selected"])
    if chosen["collision_events"]:
        raise ValueError("Selected queue repair has collision events")
    out = ROOT / "experiments/madrid/queue_repair_2026-11-16"
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    routes = out / "free_departures.rou.xml"
    plan = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    repaired = [chosen]
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run, net, routes, plan, chosen["parameters"],
                                   out / f"{chosen['run']}_seed{seed}", seed) for seed in (2, 3)]
        for f in as_completed(futures):
            repaired.append(f.result())
    comparisons = []
    for result in sorted(repaired, key=lambda r: r["seed"]):
        seed = result["seed"]
        base_folder = ROOT / "experiments/madrid/merge_2026-11-16" / ("merge_tau10" if seed == 1 else f"merge_tau10_seed{seed}")
        baseline = json.loads((base_folder / "result.json").read_text())
        comparisons.append({"seed": seed, "baseline_teleports": baseline["teleports"],
                            "repaired_teleports": result["teleports"], "baseline_not_inserted": baseline["not_inserted"],
                            "repaired_not_inserted": result["not_inserted"],
                            "baseline_waiting_veh_h": peak_waiting(base_folder / "sim_edgedata.xml"),
                            "repaired_waiting_veh_h": result["peak_waiting_veh_h"],
                            "collision_events": result["collision_events"],
                            "heldout_geh_share": result["scores"]["validation"]["geh_lt5_share"]})
    report = {"selection": "Candidate fixed on seed-1 calibration counts before seed-2/3 checks",
              "results": repaired, "paired_comparisons": comparisons, "app_model_replaced": False,
              "all_zero_collisions": all(r["collision_events"] == 0 for r in repaired),
              "spatial_target_passed": all(r["scores"]["validation"]["geh_lt5_share"] >= 0.85 for r in repaired),
              "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in (original_evidence, Path(__file__))}}
    (folder / "seed_checks.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(comparisons, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
