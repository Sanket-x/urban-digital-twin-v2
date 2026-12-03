"""Use the new citywide references directly for missing-road estimation; calibration-only selection."""
from __future__ import annotations

import json
import sys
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


def main() -> int:
    folder = ROOT / "reports/madrid_core/citywide_sensor_fit"
    folder.mkdir(parents=True, exist_ok=True)
    base = ROOT / "reports/madrid_core"
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    region_path = ROOT / "experiments/madrid/edm/region_orig.net.xml"
    outside_path = base / "citywide_prior/outside_references.csv"
    mapping_path = base / "citywide_inputs/detectors.csv"
    sources = [Path(__file__), ROOT / "src/experiments/madrid_wide_context.py", region_path,
               m / "network/network.net.xml", m / "network/detectors.csv", m / "targets/sets.json",
               m / "targets/targets.csv", outside_path, mapping_path, base / "citywide_prior/evidence.json"]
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
                                                                min_samples_leaf=15, l2_regularization=10,
                                                                random_state=7)}
    protocol = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources},
                "candidates": list(factories), "selection": "Original five calibration-road folds, GEH pass then MAE",
                "references": "Citywide outside-core counters plus permitted original calibration roads",
                "features": "Same wide_context feature rule; detailed core geometry and regional outside geometry",
                "dates": "Original April-July weekday 08:00-09:00 targets",
                "heldout_counts_fit_or_select": False, "heldout_road_groups": 33,
                "scope": "Development count estimator, not simulated traffic or a fresh spatial test",
                "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Citywide sensor inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    sets = json.loads((m / "targets/sets.json").read_text())
    calib, held = sorted(sets["calibration"]), sorted(sets["validation"])
    targets = pd.read_csv(m / "targets/targets.csv")
    observed = targets[targets.k.between(4, 7)].groupby("edge")["count"].sum()
    regional = sumolib.net.readNet(str(region_path))
    core_net = sumolib.net.readNet(str(m / "network/network.net.xml"))
    metadata = pd.read_csv(m / "network/detectors.csv")
    mapping = pd.read_csv(mapping_path)
    by_id = mapping.dropna(subset=["edge"]).set_index("id").edge
    outside = pd.read_csv(outside_path)
    if set(outside.id) & set(metadata.id):
        raise ValueError("Outside reference IDs overlap the core")
    core_region_edges = set(mapping.loc[mapping.id.isin(metadata.id), "edge"].dropna())
    if set(outside.regional_edge) & core_region_edges:
        raise ValueError("Outside references contain a core-associated regional road")
    records, edges, coordinates, region_ids = [], [], [], []
    for edge_id in calib + held:
        det = metadata[metadata.edge.eq(edge_id)]
        match = det.id.map(by_id).dropna().astype(str).value_counts()
        regional_id = sorted(match[match.eq(match.max())].index)[0] if len(match) else None
        records.append({"edge": edge_id, "set": "calibration" if edge_id in calib else "validation",
                        "observed_vph": float(observed[edge_id])})
        edges.append(core_net.getEdge(edge_id))
        coordinates.append([float(det.lon.mean()), float(det.lat.mean())])
        region_ids.append(regional_id)
    for eid, group in outside.groupby("regional_edge", sort=True):
        det = mapping[mapping.id.isin(group.id)]
        records.append({"edge": f"regional:{eid}", "set": "outside", "observed_vph": float(group.hourly_vph.mean())})
        edges.append(regional.getEdge(eid))
        coordinates.append([float(det.lon.mean()), float(det.lat.mean())])
        region_ids.append(eid)
    coordinates = np.asarray(coordinates)
    coordinates = (coordinates - np.array([-3.6705, 40.4525])) * np.array([84630., 111320.])
    lanes = np.array([edge.getLaneNumber() for edge in edges], float)
    names = [edge.getName().casefold().strip() for edge in edges]
    headings = np.array([np.array(edge.getShape()[-1]) - edge.getShape()[0] for edge in edges])
    headings /= np.maximum(np.linalg.norm(headings, axis=1, keepdims=True), 1)
    types = sorted({edge.getType() for edge in edges})
    static = np.array([[lanes[i], np.log1p(edge.getLength()), edge.getSpeed(), *coordinates[i] / 1000,
                        *headings[i], len(edge.getIncoming()), len(edge.getOutgoing()),
                        int(edge.getToNode().getType() == "traffic_light"),
                        *[int(edge.getType() == t) for t in types]] for i, edge in enumerate(edges)])
    all_edges = [e for e in regional.getEdges() if e.allows("passenger")]
    edge_index = {edge.getID(): i for i, edge in enumerate(all_edges)}
    rr, cc, lengths = [], [], []
    for i, edge in enumerate(all_edges):
        for following in edge.getOutgoing():
            if following.getID() in edge_index:
                rr.append(i)
                cc.append(edge_index[following.getID()])
                lengths.append((edge.getLength() + following.getLength()) / 2)
    graph = csr_matrix((lengths, (rr, cc)), shape=(len(all_edges), len(all_edges)))
    supported = np.array([i for i, eid in enumerate(region_ids) if eid in edge_index])
    source_indices = np.array([edge_index[region_ids[i]] for i in supported])
    distances = np.full((len(edges), len(edges)), np.inf)
    distances[np.ix_(supported, supported)] = dijkstra(graph, directed=True, indices=source_indices,
                                                     limit=2000)[:, source_indices]
    euclidean = cdist(coordinates, coordinates)
    y = np.array([r["observed_vph"] for r in records])
    ncal, ncore = len(calib), len(calib) + len(held)
    outside_idx = np.arange(ncore, len(edges))
    folds = np.random.default_rng(7).permutation(np.arange(ncal) % 5)
    predictions = {name: np.zeros(ncal) for name in factories}

    def predict(name, train, test):
        x, baseline = wide_context(static, distances, euclidean, headings, lanes, names, train, y[train])
        if factories[name] is None:
            return baseline[test], None
        model = factories[name]()
        response = y[train] / lanes[train]
        log_target = "log" in name
        model.fit(x[train], np.log1p(response) if log_target else response)
        p = model.predict(x[test])
        if log_target:
            p = np.expm1(p)
        return (p * lanes[test]).clip(0, 20000), model

    with threadpool_limits(limits=2):
        for k in range(5):
            train = np.r_[np.flatnonzero(folds != k), outside_idx]
            test = np.flatnonzero(folds == k)
            for name in factories:
                predictions[name][test], _ = predict(name, train, test)
            print(f"Citywide direct estimator: calibration fold {k + 1}/5", flush=True)
        cv = [{"model": name, "geh_lt5_share": float((geh(p, y[:ncal]) < 5).mean()),
               "mae_vph": float(np.abs(p - y[:ncal]).mean())} for name, p in predictions.items()]
        selected = min(cv, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        selection_path = folder / "selection.json"
        selection_path.write_text(json.dumps({"cv": cv, "selected": selected}, indent=2), encoding="utf-8")
        final, model = predict(selected["model"], np.r_[np.arange(ncal), outside_idx], np.arange(ncore))
    if model is not None:
        joblib.dump(model, folder / "experimental_count_estimator.joblib")
    table = pd.DataFrame(records[:ncore])
    table["estimated_vph"] = final
    table["geh"] = geh(final, y[:ncore])
    table.to_csv(folder / "estimates.csv", index=False)
    pd.DataFrame({"edge": calib, "fold": folds, "predicted_vph": predictions[selected["model"]],
                  "observed_vph": y[:ncal]}).to_csv(folder / "crossvalidated_counts.csv", index=False)
    report = {"protocol": protocol, "cv": cv, "selected": selected,
              "outside_reference_roads": len(outside_idx), "selection_sha256": sha256(selection_path),
              "scores": {s: {"roads": len(g), "geh_lt5_share": float(g.geh.lt(5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")}, "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"selected": selected, "scores": report["scores"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
