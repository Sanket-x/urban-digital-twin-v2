"""Check route-aware lane choice only on the shortest queued boundary approaches."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sumolib  # noqa: E402

from scripts.madrid_archive_road_validation import write  # noqa: E402
from scripts.madrid_entry_lane_validation import scores  # noqa: E402
from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> None:
    reports = ROOT / "reports/madrid_core/completion_checks"
    output = reports / "short_entry_validation"
    work = ROOT / "experiments/madrid/completion_short_entries"
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    frozen = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    archived = [frozen / name / "result.json" for name in ("retimed", "retimed_seed2", "retimed_seed3")]
    baselines = [json.loads(path.read_text()) for path in archived]
    original, plan = frozen / "vehicles.rou.xml", frozen / "actuated.add.xml"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    audit_file = reports / "movement_passages.json"
    audit = json.loads(audit_file.read_text())
    net = sumolib.net.readNet(str(net_path))
    selected = {}
    for row in audit["entry_audit"]["missed_by_entry"]:
        edge = net.getEdge(row["edge"])
        if not edge.getIncoming() and edge.getLaneNumber() > 1 and edge.getLength() < 15:
            selected[edge.getID()] = {**row, "length_m": edge.getLength()}
    routes = work / "route_aware_departure.rou.xml"
    data = ET.parse(original)
    count = 0
    for vehicle in data.getroot().iter("vehicle"):
        first = vehicle.find("route").get("edges").split(maxsplit=1)[0]
        if first in selected:
            vehicle.set("departLane", "best")
            count += 1
    data.write(routes, encoding="utf-8", xml_declaration=True)
    for path in (original, plan, net_path):
        if baselines[0]["inputs"][path.relative_to(ROOT).as_posix()] != sha256(path):
            raise ValueError("Frozen model changed")
    protocol = {"intervention": "Use departure lanes that minimise later lane changes at queued multi-lane artificial boundary edges <15 m",
                "boundary_edges": selected, "vehicles_affected": count,
                "progress_rule": "Proceed past seed 1 when calibration passes at least as many roads, total missed entries "
                                 "fall, teleports do not increase, and there are zero collisions",
                "validation_minimum": 29, "validation_roads": 33, "heldout_labels_used_for_selection": False,
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (original, plan, net_path, routes, audit_file, *archived, Path(__file__))}}
    write(output / "protocol.json", protocol)

    def test(seed: int) -> dict:
        base = baselines[seed - 1]
        changed = run(net_path, routes, plan, base["parameters"], work / f"seed{seed}", seed)
        return {"seed": seed, "original": scores(base), "trial": scores(changed),
                "original_calibration_share": base["scores"]["calibration"]["geh_lt5_share"],
                "trial_calibration_share": changed["scores"]["calibration"]["geh_lt5_share"]}

    first = test(1)
    old, new = first["original"], first["trial"]
    progress = (first["trial_calibration_share"] >= first["original_calibration_share"]
                and new["not_inserted"] < old["not_inserted"] and new["teleports"] <= old["teleports"]
                and new["collision_events"] == 0)
    results = [first]
    if progress:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results.extend(pool.map(test, (2, 3)))
    gate = len(results) == 3 and all(row["trial"]["roads_under_geh5"] >= 29 and row["trial"]["collision_events"] == 0
                                     for row in results)
    evidence = {"runs": results, "advanced_after_seed1": progress, "original_validation_gate_met": gate}
    write(output / "evidence.json", evidence)
    print(json.dumps(evidence, indent=2), flush=True)


if __name__ == "__main__":
    main()
