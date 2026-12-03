"""Add previously unused current counters on roads outside the frozen scored road groups."""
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
from scipy.sparse import csr_matrix, vstack  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_endpoint_fit import forbidden_endpoint  # noqa: E402
from scripts.madrid_followup_report import checked  # noqa: E402
from src.experiments.entropy_routes import fit_entropy_routes  # noqa: E402
from src.experiments.local_route_problem import LocalRouteProblem  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def auxiliary_counter_targets(raw, mapping, excluded_roads, minimum_per_quarter=20):
    permitted = mapping[~mapping.edge.isin(excluded_roads) & mapping.edge.notna()][["id", "edge"]]
    # A second detector ID on an excluded road is excluded as well.
    data = raw[raw.id.isin(permitted.id)].copy()
    data = data[data.valid & data.fecha.dt.month.isin([4, 5, 6, 7]) &
                data.fecha.dt.dayofweek.lt(5) & data.fecha.dt.hour.eq(8)].copy()
    data["k"] = data.fecha.dt.minute // 15
    quarters = data.groupby(["id", "k"])["count"].agg(["median", "size"]).reset_index()
    quality = quarters.groupby("id").agg(slots=("k", "nunique"), minimum_samples=("size", "min"))
    quality = quality[quality.slots.eq(4) & quality.minimum_samples.ge(minimum_per_quarter)]
    hourly = quarters[quarters.id.isin(quality.index)].groupby("id")["median"].sum().rename("hourly_vph")
    result = permitted.merge(hourly, on="id").merge(quality, on="id")
    if set(result.edge) & set(excluded_roads):
        raise ValueError("An excluded road entered auxiliary constraints")
    return result


def main() -> int:
    folder = ROOT / "reports/madrid_core/boundary_counter_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    prior = m / "demand/edm2018_prior_pool.rou.xml"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    counts_path = ROOT / "data/processed/madrid_core_counts.parquet"
    mapping_path = m / "network/detectors.csv"
    local_path = ROOT / "reports/madrid_core/citywide_local_fit/evidence.json"
    preceding = checked(local_path)
    if preceding["selected"]["regional_share"] != 0 or preceding["selected"]["pseudo_weight"] != 30:
        raise ValueError("The preceding calibration-selected baseline changed")
    sources = [Path(__file__), ROOT / "scripts/madrid_endpoint_fit.py", counts_path, mapping_path,
               local_path, ROOT / "src/experiments/local_route_problem.py", net_path, prior,
               ROOT / "src/experiments/entropy_routes.py", m / "targets/sets.json", m / "targets/targets.csv",
               ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml", ROOT / "experiments/madrid/edm/aforos_np_core.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/estimates.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/crossvalidated_counts.csv"]
    protocol = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources},
                "new_labels": "Only detector IDs on unscored roads; every original calibration and held-out road excluded",
                "original_targets_changed": False, "minimum_observations_each_quarter": 20,
                "auxiliary_variance": "max((0.15 * hourly_vph)^2, hourly_vph, 25) / weight",
                "weight_candidates": [0, 1, 10], "selection": "Original calibration-only five folds: GEH, then MAE",
                "endpoint_rule": "The preceding calibration-selected no-internal-motorway rule",
                "heldout_labels_fit_or_select": False, "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Boundary experiment inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    problem = LocalRouteProblem(ROOT, prior)
    auxiliary = auxiliary_counter_targets(pd.read_parquet(counts_path), pd.read_csv(mapping_path),
                                          problem.calib + problem.held)
    auxiliary.to_csv(folder / "new_counter_targets.csv", index=False)
    grouped = auxiliary.groupby("edge").hourly_vph.mean()
    if grouped.empty:
        raise ValueError("No auxiliary current counters meet the declared completeness rule")
    net = sumolib.net.readNet(str(net_path))
    keep = []
    for path in problem.paths:
        tokens = path.split()
        keep.append(not (forbidden_endpoint(net.getEdge(tokens[0]), True, ("motorway", "trunk")) or
                         forbidden_endpoint(net.getEdge(tokens[-1]), False, ("motorway", "trunk"))))
    keep = np.asarray(keep)
    problem.paths = [p for p, allowed in zip(problem.paths, keep) if allowed]
    problem.matrix = problem.matrix[:, keep]
    problem.old_q = problem.old_q[keep] * problem.old_q.sum() / problem.old_q[keep].sum()
    extra_index = {edge: i for i, edge in enumerate(grouped.index)}
    rr, cc = [], []
    for j, path in enumerate(problem.paths):
        for edge in path.split():
            if edge in extra_index:
                rr.append(extra_index[edge])
                cc.append(j)
    extra_matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(grouped), len(problem.paths)))
    extra_y = grouped.to_numpy(float)

    def fit(train, pseudo_idx, pseudo_y, weight):
        a, y = problem.matrix[train], problem.cy[train]
        variance = np.maximum(y, 25)
        p = a @ problem.old_q
        scale = np.sum(p * y / variance) / max(np.sum(p * p / variance), 1e-9)
        q0 = np.maximum(problem.old_q * scale, 1e-6)
        permitted = {problem.calib[i] for i in train}
        ratios = problem.overlap[problem.overlap.edge.isin(permitted)].copy()
        ratios["ratio"] = ratios.edge.map(problem.observed) / ratios.h08.clip(lower=25)
        by_year = ratios.groupby("year").ratio.median()
        fallback = float(ratios.ratio.median()) if len(ratios) else 1.
        ty = problem.new.h08.to_numpy() * problem.new.year.map(by_year).fillna(fallback).to_numpy()
        ti = np.array([problem.ei[e] for e in problem.new.edge])
        a = vstack([a, problem.matrix[ti], problem.matrix[pseudo_idx]], format="csr")
        y = np.r_[y, ty, pseudo_y]
        variance = np.r_[variance, np.maximum((.5 * ty) ** 2, np.maximum(ty, 25)),
                         np.maximum((.5 * pseudo_y) ** 2, np.maximum(pseudo_y, 25)) / 30]
        if weight:
            a = vstack([a, extra_matrix], format="csr")
            y = np.r_[y, extra_y]
            variance = np.r_[variance, np.maximum((.15 * extra_y) ** 2, np.maximum(extra_y, 25)) / weight]
        return fit_entropy_routes(a, y, variance, q0, .03)

    rows = []
    with threadpool_limits(limits=2):
        folds = problem.cv.fold.to_numpy()
        for weight in protocol["weight_candidates"]:
            pred, diagnostics = np.zeros(len(problem.calib)), []
            for k in range(5):
                train, test = np.flatnonzero(folds != k), np.flatnonzero(folds == k)
                x, diagnostic = fit(train, test, problem.cv.predicted_vph.to_numpy()[test], weight)
                pred[test] = problem.matrix[test] @ x
                diagnostics.append(diagnostic)
            row = {"weight": weight, "geh_lt5_share": float((geh(pred, problem.cy) < 5).mean()),
                   "mae_vph": float(np.abs(pred - problem.cy).mean()),
                   "all_folds_converged": all(d["success"] for d in diagnostics), "fold_diagnostics": diagnostics}
            rows.append(row)
            print(f"New boundary counters weight {weight}: CV {row['geh_lt5_share']:.1%}; MAE {row['mae_vph']:.1f}", flush=True)
        selected = min((r for r in rows if r["all_folds_converged"]),
                       key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        selection_path = folder / "selection.json"
        selection_path.write_text(json.dumps(selected, indent=2), encoding="utf-8")
        held = np.array([problem.ei[e] for e in problem.held])
        x, diagnostic = fit(np.arange(len(problem.calib)), held,
                            problem.estimates.reindex(problem.held).to_numpy(), selected["weight"])
    if not diagnostic["success"]:
        raise ValueError("Final augmented fit failed convergence")
    prediction = problem.matrix @ x
    scored = problem.calib + problem.held
    table = pd.DataFrame({"edge": scored, "estimated_vph": prediction[:len(scored)],
                          "observed_vph": problem.observed.reindex(scored).to_numpy(),
                          "set": ["calibration"] * len(problem.calib) + ["validation"] * len(problem.held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    xml = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(problem.paths, x)):
        if amount >= .05:
            ET.SubElement(xml, "route", id=f"boundary_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(xml).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    report = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostic,
              "new_counter_ids": len(auxiliary), "new_roads": len(grouped), "selection_sha256": sha256(selection_path),
              "scores": {s: {"roads": len(g), "geh_lt5_share": float(g.geh.lt(5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")}, "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"new_roads": len(grouped), "selected_weight": selected["weight"], "scores": report["scores"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
