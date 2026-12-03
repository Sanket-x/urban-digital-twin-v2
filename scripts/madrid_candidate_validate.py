"""Validate an isolated, converged count-fit candidate with fixed conservative micro settings."""
from __future__ import annotations

import argparse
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

from scripts.madrid_followup_report import checked  # noqa: E402
from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.optimization.signals import write_plan  # noqa: E402
from src.simulation.sumo_env import find_sumo  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fit-folder", type=Path, default=ROOT / "reports/madrid_core/route_quality_fit")
    parser.add_argument("--name", default="route_quality")
    args = parser.parse_args()
    if not args.name.replace("_", "").isalnum():
        raise ValueError("Use an experiment name containing letters, numbers and underscores")
    fit_folder = args.fit_folder.resolve()
    evidence_path, fitted = fit_folder / "evidence.json", fit_folder / "fitted_routes.rou.xml"
    fit = checked(evidence_path)
    if not fit["fit"]["success"] or not fit["selected"]["all_folds_converged"]:
        raise ValueError("Selected fit needs final and cross-validation convergence certificates")
    out = ROOT / f"experiments/madrid/candidate_validation_2026-11-16/{args.name}"
    folder = ROOT / f"reports/madrid_core/candidate_validation/{args.name}"
    out.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    target_path, sets_path = m / "targets/targets.csv", m / "targets/sets.json"
    target, sets = pd.read_csv(target_path), json.loads(sets_path.read_text())
    profile = target[target.edge.isin(sets["calibration"])].groupby("k")["count"].sum()
    warmup = m / "demand/fitted_0700_0800.rou.xml"
    rng, vehicles = np.random.default_rng(1), []
    for path, ks in ((warmup, [0, 1, 2, 3]), (fitted, [4, 5, 6, 7])):
        shares = profile.reindex(ks) / profile.reindex(ks).sum()
        for route in ET.parse(path).getroot().iter("route"):
            amount = float(route.get("probability"))
            for k, share in shares.items():
                for _ in range(rng.poisson(amount * share)):
                    vehicles.append((k * 900 + rng.uniform(0, 900), route.get("edges")))
    vehicles.sort()
    root = ET.Element("routes")
    for i, (depart, edges) in enumerate(vehicles):
        v = ET.SubElement(root, "vehicle", id=f"cv{i}", depart=f"{depart:.2f}", departLane="free", departSpeed="max")
        ET.SubElement(v, "route", edges=edges)
    routes = out / "vehicles.rou.xml"
    ET.ElementTree(root).write(routes, encoding="utf-8", xml_declaration=True)
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    original = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    webster, retimed = out / "webster.add.xml", out / "actuated.add.xml"
    env = find_sumo()
    with (out / "signal_build.log").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, str(env.tool("tlsCycleAdaptation.py")), "-n", str(net), "-r", str(routes),
                        "-o", str(webster), "-y", "3", "-g", "7", "--min-cycle", "60", "--max-cycle", "120",
                        "-b", "1800", "-p", "candidate_cv"], stdout=log, stderr=subprocess.STDOUT,
                       cwd=out, check=True, timeout=180)
    plans = {}
    for tl in ET.parse(webster).getroot().iter("tlLogic"):
        phases = list(tl.iter("phase"))
        plans[tl.get("id")] = {"offset": 0, "durations": [float(p.get("duration")) for p in phases],
                               "states": [p.get("state") for p in phases]}
    write_plan(plans, retimed, "candidate_cv_actuated", tls_type="actuated", min_green=5, max_factor=2.83)
    params = {"tau": 1.2, "minGap": 2.21, "sigma": .3, "accel": 3.2, "lcStrategic": 5,
              "lcCooperative": 1, "lcAssertive": 1., "lcSpeedGain": 1, "jmTimegapMinor": 1., "impatience": 0}
    inputs = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in (
        Path(__file__), evidence_path, fitted, target_path, sets_path, warmup, routes, net, original, retimed)}
    protocol = {"inputs": inputs, "candidate": args.name, "vehicles": len(vehicles),
                "selection": "Zero collision events, then calibration-road GEH share and MAE",
                "heldout_counts_fit_or_select": False, "params": params,
                "step_seconds": .5, "warmup_minutes": 60, "teleport_timeout_seconds": 300,
                "merge_priority_status": "Geometry hypothesis remains unverified; source-backed signal alternatives tested separately",
                "seed_checks": [2, 3], "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != inputs:
        raise ValueError("Registered candidate simulation inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    plan_map = {"original": original, "retimed": retimed}
    results, checks = [], []
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run, net, routes, plan, params, out / name) for name, plan in plan_map.items()]
        results = [f.result() for f in as_completed(futures)]
        eligible = [r for r in results if r["collision_events"] == 0]
        selected = min(eligible, key=lambda r: (-r["scores"]["calibration"]["geh_lt5_share"],
                                               r["scores"]["calibration"]["mae_vph"])) if eligible else None
        (folder / "selection.json").write_text(json.dumps({"selected": selected, "candidates": results}, indent=2), encoding="utf-8")
        if selected:
            futures = [executor.submit(run, net, routes, plan_map[selected["run"]], params,
                                       out / f"{selected['run']}_seed{seed}", seed) for seed in (2, 3)]
            checks = [f.result() for f in as_completed(futures)]
    records = [selected, *checks] if selected else []
    report = {"protocol": protocol, "candidates": results, "selected": selected["run"] if selected else None,
              "seed_checks": checks, "all_seeds_collision_free": bool(records and all(r["collision_events"] == 0 for r in records)),
              "spatial_target_passed": bool(records and all(r["scores"]["validation"]["geh_lt5_share"] >= .85 and
                                                           r["collision_events"] == 0 for r in records)),
              "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": report["selected"], "gate": report["spatial_target_passed"],
                      "heldout": [r["scores"]["validation"]["geh_lt5_share"] for r in records]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
