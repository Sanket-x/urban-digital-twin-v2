"""Run one scenario in SUMO and collect results.

This is the core of the simulation-based digital twin: it couples the road
network, synthetic demand, incidents, interventions and measurements.

Each run writes to ``experiments/runs/<run_id>/``:

* ``scenario.json``      the validated scenario
* ``metrics.json``       metric set (see src/metrics/extract.py)
* ``trips.parquet``      per-vehicle trip records (SUMO tripinfo, with emissions)
* ``timeseries.parquet`` network state every 10 s (SUMO summary output)
* ``edge_states.parquet`` per-edge state aggregated to 60 s intervals
                         (sampled every 10 s through libsumo/TraCI), incl. CO2
* ``edge_counts.parquet`` vehicles entering each edge per 15 min (SUMO edgeData)
* ``events.json``        incident / intervention log
* ``sumo.log``           SUMO messages
* ``trajectories.parquet`` (optional) vehicle positions every 5 s, for the
                         animated map (x, y in network metres, speed)
* ``tls_states.parquet`` (optional) traffic-light signal states every 2 s

The run id is derived from the scenario content and the network file hash,
so identical scenarios reuse cached results (SUMO is deterministic for a
fixed seed). Version-2 scenarios (clock, mixed traffic, weather, new
disruptions, events, policies, emergency vehicle, max-pressure signals) also
hash every configuration value they depend on.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import time
import traceback
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from src.config import AppConfig
from src.data.demand import DemandSpec, ResolvedEvent, build_demand
from src.data.network import NET_FILE, file_sha256, network_graph
from src.metrics.extract import (compute_metrics, emission_metrics, parse_edgedata, parse_statistics,
                                 parse_summary, parse_tripinfo)
from src.simulation.backend import get_backend
from src.simulation.perf import disable_power_throttling
from src.simulation.routing import EdgeRouter
from src.simulation.scenario import Scenario, ScenarioError
from src.simulation.sumo_env import find_sumo

log = logging.getLogger(__name__)

CODE_VERSION = "1.0"          # bump when simulation semantics change (invalidates cache)
V2_VERSION = "2.0"            # semantics of the version-2 features (only hashed into v2 run ids)
SPECIAL_PLANS = ("max_pressure",)
OD_FILE = "demand_routes.csv"  # networks/<id>/: route table fitted to real counts (optional)
DAY_FILE = "traffic_day.json"  # networks/<id>/: measured hourly demand curve (optional)
MP_DEFAULTS = {"min_green": 10.0, "period": 5.0, "threshold": 2.0}


def is_special_plan(plan: str) -> bool:
    """Controllers implemented in code (no plan file): ``max_pressure`` and tuning variants
    ``max_pressure_g<min green>_p<period>_t<threshold>``."""
    return plan == "max_pressure" or plan.startswith("max_pressure_")


def max_pressure_params(cfg: AppConfig, plan: str) -> dict:
    """Controller settings: config ``signals.max_pressure`` (tuned on training seeds), overridden by the name."""
    import re

    p = dict(MP_DEFAULTS)
    p.update({k: float(v) for k, v in ((cfg.raw.get("signals") or {}).get("max_pressure") or {}).items()})
    for key, tok in (("min_green", "g"), ("period", "p"), ("threshold", "t")):
        m = re.search(rf"_{tok}(\d+(?:\.\d+)?)", plan)
        if m:
            p[key] = float(m.group(1))
    return p

ProgressFn = Callable[[float, float, dict], None]


@dataclass
class RunResult:
    run_id: str
    scenario: Scenario
    status: str                         # "ok" | "failed"
    output_dir: Path
    metrics: dict = field(default_factory=dict)
    error: str | None = None
    runtime_s: float = 0.0
    cached: bool = False
    backend: str = ""


# ---------------------------------------------------------------- helpers
def network_path(cfg: AppConfig, network_id: str) -> Path:
    p = cfg.network_dir(network_id) / NET_FILE
    if not p.exists():
        raise ScenarioError(f"Network '{network_id}' not found at {p}. Run scripts/build_network.py first.")
    return p


def signal_plan_path(cfg: AppConfig, network_id: str, plan: str) -> Path | None:
    if plan == "default" or is_special_plan(plan):
        return None
    p = cfg.network_dir(network_id) / "signal_plans" / f"{plan}.add.xml"
    if not p.exists():
        raise ScenarioError(f"Signal plan '{plan}' not found for network '{network_id}' ({p})")
    return p


def list_signal_plans(cfg: AppConfig, network_id: str) -> list[str]:
    d = cfg.network_dir(network_id) / "signal_plans"
    plans = sorted(p.name[: -len(".add.xml")] for p in d.glob("*.add.xml")) if d.exists() else []
    return ["default", *plans, *SPECIAL_PLANS]


def observed_demand(cfg: AppConfig, network_id: str) -> dict:
    """Demand files estimated from real counts for this network (empty for synthetic-demand networks).

    ``od``: route table (edges,weight) used instead of the random OD model; ``day``: measured
    hourly curve ({"weekday": [24], "weekend": [24]}, peak hour = 1) used by the diurnal profile.
    """
    d = cfg.network_dir(network_id)
    out: dict = {}
    od = d / OD_FILE
    if od.exists():
        out["od"] = od
        out["od_sha"] = file_sha256(od)[:12]
    day = d / DAY_FILE
    if day.exists():
        out["day"] = json.loads(day.read_text(encoding="utf-8"))
    return out


def demand_spec(cfg: AppConfig, sc: Scenario) -> DemandSpec:
    """Resolve a scenario's demand (including every configuration value it depends on)."""
    from src.data.pois import load_pois, resolve_poi_edges
    from src.simulation.vtypes import mix_shares, occupancy, tau_multiplier

    obs = observed_demand(cfg, sc.network_id)
    base = dict(vehicles_per_hour=sc.vehicles_per_hour, duration=sc.demand_duration, seed=sc.seed,
                profile=sc.demand_profile, fringe_factor=cfg.demand.fringe_factor,
                min_trip_distance=cfg.demand.min_trip_distance, peak_profile=cfg.demand.peak_profile)
    if "od" in obs:
        base.update(od_file=str(obs["od"]), od_sha=obs["od_sha"])
    if not sc.is_v2:
        return DemandSpec(**base)
    curve = ()
    if sc.demand_profile == "diurnal":
        if "day" in obs:
            curve = tuple(float(x) for x in obs["day"]["weekend" if sc.day_type == "weekend" else "weekday"])
        elif cfg.traffic_day is None:
            raise ScenarioError("the diurnal profile needs a traffic_day section in the configuration")
        else:
            curve = cfg.traffic_day.curve(sc.day_type)
    shares = () if sc.vehicle_mix == "car_only" else tuple(sorted(mix_shares(cfg.raw, sc.vehicle_mix).items()))
    events = ()
    if sc.events:
        pois = load_pois(cfg, sc.network_id)
        evs = []
        for ev in sc.events:
            groups = tuple(tuple(g) for g in resolve_poi_edges(pois, ev.poi))
            mix = sc.vehicle_mix if ev.mix == "default" else ev.mix
            ev_shares = (("car", 1.0),) if mix == "car_only" else tuple(sorted(mix_shares(cfg.raw, mix).items()))
            evs.append(ResolvedEvent(groups, float(ev.start), float(ev.end), int(ev.vehicles), ev.direction, ev_shares))
        events = tuple(evs)
    occ = occupancy(cfg.raw)
    pol = sc.policy
    return DemandSpec(**base, clock_start=sc.clock_start, day_curve=curve, shares=shares, weather=sc.weather,
                      tau_mult=tau_multiplier(sc.weather), events=events,
                      odd_even=pol.odd_even if pol else 0.0, bus_shift=pol.bus_shift if pol else 0.0,
                      truck_ban=pol.truck_ban if pol else None, car_occupancy=occ["car"],
                      bus_occupancy=occ["bus"])


def _v2_key(cfg: AppConfig, sc: Scenario) -> str:
    if not sc.is_v2 and not is_special_plan(sc.signal_plan):
        return ""
    from dataclasses import asdict

    from src.simulation.controllers import PREEMPTION_VERSION

    ctx = {"v": V2_VERSION, "demand": asdict(demand_spec(cfg, sc)),
           "signals": ({"yellow": cfg.signals.yellow, **max_pressure_params(cfg, sc.signal_plan)}
                       if is_special_plan(sc.signal_plan) else None)}
    if sc.emergency is not None:
        ctx["preemption"] = PREEMPTION_VERSION      # only emergency runs depend on the pre-emption logic
    return hashlib.sha256(json.dumps(ctx, sort_keys=True, default=list).encode()).hexdigest()[:12]


def run_id_for(cfg: AppConfig, sc: Scenario, extra_key: str = "") -> str:
    net_sha = file_sha256(network_path(cfg, sc.network_id))[:12]
    plan = signal_plan_path(cfg, sc.network_id, sc.signal_plan)
    plan_sha = file_sha256(plan)[:12] if plan else ""
    od_sha = observed_demand(cfg, sc.network_id).get("od_sha", "")      # "" for synthetic-demand networks
    return f"{sc.network_id}-{sc.key(extra=net_sha + plan_sha + CODE_VERSION + extra_key + _v2_key(cfg, sc) + od_sha)}"


def run_dir(cfg: AppConfig, run_id: str) -> Path:
    return cfg.paths.experiments_dir / "runs" / run_id


def load_cached(cfg: AppConfig, run_id: str) -> RunResult | None:
    d = run_dir(cfg, run_id)
    mpath = d / "metrics.json"
    if not mpath.exists():
        return None
    meta = json.loads(mpath.read_text(encoding="utf-8"))
    sc = Scenario.from_dict(json.loads((d / "scenario.json").read_text(encoding="utf-8")))
    return RunResult(run_id=run_id, scenario=sc, status="ok", output_dir=d, metrics=meta["metrics"],
                     runtime_s=meta.get("runtime_s", 0.0), cached=True, backend=meta.get("backend", ""))


def _compliant(seed: int, veh_id: str, share: float) -> bool:
    """Deterministic membership of a vehicle in the 'connected/compliant' fleet."""
    if share >= 1.0:
        return True
    h = zlib.crc32(f"{seed}:{veh_id}".encode()) / 0xFFFFFFFF
    return h < share


def _split_choice(seed: int, veh_id: str, shares: tuple[float, ...]) -> int | None:
    """Detour index assigned to a vehicle under the split response (None = not informed)."""
    h = zlib.crc32(f"split:{seed}:{veh_id}".encode()) / 0xFFFFFFFF
    acc = 0.0
    for k, s in enumerate(shares):
        acc += s
        if h < acc:
            return k
    return None


class EdgeStateAggregator:
    """Aggregate 10-s edge samples into fixed intervals (default 60 s)."""

    def __init__(self, edge_ids: list[str], lengths: np.ndarray, lanes: np.ndarray,
                 speed_limits: np.ndarray, interval: int):
        self.edge_ids = edge_ids
        self.lengths, self.lanes, self.speed_limits = lengths, lanes, speed_limits
        self.interval = interval
        self.records: list[pd.DataFrame] = []
        self._reset()
        self.last_speed = speed_limits.copy()
        self.last_veh = np.zeros(len(edge_ids))

    def _reset(self) -> None:
        n = len(self.edge_ids)
        self.veh_sum, self.halt_sum = np.zeros(n), np.zeros(n)
        self.speed_w = np.zeros(n)
        self.max_halt = np.zeros(n)
        self.co2_sum = np.zeros(n)
        self.nox_sum = np.zeros(n)
        self.samples = 0

    def add(self, veh: np.ndarray, halt: np.ndarray, speed: np.ndarray, co2: np.ndarray | None = None,
            nox: np.ndarray | None = None) -> None:
        self.veh_sum += veh
        self.halt_sum += halt
        self.speed_w += speed * veh
        self.max_halt = np.maximum(self.max_halt, halt)
        if co2 is not None:
            self.co2_sum += co2
        if nox is not None:
            self.nox_sum += nox
        self.samples += 1
        self.last_veh, self.last_speed = veh, speed

    def flush(self, t_end: float, closed_mask: np.ndarray) -> None:
        if self.samples == 0:
            return
        with np.errstate(invalid="ignore", divide="ignore"):
            mean_speed = np.where(self.veh_sum > 0, self.speed_w / self.veh_sum, np.nan)
        self.records.append(pd.DataFrame({
            "t": np.full(len(self.edge_ids), t_end, dtype=float),
            "edge": self.edge_ids,
            "mean_veh": self.veh_sum / self.samples,
            "mean_halt": self.halt_sum / self.samples,
            "max_halt": self.max_halt,
            "mean_speed": mean_speed,
            "closed": closed_mask.astype(bool),
            # CO2 rate sampled every sample_period, scaled to grams per interval (approximation)
            "co2_g": self.co2_sum / self.samples * self.interval / 1000.0,
            "nox_mg": self.nox_sum / self.samples * self.interval,
        }))
        self._reset()

    def current_travel_times(self) -> dict[str, float]:
        """Latest-sample travel time per occupied edge (length / mean speed)."""
        out = {}
        for i in np.nonzero(self.last_veh > 0)[0]:
            out[self.edge_ids[i]] = float(self.lengths[i] / max(self.last_speed[i], 0.5))
        return out

    def frame(self) -> pd.DataFrame:
        if not self.records:
            return pd.DataFrame(columns=["t", "edge", "mean_veh", "mean_halt", "max_halt", "mean_speed", "closed",
                                         "co2_g", "nox_mg"])
        return pd.concat(self.records, ignore_index=True)


# ------------------------------------------------------------------- run
TRAJ_PERIOD = 5          # s between recorded vehicle positions (animation)
TLS_PERIOD = 2           # s between recorded signal states (animation)
EDGEDATA_PERIOD = 900    # s per edge-count interval (SUMO edgeData)


def has_trajectories(out: Path) -> bool:
    return (Path(out) / "trajectories.parquet").exists()


def run_scenario(cfg: AppConfig, sc: Scenario, progress: ProgressFn | None = None,
                 force: bool = False, predictor=None, keep_xml: bool = False,
                 quiet: bool = True, record_trajectories: bool = False) -> RunResult:
    """Run ``sc`` (or return the cached result) and return a :class:`RunResult`.

    ``record_trajectories`` additionally stores vehicle positions and signal
    states for the animated map. Reading positions does not alter the
    simulation, so metrics are identical with or without it; a cached run that
    lacks trajectories is simply re-simulated when they are requested.
    """
    import sumolib

    net_path = network_path(cfg, sc.network_id)
    net = sumolib.net.readNet(str(net_path), withInternal=False, withPrograms=True)
    edge_objs = [e for e in net.getEdges() if e.getFunction() == ""]
    sc.validate({e.getID() for e in edge_objs}, {t.getID() for t in net.getTrafficLights()})
    if sc.incident is not None and sc.response.name == "predictive" and predictor is None:
        raise ScenarioError("The 'predictive' response requires a trained congestion model")
    extra = predictor.version if (predictor is not None and sc.response.name == "predictive") else ""
    rid = run_id_for(cfg, sc, extra)
    if not force:
        cached = load_cached(cfg, rid)
        if cached is not None and (not record_trajectories or has_trajectories(cached.output_dir)):
            cached.scenario = sc          # same spec; keep the caller's (display) name
            return cached

    out = run_dir(cfg, rid)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "scenario.json").write_text(json.dumps(sc.to_dict(), indent=2), encoding="utf-8")
    disable_power_throttling()            # Windows: keep simulation off throttled efficiency mode
    t_wall = time.perf_counter()
    backend, backend_name = get_backend()
    try:
        metrics, events = _simulate(cfg, sc, net, edge_objs, net_path, out, backend, progress, predictor, quiet,
                                    record_trajectories)
    except Exception as exc:  # report failure, keep logs for diagnosis
        err = f"{type(exc).__name__}: {exc}"
        log.error("Run %s failed: %s", rid, err)
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        try:
            backend.close()
        except Exception:
            pass
        return RunResult(rid, sc, "failed", out, error=err, runtime_s=time.perf_counter() - t_wall,
                         backend=backend_name)
    runtime = time.perf_counter() - t_wall
    metrics["runtime_s"] = round(runtime, 2)
    (out / "events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
    (out / "metrics.json").write_text(json.dumps({"run_id": rid, "metrics": metrics, "runtime_s": runtime,
                                                  "backend": backend_name}, indent=2), encoding="utf-8")
    if not keep_xml:
        for f in ("tripinfo.xml", "summary.xml", "edgedata.xml"):
            (out / f).unlink(missing_ok=True)
    return RunResult(rid, sc, "ok", out, metrics=metrics, runtime_s=runtime, backend=backend_name)


def _geo_frame(net, edge_objs) -> pd.DataFrame:
    """Edge polylines in lon/lat (used to find detours for the split response)."""
    rows = []
    for e in edge_objs:
        pts = [net.convertXY2LonLat(x, y) for x, y in e.getShape()] if net.hasGeoProj() else list(e.getShape())
        rows.append({"edge": e.getID(), "lon": [p[0] for p in pts], "lat": [p[1] for p in pts],
                     "length": e.getLength()})
    return pd.DataFrame(rows)


def _simulate(cfg, sc: Scenario, net, edge_objs, net_path: Path, out: Path, ts, progress, predictor, quiet=True,
              record_trajectories: bool = False):
    from src.simulation.controllers import EMERGENCY_ID, EmergencyVehicle, MaxPressureController
    from src.simulation.vtypes import SUBLANE_RESOLUTION, TYPE_CODES, type_of

    sim = cfg.simulation
    timing = {}
    t_phase = time.perf_counter()
    spec = demand_spec(cfg, sc)
    routes, demand_info = build_demand(net_path, spec, cfg.paths.synthetic_dir / sc.network_id)
    demand = pd.DataFrame([(v.get("id"), float(v.get("depart"))) for v in ET.parse(routes).getroot().iter("vehicle")],
                          columns=["id", "depart"])
    plan = signal_plan_path(cfg, sc.network_id, sc.signal_plan)
    meandata = out / "edgedata.add.xml"
    meandata.write_text(f'<additional><edgeData id="counts" period="{EDGEDATA_PERIOD}" file="edgedata.xml" '
                        f'excludeEmpty="true"/></additional>', encoding="utf-8")

    sumo = find_sumo()
    cmd = [str(sumo.binary("sumo")), "--net-file", str(net_path), "--route-files", str(routes),
           "--begin", "0", "--end", str(sc.max_duration), "--step-length", str(sim.step_length),
           "--seed", str(sc.seed), "--time-to-teleport", str(sim.time_to_teleport),
           "--tripinfo-output", str(out / "tripinfo.xml"), "--tripinfo-output.write-unfinished",
           "--summary-output", str(out / "summary.xml"), "--statistic-output", str(out / "statistics.xml"),
           "--no-step-log", "--log", str(out / "sumo.log"), "--error-log", str(out / "warnings.log"),
           "--ignore-route-errors",
           "--duration-log.disable",
           # emission outputs only; verified not to change vehicle dynamics (tests/test_features_v2.py)
           "--device.emissions.probability", "1"]
    adds = [str(meandata)] + ([str(plan)] if plan else [])
    if sc.emergency is not None:
        from src.simulation.vtypes import vtype_attrs

        amb_attrs = vtype_attrs("ambulance", sc.weather)
        root = ET.Element("additional")
        ET.SubElement(root, "vType", amb_attrs)
        ET.ElementTree(root).write(out / "ambulance.add.xml", encoding="utf-8", xml_declaration=True)
        adds.append(str(out / "ambulance.add.xml"))
    cmd += ["--additional-files", ",".join(adds)]
    if sc.vehicle_mix != "car_only":
        cmd += ["--lateral-resolution", str(SUBLANE_RESOLUTION)]
    if quiet:
        cmd.append("--no-warnings")       # teleports are still counted in statistics.xml
    timing["t_demand_s"] = time.perf_counter() - t_phase
    t_phase = time.perf_counter()
    ts.start(cmd)
    timing["t_start_s"] = time.perf_counter() - t_phase

    # ---- static data -----------------------------------------------------
    edge_ids = [e.getID() for e in edge_objs]
    eidx = {e: i for i, e in enumerate(edge_ids)}
    lengths = np.array([e.getLength() for e in edge_objs])
    lanes = np.array([e.getLaneNumber() for e in edge_objs])
    limits = np.array([e.getSpeed() for e in edge_objs])
    agg = EdgeStateAggregator(edge_ids, lengths, lanes, limits, sim.edgedata_period)
    router = EdgeRouter(network_graph(net))
    inc, resp = sc.incident, sc.response
    incidents = sc.incidents
    lane_ids = {e.getID(): [ln.getID() for ln in e.getLanes()] for e in edge_objs}
    lane_speed = {ln.getID(): ln.getSpeed() for e in edge_objs for ln in e.getLanes()}

    closed: set[str] = set()
    closed_mask = np.zeros(len(edge_ids), dtype=bool)
    approach: set[str] = set()
    events: list[dict] = []
    stranded, reroutes, dyn_rounds = 0, 0, 0
    informed = resp.name in ("broadcast", "dynamic", "predictive", "split")
    dynamic = resp.name in ("dynamic", "predictive")
    next_sample = float(sim.sample_period)
    next_flush = float(sim.edgedata_period)
    next_reroute = None
    next_progress = 0.0
    split_detours: list[list[str]] = []

    # per-incident state
    active = [False] * len(incidents)
    finished = [False] * len(incidents)
    saved: list[dict] = [{} for _ in incidents]          # lane permissions / speeds / programs
    cost_override: dict[int, dict[str, float]] = {}

    def reroute(vid: str, use_free_flow: bool, on_approach: bool = False) -> bool:
        nonlocal stranded, reroutes
        route = ts.vehicle.getRoute(vid)
        idx = max(ts.vehicle.getRouteIndex(vid), 0)
        remaining = route[idx:]
        if not closed.intersection(remaining[1:]):
            return False
        if ts.vehicle.getRoadID(vid).startswith(":"):
            return False                       # on a junction; retry later
        if resp.name == "split" and not on_approach and split_detours:
            k = _split_choice(sc.seed, vid, resp.split)
            if k is None:
                return False                   # not informed: discovers the closure on arrival
            if k < len(split_detours):
                path = _splice_detour(router, list(remaining), split_detours[k])
                if path is not None:
                    ts.vehicle.setRoute(vid, path)
                    reroutes += 1
                    return True
        path = router.shortest_path(remaining[0], remaining[-1], use_free_flow=use_free_flow)
        if path is None:
            if on_approach:                    # destination unreachable: driver abandons trip
                ts.vehicle.remove(vid)
                stranded += 1
            return False
        ts.vehicle.setRoute(vid, path)
        reroutes += 1
        return True

    def recompute_closed() -> None:
        nonlocal closed, approach, closed_mask
        closed = set()
        for k, i in enumerate(incidents):
            if active[k] and (i.kind == "closure" or (i.kind == "lane_closure" and saved[k].get("full"))):
                closed |= set(saved[k].get("full_edges", i.edges))
        router.set_closed(closed)
        approach = {p for e in closed for p in router.g.predecessors(e) if p not in closed}
        closed_mask = np.zeros(len(edge_ids), dtype=bool)
        for e in closed:
            closed_mask[eidx[e]] = True

    def apply_costs() -> None:
        merged: dict[str, float] = {}
        for k, overrides in cost_override.items():
            if active[k]:
                for e, tt in overrides.items():
                    merged[e] = max(merged.get(e, 0.0), tt)
        if merged:
            router.set_costs(merged)

    def activate(k: int, t: float) -> None:
        nonlocal next_reroute, split_detours
        i = incidents[k]
        primary = inc is not None and k == 0
        st = saved[k]
        if i.kind == "closure":
            for e in i.edges:
                for ln in lane_ids[e]:
                    st.setdefault("perm", {})[ln] = list(ts.lane.getAllowed(ln))
                    ts.lane.setAllowed(ln, ["authority"])       # closed for all private traffic
            active[k] = True
            recompute_closed()
            if primary and resp.name == "split":
                from src.simulation.detours import detour_routes

                split_detours = detour_routes(router, _geo_frame(net, edge_objs), list(i.edges),
                                              k=max(len(resp.split), 1))
            n = 0
            if primary and informed:
                for vid in ts.vehicle.getIDList():
                    n += reroute(vid, use_free_flow=True)
            if primary and dynamic:
                next_reroute = t + resp.period
            ev = {"t": t, "event": "closure_start", "edges": sorted(i.edges), "rerouted": n}
            if split_detours:
                ev["detours"] = [d for d in split_detours]
            events.append(ev)
            return
        if i.kind == "lane_closure":
            full_edges, overrides = [], {}
            for e in i.edges:
                lns = lane_ids[e]
                n_close = min(i.lanes, len(lns))
                if n_close >= len(lns):
                    full_edges.append(e)
                for ln in lns[:n_close]:
                    st.setdefault("perm", {})[ln] = list(ts.lane.getAllowed(ln))
                    ts.lane.setAllowed(ln, ["authority"])
                if i.speed is not None:
                    for ln in lns[n_close:]:
                        st.setdefault("speed", {})[ln] = lane_speed[ln]
                        ts.lane.setMaxSpeed(ln, min(i.speed, lane_speed[ln]))
                open_lanes = max(len(lns) - n_close, 1)
                v = min(i.speed or limits[eidx[e]], limits[eidx[e]])
                overrides[e] = lengths[eidx[e]] / max(v, 0.5) * len(lns) / open_lanes
            st["full"], st["full_edges"] = bool(full_edges), full_edges
            cost_override[k] = overrides
            active[k] = True
            recompute_closed()
            apply_costs()
            events.append({"t": t, "event": "lane_closure_start", "edges": sorted(i.edges), "lanes": i.lanes,
                           "speed": i.speed})
        elif i.kind == "slowdown":
            overrides = {}
            for e in i.edges:
                for ln in lane_ids[e]:
                    st.setdefault("speed", {})[ln] = lane_speed[ln]
                    ts.lane.setMaxSpeed(ln, min(i.speed, lane_speed[ln]))
                overrides[e] = lengths[eidx[e]] / max(min(i.speed, limits[eidx[e]]), 0.5)
            cost_override[k] = overrides
            active[k] = True
            apply_costs()
            events.append({"t": t, "event": "slowdown_start", "edges": sorted(i.edges), "speed": i.speed})
        elif i.kind == "signal_failure":
            for tl in i.tls:
                if mp is not None:
                    mp.suspend(tl)
                st.setdefault("program", {})[tl] = ts.trafficlight.getProgram(tl)
                ts.trafficlight.setProgram(tl, "off")
            active[k] = True
            events.append({"t": t, "event": "signal_failure_start", "tls": sorted(i.tls)})
        if primary and dynamic:
            next_reroute = t + resp.period

    def deactivate(k: int, t: float) -> None:
        i = incidents[k]
        st = saved[k]
        for ln, perm in st.get("perm", {}).items():
            ts.lane.setAllowed(ln, perm)
        for ln, v in st.get("speed", {}).items():
            ts.lane.setMaxSpeed(ln, v)
        for tl, prog in st.get("program", {}).items():
            if mp is not None and tl in mp.tls:
                mp.resume(tl)                  # the controller sets the signal state itself
            else:
                ts.trafficlight.setProgram(tl, prog)
        active[k] = False
        if k in cost_override:
            router.reset_costs()
            apply_costs()
        if i.kind in ("closure", "lane_closure"):
            recompute_closed()
        events.append({"t": t, "event": f"{i.kind}_end" if i.kind != "closure" else "closure_end",
                       "edges": sorted(i.edges)} if i.kind != "signal_failure" else
                      {"t": t, "event": "signal_failure_end", "tls": sorted(i.tls)})

    def dynamic_round(t: float) -> int:
        nonlocal reroutes
        if resp.name == "predictive" and predictor is not None:
            router.set_costs(predictor.predict_travel_times(agg, router, t))
        changed = 0
        for vid in ts.vehicle.getIDList():
            if not _compliant(sc.seed, vid, resp.compliance):
                continue
            if ts.vehicle.getRoadID(vid).startswith(":"):
                continue
            route = ts.vehicle.getRoute(vid)
            idx = max(ts.vehicle.getRouteIndex(vid), 0)
            remaining = route[idx:]
            if len(remaining) < 3:
                continue
            new = router.shortest_path(remaining[0], remaining[-1], use_free_flow=False)
            if not new or new == list(remaining):
                continue
            old_cost = router.path_cost(list(remaining))
            if router.path_cost(new) < old_cost * (1.0 - resp.min_gain):
                ts.vehicle.setRoute(vid, new)
                changed += 1
        reroutes += changed
        return changed

    # ---- controllers -----------------------------------------------------
    mp = None
    if is_special_plan(sc.signal_plan):
        mpp = max_pressure_params(cfg, sc.signal_plan)
        mp = MaxPressureController(ts, ts.trafficlight.getIDList(), mpp["min_green"], cfg.signals.yellow,
                                   period=mpp["period"], threshold=mpp["threshold"])
    amb = None
    if sc.emergency is not None:
        hooks = (mp.suspend, mp.resume) if mp is not None else None
        amb = EmergencyVehicle(ts, sc.emergency, router, hooks)

    traj_rows: list[tuple] = []
    tls_rows: list[tuple] = []
    veh_codes: dict[str, int] = {}
    tls_ids = list(ts.trafficlight.getIDList()) if record_trajectories else []
    next_traj = 0.0
    t = 0.0
    t_phase = time.perf_counter()
    try:
        while True:
            ts.simulationStep()
            t = ts.simulation.getTime()

            for k, i in enumerate(incidents):
                if not active[k] and not finished[k] and i.active(t) and t >= i.start:
                    activate(k, t)
                elif active[k] and i.end is not None and t >= i.end:
                    deactivate(k, t)
                    finished[k] = True
            primary_active = inc is not None and active[0]
            if closed:
                if informed and primary_active:
                    for vid in ts.simulation.getDepartedIDList():
                        reroute(vid, use_free_flow=(resp.name in ("broadcast", "split")))
                for e in approach:          # last-resort detour when reaching the closure
                    for vid in ts.edge.getLastStepVehicleIDs(e):
                        reroute(vid, use_free_flow=not dynamic, on_approach=True)

            if mp is not None:
                mp.step(sim.step_length)
            if amb is not None:
                amb.step(t)

            if t >= next_sample:
                veh = np.fromiter((ts.edge.getLastStepVehicleNumber(e) for e in edge_ids), float, len(edge_ids))
                halt = np.fromiter((ts.edge.getLastStepHaltingNumber(e) for e in edge_ids), float, len(edge_ids))
                spd = np.fromiter((ts.edge.getLastStepMeanSpeed(e) for e in edge_ids), float, len(edge_ids))
                co2 = np.fromiter((ts.edge.getCO2Emission(e) for e in edge_ids), float, len(edge_ids))
                nox = np.fromiter((ts.edge.getNOxEmission(e) for e in edge_ids), float, len(edge_ids))
                agg.add(veh, halt, spd, co2, nox)
                if dynamic and primary_active:
                    router.update_costs(agg.current_travel_times())
                next_sample += sim.sample_period
            if t >= next_flush:
                agg.flush(t, closed_mask)
                next_flush += sim.edgedata_period

            if dynamic and next_reroute is not None and t >= next_reroute:
                if primary_active or (inc.end is not None and t < inc.end + resp.period):
                    n = dynamic_round(t)
                    dyn_rounds += 1
                    if n:
                        events.append({"t": t, "event": "dynamic_reroute", "vehicles": n})
                next_reroute += resp.period

            if record_trajectories and t >= next_traj:
                for vid in ts.vehicle.getIDList():
                    x, y = ts.vehicle.getPosition(vid)
                    code = veh_codes.setdefault(vid, len(veh_codes))
                    traj_rows.append((code, t, x, y, ts.vehicle.getSpeed(vid)))
                next_traj += TRAJ_PERIOD
            if record_trajectories and int(t) % TLS_PERIOD == 0:
                for tl in tls_ids:
                    tls_rows.append((tl, t, ts.trafficlight.getRedYellowGreenState(tl)))

            if progress is not None and t >= next_progress:
                progress(t, float(sc.max_duration), {"running": ts.vehicle.getIDCount()})
                next_progress += 60.0
            if t >= sc.max_duration or (t >= sc.demand_duration and ts.simulation.getMinExpectedNumber() == 0
                                        and (amb is None or amb.done)):
                break
    finally:
        try:
            ts.close()
        except Exception:
            pass
    agg.flush(t, closed_mask)
    if closed:
        events.append({"t": t, "event": "run_end_closure_active", "edges": sorted(closed)})
    if amb is not None:
        events += amb.events
    timing["t_loop_s"] = time.perf_counter() - t_phase
    t_phase = time.perf_counter()

    trips_all = parse_tripinfo(out / "tripinfo.xml")
    trips = trips_all[trips_all["id"] != EMERGENCY_ID].reset_index(drop=True)
    summary = parse_summary(out / "summary.xml")
    stats = parse_statistics(out / "statistics.xml")
    edge_states = agg.frame()
    metrics = compute_metrics(trips, summary, stats, edge_states, loaded=len(demand), demand=demand,
                              demand_duration=sc.demand_duration, end_time=t, stranded=stranded)
    metrics.update({"reroutes": reroutes, "dynamic_rounds": dyn_rounds,
                    "demand_trips_dropped": int(demand_info.get("dropped") or 0)})
    metrics.update(emission_metrics(trips))
    if sc.is_v2:
        gen = demand_info.get("generation") or {}
        for ty, n in (gen.get("by_type") or {}).items():
            metrics[f"demand_{ty}"] = int(n)
        for k in ("event_trips", "odd_even_removed", "bus_shift_cars", "bus_shift_buses", "truck_delayed",
                  "truck_dropped"):
            if gen.get(k):
                metrics[f"demand_{k}"] = int(gen[k])
    if mp is not None:
        metrics.update(mp.summary())
    if amb is not None:
        metrics.update(_ambulance_metrics(trips_all, amb, router))
    trips_all.to_parquet(out / "trips.parquet", index=False)
    summary.iloc[::10].to_parquet(out / "timeseries.parquet", index=False)
    edge_states.to_parquet(out / "edge_states.parquet", index=False)
    if (out / "edgedata.xml").exists():
        parse_edgedata(out / "edgedata.xml").to_parquet(out / "edge_counts.parquet", index=False)
    if record_trajectories:
        tr = pd.DataFrame(traj_rows, columns=["veh", "t", "x", "y", "speed"]).astype(
            {"veh": "int32", "t": "float32", "x": "float32", "y": "float32", "speed": "float32"})
        tr.to_parquet(out / "trajectories.parquet", index=False)
        ids = list(veh_codes.keys())
        pd.DataFrame({"veh": list(veh_codes.values()), "id": ids,
                      "vtype": [TYPE_CODES.get(type_of(v), 0) for v in ids]}).to_parquet(
            out / "vehicle_ids.parquet", index=False)
        pd.DataFrame(tls_rows, columns=["tls", "t", "state"]).to_parquet(out / "tls_states.parquet", index=False)
    timing["t_outputs_s"] = time.perf_counter() - t_phase
    metrics.update({k: round(v, 3) for k, v in timing.items()})
    return metrics, events


def _splice_detour(router: EdgeRouter, remaining: list[str], detour: list[str]) -> list[str] | None:
    """Route that follows ``detour`` (start/end edges are on the old route or reached by shortest path)."""
    start, end = detour[0], detour[-1]
    if start in remaining:
        head = remaining[: remaining.index(start)]
    else:
        lead = router.shortest_path(remaining[0], start, use_free_flow=True)
        if lead is None:
            return None
        head = lead[:-1]
    if end in remaining and remaining.index(end) > (remaining.index(start) if start in remaining else -1):
        tail = remaining[remaining.index(end) + 1:]
    else:
        rest = router.shortest_path(end, remaining[-1], use_free_flow=True)
        if rest is None:
            return None
        tail = rest[1:]
    path = head + list(detour) + tail
    if router.closed.intersection(path):
        return None
    return path


def _ambulance_metrics(trips: pd.DataFrame, amb, router: EdgeRouter) -> dict:
    from src.simulation.controllers import EMERGENCY_ID

    row = trips[trips["id"] == EMERGENCY_ID]
    out = {"ambulance_preemptions": int(amb.preemptions)}
    if amb.route:
        out["ambulance_free_flow_s"] = float(router.path_cost(amb.route, use_free_flow=True)
                                             + router.free_flow[router.index[amb.route[0]]])
        out["ambulance_route_m"] = float(sum(router.g.nodes[e]["length"] for e in amb.route))
    if len(row):
        r = row.iloc[0]
        out.update({"ambulance_travel_time_s": float(r["duration"]) if r["duration"] >= 0 else None,
                    "ambulance_time_loss_s": float(r["timeLoss"]), "ambulance_waiting_s": float(r["waitingTime"]),
                    "ambulance_arrived": bool(r["finished"])})
    return out
