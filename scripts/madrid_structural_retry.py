"""Calibration-only test of coherent OD route choices and ambiguous-counter quarantine.

The frozen road groups, observed targets and total-edge-flow scoring remain unchanged. Named turn
counters are audited from source metadata, never identified from the size of their count residual.
"""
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
from src.experiments.entropy_routes import fit_entropy_routes  # noqa: E402
from src.experiments.local_route_problem import LocalRouteProblem  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.experiments.route_groups import endpoint_group_keys, route_group_expansion  # noqa: E402


def ambiguous_roads(mapping: pd.DataFrame) -> set[str]:
    """Source descriptions explicitly identifying a turning counter, independent of values."""
    return set(mapping.loc[mapping.nombre.fillna("").str.contains(r"\bgiro\b", case=False, regex=True),
                           "edge"].dropna())


def main() -> int:
    folder = ROOT / "reports/madrid_core/structural_retry"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    prior_path = m / "demand/edm2018_prior_pool.rou.xml"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    mapping_path = m / "network/detectors.csv"
    count_path = ROOT / "data/processed/madrid_core_counts.parquet"
    previous_path = ROOT / "reports/madrid_core/boundary_counter_fit/evidence.json"
    previous = checked(previous_path)
    weight = previous["selected"]["weight"]
    modes = ["independent", "exact_od", "zone_250", "zone_500"]
    sources = [Path(__file__), ROOT / "src/experiments/route_groups.py", net_path, prior_path,
               mapping_path, count_path, previous_path, m / "targets/targets.csv", m / "targets/sets.json",
               ROOT / "src/experiments/local_route_problem.py", ROOT / "src/experiments/entropy_routes.py",
               ROOT / "scripts/madrid_boundary_counter_fit.py", ROOT / "scripts/madrid_endpoint_fit.py",
               ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml", ROOT / "experiments/madrid/edm/aforos_np_core.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/estimates.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/crossvalidated_counts.csv"]
    protocol = {"registered_at_utc": datetime.now(timezone.utc).isoformat(),
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources},
                "candidates": [{"mode": mode, "quarantine_turn_counters": quarantine}
                               for mode in modes for quarantine in (False, True)],
                "selection": "Original five calibration-road folds; GEH<5 share, then MAE; all folds converged",
                "quarantine_rule": "Any original road with a source detector name containing the word GIRO",
                "quarantine_scope": "Exclude ambiguous roads from fitting only; all 131 CV roads still scored",
                "group_prior": "Keep prior route shares within each directed endpoint group; adjust group demand",
                "auxiliary_weight": weight, "pseudo_weight": 30, "entropy_regularization": .03,
                "holdout_counts_fit_or_select": False, "original_targets_changed": False,
                "scoring_changed": False, "app_model_replaced": False,
                "proceed_to_sumo_if": "Selected candidate improves on reproduced baseline calibration CV",
                "limitation": "Named movement counters suggest incompatible total-edge measurements; lane coverage is not field verified"}
    pfile = folder / "protocol.json"
    if pfile.exists():
        saved = json.loads(pfile.read_text())
        if saved["inputs"] != protocol["inputs"] or saved["candidates"] != protocol["candidates"]:
            raise ValueError("Registered structural retry changed; use a new version")
        protocol = saved
    else:
        pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    mapping = pd.read_csv(mapping_path)
    ambiguous = ambiguous_roads(mapping)
    problem = LocalRouteProblem(ROOT, prior_path)
    audit = mapping[mapping.edge.isin(ambiguous)].copy()
    audit["set"] = np.where(audit.edge.isin(problem.calib), "calibration",
                            np.where(audit.edge.isin(problem.held), "validation", "other"))
    audit["explicit_turn_counter"] = audit.nombre.fillna("").str.contains(r"\bgiro\b", case=False, regex=True)
    audit.to_csv(folder / "measurement_audit.csv", index=False)
    net = sumolib.net.readNet(str(net_path))
    keep = np.array([not (forbidden_endpoint(net.getEdge(p.split()[0]), True, ("motorway", "trunk")) or
                         forbidden_endpoint(net.getEdge(p.split()[-1]), False, ("motorway", "trunk")))
                     for p in problem.paths])
    problem.paths = [p for p, allowed in zip(problem.paths, keep) if allowed]
    problem.matrix = problem.matrix[:, keep]
    problem.old_q = problem.old_q[keep] * problem.old_q.sum() / problem.old_q[keep].sum()
    aux = auxiliary_counter_targets(pd.read_parquet(count_path), mapping, problem.calib + problem.held)
    grouped = aux.groupby("edge").hourly_vph.mean()
    aux.to_csv(folder / "auxiliary_counters.csv", index=False)
    extra_index = {edge: i for i, edge in enumerate(grouped.index)}
    rr, cc = [], []
    for j, path in enumerate(problem.paths):
        for edge in path.split():
            if edge in extra_index:
                rr.append(extra_index[edge])
                cc.append(j)
    extra_matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(grouped), len(problem.paths)))
    extra_y = grouped.to_numpy(float)
    expansions = {mode: route_group_expansion(problem.old_q, endpoint_group_keys(problem.paths, net, mode))
                  for mode in modes}

    def fit(train, pseudo_idx, pseudo_y, mode, quarantine):
        if quarantine:
            train = np.array([i for i in train if problem.calib[i] not in ambiguous], dtype=int)
        a, y = problem.matrix[train], problem.cy[train]
        variance = np.maximum(y, 25)
        expected = a @ problem.old_q
        scale = np.sum(expected * y / variance) / max(np.sum(expected ** 2 / variance), 1e-9)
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
        expansion, group_prior = expansions[mode]
        x, diagnostic = fit_entropy_routes(a @ expansion, y, variance, np.maximum(group_prior * scale, 1e-6), .03)
        diagnostic["groups"] = len(group_prior)
        return expansion @ x, diagnostic

    rows = []
    predictions = {}
    folds = problem.cv.fold.to_numpy()
    with threadpool_limits(limits=2):
        for candidate in protocol["candidates"]:
            mode, quarantine = candidate["mode"], candidate["quarantine_turn_counters"]
            pred, diagnostics = np.zeros(len(problem.calib)), []
            for k in range(5):
                train, test = np.flatnonzero(folds != k), np.flatnonzero(folds == k)
                x, diagnostic = fit(train, test, problem.cv.predicted_vph.to_numpy()[test], mode, quarantine)
                pred[test] = problem.matrix[test] @ x
                diagnostics.append(diagnostic)
            row = {**candidate, "geh_lt5_share": float((geh(pred, problem.cy) < 5).mean()),
                   "mae_vph": float(np.abs(pred - problem.cy).mean()),
                   "all_folds_converged": all(d["success"] for d in diagnostics), "fold_diagnostics": diagnostics}
            rows.append(row)
            predictions[(mode, quarantine)] = pred
            (folder / "cv_checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
            print(f"{mode}, quarantine={quarantine}: CV {row['geh_lt5_share']:.1%}; MAE {row['mae_vph']:.2f}; "
                  f"groups={diagnostics[0]['groups']}; converged={row['all_folds_converged']}", flush=True)
        eligible = [r for r in rows if r["all_folds_converged"]]
        if not eligible:
            raise ValueError("No structural retry candidate converged")
        selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        baseline = rows[0]
        expected_baseline = previous["selected"]
        if not np.isclose(baseline["geh_lt5_share"], expected_baseline["geh_lt5_share"]) or not np.isclose(
                baseline["mae_vph"], expected_baseline["mae_vph"], atol=1e-5):
            raise ValueError("Independent route control failed to reproduce the preceding experiment")
        selection_path = folder / "selection.json"
        selection_path.write_text(json.dumps(selected, indent=2), encoding="utf-8")
        improved = (-selected["geh_lt5_share"], selected["mae_vph"]) < (-baseline["geh_lt5_share"], baseline["mae_vph"])
        hi = np.array([problem.ei[e] for e in problem.held])
        x, diagnostic = fit(np.arange(len(problem.calib)), hi, problem.estimates.reindex(problem.held).to_numpy(),
                            selected["mode"], selected["quarantine_turn_counters"])
    if not diagnostic["success"]:
        raise ValueError("Selected final fit did not converge")
    scored = problem.calib + problem.held
    prediction = problem.matrix @ x
    table = pd.DataFrame({"edge": scored, "estimated_vph": prediction[:len(scored)],
                          "observed_vph": problem.observed.reindex(scored).to_numpy(),
                          "set": ["calibration"] * len(problem.calib) + ["validation"] * len(problem.held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    pd.DataFrame({"edge": problem.calib, "fold": folds,
                  "predicted_vph": predictions[(selected["mode"], selected["quarantine_turn_counters"])],
                  "observed_vph": problem.cy}).to_csv(folder / "crossvalidated_counts.csv", index=False)
    xml = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(problem.paths, x)):
        if amount >= .05:
            ET.SubElement(xml, "route", id=f"structural_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(xml).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    evidence = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostic,
                "selection_sha256": sha256(selection_path), "baseline_reproduced": True,
                "improved_calibration_cv": improved, "ready_for_sumo": improved,
                "ambiguous_calibration_roads": sorted(ambiguous & set(problem.calib)),
                "ambiguous_validation_roads": sorted(ambiguous & set(problem.held)),
                "scores": {s: {"roads": len(g), "geh_lt5_share": float(g.geh.lt(5).mean()),
                               "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                           for s, g in table.groupby("set")},
                "simulated": False, "app_model_replaced": False,
                "quarantine_limit": "Existing crossvalidated pseudo-counts were not retrained; may retain effects of ambiguous permitted references"}
    (folder / "evidence.json").write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": {k: selected[k] for k in ("mode", "quarantine_turn_counters", "geh_lt5_share", "mae_vph")},
                      "scores": evidence["scores"], "ready_for_sumo": improved}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
