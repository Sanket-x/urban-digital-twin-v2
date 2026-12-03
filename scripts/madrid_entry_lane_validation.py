"""Compare route-compatible departure lanes at Madrid's queued entries."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def scores(result: dict) -> dict:
    validation = result["scores"]["validation"]
    return {
        "roads_under_geh5": round(validation["roads"] * validation["geh_lt5_share"]),
        "roads": validation["roads"],
        "validation_mae_vph": validation["mae_vph"],
        "not_inserted": result["not_inserted"],
        "teleports": result["teleports"],
        "collision_events": result["collision_events"],
    }


def main() -> None:
    report = ROOT / "reports/madrid_core/completion_checks"
    audit_file = report / "movement_passages.json"
    entries = sorted(row["edge"] for row in read(audit_file)["entry_audit"]["missed_by_entry"])
    experiment = ROOT / "experiments/madrid/completion_entry_lanes"
    experiment.mkdir(parents=True, exist_ok=True)
    frozen = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    baselines = {seed: read(frozen / name / "result.json")
                 for seed, name in enumerate(("retimed", "retimed_seed2", "retimed_seed3"), start=1)}
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    original, plan = frozen / "vehicles.rou.xml", frozen / "actuated.add.xml"
    for path in (net, original, plan):
        if baselines[1]["inputs"][path.relative_to(ROOT).as_posix()] != sha256(path):
            raise ValueError(f"Frozen input changed: {path}")
    routes = experiment / "allowed_at_queued_entries.rou.xml"
    tree = ET.parse(original)
    count = 0
    for vehicle in tree.getroot().iter("vehicle"):
        first_edge = vehicle.find("route").get("edges").split(maxsplit=1)[0]
        if first_edge in entries and vehicle.get("departLane") == "free":
            vehicle.set("departLane", "allowed")
            count += 1
    tree.write(routes, encoding="utf-8", xml_declaration=True)
    protocol = {
        "change": "Use allowed instead of free departure lane on entries identified from seed 1 insertion logs.",
        "entry_edges": entries,
        "vehicles_with_changed_departure_lane_policy": count,
        "required_roads_under_geh5_each_seed": 29,
        "required_collision_events_each_seed": 0,
        "seeds": list(baselines),
        "fresh_spatial_validation": False,
        "inputs": {path.relative_to(ROOT).as_posix(): sha256(path)
                   for path in (net, original, plan, audit_file, routes, Path(__file__))},
    }
    write(experiment / "protocol.json", protocol)

    def run_seed(seed: int) -> dict:
        return run(net, routes, plan, baselines[seed]["parameters"], experiment / f"seed{seed}", seed)

    with ThreadPoolExecutor(max_workers=len(baselines)) as pool:
        results = list(pool.map(run_seed, baselines))
    comparisons = [{"seed": row["seed"], "frozen": scores(baselines[row["seed"]]), "changed": scores(row)}
                   for row in results]
    accepted = all(row["changed"]["roads_under_geh5"] >= 29 and row["changed"]["collision_events"] == 0
                   for row in comparisons)
    write(report / "entry_lane_validation.json", {**protocol, "comparisons": comparisons, "passes_gate": accepted})


if __name__ == "__main__":
    main()
