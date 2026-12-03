"""Isolated short-merge topology sensitivity test, not a verified real-city topology update.

Only priority nodes with multiple incoming edges, one outgoing edge shorter than 15m with at least
three lanes, and a lane-count reduction become zipper merges. No traffic counts select nodes.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.madrid_audit import audit_metrics  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.simulation.sumo_env import find_sumo  # noqa: E402

CASES = [
    {"name": "merge_tau10", "step_length": 0.5, "tau": 1.0, "lcAssertive": 1.0,
     "impatience": 0, "jmTimegapMinor": 1.0},
]


def run_case(case: dict, out: Path, seed: int = 1) -> dict:
    if case["tau"] < case["step_length"]:
        raise ValueError("tau must not be smaller than the simulation time step")
    m1 = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    m2 = ROOT / "experiments/madrid/milestones/m2_2026-11-04"
    working = ROOT / "experiments/madrid/micro/search2/s1_07"
    net = out.parent / "candidate.net.xml"
    routes = m1 / "demand/vehicles_fit2p_seed1.rou.xml"
    plan = working / "plan.add.xml"
    targets = m1 / "targets/targets.csv"
    sets_file = m1 / "targets/sets.json"
    source_type = working / "vtype.add.xml"
    inputs = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
              (net, routes, plan, targets, sets_file, source_type, Path(__file__))}
    out.mkdir(parents=True, exist_ok=True)
    result_file = out / "result.json"
    if result_file.exists():
        saved = json.loads(result_file.read_text())
        if saved["case"] != case or saved["inputs"] != inputs or saved["seed"] != seed:
            raise ValueError(f"Refusing to overwrite a different experiment: {out}")
        return saved
    frozen = json.loads((m2 / "results/micro_search2_s1_07/result.json").read_text())
    expected = dict(p.split("=") for p in frozen["args"]["vtype"].split(","))
    tree = ET.parse(source_type)
    vehicle = tree.getroot().find("vType")
    if any(vehicle.get(k) != v for k, v in expected.items()):
        raise ValueError("Source vehicle parameters differ from the frozen baseline")
    vehicle.set("tau", str(case["tau"]))
    vehicle.set("lcAssertive", str(case["lcAssertive"]))
    vehicle.set("impatience", str(case["impatience"]))
    vehicle.set("jmTimegapMinor", str(case["jmTimegapMinor"]))
    vehicle.set("actionStepLength", str(case["step_length"]))
    vtype = out / "vtype.add.xml"
    tree.write(vtype, encoding="utf-8", xml_declaration=True)
    add = out / "edgedata.add.xml"
    add.write_text('<additional><edgeData id="test" period="900" file="sim_edgedata.xml" '
                   'excludeEmpty="true"/></additional>', encoding="utf-8")
    env = find_sumo()
    command = [str(env.binary("sumo")), "-n", str(net), "-r", str(routes), "-a",
               ",".join(str(p) for p in (vtype, add, plan)), "-b", "0", "-e", "8100",
               "--step-length", str(case["step_length"]), "--time-to-teleport", "300",
               "--ignore-junction-blocker", "-1", "--time-to-impatience", "-1", "--collision.action", "warn",
               "--seed", str(seed), "--no-step-log", "--statistic-output", "stats.xml"]
    (out / "command.json").write_text(json.dumps(command, indent=2), encoding="utf-8")
    start = time.monotonic()
    print(f"Starting compatibility test {out.name}", flush=True)
    with (out / "sumo.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=5400, check=True)
    simulated = {}
    for iv in ET.parse(out / "sim_edgedata.xml").getroot().iter("interval"):
        if 3600 <= float(iv.get("begin")) < 7200:
            for e in iv.iter("edge"):
                eid = e.get("id")
                simulated[eid] = simulated.get(eid, 0) + float(e.get("entered", 0)) + float(e.get("departed", 0))
    obs = pd.read_csv(targets)
    obs = obs[obs.k.between(4, 7)].groupby("edge")["count"].sum().rename("observed_vph")
    ev = obs.reset_index()
    ev["simulated_vph"] = ev.edge.map(simulated).fillna(0.0)
    sets = json.loads(sets_file.read_text())
    ev["set"] = np.where(ev.edge.isin(sets["calibration"]), "calibration",
                         np.where(ev.edge.isin(sets["validation"]), "validation", "other"))
    ev.to_csv(out / "geh_by_edge.csv", index=False)
    stats = ET.parse(out / "stats.xml").getroot()
    safety, veh, tele = stats.find("safety"), stats.find("vehicles"), stats.find("teleports")
    result = {"case": case, "seed": seed, "inputs": inputs, "sumo_version": env.version,
              "seconds": time.monotonic() - start, "teleports": int(tele.get("total")),
              "collision_events": int(safety.get("collisions")), "emergency_braking": int(safety.get("emergencyBraking")),
              "not_inserted": int(veh.get("waiting")), "loaded": int(veh.get("loaded")),
              "calibration": audit_metrics(ev[ev["set"] == "calibration"]),
              "validation": audit_metrics(ev[ev["set"] == "validation"])}
    result["physical_quality_passed"] = result["collision_events"] == 0
    result["spatial_gate_passed"] = result["validation"]["geh_lt5_share"] >= 0.85
    result_file.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Finished {out.name}: calibration {result['calibration']['geh_lt5_share']:.1%}; "
          f"collision events {result['collision_events']}", flush=True)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--out", type=Path, default=ROOT / "experiments/madrid/merge_2026-11-16")
    args = ap.parse_args()
    if args.workers < 1:
        ap.error("--workers must be positive")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    import sumolib

    source_net = ROOT / "experiments/madrid/milestones/m1_2026-11-03/network/network.net.xml"
    original = sumolib.net.readNet(str(source_net))
    patches = ET.Element("nodes")
    selected = []
    for node in original.getNodes():
        inc, edges = node.getIncoming(), node.getOutgoing()
        if node.getType() != "priority" or len(inc) < 2 or len(edges) != 1:
            continue
        edge = edges[0]
        if edge.getLength() >= 15 or edge.getLaneNumber() < 3:
            continue
        if sum(e.getLaneNumber() for e in inc) <= edge.getLaneNumber():
            continue
        x, y = node.getCoord()
        ET.SubElement(patches, "node", id=node.getID(), type="zipper", x=str(x), y=str(y))
        selected.append(node.getID())
    patch_path = out / "merge_nodes.nod.xml"
    ET.ElementTree(patches).write(patch_path, encoding="utf-8", xml_declaration=True)
    candidate_net = out / "candidate.net.xml"
    if not candidate_net.exists():
        with (out / "netconvert.log").open("w", encoding="utf-8") as log:
            subprocess.run([str(find_sumo().binary("netconvert")), "-s", str(source_net),
                            "--node-files", str(patch_path), "--offset.disable-normalization", "true",
                            "-o", str(candidate_net)], cwd=out, stdout=log, stderr=subprocess.STDOUT,
                           timeout=120, check=True)
    new = sumolib.net.readNet(str(candidate_net))
    if {e.getID() for e in new.getEdges()} != {e.getID() for e in original.getEdges()}:
        raise ValueError("Candidate changed external road IDs")
    if any(new.getNode(n).getType() != "zipper" for n in selected):
        raise ValueError("Candidate did not apply the declared merge rule")
    print(f"Geometry-only rule changed {len(selected)} short merge junctions", flush=True)
    protocol = {"cases": CASES, "selection": "Physical quality gate (zero collision events), then calibration-road GEH and MAE",
                "sources": ["https://sumo.dlr.de/docs/Simulation/Safety.html",
                            "https://sumo.dlr.de/docs/Simulation/Basic_Definition.html"],
                "note": "Collision events are simulator diagnostics, not a count of real accidents",
                "app_updates": "deferred by user", "changed_nodes": selected,
                "network_source_sha256": sha256(source_net),
                "network_candidate_sha256": sha256(candidate_net),
                "external_validity": "Hypothesis only: real junction priority rules need independent verification",
                "merge_reference": "https://sumo.dlr.de/docs/Networks/PlainXML.html"}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_case, c, out / c["name"]) for c in CASES]
        for f in as_completed(futures):
            results.append(f.result())
            (out / "checkpoint.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    eligible = [r for r in results if r["physical_quality_passed"]]
    best = min(eligible, key=lambda r: (-r["calibration"]["geh_lt5_share"], r["calibration"]["mae_vph"])) if eligible else None
    report = {"protocol": protocol, "results": results, "selected": best["case"]["name"] if best else None,
              "release_gate_passed": bool(best and best["spatial_gate_passed"]), "app_model_replaced": False,
              "next": "Repeat a physically acceptable candidate across seeds and unseen days before release"}
    destination = ROOT / "reports/madrid_core/validation/merge_search.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Compatibility tests complete: selected {report['selected']}; gate {report['release_gate_passed']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
