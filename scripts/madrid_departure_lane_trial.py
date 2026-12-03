"""Evaluate one SUMO insertion setting at documented Madrid entry queues."""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sumolib  # noqa: E402

from scripts.madrid_entry_lane_validation import read, scores, write  # noqa: E402
from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", choices=("best-prob", "average-speed"), default="average-speed")
    args = parser.parse_args()
    audit = ROOT / "reports/madrid_core/completion_checks/movement_passages.json"
    frozen = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    original, signals = frozen / "vehicles.rou.xml", frozen / "actuated.add.xml"
    baseline_files = [frozen / name / "result.json" for name in ("retimed", "retimed_seed2", "retimed_seed3")]
    baselines = list(map(read, baseline_files))
    for path in (net, original, signals):
        key = path.relative_to(ROOT).as_posix()
        digest = sha256(path)
        if any(result["inputs"][key] != digest for result in baselines):
            raise ValueError(f"Frozen simulation input changed: {path}")

    network = sumolib.net.readNet(str(net))
    lane_trial = args.policy == "best-prob"
    entries = sorted(row["edge"] for row in read(audit)["entry_audit"]["missed_by_entry"]
                     if not lane_trial or network.getEdge(row["edge"]).getLaneNumber() > 1)
    attribute, before, after = ("departLane", "free", "best_prob") if lane_trial else ("departSpeed", "max", "avg")
    tree = ET.parse(original)
    changed = 0
    for vehicle in tree.getroot().iter("vehicle"):
        first_edge = vehicle.find("route").get("edges").split(maxsplit=1)[0]
        if first_edge in entries and vehicle.get(attribute) == before:
            vehicle.set(attribute, after)
            changed += 1
    if not changed:
        raise ValueError("No eligible departures at the audited entries")

    work = ROOT / "experiments/madrid" / f"evaluation_insertion_{args.policy}"
    work.mkdir(parents=True, exist_ok=True)
    routes = work / "candidate.rou.xml"
    tree.write(routes, encoding="utf-8", xml_declaration=True)
    input_files = (audit, net, original, signals, *baseline_files, routes, Path(__file__))
    protocol = {
        "change": f"Change {attribute} from {before} to {after} at audited entry queues. All other inputs are frozen.",
        "source": "https://sumo.dlr.de/docs/Simulation/VehicleInsertion.html",
        "entries": entries,
        "changed_departures": changed,
        "seeds": [r["seed"] for r in baselines],
        "existing_validation_roads": 33,
        "required_roads_under_geh5_per_seed": 29,
        "required_collisions_per_seed": 0,
        "fresh_spatial_validation": False,
        "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in input_files},
    }
    if (work / "protocol.json").exists() and read(work / "protocol.json") != protocol:
        raise ValueError("Refusing to overwrite a different registered lane trial")
    write(work / "protocol.json", protocol)

    def trial(baseline: dict) -> dict:
        seed = baseline["seed"]
        result = run(net, routes, signals, baseline["parameters"], work / f"seed{seed}", seed)
        return {"seed": seed, "frozen": scores(baseline), "trial": scores(result),
                "sumo_version": result["sumo_version"], "calibration": result["scores"]["calibration"]}

    with ThreadPoolExecutor(max_workers=3) as pool:
        comparisons = list(pool.map(trial, baselines))
    passes = all(row["trial"]["roads"] == 33 and row["trial"]["roads_under_geh5"] >= 29
                 and row["trial"]["collision_events"] == 0 for row in comparisons)
    output = ROOT / "reports/madrid_core/completion_checks" / f"evaluation_insertion_{args.policy}.json"
    write(output, {**protocol, "comparisons": comparisons, "passes_gate": passes})
    print(f"Saved {output}; passes the existing road-count and collision gate: {passes}", flush=True)


if __name__ == "__main__":
    main()
