"""FastAPI backend for the React web app (``frontend/``).

Start with ``python cli.py serve`` (API + built frontend on one port) or, for
frontend development, ``npm run dev`` in ``frontend/`` (Vite proxies /api).

All data served here comes from the real backend: the SUMO network, stored
simulation runs (SQLite registry + run folders), experiment tables and the
trained model. Nothing is mocked. Simulations requested from the UI run in a
separate process (``cli.py run``) so a SUMO crash cannot take the server down.
"""
from __future__ import annotations

import functools
import json
import logging
import math
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response as RawResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.config import PROJECT_ROOT, load_config
from src.metrics.extract import METRIC_INFO, compare_metrics
from src.simulation.scenario import (DemandEvent, Emergency, Incident, Policy, Response, Scenario,
                                     ScenarioError)
from src.storage.registry import Registry
from src.api.models import DisruptionIn, EmergencyIn, EventIn, PolicyIn, to_incident  # noqa: F401

CFG = load_config()
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
KEY_METRICS = ["vehicles_loaded", "total_delay_veh_h", "mean_travel_time_s", "median_travel_time_s", "p95_travel_time_s",
               "throughput_veh_h", "trips_completed", "trips_unfinished", "stranded_trips", "mean_halting_veh",
               "max_halting_veh", "max_edge_queue_veh", "teleports", "mean_network_speed_ms"]

log = logging.getLogger("udt.api")
# Deployment settings (environment variables; the defaults suit one laptop)
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "UDT_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
MAX_PARALLEL_JOBS = max(1, int(os.environ.get("UDT_MAX_PARALLEL_JOBS", "2")))   # simulations at the same time
MAX_QUEUED_JOBS = max(1, int(os.environ.get("UDT_MAX_QUEUED_JOBS", "20")))      # waiting + running, then 429
JOB_TTL_S = 3600                     # finished jobs are forgotten after an hour (their runs stay in the registry)
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,79}")
_GEOMETRY_LOCK = threading.Lock()

app = FastAPI(title="Urban Digital Twin API", version="1.0")
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=4)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Unexpected failures: log the traceback, return a short JSON error without internals."""
    error_id = uuid.uuid4().hex[:8]
    log.exception("unhandled error %s on %s %s", error_id, request.method, request.url.path)
    return JSONResponse({"detail": f"internal error (id {error_id}); see the server log"}, status_code=500)


@app.get("/api/health")
def health() -> dict:
    """Liveness probe: cheap, no disk or model access."""
    return {"status": "ok", "jobs_active": _active_jobs()}


# ------------------------------------------------------------------ helpers
def _clean(v: Any) -> Any:
    """Make values JSON-safe (NaN/inf -> None, numpy -> python)."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def registry() -> Registry:
    return Registry(CFG.paths.registry_db)


def net_path(network_id: str) -> Path:
    if not SAFE_ID.fullmatch(network_id or ""):
        raise HTTPException(400, "invalid network id")
    p = CFG.network_dir(network_id) / "network.net.xml"
    if not p.exists():
        raise HTTPException(404, f"network '{network_id}' not found")
    return p


@functools.lru_cache(maxsize=4)
def _net(network_id: str):
    import sumolib

    return sumolib.net.readNet(str(net_path(network_id)), withInternal=False, withPrograms=True)


@functools.lru_cache(maxsize=4)
def _geometry_df(network_id: str) -> pd.DataFrame:
    from src.visualization.maps import network_geometry

    return network_geometry(str(net_path(network_id)))


def _to_lonlat(network_id: str, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    net = _net(network_id)
    if not net.hasGeoProj():
        return x, y
    dx, dy = net.getLocationOffset()
    lon, lat = net.getGeoProj()(np.asarray(x) - dx, np.asarray(y) - dy, inverse=True)
    return np.asarray(lon), np.asarray(lat)


@functools.lru_cache(maxsize=4)
def _router(network_id: str):
    from src.data.network import network_graph
    from src.simulation.routing import EdgeRouter

    return EdgeRouter(network_graph(_net(network_id)))


def run_folder(run_id: str) -> Path:
    if not SAFE_ID.fullmatch(run_id or ""):
        raise HTTPException(400, "invalid run id")
    d = CFG.paths.experiments_dir / "runs" / run_id
    if not (d / "metrics.json").exists():
        raise HTTPException(404, f"run '{run_id}' not found")
    return d


@functools.lru_cache(maxsize=64)
def _read_json(path: str, mtime: float) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_json(p: Path) -> Any:
    return _read_json(str(p), p.stat().st_mtime)


# ------------------------------------------------------------------- status
@app.get("/api/status")
def status() -> dict:
    from src.simulation.backend import get_backend
    from src.simulation.sumo_env import SumoNotFoundError, find_sumo

    try:
        sumo = find_sumo()
        sumo_info = {"ok": True, "version": sumo.get_version(timeout=5)}
    except SumoNotFoundError as exc:
        sumo_info = {"ok": False, "version": str(exc)}
    except subprocess.TimeoutExpired:
        sumo_info = {"ok": False, "version": "SUMO version check timed out"}
    runs = registry().runs()
    return _clean({
        "sumo": sumo_info, "backend": get_backend()[1],
        "networks": networks()["networks"],
        "runs_total": int(len(runs)),
        "runs_ok": int((runs["status"] == "ok").sum()) if len(runs) else 0,
        "model_trained": (CFG.paths.models_dir / "congestion_model.joblib").exists(),
        "study_area": {"id": CFG.study_area.id, "name": CFG.study_area.name, "bbox": list(CFG.study_area.bbox)},
    })


@app.get("/api/config")
def config(network_id: str | None = None) -> dict:
    from src.api.realdata import demand_settings
    from src.experiments.common import SITES_FILE, load_sites
    from src.simulation.runner import list_signal_plans

    nid = network_id or CFG.study_area.id
    net_path(nid)
    dem = demand_settings(nid, CFG)
    return {
        "network_id": nid, "demand_source": dem["source"],
        "levels": [{"id": k, "vph": v, "profile": dem["profiles"][k]} for k, v in dem["levels"].items()],
        "demand_duration": CFG.simulation.demand_duration, "max_duration": CFG.simulation.max_duration,
        "signal_plans": [p for p in list_signal_plans(CFG, nid) if not p.startswith("_")],
        "sites": load_sites(network_id=nid) if nid == CFG.study_area.id or (SITES_FILE.with_name(f"incident_sites_{nid}.yaml")).exists() else [],
        "responses": [
            {"id": "none", "label": "No response", "desc": "Drivers discover the closure on arrival and detour"},
            {"id": "broadcast", "label": "Broadcast", "desc": "All affected vehicles rerouted at closure time"},
            {"id": "dynamic", "label": "Congestion-aware", "desc": "Share of vehicles rerouted periodically on measured travel times"},
            {"id": "predictive", "label": "ML-predictive", "desc": "Like congestion-aware, using 5-min ML forecasts"},
        ],
        "metric_info": {k: {"label": v[0], "unit": v[1], "better": v[2]} for k, v in METRIC_INFO.items()},
    }


# ----------------------------------------------------------------- network
@app.get("/api/networks")
def networks() -> dict:
    d = CFG.paths.networks_dir
    nets = [p.name for p in sorted(d.iterdir()) if (p / "network.net.xml").exists() and not p.name.startswith("_")]
    out = []
    for n in sorted(nets, key=lambda n: (n != CFG.study_area.id, n)):
        info_p = CFG.network_dir(n) / "network_info.json"
        info = read_json(info_p) if info_p.exists() else {}
        info.pop("signalised_by_rule", None)
        out.append({"id": n, **info})
    return {"networks": out}


@app.get("/api/networks/{network_id}/geometry")
def geometry(network_id: str) -> RawResponse:
    # Concurrent first requests share one expensive network read and conversion.
    with _GEOMETRY_LOCK:
        payload = _geometry_payload(network_id)
    return RawResponse(payload, media_type="application/json")


@functools.lru_cache(maxsize=4)
def _geometry_payload(network_id: str) -> bytes:
    geo = _geometry_df(network_id)
    edges = [{"id": r["edge"], "type": r["type"], "name": r["name"], "lanes": int(r["lanes"]),
              "length": round(float(r["length"]), 1), "speed": round(float(r["speed_limit"]), 2),
              "path": [[round(a, 6), round(b, 6)] for a, b in zip(r["lon"], r["lat"])]}
             for r in geo.to_dict("records")]
    # stop-line positions of signal-controlled lanes (for animated signal states)
    net = _net(network_id)
    links, coordinates = [], []
    for tls in net.getTrafficLights():
        seen = {}
        for in_lane, _out, idx in tls.getConnections():
            seen.setdefault(in_lane.getID(), (in_lane, []))[1].append(idx)
        for lane_id, (lane, idxs) in seen.items():
            coordinates.append(lane.getShape()[-1])
            links.append({"tls": tls.getID(), "lane": lane_id, "idx": idxs})
    if coordinates:
        lon, lat = _to_lonlat(network_id, *np.asarray(coordinates).T)
        for link, x, y in zip(links, lon, lat, strict=True):
            link["pos"] = [round(float(x), 6), round(float(y), 6)]
    tl = geo.attrs.get("tls")
    signals = [] if tl is None else [{"id": r["tls"], "pos": [r["lon"], r["lat"]]} for r in tl.to_dict("records")]
    lon_all = np.concatenate([np.asarray(p) for p in geo["lon"]])
    lat_all = np.concatenate([np.asarray(p) for p in geo["lat"]])
    return JSONResponse(_clean({
        "edges": edges, "signals": signals, "links": links,
        "bounds": [float(lon_all.min()), float(lat_all.min()), float(lon_all.max()), float(lat_all.max())],
        "center": [float(lon_all.mean()), float(lat_all.mean())],
        "geo": bool(geo.attrs.get("geo", True)),
    })).body


@app.get("/api/networks/{network_id}/detour")
def detour(network_id: str, edge: str) -> dict:
    from src.simulation.detours import detour_routes

    geo = _geometry_df(network_id)
    if edge not in set(geo["edge"]):
        raise HTTPException(404, "unknown edge")
    routes = detour_routes(_router(network_id), geo, [edge])
    L = geo.set_index("edge")["length"]
    return {"edge": edge, "routes": [{"edges": r, "length_m": float(L.loc[r].sum())} for r in routes]}


# -------------------------------------------------------------------- runs
@app.get("/api/runs")
def runs(network_id: str | None = None, q: str | None = None, include_optimizer: bool = False,
         only_animated: bool = False, limit: int = Query(300, le=5000)) -> dict:
    df = registry().runs_with_metrics(network_id)
    if df.empty:
        return {"runs": []}
    df = df[df["status"] == "ok"]
    if not include_optimizer:
        df = df[df["source"] != "optimizer"]
    if q:
        df = df[df["name"].str.contains(q, case=False, na=False, regex=False)
                | df["run_id"].str.contains(q, case=False, na=False, regex=False)]
    if not only_animated:
        df = df.head(limit)
    df = df.copy()
    df["animated"] = [(Path(o) / "trajectories.parquet").exists() for o in df["output_dir"]]
    if only_animated:
        df = df[df["animated"]].head(limit).copy()
    tags = [_scenario_tags(j, n) for j, n in zip(df["scenario_json"], df["name"])]
    for k in ("clock_start", "vehicle_mix", "weather", "kinds", "group"):
        df[k] = [t.get(k) for t in tags]
    cols = ["run_id", "created_at", "name", "network_id", "vehicles_per_hour", "demand_profile", "seed",
            "incident_edges", "incident_start", "incident_end", "response", "compliance", "period", "min_gain",
            "signal_plan", "source", "runtime_s", "animated", "clock_start", "vehicle_mix", "weather", "kinds",
            "group"] + [k for k in KEY_METRICS if k in df.columns]
    return _clean({"runs": df[cols].to_dict("records")})


def _scenario_tags(js: str | None, run_name: str | None = None) -> dict:
    """Small descriptors of a stored scenario for filtering run lists."""
    try:
        d = json.loads(js) if js else {}
    except (TypeError, ValueError):
        d = {}
    kinds = [i.get("kind", "closure") for i in ([d.get("incident")] if d.get("incident") else [])
             + list(d.get("extra_incidents") or [])]
    if d.get("emergency"):
        kinds.append("ambulance")
    if d.get("events"):
        kinds.append("event")
    if d.get("policy"):
        kinds.append("policy")
    name = str(run_name or d.get("name", ""))
    if name.startswith("Showcase"):
        group = "showcase"
    elif name[:1] == "E" and name[1:2].isdigit():
        group = name.split(" ")[0]
    elif name.startswith(("Web", "UI", "Lab", "Control", "Work", "Detour")):
        group = "web"
    else:
        group = "other"
    return {"clock_start": d.get("clock_start"), "vehicle_mix": d.get("vehicle_mix", "car_only"),
            "weather": d.get("weather", "clear"), "kinds": ",".join(kinds), "group": group}


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict:
    d = run_folder(run_id)
    meta = read_json(d / "metrics.json")
    ev = read_json(d / "events.json") if (d / "events.json").exists() else []
    return _clean({"run_id": run_id, "scenario": read_json(d / "scenario.json"), "metrics": meta["metrics"],
                   "events": ev, "animated": (d / "trajectories.parquet").exists(),
                   "backend": meta.get("backend")})


@app.get("/api/runs/{run_id}/timeseries")
def run_timeseries(run_id: str) -> dict:
    ts = pd.read_parquet(run_folder(run_id) / "timeseries.parquet")
    keep = ["time", "running", "halting", "meanSpeed", "waiting", "arrived"]
    ts = ts[[c for c in keep if c in ts.columns]].copy()
    ts.loc[ts["meanSpeed"] < 0, "meanSpeed"] = np.nan
    return _clean({c: ts[c].round(2).tolist() for c in ts.columns})


@functools.lru_cache(maxsize=8)
def _edge_states(path: Path, network_id: str, revision: tuple[int, int]) -> bytes:
    es = pd.read_parquet(path)
    geo = _geometry_df(network_id)
    order = list(geo["edge"])
    limit = geo.set_index("edge")["speed_limit"]
    times = sorted(es["t"].unique())
    es = es[es["edge"].isin(order)]
    rel = (es["mean_speed"] / es["edge"].map(limit)).where(es["mean_veh"] > 0)
    es = es.assign(rel=(rel.clip(0, 1.5) * 100).round())
    piv_rel = es.pivot_table(index="t", columns="edge", values="rel", aggfunc="first").reindex(index=times, columns=order)
    piv_halt = es.pivot_table(index="t", columns="edge", values="mean_halt", aggfunc="first").reindex(index=times, columns=order)
    piv_veh = es.pivot_table(index="t", columns="edge", values="mean_veh", aggfunc="first").reindex(index=times, columns=order)
    closed = es[es["closed"]].groupby("t")["edge"].apply(list).reindex(times)
    co2 = None
    if "co2_g" in es.columns:
        # grams of CO2 per km of road per minute (indicative: HBEFA proxy classes, 10-s sampling)
        per_km = es["co2_g"] / es["edge"].map(geo.set_index("edge")["length"]) * 1000.0 * 60.0 / CFG.simulation.edgedata_period
        piv_co2 = es.assign(v=per_km).pivot_table(index="t", columns="edge", values="v", aggfunc="first").reindex(index=times, columns=order)
        co2 = np.round(np.nan_to_num(piv_co2.to_numpy()), 0).astype(int).tolist()
    nox, nox_p95 = None, None
    if "nox_mg" in es.columns and es["nox_mg"].notna().any():
        # milligrams of NOx per km of road per minute (same sampling as CO2); older runs do not record it
        per_km = es["nox_mg"] / es["edge"].map(geo.set_index("edge")["length"]) * 1000.0 * 60.0 / CFG.simulation.edgedata_period
        piv_nox = es.assign(v=per_km).pivot_table(index="t", columns="edge", values="v", aggfunc="first").reindex(index=times, columns=order)
        arr = np.nan_to_num(piv_nox.to_numpy())
        nox = np.round(arr, 0).astype(int).tolist()
        pos = arr[arr > 0]
        nox_p95 = float(np.percentile(pos, 95)) if len(pos) else None
    return JSONResponse(_clean({
        "times": [float(t) for t in times], "edges": order, "co2": co2, "nox": nox, "nox_p95": nox_p95,
        "rel": np.where(np.isnan(piv_rel.to_numpy()), -1, piv_rel.to_numpy()).astype(int).tolist(),
        "halt": np.round(np.nan_to_num(piv_halt.to_numpy()), 1).tolist(),
        "veh": np.round(np.nan_to_num(piv_veh.to_numpy()), 1).tolist(),
        "closed": [c if isinstance(c, list) else [] for c in closed],
    })).body


@app.get("/api/runs/{run_id}/edges")
def run_edges(run_id: str):
    folder = run_folder(run_id)
    sc = read_json(folder / "scenario.json")
    path = folder / "edge_states.parquet"
    version = path.stat()
    return RawResponse(_edge_states(path, sc["network_id"], (version.st_mtime_ns, version.st_size)),
                       media_type="application/json")


@functools.lru_cache(maxsize=3)
def _trajectory_arrays(run_id: str, network_id: str) -> dict[str, np.ndarray]:
    d = run_folder(run_id)
    tr = pd.read_parquet(d / "trajectories.parquet").sort_values(["veh", "t"], kind="stable")
    lon, lat = _to_lonlat(network_id, tr["x"].to_numpy(np.float64), tr["y"].to_numpy(np.float64))
    codes = np.zeros(int(tr["veh"].max()) + 1 if len(tr) else 0, dtype=np.uint8)
    ids_p = d / "vehicle_ids.parquet"
    if ids_p.exists():
        ids = pd.read_parquet(ids_p)
        if "vtype" in ids:
            codes[ids["veh"].to_numpy()] = ids["vtype"].to_numpy(np.uint8)
    return {"veh": tr["veh"].to_numpy(), "t": tr["t"].to_numpy("<f4"), "lon": lon.astype("<f4"),
            "lat": lat.astype("<f4"), "speed": tr["speed"].to_numpy("<f4"), "codes": codes}


@functools.lru_cache(maxsize=12)
def _trajectories_bin(run_id: str, network_id: str, t0: float | None = None, t1: float | None = None) -> bytes:
    """Binary layout (little-endian):
    int32 n_veh, int32 n_pts, int32 offsets[n_veh + 1],
    float32 t[n_pts], float32 lon[n_pts], float32 lat[n_pts], float32 speed[n_pts],
    uint8 vehicle_type[n_veh]   (0 car, 1 two-wheeler, 2 auto, 3 bus, 4 truck, 5 ambulance)
    Points are grouped by vehicle and sorted by time (float32 lon/lat ~ 0.75 m).
    With t0/t1 only points in [t0, t1] are returned (long runs are loaded in windows).
    """
    a = _trajectory_arrays(run_id, network_id)
    if t0 is not None or t1 is not None:
        lo = t0 if t0 is not None else -np.inf
        hi = t1 if t1 is not None else np.inf
        m = (a["t"] >= lo) & (a["t"] <= hi)
        a = {k: (v[m] if k != "codes" else v) for k, v in a.items()}
    veh = a["veh"]
    starts = np.flatnonzero(np.r_[True, veh[1:] != veh[:-1]]) if len(veh) else np.array([], dtype=int)
    offsets = np.r_[starts, len(veh)].astype("<i4")
    head = np.array([len(starts), len(veh)], dtype="<i4")
    types = a["codes"][veh[starts]] if len(starts) else np.array([], dtype=np.uint8)
    parts = [head, offsets, a["t"], a["lon"], a["lat"], a["speed"], types.astype(np.uint8)]
    return b"".join(x.tobytes() for x in parts)


@app.get("/api/runs/{run_id}/trajectories")
def run_trajectories(run_id: str, t0: float | None = None, t1: float | None = None):
    d = run_folder(run_id)
    if not (d / "trajectories.parquet").exists():
        raise HTTPException(404, "this run has no recorded trajectories; request them via POST /api/runs/{id}/animate")
    sc = read_json(d / "scenario.json")
    return RawResponse(content=_trajectories_bin(run_id, sc["network_id"], t0, t1),
                       media_type="application/octet-stream")


@app.get("/api/runs/{run_id}/signals")
def run_signals(run_id: str) -> dict:
    d = run_folder(run_id)
    p = d / "tls_states.parquet"
    if not p.exists():
        return {"tls": {}}
    s = pd.read_parquet(p)
    out: dict[str, list] = {}
    for tl, g in s.groupby("tls"):
        g = g.sort_values("t")
        change = g["state"].ne(g["state"].shift())
        out[str(tl)] = [[float(t), st] for t, st in zip(g.loc[change, "t"], g.loc[change, "state"])]
    return {"tls": out}


BASELINE_MODES = ("normal", "clear_weather", "no_events", "no_policy", "car_only")


def _baseline_of(sc: Scenario, mode: str = "normal") -> Scenario:
    """Reference scenario: same conditions without disruptions and interventions.

    ``normal`` removes incidents, responses, signal-plan changes, policies and
    signal pre-emption (an ambulance still drives); the other modes remove one
    condition only (weather, demand events, policy, or the mixed fleet).
    """
    if mode == "clear_weather":
        return sc.with_(name=f"Clear-weather reference s{sc.seed}", weather="clear")
    if mode == "no_events":
        return sc.with_(name=f"No-event reference s{sc.seed}", events=())
    if mode == "no_policy":
        return sc.with_(name=f"No-policy reference s{sc.seed}", policy=None)
    if mode == "car_only":
        return sc.with_(name=f"Car-only reference s{sc.seed}", vehicle_mix="car_only")
    em = None
    if sc.emergency is not None:
        em = Emergency(sc.emergency.origin, sc.emergency.destination, sc.emergency.depart, False)
    return sc.with_(name=f"Baseline {sc.vehicles_per_hour} veh/h s{sc.seed}", incident=None, response=Response(),
                    signal_plan="default", extra_incidents=(), policy=None, emergency=em)


@app.get("/api/runs/{run_id}/baseline")
def run_baseline(run_id: str, mode: str = "normal") -> dict:
    from src.simulation.runner import run_id_for

    if mode not in BASELINE_MODES:
        raise HTTPException(400, f"mode must be one of {BASELINE_MODES}")
    sc = Scenario.from_dict(read_json(run_folder(run_id) / "scenario.json"))
    base = _baseline_of(sc, mode)
    bid = run_id_for(CFG, base)
    d = CFG.paths.experiments_dir / "runs" / bid
    return {"run_id": bid, "exists": (d / "metrics.json").exists(),
            "animated": (d / "trajectories.parquet").exists(), "scenario": base.to_dict()}


@app.get("/api/compare")
def compare(base: str, other: str) -> dict:
    a, b = run_detail(base), run_detail(other)
    sa, sb = Scenario.from_dict(a["scenario"]), Scenario.from_dict(b["scenario"])
    warnings = []
    if sa.network_id != sb.network_id:
        warnings.append("different road networks")
    if (sa.vehicles_per_hour, sa.demand_profile) != (sb.vehicles_per_hour, sb.demand_profile):
        warnings.append("different demand")
    if sa.seed != sb.seed:
        warnings.append("different random seeds (differences include random variation)")
    if (sa.demand_duration, sa.max_duration) != (sb.demand_duration, sb.max_duration):
        warnings.append("different simulation horizons")
    if (sa.clock_start, sa.day_type) != (sb.clock_start, sb.day_type):
        warnings.append("different time of day")
    if sa.vehicle_mix != sb.vehicle_mix:
        warnings.append("different vehicle mix")
    if sa.events != sb.events:
        warnings.append("different demand events")
    tab = compare_metrics(a["metrics"], b["metrics"], [k for k in KEY_METRICS if k in a["metrics"]])
    return _clean({"base": a, "other": b, "rows": tab.to_dict("records"), "warnings": warnings})


# -------------------------------------------------------------------- jobs
class ScenarioIn(BaseModel):
    name: str = "Web scenario"
    network_id: str | None = None
    level: str | None = "peak"
    vehicles_per_hour: int | None = None
    demand_profile: str = "uniform"
    seed: int = 1
    demand_duration: int | None = None
    closure_edge: str | None = None
    closure_start: int = 600
    closure_end: int | None = 2400
    response: str = "none"
    compliance: float = 0.5
    period: int = 180
    min_gain: float = 0.1
    signal_plan: str = "default"
    with_baseline: bool = True
    # ---- version 2 ----
    package: str | None = None          # traffic package id (clock window + 24-hour demand curve)
    clock_start: float | None = None
    day_type: str = "weekday"
    vehicle_mix: str = "car_only"
    weather: str = "clear"
    disruptions: list[DisruptionIn] = []
    events: list[EventIn] = []
    policy: PolicyIn | None = None
    emergency: EmergencyIn | None = None
    split: list[float] = []
    baseline_mode: str = "normal"


JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
_JOB_SLOTS = threading.BoundedSemaphore(MAX_PARALLEL_JOBS)


def _active_jobs() -> int:
    with JOBS_LOCK:
        return sum(j["status"] in ("queued", "running") for j in JOBS.values())


def submit_job(job: dict, work, *args) -> str:
    """Register a background job and run ``work(*args)`` when a simulation slot is free.

    At most ``MAX_PARALLEL_JOBS`` jobs simulate at once (each starts SUMO processes); the others wait as
    "queued". When ``MAX_QUEUED_JOBS`` are waiting or running, new jobs are refused with 429. Finished jobs
    are dropped after ``JOB_TTL_S``; their runs stay in the registry."""
    now = time.time()
    with JOBS_LOCK:
        for jid in [k for k, j in JOBS.items() if j["status"] in ("done", "failed") and now - j["created"] > JOB_TTL_S]:
            del JOBS[jid]
        if sum(j["status"] in ("queued", "running") for j in JOBS.values()) >= MAX_QUEUED_JOBS:
            raise HTTPException(429, "the simulation queue is full; try again in a few minutes")
        job.update(status="queued", created=now)
        JOBS[job["job_id"]] = job

    def run():
        with _JOB_SLOTS:
            with JOBS_LOCK:
                job["status"] = "running"
            work(*args)

    threading.Thread(target=run, daemon=True).start()
    return job["job_id"]


def package_window(package_id: str) -> tuple[float, int, int]:
    """(clock_start, demand_duration, max_duration) of a traffic package, including the warm-up."""
    td = CFG.traffic_day
    pk = next((p for p in (td.packages if td else ()) if p.id == package_id), None)
    if pk is None:
        raise ScenarioError(f"unknown traffic package '{package_id}'")
    warm = 0 if pk.hours >= 24 else td.warmup_min * 60
    clock = (pk.start - warm / 3600.0) % 24
    dd = int(pk.hours * 3600 + warm)
    return clock, dd, dd + 1800


def city_demand(network_id: str) -> dict:
    """Demand levels, profiles and peak rates of a city (synthetic config or measured; see realdata)."""
    from src.api.realdata import demand_settings

    return demand_settings(network_id, CFG)


def build_scenario(body: ScenarioIn) -> Scenario:
    nid = body.network_id or CFG.study_area.id
    td = CFG.traffic_day
    dem = city_demand(nid)
    levels, profiles, peak_vph = dem["levels"], dem["profiles"], dem["peak_vph"]
    clock = body.clock_start
    if body.package:
        clock, dd, maxd = package_window(body.package)
        vph = int(body.vehicles_per_hour or peak_vph.get(body.vehicle_mix, levels["peak"]))
        prof, lvl = "diurnal", None
    else:
        if body.level and body.level in levels and not body.vehicles_per_hour:
            vph, prof, lvl = levels[body.level], profiles[body.level], body.level
        else:
            vph, prof, lvl = int(body.vehicles_per_hour or 0), body.demand_profile, None
        if prof == "diurnal" and not body.vehicles_per_hour and td is not None:
            vph = peak_vph.get(body.vehicle_mix, vph)
        dd = int(body.demand_duration or CFG.simulation.demand_duration)
        maxd = dd + (CFG.simulation.max_duration - CFG.simulation.demand_duration)
    if body.disruptions:
        incs = [to_incident(d) for d in body.disruptions]
    elif body.closure_edge:
        incs = [Incident(edges=(body.closure_edge,), start=int(body.closure_start), end=body.closure_end)]
    else:
        incs = []
    events = tuple(DemandEvent(e.poi, int(e.start), int(e.end), int(e.vehicles), e.direction, e.mix)
                   for e in body.events)
    pol = None
    if body.policy is not None and (body.policy.odd_even or body.policy.bus_shift or body.policy.truck_ban):
        tb = tuple(float(x) for x in body.policy.truck_ban) if body.policy.truck_ban else None
        pol = Policy(float(body.policy.odd_even), float(body.policy.bus_shift), tb)
    em = None
    if body.emergency is not None:
        em = Emergency(body.emergency.origin, body.emergency.destination, int(body.emergency.depart),
                       bool(body.emergency.preemption))
    sc = Scenario(name=body.name[:80] or "Web scenario", network_id=nid, vehicles_per_hour=vph, seed=int(body.seed),
                  demand_profile=prof, demand_level=lvl, demand_duration=dd, max_duration=maxd,
                  incident=incs[0] if incs else None,
                  response=Response(body.response, body.compliance, body.period, body.min_gain,
                                    split=tuple(float(x) for x in body.split)),
                  signal_plan=body.signal_plan, clock_start=clock, day_type=body.day_type,
                  vehicle_mix=body.vehicle_mix, weather=body.weather, extra_incidents=tuple(incs[1:]),
                  events=events, policy=pol, emergency=em)
    geo = _geometry_df(nid)
    tls_ids = {t.getID() for t in _net(nid).getTrafficLights()}
    sc.validate(set(geo["edge"]), tls_ids)
    for inc in sc.incidents:
        if inc.start >= dd:
            raise ScenarioError("the closure must start before the end of the demand period")
    if sc.incident is not None and sc.response.name == "predictive" and not forecast_model_path(5, nid).exists():
        raise ScenarioError("the ML-predictive strategy needs a model trained for this city (python cli.py experiment ml)")
    if body.baseline_mode not in BASELINE_MODES:
        raise ScenarioError(f"baseline_mode must be one of {BASELINE_MODES}")
    return sc


def _run_subprocess(job: dict, sc: Scenario, label: str) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="udt_job_"))
    scf, prog, res = tmp / "scenario.json", tmp / "progress.json", tmp / "result.json"
    scf.write_text(json.dumps(sc.to_dict()), encoding="utf-8")
    cmd = [sys.executable, str(PROJECT_ROOT / "cli.py"), "run", "--scenario-json", str(scf), "--progress-file",
           str(prog), "--result-file", str(res), "--trajectories", "--source", "dashboard"]
    with open(tmp / "stdout.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=PROJECT_ROOT, stdout=log, stderr=subprocess.STDOUT)
        while proc.poll() is None:
            if prog.exists():
                try:
                    p = json.loads(prog.read_text(encoding="utf-8"))
                    with JOBS_LOCK:
                        job["stage"] = label
                        job["progress"] = min(p["t"] / max(p["tmax"], 1), 1.0)
                        job["sim_time"] = p["t"]
                        job["running_vehicles"] = p.get("running", 0)
                except (json.JSONDecodeError, OSError, KeyError):
                    pass
            time.sleep(0.3)
    if res.exists():
        return json.loads(res.read_text(encoding="utf-8"))
    tail = (tmp / "stdout.log").read_text(encoding="utf-8", errors="replace")[-1500:]
    return {"status": "failed", "error": f"simulation process exited with code {proc.returncode}", "log": tail}


def _job_worker(job_id: str, sc: Scenario, with_baseline: bool, baseline_mode: str = "normal") -> None:
    from src.simulation.runner import run_id_for

    job = JOBS[job_id]
    try:
        r = _run_subprocess(job, sc, "scenario")
        with JOBS_LOCK:
            job["result"] = r
        if r.get("status") != "ok":
            with JOBS_LOCK:
                job.update(status="failed", error=r.get("error"), log=r.get("log"))
            return
        base = _baseline_of(sc, baseline_mode)
        if with_baseline and run_id_for(CFG, base) != r.get("run_id"):
            with JOBS_LOCK:
                job.update(progress=0.0, stage="baseline")
            b = _run_subprocess(job, base, "baseline")
            with JOBS_LOCK:
                job["baseline"] = b
        with JOBS_LOCK:
            job.update(status="done", progress=1.0)
    except Exception as exc:  # pragma: no cover - defensive
        with JOBS_LOCK:
            job.update(status="failed", error=f"{type(exc).__name__}: {exc}")


@app.post("/api/runs")
def create_run(body: ScenarioIn) -> dict:
    try:
        sc = build_scenario(body)
    except (ScenarioError, ValueError) as exc:
        raise HTTPException(422, f"Invalid scenario: {exc}") from exc
    job_id = uuid.uuid4().hex[:12]
    submit_job({"job_id": job_id, "stage": "scenario", "progress": 0.0, "scenario": sc.to_dict()},
               _job_worker, job_id, sc, body.with_baseline, body.baseline_mode)
    return {"job_id": job_id}


@app.post("/api/runs/{run_id}/animate")
def animate_run(run_id: str) -> dict:
    """Re-simulate a stored run with trajectory recording (deterministic: same metrics)."""
    sc = Scenario.from_dict(read_json(run_folder(run_id) / "scenario.json"))
    if sc.incident is not None and sc.response.name == "predictive":
        raise HTTPException(422, "replay of ML-predictive runs is not supported from the web app")
    job_id = uuid.uuid4().hex[:12]
    submit_job({"job_id": job_id, "stage": "scenario", "progress": 0.0, "scenario": sc.to_dict()},
               _job_worker, job_id, sc, False)
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            raise HTTPException(404, "unknown job")
        return _clean(dict(job))


# ---------------------------------------------------------------- analysis
@app.get("/api/experiments/tables")
def tables(network_id: str | None = None) -> dict:
    if network_id is not None:
        net_path(network_id)
    d = CFG.tables_dir_for(network_id)
    return {"tables": sorted(p.name for p in d.glob("*.csv")) if d.exists() else []}


@app.get("/api/experiments/tables/{name}")
def table(name: str, network_id: str | None = None) -> dict:
    if "/" in name or "\\" in name or not name.endswith(".csv"):
        raise HTTPException(400, "invalid table name")
    if network_id is not None:
        net_path(network_id)
    p = CFG.tables_dir_for(network_id) / name
    if not p.exists():
        raise HTTPException(404, "table not found")
    df = pd.read_csv(p)
    return _clean({"name": name, "columns": list(df.columns), "rows": df.to_dict("records")})


@app.get("/api/experiments")
def experiments() -> dict:
    return _clean({"experiments": registry().experiments().to_dict("records")})


@app.get("/api/ml/report")
def ml_report(network_id: str | None = None) -> dict:
    if network_id is not None:
        net_path(network_id)
    p = CFG.models_dir_for(network_id) / "training_report.json"
    if not p.exists():
        raise HTTPException(404, "model not trained yet for this city")
    return _clean(read_json(p))


FORECAST_HORIZONS = (5, 15, 30)      # minutes; 15/30 from experiment E1b
TARGET_WINDOW_MIN = 5                # the models predict the mean over the last 5 min before the horizon


def forecast_model_path(horizon: int, network_id: str | None = None):
    name = "congestion_model.joblib" if horizon == 5 else f"congestion_model_h{horizon}.joblib"
    return CFG.models_dir_for(network_id) / name


@functools.lru_cache(maxsize=3)
def _predictor(path: str, mtime: float):
    from src.models.congestion import CongestionPredictor

    return CongestionPredictor.load(path)


@app.get("/api/ml/forecast")
def ml_forecast(run_id: str, t: float, horizon: int = 5) -> dict:
    if horizon not in FORECAST_HORIZONS:
        raise HTTPException(400, f"horizon must be one of {FORECAST_HORIZONS}")
    d = run_folder(run_id)
    sc = read_json(d / "scenario.json")
    mp = forecast_model_path(horizon, sc["network_id"])
    if not mp.exists():
        raise HTTPException(409, f"no {horizon}-min forecasting model trained for this city yet")
    es = pd.read_parquet(d / "edge_states.parquet")
    pred = _predictor(str(mp), mp.stat().st_mtime).predict_frame(es[es["t"] <= t])
    geo = _geometry_df(sc["network_id"]).set_index("edge")
    lo = t + (horizon - TARGET_WINDOW_MIN) * 60
    win = es[(es["t"] > lo) & (es["t"] <= t + horizon * 60) & (es["mean_veh"] > 0)]
    w = (win["mean_speed"] * win["mean_veh"]).groupby(win["edge"]).sum() / win.groupby("edge")["mean_veh"].sum()
    actual = (w / geo["speed_limit"].reindex(w.index)).clip(0, 1.5)
    pred = pred.assign(actual=pred["edge"].map(actual).fillna(1.0))
    mae_m = float(np.mean(np.abs(pred["pred_rel_speed"] - pred["actual"]))) if len(pred) else None
    mae_p = float(np.mean(np.abs(pred["rel_speed_roll5"] - pred["actual"]))) if len(pred) else None
    complete = bool(len(es) and es["t"].max() >= t + horizon * 60)
    return _clean({"t": t, "horizon_min": horizon, "edges": pred["edge"].tolist(),
                   "pred": pred["pred_rel_speed"].round(3).tolist(), "actual": pred["actual"].round(3).tolist(),
                   "persistence": pred["rel_speed_roll5"].round(3).tolist(),
                   "mae_model": mae_m, "mae_persistence": mae_p, "actual_complete": complete,
                   "available_horizons": [h for h in FORECAST_HORIZONS if forecast_model_path(h, sc["network_id"]).exists()]})


@app.get("/api/figures/{name}")
def figure(name: str):
    if "/" in name or "\\" in name or not name.endswith(".png"):
        raise HTTPException(400, "invalid figure name")
    p = CFG.paths.reports_dir / "figures" / name
    if not p.exists():
        raise HTTPException(404, "figure not found")
    return FileResponse(p)


# ------------------------------------------------- version-2 feature API
from src.api.features import router as features_router  # noqa: E402  (imports this module)
from src.api.realdata import router as realdata_router  # noqa: E402

app.include_router(features_router)
app.include_router(realdata_router)


# ------------------------------------------------------- frontend (built)
if FRONTEND_DIST.exists():
    # Module workers require a JavaScript MIME type. Windows can get this mapping from the registry.
    mimetypes.add_type("text/javascript", ".mjs")
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):      # unknown API route: JSON 404, not the app
            raise HTTPException(404, "unknown API route")
        f = FRONTEND_DIST / full_path
        if full_path and f.is_file() and FRONTEND_DIST in f.resolve().parents:
            return FileResponse(f)
        # index.html names the hashed bundles of the current build: never serve a stale copy from cache
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
