"""Compare endpoint-preserving route-quality priors using calibration-only cross-validation."""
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
from scipy.sparse import csr_matrix, vstack  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.entropy_routes import fit_entropy_routes  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.experiments.route_quality import legal_fastest_paths  # noqa: E402


def main() -> int:
    folder = ROOT / "reports/madrid_core/route_quality_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    sensor = ROOT / "reports/madrid_core/wide_sensor_fit"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    prior_path, extra_path = m / "demand/edm2018_prior_pool.rou.xml", ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml"
    temp_path = ROOT / "experiments/madrid/edm/aforos_np_core.csv"
    sources = [Path(__file__), ROOT / "src/experiments/route_quality.py", ROOT / "src/experiments/entropy_routes.py",
               net_path, prior_path, extra_path, temp_path, m / "targets/sets.json", m / "targets/targets.csv",
               sensor / "estimates.csv", sensor / "crossvalidated_counts.csv"]
    protocol = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in sources},
                "candidates": ["original", "node_cycle_repair", "detour_over_2_repair"],
                "repair": "Legal free-flow fastest path with exact first/last road preserved; prior mass conserved",
                "selection": "5-fold calibration-road GEH share, then MAE, seed 7",
                "auxiliary_weight": 30, "temporary_weight": 1, "KL_weight": .03,
                "selection_uses_heldout_counts": False, "app_model_replaced": False,
                "scope": "Routing assumptions tested in development; shortest paths are not observed trajectories"}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Registered route-quality inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    sets = json.loads((m / "targets/sets.json").read_text())
    calib, held = sorted(sets["calibration"]), sorted(sets["validation"])
    targets = pd.read_csv(m / "targets/targets.csv")
    observed = targets[targets.k.between(4, 7)].groupby("edge")["count"].sum()
    cy = observed.reindex(calib).to_numpy(float)
    cv = pd.read_csv(sensor / "crossvalidated_counts.csv").set_index("edge").reindex(calib)
    estimates = pd.read_csv(sensor / "estimates.csv").set_index("edge").estimated_vph
    temp = pd.read_csv(temp_path).dropna(subset=["edge", "h08"])
    temp = temp[temp.h08 >= 0].sort_values("year").groupby("edge").tail(1).copy()
    new, overlap = temp[~temp.edge.isin(calib + held)].copy(), temp[temp.edge.isin(calib)].copy()
    routes = {}
    for r in ET.parse(prior_path).getroot().iter("route"):
        routes[r.get("edges")] = routes.get(r.get("edges"), 0) + float(r.get("probability", 1)) / 2
    extras = {}
    for v in ET.parse(extra_path).getroot().iter("vehicle"):
        path = v.find("route").get("edges")
        if path not in routes:
            extras[path] = extras.get(path, 0) + 1
    factor = sum(routes.values()) * .3 / .7 / max(sum(extras.values()), 1)
    routes.update({r: w * factor for r, w in extras.items()})
    original_paths, original_q = list(routes), np.array(list(routes.values()), float)
    shortest, quality = legal_fastest_paths(sumolib.net.readNet(str(net_path)), original_paths)
    audit = pd.DataFrame(quality)
    audit["prior_vph"] = original_q
    audit.to_csv(folder / "path_quality.csv", index=False)
    print(f"Route audit: {len(audit)} paths; node-cycle prior share {original_q[audit.node_cycle].sum() / original_q.sum():.1%}; "
          f"detour >2 share {original_q[audit.detour_ratio.gt(2)].sum() / original_q.sum():.1%}", flush=True)
    all_edges = calib + held + sorted(set(new.edge))
    ei = {e: i for i, e in enumerate(all_edges)}

    def problem(name):
        grouped = {}
        for old, short, row, amount in zip(original_paths, shortest, quality, original_q):
            repair = name == "node_cycle_repair" and row["node_cycle"] or name == "detour_over_2_repair" and row["detour_ratio"] > 2
            path = short if repair else old
            grouped[path] = grouped.get(path, 0) + amount
        paths, q = list(grouped), np.array(list(grouped.values()))
        if not np.isclose(q.sum(), original_q.sum()):
            raise ValueError("Route repair changed prior vehicle mass")
        rr, cc = [], []
        for j, path in enumerate(paths):
            # Count every traversal, including any permitted remaining repeat.
            for edge in path.split():
                if edge in ei:
                    rr.append(ei[edge])
                    cc.append(j)
        matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(all_edges), len(paths)))
        return paths, q, matrix

    def fit(problem_data, train, pseudo_idx, pseudo_y):
        _, q, matrix = problem_data
        a, y = matrix[train], cy[train]
        variance = np.maximum(y, 25)
        pq = a @ q
        scale = np.sum(pq * y / variance) / max(np.sum(pq ** 2 / variance), 1e-9)
        q0 = np.maximum(q * scale, 1e-6)
        permitted = {calib[i] for i in train}
        ratios = overlap[overlap.edge.isin(permitted)].copy()
        ratios["ratio"] = ratios.edge.map(observed) / ratios.h08.clip(lower=25)
        by_year = ratios.groupby("year").ratio.median()
        fallback = float(ratios.ratio.median()) if len(ratios) else 1.
        ty = new.h08.to_numpy() * new.year.map(by_year).fillna(fallback).to_numpy()
        ti = np.array([ei[e] for e in new.edge])
        a = vstack([a, matrix[ti], matrix[pseudo_idx]], format="csr")
        y = np.r_[y, ty, pseudo_y]
        variance = np.r_[variance, np.maximum((.5 * ty) ** 2, np.maximum(ty, 25)),
                         np.maximum((.5 * pseudo_y) ** 2, np.maximum(pseudo_y, 25)) / 30]
        return fit_entropy_routes(a, y, variance, q0, .03)

    def evaluate(name):
        data = problem(name)
        matrix = data[2]
        pred, diagnostics = np.zeros(len(calib)), []
        for k in range(5):
            train, test = np.flatnonzero(cv.fold.to_numpy() != k), np.flatnonzero(cv.fold.to_numpy() == k)
            x, d = fit(data, train, test, cv.predicted_vph.to_numpy()[test])
            pred[test] = matrix[test] @ x
            diagnostics.append(d)
        row = {"candidate": name, "geh_lt5_share": float((geh(pred, cy) < 5).mean()),
               "mae_vph": float(np.abs(pred - cy).mean()), "all_folds_converged": all(d["success"] for d in diagnostics),
               "fold_diagnostics": diagnostics, "routes": len(data[0])}
        print(f"Route-quality {name}: CV {row['geh_lt5_share']:.1%}; MAE {row['mae_vph']:.1f}", flush=True)
        return row

    rows = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=2) as executor:
        for f in as_completed([executor.submit(evaluate, name) for name in protocol["candidates"]]):
            rows.append(f.result())
            (folder / "checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    eligible = [r for r in rows if r["all_folds_converged"]]
    if not eligible:
        raise ValueError("No route-quality candidate converged")
    selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
    (folder / "selection.json").write_text(json.dumps(selected, indent=2), encoding="utf-8")
    data = problem(selected["candidate"])
    with threadpool_limits(limits=2):
        x, diagnostic = fit(data, np.arange(len(calib)), np.array([ei[e] for e in held]), estimates.reindex(held).to_numpy())
    if not diagnostic["success"]:
        raise ValueError("Selected final fit did not converge")
    p = data[2] @ x
    table = pd.DataFrame({"edge": calib + held, "estimated_vph": p[:len(calib) + len(held)],
                          "observed_vph": observed.reindex(calib + held).to_numpy(),
                          "set": ["calibration"] * len(calib) + ["validation"] * len(held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    root = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(data[0], x)):
        if amount >= .05:
            ET.SubElement(root, "route", id=f"rq{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(root).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    evidence = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostic,
                "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                               "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())} for s, g in table.groupby("set")},
                "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": selected["candidate"], "scores": evidence["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
