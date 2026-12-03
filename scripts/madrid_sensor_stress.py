"""Stress the six frozen Madrid forecasts on October inputs and keep the original labels."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from src.experiments.madrid_validation import FEATURES, forecast_frame, sha256  # noqa: E402

OCTOBER = pd.Timestamp("2026-10-01")
NOVEMBER = pd.Timestamp("2026-11-01")
TAPS = [("current", 0), ("lag_15", 15), ("lag_30", 30), ("lag_45", 45), ("lag_day", 1440), ("lag_week", 10080)]


def affected(times: pd.Series, ids: pd.Series, intervals: list[tuple[pd.Timestamp, pd.Timestamp, set[int]]]) -> np.ndarray:
    mask = np.zeros(len(times), dtype=bool)
    for start, end, selected in intervals:
        mask |= (times.ge(start) & times.lt(end) & ids.isin(selected)).to_numpy()
    return mask


def stress(frame: pd.DataFrame, horizon: int, intervals=(), delay: int = 0, stale_source=None) -> tuple[pd.DataFrame, np.ndarray]:
    x = frame[FEATURES].copy()
    for name, age in TAPS:
        source_age = age - horizon if name in {"lag_day", "lag_week"} else age
        times = frame.fecha - pd.Timedelta(minutes=source_age)
        mask = affected(times, frame.id, intervals)
        if delay and source_age < delay:
            mask[:] = True
        if stale_source is None:
            x.loc[mask, name] = np.nan
        else:
            x.loc[mask, name] = frame.loc[mask, "id"].map(stale_source).to_numpy()
    recent = ["current", "lag_15", "lag_30", "lag_45"]
    x["recent_mean"] = x[recent].mean(axis=1)
    x["recent_change"] = x.current - x.lag_15
    persistence = x[recent].bfill(axis=1).iloc[:, 0].fillna(x.historical).to_numpy()
    return x, persistence


def scheduled_rows(frame: pd.DataFrame, horizon: int, intervals) -> np.ndarray:
    scope = np.zeros(len(frame), bool)
    for name, age in TAPS:
        source_age = age - horizon if name in {"lag_day", "lag_week"} else age
        scope |= affected(frame.fecha - pd.Timedelta(minutes=source_age), frame.id, intervals)
    return scope


def main() -> None:
    base = ROOT / "reports/madrid_core"
    folder = base / "sensor_stress"
    folder.mkdir(parents=True, exist_ok=True)
    hist = ROOT / "data/processed/madrid_core_counts.parquet"
    october = ROOT / "data/processed/madrid_core_counts_october.parquet"
    registration = base / "confirmation_october/registration.json"
    model_dir = base / "validation/models"
    models = {p.name: sha256(p) for p in sorted(model_dir.glob("*.joblib"))}
    if len(models) != 6 or models != json.loads(registration.read_text())["model_sha256"]:
        raise ValueError("The six forecast models must match the October registration")
    detector_path = ROOT / "experiments/madrid/milestones/m1_2026-11-03/network/detectors.csv"
    truth, _ = unambiguous_clock_rows(pd.concat([pd.read_parquet(hist), pd.read_parquet(october)], ignore_index=True))
    mapping = pd.read_csv(detector_path).dropna(subset=["lat", "lon"]).drop_duplicates("id").set_index("id")
    october_truth = truth[truth.fecha.ge(OCTOBER)].copy()
    if not set(october_truth.id).issubset(mapping.index):
        raise ValueError("October detector coordinates missing")
    p = mapping.loc[sorted(october_truth.id.unique()), ["lat", "lon"]].copy()
    center = p.median()
    distance = (p.lat - center.lat) ** 2 + ((p.lon - center.lon) * np.cos(np.deg2rad(center.lat))) ** 2
    cluster = set(distance.nsmallest(30).index)
    speed = october_truth[october_truth.valid & october_truth.vmed.gt(0)].id.unique()
    speed_cluster = set(distance[distance.index.isin(speed)].nsmallest(8).index)
    impacted = cluster | speed_cluster
    long_start = pd.Timestamp("2026-10-05 00:00")
    long = [(long_start, long_start + pd.Timedelta(days=7), impacted)]
    batch = [(t, t + pd.Timedelta(hours=6), impacted) for t in pd.date_range("2026-10-06 07:00", periods=4, freq="7D")]
    names = ["normal", "week_outage", "four_cluster_outages", "delay_15min", "stuck_feed", "stuck_feed_flagged"]
    protocol = {"models": models, "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in
                (hist, october, detector_path, Path(__file__), registration, ROOT / "src/experiments/madrid_validation.py")},
                "study_month": "2026-10", "cluster_ids": sorted(impacted), "cases": names,
                "case_definitions": {"week_outage": "5–11 October, central detector groups unavailable",
                                     "four_cluster_outages": "6 hours at 07:00 each Tuesday, central detector groups unavailable",
                                     "delay_15min": "Newest interval unavailable for every issuance",
                                     "stuck_feed": "A repeated last pre-outage value for one week at affected detectors",
                                     "stuck_feed_flagged": "Same repeat detected by an external flag and treated as missing"},
                "model_selection_or_refitting": False,
                "limits": "Simulated input disruptions against real October labels. Fault flag is assumed available."}
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    rows = []
    with threadpool_limits(limits=3):
        for target in ("count", "ocupacion", "vmed"):
            eligible = truth.valid.fillna(False) & truth[target].notna() & truth[target].ge(0)
            if target == "vmed":
                eligible &= truth[target].gt(0)
            previous = truth[eligible & truth.fecha.lt(long_start)].sort_values("fecha").groupby("id")[target].last()
            for horizon in (15, 30):
                frame, _ = forecast_frame(truth, target, horizon)
                frame = frame[frame.fecha.ge(OCTOBER) & frame.target_time.lt(NOVEMBER)].copy()
                model = joblib.load(model_dir / f"real_{target}_{horizon}min.joblib")["model"]
                normal = model.predict(frame[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
                y = frame.y.to_numpy()
                for name in names:
                    if name == "normal":
                        changed = np.ones(len(y), bool)
                        forecast = normal
                        baseline = frame.current.fillna(frame.historical).to_numpy()
                    else:
                        schedule = batch if name == "four_cluster_outages" else ([] if name == "delay_15min" else long)
                        x, baseline = stress(frame, horizon, schedule, delay=15 if name == "delay_15min" else 0,
                                             stale_source=previous if name == "stuck_feed" else None)
                        changed = (frame.current.notna().to_numpy() if name == "delay_15min"
                                   else scheduled_rows(frame, horizon, schedule))
                        forecast = model.predict(x).clip(0, 100 if target == "ocupacion" else None)
                    absolute = np.abs(y - forecast)
                    rows.append({"target": target, "ahead_min": horizon, "case": name, "total_rows": len(y),
                                 "affected_rows": int(changed.sum()), "mae_all": float(absolute.mean()),
                                 "mae_affected": float(absolute[changed].mean()) if changed.any() else None,
                                 "normal_mae_same_rows": float(np.abs(y - normal)[changed].mean()) if changed.any() else None,
                                 "available_persistence_mae_same_rows": float(np.abs(y - baseline)[changed].mean()) if changed.any() else None})
                print(f"Scored all outage cases for {target} +{horizon} min", flush=True)
    pd.DataFrame(rows).to_csv(folder / "scores.csv", index=False)
    (folder / "evidence.json").write_text(json.dumps({"protocol": protocol, "scores": rows}, indent=2, allow_nan=False) + "\n",
                                          encoding="utf-8")


if __name__ == "__main__":
    main()
