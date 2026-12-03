"""Road-network construction (OSM -> SUMO) and validation.

Pipeline (see docs/ARCHITECTURE.md):
1. netconvert pass 1: clipped OSM -> SUMO network with junction joining,
   roundabout guessing, isolated-edge removal and largest-component filtering.
2. Signal placement: OSM has no ``highway=traffic_signals`` nodes for the study
   area, so junctions are signalised by an explicit, documented rule
   (:func:`select_signal_junctions`).
3. netconvert pass 2: add fixed-time traffic-light programs to those junctions.

A small synthetic grid network (netgenerate) is provided as an offline
fallback and for fast automated tests.
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from pathlib import Path

import networkx as nx

from src.config import AppConfig, SignalRule
from src.simulation.sumo_env import find_sumo, run_tool

log = logging.getLogger(__name__)

NET_FILE = "network.net.xml"
INFO_FILE = "network_info.json"


def _read_net(path: Path):
    import sumolib  # imported lazily so that the module loads without SUMO

    return sumolib.net.readNet(str(path), withInternal=False, withPrograms=True)


def tls_join_args(tls_join_dist: float) -> list[str]:
    """netconvert options that merge nearby signals into one program; a distance <= 0 disables it."""
    return ["--tls.join", "--tls.join-dist", str(tls_join_dist)] if tls_join_dist > 0 else []


def netconvert_osm(osm_path: Path, out_net: Path, typemap: Path, road_types: tuple[str, ...],
                   lefthand: bool, junctions_join_dist: float = 10.0, tls_join_dist: float = 20.0,
                   minimal_shape: bool = False, turn_lanes: bool = False) -> None:
    sumo = find_sumo()
    keep = ",".join(f"highway.{t}" for t in road_types)
    args = [sumo.binary("netconvert"), "--osm-files", osm_path, "--type-files", typemap,
            "--keep-edges.by-type", keep, "--keep-edges.by-vclass", "passenger",
            "--geometry.remove", "--ramps.guess", "--roundabouts.guess", "--junctions.join",
            "--junctions.join-dist", str(junctions_join_dist),
            "--tls.guess-signals", *tls_join_args(tls_join_dist), "--tls.default-type", "static",
            "--remove-edges.isolated", "--keep-edges.components", "1",
            "--no-turnarounds.except-deadend", "--output.street-names", "--output.original-names",
            "--proj.utm", "--no-warnings", "--output-file", out_net]
    if minimal_shape:
        args.append("--junctions.minimal-shape")
    if turn_lanes:
        args += ["--osm.turn-lanes", "true"]
    if lefthand:
        args.append("--lefthand")
    run_tool(args)


def junctions_at_city_signals(net, heads_csv: Path, bbox, radius: float) -> list[str]:
    """Junctions where the city's signal-head register has a crossing but the network has no signal.

    A crossing (``id_cruce``) is matched when a signalised junction lies within 30 m of one of its heads;
    for each unmatched crossing, the junctions with at least two approaches within ``radius`` of one of its
    heads are returned. Heads stand at the stop lines, a few metres before the junction.
    """
    import numpy as np
    import pandas as pd

    d = pd.read_csv(heads_csv, sep=";")
    lon0, lat0, lon1, lat1 = bbox
    d = d[d.longitud.between(lon0, lon1) & d.latitud.between(lat0, lat1)]
    if d.empty:
        return []
    xy = np.array([net.convertLonLat2XY(lo, la) for lo, la in zip(d.longitud, d.latitud)])
    sig = np.array([n.getCoord() for n in net.getNodes() if n.getType() == "traffic_light"]).reshape(-1, 2)
    cand = [n for n in net.getNodes() if n.getType() != "dead_end" and len(n.getIncoming()) >= 2
            and n.getType() != "traffic_light"]
    cxy = np.array([n.getCoord() for n in cand]).reshape(-1, 2)
    out: set[str] = set()
    for cid in d.id_cruce.unique():
        h = xy[(d.id_cruce == cid).to_numpy()]
        if len(sig) and np.min(np.hypot(*(h[:, None, :] - sig[None, :, :]).transpose(2, 0, 1))) <= 30.0:
            continue
        if not len(cxy):
            continue
        dist = np.min(np.hypot(*(h[:, None, :] - cxy[None, :, :]).transpose(2, 0, 1)), axis=0)
        out |= {cand[i].getID() for i in np.flatnonzero(dist <= radius)}
    return sorted(out)


def select_signal_junctions(net, rule: SignalRule) -> list[str]:
    """Return junction ids that satisfy the signalisation rule.

    A junction is signalised when it connects at least ``rule.min_legs``
    distinct approaches (neighbouring junctions), at least
    ``rule.min_major_legs`` of them via a road of a "major" OSM class, and it
    is not part of a roundabout and not already a traffic light.
    """
    roundabout_nodes = {n for r in net.getRoundabouts() for n in r.getNodes()}
    major = {f"highway.{t}" for t in rule.major_types}
    selected = []
    for node in net.getNodes():
        if node.getType() in ("traffic_light", "dead_end") or node.getID() in roundabout_nodes:
            continue
        neighbours: dict[str, bool] = {}
        for e in list(node.getIncoming()) + list(node.getOutgoing()):
            other = e.getFromNode() if e.getToNode() is node else e.getToNode()
            is_major = e.getType() in major
            neighbours[other.getID()] = neighbours.get(other.getID(), False) or is_major
        n_major = sum(neighbours.values())
        if (len(neighbours) >= rule.min_legs and n_major >= rule.min_major_legs
                and len(node.getIncoming()) >= rule.min_incoming):
            selected.append(node.getID())
    return sorted(selected)


def junctions_near_osm_signals(net, osm_path: Path, radius: float) -> list[str]:
    """Unsignalised junctions (>= 2 incoming, >= 4 legs) within ``radius`` m of an OSM traffic signal.

    OpenStreetMap maps vehicle signals on the approach, at the stop line, not on the junction node.
    netconvert --tls.guess-signals only signalises a junction when every approach has such a node;
    a junction next to a signal that was merged into a neighbouring signal cluster stays a priority
    junction, and its minor approach then waits for gaps that never come.
    """
    import math
    import xml.etree.ElementTree as ET

    sig = []
    for _ev, el in ET.iterparse(osm_path):
        if el.tag == "node" and any(t.get("k") == "highway" and t.get("v") == "traffic_signals" for t in el.iter("tag")):
            sig.append((float(el.get("lon")), float(el.get("lat"))))
        if el.tag in ("node", "way", "relation"):
            el.clear()
    out = []
    for node in net.getNodes():
        if node.getType() in ("traffic_light", "dead_end") or len(node.getIncoming()) < 2:
            continue
        if len(node.getIncoming()) + len(node.getOutgoing()) < 4:
            continue
        lon, lat = net.convertXY2LonLat(*node.getCoord())
        k = 111320.0 * math.cos(math.radians(lat))
        if any(math.hypot((lat - b) * 111320.0, (lon - a) * k) <= radius for a, b in sig):
            out.append(node.getID())
    return sorted(out)


def add_signals(in_net: Path, out_net: Path, junction_ids: list[str], lefthand: bool,
                tls_join_dist: float = 20.0) -> None:
    sumo = find_sumo()
    args = [sumo.binary("netconvert"), "--sumo-net-file", in_net, "--tls.default-type", "static",
            *tls_join_args(tls_join_dist), "--no-warnings", "--output-file", out_net]
    if junction_ids:
        args += ["--tls.set", ",".join(junction_ids)]
    if lefthand:
        args.append("--lefthand")
    run_tool(args)


def green_phase_count(program) -> int:
    """Number of phases that give a green signal to at least one movement."""
    return sum(1 for p in program.getPhases() if "G" in p.state or "g" in p.state)


def trivial_signal_junctions(net) -> list[str]:
    """Junction ids of traffic lights whose default program has < 2 green phases."""
    out: set[str] = set()
    for tls in net.getTrafficLights():
        programs = tls.getPrograms()
        if not programs:
            continue
        prog = next(iter(programs.values()))
        if green_phase_count(prog) < 2:
            out |= {c[0].getEdge().getToNode().getID() for c in tls.getConnections()}
    return sorted(out)


def remove_signals(in_net: Path, out_net: Path, junction_ids: list[str], lefthand: bool) -> None:
    sumo = find_sumo()
    args = [sumo.binary("netconvert"), "--sumo-net-file", in_net, "--tls.unset", ",".join(junction_ids),
            "--no-warnings", "--output-file", out_net]
    if lefthand:
        args.append("--lefthand")
    run_tool(args)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_osm_network(cfg: AppConfig, network_id: str | None = None) -> Path:
    """Build the study-area network from the clipped OSM file. Returns the net path."""
    sa = cfg.study_area
    network_id = network_id or sa.id
    out_dir = cfg.network_dir(network_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not sa.clipped_osm.exists():
        raise FileNotFoundError(f"Clipped OSM file missing: {sa.clipped_osm}. Run scripts/build_network.py --download")
    pass1 = out_dir / "pass1.net.xml"
    osm_in = sa.clipped_osm
    lane_fill: dict = {}
    if sa.osm_infer_lanes:
        from src.data.osm import fill_lanes_from_street

        osm_in = out_dir / "osm_lanes_filled.osm"
        lane_fill = fill_lanes_from_street(sa.clipped_osm, osm_in)
        log.info("Lanes copied from the same street: %s", lane_fill)
    netconvert_osm(osm_in, pass1, sa.typemap, sa.road_types, sa.lefthand,
                   sa.junctions_join_dist, sa.tls_join_dist, sa.junctions_minimal_shape, sa.osm_turn_lanes)
    if sa.signal_source == "osm":
        # signals tagged in OpenStreetMap (netconvert --tls.guess-signals), plus junctions right next to one
        tls_ids = (junctions_near_osm_signals(_read_net(pass1), sa.clipped_osm, sa.osm_signal_radius)
                   if sa.osm_signal_radius > 0 else [])
        log.info("Using OpenStreetMap traffic signals (+%d junctions within %.0f m of one)",
                 len(tls_ids), sa.osm_signal_radius)
    else:
        tls_ids = select_signal_junctions(_read_net(pass1), sa.signal_rule)
        log.info("Signal rule selected %d junctions", len(tls_ids))
    city_ids: list[str] = []
    if sa.city_signals is not None:
        city_ids = junctions_at_city_signals(_read_net(pass1), sa.city_signals, sa.bbox, sa.city_signal_radius)
        log.info("City signal data: %d junctions with a real signal that OpenStreetMap does not tag", len(city_ids))
        tls_ids = sorted(set(tls_ids) | set(city_ids))
    pass2 = out_dir / "pass2.net.xml"
    add_signals(pass1, pass2, tls_ids, sa.lefthand, sa.tls_join_dist)
    # Pass 3: a signal that never separates conflicting streams (fewer than two
    # distinct green phases) only adds stops, so it is removed again.
    trivial = trivial_signal_junctions(_read_net(pass2))
    final = out_dir / NET_FILE
    if trivial:
        log.info("Removing %d single-phase signals", len(trivial))
        remove_signals(pass2, final, trivial, sa.lefthand)
    else:
        pass2.replace(final)
    for tmp in (pass1, pass2):
        tmp.unlink(missing_ok=True)
    report = validate_network(final)
    report.update({"network_id": network_id, "source": "OpenStreetMap (ODbL)", "bbox": list(sa.bbox),
                   "junctions_join_dist": sa.junctions_join_dist, "tls_join_dist": sa.tls_join_dist,
                   "junctions_minimal_shape": sa.junctions_minimal_shape,
                   "osm_signal_radius": sa.osm_signal_radius,
                   "signal_source": sa.signal_source,
                   "signalised_by_rule": sorted(set(tls_ids) - set(trivial)),
                   "osm_turn_lanes": sa.osm_turn_lanes,
                   "osm_lanes_filled": lane_fill,
                   "signalised_from_city_data": sorted(set(city_ids) - set(trivial)),
                   "signals_removed_single_phase": trivial,
                   "osm_file_sha256": file_sha256(sa.clipped_osm)})
    (out_dir / INFO_FILE).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return final


def build_grid_network(cfg: AppConfig, network_id: str = "grid_demo", size: int = 4,
                       length: float = 200.0) -> Path:
    """Generate a small signalised grid with netgenerate (offline fallback / tests)."""
    sumo = find_sumo()
    out_dir = cfg.network_dir(network_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / NET_FILE
    run_tool([sumo.binary("netgenerate"), "--grid", "--grid.number", str(size),
              "--grid.length", str(length), "--default.lanenumber", "1", "--default.speed", "13.89",
              "--default.junctions.type", "traffic_light", "--tls.default-type", "static",
              "--no-turnarounds.except-deadend",
              "--grid.attach-length", "100", "--no-warnings", "--output-file", final])
    report = validate_network(final)
    report.update({"network_id": network_id, "source": "SUMO netgenerate synthetic grid", "bbox": None,
                   "signalised_by_rule": []})
    (out_dir / INFO_FILE).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return final


def network_graph(net) -> nx.DiGraph:
    """Directed edge-adjacency graph: nodes are SUMO edges, arcs are lane connections."""
    g = nx.DiGraph()
    for e in net.getEdges():
        if e.getFunction() != "":
            continue
        g.add_node(e.getID(), length=e.getLength(), speed=e.getSpeed(),
                   travel_time=e.getLength() / max(e.getSpeed(), 0.1))
    for e in net.getEdges():
        if e.getFunction() != "":
            continue
        for succ in e.getOutgoing():
            if succ.getFunction() == "":
                g.add_edge(e.getID(), succ.getID(), weight=succ.getLength() / max(succ.getSpeed(), 0.1))
    return g


def validate_network(net_path: Path) -> dict:
    """Check that a SUMO network is usable for the experiments.

    Raises ValueError for fatal problems; returns a report otherwise.
    """
    if not Path(net_path).exists():
        raise FileNotFoundError(net_path)
    net = _read_net(Path(net_path))
    edges = [e for e in net.getEdges() if e.getFunction() == ""]
    if len(edges) < 4:
        raise ValueError(f"Network has only {len(edges)} edges; at least 4 are required")
    g = network_graph(net)
    scc = max(nx.strongly_connected_components(g), key=len) if g.number_of_nodes() else set()
    wcc = nx.number_weakly_connected_components(g)
    passenger_ok = sum(1 for e in edges if e.allows("passenger"))
    if passenger_ok == 0:
        raise ValueError("No edge allows passenger cars")
    dead_ends = sum(1 for n in net.getNodes() if n.getType() == "dead_end")
    lane_km = sum(e.getLength() * e.getLaneNumber() for e in edges) / 1000.0
    types = defaultdict(int)
    for e in edges:
        types[e.getType() or "unknown"] += 1
    xmin, ymin, xmax, ymax = (v for p in net.getBBoxXY() for v in p)
    return {
        "edges": len(edges),
        "junctions": len(net.getNodes()),
        "traffic_lights": len(net.getTrafficLights()),
        "road_km": round(sum(e.getLength() for e in edges) / 1000.0, 2),
        "lane_km": round(lane_km, 2),
        "weakly_connected_components": wcc,
        "largest_strongly_connected_edges": len(scc),
        "strongly_connected_share": round(len(scc) / max(len(edges), 1), 3),
        "dead_end_junctions": dead_ends,
        "edge_types": dict(types),
        "extent_m": [round(xmax - xmin), round(ymax - ymin)],
        "lefthand": is_lefthand(Path(net_path)),
    }


def is_lefthand(net_path: Path) -> bool:
    """Read the ``lefthand`` attribute of the root <net> element."""
    import xml.etree.ElementTree as ET

    for _, elem in ET.iterparse(str(net_path), events=("start",)):
        return elem.get("lefthand", "false").lower() == "true"
    return False
