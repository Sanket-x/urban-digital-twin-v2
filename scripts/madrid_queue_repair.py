"""Test insertion-lane and cooperative lane-changing fixes without altering demand or counters."""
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


def free_insertion_routes(source: Path, target: Path) -> int:
    """Change only departure-lane choice; preserve every trip, time and route."""
    tree = ET.parse(source)
    vehicles = list(tree.getroot().iter("vehicle"))
    for v in vehicles:
        v.set("departLane", "free")
    tree.write(target, encoding="utf-8", xml_declaration=True)
    return len(vehicles)


def main() -> int:
    out = ROOT / "experiments/madrid/queue_repair_2026-11-16"
    out.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    routes = m / "demand/vehicles_fit2p_seed1.rou.xml"
    free = out / "free_departures.rou.xml"
    n = free_insertion_routes(routes, free)
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    plan = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    base = {"tau": 1.0, "minGap": 2.21, "sigma": 0.431, "accel": 3.2, "lcStrategic": 1.39,
            "lcCooperative": 0.81, "lcAssertive": 1.0, "lcSpeedGain": 2,
            "jmTimegapMinor": 1.0, "impatience": 0}
    cases = {"free_only": base,
             "free_cooperative": {**base, "lcStrategic": 5, "lcCooperative": 1, "lcSpeedGain": 1},
             "free_cooperative_sigma0": {**base, "sigma": 0, "lcStrategic": 5, "lcCooperative": 1, "lcSpeedGain": 1}}
    protocol = {"cases": cases, "depart_lane": "free", "vehicles_preserved": n,
                "selection": "Zero collision events first; calibration-road GEH then queue waiting; never held-out counts",
                "demand_change": "No vehicles added, removed, retimed or rerouted; departure-lane choice only",
                "teleport_timeout": 300, "network_status": "Unverified merge-topology hypothesis, kept isolated",
                "app_model_replaced": False, "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p)
                                                        for p in (routes, free, net, plan, Path(__file__))}}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(run, net, free, plan, params, out / name) for name, params in cases.items()]
        for f in as_completed(futures):
            results.append(f.result())
            (out / "checkpoint.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    eligible = [r for r in results if r["collision_events"] == 0]
    best = min(eligible, key=lambda r: (-r["scores"]["calibration"]["geh_lt5_share"], r["peak_waiting_veh_h"])) if eligible else None
    report = {"protocol": protocol, "results": results, "selected": best["run"] if best else None,
              "spatial_target_passed": bool(best and best["scores"]["validation"]["geh_lt5_share"] >= 0.85),
              "app_model_replaced": False}
    folder = ROOT / "reports/madrid_core/queue_repair"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Queue experiment selected {report['selected']}; spatial target {report['spatial_target_passed']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
