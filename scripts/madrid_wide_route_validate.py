"""Microscopic validation of the wide-sensor, calibration-selected route estimator."""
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
    fit_folder = ROOT / "reports/madrid_core/wide_route_fit"
    out = ROOT / "experiments/madrid/wide_route_validation_2026-11-16"
    out.mkdir(parents=True, exist_ok=True)
    fitted, evidence_path = fit_folder / "fitted_routes.rou.xml", fit_folder / "evidence.json"
    evidence = json.loads(evidence_path.read_text())
    if not evidence["fit"]["success"] or not evidence["selected"]["all_folds_converged"]:
        raise ValueError("All route fits need convergence certificates before simulation")
    target_path, sets_path = m / "targets/targets.csv", m / "targets/sets.json"
    target, sets = pd.read_csv(target_path), json.loads(sets_path.read_text())
    profile = target[target.edge.isin(sets["calibration"])].groupby("k")["count"].sum()
    rng, vehicles = np.random.default_rng(1), []
    warmup = m / "demand/fitted_0700_0800.rou.xml"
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
        v = ET.SubElement(root, "vehicle", id=f"wv{i}", depart=f"{depart:.2f}", departLane="free", departSpeed="max")
        ET.SubElement(v, "route", edges=edges)
    routes = out / "vehicles.rou.xml"
    ET.ElementTree(root).write(routes, encoding="utf-8", xml_declaration=True)
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    original = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    webster = out / "webster.add.xml"
    env = find_sumo()
    with (out / "signal_build.log").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, str(env.tool("tlsCycleAdaptation.py")), "-n", str(net), "-r", str(routes),
                        "-o", str(webster), "-y", "3", "-g", "7", "--min-cycle", "60", "--max-cycle", "120",
                        "-b", "1800", "-p", "wide_cv"], cwd=out, stdout=log, stderr=subprocess.STDOUT,
                       timeout=180, check=True)
    plans = {}
    for tl in ET.parse(webster).getroot().iter("tlLogic"):
        phases = list(tl.iter("phase"))
        plans[tl.get("id")] = {"offset": 0, "durations": [float(p.get("duration")) for p in phases],
                               "states": [p.get("state") for p in phases]}
    retimed = out / "actuated.add.xml"
    write_plan(plans, retimed, "wide_cv_actuated", tls_type="actuated", min_green=5, max_factor=2.83)
    params = {"tau": 1., "minGap": 2.21, "sigma": 0, "accel": 3.2, "lcStrategic": 5,
              "lcCooperative": 1, "lcAssertive": 1., "lcSpeedGain": 1, "jmTimegapMinor": 1., "impatience": 0}
    inputs = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in (
        Path(__file__), fitted, evidence_path, target_path, sets_path, warmup, routes, net, original, retimed)}
    protocol = {"inputs": inputs, "selection": "Zero collision events, then calibration GEH share, then calibration MAE",
                "heldout_counts_used_for_selection": False, "vehicles": len(vehicles), "step_seconds": .5,
                "warmup_minutes": 60, "teleport_timeout_seconds": 300, "seed_checks": [2, 3],
                "topology_status": "Eight zipper merges are a geometry hypothesis requiring field-rule verification",
                "app_model_replaced": False}
    pfile = out / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != inputs:
        raise ValueError("Registered simulation inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    candidates, checks = [], []
    plan_map = {"original": original, "retimed": retimed}
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run, net, routes, plan, params, out / name) for name, plan in plan_map.items()]
        candidates = [f.result() for f in as_completed(futures)]
        eligible = [r for r in candidates if r["collision_events"] == 0]
        selected = min(eligible, key=lambda r: (-r["scores"]["calibration"]["geh_lt5_share"],
                                               r["scores"]["calibration"]["mae_vph"])) if eligible else None
        (out / "selection.json").write_text(json.dumps({"candidates": candidates, "selected": selected}, indent=2),
                                             encoding="utf-8")
        if selected:
            futures = [executor.submit(run, net, routes, plan_map[selected["run"]], params,
                                       out / f"{selected['run']}_seed{seed}", seed) for seed in (2, 3)]
            checks = [f.result() for f in as_completed(futures)]
    report = {"protocol": protocol, "candidates": candidates, "selected": selected["run"] if selected else None,
              "seed_checks": checks, "spatial_target_passed": bool(selected and all(
                  r["scores"]["validation"]["geh_lt5_share"] >= .85 and r["collision_events"] == 0
                  for r in [selected, *checks])), "app_model_replaced": False}
    folder = ROOT / "reports/madrid_core/wide_route_validation"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": report["selected"], "spatial_target_passed": report["spatial_target_passed"],
                      "heldout_seed_results": [r["scores"]["validation"] for r in ([selected, *checks] if selected else [])]},
                     indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
