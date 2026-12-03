"""Version-2 API (mounted by src/api/server.py).

Everything here is computed from the real backend: the SUMO network, stored
runs, the synthetic demand files and new simulations started as background
jobs. Endpoints:

* ``GET  /api/v2/config``                  packages, mixes, weather presets, POIs, presets
* ``GET  /api/networks/{id}/pois|buildings`` points of interest and 3D building footprints
* ``GET  /api/analysis/detours``            Detour Advisor: top-k detours with peak-hour load
* ``POST /api/analysis/detour-study``       "what if everyone takes the detour?" + smart split
* ``POST /api/analysis/workzone``           Work Zone Planner (affected people, options)
* ``GET  /api/analysis/departure``          "When should I leave?" (time-dependent routing)
* ``POST /api/control/incident``            Control Room: options simulated in parallel, ranked
* ``GET  /api/control/playbook``            pre-computed incident playbook (experiment E10)
* ``GET  /api/report/{run_id}``             AI incident report (rule-based text over measured numbers)
* ``POST /api/calibration/geh``             compare field counts with a run (GEH statistic)
* ``POST /api/networks/build``              build a new twin from an OpenStreetMap box
"""
from __future__ import annotations

import functools
import heapq
import json
import math
import os
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.api.models import DisruptionIn, to_incident
from src.simulation.scenario import Emergency, Incident, Response, Scenario, ScenarioError


class _Core:
    """Lazy access to src.api.server (which imports this module at its end)."""

    def __getattr__(self, name):
        import src.api.server as server

        return getattr(server, name)


core = _Core()
router = APIRouter(prefix="/api")

VEHICLE_LABELS = {"car": "Car", "two_wheeler": "Two-wheeler", "auto": "Auto-rickshaw", "bus": "Bus",
                  "truck": "Truck / LCV", "ambulance": "Ambulance"}
DISRUPTIONS = [
    {"id": "closure", "label": "Road closure", "desc": "All lanes closed (e.g. repair, protest, collapse)"},
    {"id": "lane_closure", "label": "Lane closure / work zone", "desc": "Some lanes closed, optional speed limit"},
    {"id": "accident", "label": "Accident", "desc": "One or more lanes blocked; passing traffic slows to 20 km/h (assumed)"},
    {"id": "waterlogging", "label": "Waterlogging", "desc": "Flooded stretch: crawl speed (default 10 km/h, assumed)"},
    {"id": "vip", "label": "VIP movement", "desc": "Every road on a route held closed for the convoy window"},
    {"id": "signal_failure", "label": "Signal failure", "desc": "Signals switch off; junction runs unsignalised"},
]


def _hour_s(clock_start: float, hour: float) -> int:
    """Seconds from a run's clock start to a clock hour (same day or the next)."""
    return int(((hour - clock_start) % 24) * 3600)


# ------------------------------------------------------------------- config
@router.get("/v2/config")
def v2_config(network_id: str | None = None) -> dict:
    from src.api.realdata import demand_settings
    from src.data.pois import load_pois
    from src.simulation.runner import list_signal_plans
    from src.simulation.vtypes import VTYPES, WEATHER, mix_shares, occupancy, weather_calibration

    nid = network_id or core.CFG.study_area.id
    core.net_path(nid)
    dem = demand_settings(nid, core.CFG)
    td = core.CFG.traffic_day
    packages = []
    if td is not None:
        for p in td.packages:
            clock, dd, maxd = core.package_window(p.id)
            packages.append({"id": p.id, "label": p.label, "start": p.start, "hours": p.hours,
                             "clock_start": clock, "demand_duration": dd, "max_duration": maxd})
    mixes = {"car_only": {"car": 1.0}}
    for k in (core.CFG.raw.get("vehicle_mix") or {}):
        mixes[k] = mix_shares(core.CFG.raw, k)
    cal = weather_calibration()
    pois = load_pois(core.CFG, nid)
    has_model = (core.CFG.models_dir_for(nid) / "congestion_model.joblib").exists()
    return core._clean({
        "network_id": nid, "demand_source": dem["source"],
        "traffic_day": None if td is None else {"weekday": dem["weekday"], "weekend": dem["weekend"],
                                                "peak_vph": dem["peak_vph"], "warmup_min": td.warmup_min,
                                                "packages": packages},
        "mixes": mixes,
        "vehicle_types": {k: {"label": VEHICLE_LABELS[k], "vclass": v["vClass"], "length": float(v["length"]),
                              "color": [int(c) for c in v["color"].split(",")]} for k, v in VTYPES.items()},
        "occupancy": occupancy(core.CFG.raw),
        "weather": [{"id": w.id, "label": w.label, "speed_reduction": w.speed_reduction,
                     "capacity_reduction": w.capacity_reduction, "source": w.source,
                     "tau_multiplier": (cal.get(w.id) or {}).get("tau_multiplier", 1.0)} for w in WEATHER.values()],
        "disruptions": DISRUPTIONS,
        "pois": pois,
        "event_presets": _event_presets(pois, india=dem["source"] != "observed"),
        "signal_plans": [p for p in list_signal_plans(core.CFG, nid) if not p.startswith("_")],
        "responses": [
            {"id": "none", "label": "No response", "desc": "Drivers discover the closure on arrival and detour"},
            {"id": "broadcast", "label": "Broadcast", "desc": "All affected vehicles rerouted at closure time"},
            {"id": "dynamic", "label": "Congestion-aware", "desc": "Share of vehicles rerouted periodically on measured travel times"},
            {"id": "predictive", "label": "ML-predictive",
             "desc": ("Like congestion-aware, using ML forecasts" if has_model
                      else "Not available here yet: no forecasting model trained for this city"),
             "disabled": not has_model},
            {"id": "split", "label": "Smart split", "desc": "Affected drivers split over the best detours in set shares"},
        ],
        "baseline_modes": list(core.BASELINE_MODES),
        "assumptions": _observed_assumptions(dem["observed"]) if dem["observed"] else [
            "All traffic is SYNTHETIC (no public counts exist for the study area).",
            "The 24-hour curve and the vehicle mix are assumed placeholders until field counts are collected.",
            "Weather effects use published US freeway factors (HCM 2010, FHWA) applied to urban roads.",
            "Emissions use European HBEFA classes as proxies for Indian vehicles; totals are indicative.",
            "Persons per vehicle are assumed values for 'people affected' estimates.",
        ],
    })


def _observed_assumptions(obs: dict) -> list[str]:
    val = (obs.get("calibration") or {}).get("validation") or {}
    share = val.get("geh_lt5_share")
    if obs.get("calibrated"):
        status = "Calibrated: GEH < 5 on at least 85 % of held-out detectors."
    elif share is not None:
        status = (f"Calibration NOT yet passed: GEH < 5 on {share:.0%} of held-out detectors (target 85 %); "
                  "treat simulated volumes as indicative.")
    else:
        status = "Calibration status unknown."
    return [
        "Demand is estimated from real detector counts (Ayuntamiento de Madrid open data, CC BY 4.0): "
        "OD pairs fitted to weekday 07:30-09:00 counts with SUMO routeSampler.",
        "The 24-hour curve is measured (mean detector counts per hour, April-September 2026).",
        status,
        "Signal timings are generated by SUMO from OpenStreetMap signal locations, not the city's real plans.",
        "Weather effects use published US freeway factors (HCM 2010, FHWA) applied to urban roads.",
        "Persons per vehicle are assumed values for 'people affected' estimates.",
    ]


def _event_presets(pois: list[dict], india: bool = True) -> list[dict]:
    """Illustrative (hypothetical) demand events built on real points of interest."""
    ids = {p["id"] for p in pois}
    kinds = {p["kind"] for p in pois}
    n = {k: sum(p["kind"] == k for p in pois) for k in kinds}
    out = []
    if "expo_india_expo_mart" in ids:
        out.append({"id": "expo", "label": "Trade fair at India Expo Mart", "icon": "expo",
                    "desc": "Visitors arrive 10:00-12:00 and leave 17:00-19:00 (illustrative volumes)",
                    "events": [{"poi": "expo_india_expo_mart", "from_hour": 10, "to_hour": 12, "vehicles": 1500, "direction": "to"},
                               {"poi": "expo_india_expo_mart", "from_hour": 17, "to_hour": 19, "vehicles": 1500, "direction": "from"}]})
    if kinds & {"school", "college"}:
        out.append({"id": "school_rush", "label": "School & college rush", "icon": "school",
                    "desc": "Drop-offs 07:00-08:30, pick-ups 13:30-15:00 (illustrative volumes)",
                    "events": [{"poi": "category:school,college", "from_hour": 7, "to_hour": 8.5, "vehicles": 500, "direction": "to"},
                               {"poi": "category:school,college", "from_hour": 13.5, "to_hour": 15, "vehicles": 500, "direction": "from"}]})
    if "metro" in kinds:
        how = "autos and two-wheelers" if india else "taxis and lifts"
        out.append({"id": "metro_disruption", "label": "Metro (Aqua Line) suspended" if india else "Metro line suspended",
                    "icon": "metro",
                    "desc": f"Stranded riders take {how} from the {n['metro']} stations for 1 h (illustrative)",
                    "events": [{"poi": "category:metro", "from_hour": None, "to_hour": None, "duration_h": 1,
                                "vehicles": 1200, "direction": "from", "mix": "feeder" if india else "default"}]})
    if "hospital" in kinds:
        out.append({"id": "hospital_visits", "label": "Hospital visiting hours", "icon": "hospital",
                    "desc": f"Visitors to the {n['hospital']} hospitals 16:00-18:00 (illustrative)",
                    "events": [{"poi": "category:hospital", "from_hour": 16, "to_hour": 18, "vehicles": 300, "direction": "both"}]})
    return out


@router.get("/networks/{network_id}/pois")
def pois(network_id: str) -> dict:
    from src.data.pois import load_pois

    core.net_path(network_id)
    return {"pois": load_pois(core.CFG, network_id)}


@router.get("/networks/{network_id}/buildings")
def buildings(network_id: str):
    from fastapi.responses import Response as RawResponse

    core.net_path(network_id)
    p = core.CFG.network_dir(network_id) / "buildings.geojson"
    if not p.exists():
        return {"type": "FeatureCollection", "features": []}
    return RawResponse(content=p.read_bytes(), media_type="application/json")


@router.get("/networks/{network_id}/map-context")
def map_context(network_id: str):
    from fastapi.responses import FileResponse

    core.net_path(network_id)
    path = core.CFG.network_dir(network_id) / "map_context.json"
    if not path.is_file():
        return None
    return FileResponse(path, media_type="application/json")


@router.get("/networks/{network_id}/context-buildings")
def context_buildings(network_id: str):
    from fastapi.responses import FileResponse

    core.net_path(network_id)
    path = core.CFG.network_dir(network_id) / "context_buildings.geojson"
    if not path.is_file():
        return {"type": "FeatureCollection", "features": []}
    return FileResponse(path, media_type="application/json")


def _demand_note(network_id: str | None) -> str:
    """How the demand of a network was made, for notes and reports."""
    from src.api.realdata import observed_demand

    if observed_demand(network_id or core.CFG.study_area.id):
        return "demand estimated from real detector counts, not yet calibrated"
    return "synthetic demand"


# --------------------------------------------------------------- reference
@functools.lru_cache(maxsize=8)
def _reference_run(network_id: str, mix: str = "car_only") -> str | None:
    """A stored no-incident peak run used as the 'typical peak hour' reference."""
    df = core.registry().runs_with_metrics(network_id)
    if df.empty:
        return None
    df = df[(df["status"] == "ok") & df["incident_edges"].isna() & (df["signal_plan"] == "default")]
    if mix == "car_only":
        peak = df[(df["vehicles_per_hour"] == core.city_demand(network_id)["levels"]["peak"])
                  & (df["demand_profile"] == "peaked")]
        pref = peak[peak["name"].str.startswith("Showcase", na=False)]
        pick = pref if len(pref) else peak
    else:
        pick = df[df["scenario_json"].str.contains(f'"vehicle_mix": "{mix}"', regex=False, na=False)]
    if pick.empty:
        return None
    for rid, out in zip(pick["run_id"], pick["output_dir"]):
        if (Path(out) / "edge_states.parquet").exists():
            return rid
    return None


@functools.lru_cache(maxsize=8)
def _edge_profile(run_id: str, t0: float = 1200, t1: float = 3000) -> pd.DataFrame:
    """Per-edge vehicle-weighted relative speed, mean halting and flow over [t0, t1]."""
    es = pd.read_parquet(core.run_folder(run_id) / "edge_states.parquet")
    sc = core.read_json(core.run_folder(run_id) / "scenario.json")
    geo = core._geometry_df(sc["network_id"]).set_index("edge")
    w = es[(es["t"] > t0) & (es["t"] <= t1)]
    g = w.groupby("edge")
    veh = g["mean_veh"].mean()
    sp = (w["mean_speed"].fillna(0) * w["mean_veh"]).groupby(w["edge"]).sum() / g["mean_veh"].sum().replace(0, np.nan)
    rel = (sp / geo["speed_limit"].reindex(sp.index)).clip(0, 1.2).fillna(1.0)
    flow = (veh * sp.fillna(0) / geo["length"].reindex(veh.index) * 3600).fillna(0)   # veh/h = density x speed
    return pd.DataFrame({"rel_speed": rel, "mean_veh": veh, "mean_halt": g["mean_halt"].mean(), "flow_vph": flow})


# ---------------------------------------------------------- detour advisor
@router.get("/analysis/detours")
def detours(edge: str, network_id: str | None = None, k: int = 3) -> dict:
    from src.simulation.detours import detour_routes

    from src.simulation.routing import EdgeRouter

    nid = network_id or core.CFG.study_area.id
    geo = core._geometry_df(nid)
    if edge not in set(geo["edge"]):
        raise HTTPException(404, "unknown edge")
    router_ = EdgeRouter(core._router(nid).g)          # private copy: detour search changes closures
    routes = detour_routes(router_, geo, [edge], k=max(1, min(k, 4)))
    gi = geo.set_index("edge")
    ref = _reference_run(nid)
    prof = _edge_profile(ref) if ref else None
    original = None
    if routes:
        old = set(router_.closed)
        router_.set_closed(set())
        try:
            original = router_.shortest_path(routes[0][0], routes[0][-1])
        finally:
            router_.set_closed(old)
    orig_len = float(gi.loc[original, "length"].sum()) if original else None
    orig_tt = float(sum(router_.free_flow[router_.index[e]] for e in original)) if original else None
    out = []
    for i, r in enumerate(routes):
        length = float(gi.loc[r, "length"].sum())
        tt = float(sum(router_.free_flow[router_.index[e]] for e in r))
        item = {"rank": i + 1, "edges": r, "length_m": length, "free_flow_s": tt,
                "extra_m": None if orig_len is None else length - orig_len,
                "extra_s": None if orig_tt is None else tt - orig_tt,
                "names": [n for n in dict.fromkeys(gi.loc[r, "name"]) if n][:4]}
        if original:
            # diversion board where the detour leaves the normal route; advance warning one link earlier;
            # the detour rejoins where the common tail of both routes starts
            k = next((j for j in range(min(len(r), len(original))) if r[j] != original[j]), None)
            c = 0
            while c < min(len(r), len(original)) - (k or 0) and r[-1 - c] == original[-1 - c]:
                c += 1
            if k is not None and k < len(r):
                item["diversion_edge"] = r[k]
                item["advance_edge"] = r[k - 1] if k >= 1 else None
                item["rejoin_edge"] = r[len(r) - c - 1] if len(r) - c - 1 >= k else r[k]
                a_name, d_name = (gi.loc[r[k - 1], "name"] if k >= 1 else None), gi.loc[r[k], "name"]
                item["board_text"] = (f"where {a_name} meets {d_name}" if a_name and d_name and a_name != d_name
                                      else f"on {a_name or d_name}, at the junction marked on the map"
                                      if (a_name or d_name) else "at the junction marked on the map")
        if prof is not None:
            p = prof.reindex(r)
            lw = gi.loc[r, "length"].to_numpy()
            item["peak_rel_speed"] = float(np.nansum(p["rel_speed"].fillna(1).to_numpy() * lw) / lw.sum())
            item["peak_worst_rel_speed"] = float(p["rel_speed"].fillna(1).min())
            item["peak_queue_veh"] = float(p["mean_halt"].fillna(0).sum())
            item["load"] = ("heavy" if item["peak_rel_speed"] < 0.5 else "moderate" if item["peak_rel_speed"] < 0.75
                            else "light")
        out.append(item)
    through = None
    if prof is not None and edge in prof.index:
        through = float(prof.loc[edge, "flow_vph"])
    no_route = None
    if not routes:
        g = router_.g
        preds = list(g.predecessors(edge))
        if not preds:
            no_route = "Traffic enters this road straight from the edge of the modelled area, so there is no junction before it to divert at."
        elif not list(g.successors(edge)):
            no_route = "This road leads straight out of the modelled area, so there is no road beyond it inside the twin to rejoin."
        elif all(g.in_degree(p) == 0 for p in preds):
            no_route = ("Traffic on this road has just entered from the edge of the modelled area and has no junction to turn "
                        "off before it; any detour lies outside the twin's road network.")
        else:
            no_route = ("The twin found no way from the roads just before it to the roads just beyond it that avoids this "
                        "road, so a detour would need roads outside the modelled area.")
    return core._clean({"edge": edge, "name": str(gi.loc[edge, "name"] or gi.loc[edge, "type"]),
                        "routes": out, "original_m": orig_len, "original_s": orig_tt, "no_route_reason": no_route,
                        "through_flow_vph": through, "reference_run": ref,
                        "note": f"Peak load from a stored no-incident peak-hour run ({_demand_note(nid)})."})


# ------------------------------------------------------------------ jobs
def _start_job(kind: str, target, *args) -> str:
    job_id = uuid.uuid4().hex[:12]
    job = {"job_id": job_id, "kind": kind, "stage": "queued", "progress": 0.0}

    def run():
        try:
            result = target(job, *args)
            with core.JOBS_LOCK:
                job.update(status="done", progress=1.0, stage="done", analysis=result)
        except (ScenarioError, ValueError) as exc:
            with core.JOBS_LOCK:
                job.update(status="failed", error=str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            with core.JOBS_LOCK:
                job.update(status="failed", error=f"{type(exc).__name__}: {exc}")

    return core.submit_job(job, run)


def _simulate_many(job: dict, scenarios: list[Scenario], stage: str, predictor_path=None):
    from src.simulation.parallel import run_many

    def on_done(done, total, _res):
        with core.JOBS_LOCK:
            job.update(stage=f"{stage}: {done}/{total} simulations", progress=done / max(total, 1))

    with core.JOBS_LOCK:
        job.update(stage=f"{stage}: 0/{len(scenarios)} simulations", progress=0.0)
    workers = max(1, min(len(scenarios), (os.cpu_count() or 4) - 2))
    return run_many(scenarios, cfg=core.CFG, workers=workers, source="dashboard", on_done=on_done,
                    predictor_path=predictor_path)


class ContextIn(BaseModel):
    """Traffic conditions shared by the analysis tools."""

    network_id: str | None = None
    level: str = "peak"
    package: str | None = None
    vehicle_mix: str = "car_only"
    weather: str = "clear"
    day_type: str = "weekday"
    seeds: list[int] = [11, 12, 13]


def _context_scenario(ctx: ContextIn, name: str, seed: int, **kw) -> Scenario:
    body = core.ScenarioIn(name=name, network_id=ctx.network_id, level=ctx.level, seed=seed, package=ctx.package,
                           vehicle_mix=ctx.vehicle_mix, weather=ctx.weather, day_type=ctx.day_type,
                           with_baseline=False)
    base = core.build_scenario(body)
    return base.with_(**kw) if kw else base


def _seeds(ctx: ContextIn) -> list[int]:
    s = list(dict.fromkeys(int(x) for x in ctx.seeds))[:5]
    if not s:
        raise ScenarioError("at least one seed is needed")
    return s


def _metric_table(results, label_of) -> pd.DataFrame:
    rows = []
    for r in results:
        if r.status != "ok":
            continue
        m = r.metrics
        unserved = m.get("vehicles_loaded")
        if unserved is not None and m.get("trips_completed") is not None:
            unserved -= m["trips_completed"]
        else:
            unserved = None
        rows.append({"option": label_of(r.scenario), "seed": r.scenario.seed, "run_id": r.run_id,
                     "delay": m.get("total_delay_veh_h"), "travel_time": m.get("mean_travel_time_s"),
                     "completed": m.get("trips_completed"), "unserved": unserved, "stranded": m.get("stranded_trips", 0),
                     "teleports": m.get("teleports", 0), "co2_kg": m.get("co2_kg"), "fuel_kg": m.get("fuel_kg")})
    return pd.DataFrame(rows)


def _paired_reliability(delay_change: pd.Series, unserved_change: pd.Series, allow_equal_delay: bool = False) -> dict | None:
    """Same-seed comparison with a completion check, using only complete pairs."""
    pairs = pd.concat([delay_change.rename("delay"), unserved_change.rename("unserved")], axis=1).dropna()
    pairs = pairs[np.isfinite(pairs.delay) & np.isfinite(pairs.unserved)]
    if pairs.empty:
        return None
    eligible_delay = pairs.delay.le(0) if allow_equal_delay else pairs.delay.lt(0)
    return {"pairs": len(pairs), "wins": int((eligible_delay & pairs.unserved.le(0)).sum()),
            "worst_delay_change_veh_h": float(pairs.delay.max()),
            "largest_unserved_increase": float(pairs.unserved.max())}


def _rank(df: pd.DataFrame, reference: str, ignore: tuple[str, ...] = ()) -> list[dict]:
    """Options sorted by mean delay, but options that strand clearly more trips go last.

    Stranded (abandoned) trips leave the network and their delay is not counted, so an option can look
    cheap only because it strands more drivers. Same rule as the E10 playbook: an option is eligible if it
    strands at most max(5, 10 %) more trips than the best option (options in ``ignore`` not considered).
    """
    out = []
    ref = df[df["option"] == reference].set_index("seed")
    for opt, g in df.groupby("option", sort=False):
        g = g.set_index("seed")
        common = ref.index.intersection(g.index)
        d = (g.loc[common, "delay"] - ref.loc[common, "delay"]) if len(common) else pd.Series(dtype=float)
        reliability = (_paired_reliability(d, g.loc[common, "unserved"] - ref.loc[common, "unserved"])
                       if len(common) and "unserved" in df and opt != reference and opt not in ignore else None)
        out.append({"option": opt, "delay_mean": float(g["delay"].mean()), "delay_min": float(g["delay"].min()),
                    "delay_max": float(g["delay"].max()), "travel_time_mean": float(g["travel_time"].mean()),
                    "co2_kg_mean": float(g["co2_kg"].mean()) if g["co2_kg"].notna().any() else None,
                    "stranded_mean": float(g["stranded"].mean()), "teleports": int(g["teleports"].sum()),
                    "vs_reference_pct": float((d / ref.loc[common, "delay"]).mean() * 100) if len(common) else None,
                    "wins": int((d < 0).sum()), "losses": int((d > 0).sum()), "n": int(len(g)),
                    "run_ids": list(g["run_id"]), "reliability": reliability})
    cand = [r["stranded_mean"] for r in out if r["option"] not in ignore]
    lim = min(cand) + max(5.0, 0.1 * min(cand)) if cand else float("inf")
    for r in out:
        r["strands_more"] = r["option"] not in ignore and r["stranded_mean"] > lim
    return sorted(out, key=lambda r: (r["strands_more"], r["delay_mean"]))


# -------------------------------------------------------- detour study (E8 live)
class DetourStudyIn(ContextIn):
    edge: str
    closure_start: int = 600
    closure_end: int = 2400
    shares: list[float] = [0.0, 0.25, 0.5, 0.75, 1.0]
    smart: bool = True


def _detour_study(job: dict, body: DetourStudyIn) -> dict:
    seeds = _seeds(body)
    inc = Incident((body.edge,), int(body.closure_start), int(body.closure_end))
    det = detours(body.edge, body.network_id, 3)
    n_det = len(det["routes"])
    if n_det == 0:
        raise ScenarioError("no detour exists around this road")
    scen, labels = [], {}
    for s in seeds:
        for sh in sorted(set(float(x) for x in body.shares)):
            resp = Response("none") if sh == 0 else Response("split", split=(sh,))
            sc = _context_scenario(body, f"Detour study {body.edge[:20]} share{sh} s{s}", s, incident=inc, response=resp)
            scen.append(sc)
            labels[sc.key()] = f"{int(sh * 100)}% to detour 1"
        if body.smart and n_det >= 2:
            for a in (0.25, 0.5, 0.75):
                for b in (0.25, 0.5):
                    if a + b <= 1.0:
                        sc = _context_scenario(body, f"Detour split {a}/{b} s{s}", s, incident=inc,
                                               response=Response("split", split=(a, b)))
                        scen.append(sc)
                        labels[sc.key()] = f"split {int(a * 100)}% / {int(b * 100)}%"
    res = _simulate_many(job, scen, "Detour study")
    df = _metric_table(res, lambda sc: labels[sc.key()])
    ranking = _rank(df, "0% to detour 1")
    curve = [r for r in ranking if r["option"].endswith("to detour 1")]
    curve.sort(key=lambda r: int(r["option"].split("%")[0]))
    best = ranking[0]
    worst_share = max(curve, key=lambda r: r["delay_mean"]) if curve else None
    msg = (f"Best option on {len(seeds)} seed(s): {best['option']} ({best['delay_mean']:.1f} veh·h)."
           + (f" Sending everyone to detour 1 changes delay by {curve[-1]['vs_reference_pct']:+.0f} %."
              if curve and curve[-1]["vs_reference_pct"] is not None else ""))
    return core._clean({"detours": det, "curve": curve, "ranking": ranking, "best": best,
                        "worst_share": worst_share, "summary": msg, "seeds": seeds,
                        "caveat": "Exploratory: options are compared on the same few seeds they are chosen on."})


@router.post("/analysis/detour-study")
def detour_study(body: DetourStudyIn) -> dict:
    core._geometry_df(body.network_id or core.CFG.study_area.id)
    return {"job_id": _start_job("detour_study", _detour_study, body)}


# ------------------------------------------------------- work zone planner
class WorkZoneIn(ContextIn):
    edges: list[str]
    lanes_closed: int = 0          # 0 = full closure
    speed_kmh: float | None = 30.0
    start_hour: float = 10.0
    hours: float = 4.0
    days: int = 30
    night_start_hour: float = 22.0


def _affected(body: WorkZoneIn, start_hour: float, hours: float) -> dict:
    """Vehicles (and people) whose planned route uses the work-zone edges in the window (24-hour demand)."""
    from src.data.demand import build_demand
    from src.simulation.runner import demand_spec, network_path
    from src.simulation.vtypes import occupancy, type_of

    nid = body.network_id or core.CFG.study_area.id
    day = Scenario(name="Work zone demand", network_id=nid, seed=_seeds(body)[0],
                   vehicles_per_hour=core.city_demand(nid)["peak_vph"].get(body.vehicle_mix, 2750), demand_profile="diurnal",
                   clock_start=0.0, day_type=body.day_type, vehicle_mix=body.vehicle_mix, demand_duration=86400,
                   max_duration=86400 + 1800)
    routes, _ = build_demand(network_path(core.CFG, nid), demand_spec(core.CFG, day), core.CFG.paths.synthetic_dir / nid)
    target = set(body.edges)
    occ = occupancy(core.CFG.raw)
    by_hour = np.zeros(24)
    by_type: dict[str, int] = {}
    people = 0.0
    for v in ET.parse(routes).getroot().iter("vehicle"):
        r = v.find("route")
        if r is None or not target.intersection(r.get("edges", "").split()):
            continue
        h = float(v.get("depart")) / 3600.0
        by_hour[int(h) % 24] += 1
        if ((h - start_hour) % 24) < hours:
            ty = type_of(v.get("id"))
            by_type[ty] = by_type.get(ty, 0) + 1
            people += occ.get(ty, 1.0)
    return {"vehicles": int(sum(by_type.values())), "people": round(people), "by_type": by_type,
            "by_hour": by_hour.astype(int).tolist()}


def _workzone(job: dict, body: WorkZoneIn) -> dict:
    from src.simulation.vtypes import occupancy

    with core.JOBS_LOCK:
        job.update(stage="Counting affected trips in the 24-hour demand")
    nid = body.network_id or core.CFG.study_area.id
    seeds = _seeds(body)[:3]
    sim_hours = min(body.hours, 4.0)
    day_aff = _affected(body, body.start_hour, body.hours)
    night_aff = _affected(body, body.night_start_hour, body.hours)
    kmh = body.speed_kmh
    occ = occupancy(core.CFG.raw)

    def window(start_hour: float):
        clock = (start_hour - 0.5) % 24
        dd = int((sim_hours + 0.5) * 3600)
        return dict(demand_profile="diurnal", clock_start=clock, demand_duration=dd, max_duration=dd + 1800,
                    vehicles_per_hour=core.city_demand(nid)["peak_vph"].get(body.vehicle_mix, 2750), demand_level=None)

    def closure(kind: str, edges: list[str] | None = None) -> Incident:
        eds = tuple(edges or body.edges)
        if kind == "full" or body.lanes_closed == 0:
            return Incident(eds, 1800, None, "closure")
        return Incident(eds, 1800, None, "lane_closure", lanes=body.lanes_closed,
                        speed=None if kmh is None else kmh / 3.6)

    geo = core._geometry_df(body.network_id or core.CFG.study_area.id).set_index("edge")
    min_lanes = int(geo["lanes"].reindex(body.edges).min()) if body.edges else 1
    half = max(1, min_lanes // 2)
    options = {
        "work_day": dict(incident=closure("plan")),
        "work_day_full_closure": dict(incident=closure("full")),
        "work_day_with_diversion": dict(incident=closure("full"), response=Response("broadcast")),
        "work_day_actuated_signals": dict(incident=closure("plan"), signal_plan="actuated"),
        "work_night": dict(incident=closure("plan")),
    }
    if body.lanes_closed == 0:
        options.pop("work_day_full_closure")
    # Phasing: work on one half of the road at a time while the other half stays open. Assumption: each
    # half takes as long as the planned works, so the project lasts twice as many days.
    phasing = None
    if min_lanes >= 2 and (body.lanes_closed == 0 or body.lanes_closed > half):
        phasing = "lanes"
        options["work_day_phased"] = dict(incident=Incident(tuple(body.edges), 1800, None, "lane_closure", lanes=half,
                                                            speed=None if kmh is None else kmh / 3.6))
    elif len(body.edges) >= 2:
        # Phasing by length: first half of the selected road, then the second half. Assumption: each half
        # takes half of the planned days.
        phasing = "length"
        k = len(body.edges) // 2
        options["_phase_a"] = dict(incident=closure("plan", body.edges[:k]))
        options["_phase_b"] = dict(incident=closure("plan", body.edges[k:]))
    days_factor = {"work_day_phased": 2 if phasing == "lanes" else 1}
    scen, label = [], {}
    for s in seeds:
        for key, kw in (("reference_day", {}), ("reference_night", {})):
            w = window(body.start_hour if key == "reference_day" else body.night_start_hour)
            sc = _context_scenario(body, f"Work zone {key} s{s}", s, **w, **kw)
            scen.append(sc)
            label[sc.key()] = key
        for opt, kw in options.items():
            w = window(body.night_start_hour if opt == "work_night" else body.start_hour)
            sc = _context_scenario(body, f"Work zone {opt} s{s}", s, **w, **kw)
            scen.append(sc)
            label[sc.key()] = opt
    res = _simulate_many(job, scen, "Work-zone options")
    df = _metric_table(res, lambda sc: label[sc.key()])
    rows = []
    phase_pairs = {}
    for opt in options:
        ref = "reference_night" if opt == "work_night" else "reference_day"
        a = df[df["option"] == opt].set_index("seed")
        b = df[df["option"] == ref].set_index("seed")
        common = a.index.intersection(b.index)
        if not len(common):
            continue
        extra = (a.loc[common, "delay"] - b.loc[common, "delay"])
        aff = night_aff if opt == "work_night" else day_aff
        ppv = (aff["people"] / aff["vehicles"]) if aff["vehicles"] else occ["car"]
        scale = body.hours / sim_hours
        unserved = a.loc[common, "unserved"] - b.loc[common, "unserved"]
        if opt.startswith("_phase"):
            phase_pairs[opt] = (extra * scale, unserved * scale)
        rows.append({"option": opt, "extra_delay_veh_h_per_day": float(extra.mean() * scale),
                     "extra_delay_min": float(extra.min() * scale), "extra_delay_max": float(extra.max() * scale),
                     "extra_person_hours_per_day": float(extra.mean() * scale * ppv),
                     "extra_co2_kg_per_day": float((a.loc[common, "co2_kg"] - b.loc[common, "co2_kg"]).mean() * scale)
                     if a["co2_kg"].notna().any() else None,
                     "extra_fuel_kg_per_day": float((a.loc[common, "fuel_kg"] - b.loc[common, "fuel_kg"]).mean() * scale)
                     if a["fuel_kg"].notna().any() else None,
                     "stranded": float(a.loc[common, "stranded"].mean()), "teleports": int(a["teleports"].sum()),
                     "reference_teleports": int(b.loc[common, "teleports"].sum()),
                     "affected_vehicles_per_day": aff["vehicles"], "affected_people_per_day": aff["people"],
                     "n": int(len(common)), "run_ids": list(a.loc[common, "run_id"]),
                     "reliability": _paired_reliability(extra * scale, unserved * scale, allow_equal_delay=True)})
    pa = next((r for r in rows if r["option"] == "_phase_a"), None)
    pb = next((r for r in rows if r["option"] == "_phase_b"), None)
    rows = [r for r in rows if not r["option"].startswith("_phase")]
    if pa and pb:
        def avg(key):
            return None if pa[key] is None or pb[key] is None else (pa[key] + pb[key]) / 2
        delay_a, unserved_a = phase_pairs["_phase_a"]
        delay_b, unserved_b = phase_pairs["_phase_b"]
        rows.append({**pa, "option": "work_day_phased", "extra_delay_veh_h_per_day": avg("extra_delay_veh_h_per_day"),
                     "extra_delay_min": min(pa["extra_delay_min"], pb["extra_delay_min"]),
                     "extra_delay_max": max(pa["extra_delay_max"], pb["extra_delay_max"]),
                     "extra_person_hours_per_day": avg("extra_person_hours_per_day"),
                     "extra_co2_kg_per_day": avg("extra_co2_kg_per_day"), "extra_fuel_kg_per_day": avg("extra_fuel_kg_per_day"),
                     "stranded": avg("stranded"), "teleports": pa["teleports"] + pb["teleports"],
                     "run_ids": pa["run_ids"] + pb["run_ids"],
                     "reliability": _paired_reliability((delay_a + delay_b) / 2, (unserved_a + unserved_b) / 2,
                                                        allow_equal_delay=True)})
    scale = body.hours / sim_hours
    for r in rows:
        if r["option"] == "work_day_phased":
            r["phasing"] = phasing
        r["days_total"] = body.days * days_factor.get(r["option"], 1)
        r["total_person_hours"] = r["extra_person_hours_per_day"] * r["days_total"]
        r["abandoned_trips_per_day"] = (r["stranded"] or 0) * scale
    # Abandoned trips leave the network and their delay is not counted (same rule as the Control Room):
    # options that abandon clearly more trips than the best option are ranked last.
    if rows:
        lo = min(r["abandoned_trips_per_day"] for r in rows)
        for r in rows:
            r["strands_more"] = r["abandoned_trips_per_day"] > lo + max(5.0, 0.1 * lo)
    rows.sort(key=lambda r: (r["strands_more"], r["total_person_hours"]))
    best = rows[0] if rows else None
    return core._clean({
        "affected_day": day_aff, "affected_night": night_aff, "options": rows, "best": best, "days": body.days,
        "simulated_hours": sim_hours, "seeds": seeds,
        "summary": workzone_summary(best),
        "notes": [f"Affected trips are counted on the planned (free-flow) routes of the 24-hour demand ({_demand_note(nid)}).",
                  "People = vehicles x assumed occupancy per vehicle type.",
                  f"Simulated {sim_hours:g} h of the work window and scaled to {body.hours:g} h." if body.hours > sim_hours
                  else "The whole work window was simulated.",
                  "Night-work impact is measured against a night reference, day options against a day reference.",
                  "Drivers who cannot reach their destination abandon the trip and are not counted in delay; options "
                  "that abandon clearly more trips than the best option are ranked last.",
                  "Phased works: half of the lanes closed at a time (assumed to take twice as many days), or, on "
                  "single-lane roads, first half then second half of the selected road (each half assumed to take "
                  "half of the days)."]})


# names as shown on the Work Zone page (frontend/src/pages/WorkZone.tsx, OPTION_TEXT)
_WZ_LABEL = {"work_day": "work by day, as planned", "work_day_full_closure": "close the whole road (day)",
             "work_day_with_diversion": "full closure + early diversion",
             "work_day_actuated_signals": "as planned + sensor signals",
             "work_day_phased": "phased, half the road at a time", "work_night": "work at night instead"}


def workzone_summary(best: dict | None) -> str:
    """Headline for the best work-zone option. A negative extra delay is not presented as a saving: it is either
    run-to-run noise (the seeds disagree on the sign) or an effect of the measure beyond the work zone."""
    if not best:
        return ""
    name = _WZ_LABEL.get(best["option"], best["option"].replace("_", " "))
    total, days = best["total_person_hours"], best["days_total"]
    if total >= 0:
        return f"Least harmful option over the whole project: {name} (about {total:,.0f} extra person-hours in {days} days)."
    if best["extra_delay_max"] > 0:
        return (f"Least harmful option: {name}. It shows no measurable extra delay: the seeds disagree on the sign "
                f"(mean {total:,.0f} person-hours over {days} days), so the difference from the day without works is "
                "within run-to-run noise.")
    return (f"Least harmful option: {name}. In all {best['n']} seed(s) the network had less delay than on the day "
            f"without works ({-total:,.0f} person-hours less over {days} days); the measure changes traffic beyond the "
            "work zone, so this is not a saving caused by the works.")


@router.post("/analysis/workzone")
def workzone(body: WorkZoneIn) -> dict:
    geo = core._geometry_df(body.network_id or core.CFG.study_area.id)
    bad = [e for e in body.edges if e not in set(geo["edge"])]
    if not body.edges or bad:
        raise HTTPException(422, f"unknown or missing work-zone edges: {bad[:3]}")
    if not (0 < body.hours <= 12 and 1 <= body.days <= 3650 and 0 <= body.start_hour < 24):
        raise HTTPException(422, "hours must be in (0, 12], days in [1, 3650], start_hour in [0, 24)")
    if core.CFG.traffic_day is None:
        raise HTTPException(422, "the configuration has no traffic_day section")
    return {"job_id": _start_job("workzone", _workzone, body)}


# ------------------------------------------------------ departure advisor
@functools.lru_cache(maxsize=4)
def _speed_table(run_id: str):
    es = pd.read_parquet(core.run_folder(run_id) / "edge_states.parquet")
    sc = core.read_json(core.run_folder(run_id) / "scenario.json")
    geo = core._geometry_df(sc["network_id"]).set_index("edge")
    times = np.sort(es["t"].unique())
    cols = list(geo.index)
    sp = es.pivot(index="t", columns="edge", values="mean_speed").reindex(index=times, columns=cols)
    veh = es.pivot(index="t", columns="edge", values="mean_veh").reindex(index=times, columns=cols).fillna(0)
    limit = geo["speed_limit"].reindex(sp.columns).to_numpy()
    s = sp.to_numpy()
    # measured speeds capped at the limit, so the empty-road time is a lower bound
    s = np.where((veh.to_numpy() > 0) & np.isfinite(s), np.clip(s, 0.5, limit[None, :]), limit[None, :])
    return times, {e: i for i, e in enumerate(sp.columns)}, s, geo["length"].reindex(sp.columns).to_numpy(), sc


def time_dependent_route(run_id: str, origin: str, destination: str, depart: float):
    """Earliest-arrival path on measured 60-s edge speeds (FIFO label-setting Dijkstra)."""
    times, col, speeds, lengths, sc = _speed_table(run_id)
    g = core._router(sc["network_id"]).g
    if origin not in g or destination not in g:
        raise HTTPException(404, "unknown edge")

    def tt(edge: str, t: float) -> float:
        i = col.get(edge)
        if i is None:
            return g.nodes[edge]["travel_time"]
        k = min(int(np.searchsorted(times, t)), len(times) - 1)
        return float(lengths[i] / speeds[k, i])

    best = {origin: depart + tt(origin, depart)}
    prev = {origin: None}
    heap = [(best[origin], origin)]
    while heap:
        t, e = heapq.heappop(heap)
        if e == destination:
            break
        if t > best.get(e, math.inf):
            continue
        for n in g.successors(e):
            arr = t + tt(n, t)
            if arr < best.get(n, math.inf):
                best[n], prev[n] = arr, e
                heapq.heappush(heap, (arr, n))
    if destination not in best:
        return None, None
    path, e = [], destination
    while e is not None:
        path.append(e)
        e = prev[e]
    return best[destination] - depart, path[::-1]


@router.get("/analysis/departure")
def departure(run_id: str, origin: str, destination: str, step_min: int = 15) -> dict:
    d = core.run_folder(run_id)
    if not (d / "edge_states.parquet").exists():
        raise HTTPException(404, "run has no edge states")
    times, _, _, _, sc = _speed_table(run_id)
    scen = Scenario.from_dict(sc)
    step = max(5, min(step_min, 60)) * 60
    rows = []
    for dep in np.arange(0, max(float(times[-1]) - 600, 1), step):
        tt, _ = time_dependent_route(run_id, origin, destination, float(dep))
        if tt is not None:
            rows.append({"t": float(dep), "clock": scen.clock_label(float(dep)), "travel_time_s": tt})
    if not rows:
        raise HTTPException(404, "no route between these roads")
    rt = core._router(sc["network_id"])
    free = rt.shortest_path(origin, destination)
    free_s = float(sum(rt.free_flow[rt.index[e]] for e in free)) if free else None
    best = min(rows, key=lambda r: r["travel_time_s"])
    worst = max(rows, key=lambda r: r["travel_time_s"])
    _, path = time_dependent_route(run_id, origin, destination, best["t"])
    return core._clean({"rows": rows, "best": best, "worst": worst, "free_flow_s": free_s, "path": path,
                        "has_clock": scen.clock_start is not None,
                        "note": f"Travel times use the speeds measured in this simulated run ({_demand_note(scen.network_id)})."})


# ------------------------------------------------------------ control room
class IncidentIn(ContextIn):
    disruption: DisruptionIn
    include_signals: bool = True


def _best_dynamic(network_id: str | None = None) -> Response:
    """Best congestion-aware setting from the city's E3 tuning grid; a fixed default where none was run."""
    p = core.CFG.tables_dir_for(network_id) / "E3_tuning_grid.csv"
    if p.exists():
        b = pd.read_csv(p).sort_values("mean_ratio").iloc[0]
        return Response("dynamic", float(b["compliance"]), int(b["period"]), float(b["min_gain"]))
    return Response("dynamic", 0.75, 180, 0.1)


def _control(job: dict, body: IncidentIn) -> dict:
    seeds = _seeds(body)
    inc = to_incident(body.disruption)
    model = core.CFG.models_dir_for(body.network_id) / "congestion_model.joblib"     # trained per city
    dyn = _best_dynamic(body.network_id)
    options: dict[str, dict] = {"Do nothing (drivers detour on arrival)": dict(response=Response("none"))}
    if inc.kind == "closure":
        options["Broadcast diversion to all drivers"] = dict(response=Response("broadcast"))
        options["Split 50 % over the best detour"] = dict(response=Response("split", split=(0.5,)))
    options[f"Congestion-aware rerouting ({int(dyn.compliance * 100)} % drivers)"] = dict(response=dyn)
    if model.exists():
        options["ML-predictive rerouting"] = dict(response=Response("predictive", dyn.compliance, dyn.period, dyn.min_gain))
    if body.include_signals:
        options["Sensor-actuated signals"] = dict(response=Response("none"), signal_plan="actuated")
        options["Max-pressure signals"] = dict(response=Response("none"), signal_plan="max_pressure")
    scen, label = [], {}
    for s in seeds:
        ref = _context_scenario(body, f"Control reference s{s}", s)
        scen.append(ref)
        label[ref.key()] = "No incident (reference)"
        for name, kw in options.items():
            sc = _context_scenario(body, f"Control {name[:40]} s{s}", s, incident=inc, **kw)
            scen.append(sc)
            label[sc.key()] = name
    res = _simulate_many(job, scen, "Control room", predictor_path=model if model.exists() else None)
    df = _metric_table(res, lambda sc: label[sc.key()])
    nothing = "Do nothing (drivers detour on arrival)"
    ranking = [r for r in _rank(df, nothing, ignore=("No incident (reference)",))
               if r["option"] != "No incident (reference)"]
    ref_rows = df[df["option"] == "No incident (reference)"]
    impact = None
    if len(ref_rows):
        nd = df[df["option"] == nothing].set_index("seed")["delay"]
        impact = float((nd - ref_rows.set_index("seed")["delay"].reindex(nd.index)).mean())
    best = ranking[0]
    harmful = [r["option"] for r in ranking if r["vs_reference_pct"] is not None and r["vs_reference_pct"] > 5
               and r["option"] != nothing]
    if best["option"] == nothing:
        rec = "Selected option: let drivers detour on arrival. The ranking considers delay and stranded trips."
    else:
        effect = best["vs_reference_pct"]
        comparison = f" ({effect:+.0f} % delay vs no active rerouting)" if effect is not None and math.isfinite(effect) else ""
        rec = f"Selected option: {best['option']}{comparison}."
    return core._clean({"ranking": ranking, "best": best, "recommendation": rec, "harmful": harmful,
                        "incident_impact_veh_h": impact, "seeds": seeds,
                        "incident": {"kind": inc.kind, "edges": list(inc.edges), "tls": list(inc.tls),
                                     "start": inc.start, "end": inc.end},
                        "caveat": f"{len(seeds)} simulated seed(s) per option; {_demand_note(body.network_id)}."})


@router.post("/control/incident")
def control_incident(body: IncidentIn) -> dict:
    try:
        to_incident(body.disruption)
    except ScenarioError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"job_id": _start_job("control", _control, body)}


@router.get("/control/playbook")
def playbook(network_id: str | None = None) -> dict:
    p = core.CFG.tables_dir_for(network_id) / "E10_playbook.csv"
    if not p.exists():
        return {"rows": [], "note": "No pre-computed playbook for this city yet (python cli.py experiment playbook)."}
    df = pd.read_csv(p)
    return core._clean({"rows": df.to_dict("records"), "columns": list(df.columns)})


# --------------------------------------------------------------- AI report
def _scenario_words(sc: Scenario, geo: pd.DataFrame) -> list[str]:
    gi = geo.set_index("edge")
    out = []
    when = f"starting {sc.clock_label(0)}" if sc.clock_start is not None else "one simulated hour"
    fleet = "Indian mixed traffic (two-wheelers, cars, autos, buses, trucks)" if sc.vehicle_mix != "car_only" else "cars only"
    out.append(f"{sc.demand_duration / 3600:g} h of {_demand_note(sc.network_id)} ({when}), {fleet}, "
               f"{sc.vehicles_per_hour:,} veh/h at the peak.")
    if sc.weather != "clear":
        out.append(f"Weather: {sc.weather.replace('_', ' ')}.")
    for inc in sc.incidents:
        names = ", ".join(dict.fromkeys(str(gi.loc[e, "name"] or gi.loc[e, "type"]) for e in inc.edges if e in gi.index)) or "signals"
        span = f"{sc.clock_label(inc.start)}-{sc.clock_label(inc.end) if inc.end is not None else 'end'}"
        what = {"closure": "Road closed", "lane_closure": f"{inc.lanes} lane(s) closed",
                "slowdown": f"speed limited to {inc.speed * 3.6:.0f} km/h" if inc.speed else "slowdown",
                "signal_failure": "signals failed"}[inc.kind]
        out.append(f"{what}: {names} ({span}).")
    if sc.incident is not None:
        out.append(f"Response: {sc.response.name}" + (f" (shares {list(sc.response.split)})" if sc.response.split else "") + ".")
    if sc.signal_plan != "default":
        out.append(f"Signal control: {sc.signal_plan.replace('_', ' ')}.")
    for ev in sc.events:
        out.append(f"Demand event: {ev.vehicles} extra vehicles {ev.direction} {ev.poi.replace('category:', 'all ')}.")
    if sc.policy is not None:
        out.append(f"Policy: odd-even {sc.policy.odd_even:.0%}, bus shift {sc.policy.bus_shift:.0%}"
                   + (f", truck ban {sc.policy.truck_ban[0]:g}-{sc.policy.truck_ban[1]:g} h" if sc.policy.truck_ban else "") + ".")
    if sc.emergency is not None:
        out.append(f"Ambulance trip at {sc.clock_label(sc.emergency.depart)}"
                   + (" with signal pre-emption (green corridor)." if sc.emergency.preemption else " without pre-emption."))
    return out


def _planned_through(run_dir: Path, sc: Scenario, edges: set[str]) -> int:
    """Vehicles whose planned route used the disrupted edges (from the run's demand file)."""
    from src.data.demand import spec_tag
    from src.simulation.runner import demand_spec

    try:
        routes = core.CFG.paths.synthetic_dir / sc.network_id / f"routes_{spec_tag(demand_spec(core.CFG, sc))}.rou.xml"
        if not routes.exists() or not edges:
            return 0
        n = 0
        for v in ET.parse(routes).getroot().iter("vehicle"):
            r = v.find("route")
            if r is not None and edges.intersection(r.get("edges", "").split()):
                n += 1
        return n
    except Exception:
        return 0


def delay_finding(delay: dict, m: dict, bm: dict | None) -> str:
    """Report sentence on total delay against the reference run (``delay``: a metric row with scenario, baseline, pct)."""
    text = (f"Total delay is {delay['pct']:+.0f} % against the reference "
            f"({delay['scenario']:.1f} vs {delay['baseline']:.1f} vehicle-hours).")
    strand, strand_b = int(m.get("stranded_trips") or 0), int((bm or {}).get("stranded_trips") or 0)
    if delay["pct"] < 0 and strand > strand_b:
        # removed vehicles stop accumulating delay, so a lower total can be an artefact of the removals
        text += (f" Part of this is not a real improvement: {strand - strand_b:,} more trips could not reach "
                 "their destination and were removed, and their delay stops counting at that point.")
    return text


@router.get("/report/{run_id}")
def report(run_id: str, baseline: str | None = None) -> dict:
    from src.metrics.extract import METRIC_INFO
    from src.simulation.runner import run_id_for
    from src.simulation.vtypes import mix_shares, occupancy

    d = core.run_folder(run_id)
    det = core.run_detail(run_id)
    sc = Scenario.from_dict(det["scenario"])
    geo = core._geometry_df(sc.network_id)
    if baseline is None:
        bid = run_id_for(core.CFG, core._baseline_of(sc))
        baseline = bid if (core.CFG.paths.experiments_dir / "runs" / bid / "metrics.json").exists() and bid != run_id else None
    m = det["metrics"]
    bm = core.run_detail(baseline)["metrics"] if baseline else None
    keys = ["total_delay_veh_h", "mean_travel_time_s", "p95_travel_time_s", "trips_completed", "stranded_trips",
            "teleports", "max_edge_queue_veh", "co2_kg", "fuel_kg", "ambulance_travel_time_s"]
    rows = []
    for k in keys:
        if k not in m or m[k] is None:
            continue
        b = bm.get(k) if bm else None
        rows.append({"key": k, "label": METRIC_INFO.get(k, (k, "", ""))[0], "unit": METRIC_INFO.get(k, ("", "", ""))[1],
                     "scenario": m[k], "baseline": b,
                     "pct": (100 * (m[k] - b) / abs(b)) if (b not in (None, 0)) else None})
    disrupted = {e for inc in sc.incidents for e in inc.edges}
    through = _planned_through(d, sc, disrupted)
    occ = occupancy(core.CFG.raw)
    ppv = occ["car"] if sc.vehicle_mix == "car_only" else sum(
        occ[k] * v for k, v in mix_shares(core.CFG.raw, sc.vehicle_mix).items())
    hot = []
    es = pd.read_parquet(d / "edge_states.parquet")
    gi = geo.set_index("edge")
    q = es.groupby("edge")["mean_halt"].mean()
    if baseline:
        qb = pd.read_parquet(core.run_folder(baseline) / "edge_states.parquet").groupby("edge")["mean_halt"].mean()
        q = (q - qb.reindex(q.index).fillna(0))
    for e, v in q.sort_values(ascending=False).head(5).items():
        if v > 0.2 and e in gi.index:
            hot.append({"edge": e, "name": str(gi.loc[e, "name"] or gi.loc[e, "type"]), "extra_queue_veh": float(v)})
    findings, warnings, recs = [], [], []
    delay = next((r for r in rows if r["key"] == "total_delay_veh_h"), None)
    if delay and delay["pct"] is not None:
        findings.append(delay_finding(delay, m, bm))
        extra_ph = (delay["scenario"] - delay["baseline"]) * ppv
        if extra_ph > 0:
            findings.append(f"That is about {extra_ph:.0f} extra person-hours lost (assumed occupancy).")
    if through:
        findings.append(f"{through:,} vehicles (~{through * ppv:,.0f} people) had planned routes through the disrupted roads.")
    if hot:
        findings.append("Queues grew most on: " + ", ".join(h["name"] for h in hot[:3]) + ".")
    if m.get("teleports", 0) > 0:
        warnings.append(f"Gridlock indicator: {int(m['teleports'])} vehicles were teleported by SUMO; the network locked up.")
    if m.get("stranded_trips", 0) > 0:
        warnings.append(f"{int(m['stranded_trips'])} trips became impossible (no route to the destination) and were removed.")
    if sc.incident is not None and sc.response.name != "none" and delay and delay["pct"] is not None:
        none_id = run_id_for(core.CFG, sc.with_(response=Response("none")))
        nd = core.CFG.paths.experiments_dir / "runs" / none_id / "metrics.json"
        if nd.exists() and none_id != run_id:
            nm = json.loads(nd.read_text(encoding="utf-8"))["metrics"]["total_delay_veh_h"]
            ch = 100 * (m["total_delay_veh_h"] - nm) / nm if nm else 0
            (recs if ch < 0 else warnings).append(
                f"The '{sc.response.name}' response changed delay by {ch:+.0f} % compared with doing nothing "
                + ("- keep it." if ch < 0 else "- rerouting made things worse here; do not use it at this site."))
    if sc.emergency is not None and m.get("ambulance_travel_time_s"):
        ff = m.get("ambulance_free_flow_s")
        findings.append(f"Ambulance travel time {m['ambulance_travel_time_s']:.0f} s"
                        + (f" (free-flow {ff:.0f} s)." if ff else "."))
    if not recs and sc.incident is not None:
        recs.append("Compare all response options for this incident in the Control Room (3+ seeds) before acting.")
    return core._clean({
        "run_id": run_id, "baseline_run": baseline, "title": det.get("name") or str(det["scenario"]["name"]).replace("_", " "),
        "generated": time.strftime("%Y-%m-%d %H:%M"), "scenario_text": _scenario_words(sc, geo),
        "metrics": rows, "findings": findings, "warnings": warnings, "recommendations": recs, "hotspots": hot,
        "affected_vehicles": through, "affected_people": round(through * ppv),
        "confidence": "Single simulation run (one random seed). Differences of a few percent can be noise; "
                      "use the Control Room or the experiments for multi-seed evidence.",
        "assumptions": [("Synthetic demand; not validated against real counts." if _demand_note(sc.network_id) == "synthetic demand"
                         else "Demand estimated from real detector counts; calibration not passed yet, so volumes are indicative."),
                        "Text is generated by fixed rules from the measured numbers (no language model)."],
    })


@functools.lru_cache(maxsize=16)
def _report_png(run_id: str, baseline: str | None) -> bytes:
    """Static, printable map: extra queue per road vs the reference, disrupted roads and places."""
    import io

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    from src.data.pois import load_pois

    d = core.run_folder(run_id)
    sc = Scenario.from_dict(core.read_json(d / "scenario.json"))
    geo = core._geometry_df(sc.network_id)
    q = pd.read_parquet(d / "edge_states.parquet").groupby("edge")["mean_halt"].mean()
    if baseline:
        qb = pd.read_parquet(core.run_folder(baseline) / "edge_states.parquet").groupby("edge")["mean_halt"].mean()
        q = q - qb.reindex(q.index).fillna(0)
    lat0 = float(np.mean([np.mean(v) for v in geo["lat"]]))
    k = math.cos(math.radians(lat0))
    segs = [np.column_stack([np.asarray(lo) * k, la]) for lo, la in zip(geo["lon"], geo["lat"])]
    vals = geo["edge"].map(q).fillna(0).to_numpy()
    fig, ax = plt.subplots(figsize=(7.2, 6.2), dpi=140)
    ax.add_collection(LineCollection(segs, colors="#cbd5e1", linewidths=0.6 + 0.5 * geo["lanes"].to_numpy()))
    vmax = max(1.0, float(np.nanpercentile(np.abs(vals), 99)))
    hot = [i for i, v in enumerate(vals) if v > 0.05]
    if hot:
        lc = LineCollection([segs[i] for i in hot], cmap="Reds", linewidths=1.6 + 0.8 * geo["lanes"].to_numpy()[hot])
        lc.set_array(np.clip(vals[hot], 0, vmax))
        lc.set_clim(0, vmax)
        ax.add_collection(lc)
        cb = fig.colorbar(lc, ax=ax, fraction=0.035, pad=0.01)
        cb.set_label("extra queued vehicles (mean)" if baseline else "queued vehicles (mean)", fontsize=8)
    dis = {e for inc in sc.incidents for e in inc.edges}
    idx = [i for i, e in enumerate(geo["edge"]) if e in dis]
    if idx:
        ax.add_collection(LineCollection([segs[i] for i in idx], colors="#7c3aed", linewidths=4.5))
    for p in load_pois(core.CFG, sc.network_id):
        ax.plot(p["lon"] * k, p["lat"], marker="o", ms=4, color={"hospital": "#e11d48", "metro": "#0284c7"}.get(p["kind"], "#64748b"))
        if p["kind"] in ("hospital", "metro", "expo"):
            ax.annotate(p["name"][:22], (p["lon"] * k, p["lat"]), fontsize=5.5, xytext=(3, 3), textcoords="offset points", color="#334155")
    ax.autoscale()
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Purple = disrupted roads · red = where queues grew", fontsize=9)
    fig.text(0.01, 0.01, f"Roads & places (c) OpenStreetMap contributors (ODbL). Simulated traffic (SUMO), {_demand_note(sc.network_id)}.",
             fontsize=6, color="#64748b")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


@router.get("/report/{run_id}/map.png")
def report_map(run_id: str, baseline: str | None = None):
    from fastapi.responses import Response as RawResponse

    if baseline:
        core.run_folder(baseline)
    return RawResponse(content=_report_png(run_id, baseline), media_type="image/png")


# ------------------------------------------------------------ calibration
class CountsIn(BaseModel):
    run_id: str
    csv_text: str


def geh(model: np.ndarray, obs: np.ndarray) -> np.ndarray:
    """GEH statistic for hourly flows: sqrt(2 (M - C)^2 / (M + C))."""
    m, c = np.asarray(model, float), np.asarray(obs, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.sqrt(np.where(m + c > 0, 2 * (m - c) ** 2 / (m + c), 0.0))


@router.post("/calibration/geh")
def calibration_geh(body: CountsIn) -> dict:
    import io

    d = core.run_folder(body.run_id)
    p = d / "edge_counts.parquet"
    if not p.exists():
        raise HTTPException(422, "this run has no edge counts (re-run it with the current version)")
    try:
        # The template has comment lines, but SUMO edge IDs can contain '#'.
        lines = (line for line in body.csv_text.splitlines() if not line.lstrip().startswith("#"))
        obs = pd.read_csv(io.StringIO("\n".join(lines)), dtype={"edge": str}, keep_default_na=False)
    except Exception as exc:
        raise HTTPException(422, f"could not read CSV: {exc}") from exc
    need = {"edge", "begin_s", "end_s", "count"}
    if not need <= set(obs.columns):
        raise HTTPException(422, f"CSV needs columns {sorted(need)}")
    sim = pd.read_parquet(p)
    rows = []
    for line_no, r in enumerate(obs.to_dict("records"), start=2):
        edge = r["edge"].strip()
        try:
            begin, end, count = (float(r[key]) for key in ("begin_s", "end_s", "count"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, f"CSV row {line_no}: enter numeric start, end and count values") from exc
        if not edge or not all(math.isfinite(value) for value in (begin, end, count)) or not (0 <= begin < end and count >= 0):
            raise HTTPException(422, f"CSV row {line_no}: enter a road ID, a valid time interval and a non-negative count")
        w = sim[(sim["edge"] == edge) & (sim["begin"] >= begin) & (sim["end"] <= end)]
        hours = (end - begin) / 3600.0
        m_h, c_h = float(w["entered"].sum()) / hours, count / hours
        rows.append({"edge": edge, "begin_s": begin, "end_s": end,
                     "observed_vph": c_h, "simulated_vph": m_h, "geh": float(geh(m_h, c_h))})
    if not rows:
        raise HTTPException(422, "no usable count rows")
    df = pd.DataFrame(rows)
    scale = float(df["observed_vph"].sum() / df["simulated_vph"].sum()) if df["simulated_vph"].sum() > 0 else None
    return core._clean({"rows": rows, "share_geh_below_5": float((df["geh"] < 5).mean()),
                        "suggested_demand_scale": scale,
                        "criterion": "Common calibration target: GEH < 5 for at least 85 % of counts (hourly flows)."})


@router.get("/calibration/template")
def calibration_template():
    from fastapi.responses import PlainTextResponse

    return PlainTextResponse("# Field counts for calibration. One row per counted road and interval.\n"
                             "# edge = SUMO edge id (click the road in the Live Twin to see it); times in seconds\n"
                             "# from the start of the compared run; count = vehicles counted (all types).\n"
                             "edge,begin_s,end_s,count\n", media_type="text/csv")


# --------------------------------------------------------- build a new twin
class BuildIn(BaseModel):
    name: str
    bbox: list[float]


def _build_network(job: dict, body: BuildIn) -> dict:
    import re

    from src.config import load_config
    from src.data.network import build_osm_network
    from src.data.osm import clip_osm, download_osm
    from src.data.pois import build_places

    nid = re.sub(r"[^a-z0-9_]+", "_", body.name.lower()).strip("_")[:32]
    if not nid or nid.startswith("_") or nid == core.CFG.study_area.id:
        raise ScenarioError("choose a different name")
    raw = core.CFG.paths.networks_dir.parent / "data" / "raw" / f"{nid}.osm"
    clipped = core.CFG.paths.networks_dir.parent / "data" / "processed" / f"{nid}_clipped.osm"
    cfg2 = load_config(overrides={"study_area": {"id": nid, "name": body.name, "bbox": body.bbox,
                                                 "raw_osm": str(raw), "clipped_osm": str(clipped)}})
    with core.JOBS_LOCK:
        job.update(stage="Downloading OpenStreetMap data", progress=0.1)
    download_osm(cfg2.study_area.bbox, raw, cfg2.study_area.osm_api_url)
    with core.JOBS_LOCK:
        job.update(stage="Clipping roads", progress=0.35)
    clip_osm(raw, clipped, cfg2.study_area.bbox, cfg2.study_area.road_types)
    with core.JOBS_LOCK:
        job.update(stage="Building the SUMO network (netconvert, signals)", progress=0.55)
    build_osm_network(cfg2, nid)
    with core.JOBS_LOCK:
        job.update(stage="Extracting places and buildings", progress=0.85)
    places = build_places(cfg2, nid)
    info = json.loads((core.CFG.network_dir(nid) / "network_info.json").read_text(encoding="utf-8"))
    return core._clean({"network_id": nid, "info": info, "places": places})


@router.post("/networks/build")
def build_network(body: BuildIn) -> dict:
    from src.config import ConfigError, validate_bbox

    try:
        lon0, lat0, lon1, lat1 = validate_bbox(body.bbox)
    except ConfigError as exc:
        raise HTTPException(422, str(exc)) from exc
    if (lon1 - lon0) * (lat1 - lat0) > 0.0025:
        raise HTTPException(422, "box too large for a laptop twin (max about 5 x 5 km)")
    if (lon1 - lon0) * (lat1 - lat0) < 0.00001:
        raise HTTPException(422, "box too small")
    return {"job_id": _start_job("build_network", _build_network, body)}


__all__ = ["router", "geh", "time_dependent_route", "Emergency"]
