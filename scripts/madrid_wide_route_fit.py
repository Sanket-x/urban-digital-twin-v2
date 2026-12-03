"""Test weak missing-road count estimates in the route fit, choosing weight on calibration folds."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.sparse import csr_matrix, vstack  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.entropy_routes import fit_entropy_routes  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    folder = ROOT / "reports/madrid_core/wide_route_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    previous = ROOT / "reports/madrid_core/wide_sensor_fit"
    files = [Path(__file__), ROOT / "src/experiments/entropy_routes.py", previous / "evidence.json",
             previous / "estimates.csv", previous / "crossvalidated_counts.csv",
             m / "targets/sets.json", m / "targets/targets.csv", m / "demand/edm2018_prior_pool.rou.xml",
             ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml", ROOT / "experiments/madrid/edm/aforos_np_core.csv"]
    protocol = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in files},
                "auxiliary_weights": [0, .3, 3, 30], "auxiliary_relative_uncertainty": .5,
                "selection": "5-fold original calibration-road GEH pass share, then MAE; seed 7",
                "CV_pseudo_counts": "Only that fold's missing roads, predicted with entire fold excluded by wide estimator",
                "final_pseudo_counts": "33 originally missing roads, predicted without any labels on those roads",
                "temporary_weight": 1, "KL_weight": .03, "random_route_prior_share": .3,
                "actual_heldout_labels_used_for_fitting": False, "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Registered route experiment inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    sets = json.loads((m / "targets/sets.json").read_text())
    calib, held = sorted(sets["calibration"]), sorted(sets["validation"])
    original = pd.read_csv(m / "targets/targets.csv")
    observed = original[original.k.between(4, 7)].groupby("edge")["count"].sum()
    cv_counts = pd.read_csv(previous / "crossvalidated_counts.csv").set_index("edge").reindex(calib)
    predictions = pd.read_csv(previous / "estimates.csv").set_index("edge").estimated_vph
    if cv_counts.isna().any().any() or len(cv_counts) != 131:
        raise ValueError("Every original calibration road needs one out-of-fold estimate")
    temp = pd.read_csv(files[-1]).dropna(subset=["edge", "h08"])
    temp = temp[temp.h08 >= 0].sort_values("year").groupby("edge").tail(1).copy()
    new = temp[~temp.edge.isin(calib + held)].copy()
    overlap = temp[temp.edge.isin(calib)].copy()
    routes = {}
    for r in ET.parse(m / "demand/edm2018_prior_pool.rou.xml").getroot().iter("route"):
        routes[r.get("edges")] = routes.get(r.get("edges"), 0) + float(r.get("probability", 1)) / 2
    extra = {}
    for v in ET.parse(ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml").getroot().iter("vehicle"):
        path = v.find("route").get("edges")
        if path not in routes:
            extra[path] = extra.get(path, 0) + 1
    factor = sum(routes.values()) * .3 / .7 / max(sum(extra.values()), 1)
    routes.update({r: w * factor for r, w in extra.items()})
    paths, q = list(routes), np.array(list(routes.values()), float)
    all_edges = calib + held + sorted(set(new.edge))
    ei = {e: i for i, e in enumerate(all_edges)}
    rr, cc = [], []
    for j, path in enumerate(paths):
        for e in set(path.split()):
            if e in ei:
                rr.append(ei[e])
                cc.append(j)
    matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(all_edges), len(paths)))
    cy = observed.reindex(calib).to_numpy(float)
    folds = cv_counts.fold.to_numpy()

    def fit(train, pseudo_idx, pseudo_y, weight):
        a, y = matrix[train], cy[train]
        variance = np.maximum(y, 25)
        prior_flow = a @ q
        scale = float(np.sum(prior_flow * y / variance) / max(np.sum(prior_flow ** 2 / variance), 1e-9))
        q0 = np.maximum(q * scale, 1e-6)
        permitted = {calib[i] for i in train}
        ratios = overlap[overlap.edge.isin(permitted)].copy()
        ratios["ratio"] = ratios.edge.map(observed) / ratios.h08.clip(lower=25)
        by_year = ratios.groupby("year").ratio.median()
        fallback = float(ratios.ratio.median()) if len(ratios) else 1.
        ty = new.h08.to_numpy() * new.year.map(by_year).fillna(fallback).to_numpy()
        ti = np.array([ei[e] for e in new.edge])
        a = vstack([a, matrix[ti]], format="csr")
        y = np.r_[y, ty]
        variance = np.r_[variance, np.maximum((.5 * ty) ** 2, np.maximum(ty, 25))]
        if weight:
            a = vstack([a, matrix[pseudo_idx]], format="csr")
            y = np.r_[y, pseudo_y]
            variance = np.r_[variance, np.maximum((.5 * pseudo_y) ** 2, np.maximum(pseudo_y, 25)) / weight]
        return fit_entropy_routes(a, y, variance, q0, .03)

    def evaluate(weight):
        pred = np.zeros(len(calib))
        diagnostics = []
        for k in range(5):
            train, test = np.flatnonzero(folds != k), np.flatnonzero(folds == k)
            pseudo_y = cv_counts.predicted_vph.to_numpy()[test]
            x, d = fit(train, test, pseudo_y, weight)
            diagnostics.append(d)
            pred[test] = matrix[test] @ x
        row = {"weight": weight, "geh_lt5_share": float((geh(pred, cy) < 5).mean()),
               "mae_vph": float(np.abs(pred - cy).mean()), "all_folds_converged": all(d["success"] for d in diagnostics),
               "fold_diagnostics": diagnostics}
        print(f"Weight {weight}: CV {row['geh_lt5_share']:.1%}, MAE {row['mae_vph']:.1f}", flush=True)
        return row

    rows = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(evaluate, weight) for weight in protocol["auxiliary_weights"]]
        for f in as_completed(futures):
            rows.append(f.result())
            (folder / "checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    eligible = [r for r in rows if r["all_folds_converged"]]
    if not eligible:
        raise ValueError("No route estimator converged in all folds")
    selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
    (folder / "selection.json").write_text(json.dumps(selected, indent=2), encoding="utf-8")
    hi = np.array([ei[e] for e in held])
    with threadpool_limits(limits=2):
        x, diagnostic = fit(np.arange(len(calib)), hi, predictions.reindex(held).to_numpy(), selected["weight"])
    if not diagnostic["success"]:
        raise ValueError("Final route fit did not converge")
    p = matrix @ x
    table = pd.DataFrame({"edge": calib + held, "estimated_vph": p[:len(calib) + len(held)],
                          "observed_vph": observed.reindex(calib + held).to_numpy(),
                          "set": ["calibration"] * len(calib) + ["validation"] * len(held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    root = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(paths, x)):
        if amount >= .05:
            ET.SubElement(root, "route", id=f"wide_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(root).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    report = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostic,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")},
              "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected_weight": selected["weight"], "scores": report["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
