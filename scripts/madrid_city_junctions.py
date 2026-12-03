"""Audit signal associations and test assumed exclusive phases, without claiming measured timings."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402

from src.experiments.junction_signals import exclusive_merge_phases  # noqa: E402
from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.optimization.signals import write_plan  # noqa: E402
from src.simulation.sumo_env import find_sumo  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--routes", type=Path, default=ROOT / "experiments/madrid/wide_route_validation_2026-11-16/vehicles.rou.xml")
    parser.add_argument("--name", default="wide")
    args = parser.parse_args()
    if not args.name.replace("_", "").isalnum():
        raise ValueError("Experiment name must contain only letters, numbers and underscores")
    out = ROOT / f"experiments/madrid/city_junctions_2026-11-16/{args.name}"
    folder = ROOT / f"reports/madrid_core/city_junctions/{args.name}"
    out.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    source = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    heads_path = ROOT / "data/raw/madrid/signals/cabezas_semaforo_09-2026.csv"
    sites_path = ROOT / "reports/madrid_core/merge_verification_sites.json"
    osm_path = ROOT / "data/raw/madrid_core_v5.osm"
    plan_path = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    raw_heads = pd.read_csv(heads_path, sep=";", encoding="latin-1")
    heads = raw_heads.dropna(subset=["longitud", "latitud"]).copy()
    installed = pd.to_datetime(heads.fecha_inst, errors="coerce")
    heads = heads[installed < "2026-04-01"].copy()
    net = sumolib.net.readNet(str(source))
    xy = np.array([net.convertLonLat2XY(lon, lat) for lon, lat in zip(heads.longitud, heads.latitud)])
    good = np.isfinite(xy).all(axis=1)
    heads, xy = heads[good].reset_index(drop=True), xy[good]
    tree = cKDTree(xy)
    way_tags = {}
    for _, el in ET.iterparse(osm_path, events=["end"]):
        if el.tag == "way":
            way_tags[el.get("id")] = {t.get("k"): t.get("v") for t in el.findall("tag")}
        if el.tag in ("way", "node"):
            el.clear()
    rows = []
    for site in json.loads(sites_path.read_text())["sites"]:
        node = net.getNode(site["junction"])
        distance, index = tree.query(node.getCoord())
        head = heads.iloc[index]
        associated = bool(distance <= 15)
        ways = sorted({e.split("#")[0].lstrip("-") for e in site["incoming"] + site["outgoing"]})
        rows.append({"junction": node.getID(), "distance_m": float(distance), "head_id": int(head.id),
                     "id_cruce": int(head.id_cruce), "installation_date": str(head.fecha_inst),
                     "head_type": str(head.tipo_elem), "signal_association_within_15m": associated,
                     "source_way_tags": {way: way_tags.get(way, {}) for way in ways},
                     "status": "Proximity supports a signal-association hypothesis; exact movement control/timing unverified"})
    chosen_nodes = [r["junction"] for r in rows if r["signal_association_within_15m"]]
    (folder / "junction_audit.json").write_text(json.dumps({"sites": rows, "source_inventory_rows": len(raw_heads),
        "unusable_coordinate_or_installation_rows": len(raw_heads) - len(heads),
        "associated_sites": len(chosen_nodes), "field_verified_priorities": False}, indent=2), encoding="utf-8")
    patch = ET.Element("nodes")
    for ident in chosen_nodes:
        node = net.getNode(ident)
        x, y = node.getCoord()
        ET.SubElement(patch, "node", id=ident, type="traffic_light", x=str(x), y=str(y))
    patch_path, candidate = out / "signal_nodes.nod.xml", out / "candidate.net.xml"
    ET.ElementTree(patch).write(patch_path, encoding="utf-8", xml_declaration=True)
    if not candidate.exists():
        with (out / "netconvert.log").open("w", encoding="utf-8") as log:
            subprocess.run([str(find_sumo().binary("netconvert")), "-s", str(source), "--node-files", str(patch_path),
                            "--offset.disable-normalization", "true", "-o", str(candidate)],
                           stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120, cwd=out)
    new = sumolib.net.readNet(str(candidate), withPrograms=True)
    if {e.getID() for e in new.getEdges()} != {e.getID() for e in net.getEdges()}:
        raise ValueError("Signal association changed original external road IDs")
    flows = Counter()
    for vehicle in ET.parse(args.routes).getroot().iter("vehicle"):
        if 3600 <= float(vehicle.get("depart")) < 7200:
            flows.update(vehicle.find("route").get("edges").split())
    plan_map = {}
    for name in ("balanced", "route_weighted"):
        plans = {}
        for ident in chosen_nodes:
            tls = new.getTLS(ident)
            links = {}
            for incoming, _, link_index in tls.getConnections():
                links.setdefault(incoming.getEdge().getID(), []).append(link_index)
            links = {e: sorted(set(indices)) for e, indices in links.items()}
            if len(links) != 2:
                raise ValueError("Registered experiment expects two merging approaches")
            keys = sorted(links)
            share = .5 if name == "balanced" else (flows[keys[0]] + 25) / (sum(flows[e] for e in keys) + 50)
            first = int(np.clip(round(52 * share), 8, 44))
            plans[ident] = exclusive_merge_phases(links, {keys[0]: first, keys[1]: 52 - first})
        p = out / f"{name}.add.xml"
        write_plan(plans, p, f"city_association_{name}")
        # Preserve all existing signal programs and append only the seven explicitly assumed programs.
        combined = ET.parse(plan_path)
        combined.getroot().extend(list(ET.parse(p).getroot()))
        ET.ElementTree(combined.getroot()).write(p, encoding="utf-8", xml_declaration=True)
        plan_map[name] = p
    sources = [Path(__file__), ROOT / "src/experiments/junction_signals.py", source, heads_path, sites_path, osm_path,
               args.routes, plan_path, candidate, *plan_map.values()]
    inputs = {str(p.resolve().relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in sources}
    protocol = {"inputs": inputs, "associated_nodes": chosen_nodes, "radius_m": 15,
                "installation_cutoff": "2026-04-01", "plans": list(plan_map),
                "phase_assumption": "One merging approach green at a time; 60-second cycle; 3s amber, 1s all-red",
                "signal_timing_measured": False, "priority_field_verified": False,
                "selection": "Zero collision events, then calibration-road GEH share and MAE",
                "all_heldout_counts_excluded_from_fit_and_selection": True, "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != inputs:
        raise ValueError("Registered city-junction experiment inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    params = {"tau": 1.2, "minGap": 2.21, "sigma": .3, "accel": 3.2, "lcStrategic": 5,
              "lcCooperative": 1, "lcAssertive": 1., "lcSpeedGain": 1, "jmTimegapMinor": 1., "impatience": 0}
    results, checks = [], []
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run, candidate, args.routes, plan, params, out / name) for name, plan in plan_map.items()]
        results = [f.result() for f in as_completed(futures)]
        eligible = [r for r in results if r["collision_events"] == 0]
        selected = min(eligible, key=lambda r: (-r["scores"]["calibration"]["geh_lt5_share"],
                                               r["scores"]["calibration"]["mae_vph"])) if eligible else None
        (folder / "selection.json").write_text(json.dumps({"selected": selected, "candidates": results}, indent=2), encoding="utf-8")
        if selected:
            futures = [executor.submit(run, candidate, args.routes, plan_map[selected["run"]], params,
                                       out / f"{selected['run']}_seed{seed}", seed) for seed in (2, 3)]
            checks = [f.result() for f in as_completed(futures)]
    records = [selected, *checks] if selected else []
    evidence = {"protocol": protocol, "candidates": results, "selected": selected["run"] if selected else None,
                "seed_checks": checks, "all_seeds_collision_free": bool(records and all(r["collision_events"] == 0 for r in records)),
                "spatial_target_passed": bool(records and all(r["scores"]["validation"]["geh_lt5_share"] >= .85 and
                                                             r["collision_events"] == 0 for r in records)),
                "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": evidence["selected"], "gate": evidence["spatial_target_passed"],
                      "heldout": [r["scores"]["validation"]["geh_lt5_share"] for r in records]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
