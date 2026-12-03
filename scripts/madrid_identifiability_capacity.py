"""Capacity-bounded missing-road ambiguity, without using held-out traffic counts.

The held-out traffic counts do not enter the linear programs. These are information diagnostics,
not a replacement for simulated validation or a claim of calibration success.
"""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.optimize import linprog  # noqa: E402
from scipy.sparse import csr_matrix, vstack  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.madrid_validation import sha256  # noqa: E402


def geh_count_bounds(observed: np.ndarray, threshold: float = 4.999) -> tuple[np.ndarray, np.ndarray]:
    """Analytic model-count interval satisfying the strict GEH<5 criterion."""
    c = np.asarray(observed, float)
    k2 = threshold ** 2
    center = c + k2 / 4
    radius = np.sqrt(c * k2 + k2 * k2 / 16)
    return np.maximum(0, center - radius), center + radius


def main() -> int:
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    folder = ROOT / "reports/madrid_core/identifiability_capacity"
    folder.mkdir(parents=True, exist_ok=True)
    fitted = m / "demand/fitted_0800_0900.rou.xml"
    sets_file, target_file = m / "targets/sets.json", m / "targets/targets.csv"
    sets = json.loads(sets_file.read_text())
    calib, hold = sets["calibration"], sets["validation"]
    network_path = m / "network/network.net.xml"
    network = sumolib.net.readNet(str(network_path))
    car_edges = {e.getID(): e for e in network.getEdges() if e.allows("passenger")}
    edge_ids = calib + hold + sorted(set(car_edges) - set(calib + hold))
    ei = {e: i for i, e in enumerate(edge_ids)}
    routes, prior = [], []
    for r in ET.parse(fitted).getroot().iter("route"):
        routes.append(r.get("edges").split())
        prior.append(float(r.get("probability", 1)))
    rr, cc, vv = [], [], []
    for j, path in enumerate(routes):
        for edge, n in Counter(path).items():
            if edge in ei:
                rr.append(ei[edge])
                cc.append(j)
                vv.append(n)
    incidence = csr_matrix((vv, (rr, cc)), shape=(len(edge_ids), len(routes)))
    target = pd.read_csv(target_file)
    observed = target[target.k.between(4, 7)].groupby("edge")["count"].sum()
    lower, upper = geh_count_bounds(observed.reindex(calib).to_numpy())
    a = incidence[:len(calib)]
    cap = float(np.sum(prior) * 1.5)
    lane_capacity = np.array([2200 * car_edges[e].getLaneNumber() for e in edge_ids])
    matrix = vstack([a, -a, incidence, csr_matrix(np.ones((1, len(routes))))], format="csr")
    rhs = np.concatenate([upper, -lower, lane_capacity, [cap]])
    protocol = {"constraint": "All 131 calibration-road GEH values below 5; nonnegative path flows",
                "geh_constraint": 4.999, "total_demand_upper_bound_veh_h": cap,
                "cap_basis": "1.5 times the calibration-fitted hourly demand, without using held-out counts",
                "link_capacity": "Generous upper bound of 2200 veh/h/lane on every road; does not model signal capacity or establish simulated feasibility",
                "routes": len(routes), "heldout_counts_used_in_constraints": False,
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (fitted, sets_file, target_file, network_path, Path(__file__))}}
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    with threadpool_limits(limits=1):
        feasible = linprog(np.zeros(len(routes)), A_ub=matrix, b_ub=rhs, bounds=(0, None),
                           method="highs", options={"time_limit": 30})
        if not feasible.success:
            report = {"protocol": protocol, "calibration_feasible": False, "solver_message": feasible.message,
                      "interpretation": "This route pool cannot satisfy all calibration constraints under the declared demand cap",
                      "app_model_replaced": False}
            (folder / "evidence.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(report["interpretation"], flush=True)
            return 0
        rows = []
        for edge in hold:
            objective = incidence[ei[edge]].toarray().ravel()
            lo = linprog(objective, A_ub=matrix, b_ub=rhs, bounds=(0, None), method="highs", options={"time_limit": 10})
            hi = linprog(-objective, A_ub=matrix, b_ub=rhs, bounds=(0, None), method="highs", options={"time_limit": 10})
            rows.append({"edge": edge, "minimum_vph": float(lo.fun) if lo.success else None,
                         "maximum_vph": float(-hi.fun) if hi.success else None,
                         "minimum_solved": bool(lo.success), "maximum_solved": bool(hi.success)})
            print(f"Identifiability {len(rows)}/{len(hold)}: {edge}", flush=True)
    table = pd.DataFrame(rows)
    table["range_width_vph"] = table.maximum_vph - table.minimum_vph
    det = pd.read_csv(m / "network/detectors.csv")
    metadata = det.groupby("edge").agg(detector_ids=("id", lambda s: ",".join(map(str, s))),
                                       names=("nombre", lambda s: " / ".join(s.dropna().astype(str))))
    table = table.merge(metadata, left_on="edge", right_index=True, how="left")
    table.to_csv(folder / "missing_road_ranges.csv", index=False)
    report = {"protocol": protocol, "calibration_feasible": True, "roads": rows,
              "roads_with_range_over_200_vph": int((table.range_width_vph > 200).sum()),
              "median_range_width_vph": float(table.range_width_vph.median()),
              "interpretation": "Different nonnegative route-flow assignments fit the same known counters but disagree on missing roads; additional information or justified priors are needed",
              "limitations": ["Conditional on the fixed route pool and demand cap", "Ranges are not confidence intervals",
                              "This does not show that every possible estimator must fail"],
              "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Broad missing-road ranges: {report['roads_with_range_over_200_vph']}/{len(hold)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
