"""Test the citywide outside-counter prior with calibration-selected motorway endpoint restrictions."""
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
import sumolib  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_followup_report import checked  # noqa: E402
from scripts.madrid_endpoint_fit import forbidden_endpoint  # noqa: E402
from src.experiments.local_route_problem import LocalRouteProblem  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    folder = ROOT / "reports/madrid_core/citywide_local_fit"
    folder.mkdir(parents=True, exist_ok=True)
    regional = ROOT / "reports/madrid_core/citywide_prior"
    prior = regional / "updated_survey_prior.rou.xml"
    source = checked(regional / "evidence.json")
    if source["local_prior_sha256"] != sha256(prior) or not source["fit"]["success"]:
        raise ValueError("Regional prior changed or lacks a convergence certificate")
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    sensor = ROOT / "reports/madrid_core/wide_sensor_fit"
    endpoint_report = ROOT / "reports/madrid_core/endpoint_fit/evidence.json"
    endpoint = checked(endpoint_report)
    if endpoint["selected"]["candidate"] != "no_internal_motorway":
        raise ValueError("The fixed endpoint rule must be supported by its preceding calibration-only selection")
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    files = [Path(__file__), ROOT / "src/experiments/local_route_problem.py", ROOT / "src/experiments/entropy_routes.py",
             ROOT / "scripts/madrid_endpoint_fit.py", endpoint_report, net_path,
             regional / "evidence.json", prior, m / "targets/targets.csv", m / "targets/sets.json",
             m / "demand/edm2018_prior_pool.rou.xml", ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml",
             ROOT / "experiments/madrid/edm/aforos_np_core.csv", sensor / "crossvalidated_counts.csv", sensor / "estimates.csv"]
    cases = [{"regional_share": share, "pseudo_weight": weight} for share in (0., .5, 1.) for weight in (3., 30.)]
    protocol = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in files},
                "candidates": cases, "selection": "5-fold original calibration-road GEH share, then MAE, seed 7",
                "regional_stage": "Uses citywide outside counters; no local calibration or held-out labels",
                "endpoint_rule": "No internal motorway/trunk starts or ends; boundary endpoints remain permitted",
                "local_pseudo_counts": "Fold-excluded estimator for CV, excluded-road estimator for final fit",
                "heldout_counts_fit_or_select": False, "KL_weight": .03, "temporary_weight": 1,
                "scope": "Development route estimation; actual SUMO validation required", "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Registered local-regional experiment inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    problem = LocalRouteProblem(ROOT, prior)
    net = sumolib.net.readNet(str(net_path))
    keep = []
    for path in problem.paths:
        tokens = path.split()
        keep.append(not (forbidden_endpoint(net.getEdge(tokens[0]), True, ("motorway", "trunk")) or
                         forbidden_endpoint(net.getEdge(tokens[-1]), False, ("motorway", "trunk"))))
    keep = np.asarray(keep)
    problem.paths = [p for p, permitted in zip(problem.paths, keep) if permitted]
    problem.matrix = problem.matrix[:, keep]
    problem.old_q = problem.old_q[keep] * problem.old_q.sum() / problem.old_q[keep].sum()
    problem.new_q = problem.new_q[keep] * problem.new_q.sum() / problem.new_q[keep].sum()
    folds = problem.cv.fold.to_numpy()

    def evaluate(case):
        pred, diagnostics = np.zeros(len(problem.calib)), []
        for k in range(5):
            train, test = np.flatnonzero(folds != k), np.flatnonzero(folds == k)
            x, d = problem.fit(train, test, problem.cv.predicted_vph.to_numpy()[test], **case)
            pred[test] = problem.matrix[test] @ x
            diagnostics.append(d)
        row = {**case, "geh_lt5_share": float((geh(pred, problem.cy) < 5).mean()),
               "mae_vph": float(np.abs(pred - problem.cy).mean()),
               "all_folds_converged": all(d["success"] for d in diagnostics), "fold_diagnostics": diagnostics}
        print(f"Regional share {case['regional_share']}, pseudo {case['pseudo_weight']}: "
              f"CV {row['geh_lt5_share']:.1%}, MAE {row['mae_vph']:.1f}", flush=True)
        return row

    rows = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=2) as executor:
        for future in as_completed([executor.submit(evaluate, c) for c in cases]):
            rows.append(future.result())
            (folder / "checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    eligible = [r for r in rows if r["all_folds_converged"]]
    if not eligible:
        raise ValueError("No local-regional candidate converged")
    selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
    (folder / "selection.json").write_text(json.dumps(selected, indent=2), encoding="utf-8")
    held_i = np.array([problem.ei[e] for e in problem.held])
    with threadpool_limits(limits=2):
        x, diagnostics = problem.fit(np.arange(len(problem.calib)), held_i,
                                    problem.estimates.reindex(problem.held).to_numpy(),
                                    selected["regional_share"], selected["pseudo_weight"])
    if not diagnostics["success"]:
        raise ValueError("Final local-regional fit did not converge")
    count = problem.matrix @ x
    scored = problem.calib + problem.held
    table = pd.DataFrame({"edge": scored, "estimated_vph": count[:len(scored)],
                          "observed_vph": problem.observed.reindex(scored).to_numpy(),
                          "set": ["calibration"] * len(problem.calib) + ["validation"] * len(problem.held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    root = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(problem.paths, x)):
        if amount >= .05:
            ET.SubElement(root, "route", id=f"regional_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(root).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    report = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostics,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")}, "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"regional_share": selected["regional_share"], "scores": report["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
