"""Add dated, independent temporary counter locations as weak route-flow priors.

Only temporary counters on roads outside the permanent calibration AND held-out sets constrain
the fit. Overlapping calibration roads estimate a year scale; held-out 2026 counts never do.
"""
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
from scipy.optimize import minimize  # noqa: E402
from scipy.sparse import csr_matrix  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    folder = ROOT / "reports/madrid_core/temporary_count_prior"
    folder.mkdir(parents=True, exist_ok=True)
    prior_file = m / "demand/edm2018_prior_pool.rou.xml"
    extra_file = ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml"
    temp_file = ROOT / "experiments/madrid/edm/aforos_np_core.csv"
    sets_file, target_file = m / "targets/sets.json", m / "targets/targets.csv"
    sets = json.loads(sets_file.read_text())
    calib, held = sorted(sets["calibration"]), sorted(sets["validation"])
    counts = pd.read_csv(target_file)
    observed = counts[counts.k.between(4, 7)].groupby("edge")["count"].sum()
    temp = pd.read_csv(temp_file).dropna(subset=["edge", "h08"])
    temp = temp[temp.h08 >= 0].sort_values("year").groupby("edge").tail(1).copy()
    new = temp[~temp.edge.isin(calib + held)].copy()
    # No historical counts at held-out roads are admitted either, preserving spatial separation.
    temp = temp[temp.edge.isin(calib)].copy()
    routes = {}
    for r in ET.parse(prior_file).getroot().iter("route"):
        routes[r.get("edges")] = routes.get(r.get("edges"), 0) + float(r.get("probability", 1)) / 2
    q_sum = sum(routes.values())
    extras = {}
    for vehicle in ET.parse(extra_file).getroot().iter("vehicle"):
        path = vehicle.find("route").get("edges")
        if path not in routes:
            extras[path] = extras.get(path, 0) + 1
    if extras:
        factor = q_sum * 0.3 / 0.7 / sum(extras.values())
        routes.update({r: w * factor for r, w in extras.items()})
    paths = list(routes)
    q = np.array(list(routes.values()), float)
    all_edges = calib + held + sorted(set(new.edge))
    ei = {e: i for i, e in enumerate(all_edges)}
    rr, cc = [], []
    for j, path in enumerate(paths):
        for edge in set(path.split()):
            if edge in ei:
                rr.append(ei[edge])
                cc.append(j)
    matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(all_edges), len(paths)))
    ci = np.arange(len(calib))
    cy = observed.reindex(calib).to_numpy(float)
    fold = np.random.default_rng(7).permutation(np.arange(len(calib)) % 5)
    lam = 0.03  # already selected in the original calibration-road CV; not selected on held-out counts
    weights = [0.0, 0.1, 1.0, 10.0]
    protocol = {"temporary_locations": len(new), "temporary_years": sorted(new.year.unique().tolist()),
                "temporary_edges": new.edge.tolist(), "heldout_historical_counts_used": False,
                "selection": "5-fold calibration-road CV only; year scale re-estimated within each fold",
                "temporary_weights": weights, "KL_weight": lam, "extra_random_route_prior_share": 0.3,
                "historical_relative_uncertainty": 0.5,
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (prior_file, extra_file, temp_file, sets_file, target_file, Path(__file__))}}
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")

    def fit(train_idx, temp_weight):
        a = matrix[train_idx]
        y = cy[train_idx]
        var = np.maximum(y, 25)
        pq = a @ q
        scale = float(np.sum(pq * y / var) / max(np.sum(pq * pq / var), 1e-9))
        q0 = np.maximum(scale * q, 1e-6)
        logq = np.log(q0)
        allowed = {calib[i] for i in train_idx}
        ratios = temp[temp.edge.isin(allowed)].copy()
        ratios["ratio"] = ratios.edge.map(observed) / ratios.h08.clip(lower=25)
        # Bridge each survey year using allowed calibration roads only, never a held-out or CV-test road.
        by_year = ratios.groupby("year").ratio.median()
        fallback = float(ratios.ratio.median()) if len(ratios) else 1.0
        ty = new.h08.to_numpy() * new.year.map(by_year).fillna(fallback).to_numpy()
        ti = np.array([ei[e] for e in new.edge])
        ta = matrix[ti]
        tv = np.maximum((0.5 * ty) ** 2, np.maximum(ty, 25))

        def objective(z):
            x = np.exp(z)
            residual = a @ x - y
            value = np.sum(residual * residual / var) + lam * np.sum(x * (z - logq) - x + q0)
            gradient = 2 * (a.T @ (residual / var)) + lam * (z - logq)
            if temp_weight:
                tr = ta @ x - ty
                value += temp_weight * np.sum(tr * tr / tv)
                gradient += temp_weight * 2 * (ta.T @ (tr / tv))
            return float(value), gradient * x

        result = minimize(objective, np.log(q0), jac=True, method="L-BFGS-B", bounds=[(-18, 14)] * len(q0),
                          options={"maxiter": 1800, "ftol": 1e-7})
        return np.exp(result.x), {"success": bool(result.success), "message": str(result.message),
                                  "year_scales": {str(k): float(v) for k, v in by_year.items()}, "fallback_scale": fallback}

    def cv_weight(weight):
        pred = np.zeros(len(calib))
        failed = []
        for k in range(5):
            train, test = fold != k, fold == k
            x, diagnostics = fit(ci[train], weight)
            pred[test] = matrix[ci[test]] @ x
            if not diagnostics["success"]:
                failed.append(diagnostics)
        row = {"temporary_weight": weight, "cv_geh_lt5_share": float((geh(pred, cy) < 5).mean()),
               "cv_mae_vph": float(np.abs(pred - cy).mean()), "optimizer_failures": failed}
        print(json.dumps(row), flush=True)
        return row

    rows = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(cv_weight, w) for w in weights]
        for f in as_completed(futures):
            rows.append(f.result())
            (folder / "cv_checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    eligible = [r for r in rows if not r["optimizer_failures"]]
    if not eligible:
        raise ValueError("No temporary-prior candidate converged in all calibration folds")
    selected = min(eligible, key=lambda r: (-r["cv_geh_lt5_share"], r["cv_mae_vph"]))
    x, diagnostics = fit(ci, selected["temporary_weight"])
    p = matrix @ x
    scored = pd.DataFrame({"edge": all_edges[:len(calib) + len(held)],
                           "estimated_vph": p[:len(calib) + len(held)]})
    scored["observed_vph"] = scored.edge.map(observed)
    scored["set"] = np.where(scored.edge.isin(calib), "calibration", "validation")
    scored["geh"] = geh(scored.estimated_vph, scored.observed_vph)
    scored.to_csv(folder / "estimates.csv", index=False)
    route_root = ET.Element("routes")
    for j, (path, flow) in enumerate(zip(paths, x)):
        if flow >= 0.05:
            ET.SubElement(route_root, "route", id=f"temp_{j}", edges=path, probability=f"{flow:.5f}")
    ET.ElementTree(route_root).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    report = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostics,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in scored.groupby("set")}, "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": selected, "scores": report["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
