"""Short-term congestion forecasting models.

Compared methods (selection on the validation split, final numbers on the
held-out test split, which is touched exactly once):

* ``persistence``  - predict that the next 5 minutes look like the last 5
                     (vehicle-weighted mean relative speed over t-4 ... t).
* ``historical``   - mean target per (edge, 10-min time bin) on training runs.
* ``ridge``        - standardised linear regression.
* ``random_forest``- scikit-learn RandomForestRegressor.
* ``hist_gbm``     - scikit-learn HistGradientBoostingRegressor.

Uncertainty: two quantile gradient-boosting models (10 % / 90 %) give an
80 % prediction interval whose empirical coverage is reported on the test set.

All training data come from SUMO simulations driven by SYNTHETIC demand.
The models are therefore validated only against simulated traffic, not
real-world measurements.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, mean_absolute_error,
                             mean_squared_error, r2_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.features.build import (FEATURES, HORIZON, N_LAGS, StaticNetwork, congestion_class,
                                feature_matrix, pivot_states, static_network)

log = logging.getLogger(__name__)
TIME_BIN_S = 600


def regression_metrics(y: np.ndarray, p: np.ndarray) -> dict:
    return {"mae": float(mean_absolute_error(y, p)), "rmse": float(np.sqrt(mean_squared_error(y, p))),
            "r2": float(r2_score(y, p)), "n": int(len(y))}


def class_metrics(y: np.ndarray, p: np.ndarray) -> dict:
    yc, pc = congestion_class(y), congestion_class(p)
    return {"accuracy": float(accuracy_score(yc, pc)),
            "macro_f1": float(f1_score(yc, pc, average="macro", labels=[0, 1, 2], zero_division=0)),
            "confusion": confusion_matrix(yc, pc, labels=[0, 1, 2]).tolist()}


class HistoricalAverage:
    """Mean target per (edge, time bin); falls back to edge mean, then global mean."""

    def fit(self, df: pd.DataFrame) -> "HistoricalAverage":
        b = (df["t"] // TIME_BIN_S).astype(int)
        self.cell = df.groupby([df["edge"], b])["target"].mean().to_dict()
        self.edge = df.groupby("edge")["target"].mean().to_dict()
        self.glob = float(df["target"].mean())
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        b = (df["t"] // TIME_BIN_S).astype(int).to_numpy()
        return np.array([self.cell.get((e, k), self.edge.get(e, self.glob))
                         for e, k in zip(df["edge"].to_numpy(), b)])


def _evaluate_all(preds: dict[str, np.ndarray], df: pd.DataFrame) -> dict:
    y = df["target"].to_numpy()
    changing = (np.abs(df["target"] - df["rel_speed_roll5"]) >= 0.1).to_numpy()
    near_incident = (df["closure_hops"] <= 2).to_numpy()
    out = {}
    for name, p in preds.items():
        m = regression_metrics(y, p)
        m.update(class_metrics(y, p))
        m["mae_changing"] = float(mean_absolute_error(y[changing], p[changing])) if changing.any() else None
        m["n_changing"] = int(changing.sum())
        m["mae_near_incident"] = (float(mean_absolute_error(y[near_incident], p[near_incident]))
                                  if near_incident.any() else None)
        m["n_near_incident"] = int(near_incident.sum())
        out[name] = m
    return out


@dataclass
class TrainingReport:
    best_model: str
    validation: dict
    test: dict
    interval: dict
    importance: list
    data: dict
    timings: dict = field(default_factory=dict)


def train_and_evaluate(train: pd.DataFrame, val: pd.DataFrame, test: pd.DataFrame, seed: int = 0,
                       max_rf_rows: int = 150_000) -> tuple[dict, TrainingReport, pd.DataFrame]:
    """Fit all models, select on validation, evaluate on test. Returns (models, report, test preds)."""
    rng = np.random.default_rng(seed)
    Xtr, ytr = train[FEATURES].to_numpy(), train["target"].to_numpy()
    Xva = val[FEATURES].to_numpy()
    Xte = test[FEATURES].to_numpy()
    timings, models = {}, {}

    t0 = time.perf_counter()
    models["historical"] = HistoricalAverage().fit(train)
    timings["historical"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    models["ridge"] = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(Xtr, ytr)
    timings["ridge"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    sub = rng.choice(len(Xtr), size=min(max_rf_rows, len(Xtr)), replace=False)
    models["random_forest"] = RandomForestRegressor(n_estimators=150, min_samples_leaf=5, max_features=0.5,
                                                    n_jobs=-1, random_state=seed).fit(Xtr[sub], ytr[sub])
    timings["random_forest"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    models["hist_gbm"] = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.06, max_leaf_nodes=63,
                                                       min_samples_leaf=40, l2_regularization=1.0,
                                                       early_stopping=True, validation_fraction=0.1,
                                                       random_state=seed).fit(Xtr, ytr)
    timings["hist_gbm"] = time.perf_counter() - t0

    def predict(name, df, X):
        if name == "persistence":
            return df["rel_speed_roll5"].to_numpy()
        if name == "historical":
            return models["historical"].predict(df)
        return np.clip(models[name].predict(X), 0.0, 1.5)

    names = ["persistence", "historical", "ridge", "random_forest", "hist_gbm"]
    val_preds = {n: predict(n, val, Xva) for n in names}
    val_metrics = _evaluate_all(val_preds, val)
    learned = ["ridge", "random_forest", "hist_gbm"]
    best = min(learned, key=lambda n: val_metrics[n]["mae"])

    # 80 % prediction interval from quantile boosting
    t0 = time.perf_counter()
    q_lo = HistGradientBoostingRegressor(loss="quantile", quantile=0.1, max_iter=300, learning_rate=0.06,
                                         max_leaf_nodes=63, min_samples_leaf=40, random_state=seed).fit(Xtr, ytr)
    q_hi = HistGradientBoostingRegressor(loss="quantile", quantile=0.9, max_iter=300, learning_rate=0.06,
                                         max_leaf_nodes=63, min_samples_leaf=40, random_state=seed).fit(Xtr, ytr)
    models["q10"], models["q90"] = q_lo, q_hi
    timings["quantiles"] = time.perf_counter() - t0

    # ---- single final evaluation on the held-out test split
    test_preds = {n: predict(n, test, Xte) for n in names}
    test_metrics = _evaluate_all(test_preds, test)
    lo, hi = q_lo.predict(Xte), q_hi.predict(Xte)
    yte = test["target"].to_numpy()
    interval = {"nominal": 0.8, "coverage": float(np.mean((yte >= lo) & (yte <= hi))),
                "mean_width": float(np.mean(hi - lo))}

    idx = rng.choice(len(Xte), size=min(20_000, len(Xte)), replace=False)
    pi = permutation_importance(models[best], Xte[idx], yte[idx], n_repeats=3, random_state=seed,
                                scoring="neg_mean_absolute_error", n_jobs=1)
    importance = sorted(({"feature": f, "importance": float(m), "std": float(s)}
                         for f, m, s in zip(FEATURES, pi.importances_mean, pi.importances_std)),
                        key=lambda d: -d["importance"])

    report = TrainingReport(
        best_model=best, validation=val_metrics, test=test_metrics, interval=interval, importance=importance,
        data={"train_rows": int(len(train)), "val_rows": int(len(val)), "test_rows": int(len(test)),
              "train_runs": int(train["run_id"].nunique()), "val_runs": int(val["run_id"].nunique()),
              "test_runs": int(test["run_id"].nunique()), "horizon_min": HORIZON,
              "features": FEATURES,
              "target": "vehicle-weighted mean relative speed (speed / limit) over the next 5 min"},
        timings={k: round(v, 2) for k, v in timings.items()})
    preds = test[["run_id", "edge", "t", "rel_speed", "rel_speed_roll5", "target", "closure_hops"]].copy()
    for n in names:
        preds[f"pred_{n}"] = test_preds[n]
    preds["pi_lo"], preds["pi_hi"] = lo, hi
    return models, report, preds


# ----------------------------------------------------------- persistence
class CongestionPredictor:
    """Wraps the selected model for online use inside the simulation."""

    def __init__(self, model, model_name: str, network_path: str, meta: dict):
        self.model = model
        self.model_name = model_name
        self.network_path = network_path
        self.meta = meta
        self._static: StaticNetwork | None = None

    @property
    def version(self) -> str:
        return self.meta.get("version", "unknown")

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.model, "model_name": self.model_name, "network_path": self.network_path,
                     "meta": self.meta}, path, compress=3)

    @staticmethod
    def load(path: Path) -> "CongestionPredictor":
        d = joblib.load(path)
        return CongestionPredictor(d["model"], d["model_name"], d["network_path"], d["meta"])

    def static(self) -> StaticNetwork:
        if self._static is None:
            import sumolib

            self._static = static_network(sumolib.net.readNet(self.network_path, withInternal=False))
        return self._static

    def predict_frame(self, edge_states: pd.DataFrame) -> pd.DataFrame:
        """Predict t + 5 min relative speed for occupied edges at the last interval."""
        st = self.static()
        A = pivot_states(edge_states, st)
        if len(A["t"]) < N_LAGS + 1:
            return pd.DataFrame(columns=["edge", "pred_rel_speed"])
        X = feature_matrix(A, st, [len(A["t"]) - 1])
        X = X[X["occupied"] & ~X["closed_now"]]
        if X.empty:
            return pd.DataFrame(columns=["edge", "pred_rel_speed"])
        p = np.clip(self.model.predict(X[FEATURES].to_numpy()), 0.02, 1.5)
        return pd.DataFrame({"edge": X["edge"].to_numpy(), "pred_rel_speed": p,
                             "rel_speed": X["rel_speed"].to_numpy(),
                             "rel_speed_roll5": X["rel_speed_roll5"].to_numpy()})

    def predict_travel_times(self, agg, router, t: float) -> dict[str, float]:
        """Edge travel-time forecasts for the router (used by the 'predictive' response)."""
        if not agg.records:
            return {}
        hist = pd.concat(agg.records[-(N_LAGS + 3):], ignore_index=True)
        pred = self.predict_frame(hist)
        tab = self.static().table
        out = {}
        for e, r in zip(pred["edge"], pred["pred_rel_speed"]):
            out[e] = float(tab.at[e, "length"] / (max(r, 0.02) * tab.at[e, "speed_limit"]))
        return out


def save_training_outputs(models: dict, report: TrainingReport, preds: pd.DataFrame, out_dir: Path,
                          network_path: Path, trained_on: str = "SUMO simulations with synthetic demand") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = report.__dict__
    blob = json.dumps({"test": rep["test"][report.best_model], "data": rep["data"]}, sort_keys=True)
    version = hashlib.sha1(blob.encode()).hexdigest()[:10]
    meta = {"version": version, "best_model": report.best_model, "horizon_min": HORIZON,
            "features": FEATURES, "trained_on": trained_on}
    pred = CongestionPredictor(models[report.best_model], report.best_model, str(network_path), meta)
    pred.save(out_dir / "congestion_model.joblib")
    joblib.dump({"q10": models["q10"], "q90": models["q90"]}, out_dir / "interval_models.joblib", compress=3)
    (out_dir / "training_report.json").write_text(json.dumps(dict(rep, meta=meta), indent=2), encoding="utf-8")
    preds.to_parquet(out_dir / "test_predictions.parquet", index=False)
    return out_dir / "congestion_model.joblib"
