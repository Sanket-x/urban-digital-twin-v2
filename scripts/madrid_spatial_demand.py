"""Predict missing road counts from calibration-only corridor context before fitting routes.

Five-fold calibration-road CV selects one fixed estimator; real spatial holdout counts are scored only
after selection. Predicted link counts are not simulated counts, and are reported as such.
"""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.sparse import csr_matrix  # noqa: E402
from scipy.sparse.csgraph import dijkstra  # noqa: E402
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def context_features(static: np.ndarray, prior: np.ndarray, distances: np.ndarray, headings: np.ndarray,
                     names: list[str], reference_idx: np.ndarray, reference_counts: np.ndarray) -> np.ndarray:
    """All count-derived features receive only the permitted reference labels. Exclude each row itself."""
    n = len(prior)
    extra = []
    if len(reference_idx) != len(reference_counts) or len(reference_idx) == 0:
        raise ValueError("Need matched nonempty reference indices/counts")
    for i in range(n):
        permitted = reference_idx != i
        ri = reference_idx[permitted]
        counts = reference_counts[permitted]
        row = []
        scaled = counts * (prior[i] + 25) / (prior[ri] + 25)
        for mode in ("upstream", "downstream", "either", "street"):
            dist = distances[ri, i] if mode == "upstream" else distances[i, ri]
            if mode in ("either", "street"):
                dist = np.minimum(distances[ri, i], distances[i, ri])
            dist = dist.copy()
            if mode == "street":
                same = np.array([bool(names[i]) and names[i] == names[j] and
                                 np.dot(headings[i], headings[j]) > 0.5 for j in ri])
                dist[~same] = np.inf
            order = np.argsort(dist)
            chosen = order[np.isfinite(dist[order]) & (dist[order] <= 1500)][:3]
            for k in range(3):
                if k < len(chosen):
                    j = chosen[k]
                    row.extend([np.log1p(counts[j]), np.log1p(scaled[j]), np.log1p(dist[j]), 1.0])
                else:
                    row.extend([0.0, 0.0, np.log1p(5000), 0.0])
        extra.append(row)
    return np.column_stack([static, np.asarray(extra)])


def main() -> int:
    folder = ROOT / "reports/madrid_core/spatial_demand"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    net_file, prior_file = m / "network/network.net.xml", m / "demand/edm2018_prior_pool.rou.xml"
    target_file, sets_file = m / "targets/targets.csv", m / "targets/sets.json"
    sets = json.loads(sets_file.read_text())
    net = sumolib.net.readNet(str(net_file))
    all_edges = sorted([e for e in net.getEdges() if e.allows("passenger")], key=lambda e: e.getID())
    ai = {e.getID(): i for i, e in enumerate(all_edges)}
    observed_edges = sorted(sets["calibration"] + sets["validation"])
    edges = [net.getEdge(e) for e in observed_edges]
    oi = {e: i for i, e in enumerate(observed_edges)}
    source_indices = np.array([ai[e] for e in observed_edges])
    rr, cc, ww = [], [], []
    for i, edge in enumerate(all_edges):
        for following in edge.getOutgoing():
            if following.getID() in ai:
                rr.append(i)
                cc.append(ai[following.getID()])
                ww.append((edge.getLength() + following.getLength()) / 2)
    graph = csr_matrix((ww, (rr, cc)), shape=(len(all_edges), len(all_edges)))
    distances = dijkstra(graph, directed=True, indices=source_indices)[:, source_indices]
    prior = np.zeros(len(observed_edges))
    for route in ET.parse(prior_file).getroot().iter("route"):
        for eid in set(route.get("edges").split()):
            if eid in oi:
                prior[oi[eid]] += float(route.get("probability", 1)) / 2
    road_types = sorted({e.getType() for e in edges})
    names = [e.getName().casefold().strip() for e in edges]
    headings, static = [], []
    center = np.mean([e.getShape()[0] for e in edges], axis=0)
    for i, edge in enumerate(edges):
        shape = edge.getShape()
        direction = np.array(shape[-1]) - np.array(shape[0])
        direction /= max(np.linalg.norm(direction), 1)
        headings.append(direction)
        xy = (np.array(shape[0]) - center) / 1000
        static.append([np.log1p(prior[i]), np.log1p(edge.getLength()), edge.getLaneNumber(), edge.getSpeed(),
                       *xy, *direction, len(edge.getIncoming()), len(edge.getOutgoing()),
                       int(edge.getToNode().getType() == "traffic_light"),
                       *[int(edge.getType() == t) for t in road_types]])
    static, headings = np.asarray(static), np.asarray(headings)
    targets = pd.read_csv(target_file)
    y = targets[targets.k.between(4, 7)].groupby("edge")["count"].sum().reindex(observed_edges).to_numpy()
    calib = np.array([oi[e] for e in sorted(sets["calibration"])])
    hold = np.array([oi[e] for e in sorted(sets["validation"])])
    fold = np.random.default_rng(7).permutation(np.arange(len(calib)) % 5)
    factories = {
        "ridge_10": lambda: make_pipeline(StandardScaler(), Ridge(alpha=10)),
        "ridge_100": lambda: make_pipeline(StandardScaler(), Ridge(alpha=100)),
        "forest": lambda: RandomForestRegressor(n_estimators=250, max_depth=6, min_samples_leaf=3, random_state=7, n_jobs=2),
        "extra_trees": lambda: ExtraTreesRegressor(n_estimators=250, max_depth=6, min_samples_leaf=2, random_state=7, n_jobs=2),
    }
    protocol = {"selection": "Maximum 5-fold calibration-road GEH pass share; tie by calibration-fold MAE",
                "candidates": list(factories), "fold_seed": 7, "prior": "Unfitted EDM2018 survey route pool",
                "reference_features": "Only reference training road labels; row itself excluded; no held-out labels",
                "status": "Demand estimation only; simulated held-out validation remains required",
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (net_file, prior_file, target_file, sets_file, Path(__file__))}}
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    prediction = {name: np.zeros(len(calib)) for name in factories}
    with threadpool_limits(limits=2):
        for k in range(5):
            train = calib[fold != k]
            test = calib[fold == k]
            x = context_features(static, prior, distances, headings, names, train, y[train])
            for name, factory in factories.items():
                model = factory()
                model.fit(x[train], np.log1p(y[train]))
                prediction[name][fold == k] = np.expm1(model.predict(x[test])).clip(0, 10000)
        cv = [{"model": name, "geh_lt5_share": float((geh(pred, y[calib]) < 5).mean()),
               "mae_vph": float(np.abs(pred - y[calib]).mean())} for name, pred in prediction.items()]
        selected = min(cv, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        x = context_features(static, prior, distances, headings, names, calib, y[calib])
        model = factories[selected["model"]]()
        model.fit(x[calib], np.log1p(y[calib]))
        pred = np.expm1(model.predict(x)).clip(0, 10000)
    table = pd.DataFrame({"edge": observed_edges, "observed_vph": y, "estimated_vph": pred,
                          "set": np.where(np.isin(np.arange(len(edges)), calib), "calibration", "validation")})
    table["geh"] = geh(pred, y)
    table.to_csv(folder / "estimates.csv", index=False)
    evidence = {"protocol": protocol, "cv": cv, "selected": selected,
                "heldout": {"roads": len(hold), "geh_lt5_share": float((geh(pred[hold], y[hold]) < 5).mean()),
                            "mae_vph": float(np.abs(pred[hold] - y[hold]).mean())},
                "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
