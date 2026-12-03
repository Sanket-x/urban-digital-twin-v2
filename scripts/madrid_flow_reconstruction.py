"""Calibration-road-only CV of a graph-conservation flow estimator, then one spatial evaluation."""
from __future__ import annotations

import json
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.sparse import csr_matrix  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from src.experiments.flow_reconstruction import reconstruct  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    out = ROOT / "reports/madrid_core/flow_reconstruction"
    out.mkdir(parents=True, exist_ok=True)
    net_path, pool = m / "network/network.net.xml", m / "demand/edm2018_prior_pool.rou.xml"
    target_path, sets_path = m / "targets/targets.csv", m / "targets/sets.json"
    sets = json.loads(sets_path.read_text())
    net = sumolib.net.readNet(str(net_path))
    edges = sorted([e for e in net.getEdges() if e.allows("passenger")], key=lambda e: e.getID())
    edge_ids = [e.getID() for e in edges]
    ei = {e: i for i, e in enumerate(edge_ids)}
    prior = np.zeros(len(edges))
    for route in ET.parse(pool).getroot().iter("route"):
        for eid in set(route.get("edges").split()):
            if eid in ei:
                prior[ei[eid]] += float(route.get("probability", 1)) / 2  # two-hour survey prior
    nodes = [n for n in net.getNodes() if any(e.getID() in ei for e in n.getIncoming()) and
             any(e.getID() in ei for e in n.getOutgoing())]
    ni = {n.getID(): i for i, n in enumerate(nodes)}
    rr, cc, values = [], [], []
    for j, edge in enumerate(edges):
        for n, sign in [(edge.getToNode(), 1), (edge.getFromNode(), -1)]:
            if n.getID() in ni:
                rr.append(ni[n.getID()])
                cc.append(j)
                values.append(sign)
    incidence = csr_matrix((values, (rr, cc)), shape=(len(nodes), len(edges)))
    target = pd.read_csv(target_path)
    obs = target[target.k.between(4, 7)].groupby("edge")["count"].sum()
    calib = sorted(sets["calibration"])
    ci = np.array([ei[e] for e in calib])
    cy = obs.reindex(calib).to_numpy(float)
    fold = np.random.default_rng(7).permutation(np.arange(len(calib)) % 5)
    candidates = [(p, b) for p in (0.01, 0.1, 1.0) for b in (0.1, 10.0, 1000.0)]
    protocol = {"selection": "5-fold CV on the 131 calibration roads only; maximum GEH pass share then minimum MAE",
                "candidates": candidates, "fold_seed": 7, "holdout_roads": len(sets["validation"]),
                "inference_only": True, "app_model_replaced": False,
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (net_path, pool, target_path, sets_path, Path(__file__),
                            ROOT / "src/experiments/flow_reconstruction.py")}}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")

    def evaluate_pair(prior_weight, balance_weight):
        predictions = np.empty(len(calib))
        failures = []
        start = time.monotonic()
        for k in range(5):
            train, test = fold != k, fold == k
            pred, info = reconstruct(prior, incidence, ci[train], cy[train], prior_weight, balance_weight)
            predictions[test] = pred[ci[test]]
            if not info["success"]:
                failures.append(info)
        score = geh(predictions, cy)
        row = {"prior_weight": prior_weight, "balance_weight": balance_weight,
               "cv_geh_lt5_share": float((score < 5).mean()), "cv_mae_vph": float(np.abs(predictions - cy).mean()),
               "optimizer_failures": failures, "seconds": time.monotonic() - start}
        print(json.dumps(row), flush=True)
        return row

    rows = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=3) as pool_executor:
        futures = [pool_executor.submit(evaluate_pair, p, b) for p, b in candidates]
        for f in as_completed(futures):
            rows.append(f.result())
            (out / "cv_checkpoint.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    eligible = [r for r in rows if not r["optimizer_failures"]]
    if not eligible:
        raise ValueError("No flow estimator converged in every calibration fold")
    best = min(eligible, key=lambda r: (-r["cv_geh_lt5_share"], r["cv_mae_vph"]))
    prediction, diagnostics = reconstruct(prior, incidence, ci, cy, best["prior_weight"], best["balance_weight"])
    flows = pd.DataFrame({"edge": edge_ids, "predicted_vph": prediction})
    flows.to_csv(out / "estimated_link_flows.csv", index=False)
    scored = flows.merge(obs.rename("observed_vph"), left_on="edge", right_index=True)
    scored["set"] = np.where(scored.edge.isin(calib), "calibration", "validation")
    scored = scored[scored.edge.isin(calib + sets["validation"])].copy()
    scored["geh"] = geh(scored.predicted_vph.to_numpy(), scored.observed_vph.to_numpy())
    scored.to_csv(out / "estimated_counts.csv", index=False)
    report = {"protocol": protocol, "cv": rows, "selected": best, "diagnostics": diagnostics,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.predicted_vph - g.observed_vph).mean())}
                         for s, g in scored.groupby("set")},
              "limitation": "Estimated counts only; route decomposition and SUMO validation are required",
              "app_model_replaced": False}
    (out / "evidence.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"selected": best, "scores": report["scores"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
