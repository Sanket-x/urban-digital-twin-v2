"""Compare a free-flow route plan with the frozen Madrid simulator's delivered counts."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import sumolib  # noqa: E402

from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> None:
    source = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    routes = source / "vehicles.rou.xml"
    baselines = [source / name for name in ("retimed", "retimed_seed2", "retimed_seed3")]
    window = (3600, 7200)
    tables = [pd.read_csv(path / "geh_by_edge.csv").set_index("edge").query("set == 'validation'") for path in baselines]
    observed = tables[0]["observed_vph"]
    for path, table in zip(baselines, tables, strict=True):
        result = json.loads((path / "result.json").read_text())
        for in_file in (net, routes):
            if result["inputs"][in_file.relative_to(ROOT).as_posix()] != sha256(in_file):
                raise ValueError(f"Frozen input changed: {in_file}")
        if len(table) != 33 or not table["observed_vph"].equals(observed):
            raise ValueError(f"The road targets differ in {path}")

    network = sumolib.net.readNet(str(net))
    travel_time = {e.getID(): e.getLength() / e.getSpeed() for e in network.getEdges()}
    targets = set(observed.index)
    scheduled = Counter()
    for _, vehicle in ET.iterparse(routes, events=("end",)):
        if vehicle.tag != "vehicle":
            continue
        t = float(vehicle.get("depart"))
        for edge in vehicle.find("route").get("edges").split():
            if t >= window[1]:
                break
            if t >= window[0] and edge in targets:
                scheduled[edge] += 1
            t += travel_time[edge]
        vehicle.clear()

    out = observed.to_frame()
    out["free_flow_route_plan_vph"] = [scheduled[edge] for edge in out.index]
    out["route_plan_geh"] = geh(out["free_flow_route_plan_vph"], observed)
    by_seed = []
    for seed, table in enumerate(tables, start=1):
        out[f"seed_{seed}_delivered_vph"] = table["simulated_vph"]
        out[f"seed_{seed}_geh"] = table["geh"]
        failed = table["geh"].ge(5)
        by_seed.append({
            "seed": seed,
            "simulated_passes": int((~failed).sum()),
            "simulation_failures_with_low_plan_and_low_delivery": int(
                (failed & out["route_plan_geh"].ge(5) & out["free_flow_route_plan_vph"].lt(observed)
                 & table["simulated_vph"].lt(observed)).sum()),
            "simulation_failures_within_target_in_route_proxy": int((failed & out["route_plan_geh"].lt(5)).sum()),
        })

    folder = ROOT / "reports/madrid_core/completion_checks"
    csv_path = folder / "evaluation_route_delivery.csv"
    out.to_csv(csv_path)
    summary = {
        "roads": len(out),
        "clock": "08:00–09:00 Europe/Madrid; first 60 simulation minutes are warm-up",
        "route_plan_passes": int(out["route_plan_geh"].lt(5).sum()),
        "seeds": by_seed,
        "interpretation": "Free-flow entry times are a route-allocation proxy. Congestion and signal delay can shift arrivals; this is not a validation score.",
        "inputs": {path.relative_to(ROOT).as_posix(): sha256(path)
                   for path in (net, routes, *(p / "geh_by_edge.csv" for p in baselines), Path(__file__))},
    }
    payload = json.dumps(summary, indent=2) + "\n"
    (folder / "evaluation_route_delivery.json").write_text(payload, encoding="utf-8")
    print(payload, flush=True)


if __name__ == "__main__":
    main()
