"""Test explicit source-described turning counters without changing the frozen edge-flow gate."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.sparse import csr_matrix, vstack  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_boundary_counter_fit import auxiliary_counter_targets  # noqa: E402
from scripts.madrid_endpoint_fit import forbidden_endpoint  # noqa: E402
from scripts.madrid_followup_report import checked  # noqa: E402
from scripts.madrid_wide_sensor_fit import training_counts  # noqa: E402
from src.experiments.entropy_routes import fit_entropy_routes  # noqa: E402
from src.experiments.local_route_problem import LocalRouteProblem  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.experiments.movement_counts import route_measurements  # noqa: E402


# IDs and paths resolved from source descriptions and the existing network, without count residuals.
MOVEMENTS = {
    5592: ("-282463898#0", "-67497997#2"),  # FRENTE / straight
    11350: ("-282463898#0", "11497851#0"),  # turn to Santa Maria Magdalena
    4626: ("255327663#5", "14585940#1"),  # left to Eugenio Salazar
    5545: ("44334522#1", "241927854#1", "-419117853#1"),  # E-S to Paseo de La Habana
}
AMBIGUOUS = {p[0] for p in MOVEMENTS.values()}
UNQUALIFIED_ID = 5575
THROUGH_PATH = ("44334522#1", "241927854#1", "241922439")


def main() -> int:
    folder = ROOT / "reports/madrid_core/movement_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    prior = m / "demand/edm2018_prior_pool.rou.xml"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    mapping_path = m / "network/detectors.csv"
    count_path = ROOT / "data/processed/madrid_core_counts.parquet"
    previous_path = ROOT / "reports/madrid_core/boundary_counter_fit/evidence.json"
    previous = checked(previous_path)
    weight = previous["selected"]["weight"]
    sources = [Path(__file__), ROOT / "src/experiments/movement_counts.py", net_path, prior,
               mapping_path, count_path, previous_path, m / "targets/targets.csv", m / "targets/sets.json",
               ROOT / "src/experiments/local_route_problem.py", ROOT / "src/experiments/entropy_routes.py",
               ROOT / "scripts/madrid_boundary_counter_fit.py", ROOT / "scripts/madrid_endpoint_fit.py",
               ROOT / "scripts/madrid_wide_sensor_fit.py", ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml",
               ROOT / "experiments/madrid/edm/aforos_np_core.csv", ROOT / "reports/madrid_core/wide_sensor_fit/estimates.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/crossvalidated_counts.csv"]
    candidates = ["original_edge_mean", "named_turns_unqualified_total", "named_turns_unqualified_straight"]
    protocol = {"registered_at_utc": datetime.now(timezone.utc).isoformat(),
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources}, "candidates": candidates,
                "movement_definitions": {str(k): v for k, v in MOVEMENTS.items()},
                "unqualified_counter": UNQUALIFIED_ID, "straight_alternative": THROUGH_PATH,
                "selection": "Original five calibration-road folds, original total-edge GEH share then MAE",
                "new_constraints": "Separate original calibration detector counts on the three explicit-turn roads",
                "weighting": "Each detector variance multiplied by detectors per road; no added weight merely from splitting a road",
                "holdout_counts_fit_or_select": False, "original_scored_counts_changed": False,
                "scoring_changed": False, "auxiliary_weight": weight, "pseudo_weight": 30,
                "app_model_replaced": False, "proceed_to_sumo_if": "Improves reproduced baseline calibration CV",
                "limitations": ["Source labels support movement hypotheses, but physical detector lane coverage is not field verified",
                                "Original aggregate targets and all roads remain in scoring, including ambiguous held-out road",
                                "Unchanged pseudo-count model may retain ambiguity in permitted training references"]}
    pfile = folder / "protocol.json"
    if pfile.exists():
        saved = json.loads(pfile.read_text())
        if saved["inputs"] != protocol["inputs"]:
            raise ValueError("Movement-fit inputs changed")
        protocol = saved
    else:
        pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    problem = LocalRouteProblem(ROOT, prior)
    if AMBIGUOUS - set(problem.calib):
        raise ValueError("Movement constraints must refer only to original calibration roads")
    net = sumolib.net.readNet(str(net_path))
    for path in [*MOVEMENTS.values(), THROUGH_PATH]:
        for a, b in zip(path, path[1:]):
            if net.getEdge(b) not in net.getEdge(a).getOutgoing():
                raise ValueError("Source-described movement is not a legal path in this network")
    keep = np.array([not (forbidden_endpoint(net.getEdge(p.split()[0]), True, ("motorway", "trunk")) or
                         forbidden_endpoint(net.getEdge(p.split()[-1]), False, ("motorway", "trunk")))
                     for p in problem.paths])
    problem.paths = [p for p, allowed in zip(problem.paths, keep) if allowed]
    problem.matrix = problem.matrix[:, keep]
    problem.old_q = problem.old_q[keep] * problem.old_q.sum() / problem.old_q[keep].sum()
    mapping = pd.read_csv(mapping_path)
    raw = pd.read_parquet(count_path)
    # Filter to calibration detector IDs before deriving any movement count values.
    permitted_ids = set(mapping.loc[mapping.edge.isin(problem.calib), "id"])
    per_det = training_counts(raw[raw.id.isin(permitted_ids)].copy())
    dy = per_det[per_det.k.between(4, 7)].groupby("id")["median"].sum()
    detail = mapping[mapping.edge.isin(AMBIGUOUS) & mapping.id.isin(dy.index)][["id", "edge", "nombre"]].copy()
    detail["hourly_vph"] = detail.id.map(dy)
    if not set(MOVEMENTS).issubset(set(detail.id)) or UNQUALIFIED_ID not in set(detail.id):
        raise ValueError("Source-described detector cohort changed")
    reproduced = detail.groupby("edge").hourly_vph.mean()
    if not np.allclose(reproduced, problem.observed.reindex(reproduced.index), atol=1e-9):
        raise ValueError("Individual calibration detector counts do not reproduce frozen road averages")
    detail.to_csv(folder / "calibration_detector_components.csv", index=False)
    matrices = {}
    for candidate in candidates[1:]:
        definitions = []
        for row in detail.itertuples():
            definition = MOVEMENTS.get(row.id, (row.edge,))
            if row.id == UNQUALIFIED_ID and candidate.endswith("straight"):
                definition = THROUGH_PATH
            definitions.append(definition)
        matrices[candidate] = route_measurements(problem.paths, definitions)
    counts_per_edge = detail.groupby("edge").size()
    my = detail.hourly_vph.to_numpy()
    mv = np.maximum(my, 25) * detail.edge.map(counts_per_edge).to_numpy()
    aux = auxiliary_counter_targets(raw, mapping, problem.calib + problem.held)
    grouped = aux.groupby("edge").hourly_vph.mean()
    extra_matrix = route_measurements(problem.paths, [(e,) for e in grouped.index])
    extra_y = grouped.to_numpy(float)

    def fit(train, pseudo_idx, pseudo_y, candidate):
        training_edges = {problem.calib[i] for i in train}
        measured = np.array([e in training_edges for e in detail.edge])
        direct = train if candidate == candidates[0] else np.array(
            [i for i in train if problem.calib[i] not in AMBIGUOUS], dtype=int)
        a, y = problem.matrix[direct], problem.cy[direct]
        variance = np.maximum(y, 25)
        if candidate != candidates[0] and measured.any():
            a = vstack([a, matrices[candidate][measured]], format="csr")
            y, variance = np.r_[y, my[measured]], np.r_[variance, mv[measured]]
        expected = a @ problem.old_q
        scale = np.sum(expected * y / variance) / max(np.sum(expected ** 2 / variance), 1e-9)
        q0 = np.maximum(problem.old_q * scale, 1e-6)
        ratios = problem.overlap[problem.overlap.edge.isin(training_edges)].copy()
        # Historical bridge remains based on frozen edge counts, retaining the prior control.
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
        return fit_entropy_routes(csr_matrix(a), y, variance, q0, .03)

    rows, predictions = [], {}
    folds = problem.cv.fold.to_numpy()
    with threadpool_limits(limits=2):
        for candidate in candidates:
            pred, diagnostics = np.zeros(len(problem.calib)), []
            for k in range(5):
                train, test = np.flatnonzero(folds != k), np.flatnonzero(folds == k)
                x, diagnostic = fit(train, test, problem.cv.predicted_vph.to_numpy()[test], candidate)
                pred[test] = problem.matrix[test] @ x
                diagnostics.append(diagnostic)
            row = {"candidate": candidate, "geh_lt5_share": float((geh(pred, problem.cy) < 5).mean()),
                   "mae_vph": float(np.abs(pred - problem.cy).mean()),
                   "all_folds_converged": all(d["success"] for d in diagnostics), "fold_diagnostics": diagnostics}
            rows.append(row)
            predictions[candidate] = pred
            (folder / "cv_checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
            print(f"{candidate}: CV {row['geh_lt5_share']:.1%}; MAE {row['mae_vph']:.2f}; "
                  f"converged={row['all_folds_converged']}", flush=True)
        baseline = rows[0]
        if not np.isclose(baseline["geh_lt5_share"], previous["selected"]["geh_lt5_share"]) or not np.isclose(
                baseline["mae_vph"], previous["selected"]["mae_vph"], atol=1e-5):
            raise ValueError("Control did not reproduce the preceding baseline")
        selected = min((r for r in rows if r["all_folds_converged"]),
                       key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        selection_path = folder / "selection.json"
        selection_path.write_text(json.dumps(selected, indent=2), encoding="utf-8")
        improved = (-selected["geh_lt5_share"], selected["mae_vph"]) < (-baseline["geh_lt5_share"], baseline["mae_vph"])
        hi = np.array([problem.ei[e] for e in problem.held])
        x, diagnostic = fit(np.arange(len(problem.calib)), hi, problem.estimates.reindex(problem.held).to_numpy(),
                            selected["candidate"])
    if not diagnostic["success"]:
        raise ValueError("Final movement route fit did not converge")
    scored = problem.calib + problem.held
    prediction = problem.matrix @ x
    table = pd.DataFrame({"edge": scored, "estimated_vph": prediction[:len(scored)],
                          "observed_vph": problem.observed.reindex(scored).to_numpy(),
                          "set": ["calibration"] * len(problem.calib) + ["validation"] * len(problem.held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    pd.DataFrame({"edge": problem.calib, "fold": folds, "predicted_vph": predictions[selected["candidate"]],
                  "observed_vph": problem.cy}).to_csv(folder / "crossvalidated_counts.csv", index=False)
    xml = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(problem.paths, x)):
        if amount >= .05:
            ET.SubElement(xml, "route", id=f"movement_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(xml).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    report = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostic,
              "baseline_reproduced": True, "selection_sha256": sha256(selection_path),
              "ready_for_sumo": improved, "calibration_roads_with_new_operators": sorted(AMBIGUOUS),
              "scores": {s: {"roads": len(g), "geh_lt5_share": float(g.geh.lt(5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")}, "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": selected["candidate"], "scores": report["scores"], "ready_for_sumo": improved}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
