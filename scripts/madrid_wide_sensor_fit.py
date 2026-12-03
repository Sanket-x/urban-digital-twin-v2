"""Use extra 2026 counters to estimate missing core-road counts without changing the 131/33 split.

This is demand estimation, not a SUMO or field-control result. All tuning uses five calibration-road
folds. All detector IDs sharing a held-out wide-network edge are excluded from references and fitting.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.sparse import csr_matrix  # noqa: E402
from scipy.sparse.csgraph import dijkstra  # noqa: E402
from scipy.spatial.distance import cdist  # noqa: E402
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.experiments.madrid_wide_context import wide_context  # noqa: E402


def training_counts(raw: pd.DataFrame) -> pd.DataFrame:
    """Reproduce the frozen original targets, including their completeness and validity rule."""
    c = raw[raw.valid & raw.fecha.dt.dayofweek.lt(5) & raw.fecha.dt.month.isin([4, 5, 6, 7])].copy()
    tod = c.fecha - c.fecha.dt.normalize()
    k = ((tod - pd.Timedelta(hours=7)) / pd.Timedelta(minutes=15)).astype(int)
    keep = (tod >= pd.Timedelta(hours=7)) & (k < 8)
    c = c[keep].assign(k=k[keep])
    days = c.fecha.dt.normalize().nunique()
    p = c.groupby(["id", "k"])["count"].agg(["median", "size"]).reset_index()
    quality = p.groupby("id")["size"].min().ge(.8 * days)
    return p[p.id.isin(quality[quality].index)].copy()


def main() -> int:
    folder = ROOT / "reports/madrid_core/wide_sensor_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    wide = ROOT / "experiments/madrid/big6/networks/madrid_big"
    paths = [Path(__file__), ROOT / "src/experiments/madrid_wide_context.py", m / "network/detectors.csv",
             m / "targets/sets.json", m / "targets/targets.csv", wide / "network.net.xml", wide / "detectors.csv",
             ROOT / "data/processed/madrid_big_counts.parquet"]
    factories = {
        "corridor_per_lane": None,
        "ridge_log_100": lambda: make_pipeline(StandardScaler(), Ridge(alpha=100)),
        "forest_log": lambda: RandomForestRegressor(n_estimators=300, max_depth=8, min_samples_leaf=3,
                                                     random_state=7, n_jobs=2),
        "extra_log": lambda: ExtraTreesRegressor(n_estimators=300, max_depth=10, min_samples_leaf=2,
                                                  random_state=7, n_jobs=2),
        "extra_raw": lambda: ExtraTreesRegressor(n_estimators=300, max_depth=10, min_samples_leaf=2,
                                                  random_state=7, n_jobs=2),
        "hist_poisson": lambda: HistGradientBoostingRegressor(loss="poisson", max_iter=150, max_leaf_nodes=7,
                                                                min_samples_leaf=15, l2_regularization=10, random_state=7),
    }
    protocol = {"registered_at_utc": datetime.now(timezone.utc).isoformat(),
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in paths},
                "candidates": list(factories), "training_dates": "Weekdays April-July 2026, 07:00-09:00",
                "target": "Sum of four 08:00-09:00 per-slot medians, averaged over counters on a road",
                "split": "Frozen original 131 calibration roads / 33 held-out roads",
                "selection": "5-fold calibration-road GEH pass share, then MAE; seed 7",
                "exclusion": "Entire wide road for every original held-out road; same exclusion in each calibration fold",
                "reference_features": "Only permitted training labels; feature row's own wide road always excluded",
                "status": "Additional development experiment; original spatial test previously inspected",
                "scope": "Count estimation only; no simulation or application installation"}
    protocol_path = folder / "protocol.json"
    if protocol_path.exists():
        saved = json.loads(protocol_path.read_text())
        if saved["inputs"] != protocol["inputs"]:
            raise ValueError("Registered experiment inputs changed")
        protocol = saved
    else:
        protocol_path.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    sets = json.loads((m / "targets/sets.json").read_text())
    core = pd.read_csv(m / "network/detectors.csv").dropna(subset=["edge"])
    detectors = pd.read_csv(wide / "detectors.csv").dropna(subset=["edge"])
    per_det = training_counts(pd.read_parquet(paths[-1], columns=["id", "fecha", "count", "valid"]))
    canonical = pd.read_csv(m / "targets/targets.csv")
    reproduced = per_det.merge(core[["id", "edge"]], on="id").groupby(["edge", "k"])["median"].mean()
    aligned = reproduced.reindex(pd.MultiIndex.from_frame(canonical[["edge", "k"]]))
    if not np.allclose(aligned, canonical["count"], atol=1e-9):
        raise ValueError("Original targets were not reproduced exactly")
    measured = per_det.merge(detectors[["id", "edge"]], on="id")
    wy = measured.groupby(["edge", "k"])["median"].mean().reset_index()
    wy = wy[wy.k.between(4, 7)].groupby("edge")["median"].sum()
    edge_ids = sorted(wy.index)
    ei = {e: i for i, e in enumerate(edge_ids)}
    y = wy.reindex(edge_ids).to_numpy(float)
    id_to_wide = detectors.set_index("id").edge
    eligible = set(per_det.id)
    core_map = {}
    for edge in sets["calibration"] + sets["validation"]:
        ids = core.loc[core.edge.eq(edge) & core.id.isin(eligible), "id"]
        mapped = set(ids.map(id_to_wide).dropna())
        if len(mapped) != 1:
            raise ValueError(f"Core road {edge} needs one unambiguous wide-road representation")
        core_map[edge] = ei[next(iter(mapped))]
    calib, held = sorted(sets["calibration"]), sorted(sets["validation"])
    hold_indices = set(core_map[e] for e in held)
    permitted = np.array([i for i in range(len(y)) if i not in hold_indices])
    core_y = canonical[canonical.k.between(4, 7)].groupby("edge")["count"].sum()
    cy = core_y.reindex(calib).to_numpy(float)
    print(f"Original targets exact; {len(permitted)} permitted wide roads, {len(hold_indices)} excluded roads", flush=True)
    net = sumolib.net.readNet(str(wide / "network.net.xml"))
    all_edges = sorted([e for e in net.getEdges() if e.allows("passenger")], key=lambda e: e.getID())
    ai = {e.getID(): i for i, e in enumerate(all_edges)}
    rr, cc, ww = [], [], []
    for i, edge in enumerate(all_edges):
        for following in edge.getOutgoing():
            if following.getID() in ai:
                rr.append(i)
                cc.append(ai[following.getID()])
                ww.append((edge.getLength() + following.getLength()) / 2)
    graph = csr_matrix((ww, (rr, cc)), shape=(len(all_edges), len(all_edges)))
    si = np.array([ai[e] for e in edge_ids])
    distances = dijkstra(graph, directed=True, indices=si)[:, si]
    edges = [net.getEdge(e) for e in edge_ids]
    names = [e.getName().casefold().strip() for e in edges]
    coords = np.array([np.mean(e.getShape(), axis=0) for e in edges])
    euclidean = cdist(coords, coords)
    headings = np.array([np.array(e.getShape()[-1]) - e.getShape()[0] for e in edges])
    headings /= np.maximum(np.linalg.norm(headings, axis=1, keepdims=True), 1)
    lanes = np.array([e.getLaneNumber() for e in edges], float)
    types = sorted({e.getType() for e in edges})
    static = np.array([[lanes[i], np.log1p(e.getLength()), e.getSpeed(), *(coords[i] - coords.mean(axis=0)) / 1000,
                        *headings[i], len(e.getIncoming()), len(e.getOutgoing()),
                        int(e.getToNode().getType() == "traffic_light"), *[int(e.getType() == t) for t in types]]
                       for i, e in enumerate(edges)])
    fold = np.random.default_rng(7).permutation(np.arange(len(calib)) % 5)
    prediction = {name: np.zeros(len(calib)) for name in factories}

    def fit_predict(name, x, base, train, test):
        if name == "corridor_per_lane":
            return base[test], None
        model = factories[name]()
        response = y[train] / lanes[train]
        log_response = "log" in name
        model.fit(x[train], np.log1p(response) if log_response else response)
        p = model.predict(x[test])
        if log_response:
            p = np.expm1(p)
        return (p * lanes[test]).clip(0, 20000), model

    with threadpool_limits(limits=2):
        for k in range(5):
            excluded = {core_map[e] for e, f in zip(calib, fold) if f == k}
            train = np.array([i for i in permitted if i not in excluded])
            test = np.array([core_map[e] for e, f in zip(calib, fold) if f == k])
            x, base = wide_context(static, distances, euclidean, headings, lanes, names, train, y[train])
            for name in factories:
                prediction[name][fold == k], _ = fit_predict(name, x, base, train, test)
            print(f"Completed calibration-only fold {k + 1}/5", flush=True)
        cv = [{"model": name, "geh_lt5_share": float((geh(p, cy) < 5).mean()),
               "mae_vph": float(np.abs(p - cy).mean())} for name, p in prediction.items()]
        selected = min(cv, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        (folder / "selection.json").write_text(json.dumps({"cv": cv, "selected": selected}, indent=2), encoding="utf-8")
        print(f"Calibration-only selection: {selected}", flush=True)
        x, base = wide_context(static, distances, euclidean, headings, lanes, names, permitted, y[permitted])
        pred, model = fit_predict(selected["model"], x, base, permitted, np.arange(len(y)))
    if model is not None:
        joblib.dump(model, folder / "selected_estimator.joblib")
    table = pd.DataFrame({"edge": calib + held, "wide_edge": [edge_ids[core_map[e]] for e in calib + held],
                          "estimated_vph": [pred[core_map[e]] for e in calib + held],
                          "observed_vph": core_y.reindex(calib + held).to_numpy(),
                          "set": ["calibration"] * len(calib) + ["validation"] * len(held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    pd.DataFrame({"edge": calib, "fold": fold, "predicted_vph": prediction[selected["model"]],
                  "observed_vph": cy}).to_csv(folder / "crossvalidated_counts.csv", index=False)
    report = {"protocol": protocol, "canonical_targets_reproduced_exactly": True,
              "permitted_reference_roads": len(permitted), "heldout_wide_roads_excluded": len(hold_indices),
              "eligible_sensor_ids": len(eligible), "cv": cv, "selected": selected,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")},
              "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"cv": cv, "scores": report["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
