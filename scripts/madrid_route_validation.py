"""Simulate the calibration-selected, dual-solved route fit with the collision-free micro settings.

The 33 held-out 2026 counts do not fit routes, create time profiles, choose signal plans or rank cases.
"""
from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.optimization.signals import write_plan  # noqa: E402
from src.simulation.sumo_env import find_sumo  # noqa: E402


def main() -> int:
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    out = ROOT / "experiments/madrid/route_validation_2026-11-16"
    out.mkdir(parents=True, exist_ok=True)
    fitted = ROOT / "reports/madrid_core/temporary_count_dual/fitted_routes.rou.xml"
    fit_evidence = ROOT / "reports/madrid_core/temporary_count_dual/evidence.json"
    fit_report = json.loads(fit_evidence.read_text())
    if not fit_report["fit"]["success"] or fit_report["selected"]["optimizer_failures"]:
        raise ValueError("Route fits must have valid convergence certificates before simulation")
    targets = pd.read_csv(m / "targets/targets.csv")
    sets = json.loads((m / "targets/sets.json").read_text())
    profile = targets[targets.edge.isin(sets["calibration"])].groupby("k")["count"].sum()
    rng = np.random.default_rng(1)
    vehicles = []
    for path, ks in [(m / "demand/fitted_0700_0800.rou.xml", [0, 1, 2, 3]), (fitted, [4, 5, 6, 7])]:
        shares = profile.reindex(ks) / profile.reindex(ks).sum()
        for route in ET.parse(path).getroot().iter("route"):
            amount = float(route.get("probability"))
            for k, share in shares.items():
                for _ in range(rng.poisson(amount * share)):
                    vehicles.append((k * 900 + rng.uniform(0, 900), route.get("edges")))
    vehicles.sort()
    route_tree = ET.Element("routes")
    for i, (depart, edges) in enumerate(vehicles):
        v = ET.SubElement(route_tree, "vehicle", id=f"rv{i}", depart=f"{depart:.2f}", departLane="free", departSpeed="max")
        ET.SubElement(v, "route", edges=edges)
    route_path = out / "vehicles.rou.xml"
    ET.ElementTree(route_tree).write(route_path, encoding="utf-8", xml_declaration=True)
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    old_plan = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    webster = out / "webster.add.xml"
    env = find_sumo()
    with (out / "signal_build.log").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, str(env.tool("tlsCycleAdaptation.py")), "-n", str(net), "-r", str(route_path),
                        "-o", str(webster), "-y", "3", "-g", "7", "--min-cycle", "60", "--max-cycle", "120",
                        "-b", "1800", "-p", "route_cv"], cwd=out, stdout=log, stderr=subprocess.STDOUT,
                       timeout=180, check=True)
    plans = {}
    for tl in ET.parse(webster).getroot().iter("tlLogic"):
        phases = list(tl.iter("phase"))
        plans[tl.get("id")] = {"offset": 0, "durations": [float(p.get("duration")) for p in phases],
                               "states": [p.get("state") for p in phases]}
    new_plan = out / "actuated.add.xml"
    write_plan(plans, new_plan, "route_cv_actuated", tls_type="actuated", min_green=5, max_factor=2.83)
    params = {"tau": 1.0, "minGap": 2.21, "sigma": 0, "accel": 3.2, "lcStrategic": 5,
              "lcCooperative": 1, "lcAssertive": 1.0, "lcSpeedGain": 1, "jmTimegapMinor": 1.0, "impatience": 0}
    protocol = {"selection": "Zero collision events, then calibration-road GEH; no held-out-road selection",
                "vehicles": len(vehicles), "plans": ["original", "retimed"],
                "warmup": "60 minutes", "teleport_timeout": 300, "seed_checks": [2, 3],
                "app_model_replaced": False,
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (fitted, fit_evidence, route_path, net, old_plan, new_plan, Path(__file__))}}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    results = []
    plan_map = {"original": old_plan, "retimed": new_plan}
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run, net, route_path, plan, params, out / name) for name, plan in plan_map.items()]
        for f in as_completed(futures):
            results.append(f.result())
        eligible = [r for r in results if r["collision_events"] == 0]
        selected = min(eligible, key=lambda r: (-r["scores"]["calibration"]["geh_lt5_share"],
                                               r["scores"]["calibration"]["mae_vph"])) if eligible else None
        checks = []
        if selected:
            futures = [executor.submit(run, net, route_path, plan_map[selected["run"]], params,
                                       out / f"{selected['run']}_seed{seed}", seed) for seed in (2, 3)]
            checks = [f.result() for f in as_completed(futures)]
    report = {"protocol": protocol, "candidates": results, "selected": selected["run"] if selected else None,
              "seed_checks": checks, "app_model_replaced": False,
              "spatial_target_passed": bool(selected and all(r["scores"]["validation"]["geh_lt5_share"] >= 0.85 and
                                                            r["collision_events"] == 0 for r in [selected, *checks]))}
    folder = ROOT / "reports/madrid_core/route_validation"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Re-fitted route validation complete. Spatial target passed: {report['spatial_target_passed']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
