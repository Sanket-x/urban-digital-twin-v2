"""City registry and real measured traffic data for the web app.

Endpoints
---------
* ``GET /api/cities``                               cities for the selector (config/networks.yaml)
* ``GET /api/networks/{id}/detectors``              detector locations, matched road and data quality
* ``GET /api/networks/{id}/observed/days``          days with data (date, weekday, total vehicles)
* ``GET /api/networks/{id}/observed?date=...``      15-minute counts / occupancy / speed of every detector
* ``GET /api/networks/{id}/observed/profile``       mean weekday and weekend 15-minute profiles

Real data: Ayuntamiento de Madrid open data (CC BY 4.0). Counts are vehicles per 15 minutes
(published intensity in veh/h divided by 4); occupancy in %; speed only on M-30 detectors.
"""
from __future__ import annotations

import functools
import json
import threading
from datetime import date
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
import yaml
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response

from src.config import PROJECT_ROOT

router = APIRouter(prefix="/api")
REGISTRY = PROJECT_ROOT / "config" / "networks.yaml"
MADRID_FORECAST_DEMO = {"day": "2026-09-30", "detector": 6650}
ArtifactRevision = tuple[Path, int, int]
_COUNTS_LOCK = threading.Lock()


@functools.lru_cache(maxsize=1)
def cities() -> list[dict]:
    if not REGISTRY.exists():
        return []
    return list((yaml.safe_load(REGISTRY.read_text(encoding="utf-8")) or {}).get("networks", []))


def city(network_id: str) -> dict:
    for c in cities():
        if c["id"] == network_id:
            return c
    raise HTTPException(404, f"unknown city/network {network_id}")


def observed_demand(network_id: str) -> dict | None:
    """Demand estimated from real counts (scripts/madrid_demand.py); None for synthetic-demand cities."""
    p = PROJECT_ROOT / "networks" / network_id / "observed_demand.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def demand_settings(network_id: str, cfg) -> dict:
    """Demand levels, profiles and 24-hour curve of a city.

    Synthetic-demand cities use the configuration (config/default.yaml); cities with real counts use
    the levels and measured day curve written next to their network by scripts/madrid_demand.py.
    """
    obs = observed_demand(network_id)
    td = cfg.traffic_day
    if obs is None:
        return {"source": "synthetic", "levels": dict(cfg.demand.levels), "profiles": dict(cfg.demand.profiles),
                "weekday": list(td.weekday) if td else None, "weekend": list(td.weekend) if td else None,
                "peak_vph": dict(td.peak_vph) if td else {}, "observed": None}
    day = json.loads((PROJECT_ROOT / "networks" / network_id / "traffic_day.json").read_text(encoding="utf-8"))
    return {"source": "observed", "levels": obs["levels"], "profiles": obs["profiles"],
            "weekday": day["weekday"], "weekend": day["weekend"],
            "peak_vph": {k: obs["levels"]["peak"] for k in (td.peak_vph if td else {"car_only": 0})},
            "observed": obs}


@router.get("/cities")
def list_cities() -> dict:
    from src.api.server import registry

    run_counts = registry().completed_counts()
    out = []
    for c in cities():
        net = PROJECT_ROOT / "networks" / c["id"] / "network.net.xml"
        if not net.exists():
            continue
        n_runs = run_counts.get(c["id"], 0)
        counts = c.get("counts")
        obs = observed_demand(c["id"])
        val = ((obs or {}).get("calibration") or {}).get("validation") or {}
        out.append({"id": c["id"], "label": c["label"], "country": c.get("country"), "kind": c.get("kind", "demo"),
                    "data": c.get("data"), "runs": n_runs, "simulation_ready": n_runs > 0,
                    "utc_offset_h": c.get("utc_offset_h"), "sky_date": c.get("sky_date"),
                    "has_real_data": bool(counts and (PROJECT_ROOT / counts).exists()),
                    "demand": "observed" if obs else "synthetic",
                    "calibration": None if obs is None else {
                        "calibrated": bool(obs.get("calibrated")), "geh_lt5_share": val.get("geh_lt5_share"),
                        "r2": val.get("r2"), "target_share": 0.85}})
    return {"cities": out}


def _revision(path: Path) -> ArtifactRevision:
    stat = path.stat()
    return path, stat.st_mtime_ns, stat.st_size


def _dataset(network_id: str, key: str, error: str) -> ArtifactRevision:
    file = city(network_id).get(key)
    try:
        if file:
            return _revision(PROJECT_ROOT / file)
    except FileNotFoundError:
        pass
    raise HTTPException(404, error)


def _counts_source(network_id: str) -> ArtifactRevision:
    return _dataset(network_id, "counts", "no real traffic data for this network")


def _counts(source: ArtifactRevision) -> pd.DataFrame:
    # Days, detector metadata and profiles request the same large file at startup.
    with _COUNTS_LOCK:
        return _load_counts(source)


@functools.lru_cache(maxsize=4)
def _load_counts(source: ArtifactRevision) -> pd.DataFrame:
    df = pd.read_parquet(source[0], columns=["id", "fecha", "count", "ocupacion", "vmed", "valid"])
    df["date"] = df["fecha"].dt.strftime("%Y-%m-%d")
    df["slot"] = (df["fecha"].dt.hour * 4 + df["fecha"].dt.minute // 15).astype("int16")
    return df


@functools.lru_cache(maxsize=4)
def _detectors(source: ArtifactRevision) -> pd.DataFrame:
    return pd.read_csv(source[0])


def _clean(v):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) else v


@router.get("/networks/{network_id}/detectors")
def detectors(network_id: str) -> dict:
    return _detector_payload(network_id, _dataset(network_id, "detectors", "no detectors for this network"),
                             _counts_source(network_id))


@functools.lru_cache(maxsize=4)
def _detector_payload(network_id: str, detector_source: ArtifactRevision, counts_source: ArtifactRevision) -> dict:
    det = _detectors(detector_source)
    df = _counts(counts_source)
    days = df["date"].nunique()
    v = df[df["valid"]]
    comp = (v.groupby("id").size() / (days * 96)).to_dict()
    wk = v[(v["fecha"].dt.dayofweek < 5) & (v["slot"].between(32, 39))]          # 08:00-10:00
    peak = (wk.groupby("id")["count"].mean() * 4).to_dict()                         # veh/h
    has_speed = set(v.loc[v["vmed"] > 0, "id"].unique())
    out = []
    for r in det.itertuples():
        out.append({"id": int(r.id), "name": str(r.nombre), "type": str(r.tipo_elem), "lon": float(r.lon),
                    "lat": float(r.lat), "edge": None if pd.isna(r.edge) else str(r.edge),
                    "direction": None if pd.isna(r.direction) else str(r.direction), "method": str(r.method),
                    "completeness": _clean(round(float(comp.get(r.id, 0.0)), 3)),
                    "weekday_peak_vph": _clean(round(float(peak[r.id]), 0)) if r.id in peak else None,
                    "has_speed": int(r.id) in has_speed})
    return {"network_id": network_id, "detectors": out,
            "source": city(network_id).get("data"), "matched": int(det["edge"].notna().sum()), "total": int(len(det))}


@router.get("/networks/{network_id}/observed/days")
def observed_days(network_id: str) -> dict:
    days = _days_payload(_counts_source(network_id))
    reply = {"days": days}
    if (network_id == "madrid_core" and _forecast_path().is_file()
            and any(day["date"] == MADRID_FORECAST_DEMO["day"] for day in days)):
        reply["forecast_replay"] = MADRID_FORECAST_DEMO
    return reply


@functools.lru_cache(maxsize=4)
def _days_payload(source: ArtifactRevision) -> list[dict]:
    df = _counts(source)
    v = df[df["valid"]]
    g = v.groupby("date").agg(vehicles=("count", "sum"), detectors=("id", "nunique")).reset_index()
    g["weekday"] = pd.to_datetime(g["date"]).dt.day_name()
    return [{"date": r.date, "weekday": r.weekday, "vehicles": int(r.vehicles), "detectors": int(r.detectors)}
            for r in g.itertuples()]


@router.get("/networks/{network_id}/observed")
def observed(network_id: str, date: str) -> Response:
    return Response(_observed_payload(_counts_source(network_id), date), media_type="application/json")


@functools.lru_cache(maxsize=16)
def _observed_payload(source: ArtifactRevision, date: str) -> bytes:
    df = _counts(source)
    d = df[df["date"] == date]
    if d.empty:
        raise HTTPException(404, f"no data for {date}")
    ids = sorted(d["id"].unique().tolist())
    idx = {i: k for k, i in enumerate(ids)}
    cnt = np.full((96, len(ids)), np.nan)
    occ = np.full((96, len(ids)), np.nan)
    spd = np.full((96, len(ids)), np.nan)
    v = d[d["valid"]]
    cols = v["id"].map(idx).to_numpy()
    rows = v["slot"].to_numpy()
    cnt[rows, cols] = v["count"].to_numpy()
    occ[rows, cols] = v["ocupacion"].to_numpy()
    s = v["vmed"].to_numpy(dtype=float)
    spd[rows, cols] = np.where(s > 0, s, np.nan)

    def mat(a, nd=1):
        return [[None if not np.isfinite(x) else round(float(x), nd) for x in row] for row in a]

    return JSONResponse({"date": date, "weekday": pd.Timestamp(date).day_name(), "slot_minutes": 15, "detectors": ids,
                         "count": mat(cnt), "occupancy": mat(occ, 0), "speed": mat(spd, 0),
                         "total_by_slot": [None if not np.isfinite(x) else round(float(x), 0)
                                           for x in np.nansum(cnt, axis=1)]}).body


@router.get("/networks/{network_id}/observed/profile")
def observed_profile(network_id: str) -> dict:
    return _profile_payload(_counts_source(network_id))


@functools.lru_cache(maxsize=4)
def _profile_payload(source: ArtifactRevision) -> dict:
    df = _counts(source)
    v = df[df["valid"]].copy()
    v["weekday"] = v["fecha"].dt.dayofweek < 5
    per_day = v.groupby(["date", "weekday", "slot"])["count"].sum().reset_index()
    prof = per_day.groupby(["weekday", "slot"])["count"].mean().unstack(0)
    return {"slot_minutes": 15,
            "weekday": [round(float(x), 0) for x in prof.get(True, pd.Series(np.zeros(96))).reindex(range(96)).fillna(0)],
            "weekend": [round(float(x), 0) for x in prof.get(False, pd.Series(np.zeros(96))).reindex(range(96)).fillna(0)],
            "days": int(v["date"].nunique())}


def _forecast_path() -> Path:
    return PROJECT_ROOT / "data/processed/madrid_forecast_replay.parquet"


@router.get("/networks/{network_id}/observed/forecast")
def observed_forecast(network_id: str, day: date, detector: int = Query(gt=0),
                      metric: Literal["flow", "occupancy", "speed"] = "flow", horizon: int = 15) -> dict:
    city(network_id)
    if horizon not in (15, 30):
        raise HTTPException(422, "forecast horizon must be 15 or 30 minutes")
    unit = {"flow": "vehicles / 15 min", "occupancy": "%", "speed": "km/h"}[metric]
    reply = {"rows": [], "unit": unit, "nominal_coverage": .8, "clock": "Europe/Madrid"}
    clock_day = day.isoformat()
    if network_id == "madrid_core" and clock_day.startswith("2026-09-"):
        try:
            source = _revision(_forecast_path())
        except FileNotFoundError:
            return reply
        reply["rows"] = _forecast_rows(source, clock_day, detector, metric, horizon)
    return reply


@functools.lru_cache(maxsize=384)
def _forecast_rows(source: ArtifactRevision, day: str, detector: int, metric: str, horizon: int) -> list[dict]:
    cols = ["slot", "target_time", "point", "low", "high", "reading_age_minutes"]
    df = pd.read_parquet(source[0], columns=cols, filters=[("day", "==", day), ("detector", "==", detector),
                                                         ("metric", "==", metric), ("horizon", "==", horizon)])
    return [{"slot": r.slot, "target_time": r.target_time, "point": round(r.point, 2),
             "low": round(r.low, 2), "high": round(r.high, 2),
             "reading_age_minutes": r.reading_age_minutes if r.reading_age_minutes >= 0 else None}
            for r in df.sort_values("slot").itertuples(index=False)]
