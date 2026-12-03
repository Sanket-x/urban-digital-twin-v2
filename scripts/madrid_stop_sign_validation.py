"""Restore a source-mapped stop at one Madrid merge and test the change in isolation."""
from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sumolib  # noqa: E402

from scripts.madrid_archive_road_validation import write  # noqa: E402
from scripts.madrid_entry_lane_validation import scores  # noqa: E402
from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.simulation.sumo_env import find_sumo  # noqa: E402


NODE, STOP, MINOR, MAJOR = "4539460337", "12297828078", "13029019#1", "149789875"


def connectivity(net) -> dict:
    return {(edge.getID(), target.getID(), c.getFromLane().getIndex(), c.getToLane().getIndex()): c.getState()
            for edge in net.getEdges() for target, links in edge.getOutgoing().items() for c in links}


def main() -> None:
    output = ROOT / "reports/madrid_core/completion_checks/stop_sign_validation"
    work = ROOT / "experiments/madrid/completion_stop_sign"
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    mapfile = ROOT / "data/raw/madrid_core_v5.osm"
    frozen = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    baseline_file = frozen / "retimed/result.json"
    baseline = json.loads(baseline_file.read_text())
    source = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    routes, signals = frozen / "vehicles.rou.xml", frozen / "actuated.add.xml"
    for path in (source, routes, signals):
        if sha256(path) != baseline["inputs"][path.relative_to(ROOT).as_posix()]:
            raise ValueError("Frozen SUMO input changed")
    node_tags, osm_nodes = {}, []
    for _, el in ET.iterparse(mapfile, events=("end",)):
        if el.tag == "node" and el.get("id") == STOP:
            node_tags = {tag.get("k"): tag.get("v") for tag in el.findall("tag")}
        if el.tag == "way" and el.get("id") == MINOR.split("#")[0]:
            osm_nodes = [nd.get("ref") for nd in el.findall("nd")]
        if el.tag in ("way", "node", "relation"):
            el.clear()
    if node_tags.get("highway") != "stop" or node_tags.get("direction") != "forward" or osm_nodes[-2:] != [STOP, NODE]:
        raise ValueError("Mapped stop must face the junction along the approach")
    old = sumolib.net.readNet(str(source))
    x, y = old.getNode(NODE).getCoord()
    patch = ET.Element("nodes")
    ET.SubElement(patch, "node", id=NODE, type="priority_stop", x=str(x), y=str(y), rightOfWay="edgePriority")
    patchpath = work / "priority.nod.xml"
    ET.ElementTree(patch).write(patchpath, encoding="utf-8", xml_declaration=True)
    converted = work / "corrected.net.xml"
    if not converted.exists():
        with (work / "netconvert.log").open("wb") as log:
            subprocess.run([str(find_sumo().binary("netconvert")), "-s", str(source), "--node-files", str(patchpath),
                            "--offset.disable-normalization", "true", "-o", str(converted)], cwd=work,
                           stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120)
    # Keep netconvert's priority request matrix. Its edge-priority build emits a minor link but leaves its mandatory stop implicit.
    tree = ET.parse(converted)
    sign_links = tree.getroot().findall(f"connection[@from='{MINOR}']")
    if len(sign_links) != 1 or sign_links[0].get("state") not in {"m", "s"}:
        raise ValueError("The mapped sign must regulate exactly one minor link")
    sign_links[0].set("state", "s")
    candidate = work / "with_mapped_stop.net.xml"
    tree.write(candidate, encoding="utf-8", xml_declaration=True)
    new = sumolib.net.readNet(str(candidate))
    before, after = connectivity(old), connectivity(new)
    if before.keys() != after.keys() or {e.getID() for e in old.getEdges()} != {e.getID() for e in new.getEdges()}:
        raise ValueError("Candidate changes the road or lane connection topology")
    changed = {key: state for key, state in after.items() if before[key] != state}
    if (new.getNode(NODE).getType() != "priority_stop" or not changed
            or any(key[0] not in {MAJOR, MINOR} for key in changed)
            or any(state != "s" for key, state in after.items() if key[0] == MINOR)
            or any(state == "s" for key, state in after.items() if key[0] == MAJOR)):
        raise ValueError("Only the mapped approach may get a stop control")
    protocol = {"source_stop": f"https://www.openstreetmap.org/node/{STOP}", "node": NODE, "minor_approach": MINOR,
                "main_approach": MAJOR, "map_tags": node_tags, "before_type": old.getNode(NODE).getType(),
                "after_type": new.getNode(NODE).getType(), "changed_connections": [list(key) for key in changed],
                "selects_by_heldout": False, "scope": "One source-mapped stop at the boundary of two approaching streets",
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in
                           (mapfile, source, routes, signals, patchpath, converted, candidate, baseline_file, Path(__file__))}}
    write(output / "protocol.json", protocol)
    print("Verified a stop only on the Plaza Republica del Salvador approach", flush=True)
    result = run(candidate, routes, signals, baseline["parameters"], work / "seed1", 1)
    evidence = {"seed": 1, "frozen": scores(baseline), "stop_trial": scores(result),
                "calibration_baseline": baseline["scores"]["calibration"], "calibration_trial": result["scores"]["calibration"]}
    write(output / "evidence.json", evidence)
    print(json.dumps(evidence, indent=2), flush=True)


if __name__ == "__main__":
    main()
