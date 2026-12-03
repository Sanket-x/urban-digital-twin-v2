"""Isolated, chronological real-data benchmark; never installs or replaces app models."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

FEATURES = ["id", "weekday", "slot", "sin_time", "cos_time", "current", "lag_15", "lag_30",
            "lag_45", "lag_day", "lag_week", "recent_mean", "recent_change", "historical"]
TARGETS = {"count": "vehicles/15min", "ocupacion": "percentage points", "vmed": "km/h (reported speeds)"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def clean_measurements(raw: pd.DataFrame, target: str) -> tuple[pd.DataFrame, dict]:
    """Preserve invalid readings as NaN, and reject ambiguous timestamps."""
    if raw.duplicated(["id", "fecha"]).any():
        raise ValueError("Duplicate detector timestamps must be resolved before evaluation")
    d = raw[["id", "fecha", target, "valid"]].copy()
    aligned = (d.fecha.dt.minute % 15 == 0) & (d.fecha.dt.second == 0) & (d.fecha.dt.microsecond == 0)
    if not aligned.all():
        raise ValueError("Measurements must have exact 15-minute timestamps")
    good = d.valid.fillna(False) & np.isfinite(d[target]) & d[target].ge(0)
    if "error" in raw:
        good &= raw.error.eq("N")
    if "periodo_integracion" in raw:
        good &= raw.periodo_integracion.ge(15)
    if target == "ocupacion":
        good &= d[target].le(100)
    if target == "vmed":
        # Zero indicates unavailable speeds for urban detectors in this source.
        good &= d[target].gt(0)
    d.loc[~good, target] = np.nan
    return d.sort_values(["id", "fecha"]).reset_index(drop=True), {
        "raw_rows": len(d), "usable_values": int(good.sum()), "excluded_values": int((~good).sum()),
        "detectors": int(d.id.nunique()), "first": str(d.fecha.min()), "last": str(d.fecha.max()),
        "full_integration_required": "periodo_integracion" in raw,
    }


def forecast_frame(raw: pd.DataFrame, target: str, horizon: int,
                   train_end: str = "2026-08-01", validation_end: str = "2026-09-01") -> tuple[pd.DataFrame, dict]:
    """Use completed interval t to forecast t+h; exact joins never bridge gaps.

    Forecast issuance is at receipt of the completed t interval. Reporting latency is not modelled.
    Boundaries purge labels so no training/validation target crosses into the next partition.
    """
    if horizon not in (15, 30):
        raise ValueError("Supported horizons: 15 and 30 minutes")
    d, quality = clean_measurements(raw, target)
    series = d.set_index(["id", "fecha"])[target]
    x = d[["id", "fecha"]].copy()

    def at(offset: int) -> np.ndarray:
        idx = pd.MultiIndex.from_arrays([d.id, d.fecha + pd.Timedelta(minutes=offset)])
        return series.reindex(idx).to_numpy(float)

    x["current"] = at(0)
    for offset, name in [(-15, "lag_15"), (-30, "lag_30"), (-45, "lag_45"),
                         (horizon - 1440, "lag_day"), (horizon - 10080, "lag_week")]:
        x[name] = at(offset)
    x["recent_mean"] = x[["current", "lag_15", "lag_30", "lag_45"]].mean(axis=1)
    x["recent_change"] = x.current - x.lag_15
    x["target_time"] = x.fecha + pd.Timedelta(minutes=horizon)
    x["y"] = at(horizon)
    x["weekday"] = x.target_time.dt.dayofweek
    x["slot"] = x.target_time.dt.hour * 4 + x.target_time.dt.minute // 15
    x["sin_time"] = np.sin(2 * np.pi * x.slot / 96)
    x["cos_time"] = np.cos(2 * np.pi * x.slot / 96)
    train_cut, val_cut = pd.Timestamp(train_end), pd.Timestamp(validation_end)
    if train_cut >= val_cut:
        raise ValueError("train_end must precede validation_end")
    x["split"] = np.select([
        (x.fecha < train_cut) & (x.target_time < train_cut),
        (x.fecha >= train_cut) & (x.target_time < val_cut), x.fecha >= val_cut,
    ], ["train", "validation", "test"], default="purged")
    hist = d[(d.fecha < train_cut) & d[target].notna()].copy()
    hist["weekday"] = hist.fecha.dt.dayofweek
    hist["slot"] = hist.fecha.dt.hour * 4 + hist.fecha.dt.minute // 15
    stats = hist.groupby(["id", "weekday", "slot"])[target].agg(["sum", "count"])
    profile = stats["sum"] / stats["count"]
    key = pd.MultiIndex.from_frame(x[["id", "weekday", "slot"]])
    x["historical"] = profile.reindex(key).to_numpy()
    # Leave the training label out of its historical target encoding.
    training = x.split.eq("train") & x.y.notna()
    hs = stats["sum"].reindex(key).to_numpy()
    hn = stats["count"].reindex(key).to_numpy()
    x.loc[training, "historical"] = ((hs[training] - x.loc[training, "y"]) /
                                     np.maximum(hn[training] - 1, 1))
    detector_mean = hist.groupby("id")[target].mean()
    x["historical"] = x.historical.fillna(x.id.map(detector_mean))
    supported = x.id.isin(detector_mean.index)
    quality["unsupported_detector_rows"] = int((~supported).sum())
    quality["purged_boundary_rows"] = int(x.split.eq("purged").sum())
    keep = supported & x.y.notna() & x.historical.notna() & x.split.ne("purged")
    quality["scored_rows"] = int(keep.sum())
    return x[keep].reset_index(drop=True), quality


def metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    return {"mae": float(mean_absolute_error(y, pred)),
            "rmse": float(np.sqrt(mean_squared_error(y, pred))), "r2": float(r2_score(y, pred)), "n": len(y)}


def day_comparison(d: pd.DataFrame, pred: np.ndarray, base: np.ndarray, draws: int = 2000) -> dict:
    """Resample paired days instead of treating correlated detector rows as independent."""
    err = pd.DataFrame({"day": d.target_time.dt.normalize(), "error": np.abs(d.y.to_numpy() - pred),
                        "baseline": np.abs(d.y.to_numpy() - base)}).groupby("day").mean()
    diff = (err.error - err.baseline).to_numpy()
    rng = np.random.default_rng(20261116)
    samples = rng.choice(diff, size=(draws, len(diff)), replace=True).mean(axis=1)
    return {"days": len(err), "mean_daily_mae_difference": float(diff.mean()),
            "difference_ci95": np.quantile(samples, [0.025, 0.975]).tolist(),
            "days_improved": int((diff < 0).sum()), "daily_mae": float(err.error.mean())}


def benchmark(raw: pd.DataFrame, out: Path, max_train_rows: int = 180_000) -> dict:
    """Two predeclared candidates, August selection, September scoring on common rows."""
    import joblib

    if max_train_rows < 100:
        raise ValueError("max_train_rows must be at least 100")
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for target, unit in TARGETS.items():
        for horizon in (15, 30):
            print(f"Real-data benchmark: {target}, +{horizon} min", flush=True)
            frame, quality = forecast_frame(raw, target, horizon)
            train = frame[frame.split == "train"]
            val = frame[frame.split == "validation"]
            test = frame[frame.split == "test"]
            if min(len(train), len(val), len(test)) < 100:
                raise ValueError(f"Insufficient data in calendar partitions for {target}")
            sample = train.sample(n=min(max_train_rows, len(train)), random_state=42)
            vp = val.current.fillna(val.historical).to_numpy()
            tp = test.current.fillna(test.historical).to_numpy()
            candidates, scores = {}, {}
            for name, leaves in [("hgb_15", 15), ("hgb_31", 31)]:
                model = HistGradientBoostingRegressor(max_iter=100, max_leaf_nodes=leaves,
                                                      learning_rate=0.1, l2_regularization=1.0,
                                                      early_stopping=False, random_state=42)
                model.fit(sample[FEATURES], sample.y)
                pred = model.predict(val[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
                candidates[name] = (model, pred)
                scores[name] = float(mean_absolute_error(val.y, pred))
            selected = min(scores, key=scores.get)
            model, val_pred = candidates[selected]
            pred = model.predict(test[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
            val_bases = {"persistence": vp, "historical": val.historical.to_numpy(),
                         "previous_week": val.lag_week.fillna(val.historical).to_numpy()}
            test_bases = {"persistence": tp, "historical": test.historical.to_numpy(),
                          "previous_week": test.lag_week.fillna(test.historical).to_numpy()}
            baseline = min(val_bases, key=lambda k: mean_absolute_error(val.y, val_bases[k]))
            q = float(np.quantile(np.abs(val.y.to_numpy() - val_pred), 0.8, method="higher"))
            lower = np.maximum(0, pred - q)
            upper = np.minimum(100, pred + q) if target == "ocupacion" else pred + q
            stress = []
            live = [c for c in FEATURES if c.startswith("lag_") or c in
                    ("current", "recent_mean", "recent_change")]
            for share in (0.1, 0.2):
                degraded = test[FEATURES].copy()
                mask = np.random.default_rng(77).random(len(test)) < share
                degraded.loc[mask, live] = np.nan
                p = model.predict(degraded).clip(0, 100 if target == "ocupacion" else None)
                stress.append({"missing_input_share": share, **metrics(test.y.to_numpy(), p)})
            daily = pd.DataFrame({"date": test.target_time.dt.strftime("%Y-%m-%d"),
                                  "absolute_error": np.abs(test.y.to_numpy() - pred),
                                  "baseline_absolute_error": np.abs(test.y.to_numpy() - test_bases[baseline])})
            daily.groupby("date").mean().to_csv(out / f"real_{target}_{horizon}min_daily.csv")
            model_dir = out / "models"
            model_dir.mkdir(exist_ok=True)
            joblib.dump({"model": model, "features": FEATURES, "target": target, "horizon_minutes": horizon,
                         "interval_radius_80": q}, model_dir / f"real_{target}_{horizon}min.joblib")
            row = {"target": target, "unit": unit, "horizon_minutes": horizon, "selected_model": selected,
                   "validation_mae": scores, "selected_baseline": baseline,
                   "model": metrics(test.y.to_numpy(), pred),
                   "baselines": {k: metrics(test.y.to_numpy(), p) for k, p in test_bases.items()},
                   "paired_days_vs_selected_baseline": day_comparison(test, pred, test_bases[baseline]),
                   "interval80": {"radius": q, "coverage": float(((test.y >= lower) & (test.y <= upper)).mean()),
                                  "mean_width": float((upper - lower).mean()),
                                  "method": "August residual quantile; coverage under drift is empirical"},
                   "stress": stress, "quality": quality,
                   "split_rows": {k: int((frame.split == k).sum()) for k in ("train", "validation", "test")},
                   "fit_rows": len(sample), "test_detectors": int(test.id.nunique()),
                   "partitions": {k: {"first_issue": str(g.fecha.min()), "last_issue": str(g.fecha.max()),
                                      "last_target": str(g.target_time.max())}
                                  for k, g in frame.groupby("split")}}
            results.append(row)
            # Each completed task is recoverable if the computer disconnects.
            import json

            (out / f"real_{target}_{horizon}min.json").write_text(json.dumps(row, indent=2, allow_nan=False),
                                                                 encoding="utf-8")
            print(f"  {selected}: test MAE {row['model']['mae']:.4f}; {baseline} "
                  f"{row['baselines'][baseline]['mae']:.4f}", flush=True)
    return {"kind": "measured_data_forecasting", "train": "April-July 2026", "validation": "August 2026",
            "test": "September 2026", "selection": "August MAE only; fixed candidates; no September refit",
            "generalization": "Unseen dates at known detectors; not unseen-road or field-control validation",
            "limitations": ["One city and one chronological split",
                            "M-30 speeds scored only where the source reports positive speeds",
                            "Issuance assumes receipt of the completed interval; reporting delay is unmodelled",
                            "Intervals have empirical coverage, without a guarantee under distribution shift",
                            "Observations are repeated link counts, not unique network trips"], "results": results}
