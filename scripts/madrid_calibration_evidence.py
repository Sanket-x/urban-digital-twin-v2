"""Trace measured movements from scheduled routes to the frozen SUMO replay."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import sumolib  # noqa: E402

from scripts.madrid_archive_road_validation import way, write  # noqa: E402
from scripts.madrid_movement_fit import MOVEMENTS  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def has_movement(edges: list[str], route: tuple[str, ...]) -> int | None:
    for i, edge in enumerate(edges):
        if edge == route[0] and tuple(edges[i:i + len(route)]) == route:
            return i
    return None


def main() -> None:
    folder = ROOT / "reports/madrid_core/completion_checks"
    output = folder / "calibration_evidence"
    output.mkdir(parents=True, exist_ok=True)
    source = folder / "movement_passages.json"
    movement_audit = json.loads(source.read_text(encoding="utf-8"))
    calibration = {r["detector"]: r for r in movement_audit["rows"] if r["detector"] in MOVEMENTS}
    run = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    routes = run / "vehicles.rou.xml"
    frozen_manifest = json.loads((run / "retimed/result.json").read_text())
    if sha256(routes) != frozen_manifest["inputs"][routes.relative_to(ROOT).as_posix()]:
        raise ValueError("Frozen source routes changed")
    recorded = ROOT / "experiments/madrid/movement_passages/driven.rou.xml"
    design = {det: set() for det in MOVEMENTS}
    for vehicle in ET.parse(routes).getroot().iter("vehicle"):
        if 3600 <= float(vehicle.get("depart")) < 7200:
            edges = vehicle.find("route").get("edges").split()
            for det, route in MOVEMENTS.items():
                if has_movement(edges, route) is not None:
                    design[det].add(vehicle.get("id"))
    started = {det: 0 for det in MOVEMENTS}
    turned = {det: 0 for det in MOVEMENTS}
    for _, vehicle in ET.iterparse(recorded, events=("end",)):
        if vehicle.tag != "vehicle":
            continue
        ident = vehicle.get("id")
        for det, route in MOVEMENTS.items():
            if ident not in design[det] or float(vehicle.get("depart", -1)) < 0:
                continue
            started[det] += 1
            driven = vehicle.find("route")
            if driven is None or driven.get("exitTimes") is None:
                continue
            edges, times = driven.get("edges").split(), driven.get("exitTimes").split()
            i = has_movement(edges, route)
            if i is not None and i + len(route) - 2 < len(times) and float(times[i + len(route) - 2]) >= 0:
                turned[det] += 1
        vehicle.clear()
    rows = [{"detector": det, "measured_vph": r["measured_vph"], "recorded_movement_08_09_vph": r["simulated_vph"],
             "scheduled_08_09_routes_via_movement": len(design[det]), "that_started_by_simulation_end": started[det],
             "that_reached_movement_by_simulation_end": turned[det]} for det, r in calibration.items()]
    pd.DataFrame(rows).to_csv(output / "movement_delivery.csv", index=False)

    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    geo = ROOT / "data/raw/madrid_core_v5.osm"
    sites = ROOT / "reports/madrid_core/merge_verification_sites.json"
    net = sumolib.net.readNet(str(net_path))
    study_sites = json.loads(sites.read_text())["sites"]
    junction_ids = {row["junction"] for row in study_sites}
    way_ids = {way(e) for row in study_sites for e in row["incoming"] + row["outgoing"]}
    nodes, ways = {}, {}
    for _, el in ET.iterparse(geo, events=("end",)):
        if el.tag == "node" and el.get("id") in junction_ids:
            nodes[el.get("id")] = {t.get("k"): t.get("v") for t in el.findall("tag")}
        if el.tag == "way" and el.get("id") in way_ids:
            ways[el.get("id")] = {t.get("k"): t.get("v") for t in el.findall("tag")}
        if el.tag in ("node", "way", "relation"):
            el.clear()
    geometry = [{"junction": r["junction"], "node_tags": nodes.get(r["junction"], {}),
                 "original_junction_type": r["original_type"], "frozen_junction_type": net.getNode(r["junction"]).getType(),
                 "incoming_ways": {e: {k: v for k, v in ways.get(way(e), {}).items() if k.startswith(("lanes", "turn:lanes", "priority"))}
                                   for e in r["incoming"]}} for r in study_sites]
    result = {"movement_delivery": rows, "junction_metadata": geometry,
              "evidence_limit": "Route intentions are not traffic observations. Map tags and lawful SUMO paths do not give controller logs or detector lane assignments.",
              "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (source, routes, recorded, geo, sites, net_path, Path(__file__))}}
    write(output / "audit.json", result)
    print(json.dumps(rows, indent=2), flush=True)


if __name__ == "__main__":
    main()
