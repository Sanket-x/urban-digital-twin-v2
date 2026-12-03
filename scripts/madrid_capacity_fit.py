"""Develop entry-capacity penalties without using held-out traffic counts for fitting or selection."""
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

from src.experiments.capacity_routes import fit_capacity_routes  # noqa: E402
from src.experiments.entropy_routes import fit_entropy_routes  # noqa: E402
from src.experiments.madrid_calibration import entry_capacity_vph, geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    folder = ROOT / "reports/madrid_core/capacity_fit"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    sensor = ROOT / "reports/madrid_core/wide_sensor_fit"
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    prior_path, extra_path = m / "demand/edm2018_prior_pool.rou.xml", ROOT / "experiments/madrid/v6/base_wa/pool.rou.xml"
    temp_path = ROOT / "experiments/madrid/edm/aforos_np_core.csv"
    sources = [Path(__file__), ROOT / "src/experiments/capacity_routes.py", ROOT / "src/experiments/entropy_routes.py",
               ROOT / "src/experiments/madrid_calibration.py", net_path, prior_path, extra_path, temp_path,
               m / "targets/sets.json", m / "targets/targets.csv", sensor / "estimates.csv",
               sensor / "crossvalidated_counts.csv", ROOT / "reports/madrid_core/wide_route_fit/evidence.json"]
    protocol = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in sources},
                "entry_penalty_weights": [0, 1, 10], "entry_relative_uncertainty": .1,
                "entry_capacity": "Existing geometry-based entry_capacity_vph; no detector labels",
                "selection": "5-fold original calibration-road GEH share, then MAE, seed 7",
                "pseudo_count_weight": 30, "temporary_weight": 1, "KL_weight": .03,
                "scope": "Soft capacity penalties, not hard physical feasibility or measured entry capacities",
                "heldout_labels_fit_or_select": False, "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Registered capacity experiment inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    sets = json.loads((m / "targets/sets.json").read_text())
    calib, held = sorted(sets["calibration"]), sorted(sets["validation"])
    target = pd.read_csv(m / "targets/targets.csv")
    observed = target[target.k.between(4, 7)].groupby("edge")["count"].sum()
    cy = observed.reindex(calib).to_numpy(float)
    cv = pd.read_csv(sensor / "crossvalidated_counts.csv").set_index("edge").reindex(calib)
    estimates = pd.read_csv(sensor / "estimates.csv").set_index("edge").estimated_vph
    temp = pd.read_csv(temp_path).dropna(subset=["edge", "h08"])
    temp = temp[temp.h08 >= 0].sort_values("year").groupby("edge").tail(1).copy()
    new, overlap = temp[~temp.edge.isin(calib + held)].copy(), temp[temp.edge.isin(calib)].copy()
    routes = {}
    for r in ET.parse(prior_path).getroot().iter("route"):
        routes[r.get("edges")] = routes.get(r.get("edges"), 0) + float(r.get("probability", 1)) / 2
    extra = {}
    for v in ET.parse(extra_path).getroot().iter("vehicle"):
        path = v.find("route").get("edges")
        if path not in routes:
            extra[path] = extra.get(path, 0) + 1
    factor = sum(routes.values()) * .3 / .7 / max(sum(extra.values()), 1)
    routes.update({r: w * factor for r, w in extra.items()})
    paths, q = list(routes), np.array(list(routes.values()), float)
    all_edges = calib + held + sorted(set(new.edge))
    ei = {e: i for i, e in enumerate(all_edges)}
    entries = sorted({p.split()[0] for p in paths})
    en = {e: i for i, e in enumerate(entries)}
    rr, cc, er, ec = [], [], [], []
    for j, path in enumerate(paths):
        for e in set(path.split()):
            if e in ei:
                rr.append(ei[e])
                cc.append(j)
        er.append(en[path.split()[0]])
        ec.append(j)
    matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(all_edges), len(paths)))
    entry_matrix = csr_matrix((np.ones(len(er)), (er, ec)), shape=(len(entries), len(paths)))
    net = sumolib.net.readNet(str(net_path))
    capacities = np.array([entry_capacity_vph(net.getEdge(e)) for e in entries])

    def fit(train, pseudo_idx, pseudo_y, weight):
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
        if not weight:
            return fit_entropy_routes(a, y, variance, q0, .03)
        capped = np.r_[np.zeros(len(y), bool), np.ones(len(entries), bool)]
        a = vstack([a, entry_matrix], format="csr")
        y = np.r_[y, capacities]
        variance = np.r_[variance, np.maximum((.1 * capacities) ** 2, 25) / weight]
        return fit_capacity_routes(a, y, variance, q0, capped, .03)

    def evaluate(weight):
        pred, diagnostics = np.zeros(len(calib)), []
        for k in range(5):
            train, test = np.flatnonzero(cv.fold.to_numpy() != k), np.flatnonzero(cv.fold.to_numpy() == k)
            x, d = fit(train, test, cv.predicted_vph.to_numpy()[test], weight)
            pred[test] = matrix[test] @ x
            diagnostics.append(d)
        r = {"entry_weight": weight, "geh_lt5_share": float((geh(pred, cy) < 5).mean()),
             "mae_vph": float(np.abs(pred - cy).mean()), "all_folds_converged": all(d["success"] for d in diagnostics),
             "fold_diagnostics": diagnostics}
        print(f"Capacity weight {weight}: CV {r['geh_lt5_share']:.1%}; converged {r['all_folds_converged']}", flush=True)
        return r

    rows = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=2) as executor:
        for f in as_completed([executor.submit(evaluate, w) for w in protocol["entry_penalty_weights"]]):
            rows.append(f.result())
            (folder / "checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    eligible = [r for r in rows if r["all_folds_converged"]]
    if not eligible:
        raise ValueError("No capacity candidate converged in all calibration folds")
    selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
    (folder / "selection.json").write_text(json.dumps(selected, indent=2), encoding="utf-8")
    with threadpool_limits(limits=2):
        x, diagnostic = fit(np.arange(len(calib)), np.array([ei[e] for e in held]),
                            estimates.reindex(held).to_numpy(), selected["entry_weight"])
    if not diagnostic["success"]:
        raise ValueError("Final capacity fit failed convergence certificate")
    p = matrix @ x
    table = pd.DataFrame({"edge": calib + held, "estimated_vph": p[:len(calib) + len(held)],
                          "observed_vph": observed.reindex(calib + held).to_numpy(),
                          "set": ["calibration"] * len(calib) + ["validation"] * len(held)})
    table["geh"] = geh(table.estimated_vph, table.observed_vph)
    table.to_csv(folder / "estimates.csv", index=False)
    entry_flow = entry_matrix @ x
    pd.DataFrame({"edge": entries, "estimated_vph": entry_flow, "capacity_vph": capacities,
                  "excess_vph": np.maximum(entry_flow - capacities, 0)}).to_csv(folder / "entry_flows.csv", index=False)
    root = ET.Element("routes")
    for i, (path, amount) in enumerate(zip(paths, x)):
        if amount >= .05:
            ET.SubElement(root, "route", id=f"cap_{i}", edges=path, probability=f"{amount:.5f}")
    ET.ElementTree(root).write(folder / "fitted_routes.rou.xml", encoding="utf-8", xml_declaration=True)
    report = {"protocol": protocol, "cv": rows, "selected": selected, "fit": diagnostic,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.estimated_vph - g.observed_vph).mean())}
                         for s, g in table.groupby("set")}, "entries": len(entries),
              "simulated": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected_weight": selected["entry_weight"], "scores": report["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
