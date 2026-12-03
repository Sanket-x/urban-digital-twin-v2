"""Version-2 AI experiments.

E1b  Longer forecast horizons (5, 15 and 30 min) with the E1 data, features, split
     and model family; compared with the same baselines (persistence, historical)
     on one common set of test rows.
E6   "Shadow twin": how well can the twin reconstruct the speed on EVERY road
     from a few road sensors? The E1 simulations play the role of reality; the
     twin only sees K sensor roads. Sensor-placement strategies (random, busiest
     roads, greedy coverage) are compared for K = 5 ... 80 on the held-out runs.
     This answers a practical question for a city ("how many detectors, where?")
     and is how real-time data would enter the twin.

Both use only the simulations of experiment E1 (synthetic demand); the test runs
are never used for fitting or selection.
"""
from __future__ import annotations

import json
import logging
import warnings

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error

from src.config import AppConfig
from src.features.build import FEATURES, pivot_states, static_network, supervised_rows

log = logging.getLogger(__name__)
HORIZONS_MIN = (5, 15, 30)
TARGET_WINDOW = 5                 # minutes averaged at the horizon
SENSOR_COUNTS = (5, 10, 20, 40, 80)
HEAVY = 0.4                       # relative speed below which a road counts as jammed
INCIDENT_HOPS = 2                 # "near an incident": within 2 road links of a closed road


def _e1_runs(cfg: AppConfig, workers: int | None = None):
    """The E1 simulations (cached) grouped by split."""
    import sumolib

    from src.data.network import NET_FILE
    from src.experiments.common import load_sites
    from src.experiments.ml_experiment import closure_pools, ml_scenarios
    from src.simulation.parallel import run_many

    net = sumolib.net.readNet(str(cfg.network_dir(cfg.study_area.id) / NET_FILE), withInternal=False)
    held_out = {str(s["edge"]) for s in load_sites(network_id=cfg.study_area.id)}
    train_pool, test_pool = closure_pools(net, held_out)
    out = {}
    for split, pool in (("train", train_pool), ("validation", train_pool), ("test", test_pool)):
        res = run_many(ml_scenarios(cfg, split, pool), cfg=cfg, workers=workers, experiment="E1-ml-dataset",
                       role_fn=lambda sc, s=split: s)
        out[split] = [r for r in res if r.status == "ok"]
    return net, out


def _out(cfg: AppConfig):
    d = cfg.paths.reports_dir / "tables"
    d.mkdir(parents=True, exist_ok=True)
    return d


# -------------------------------------------------------------------- E1b
def multi_horizon(cfg: AppConfig, workers: int | None = None) -> pd.DataFrame:
    """Forecast quality 5, 15 and 30 min ahead.

    Target at every horizon: mean relative speed in the 5-minute window that ends h minutes ahead
    (for h = 5 this is the E1 target). All horizons are scored on the SAME test rows (road-times for
    which the 30-minute target exists and the road stays open), so the numbers are comparable.
    """
    from src.models.congestion import CongestionPredictor, HistoricalAverage, class_metrics, regression_metrics
    from src.data.network import NET_FILE

    net, runs = _e1_runs(cfg, workers)
    static = static_network(net)
    states = {split: [(r.run_id, pd.read_parquet(r.output_dir / "edge_states.parquet")) for r in rs]
              for split, rs in runs.items()}
    frames = {}
    for h in HORIZONS_MIN:
        for split, items in states.items():
            parts = []
            for run_id, es in items:
                d = supervised_rows(es, static, horizon=h, window=TARGET_WINDOW)
                d["run_id"] = run_id
                parts.append(d)
            frames[h, split] = pd.concat(parts, ignore_index=True)
    key = ["run_id", "edge", "t"]
    common = frames[HORIZONS_MIN[0], "test"][key]
    for h in HORIZONS_MIN[1:]:
        common = common.merge(frames[h, "test"][key], on=key)
    rows = []
    for h in HORIZONS_MIN:
        tr = frames[h, "train"]
        te = frames[h, "test"].merge(common, on=key)
        gbm = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.06, max_leaf_nodes=63, min_samples_leaf=40,
                                            l2_regularization=1.0, early_stopping=True, validation_fraction=0.1,
                                            random_state=0).fit(tr[FEATURES].to_numpy(), tr["target"].to_numpy())
        hist = HistoricalAverage().fit(tr)
        y = te["target"].to_numpy()
        preds = {"persistence": te["rel_speed_roll5"].to_numpy(), "historical": hist.predict(te),
                 "hist_gbm": np.clip(gbm.predict(te[FEATURES].to_numpy()), 0, 1.5)}
        for name, p in preds.items():
            m = regression_metrics(y, p)
            c = class_metrics(y, p)
            jam = y < HEAVY
            recall = float(((p < HEAVY) & jam).sum() / max(jam.sum(), 1))
            precision = float(((p < HEAVY) & jam).sum() / max((p < HEAVY).sum(), 1))
            rows.append({"horizon_min": h, "model": name, "mae": m["mae"], "rmse": m["rmse"], "r2": m["r2"],
                         "macro_f1": c["macro_f1"], "jam_recall": recall, "jam_precision": precision,
                         "jams": int(jam.sum()), "n": m["n"]})
        if h != 5:               # the 5-minute model of the app stays the E1 model
            meta = {"version": f"h{h}-{len(tr)}", "best_model": "hist_gbm", "horizon_min": h,
                    "target": f"mean relative speed in the {TARGET_WINDOW}-min window ending {h} min ahead",
                    "features": FEATURES, "trained_on": f"SUMO simulations with {cfg.demand_label()} (E1 runs)"}
            CongestionPredictor(gbm, "hist_gbm", str(cfg.network_dir(cfg.study_area.id) / NET_FILE), meta).save(
                cfg.paths.models_dir / f"congestion_model_h{h}.joblib")
        log.info("horizon %d min done", h)
    tab = pd.DataFrame(rows).sort_values(["horizon_min", "model"])
    tab.to_csv(_out(cfg) / "E1b_multi_horizon.csv", index=False)
    return tab


# --------------------------------------------------------------------- E6
def _readings(edge_states: pd.DataFrame, static) -> dict[str, np.ndarray]:
    A = pivot_states(edge_states, static)
    veh = A["veh"]
    rel = np.where(veh > 0, A["rel"], 1.0)              # empty road = free flow
    dens = veh / (static.table["length"].to_numpy()[None, :] * static.table["lanes"].to_numpy()[None, :]) * 1000
    return {"rel": rel, "dens": dens, "veh": veh, "closed": A["closed"]}


def _hops(static) -> np.ndarray:
    g = static.undirected
    idx = static.index
    E = len(static.edges)
    H = np.full((E, E), 99, dtype=np.int16)
    for e, lengths in nx.all_pairs_shortest_path_length(g, cutoff=12):
        i = idx[e]
        for f, d in lengths.items():
            H[i, idx[f]] = d
    return H


def place_sensors(strategy: str, k: int, flow: np.ndarray, H: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    E = len(flow)
    if strategy == "random":
        return rng.choice(E, size=k, replace=False)
    if strategy == "busiest":
        return np.argsort(-flow)[:k]
    if strategy == "coverage":
        # greedy: each new sensor minimises the flow-weighted distance of every road to its nearest sensor
        chosen = [int(np.argmax(flow))]
        dist = H[:, chosen[0]].astype(float)
        w = flow / max(flow.sum(), 1e-9) + 1e-6
        for _ in range(k - 1):
            gain = (w[:, None] * np.maximum(dist[:, None] - H, 0)).sum(axis=0)
            gain[chosen] = -1
            j = int(np.argmax(gain))
            chosen.append(j)
            dist = np.minimum(dist, H[:, j])
        return np.array(chosen)
    raise ValueError(strategy)


def _design(R: dict, sensors: np.ndarray, H: np.ndarray, stat: np.ndarray, t_idx: list[int]):
    """Rows (road, t) for non-sensor roads; features from sensor readings only.

    Also returns which rows are on open roads with vehicles, and which lie within
    INCIDENT_HOPS of a road that is closed at that time."""
    E = R["rel"].shape[1]
    others = np.setdiff1d(np.arange(E), sensors)
    near = np.argsort(H[np.ix_(others, sensors)], axis=1)[:, :3]          # 3 nearest sensors per road
    near_s = sensors[near]
    near_h = np.take_along_axis(H[np.ix_(others, sensors)], near, axis=1).astype(float)
    X, y, occ, near_inc = [], [], [], []
    for t in t_idx:
        s_rel, s_dens = R["rel"][t, sensors], R["dens"][t, sensors]
        s_rel1 = R["rel"][t - 1, sensors]
        glob = [s_rel.mean(), s_rel.min(), np.percentile(s_rel, 25), s_dens.mean(), (s_rel - s_rel1).mean(), t / 60.0]
        f = np.column_stack([
            R["rel"][t, near_s], R["dens"][t, near_s], R["rel"][t - 1, near_s], near_h,
            np.tile(glob, (len(others), 1)), stat[others],
        ])
        X.append(f)
        y.append(R["rel"][t, others])
        occ.append((R["veh"][t, others] > 0) & ~R["closed"][t, others])
        closed = np.nonzero(R["closed"][t])[0]
        near_inc.append(H[np.ix_(others, closed)].min(axis=1) <= INCIDENT_HOPS if len(closed)
                        else np.zeros(len(others), dtype=bool))
    return np.vstack(X), np.concatenate(y), np.concatenate(occ), np.concatenate(near_inc)


def sensor_study(cfg: AppConfig, workers: int | None = None, max_train_rows: int = 250_000,
                 fixed: dict[str, list[str]] | None = None) -> pd.DataFrame:
    """E6. ``fixed`` adds given sensor sets (name -> edge ids, e.g. a city's real detector roads), each compared
    with the placement strategies at the same number of sensors."""
    net, runs = _e1_runs(cfg, workers)
    static = static_network(net)
    H = _hops(static)
    tab = static.table
    stat = tab[["length", "lanes", "speed_limit", "priority", "betweenness"]].to_numpy(dtype=float)
    read = {s: [_readings(pd.read_parquet(r.output_dir / "edge_states.parquet"), static) for r in rs]
            for s, rs in runs.items()}
    flow = np.mean([R["veh"].mean(axis=0) for R in read["train"]], axis=0)
    # "no sensor" baselines from training runs: per-road mean, and per-road mean at each minute
    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        obs = [np.where(R["veh"] > 0, R["rel"], np.nan) for R in read["train"]]
        hist_mean = np.nanmean(np.vstack(obs), axis=0)
        hist_mean = np.where(np.isfinite(hist_mean), hist_mean, 1.0)
        T_min = min(o.shape[0] for o in obs)
        profile = np.nanmean(np.stack([o[:T_min] for o in obs]), axis=0)
    profile = np.where(np.isfinite(profile), profile, hist_mean[None, :])
    rng = np.random.default_rng(0)
    rows = []
    strategies = {"random": 3, "busiest": 1, "coverage": 1}
    fixed_idx = {name: np.array(sorted({static.index[e] for e in edges if e in static.index}))
                 for name, edges in (fixed or {}).items()}
    counts = sorted(set(SENSOR_COUNTS) | {len(ix) for ix in fixed_idx.values()})
    designs = [(k, strat, rep, None) for k in counts for strat, reps in strategies.items() for rep in range(reps)]
    designs += [(len(ix), name, 0, ix) for name, ix in fixed_idx.items()]
    for k, strat, rep, given in designs:
        sensors = given if given is not None else place_sensors(strat, k, flow, H, rng)
        Xtr, ytr = [], []
        for R in read["train"] + read["validation"]:
            T = R["rel"].shape[0]
            x, y, o, _ = _design(R, sensors, H, stat, list(range(2, T, 2)))
            Xtr.append(x[o])
            ytr.append(y[o])
        Xtr, ytr = np.vstack(Xtr), np.concatenate(ytr)
        if len(Xtr) > max_train_rows:
            sel = rng.choice(len(Xtr), size=max_train_rows, replace=False)
            Xtr, ytr = Xtr[sel], ytr[sel]
        model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.08, max_leaf_nodes=63,
                                              min_samples_leaf=40, random_state=0).fit(Xtr, ytr)
        ys, ps, nb, hm, tp, ni = [], [], [], [], [], []
        others = np.setdiff1d(np.arange(len(static.edges)), sensors)
        for R in read["test"]:
            T = R["rel"].shape[0]
            ts = list(range(2, T))
            x, y, o, near = _design(R, sensors, H, stat, ts)
            ys.append(y[o])
            ps.append(np.clip(model.predict(x[o]), 0, 1.5))
            nb.append(x[o][:, 0])                       # copy the nearest sensor
            hm.append(np.tile(hist_mean[others], len(ts))[o])
            tp.append(np.concatenate([profile[min(t, T_min - 1), others] for t in ts])[o])
            ni.append(near[o])
        y, p, n, h, q, near = (np.concatenate(a) for a in (ys, ps, nb, hm, tp, ni))
        jam = y < HEAVY
        rows.append({"sensors": k, "strategy": strat, "draw": rep, "mae_twin": mean_absolute_error(y, p),
                     "mae_nearest_sensor": mean_absolute_error(y, n), "mae_no_sensor": mean_absolute_error(y, h),
                     "mae_time_profile": mean_absolute_error(y, q),
                     "mae_twin_near_incident": mean_absolute_error(y[near], p[near]) if near.any() else np.nan,
                     "mae_no_sensor_near_incident": mean_absolute_error(y[near], h[near]) if near.any() else np.nan,
                     "mae_time_profile_near_incident": mean_absolute_error(y[near], q[near]) if near.any() else np.nan,
                     "rows_near_incident": int(near.sum()),
                     "jam_recall_no_sensor": float(((h < HEAVY) & jam).sum() / max(jam.sum(), 1)),
                     "jam_recall_time_profile": float(((q < HEAVY) & jam).sum() / max(jam.sum(), 1)),
                     "jam_precision_time_profile": float(((q < HEAVY) & jam).sum() / max((q < HEAVY).sum(), 1)),
                     "jam_recall": float(((p < HEAVY) & jam).sum() / max(jam.sum(), 1)),
                     "jam_precision": float(((p < HEAVY) & jam).sum() / max((p < HEAVY).sum(), 1)),
                     "rows": int(len(y)), "sensor_edges": json.dumps([static.edges[i] for i in sensors])})
        log.info("E6 k=%d %s#%d mae=%.4f", k, strat, rep, rows[-1]["mae_twin"])
    df = pd.DataFrame(rows)
    df.to_csv(_out(cfg) / "E6_sensor_study_runs.csv", index=False)
    summ = (df.groupby(["sensors", "strategy"])[["mae_twin", "mae_nearest_sensor", "mae_no_sensor", "mae_time_profile",
                                                  "mae_twin_near_incident", "mae_no_sensor_near_incident",
                                                  "mae_time_profile_near_incident", "jam_recall", "jam_precision",
                                                  "jam_recall_no_sensor", "jam_recall_time_profile",
                                                  "jam_precision_time_profile", "rows_near_incident"]]
            .mean().reset_index())
    summ.to_csv(_out(cfg) / "E6_sensor_study.csv", index=False)
    return summ
