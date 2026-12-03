"""Test route-endpoint restrictions with the original calibration folds and road targets."""
from __future__ import annotations

import copy
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.local_route_problem import LocalRouteProblem  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def forbidden_endpoint(edge, incoming: bool, classes: tuple[str, ...]) -> bool:
    """A boundary endpoint remains allowed; internal major-road endpoints are the tested assumption."""
    connections = edge.getIncoming() if incoming else edge.getOutgoing()
    return any(value in edge.getType() for value in classes) and not edge.is_fringe(connections)


def main() -> int:
    folder = ROOT / "reports/madrid_core/endpoint_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    prior = m / "demand/edm2018_prior_pool.rou.xml"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    sources = [Path(__file__), ROOT / "src/experiments/local_route_problem.py",
               ROOT / "src/experiments/entropy_routes.py", net_path, prior,
               m / "targets/sets.json", m / "targets/targets.csv",
               ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml",
               ROOT / "experiments/madrid/edm/aforos_np_core.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/estimates.csv",
               ROOT / "reports/madrid_core/wide_sensor_fit/crossvalidated_counts.csv"]
    cases = {"original": (), "no_internal_motorway": ("motorway", "trunk"),
             "major_roads_through_only": ("motorway", "trunk", "primary", "secondary")}
    protocol = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources},
                "candidates": cases, "selection": "Original five calibration-road folds: GEH share, then MAE",
                "heldout_labels_fit_or_select": False, "pseudo_count_weight": 30,
                "scope": "Endpoint assumptions; frontage access is not independently surveyed",
                "prior_total_mass_preserved": True, "app_model_replaced": False}
    protocol_path = folder / "protocol.json"
    if protocol_path.exists() and json.loads(protocol_path.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Endpoint experiment inputs changed")
    protocol_path.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    base = LocalRouteProblem(ROOT, prior)
    network = sumolib.net.readNet(str(net_path))
    problems, rows = {}, []
    with threadpool_limits(limits=2):
        for name, classes in cases.items():
            keep = []
            for path in base.paths:
                tokens = path.split()
                bad = forbidden_endpoint(network.getEdge(tokens[0]), True, classes) or forbidden_endpoint(
                    network.getEdge(tokens[-1]), False, classes)
                keep.append(not bad)
            keep = np.asarray(keep)
            problem = copy.copy(base)
            problem.paths = [p for p, allowed in zip(base.paths, keep) if allowed]
            problem.matrix = base.matrix[:, keep]
            problem.old_q = base.old_q[keep] * base.old_q.sum() / base.old_q[keep].sum()
            problem.new_q = problem.old_q.copy()
            problems[name] = problem
            fold = problem.cv.fold.to_numpy()
            prediction, diagnostics = np.zeros(len(problem.calib)), []
            for k in range(5):
                train, test = np.flatnonzero(fold != k), np.flatnonzero(fold == k)
                x, diagnostic = problem.fit(train, test, problem.cv.predicted_vph.to_numpy()[test], 0, 30)
                prediction[test] = problem.matrix[test] @ x
                diagnostics.append(diagnostic)
            row = {"candidate": name, "routes": len(problem.paths), "removed_routes": int((~keep).sum()),
                   "removed_prior_mass_share": float(base.old_q[~keep].sum() / base.old_q.sum()),
                   "geh_lt5_share": float((geh(prediction, problem.cy) < 5).mean()),
                   "mae_vph": float(np.abs(prediction - problem.cy).mean()),
                   "all_folds_converged": all(d["success"] for d in diagnostics), "fold_diagnostics": diagnostics}
            rows.append(row)
            (folder / "checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
            print(f"Endpoint {name}: calibration CV {row['geh_lt5_share']:.1%}; MAE {row['mae_vph']:.1f}; "
                  f"{row['removed_routes']} routes removed", flush=True)
        eligible = [r for r in rows if r["all_folds_converged"]]
        if not eligible:
            raise ValueError("No endpoint candidate converged in all calibration folds")
        selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
        selection_path = folder / "selection.json"
        selection_path.write_text(json.dumps(selected, indent=2), encoding="utf-8")
        problem = problems[selected["candidate"]]
        held = np.array([problem.ei[e] for e in problem.held])
        x, diagnostic = problem.fit(np.arange(len(problem.calib)), held,
                                    problem.estimates.reindex(problem.held).to_numpy(), 0, 30)
    if not diagnostic["success"]:
        raise ValueError("Final endpoint fit failed convergence")
    prediction = problem.matrix @ x
    all_roads = problem.calib + problem.held
    table = pd.DataFrame({"edge": all_roads, "estimated_vph": prediction[:len(all_roads)],
                          "observed_vph": problem.observed.reindex(all_roads).to_numpy(),
                          "set": ["calibration"] * len(problem.calib) + ["validation"] * len(problem.held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    xml = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(problem.paths, x)):
        if amount >= .05:
            ET.SubElement(xml, "route", id=f"endpoint_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(xml).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    evidence = {"protocol": protocol, "selection_sha256": sha256(selection_path), "cv": rows,
                "selected": selected, "fit": diagnostic, "simulated": False, "app_model_replaced": False,
                "scores": {s: {"roads": len(g), "geh_lt5_share": float(g.geh.lt(5).mean()),
                               "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                           for s, g in table.groupby("set")}}
    (folder / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps({"selected": selected["candidate"], "scores": evidence["scores"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
