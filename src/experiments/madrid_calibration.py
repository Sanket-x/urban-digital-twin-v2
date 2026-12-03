"""Demand calibration of the Madrid core network against real detector counts (experiment M1).

Design
------
- Target period: weekday morning peak, 07:30-09:00 (six 15-minute intervals). 07:30-08:00 fills the
  network; 08:00-09:00 is evaluated.
- Training days: weekdays April-July 2026. The target count of a detector in an interval is the
  median over training days (robust to holidays and incidents). August-September are kept for
  later tests on unseen days.
- Held-out detectors: a random 20 % of usable detectors (seeded) are NOT given to the calibration and
  are used only for validation.
- Detectors on the same SUMO edge are averaged (two cross-sections of one road and direction).
- Route pool: SUMO randomTrips.py (all trips enter and leave at the network boundary), routed by
  duarouter; routeSampler.py then selects routes so that edge counts match the targets.
- Feasibility check: a counted edge whose observed hourly flow exceeds the maximum flow the clipped
  network can deliver to it from the boundary (max-flow with generous per-lane capacities) is excluded
  from calibration and validation and reported. Example: an M-30 side carriageway with 5,070 veh/h
  whose only feed inside the study area is a 1-lane ramp.
- Evaluation: SUMO run with 15-minute edgeData; hourly flows 08:00-09:00 compared with observed hourly
  flows using the GEH statistic (target GEH < 5 for at least 85 % of counts, UK DfT TAG M3.1).
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import AppConfig
from src.simulation.sumo_env import find_sumo

log = logging.getLogger(__name__)

T0_CLOCK = "07:30"
INTERVALS = 6                 # 07:30-09:00
EVAL_FROM = 2                 # 08:00-09:00 = intervals 2..5
TRAIN_MONTHS = (4, 5, 6, 7)
HOLDOUT_FRAC = 0.2
MIN_COMPLETENESS = 0.8


def geh(model: np.ndarray, observed: np.ndarray) -> np.ndarray:
    m, c = np.asarray(model, float), np.asarray(observed, float)
    return np.sqrt(2 * (m - c) ** 2 / np.maximum(m + c, 1e-9))


def targets(counts: pd.DataFrame, detectors: pd.DataFrame, seed: int = 0) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Median training-weekday count per edge and 15-min interval; calibration and validation edges."""
    d = detectors[detectors.edge.notna()][["id", "edge"]]
    c = counts[counts.valid].copy()
    c = c[(c.fecha.dt.dayofweek < 5) & (c.fecha.dt.month.isin(TRAIN_MONTHS))]
    t0 = pd.to_timedelta(T0_CLOCK + ":00")
    tod = c.fecha - c.fecha.dt.normalize()
    k = ((tod - t0) / pd.Timedelta(minutes=15)).astype(int)
    c = c[(tod >= t0) & (k < INTERVALS)].assign(k=k[(tod >= t0) & (k < INTERVALS)])
    days = c.fecha.dt.normalize().nunique()
    per_det = c.groupby(["id", "k"])["count"].agg(["median", "size"]).reset_index()
    ok = per_det.groupby("id")["size"].min() >= MIN_COMPLETENESS * days
    per_det = per_det[per_det.id.isin(ok[ok].index)].merge(d, on="id")
    per_edge = per_det.groupby(["edge", "k"])["median"].mean().reset_index(name="count")
    edges = sorted(per_edge.edge.unique())
    rng = np.random.default_rng(seed)
    hold = set(rng.choice(edges, size=max(1, int(round(HOLDOUT_FRAC * len(edges)))), replace=False))
    calib = [e for e in edges if e not in hold]
    return per_edge, calib, sorted(hold)


LANE_CAP_FAST_VPH = 1900.0     # motorway / trunk lane, generous upper bound
LANE_CAP_URBAN_VPH = 1800.0    # other lanes
CONTROLLED_SHARE = 0.6         # share of time an approach can discharge at a signal or right-before-left node


def edge_capacity_vph(edge) -> float:
    t = edge.getType().split(".")[-1]
    lane = LANE_CAP_FAST_VPH if t.startswith(("motorway", "trunk")) else LANE_CAP_URBAN_VPH
    share = CONTROLLED_SHARE if edge.getToNode().getType() in ("traffic_light", "right_before_left",
                                                               "allway_stop") else 1.0
    return edge.getLaneNumber() * lane * share


def feasibility(net_path: Path, per_edge: pd.DataFrame) -> pd.DataFrame:
    """Upper bound of the hourly flow the network can deliver to each counted edge from the boundary."""
    import networkx as nx
    import sumolib

    net = sumolib.net.readNet(str(net_path))
    g = nx.DiGraph()
    for e in net.getEdges():
        if not e.allows("passenger"):
            continue
        g.add_edge(("in", e.getID()), ("out", e.getID()), capacity=edge_capacity_vph(e))
        for f in e.getOutgoing():
            if f.allows("passenger"):
                g.add_edge(("out", e.getID()), ("in", f.getID()))          # no capacity attr = unbounded
        if e.getFromNode().getType() == "dead_end":
            g.add_edge("S", ("in", e.getID()))
    obs = per_edge[per_edge.k >= EVAL_FROM].groupby("edge")["count"].sum()
    rows = []
    for e, v in obs.items():
        bound = nx.maximum_flow_value(g, "S", ("out", e)) if ("out", e) in g else 0.0
        rows.append({"edge": e, "observed_vph": float(v), "max_feasible_vph": float(bound),
                     "feasible": bool(v <= bound)})
    return pd.DataFrame(rows).set_index("edge")


def write_edgedata(per_edge: pd.DataFrame, edges: list[str], path: Path) -> None:
    root = ET.Element("data")
    for k in range(INTERVALS):
        iv = ET.SubElement(root, "interval", {"id": f"k{k}", "begin": str(k * 900), "end": str((k + 1) * 900)})
        sub = per_edge[(per_edge.k == k) & per_edge.edge.isin(edges)]
        for e, v in zip(sub.edge, sub["count"]):
            ET.SubElement(iv, "edge", {"id": e, "count": f"{v:.1f}"})
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _tool(name: str) -> str:
    env = find_sumo()
    return str(Path(env.home) / "tools" / name)


def _run(args: list[str], cwd: Path) -> None:
    log.info("running %s", " ".join(map(str, args[:3])))
    res = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{args[1] if len(args) > 1 else args[0]} failed:\n{res.stderr[-3000:]}")


def route_pool(net: Path, out_dir: Path, trips_per_s: float = 6.0, seed: int = 42) -> Path:
    pool = out_dir / "pool.rou.xml"
    if pool.exists():
        return pool
    _run([sys.executable, _tool("randomTrips.py"), "-n", net, "-o", out_dir / "pool.trips.xml", "-r", pool,
          "-b", "0", "-e", str(INTERVALS * 900), "-p", f"{1 / trips_per_s:.4f}", "--fringe-factor", "max",
          "--min-distance", "300", "--seed", str(seed), "--validate", "--random-depart",
          # randomised edge costs give alternative paths between the same boundary points
          "--random-routing-factor", "2"], out_dir)
    return pool


def sample_routes(pool: Path, edgedata: Path, out_dir: Path, seed: int = 1) -> Path:
    out = out_dir / "calibrated.rou.xml"
    _run([sys.executable, _tool("routeSampler.py"), "-r", pool, "-d", edgedata, "--edgedata-attribute", "count",
          # default random sampling, not "--optimize full": the LP optimum uses very few routes
          # (227 routes for 31,527 vehicles in the first run) and overloads uncounted roads on them
          "-o", out, "--seed", str(seed), "--threads", "8",
          # SUMO's defaults (rightmost lane, speed 0) cap insertion at one lane per edge
          "--attributes", 'departLane="best" departSpeed="max"',
          "--mismatch-output", out_dir / "mismatch.xml"], out_dir)
    return out


MIN_END_EDGE_M = 20.0         # boundary stubs shorter than this are trimmed from route ends
ENTRY_LANE_CAP_VPH = 1400.0   # realistic insertion capacity of one entry lane
MINOR_LANE_CAP_VPH = 600.0    # residential / service / unclassified entry lane
MINOR_ROAD_TYPES = ("residential", "living_street", "service", "unclassified")


def entry_capacity_vph(edge) -> float:
    """Insertion capacity of a boundary entry edge.

    Only lanes with a downstream connection count (a 2-lane ramp that narrows to 1 lane carries one
    lane of traffic); minor streets get a lower lane rate, halved before a right-before-left or
    all-way-stop junction.
    """
    lanes = sum(1 for ln in edge.getLanes() if ln.getOutgoing()) or edge.getLaneNumber()
    per_lane = MINOR_LANE_CAP_VPH if edge.getType().replace("highway.", "") in MINOR_ROAD_TYPES else ENTRY_LANE_CAP_VPH
    if edge.getToNode().getType() in ("right_before_left", "allway_stop"):
        per_lane *= 0.5
    return lanes * per_lane


def fix_routes(net_path: Path, routes: Path, out: Path, seed: int = 0) -> dict:
    """Make sampled routes physically insertable on a network clipped at the study-area boundary.

    routeSampler matches counts but ignores entry capacity: e.g. it fed the whole M-30 flow through a
    1-lane slip road. Two repairs, both reported:
    (1) leading/trailing edges shorter than MIN_END_EDGE_M (roads cut just inside the boundary) are dropped;
    (2) each entry edge gets at most entry_capacity_vph over the period; excess vehicles start
        instead at the nearest boundary entry with spare capacity that reaches the same downstream edge,
        and vehicles with no such entry are removed (they could never be inserted) and counted.
    """
    import sumolib

    net = sumolib.net.readNet(str(net_path))
    tree = ET.parse(routes)
    vehs = [(v, v.find("route")) for v in tree.getroot().iter("vehicle")]
    hours = INTERVALS * 900 / 3600
    trimmed = 0
    for _v, r in vehs:
        es = r.get("edges").split()
        while len(es) > 2 and net.getEdge(es[0]).getLength() < MIN_END_EDGE_M:
            es.pop(0)
            trimmed += 1
        while len(es) > 2 and net.getEdge(es[-1]).getLength() < MIN_END_EDGE_M:
            es.pop()
            trimmed += 1
        r.set("edges", " ".join(es))

    def cap(e):
        return entry_capacity_vph(net.getEdge(e)) * hours

    entries = [e for e in net.getEdges() if e.getFromNode().getType() == "dead_end" and e.allows("passenger")
               and e.getLength() >= MIN_END_EDGE_M]
    load: dict[str, int] = {}
    for _v, r in vehs:
        first = r.get("edges").split()[0]
        load[first] = load.get(first, 0) + 1
    rng = np.random.default_rng(seed)
    moved = unplaced = 0
    path_cache: dict[tuple[str, str], list[str] | None] = {}
    for e in sorted(load, key=lambda x: -load[x]):
        excess = int(load[e] - cap(e))
        if excess <= 0:
            continue
        mine = [(v, r) for v, r in vehs if r.get("edges").split()[0] == e]
        for idx in rng.choice(len(mine), size=excess, replace=False):
            _v, r = mine[idx]
            es = r.get("edges").split()
            target = es[1] if len(es) > 1 else es[0]
            best = None
            for a in entries:
                if a.getID() == e or load.get(a.getID(), 0) + 1 > cap(a.getID()):
                    continue
                key = (a.getID(), target)
                if key not in path_cache:
                    p, _c = net.getShortestPath(a, net.getEdge(target))
                    path_cache[key] = [x.getID() for x in p] if p and len(p) <= 12 else None
                p = path_cache[key]
                if p and (best is None or len(p) < len(best)):
                    best = p
            if best is None:
                tree.getroot().remove(_v)
                load[e] -= 1
                unplaced += 1
                continue
            r.set("edges", " ".join(best + es[2:] if len(es) > 1 else best))
            load[e] -= 1
            load[best[0]] = load.get(best[0], 0) + 1
            moved += 1
    tree.write(out, encoding="utf-8", xml_declaration=True)
    over = sum(1 for k, n in load.items() if n > cap(k) * 1.0001)
    return {"vehicles": len(vehs), "trimmed_end_edges": trimmed, "moved_to_other_entry": moved,
            "removed_no_entry_capacity": unplaced, "entries_still_over_capacity": over}


# Deadlock guards for an OSM-imported network (documented SUMO options, same for every run):
# a vehicle blocked by another one standing inside a junction for 10 s may pass it, and drivers
# waiting to merge accept smaller gaps after 30 s instead of the default 180 s.
JUNCTION_OPTIONS = ["--ignore-junction-blocker", "10", "--time-to-impatience", "30", "--collision.action", "warn"]


def simulate(net: Path, routes: Path, out_dir: Path) -> Path:
    env = find_sumo()
    add = out_dir / "edgedata.add.xml"
    add.write_text('<additional><edgeData id="m" period="900" file="sim_edgedata.xml" excludeEmpty="true"/>'
                   '</additional>', encoding="utf-8")
    _run([env.binary("sumo"), "-n", net, "-r", routes, "-a", add, "-b", "0", "-e", str(INTERVALS * 900 + 900),
          "--time-to-teleport", "300", "--no-step-log", *JUNCTION_OPTIONS, "--log", "sumo.log",
          "--tripinfo-output", "tripinfo.xml", "--statistic-output", "stats.xml"], out_dir)
    return out_dir / "sim_edgedata.xml"


def teleport_hotspots(log_path: Path, top: int = 10) -> list[dict]:
    """Lanes where vehicles were teleported (stuck > 300 s), most frequent first."""
    import re
    from collections import Counter

    c: Counter = Counter()
    pat = re.compile(r"Teleporting vehicle '[^']*'; waited too long \(([^)]*)\), lane='([^']*)'")
    for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = pat.search(line)
        if m:
            c[(m.group(2), m.group(1))] += 1
    return [{"lane": k[0], "reason": k[1], "teleports": n} for k, n in c.most_common(top)]


def read_edgedata(path: Path) -> pd.DataFrame:
    rows = []
    for iv in ET.parse(path).getroot().iter("interval"):
        k = int(round(float(iv.get("begin")) / 900))
        for e in iv.iter("edge"):
            rows.append({"edge": e.get("id"), "k": k, "entered": float(e.get("entered", 0)),
                         "speed": float(e.get("speed", "nan"))})
    return pd.DataFrame(rows)


def evaluate(per_edge: pd.DataFrame, sim: pd.DataFrame, calib: list[str], hold: list[str]) -> pd.DataFrame:
    obs = per_edge[per_edge.k >= EVAL_FROM].groupby("edge")["count"].sum()
    mod = sim[(sim.k >= EVAL_FROM) & (sim.k < INTERVALS)].groupby("edge")["entered"].sum()
    df = pd.DataFrame({"observed_vph": obs}).join(mod.rename("simulated_vph")).fillna({"simulated_vph": 0.0})
    df["geh"] = geh(df.simulated_vph, df.observed_vph)
    df["set"] = np.where(df.index.isin(hold), "validation", np.where(df.index.isin(calib), "calibration", "other"))
    return df


def run(cfg: AppConfig, out_dir: Path, counts_path: Path, seed: int = 0) -> dict:
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    net = (cfg.network_dir(cfg.study_area.id) / "network.net.xml").resolve()
    detectors = pd.read_csv(cfg.network_dir(cfg.study_area.id) / "detectors.csv")
    counts = pd.read_parquet(counts_path)
    per_edge, calib, hold = targets(counts, detectors, seed)
    per_edge.to_csv(out_dir / "targets.csv", index=False)
    feas = feasibility(net, per_edge)
    feas.to_csv(out_dir / "feasibility.csv")
    bad = set(feas.index[~feas.feasible])
    calib = [e for e in calib if e not in bad]
    hold = [e for e in hold if e not in bad]
    write_edgedata(per_edge, calib, out_dir / "calibration_counts.xml")
    pool = route_pool(net, out_dir)
    routes = sample_routes(pool, out_dir / "calibration_counts.xml", out_dir)
    fixes = fix_routes(net, routes, out_dir / "calibrated_fixed.rou.xml", seed)
    sim = read_edgedata(simulate(net, out_dir / "calibrated_fixed.rou.xml", out_dir))
    ev = evaluate(per_edge, sim, calib, hold)
    ev.to_csv(out_dir / "geh_by_edge.csv")
    summ = {}
    for s in ("calibration", "validation"):
        g = ev[ev.set == s]
        summ[s] = {"edges": int(len(g)), "geh_lt5_share": float((g.geh < 5).mean()) if len(g) else None,
                   "geh_median": float(g.geh.median()) if len(g) else None,
                   "observed_total_vph": float(g.observed_vph.sum()), "simulated_total_vph": float(g.simulated_vph.sum()),
                   "r2": float(np.corrcoef(g.observed_vph, g.simulated_vph)[0, 1] ** 2) if len(g) > 2 else None}
    stats = ET.parse(out_dir / "stats.xml").getroot()
    veh = stats.find("vehicles")
    tele = stats.find("teleports")
    safety = stats.find("safety")
    summ["simulation"] = {"vehicles_loaded": int(veh.get("loaded")), "vehicles_inserted": int(veh.get("inserted")),
                          "vehicles_waiting_to_enter": int(veh.get("waiting")),
                          "teleports": int(tele.get("total")) if tele is not None else None,
                          "collisions": int(safety.get("collisions")) if safety is not None else None,
                          "teleport_hotspots": teleport_hotspots(out_dir / "sumo.log")}
    summ["route_fixes"] = fixes
    summ["excluded_infeasible"] = [{"edge": e, "observed_vph": round(r.observed_vph), "max_feasible_vph": round(r.max_feasible_vph)}
                                   for e, r in feas[~feas.feasible].iterrows()]
    (out_dir / "summary.json").write_text(json.dumps(summ, indent=2), encoding="utf-8")
    return summ
