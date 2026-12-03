"""Read movements actually driven by the frozen Madrid SUMO candidate."""
from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import sumolib  # noqa: E402

from scripts.madrid_movement_fit import MOVEMENTS  # noqa: E402
from scripts.madrid_wide_sensor_fit import training_counts  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402

TURN_COUNTS = {**MOVEMENTS, 11352: ("355507708#1", "355524172#0", "44298326")}
UNQUALIFIED = {5575: "44334522#1", 3912: "355507708#1"}


def entries(edgedata: Path) -> dict[str, float]:
    sums: Counter = Counter()
    for iv in ET.parse(edgedata).getroot().iter("interval"):
        if 3600 <= float(iv.get("begin")) < 7200:
            for e in iv.iter("edge"):
                sums[e.get("id")] += float(e.get("entered", 0)) + float(e.get("departed", 0))
    return dict(sums)


def main() -> None:
    frozen = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts/retimed"
    folder = ROOT / "reports/madrid_core/completion_checks"
    work = ROOT / "experiments/madrid/movement_passages"
    work.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    command = json.loads((frozen / "command.json").read_text())
    network = Path(command[command.index("-n") + 1])
    net = sumolib.net.readNet(str(network))
    lanes = {}
    for detector, route in TURN_COUNTS.items():
        lanes[detector] = []
        for a, b in zip(route, route[1:]):
            links = net.getEdge(a).getOutgoing()[net.getEdge(b)]
            lanes[detector].append([{"from_lane": c.getFromLane().getID(), "to_lane": c.getToLane().getID(),
                                     "direction": c.getDirection()} for c in links])
    path = work / "driven.rou.xml"
    additional = [Path(p) for p in command[command.index("-a") + 1].split(",")]
    source = [network, Path(command[command.index("-r") + 1]), *additional, frozen / "command.json",
              frozen / "sim_edgedata.xml", Path(__file__)]
    inputs = {p.relative_to(ROOT).as_posix(): sha256(p) for p in source}
    registration = work / "inputs.json"
    current_logic = Path(__file__).relative_to(ROOT).as_posix()
    generation_inputs = json.loads(registration.read_text()) if registration.is_file() else {}
    reusable = (path.is_file() and (work / "sim_edgedata.xml").is_file()
                and {k: v for k, v in generation_inputs.items() if k != current_logic}
                == {k: v for k, v in inputs.items() if k != current_logic})
    if not reusable:
        # SUMO resolves edgeData output relative to the additional file, independent of cwd.
        isolated_edge_output = work / "edgedata.add.xml"
        original_edge_output = frozen / "edgedata.add.xml"
        isolated_edge_output.write_bytes(original_edge_output.read_bytes())
        command[command.index("-a") + 1] = ",".join(
            str(isolated_edge_output if p == original_edge_output else p) for p in additional)
        with (work / "sumo.log").open("w", encoding="utf-8") as log:
            subprocess.run([*command, "--vehroute-output", str(path), "--vehroute-output.exit-times", "true",
                            "--vehroute-output.write-unfinished", "true"], cwd=work, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=900)
        registration.write_text(json.dumps(inputs, indent=2), encoding="utf-8")
        generation_inputs = inputs
    replay = entries(work / "sim_edgedata.xml")
    if entries(frozen / "sim_edgedata.xml") != replay:
        raise ValueError("Movement recording altered the frozen hourly edge flows")
    movements: Counter = Counter()
    actual_departures = set()
    for _, v in ET.iterparse(path, events=("end",)):
        if v.tag != "vehicle":
            continue
        if float(v.get("depart", -1)) >= 0:
            actual_departures.add(v.get("id"))
        route = v.find("route")
        if route is None or route.get("exitTimes") is None:
            continue
        edges = route.attrib["edges"].split()
        exits = list(map(float, route.attrib["exitTimes"].split()))
        for detector, sequence in TURN_COUNTS.items():
            for i in range(len(edges) - len(sequence) + 1):
                # Require observed exit from the approach and entry to the final turn edge.
                last_turn = i + len(sequence) - 2
                if (tuple(edges[i:i + len(sequence)]) == sequence and last_turn < len(exits)
                        and 3600 <= exits[i] < 7200 and exits[last_turn] >= exits[i]):
                    movements[detector] += 1
        v.clear()
    counts = ROOT / "data/processed/madrid_core_counts.parquet"
    measured = training_counts(pd.read_parquet(counts))
    med = measured[measured.k.between(4, 7)].groupby("id")["median"].sum()
    rows = [{"detector": id_, "movement": list(route), "possible_lane_connections": lanes[id_],
             "measured_vph": float(med.loc[id_]), "simulated_vph": movements[id_],
             "split": "held-out diagnosis" if id_ == 11352 else "calibration"} for id_, route in TURN_COUNTS.items()]
    rows += [{"detector": id_, "edge": edge, "measured_vph": float(med.loc[id_]),
              "simulated_total_edge_entries_vph": replay.get(edge, 0.),
              "split": "held-out diagnosis" if id_ == 3912 else "calibration",
              "interpretation": "Unqualified counter. Whole-edge equivalence remains unverified."}
             for id_, edge in UNQUALIFIED.items()]
    scheduled, never_inserted = Counter(), Counter()
    for v in ET.parse(source[1]).getroot().iter("vehicle"):
        if float(v.get("depart", 0)) >= 8100:
            continue
        edge = v.find("route").attrib["edges"].split()[0]
        scheduled[edge] += 1
        if v.get("id") not in actual_departures:
            never_inserted[edge] += 1
    lead = [{"edge": eid, "name": net.getEdge(eid).getName(), "lanes": net.getEdge(eid).getLaneNumber(),
             "scheduled": scheduled[eid], "never_inserted": n} for eid, n in never_inserted.most_common(12)]
    result = {"frozen_hourly_edge_flows_reproduced": True, "seed": 1, "rows": rows,
              "entry_audit": {"scheduled": sum(scheduled.values()), "not_seen_in_vehicle_output": sum(never_inserted.values()),
                              "missed_by_entry": lead},
              "clock": "Approach exit in 08:00–09:00, with a recorded final turn. Exact historical detector position on lane unknown.",
              "physical_lane_coverage_verified": False, "used_to_fit_or_rank_candidate": False,
              "generation_inputs": generation_inputs,
              "inputs": {**inputs, counts.relative_to(ROOT).as_posix(): sha256(counts)}}
    (folder / "movement_passages.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rows, indent=2), flush=True)


if __name__ == "__main__":
    main()
